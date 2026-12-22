"""Read-only callables for the A-group MCP wrapper."""
import json
import re

from .bundle import active, alias_index, checked, norm
from .semantic import SemanticUnavailable


def result(status, data, evidence=(), warnings=(), missing=()):
    rows = {e["evidence_id"]: e for e in evidence}
    warnings = list(warnings)
    if any(not checked(e) for e in rows.values()):
        warnings.append("含未复核证据，不得作为肯定结论的依据")
    return dict(status=status, data=data, evidence=list(rows.values()),
                warnings=list(dict.fromkeys(warnings)), missing_fields=sorted(set(missing)))


def compare(expected, actual):
    missing, conflicts, matches = [], [], {}
    for key, value in expected.items():
        current = actual.get(key)
        if current is None or current == "" or (isinstance(current, str) and not current.strip()):
            missing.append(key)
        elif type(current) != type(value) or current != value:
            conflicts.append(dict(field=key, expected=value, actual=current))
        else:
            matches[key] = value
    return missing, conflicts, matches


def score(query, text):
    q, t = norm(query), norm(text)
    if not q:
        return 1
    if q in t:
        return 100 + len(q)
    terms = re.findall(r"[A-Z0-9_-]+|[\u4e00-\u9fff]+", q)
    grams = {term[i:i+2] for term in terms if re.search("[\u4e00-\u9fff]", term)
             for i in range(len(term) - 1)}
    return sum(5 for term in terms if term in t) + sum(1 for g in grams if g in t)


