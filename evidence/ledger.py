"""Persist decision snapshots and review notices separately in a domain-bound SQLite index."""
import json
import sqlite3
from datetime import datetime, timezone

from graph_reasoning.snapshot import digest, encode, require
from .bundle import checked, norm


def _clauses(record, version):
    """Only count clauses actually evaluated and backed by cited evidence."""
    answer = record["assessment"]
    refs = {e["evidence_id"]: e for e in answer["evidence"]}
    keys = set()
    for clause in answer["data"]["standard"]["clauses"]:
        card = clause["card"]
        require(card["version"] == version and clause["evidence_ids"], "wrong clause version")
        for eid in clause["evidence_ids"]:
            row = refs.get(eid)
            require(row and row["role"] == "standard" and checked(row)
                    and row["fields"] == card and row["asset_version"] == version
                    and row["asset_id"] == "D5", "missing standard citation")
        keys.add((card["issuer"], card["standard_id"], card["clause"], card["item"], card["object_type"]))
    return keys


def _verify_change(change, previous, current):
    before, after = change["before"], change["after"]
    old, new = (r["decision"]["record"] for r in (previous, current))
    require(current["graph"].get("change") == change["event_id"] and
            current["decision"]["id"] != previous["decision"]["id"], "decision did not apply event")
    if change["kind"] == "standard":
        require(current["active_versions"].get("D5") == after and
                new["inputs"]["standard"]["version"] == after, "obsolete standard")
        old_keys = _clauses(old, before)
        new_keys = _clauses(new, after)
        expected = {f"{key[1]}@{before}/{key[2]}" for key in old_keys}
        targets = set(change["refs"].get("standard", []))
        require(old_keys and old_keys <= new_keys and (not targets or expected & targets),
                "target clause not evaluated")
    elif change["kind"] == "asset":
        old_ids = {e["evidence_id"] for e in old["assessment"]["evidence"]
                   if e["asset_id"] == "D4" and e["asset_version"] == before}
        require(after == "withdrawn" and "D4" not in current["active_versions"]
                and old_ids.intersection(change["refs"].get("evidence", []))
                and not any(e["asset_id"] == "D4" for e in new["assessment"]["evidence"]),
                "withdrawal not reflected")
    elif change["kind"] == "ontology":
        require(old["ontology_version"] == before and new["ontology_version"] == after
                and current["graph"]["ontology"] == after, "wrong ontology version")
    else:
        raise ValueError("unverified event kind")


def _time(value):
    dt = datetime.fromisoformat(value)
    require(dt.tzinfo is not None, "timezone required")
    return dt


def _index(report):
    record = report["decision"]["record"]
    dep = record["dependencies"]
    fields = dict(record["inputs"]["facts"])
    fields.update(record["assessment"]["data"]["scope"])
    fields.update(record["inputs"]["standard"])
    fields.update(record["inputs"]["business"])
    for k, val in fields.items():
        if val is not None:
            yield "field:" + k, encode(val)
    for key, values in (("evidence", dep["evidence_ids"]), ("relation", dep["relation_ids"]),
                        ("entity", dep["entity_ids"]), ("clause", dep["clauses"]),
                        ("ontology", [record["ontology_version"]])):
        for v in values:
            yield key, v
    for e in record["assessment"]["evidence"]:
        yield "asset", e["asset_id"] + "@" + e["asset_version"]
        if e["role"] == "standard":
            f = e["fields"]
            yield "standard", f["standard_id"] + "@" + f["version"] + "/" + f["clause"]


