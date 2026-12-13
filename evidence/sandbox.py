"""Session-local decision comparison on a private copy of a verified C snapshot."""
from copy import deepcopy

from graph_reasoning.snapshot import digest
from .bundle import norm
from .lineage import verified_index
from .review import _combine, _trace
from .tools import EvidenceTools


def _subset(facts, fields):
    return {k: facts[k] for k in fields if k in facts}


def _business(budget=None, price=None, in_stock=None):
    for n in (budget, price):
        if n is not None and (type(n) is not int or n < 0):
            raise ValueError("use nonnegative integer cents")
    if in_stock is not None and type(in_stock) is not bool:
        raise ValueError("in_stock must be boolean")
    conflicts, missing = [], []
    if budget is not None:
        if price is None:
            missing.append("price")
        elif price > budget:
            conflicts.append("over_budget")
    if in_stock is False:
        conflicts.append("out_of_stock")
    return dict(conflicts=conflicts, missing_fields=missing)


class Session:
    """Cache only within a fixed snapshot. An edit creates a new immutable history entry."""
    def __init__(self, pack, version, *, visible=None):
        self._pack = deepcopy(pack)
        verified_index(self._pack)
        if not isinstance(version, str) or not version.strip():
            raise ValueError("ontology version required")
        self._version = version
        self._visible = None if visible is None else frozenset(visible)
        if pack["dataset"] == "fixture" and version == "v1":
            baseline = {r["relation_id"] for r in pack["relations"]
                        if r["type"] != "CONDITIONAL_ALTERNATIVE"}
            self._visible = baseline if visible is None else baseline.intersection(self._visible)
        self._snapshot = digest(pack)
        self._tools = EvidenceTools(self._pack)
        self._cache, self._records, self._history_inputs = {}, {}, {}
        self._path_fields = {"model", "revision"}
        self._clause_fields = set()
        for edge in pack["relations"]:
            self._path_fields.update(edge["conditions"])
        for e in self._tools.records:
            if e["role"] == "standard":
                for key in ("scope", "requires"):
                    self._clause_fields.update(e["fields"][key])

    def decide(self, *, device, candidate="", symptom="", facts=None, standard=None, business=None):
        facts, standard, business = ({} if v is None else deepcopy(v)
                                     for v in (facts, standard, business))
        if not all(isinstance(v, dict) for v in (facts, standard, business)):
            raise ValueError("expected objects")
        if not all(isinstance(v, str) for v in (device, candidate, symptom)):
            raise ValueError("expected text")
        if set(facts) - self._path_fields - self._clause_fields - {"environment"}:
            raise ValueError("unknown decision field")
        if set(standard) - {"standard_id", "version", "item", "object_type"}:
            raise ValueError("unknown clause selector")
        inputs = dict(device=device, candidate=candidate, symptom=symptom, facts=facts,
                      standard=standard, business=business)
        computed, reused, stage_inputs = [], [], {}

        def stage(name, key, run):
            token = (name, digest(key))
            stage_inputs[name] = token[1]
            if token in self._cache:
                reused.append(name)
            else:
                self._cache[token] = run()
                computed.append(name)
            return self._cache[token], token

        policy, _ = stage("business", business, lambda: _business(**business))
        def history(**query):
            return stage("history", query, lambda: self._tools.search_faultcase(**query))[0]

        trace, t = stage("path", [device, candidate, symptom, _subset(facts, self._path_fields)],
                         lambda: _trace(self._pack, self._tools, device, candidate, symptom, facts,
                                        history_lookup=history, visible=self._visible))
        if "path" in reused:
            reused.append("history")
            stage_inputs["history"] = self._history_inputs[t]
        else:
            self._history_inputs[t] = stage_inputs["history"]
        check, c = stage("standard", [standard, _subset(facts, self._clause_fields)],
                         lambda: self._tools.check_standard(facts=facts, **standard))
        reply, _ = stage("assessment", [t, c], lambda: _combine(self._pack, self._tools, trace, check))
        missing = sorted(set(reply["missing_fields"] + policy["missing_fields"]))
        status = reply["status"]
        if policy["conflicts"]:
            status = "conflict"
        elif missing and status == "supported":
            status = "pending"
        data = reply["data"]
        ids = {e["evidence_id"] for e in reply["evidence"]}
        linked = [r for r in self._pack["relations"] if ids.intersection(r["evidence_ids"])]
        dependencies = dict(
            evidence_ids=sorted(ids),
            relation_ids=sorted(r["relation_id"] for r in linked),
            entity_ids=sorted({r[k] for r in linked for k in ("source_entity_id", "target_entity_id")}),
            clauses=[s["card"]["clause"] for s in data["standard"]["clauses"]])
        record = dict(snapshot=self._snapshot, ontology_version=self._version,
                      dataset=self._pack["dataset"], inputs=inputs, status=status,
                      business=policy, missing_fields=missing, assessment=reply,
                      dependencies=dependencies)
        key = digest(record)
        self._records[key] = record
        return dict(id=key, record=deepcopy(record), recomputed=computed, reused=reused,
                    stage_inputs=stage_inputs)

    @staticmethod
    def patched(tools, inputs, patch):
        args = deepcopy(inputs)
        if set(patch) - set(args):
            raise ValueError("unknown change")
        if ("device" in patch and
                tools.device_code(patch["device"]) != tools.device_code(args["device"])):
            # Do not carry observations or completion attestations across devices.
            args["facts"] = {}
        # A quote and availability belong to the selected candidate.
        if "candidate" in patch and norm(patch["candidate"]) != norm(args["candidate"]):
            for field in ("price", "in_stock"):
                args["business"].pop(field, None)
        for name, value in patch.items():
            if name in ("facts", "business", "standard"):
                if not isinstance(value, dict):
                    raise ValueError("expected an object patch")
                for field, v in value.items():
                    if v is None:
                        args[name].pop(field, None)
                    else:
                        args[name][field] = v
            else:
                args[name] = value
        return args

    def edit(self, key, **patch):
        original = self._records[key]
        args = self.patched(self._tools, original["inputs"], patch)
        edited = self.decide(**args)
        current = edited["record"]
        changes = {}
        for field, value in args.items():
            previous = original["inputs"][field]
            if digest(value) != digest(previous):
                changes[field] = dict(before=previous, after=value)
        old_refs = set(original["dependencies"]["evidence_ids"])
        new_refs = set(current["dependencies"]["evidence_ids"])
        edited["difference"] = deepcopy(dict(
            parent=key, changed_inputs=changes, previous_status=original["status"],
            current_status=current["status"], added_evidence=sorted(new_refs - old_refs),
            removed_evidence=sorted(old_refs - new_refs),
            previous_standard=original["assessment"]["data"]["standard"]["status"],
            current_standard=current["assessment"]["data"]["standard"]["status"]))
        return edited

    def compare(self, *keys):
        rows = []
        for key in keys:
            r = self._records[key]
            data = r["assessment"]["data"]
            rows.append(dict(id=key, status=r["status"], inputs=deepcopy(r["inputs"]),
                             path=[e["relation_id"] for e in data["path"]],
                             standard=data["standard"]["status"], missing=list(r["missing_fields"]),
                             conflicts=deepcopy(data["conflicts"] + r["business"]["conflicts"]),
                             evidence=list(r["dependencies"]["evidence_ids"])))
        return rows


