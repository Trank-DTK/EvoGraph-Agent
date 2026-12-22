"""B3: bounded traversal of published Neo4j claims, pinned to one trusted C snapshot."""
import asyncio
import json
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256

from evidence.bundle import checked, norm
from evidence.tools import EvidenceTools, compare, result
from .snapshot import digest, encode, prepare, require, text


FITMENT = ("HAS_MODEL", "CONFIGURED_WITH", "CONDITIONAL_ALTERNATIVE")
HISTORY = ("HAS_HISTORY", "HISTORICAL_PART")
RELATIONS = frozenset(FITMENT + HISTORY + ("HAS_UNIT",))
MAX_HOPS = 3
MAX_EDGES = 128
MAX_PATHS = 32

_HEAD = """
MATCH (d:EvoDomain {scope:$scope})-[:EVO_HAS]->(v:EvoRevision)
WHERE v.version=d.head
RETURN v.key AS key, v.digest AS digest, v.version AS version,
       properties(d)['ontology'] AS ontology
"""

# No user-supplied Cypher. Each iteration is one logical hop via a reified claim.
_OUTGOING = """
UNWIND $sources AS source
MATCH (s:EvoEntity {key:$key+':'+source})-[:EVO_SUBJECT_OF]->
      (c:EvoClaim {status:'published'})-[:EVO_OBJECT]->(t:EvoEntity)
MATCH (v:EvoRevision {key:$key})-[:EVO_INCLUDES]->(c)
WHERE c.type IN $kinds AND t.key=$key+':'+t.entity_id
WITH v,s,c,t ORDER BY c.relation_id LIMIT $limit
OPTIONAL MATCH (v)-[:EVO_INCLUDES]->(e:EvoEvidence)<-[:EVO_SUPPORTED_BY]-(c)
RETURN s.entity_id AS start, t.entity_id AS end, c.relation_id AS id, c.type AS kind,
       c.conditions AS conditions, c.ontology_version AS ontology,
       c.evidence_ids AS refs, collect(e.record) AS records
ORDER BY id
"""


def _allowed(values, scope):
    if values is None:
        return scope
    require(isinstance(values, (list, tuple)) and values and all(map(text, values)),
            "relations must be a nonempty list")
    require(set(values) <= scope, "Relation outside the configured scope")
    return frozenset(values)


def _plate_gap(tools, code):
    """Explain incomplete plates such as P-09 without turning them into graph edges."""
    assets = {e["asset_id"] for e in tools.records if e["role"] == "plate"
              and tools.device_code(e["fields"].get("device")) == code}
    rows = [e for e in tools.records if e["asset_id"] in assets and e["fields"]]
    fields = {k for e in rows if e["review_status"] != "pending" for k in e["fields"]}
    missing = set(("model", "revision")) - fields if rows else set()
    if any(e["review_status"] == "pending" for e in rows):
        missing.add("plate_review")
    return [deepcopy(e) for e in rows if checked(e)], sorted(missing)


