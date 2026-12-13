"""Prepare the A2/B1 demo on the dedicated local test instance. Never exposed to MCP."""
import argparse
import json

from dotenv import dotenv_values

from graph_reasoning.store import GraphStore
from mcp_server.baseline import NAMESPACE, ROOT, SNAPSHOT, connect_test_db

RID = "rel-956745e211f63130bc8ce989"
EID = "ev-2eb91e713bc77bd29a5d7bc4"


def seed(store):
    if store.namespace != NAMESPACE:
        raise ValueError("Test namespace required")
    bundle = json.loads(SNAPSHOT.read_bytes())
    store.init_schema()
    imported = store.ingest(bundle)
    candidates = store.inspect("public", source="COL-MSB", kind="HAS_UNIT")["relations"]
    before = store.facts("public", source="COL-MSB", kind="HAS_UNIT")["relations"]
    if (imported["version"] != 1 or {row["target"]["name"] for row in candidates} != {"10", "12"}
            or any(row["relation_id"] != RID for row in before)):
        raise RuntimeError("Unexpected test baseline")
    if not before and not all(row["status"] == "candidate" for row in candidates):
        raise RuntimeError("Unexpected review state")
    store.publish_baseline("public", 1, [RID], reviewer="integration-test",
                           reason="Synthetic A2/B1 test only, N2 row 2", ontology_version="test-v1")
    after = store.facts("public", source="COL-MSB", kind="HAS_UNIT")["relations"]
    if (len(after) != 1 or after[0]["relation_id"] != RID or after[0]["target"]["name"] != "10"
            or after[0]["evidence_ids"] != [EID] or not store.ingest(bundle)["replayed"]):
        raise RuntimeError("Failed publication isolation or replay test")
    print("HAS_UNIT candidates:", len(candidates), "visible before:", len(before),
          "visible after:", len(after), "source:", EID, "replayed: true")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate-review", action="store_true", required=True)
    parser.parse_args()
    with connect_test_db(dotenv_values(ROOT / ".env")) as driver:
        seed(GraphStore(driver, namespace=NAMESPACE))
