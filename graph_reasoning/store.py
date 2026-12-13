"""Neo4j adapter. Each dataset has an independent, linear snapshot history."""
import json
import re

from evidence.bundle import PROFILES
from .snapshot import changes, digest, encode, prepare, require, text


# A claim is a node so many sources and the approval refer to exactly one assertion.
_SCHEMA = (
    "CREATE CONSTRAINT evo_domain IF NOT EXISTS FOR (n:EvoDomain) REQUIRE n.scope IS UNIQUE",
    "CREATE CONSTRAINT evo_revision IF NOT EXISTS FOR (n:EvoRevision) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT evo_asset IF NOT EXISTS FOR (n:EvoAsset) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT evo_evidence IF NOT EXISTS FOR (n:EvoEvidence) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT evo_entity IF NOT EXISTS FOR (n:EvoEntity) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT evo_claim IF NOT EXISTS FOR (n:EvoClaim) REQUIRE n.key IS UNIQUE",
)

_LOCK = """
MERGE (d:EvoDomain {scope:$scope})
ON CREATE SET d.head=0, d.dataset=$dataset
SET d.locked=true
REMOVE d.locked
RETURN d.head AS head, coalesce(properties(d)['ontology'], 'v0') AS ontology
"""

_ASSETS = """
MATCH (v:EvoRevision {key:$key})
UNWIND $assets AS a
MERGE (n:EvoAsset {key:a.key})
ON CREATE SET n += a
CREATE (v)-[:EVO_USES]->(n)
RETURN count(CASE WHEN n.signature=a.signature THEN 1 END) AS total
"""

_EVIDENCE = """
MATCH (v:EvoRevision {key:$key})
UNWIND $evidence AS e
MATCH (a:EvoAsset {key:e.asset_key})
CREATE (v)-[:EVO_INCLUDES]->(n:EvoEvidence {
    key:$key+':'+e.evidence_id, evidence_id:e.evidence_id, record:e.record
})-[:EVO_SOURCE]->(a)
RETURN count(n) AS total
"""

_ENTITIES = """
MATCH (v:EvoRevision {key:$key})
UNWIND $entities AS e
CREATE (v)-[:EVO_INCLUDES]->(n:EvoEntity {
    key:$key+':'+e.entity_id, entity_id:e.entity_id, name:e.name,
    type:e.type, aliases:e.aliases, record:e.record
})
RETURN count(n) AS total
"""

_CLAIMS = """
MATCH (v:EvoRevision {key:$key})
UNWIND $relations AS r
MATCH (s:EvoEntity {key:$key+':'+r.source_entity_id}),
      (t:EvoEntity {key:$key+':'+r.target_entity_id})
CREATE (v)-[:EVO_INCLUDES]->(c:EvoClaim {
    key:$key+':'+r.relation_id, relation_id:r.relation_id, type:r.type,
    conditions:r.conditions, evidence_ids:r.evidence_ids, status:'candidate'
})
CREATE (s)-[:EVO_SUBJECT_OF]->(c)-[:EVO_OBJECT]->(t)
WITH c,r
UNWIND r.evidence_ids AS eid
MATCH (e:EvoEvidence {key:$key+':'+eid})
CREATE (c)-[:EVO_SUPPORTED_BY]->(e)
RETURN count(e) AS total
"""

_READ = """
MATCH (d:EvoDomain {scope:$scope})-[:EVO_HAS]->(v:EvoRevision)
WHERE v.version=coalesce($version,d.head)
OPTIONAL MATCH (v)-[:EVO_INCLUDES]->(c:EvoClaim)
    <-[:EVO_SUBJECT_OF]-(s:EvoEntity),
    (c)-[:EVO_OBJECT]->(t:EvoEntity),
    (c)-[:EVO_SUPPORTED_BY]->(e:EvoEvidence)
WHERE ($inspect OR c.status='published')
  AND ($kind IS NULL OR c.type=$kind)
  AND ($source IS NULL OR s.entity_id=$source OR s.name=$source)
WITH d,v,c,s,t,e ORDER BY e.evidence_id
WITH d,v,c,s,t,collect(e.record) AS records ORDER BY c.relation_id
RETURN d.head AS head, v.version AS version, v.digest AS digest, v.delta AS delta,
       collect(c{.*, source:s.record, target:t.record, evidence:records}) AS rows
"""