class GraphTools:
    """Construct server-side with an authorized whole snapshot and relation allowlist."""

    def __init__(self, store, bundle, *, allowed_relations=None, semantic=None):
        bundle = deepcopy(bundle)
        clean = prepare(bundle)
        self.store = store
        self.dataset = clean["dataset"]
        self.signature = digest(clean)
        self.allowed = _allowed(allowed_relations, RELATIONS)
        self.tools = EvidenceTools(bundle, semantic=semantic)
        self.entities = {e["entity_id"]: e for e in clean["entities"]}
        self.claims = {r["relation_id"]: r for r in clean["relations"]}
        self.evidence = {e["evidence_id"]: e for e in clean["evidence"]}

    def _resolve(self, term):
        if term in self.entities:
            return [term]
        name = norm(term)
        device = self.tools.device_code(term)
        return [key for key, row in self.entities.items()
                if row["name"] == (device if row["type"] == "Device" else name)]

    def _check_edge(self, edge):
        row = self.claims.get(edge["id"])
        if not row or not text(edge["ontology"]):
            return False
        if (row["source_entity_id"], row["target_entity_id"], row["type"],
                encode(row["conditions"]), row["evidence_ids"]) != (
                edge["start"], edge["end"], edge["kind"], edge["conditions"], edge["refs"]):
            return False
        expected = [encode(self.evidence[eid]) for eid in row["evidence_ids"]]
        return sorted(edge["records"]) == sorted(expected)

    def _load(self, tx, start, kinds, hops, fitting):
        scope = self.store._scope(self.dataset)
        head = tx.run(_HEAD, scope=scope).single()
        if not head or head["digest"] != self.signature:
            return None, {}, "active_snapshot"
        if head["ontology"]:
            row = tx.run("""
                MATCH (:EvoDomain {scope:$scope})-[:EVO_VERSION]->(o:EvoOntology {version:$version})
                RETURN o.document AS doc
            """, scope=scope, version=head["ontology"]).single()
            if not row:
                return head, {}, "ontology_version"
            kinds = kinds.intersection(json.loads(row["doc"])["schema"]["relation_types"])
        edges = defaultdict(list)
        visited = set()
        frontier = {start} if start else set()
        budget = MAX_EDGES
        for depth in range(hops):
            step = kinds.intersection([FITMENT[depth]]) if fitting else kinds
            if not frontier or not step:
                break
            batch = list(tx.run(_OUTGOING, sources=sorted(frontier), kinds=sorted(step),
                                key=head["key"], limit=budget + 1))
            if len(batch) > budget:
                return head, {}, "edge_budget"
            budget -= len(batch)
            visited.update(frontier)
            frontier = set()
            for edge in batch:
                if not self._check_edge(edge):
                    return head, {}, "verified_evidence"
                edges[edge["start"]].append((self.claims[edge["id"]], edge["ontology"]))
                if edge["end"] not in visited:
                    frontier.add(edge["end"])
        # Never mix responses if a new import or ontology was published mid-query.
        if tx.run(_HEAD, scope=scope).single() != head:
            return None, {}, "active_snapshot"
        return head, edges, None

    def query_graph(self, start, target=None, relations=None, max_hops=3, facts=None):
        require(text(start) and (target is None or text(target)), "Invalid start or target")
        require(type(max_hops) is int and 1 <= max_hops <= MAX_HOPS, "max_hops must be 1..3")
        kinds = _allowed(relations, self.allowed)
        require(facts is None or (isinstance(facts, dict) and all(
            text(k) and (v is None or type(v) in (str, int, float, bool)) for k, v in facts.items())),
            "facts must contain scalar values")
        context = {k: v for k, v in (facts or {}).items() if v is not None and v != ""}
        for key in ("model", "revision"):
            if key in context:
                require(text(context[key]), "Invalid " + key)
                context[key] = norm(context[key])
        roots = self._resolve(start)
        goals = self._resolve(target) if target else []
        root = roots[0] if len(roots) == 1 else None
        goal = goals[0] if len(goals) == 1 else None
        data = dict(dataset=self.dataset, snapshot_version=None, ontology_version=None,
                    paths=[], partial_path=[], excluded=[])
        warnings = ["图谱路径仅用于核对资料，不能代替规范核验或人工审批"]
        if self.dataset == "fixture":
            warnings.append("模拟数据，仅供测试")
        # Only explicit history queries can use historical parts to reach a device's part.
        fitting = (root is not None and self.entities[root]["type"] == "Device" and goal is not None
                   and self.entities[goal]["type"] == "Part" and bool(kinds.intersection(FITMENT)))
        with self.store.driver.session(database=self.store.database) as session:
            head, edges, gap = session.execute_read(self._load, root, kinds, max_hops, fitting)
        if head:
            data.update(snapshot_version=head["version"], ontology_version=head["ontology"])
        if gap:
            return result("pending", data, warnings=warnings, missing=[gap])
        if len(roots) > 1 or len(goals) > 1:
            return result("pending", data, warnings=warnings + ["名称存在歧义，请使用实体编号"],
                          missing=["start_entity_id" if len(roots) > 1 else "target_entity_id"])
        if not root:
            rows, missing = _plate_gap(self.tools, self.tools.device_code(start))
            if (rows or missing) and "HAS_MODEL" in kinds:
                return result("pending", data, rows, warnings, missing or ["published_model"])
            return result("not_found", data, warnings=warnings, missing=["start"])
        if target and not goal:
            return result("not_found", data, warnings=warnings, missing=["target"])
        status, missing = self._walk(root, goal, edges, max_hops, context, data, fitting)
        cited = {eid for path in data["paths"] + [data["partial_path"], data["excluded"]]
                 for edge in path for eid in edge["evidence_ids"]}
        if not head["ontology"]:
            versions = {e["ontology_version"] for path in data["paths"] for e in path}
            if len(versions) == 1:
                data["ontology_version"] = versions.pop()
            elif len(versions) > 1:
                data["paths"] = []
                return result("pending", data, warnings=warnings, missing=["ontology_version"])
        if any(e["type"] in HISTORY for p in data["paths"] for e in p):
            warnings.append("历史记录仅提供线索，不能证明当前适配")
        return result(status, data, [deepcopy(self.evidence[k]) for k in sorted(cited)], warnings, missing)

    def _edge(self, row, version, matched, active_version):
        # A2 validates the active read schema. The approval version remains auditable.
        start, end = row["source_entity_id"], row["target_entity_id"]
        return dict(relation_id=row["relation_id"], type=row["type"], status="published",
                    source=self.entities[start]["name"], target=self.entities[end]["name"],
                    source_entity_id=start, target_entity_id=end,
                    conditions=dict(row["conditions"]), matched=matched,
                    ontology_version=active_version or version, published_ontology_version=version,
                    evidence_ids=list(row["evidence_ids"]))

    def _walk(self, root, goal, adjacency, hops, facts, data, fitting):
        """Breadth first, with a separate condition context per directed path."""
        queue = [(root, [], facts, {root})]
        paths, excluded = data["paths"], data["excluded"]
        active_version = data.get("ontology_version")
        gaps = set()
        conflict_depth = -1
        longest = []
        for depth in range(hops):
            following = []
            for node, path, context, seen in queue:
                outgoing = adjacency.get(node, [])
                # Never pick between contradictory plates or multiple original parts
                # by Neo4j row order. The team must disambiguate the source first.
                if fitting and depth < 2:
                    choices = [(r, v) for r, v in outgoing if r["type"] == FITMENT[depth]
                               and (depth == 0 or r["conditions"]["revision"] == context["revision"])]
                    if len(choices) > 1:
                        data["partial_path"] = path
                        excluded.extend(dict(self._edge(r, v, {}, active_version), reason="ambiguous_source")
                                        for r, v in choices)
                        return "pending", ["plate_review" if depth == 0 else "original_part"]
                for row, version in outgoing:
                    kind, end = row["type"], row["target_entity_id"]
                    if end in seen or (fitting and kind != FITMENT[depth]):
                        continue
                    # A -> B and B -> C do not imply that A can be replaced by C.
                    if path and path[-1]["type"] == "CONDITIONAL_ALTERNATIVE":
                        continue
                    if goal and kind == "CONDITIONAL_ALTERNATIVE" and end != goal:
                        continue
                    source, target = self.entities[node], self.entities[end]
                    actual = dict(context)
                    expected = dict(row["conditions"])
                    if kind == "HAS_MODEL":
                        expected["model"] = target["name"]
                        for key in ("model", "revision"):
                            actual.setdefault(key, expected[key])
                    if source["type"] == "Model":
                        expected["model"] = source["name"]
                        actual.setdefault("model", source["name"])
                    absent, conflicts, matched = compare(expected, actual)
                    edge = self._edge(row, version, matched, active_version)
                    if conflicts or absent:
                        reason = "condition_conflict" if conflicts else "missing_condition"
                        excluded.append(dict(edge, reason=reason, conflicts=conflicts, missing_fields=absent))
                        if conflicts:
                            conflict_depth = max(conflict_depth, depth)
                        else:
                            gaps.update(absent)
                        continue
                    branch = path + [edge]
                    if not goal or end == goal:
                        paths.append(branch)
                    if goal and end != goal and len(branch) > len(longest):
                        longest = branch
                    if end != goal and depth + 1 < hops:
                        following.append((end, branch, actual, seen | {end}))
                    if len(paths) + len(following) + len(excluded) > MAX_PATHS:
                        data["paths"] = []
                        return "pending", ["path_budget"]
            queue = following
            if not queue:
                break
        if paths:
            return "ok", []
        data["partial_path"] = longest
        if gaps:
            return "pending", sorted(gaps)
        if conflict_depth >= len(longest):
            return "conflict", []
        if fitting:
            if len(longest) == hops:
                return "pending", ["hop_limit"]
            required = ("published_model", "configuration", "fitment_evidence")
            return "pending", [required[len(longest)]]
        return "not_found", []


class GraphReader:
    """A2 read-only backend. Bind the exact bytes used by create_graph_apps."""

    def __init__(self, store, raw, *, allowed_relations):
        self.snapshot = sha256(raw).hexdigest()
        self.graph = GraphTools(store, json.loads(raw.decode("utf-8-sig")),
                                allowed_relations=allowed_relations)

    async def query_graph(self, context, **params):
        if (context.role != "reader" or context.dataset != self.graph.dataset
                or context.snapshot != self.snapshot):
            raise PermissionError("Wrong graph reader context")
        return await asyncio.to_thread(self.graph.query_graph, **params)
