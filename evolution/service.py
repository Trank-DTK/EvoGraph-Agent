"""Server-bound ontology workflow. Only the host constructs a service with write roles."""
import json
import re
from datetime import datetime, timezone

from evidence.tools import result
from graph_reasoning.snapshot import digest, encode, require, text
from graph_reasoning.store import _LOCK
from .comparison import change_event, evaluate, prepare_inputs
from .inference import empty_schema, plan


def _time():
    return datetime.now(timezone.utc).isoformat()


def _draft(scope, base_version, schema, snapshot, assets):
    status, data, evidence, gaps = plan(snapshot, schema, assets)
    if not data:
        info = dict(proposal_id=None, base_version=base_version, classification=status,
                    changes=[], evidence_ids=[e["evidence_id"] for e in evidence])
        return result(status, info, evidence, warnings=gaps)
    data.update(base_version=base_version, dataset=snapshot["dataset"], asset_ids=assets,
                snapshot_version=snapshot["version"], snapshot_digest=snapshot["digest"])
    data["proposal_id"] = digest([scope, data])
    return result(status, data, evidence)


class Evolution:
    """Bind dataset, permissions and principal in trusted code, not tool arguments."""

    def __init__(self, store, dataset, *, role="proposer", actor=None):
        self.store = store
        self.dataset = dataset
        self.scope = store._scope(dataset)
        self.role = role
        self.actor = actor

    def _authorize(self, role):
        if role != self.role or (role != "proposer" and not text(self.actor)):
            raise PermissionError("Requires an authenticated " + role)

    def init_schema(self):
        self.store.init_schema()
        with self.store.driver.session(database=self.store.database) as session:
            for label in ("EvoProposal", "EvoReview", "EvoOntology"):
                session.run(f"CREATE CONSTRAINT {label}_key IF NOT EXISTS "
                            f"FOR (n:{label}) REQUIRE n.key IS UNIQUE").consume()

    def _write(self, action):
        def locked(tx):
            state = tx.run(_LOCK, scope=self.scope, dataset=self.dataset).single(strict=True)
            require(state["head"] > 0, "Import a B1 snapshot first")
            return action(tx, state)
        with self.store.driver.session(database=self.store.database) as session:
            return session.execute_write(locked)

    def _ontology(self, tx, version):
        if version == "v0":
            return {"version": "v0", "schema": empty_schema(), "changes": []}
        row = tx.run("""
            MATCH (d:EvoDomain {scope:$scope})-[:EVO_VERSION]->(v:EvoOntology)
            WHERE v.version=coalesce($version,d.ontology)
            RETURN v.document AS doc
        """, scope=self.scope, version=version).single()
        require(row is not None, "Ontology not found")
        return json.loads(row["doc"])

    def ontology(self, version=None):
        with self.store.driver.session(database=self.store.database) as session:
            return session.execute_read(self._ontology, version)

    def _proposal(self, tx, pid):
        row = tx.run("""
            MATCH (:EvoDomain {scope:$scope})-[:EVO_PROPOSED]->(p:EvoProposal {key:$pid})
            OPTIONAL MATCH (p)-->(r:EvoReview)
            RETURN p.document AS doc, p.state AS state, r.document AS review,
                   properties(p)['receipt'] AS receipt
        """, scope=self.scope, pid=pid).single()
        require(row is not None, "Proposal not found in this dataset")
        return self._verified(pid, row)

    def _verified(self, pid, row):
        doc = json.loads(row["doc"])
        data = doc["data"]
        unsigned = {k: v for k, v in data.items() if k != "proposal_id"}
        require(pid == data["proposal_id"] == digest([self.scope, unsigned])
                and data["evidence_digest"] == digest(doc["evidence"]), "Proposal changed")
        review = json.loads(row["review"]) if row["review"] else None
        if review:
            signed = {k: v for k, v in review.items() if k != "review_record_id"}
            require(review["proposal_id"] == pid and review["review_record_id"] == digest(signed),
                    "Review changed")
        receipt = json.loads(row["receipt"]) if row["receipt"] else None
        expected = "pending"
        if review:
            expected = {"approve": "approved", "reject": "rejected"}.get(review["decision"])
        if receipt is not None:
            require(expected == "approved" and receipt["proposal_id"] == pid
                    and receipt["review_record_id"] == review["review_record_id"]
                    and receipt["publisher"] != review["reviewer"], "Invalid publication receipt")
            expected = "applied"
        require(expected and row["state"] == expected, "Inconsistent proposal state")
        return dict(state=row["state"], data=data, evidence=doc["evidence"], review=review,
                    receipt=receipt)

    def proposal(self, proposal_id):
        with self.store.driver.session(database=self.store.database) as session:
            return session.execute_read(self._proposal, proposal_id)

    def proposals(self):
        """Return this domain's history, including proposals from non-UI clients."""
        def read(tx):
            state = tx.run("""
                MATCH (d:EvoDomain {scope:$scope})
                RETURN coalesce(properties(d)['ontology'], 'v0') AS version
            """, scope=self.scope).single(strict=True)
            rows = tx.run("""
                MATCH (:EvoDomain {scope:$scope})-[:EVO_PROPOSED]->(p:EvoProposal)
                OPTIONAL MATCH (p)-[:EVO_DECISION]->(r:EvoReview)
                RETURN p.key AS pid, p.document AS doc, p.state AS state, r.document AS review,
                       properties(p)['receipt'] AS receipt, toString(p.created_at) AS created,
                       properties(p)['creator'] AS creator, properties(p)['title'] AS title
                ORDER BY p.created_at DESC, p.key
            """, scope=self.scope)
            return state["version"], [dict(self._verified(r["pid"], r), created=r["created"],
                                           creator=r["creator"], title=r["title"]) for r in rows]
        with self.store.driver.session(database=self.store.database) as session:
            return session.execute_read(read)

    def _current_draft(self, tx, version, assets, comparison=None):
        snapshot = self.store._read_tx(tx, self.dataset, inspect=True)
        schema = self._ontology(tx, version)["schema"]
        response = _draft(self.scope, version, schema, snapshot, assets)
        if comparison is None:
            return response
        data = response["data"]
        if data["proposal_id"] != comparison["draft_id"]:
            return result("stale", {"proposal_id": None})
        report = evaluate(schema, snapshot, data, comparison)
        if not report["selected"]:
            return result("pending", dict(proposal_id=None, comparison=report),
                          response["evidence"], warnings=[report["reason"]])
        data["comparison"] = report
        del data["proposal_id"]
        data["proposal_id"] = digest([self.scope, data])
        return response

    def propose_ontology_update(self, asset_ids, base_version):
        return self._propose(asset_ids, base_version)

    def propose_compared_update(self, asset_ids, base_version, *, bundle, standard, facts,
                                generate=None, judge=None):
        """Trusted host entry. Compare one supported claim without changing the B2 MCP contract."""
        self._authorize("proposer")
        assets = self._assets(asset_ids, base_version)
        snapshot = self.store.inspect(self.dataset)
        schema = self.ontology(base_version)["schema"]
        draft = _draft(self.scope, base_version, schema, snapshot, assets)
        if not draft["data"]["proposal_id"]:
            return draft
        if len(draft["data"]["facts"]) != 1:
            return result("pending", {"proposal_id": None}, warnings=["Select a single claim for comparison"])
        # Never call a model inside a retryable Neo4j transaction.
        inputs = prepare_inputs(draft, schema, bundle, standard, facts, generate=generate, judge=judge)
        return self._propose(assets, base_version, inputs)

    def publication_event(self, proposal_id):
        return change_event(self.proposal(proposal_id))

    @staticmethod
    def _assets(asset_ids, base_version):
        require(isinstance(asset_ids, list) and asset_ids and all(map(text, asset_ids)),
                "Expected a nonempty array of asset IDs")
        require(text(base_version) and re.fullmatch(r"v(0|[1-9][0-9]*)", base_version),
                "Expected an ontology version such as v1")
        return sorted(set(asset_ids))

    def submit(self, asset_ids, base_version, *, snapshot_version, title):
        """Local operator submission. The graph supplies all facts and evidence."""
        require(text(self.actor) and text(title), "Missing submission details")
        return self._propose(asset_ids, base_version, snapshot_version=snapshot_version, title=title)

    def _propose(self, asset_ids, base_version, comparison=None, *, snapshot_version=None, title=None):
        self._authorize("proposer")
        assets = self._assets(asset_ids, base_version)

        def propose(tx, state):
            require(state["ontology"] == base_version, "Stale ontology base")
            if snapshot_version is not None:
                require(state["head"] == snapshot_version, "Stale snapshot")
            response = self._current_draft(tx, base_version, assets, comparison)
            pid = response["data"]["proposal_id"]
            if pid and title:
                supported = {e["asset_id"] for e in response["evidence"]}
                require(set(assets) <= supported, "Stale selection")
            if pid:
                saved = tx.run("""
                    MATCH (d:EvoDomain {scope:$scope})
                    MERGE (p:EvoProposal {key:$pid})
                    ON CREATE SET p.document=$doc, p.state='pending', p.created_at=datetime(),
                                  p.creator=$creator, p.title=$title
                    MERGE (d)-[:EVO_PROPOSED]->(p)
                    RETURN p.state AS state
                """, scope=self.scope, pid=pid, doc=encode(response), title=title,
                    creator=self.actor if title else None).single(strict=True)
                response["data"]["state"] = saved["state"]
            return response
        return self._write(propose)

    @staticmethod
    def _stale(state, data):
        return (data["snapshot_version"] != state["head"]
                or data["base_version"] != state["ontology"])

    def review(self, proposal_id, decision, reason):
        """Independent operator action; never register as an agent tool."""
        self._authorize("reviewer")
        require(decision in ("approve", "reject") and text(reason), "Missing decision or reason")

        def record(tx, state):
            entry = self._proposal(tx, proposal_id)
            previous = entry["review"]
            if previous:
                require((previous["reviewer"], previous["decision"], previous["reason"])
                        == (self.actor, decision, reason), "Review is immutable")
                return previous
            require(not self._stale(state, entry["data"]), "Stale proposal")
            data = entry["data"]
            inputs = data["comparison"]["inputs"] if "comparison" in data else None
            fresh = self._current_draft(tx, data["base_version"], data["asset_ids"], inputs)
            require(fresh["data"]["proposal_id"] == proposal_id, "Stale proposal")
            review = dict(proposal_id=proposal_id, reviewer=self.actor, reason=reason,
                          decision=decision, reviewed_at=_time())
            review["review_record_id"] = digest(review)
            tx.run("""
                MATCH (p:EvoProposal {key:$pid})
                CREATE (p)-[:EVO_DECISION]->(:EvoReview {key:$rid, document:$doc})
                SET p.state=$state
            """, pid=proposal_id, rid=review["review_record_id"], doc=encode(review),
                state="approved" if decision == "approve" else "rejected").consume()
            return review
        return self._write(record)

    def apply_ontology_update(self, proposal_id, base_version, review_record_id):
        self._authorize("publisher")
        require(all(map(text, [proposal_id, base_version, review_record_id])), "Missing publication inputs")

        def publish(tx, state):
            entry = self._proposal(tx, proposal_id)
            data, review = entry["data"], entry["review"]
            if data["base_version"] != base_version:
                return result("stale", {})
            if not review:
                return result("pending", {}, missing=["review_record_id"])
            if review["review_record_id"] != review_record_id:
                raise PermissionError("Review does not belong to this proposal")
            if review["decision"] == "approve" and review["reviewer"] == self.actor:
                raise PermissionError("Reviewer and publisher must be different principals")
            if entry["state"] == "applied":
                return result("applied", dict(entry["receipt"], replayed=True))
            if entry["state"] != "approved" or review["decision"] != "approve":
                return result("rejected", {})
            if self._stale(state, data):
                return result("stale", {})
            # Recompute using current claims and active citations under the B1 write lock.
            inputs = data["comparison"]["inputs"] if "comparison" in data else None
            fresh = self._current_draft(tx, base_version, data["asset_ids"], inputs)
            if fresh["data"]["proposal_id"] != proposal_id:
                return result("stale", {})
            return self._commit(tx, data, review)
        return self._write(publish)

    def _commit(self, tx, data, review):
        pid = data["proposal_id"]
        version = data["base_version"]
        ids = [f["relation_id"] for f in data["facts"] if f["status"] == "candidate"]
        if data["changes"]:
            version = "v" + str(int(version[1:]) + 1)
        receipt = dict(proposal_id=pid, ontology_version=version, affected_ids=ids,
                       snapshot_version=data["snapshot_version"], replayed=False,
                       review_record_id=review["review_record_id"], publisher=self.actor,
                       applied_at=_time())
        if data["changes"]:
            document = dict(version=version, base_version=data["base_version"],
                            schema=data["schema"], changes=data["changes"], publication=receipt)
            tx.run("""
                MATCH (d:EvoDomain {scope:$scope})-[:EVO_PROPOSED]->(p:EvoProposal {key:$pid})
                CREATE (d)-[:EVO_VERSION]->(v:EvoOntology {
                    key:$key, version:$version, document:$doc
                })-[:EVO_FROM]->(p)
                SET d.ontology=$version
            """, scope=self.scope, pid=pid, key=self.scope + ":" + version,
                version=version, doc=encode(document)).consume()
        count = tx.run("""
            MATCH (v:EvoRevision {key:$key})-[:EVO_INCLUDES]->(c:EvoClaim)
            WHERE c.relation_id IN $ids AND c.status='candidate'
            SET c.status='published', c.ontology_version=$version, c.reviewer=$reviewer,
                c.reason=$reason, c.reviewed_at=$at, c.proposal_id=$pid, c.review_record_id=$rid
            RETURN count(c) AS total
        """, key=self.scope + ":" + str(data["snapshot_version"]), ids=ids,
            reviewer=review["reviewer"], at=review["reviewed_at"], reason=review["reason"],
            pid=pid, rid=review["review_record_id"], version=version).single(strict=True)["total"]
        require(count == len(ids), "Claim set changed during publication")
        tx.run("""
            MATCH (p:EvoProposal {key:$pid}) SET p.state='applied', p.receipt=$receipt
        """, pid=pid, receipt=encode(receipt)).consume()
        return result("applied", receipt)
