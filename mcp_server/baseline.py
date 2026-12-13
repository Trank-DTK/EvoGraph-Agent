"""Single-hop, public B1 acceptance service. Only exposes published facts in the test namespace."""
import argparse
import asyncio
from hashlib import sha256

from dotenv import dotenv_values
from neo4j import GraphDatabase
import uvicorn

from evidence.bundle import norm
from graph_reasoning.snapshot import digest, prepare
from graph_reasoning.store import GraphStore
from .domains import ROOT, load_scope
from .graph import create_graph_apps

URI = "bolt://127.0.0.1:17687"
NAMESPACE = "a2_b1_acceptance"
SNAPSHOT = ROOT / "docs/run/public.json"
WARNING = "隔离库模拟审核，只查公开快照已发布的单跳事实，不代表实际业务审批。"


def connect_test_db(env):
    password = env.get("B1_TEST_PASSWORD")
    if not password:
        raise ValueError("Configure B1_TEST_PASSWORD for the separate local test instance")
    return GraphDatabase.driver(URI, auth=("neo4j", password), connection_timeout=5,
                                connection_acquisition_timeout=8, max_transaction_retry_time=3)


class BaselineReader:
    def __init__(self, store, raw):
        bundle = load_scope(raw, "public")
        self.store = store
        self.snapshot = sha256(raw).hexdigest()
        prepared = prepare(bundle)
        self.digest = digest(prepared)
        self.entities = {e["entity_id"]: e for e in prepared["entities"]}
        self.edges = {r["relation_id"]: r for r in prepared["relations"]}
        self.aliases = {}
        for entity in prepared["entities"]:
            for key in [entity["name"], entity["entity_id"], *entity["aliases"]]:
                previous = self.aliases.setdefault(norm(key), entity["entity_id"])
                if previous != entity["entity_id"]:
                    raise ValueError("Ambiguous source alias")

    async def query_graph(self, context, *, start, target, relations, max_hops, facts):
        if (context.role != "reader" or context.dataset != "public"
                or context.snapshot != self.snapshot):
            raise PermissionError("Wrong evidence scope")
        if facts:
            raise ValueError("B1 does not evaluate conditions")
        source = self.aliases.get(norm(start))
        end = self.aliases.get(norm(target)) if target else None
        # One read transaction across all requested relation types, never inspect candidates.
        reply = await asyncio.to_thread(self.store.facts, "public", source=source or "__unknown__")
        if (reply["dataset"] != "public" or reply["historical"] or reply["digest"] != self.digest):
            raise ValueError("Active graph snapshot does not match the configured evidence")
        paths, sources, versions = [], {}, set()
        for row in reply["relations"]:
            if row["type"] not in relations or (target and row["target_entity_id"] != end):
                continue
            expected = self.edges[row["relation_id"]]
            if (row["status"] != "published" or row["source_entity_id"] != source
                    or any(row[side] != self.entities[row[side + "_entity_id"]] for side in ("source", "target"))
                    or row["conditions"] or not row["ontology_version"]
                    or any(row[k] != expected[k] for k in (
                        "type", "source_entity_id", "target_entity_id", "conditions", "evidence_ids"))):
                raise ValueError("Published relation does not match the source")
            versions.add(row["ontology_version"])
            sources.update({e["evidence_id"]: e for e in row["evidence"]})
            paths.append([dict(
                relation_id=row["relation_id"], type=row["type"], source=row["source"]["name"],
                target=row["target"]["name"], evidence_ids=row["evidence_ids"], conditions={},
                matched={}, status="published", ontology_version=row["ontology_version"],
            )])
        if len(versions) > 1:
            raise ValueError("Mixed ontology versions")
        data = dict(paths=paths, excluded=[], ontology_version=next(iter(versions), None),
                    graph_version=reply["version"], hop_limit=1)
        return dict(status="ok" if paths else "not_found", data=data, evidence=list(sources.values()),
                    warnings=[WARNING], missing_fields=[] if paths else ["published_relation"])


def create_reader(store, raw, token, audit):
    return create_graph_apps(raw, "public", BaselineReader(store, raw),
                             {"reader": ("b1-integration-test", token)}, audit)["reader"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    env = dotenv_values(ROOT / ".env")
    token = env.get("MCP_GRAPH_TOKEN")
    if not token or any(token == env.get(k) for k in ("MCP_PUBLIC_TOKEN", "MCP_TOKEN",
                                                       "MCP_FIXTURE_TOKEN", "B1_TEST_PASSWORD", "CHAT_API_KEY")):
        raise ValueError("Configure an independent MCP_GRAPH_TOKEN")
    with connect_test_db(env) as driver:
        driver.verify_connectivity()
        store = GraphStore(driver, namespace=NAMESPACE)
        app = create_reader(store, SNAPSHOT.read_bytes(), token, ROOT / "logs/graph.jsonl")
        uvicorn.run(app, host=args.host, port=8003, access_log=False)