def recall(records, before, after, old_version, new_version):
    """Rebuild original decisions for integrity, then recheck affected ones on the new snapshot."""
    from .impact import impact
    delta = impact(before, after)
    previous, current = Session(before, old_version), Session(after, new_version)
    changed = set(delta["changed_evidence"])
    output = []
    for saved in records:
        record = saved["record"]
        if digest(record) != saved["id"] or previous.decide(**record["inputs"])["id"] != saved["id"]:
            raise ValueError("decision or base snapshot mismatch")
        dep = record["dependencies"]
        scope = record["assessment"]["data"]["scope"]
        reasons = []
        if old_version != new_version:
            reasons.append("ontology_version")
        if before["aliases"] != after["aliases"]:
            reasons.append("aliases")
        reasons.extend(sorted(changed.intersection(dep["evidence_ids"])))
        for row in delta["relations"]:
            if (row["key"] in dep["relation_ids"] or
                    scope["device"] in row["before_devices"] + row["after_devices"]):
                reasons.append(row["key"])
        if delta["clauses"]:
            reasons.append("standard_mapping")
        # Newly supplied plates, history and gap evidence can change an empty search.
        for pack in (before, after):
            for e in pack["evidence"]:
                if e["evidence_id"] in changed and (e["role"] not in {"fitment", "configuration"}
                                                   or record["status"] == "pending"):
                    reasons.append(e["evidence_id"])
        if before["active_versions"] != after["active_versions"] and not changed:
            reasons.append("asset_versions")
        item = dict(previous_id=saved["id"], previous_status=record["status"],
                    snapshot=current._snapshot, ontology_version=new_version,
                    requires_review=bool(reasons), reasons=sorted(set(reasons)))
        if reasons:
            item["recheck"] = current.decide(**record["inputs"])
        output.append(item)
    return output
