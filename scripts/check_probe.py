"""One rollback-only Neo4j integration probe. No fixture data is committed."""
from getpass import getpass
import os
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[1]


def main():
    load_dotenv(ROOT / ".env")
    uri = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
    if uri not in {"bolt://127.0.0.1:7687", "bolt://localhost:7687"}:
        raise SystemExit("This probe is restricted to the local Bolt endpoint")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD") or getpass("Neo4j password: ")
    run = uuid4().hex
    query = ("MATCH (a:EvoGraphProbe {probe: $run})-[:PROBE_UNIT]->"
             "(b:EvoGraphProbe {probe: $run}) RETURN b.code AS code")
    with GraphDatabase.driver(uri, auth=(user, password), connection_timeout=5) as driver:
        print(driver.get_server_info().agent)
        with driver.session(database=os.getenv("NEO4J_DATABASE", "neo4j")) as session:
            tx = session.begin_transaction(timeout=10)
            try:
                tx.run("CREATE (:EvoGraphProbe {probe: $run})-[:PROBE_UNIT]->"
                       "(:EvoGraphProbe {probe: $run, code:'demo-01'})", run=run).consume()
                if tx.run(query, run=run).single(strict=True)["code"] != "demo-01":
                    raise RuntimeError("Isolated probe lookup failed")
            finally:
                tx.rollback()
            count = session.run("MATCH (n:EvoGraphProbe {probe: $run}) RETURN count(n) AS n",
                                run=run).single(strict=True)["n"]
            if count != 0:
                raise RuntimeError("Probe rollback check failed")
    print("Isolated relation found. Rollback verified, zero probe nodes left.")


if __name__ == "__main__":
    main()