class GraphStore:
    """Pass a Neo4j driver owned by the caller. Use a separate namespace for tests."""

    def __init__(self, driver, database="neo4j", namespace="evograph"):
        require(re.fullmatch(r"[a-zA-Z0-9_-]+", namespace), "Invalid namespace")
        self.driver = driver
        self.database = database
        self.namespace = namespace

    def _scope(self, dataset):
        require(dataset in PROFILES, "Unknown dataset")
        return self.namespace + ":" + dataset

    def init_schema(self):
        with self.driver.session(database=self.database) as session:
            for statement in _SCHEMA:
                session.run(statement).consume()

    def ingest(self, bundle, expected_version=0):
        """Compare-and-swap the active snapshot. Exact retries are no-ops."""
        require(type(expected_version) is int and expected_version >= 0, "Bad expected_version")
        data = prepare(bundle)
        scope = self._scope(data["dataset"])
        with self.driver.session(database=self.database) as session:
            return session.execute_write(self._write, scope, data, expected_version)

    @staticmethod
    def _write(tx, scope, data, expected):
        head = tx.run(_LOCK, scope=scope, dataset=data["dataset"]).single(strict=True)["head"]
        signature = digest(data)
        previous = []
        if head:
            old = tx.run("""
                MATCH (v:EvoRevision {key:$key})
                OPTIONAL MATCH (v)-[:EVO_INCLUDES]->(c:EvoClaim)
                RETURN v.digest AS digest, collect(c{.relation_id,.evidence_ids}) AS claims
            """, key=f"{scope}:{head}").single(strict=True)
            if old["digest"] == signature:
                return dict(version=head, replayed=True, delta=changes([], []))
            previous = old["claims"]
        require(head == expected, f"Stale snapshot: expected {expected}, current {head}")
        version = head + 1
        key = f"{scope}:{version}"
        delta = changes(previous, data["relations"])
        tx.run("""
            MATCH (d:EvoDomain {scope:$scope})
            CREATE (d)-[:EVO_HAS]->(v:EvoRevision {
                key:$key, version:$version, digest:$signature, delta:$delta, imported_at:datetime()
            })
            SET d.head=$version
        """, scope=scope, key=key, version=version, signature=signature, delta=encode(delta)).consume()

        assets = [dict(a, key=digest([scope, a["asset_id"], a["version"]]))
                  for a in data["assets"]]
        asset_keys = {a["asset_id"]: a["key"] for a in assets}
        evidence = [dict(evidence_id=e["evidence_id"], asset_key=asset_keys[e["asset_id"]],
                         record=encode(e)) for e in data["evidence"]]
        entities = [dict(entity_id=e["entity_id"], name=e["name"], type=e["type"],
                         aliases=e["aliases"], record=encode(e)) for e in data["entities"]]
        relations = [dict(r, conditions=encode(r["conditions"])) for r in data["relations"]]
        checks = (
            (_ASSETS, "assets", assets, len(assets)),
            (_EVIDENCE, "evidence", evidence, len(evidence)),
            (_ENTITIES, "entities", entities, len(entities)),
            (_CLAIMS, "relations", relations, sum(len(r["evidence_ids"]) for r in relations)),
        )
        for query, name, rows, expected_count in checks:
            count = tx.run(query, key=key, **{name: rows}).single(strict=True)["total"]
            require(count == expected_count, "Version conflict or incomplete import: " + name)
        return dict(version=version, replayed=False, delta=delta)

    def publish_baseline(self, dataset, version, relation_ids, *, reviewer, reason, ontology_version):
        """Operator-only approval of selected facts. Never expose as an MCP tool."""
        scope = self._scope(dataset)
        require(type(version) is int and version > 0, "Missing reviewed version")
        require(isinstance(relation_ids, list) and relation_ids and all(map(text, relation_ids))
                and len(set(relation_ids)) == len(relation_ids), "Expected unique relation IDs")
        require(all(map(text, [reviewer, reason, ontology_version])), "Missing review metadata")

        def publish(tx):
            current = tx.run(_LOCK, scope=scope, dataset=dataset).single(strict=True)
            require(current["ontology"] == "v0", "Use the ontology review workflow for this domain")
            require(current["head"] == version, "Review is for a stale snapshot")
            record = tx.run("""
                MATCH (v:EvoRevision {key:$key})-[:EVO_INCLUDES]->(c:EvoClaim)
                WHERE c.relation_id IN $ids
                  AND (c.status='candidate' OR (c.status='published' AND c.reviewer=$reviewer
                       AND c.reason=$reason AND c.ontology_version=$ontology))
                SET c.status='published', c.reviewer=$reviewer, c.reason=$reason,
                    c.ontology_version=$ontology,
                    c.reviewed_at=coalesce(c.reviewed_at, toString(datetime()))
                RETURN count(c) AS total
            """, key=f"{scope}:{version}", ids=relation_ids, reviewer=reviewer,
                reason=reason, ontology=ontology_version).single(strict=True)
            require(record["total"] == len(relation_ids), "Unknown relation or different approval")
            return dict(dataset=dataset, version=version, published=relation_ids)

        with self.driver.session(database=self.database) as session:
            return session.execute_write(publish)

    def facts(self, dataset, *, version=None, kind=None, source=None):
        """Only published facts. An explicit older version is for audit only."""
        return self._read(dataset, version, kind, source, False)

    def inspect(self, dataset, *, version=None, kind=None, source=None):
        """Operator view, includes unpublished candidates."""
        return self._read(dataset, version, kind, source, True)

    def _read(self, dataset, version, kind, source, inspect):
        require(version is None or (type(version) is int and version > 0), "Invalid version")
        with self.driver.session(database=self.database) as session:
            return session.execute_read(self._read_tx, dataset, version, kind, source, inspect)

    def _read_tx(self, tx, dataset, version=None, kind=None, source=None, inspect=False):
        """Read under the caller's transaction, including the domain lock during review."""
        result = tx.run(_READ, scope=self._scope(dataset), version=version,
                        kind=kind, source=source, inspect=inspect).single()
        require(result is not None, "Snapshot not found")
        rows = result["rows"]
        for row in rows:
            row.pop("key")
            for field in ("reviewer", "reason", "reviewed_at", "ontology_version"):
                row.setdefault(field, None)
            for prop in ("conditions", "source", "target"):
                row[prop] = json.loads(row[prop])
            row["evidence"] = [json.loads(e) for e in row["evidence"]]
            require(row["evidence_ids"] == [e["evidence_id"] for e in row["evidence"]],
                    "Incomplete graph evidence")
            row["source_entity_id"] = row["source"]["entity_id"]
            row["target_entity_id"] = row["target"]["entity_id"]
        output = dict(dataset=dataset, version=result["version"], digest=result["digest"],
                      historical=result["version"] != result["head"], relations=rows)
        if inspect:
            output["delta"] = json.loads(result["delta"])
        return output
