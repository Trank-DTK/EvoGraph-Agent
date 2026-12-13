"""Trusted local operator entry points. Never accept credentials from an agent."""
import argparse
import getpass
import json
import os

from evidence.bundle import PROFILES
from graph_reasoning.store import GraphStore
from .service import Evolution


def parser():
    cli = argparse.ArgumentParser(prog="python -m evolution")
    cli.add_argument("dataset", choices=PROFILES)
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    propose = commands.add_parser("propose")
    propose.add_argument("--base", required=True)
    propose.add_argument("--asset", action="append", required=True)
    compare = commands.add_parser("compare", help="Compare one claim and save only an eligible draft")
    compare.add_argument("--base", required=True)
    compare.add_argument("--asset", action="append", required=True)
    compare.add_argument("--bundle", required=True, help="Active evidence snapshot JSON")
    compare.add_argument("--case", required=True, help="JSON with inputs.standard and inputs.facts")
    commands.add_parser("event").add_argument("proposal_id")
    commands.add_parser("show").add_argument("proposal_id")
    review = commands.add_parser("review")
    review.add_argument("proposal_id")
    review.add_argument("decision", choices=("approve", "reject"))
    review.add_argument("--reason", required=True)
    apply = commands.add_parser("apply")
    apply.add_argument("proposal_id")
    apply.add_argument("--base", required=True)
    apply.add_argument("--review", required=True)
    commands.add_parser("ontology").add_argument("--version")
    return cli


def dispatch(store, args):
    role = {"review": "reviewer", "apply": "publisher"}.get(args.command, "proposer")
    service = Evolution(store, args.dataset, role=role, actor=getpass.getuser())
    if args.command == "init":
        service.init_schema()
        return {"initialized": True}
    if args.command == "propose":
        return service.propose_ontology_update(args.asset, args.base)
    if args.command == "compare":
        from evidence.bundle import load
        inputs = load(args.case).get("inputs", {})
        if not all(isinstance(inputs.get(key), dict) for key in ("standard", "facts")):
            raise ValueError("Expected inputs.standard and inputs.facts")
        return service.propose_compared_update(args.asset, args.base, bundle=load(args.bundle),
                                               standard=inputs["standard"], facts=inputs["facts"])
    if args.command == "event":
        return service.publication_event(args.proposal_id)
    if args.command == "show":
        return service.proposal(args.proposal_id)
    if args.command == "review":
        return service.review(args.proposal_id, args.decision, args.reason)
    if args.command == "apply":
        return service.apply_ontology_update(args.proposal_id, args.base, args.review)
    return service.ontology(args.version)


def main():
    cli = parser()
    args = cli.parse_args()
    try:
        from neo4j import GraphDatabase
        from neo4j.exceptions import DriverError, Neo4jError
    except ImportError:
        cli.error("Install graph_reasoning/requirements.txt first")
    if not os.getenv("NEO4J_PASSWORD"):
        cli.error("Set NEO4J_PASSWORD for the current process")
    auth = (os.getenv("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"])
    try:
        with GraphDatabase.driver(os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"), auth=auth) as driver:
            output = dispatch(GraphStore(driver, os.getenv("NEO4J_DATABASE", "neo4j")), args)
    except (ValueError, PermissionError) as exc:
        cli.error(str(exc))
    except (DriverError, Neo4jError) as exc:
        cli.error(f"Neo4j {type(exc).__name__}: {getattr(exc, 'code', 'connection failed')}")
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
