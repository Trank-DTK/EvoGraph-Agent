"""B2/B3 adapters. Network listeners are restricted to the two isolated test scopes."""
import argparse
import asyncio
from hashlib import sha256
import json
import re

from dotenv import dotenv_values
import uvicorn

from evolution.service import Evolution
from graph_reasoning.query import FITMENT, GraphReader
from graph_reasoning.snapshot import digest, prepare
from graph_reasoning.store import GraphStore
from .baseline import connect_test_db
from .domains import ROOT, load_scope
from .graph import create_graph_apps, require

RAW = (ROOT / "docs/run/fixture.json").read_bytes()
STATE = ROOT / "build/fixture-services.json"
PORTS = {"proposer": 8004, "reader": 8005}


class EvolutionAdapter:
    """Bind a trusted graph store and snapshot. Approval is never a tool."""
    def __init__(self, store, raw, dataset):
        self.store, self.domain = store, dataset
        self.snapshot = sha256(raw).hexdigest()
        self.digest = digest(prepare(load_scope(raw, dataset)))

    def service(self, context, role):
        require(context.role == role and context.dataset == self.domain
                and context.snapshot == self.snapshot and context.principal.strip())
        return Evolution(self.store, self.domain, role=role, actor=context.principal)

    async def propose_ontology_update(self, context, **params):
        service = self.service(context, "proposer")
        head = await asyncio.to_thread(self.store.facts, self.domain)
        require(head["digest"] == self.digest and not head["historical"])
        response = await asyncio.to_thread(service.propose_ontology_update, **params)
        if response["data"]["proposal_id"]:
            require(response["data"]["snapshot_digest"] == self.digest)
        return response

    async def apply_ontology_update(self, context, **params):
        service = self.service(context, "publisher")
        saved = await asyncio.to_thread(service.proposal, params["proposal_id"])
        require(saved["data"]["snapshot_digest"] == self.digest)
        # B2 checks actual approval, replay, domain head and base version under its write lock.
        response = await asyncio.to_thread(service.apply_ontology_update, **params)
        if response["status"] in {"pending", "rejected", "stale"}:
            response["data"] = dict(proposal_id=params["proposal_id"], affected_ids=[], replayed=False)
        return response


def fixture_app(store, role, token, audit):
    require(role in PORTS)
    if role == "reader":
        provider = GraphReader(store, RAW, allowed_relations=FITMENT)
    else:
        provider = EvolutionAdapter(store, RAW, "fixture")
    return create_graph_apps(RAW, "fixture", provider, {role: ("fixture-" + role, token)}, audit)[role]


def store_for(driver, role):
    namespaces = json.loads(STATE.read_text(encoding="utf8"))
    require(role in PORTS and namespaces["proposer"] != namespaces["reader"])
    ns = namespaces[role]
    require(re.fullmatch(r"a3_" + role + r"_[a-f0-9]{32}", ns))
    return GraphStore(driver, namespace=ns)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=PORTS)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    env = dotenv_values(ROOT / ".env")
    key = f"MCP_TRIAL_{args.role.upper()}_TOKEN"
    token = env.get(key)
    require(token and all(token != value for name, value in env.items() if name != key))
    with connect_test_db(env) as driver:
        store = store_for(driver, args.role)
        app = fixture_app(store, args.role, token, ROOT / f"logs/trial-{args.role}.jsonl")
        uvicorn.run(app, host=args.host, port=PORTS[args.role], access_log=False)
