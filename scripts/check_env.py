"""A01 Windows preflight. Run from the project virtual environment."""

import argparse
import getpass
import importlib
import os
import socket
import sys
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError


def check_packages():
    if sys.version_info[:2] != (3, 11):
        raise RuntimeError("Use the project's Python 3.11 environment")
    print(f"Python {sys.version.split()[0]}: {sys.executable}")
    for package in ("fastapi", "uvicorn", "mcp", "fastmcp", "neo4j", "openai"):
        importlib.import_module(package)
        print(f"  {package} {version(package)}")


def check_nexent():
    base = os.getenv("NEXENT_URL", "http://localhost:3000").rstrip("/")
    with httpx.Client(timeout=8, trust_env=False, follow_redirects=True) as client:
        for path in ("/", "/api/user/service_health"):
            response = client.get(base + path)
            response.raise_for_status()
            if path != "/" and response.json().get("message") != "Auth service is available":
                raise RuntimeError("Unexpected authentication service response")
            print(f"  GET {path} -> {response.status_code}")


def check_neo4j(authenticate):
    uri = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
    address = urlsplit(uri)
    if not address.hostname:
        raise ValueError("Missing Neo4j host")
    with socket.create_connection((address.hostname, address.port or 7687), timeout=5):
        print("  Bolt port reachable")
    if not authenticate:
        print("  Authentication skipped. Use --check-db for a read-only query.")
        return
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD") or getpass.getpass("Neo4j password: ")
    database = os.getenv("NEO4J_DATABASE", "neo4j")
    with GraphDatabase.driver(uri, auth=(user, password), connection_timeout=5) as driver:
        with driver.session(database=database) as session:
            record = session.run("RETURN 1 AS ok").single(strict=True)
            if record["ok"] != 1:
                raise RuntimeError("Unexpected database result")
            print("  Authenticated read-only query passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-db", action="store_true", help="Authenticate and run RETURN 1")
    parser.add_argument("--packages-only", action="store_true", help="Skip external services")
    args = parser.parse_args()
    if args.packages_only and args.check_db:
        parser.error("--packages-only and --check-db cannot be combined")
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    checks = [("Python dependencies", check_packages)]
    if not args.packages_only:
        checks.extend([
            ("Nexent", check_nexent),
            ("Neo4j", lambda: check_neo4j(args.check_db)),
        ])
    failed = False
    for name, check in checks:
        try:
            check()
            print(f"[OK] {name}")
        except (ImportError, OSError, RuntimeError, ValueError, httpx.HTTPError,
                Neo4jError, DriverError) as exc:
            failed = True
            reason = type(exc).__name__
            if isinstance(exc, httpx.HTTPStatusError):
                reason = f"HTTP {exc.response.status_code}"
            elif isinstance(exc, RuntimeError):
                reason = str(exc)
            print(f"[FAIL] {name}: {reason}", file=sys.stderr)

    if not args.packages_only:
        for group in ("CHAT", "EMBEDDING", "VISION"):
            fields = [f"{group}_{suffix}" for suffix in ("API_BASE_URL", "API_KEY", "MODEL")]
            missing = [name for name in fields if not os.getenv(name, "").strip()]
            state = "fields present" if not missing else "missing " + ", ".join(missing)
            print(f"[INFO] {group}: {state} (no API call)")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