class EvidenceTools:
    def __init__(self, bundle, semantic=None):
        self.bundle = bundle
        self.records = active(bundle)
        self.aliases = alias_index(bundle["aliases"])
        self.semantic = semantic

    def device_code(self, value):
        return self.aliases.get(norm(value), norm(value))

    @staticmethod
    def _document_text(e):
        return " ".join([e["excerpt"], e["asset_id"], json.dumps(e["fields"], ensure_ascii=False),
                         e["locator"].get("caption", ""), e["locator"].get("section", "")])

    def _semantic(self, query, texts, lexical):
        """Blend lexical ranks with embedding similarity. Failure falls back to lexical."""
        if self.semantic is None or not query:
            return lexical, None
        try:
            cosines = self.semantic.similarities(query, texts)
        except SemanticUnavailable:
            return lexical, "语义检索不可用，已退回关键词检索"
        ranks = []
        for base, cosine in zip(lexical, cosines):
            similarity = max(0.0, cosine)
            if not base and similarity < self.semantic.min_similarity:
                ranks.append(0)
            else:
                ranks.append(round(base + self.semantic.weight * similarity, 4))
        return ranks, None

    def search_documents(self, question="", asset_ids=None, missing_fields=None,
                         roles=None, limit=8):
        """Explicit scopes are allowlists. Missing fields select a targeted re-query."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit 应在 1 至 100 之间")
        if any(x is not None and not isinstance(x, list) for x in (asset_ids, roles, missing_fields)):
            raise ValueError("资料范围、角色和字段应为数组")
        query = self.device_code(question)
        candidates = []
        for e in self.records:
            if asset_ids is not None and e["asset_id"] not in asset_ids:
                continue
            if roles is not None and e["role"] not in roles:
                continue
            f = e["fields"]
            if missing_fields and not any(f.get(k) or k in f.get("conditions", {}) for k in missing_fields):
                continue
            candidates.append((e, self._document_text(e)))
        texts = [text for _, text in candidates]
        lexical = [score(query, text) for text in texts]
        ranks, warning = self._semantic(query, texts, lexical)
        hits = [(rank, e) for (e, _), rank in zip(candidates, ranks) if rank]
        hits.sort(key=lambda item: -item[0])
        rows = [e for _, e in hits[:limit]]
        found = {k for e in rows if checked(e) for k in missing_fields or []
                 if e["fields"].get(k) or k in e["fields"].get("conditions", {})}
        missing = set(missing_fields or []) - found
        status = "not_found" if not rows else ("pending" if missing or not any(map(checked, rows)) else "ok")
        return result(status, [{"evidence_id": e["evidence_id"], "score": n}
                               for n, e in hits[:limit]], rows, missing=missing,
                      warnings=[warning] if warning else [])

    def search_faultcase(self, device="", symptom="", aliases=None, model="", revision="", limit=5):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit 应在 1 至 100 之间")
        if aliases is not None and not isinstance(aliases, list):
            raise ValueError("aliases 应为数组")
        targets = {self.device_code(v) for v in [device] + (aliases or []) if norm(v)}
        candidates = []
        for e in self.records:
            if e["role"] != "fault":
                continue
            f = e["fields"]
            same = self.device_code(f["device"]) in targets
            lexical = score(symptom, f["symptom"]) if symptom else 0
            candidates.append((e, f, same, lexical))
        texts = [f["symptom"] for _, f, _, _ in candidates]
        lexical = [value for _, _, _, value in candidates]
        similarities, warning = self._semantic(symptom, texts, lexical)
        hits = []
        for (e, f, same, _), similarity in zip(candidates, similarities):
            if not same and not similarity:
                continue
            common = (["device"] if same else []) + (["symptom"] if similarity else [])
            differences = {}
            if targets and not same:
                differences["device"] = f["device"]
            for key, value in (("model", model), ("revision", revision)):
                if value and norm(f.get(key)) == norm(value):
                    common.append(key)
                elif value:
                    differences[key] = f.get(key)
            card = dict(fields=f, similarities=common, differences=differences,
                        evidence_ids=[e["evidence_id"]])
            hits.append((similarity + 200 * same, card, e))
        hits.sort(key=lambda h: -h[0])
        rows = [h[2] for h in hits[:limit]]
        status = "ok" if any(map(checked, rows)) else ("pending" if rows else "not_found")
        warnings = ["历史记录仅用于召回，不能证明本次适配"] if rows else []
        if warning:
            warnings.append(warning)
        return result(status, [h[1] for h in hits[:limit]], rows, warnings)

    def check_standard(self, object_type="", version="", item="", facts=None, standard_id=""):
        """Check a selected edition only. A scope difference is not a failed requirement."""
        facts = facts or {}
        if not isinstance(facts, dict):
            raise ValueError("facts 须为对象")
        inputs = dict(object_type=object_type, version=version, item=item)
        missing = [k for k, v in inputs.items() if not norm(v)]
        pool = [e for e in self.records if e["role"] == "standard"
                and (not item or e["fields"]["item"] == item)
                and (not standard_id or e["fields"]["standard_id"] == standard_id)]
        if not pool:
            return result("pending", [], warnings=["未收录该核对项的条款"], missing=missing + ["clause"])
        if not standard_id and len({e["fields"]["standard_id"] for e in pool}) > 1:
            missing.append("standard_id")
        if missing:
            return result("pending", [], pool, ["请明确核对范围"], missing)
        pool = [e for e in pool if e["fields"]["version"] == version]
        if not pool:
            return result("pending", [], warnings=["未收录所请求版次，禁止借用其他版本"],
                          missing=["standard_version"])
        rows, warnings = [], []
        for e in pool:
            card = e["fields"]
            absent, conflicts, matches = compare(card["scope"], facts)
            if object_type not in [card["object_type"]] + card.get("also_applies_to", []):
                conflicts.append(dict(field="object_type", expected=card["object_type"], actual=object_type))
            if not checked(e):
                state, absent = "pending", ["clause_review"]
            elif conflicts:
                state, absent = "not_applicable", []
            elif absent:
                state = "pending"
            else:
                absent, conflicts, met = compare(card["requires"], facts)
                matches.update(met)
                state = "conflict" if conflicts else ("pending" if absent else "applicable")
            missing.extend(absent)
            rows.append(dict(card=card, status=state, matched=matches, conflicts=conflicts,
                             missing_fields=absent, evidence_ids=[e["evidence_id"]]))
        status = next(s for s in ("conflict", "pending", "applicable", "not_applicable")
                      if any(row["status"] == s for row in rows))
        warnings.append("仅核对选定条款的资料条件，具体适用范围和最终合规由专业人员确认")
        return result(status, rows, pool, warnings, missing)
