"""Operator CLI for B1. Paths and credentials never come from an agent."""
import argparse
import json
import os

from evidence.bundle import PROFILES, load
from .store import GraphStore


def parser():
    cli = argparse.ArgumentParser(prog="python -m graph_reasoning")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Create Neo4j constraints once")
    ingest = commands.add_parser("import")
    ingest.add_argument("snapshot")
    ingest.add_argument("--expected-version", type=int, default=0)
    for name in ("facts", "inspect"):
        read = commands.add_parser(name)
        read.add_argument("dataset", choices=PROFILES)
        read.add_argument("--version", type=int)
        read.add_argument("--source")
        read.add_argument("--kind")
    approve = commands.add_parser("approve", help="Record an explicit baseline review")
    approve.add_argument("dataset", choices=PROFILES)
    approve.add_argument("--version", type=int, required=True)
    approve.add_argument("--relation", action="append", required=True)
    approve.add_argument("--ontology", required=True)
    approve.add_argument("--reviewer", required=True)
    approve.add_argument("--reason", required=True)
    return cli


def dispatch(store, args):
    if args.command == "init":
        store.init_schema()
        return {"initialized": True}
    if args.command == "import":
        return store.ingest(load(args.snapshot), args.expected_version)
    if args.command == "approve":
        return store.publish_baseline(args.dataset, args.version, args.relation,
                                      reviewer=args.reviewer, reason=args.reason,
                                      ontology_version=args.ontology)
    read = store.inspect if args.command == "inspect" else store.facts
    return read(args.dataset, version=args.version, kind=args.kind, source=args.source)


def main():
    cli = parser()
    args = cli.parse_args()
    try:
        from neo4j import GraphDatabase
        from neo4j.exceptions import DriverError, Neo4jError
    except ImportError:
        cli.error("Install graph_reasoning/requirements.txt first")
    password = os.getenv("NEO4J_PASSWORD")
    if not password:
        cli.error("Set NEO4J_PASSWORD for the current process")
    auth = (os.getenv("NEO4J_USER", "neo4j"), password)
    uri = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
    try:
        with GraphDatabase.driver(uri, auth=auth) as driver:
            store = GraphStore(driver, os.getenv("NEO4J_DATABASE", "neo4j"))
            output = dispatch(store, args)
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
    except (DriverError, Neo4jError) as exc:
        cli.error(f"Neo4j {type(exc).__name__}: {getattr(exc, 'code', 'connection failed')}")
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