class Ledger:
    def __init__(self, path, domain="fixture"):
        require(domain in ("fixture", "public"), "unknown domain")
        self.domain = domain
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS reports(domain, id, body, PRIMARY KEY(domain,id));
        CREATE TABLE IF NOT EXISTS dependencies(domain, kind, value, id, PRIMARY KEY(domain,kind,value,id));
        CREATE TABLE IF NOT EXISTS events(domain, id, body, PRIMARY KEY(domain,id));
        CREATE TABLE IF NOT EXISTS notices(domain, event, report, body, PRIMARY KEY(domain,event,report));
        CREATE TABLE IF NOT EXISTS reviews(domain, event, report, body, PRIMARY KEY(domain,event,report));
        """)

    def close(self):
        self.db.close()

    def _save(self, report):
        rid = report["report_id"]
        saved = report["decision"]
        require(report["dataset"] == self.domain == saved["record"]["dataset"]
                and digest(saved["record"]) == saved["id"]
                and digest({k: v for k, v in report.items() if k != "report_id"}) == rid,
                "snapshot mismatch")
        _time(report["created"])
        self.db.execute("INSERT OR IGNORE INTO reports VALUES (?,?,?)", (self.domain, rid, encode(report)))
        self.db.executemany("INSERT OR IGNORE INTO dependencies VALUES (?,?,?,?)",
                            [(self.domain, k, v, rid) for k, v in _index(report)])

    def save(self, report):
        with self.db:
            self._save(report)

    def get(self, rid):
        row = self.db.execute("SELECT body FROM reports WHERE domain=? AND id=?", (self.domain, rid)).fetchone()
        require(row, "report outside index")
        return json.loads(row[0])

    def _find(self, k, v):
        return {row[0] for row in self.db.execute(
            "SELECT id FROM dependencies WHERE domain=? AND kind=? AND value=?", (self.domain, k, v))}

    def ingest(self, event, as_of):
        eid = event["event_id"]
        require(event["dataset"] == self.domain and
                digest({k: v for k, v in event.items() if k != "event_id"}) == eid, "invalid event")
        effective = _time(event["effective"])
        if effective > _time(as_of):
            return []
        with self.db:
            if not self.db.execute("INSERT OR IGNORE INTO events VALUES (?,?,?)",
                                   (self.domain, eid, encode(event))).rowcount:
                return []
            hits = {}
            for k, values in event["refs"].items():
                for value in values:
                    for rid in self._find(k, value):
                        hits.setdefault(rid, []).append(k + ":" + value)
            scope = event["scope"]
            if scope:
                groups = [self._find("field:" + k, encode(v)) for k, v in scope.items()]
                for rid in set.intersection(*groups):
                    hits.setdefault(rid, []).append("scope:" + encode(scope))
            notices = []
            for rid, reasons in sorted(hits.items()):
                original = self.get(rid)
                if _time(original["created"]) > _time(as_of):
                    continue
                notice = dict(event=eid, report=rid, prior=original["status"], reasons=sorted(reasons),
                              risk="reuse_only" if effective > _time(original["created"]) else "original_and_reuse",
                              state="needs_review")
                self.db.execute("INSERT INTO notices VALUES (?,?,?,?)",
                                (self.domain, eid, rid, encode(notice)))
                notices.append(notice)
            return notices

    def audit(self, event, rid):
        args = (self.domain, event, rid)
        notice = self.db.execute("SELECT body FROM notices WHERE domain=? AND event=? AND report=?", args).fetchone()
        require(notice, "unknown notice")
        review = self.db.execute("SELECT body FROM reviews WHERE domain=? AND event=? AND report=?", args).fetchone()
        change = self.db.execute("SELECT body FROM events WHERE domain=? AND id=?", args[:2]).fetchone()
        out = dict(notice=json.loads(notice[0]), original=self.get(rid), change=json.loads(change[0]))
        if review:
            out["review"] = json.loads(review[0])
            out["new"] = self.get(out["review"]["new_id"])
        return out

    def recheck(self, event, rid, authorization, task):
        """Trusted operator calls this with the newly loaded task, never a model-issued approval."""
        entry = self.audit(event, rid)
        require(authorization.get("approved") is True and authorization.get("event") == event
                and authorization.get("report") == rid and norm(authorization.get("operator"))
                and norm(authorization.get("reason")), "explicit human authorization required")
        if "review" in entry:
            return entry
        original = entry["original"]
        require(task.task_id == original["task_id"], "wrong task")
        change = entry["change"]
        args = task.recheck_inputs(change, original["decision"]["record"])
        new = task.run(args, full=True)
        require(new["report_id"] != rid and new["dataset"] == self.domain
                and new["knowledge"] != original["knowledge"], "updated task dependencies required")
        _verify_change(change, original, new)
        review = dict(authorization=authorization, new_id=new["report_id"], event_id=event,
                      applied_version=change["after"], snapshot=new["decision"]["record"]["snapshot"],
                      at=datetime.now(timezone.utc).isoformat(), state="rechecked_pending_signoff")
        with self.db:
            self._save(new)
            self.db.execute("INSERT INTO reviews VALUES (?,?,?,?)", (self.domain, event, rid, encode(review)))
        return self.audit(event, rid)
