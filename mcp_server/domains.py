"""Fixed, disjoint evidence scopes shared by the HTTP service and Skill builder."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = {
    "public": {"N1": "extract-1", "N2": "extract-1", "N3": "extract-1", "S1": "2024-10-01"},
    "fixture": {"D1": "1", "D2": "1", "D2-08": "1", "D2-09": "1", "D3": "1", "D4": "1", "D5": "T1"},
}
RELATIONS = {
    "public": ["HAS_HISTORY", "HAS_UNIT"],
    "fixture": ["HAS_MODEL", "CONFIGURED_WITH", "CONDITIONAL_ALTERNATIVE"],
}
PORT = {"public": 8001, "fixture": 8002}


def load_scope(raw: bytes, domain: str):
    allowed = VERSIONS[domain]
    bundle = json.loads(raw.decode("utf-8-sig"))
    if (bundle["schema"] != "evograph-c/0.3" or bundle["dataset"] != domain
            or bundle["active_versions"] != allowed
            or any(e["dataset"] != domain or e["asset_id"] not in allowed
                   for e in bundle["evidence"])):
        raise ValueError("Unexpected evidence domain or version")
    return bundle


def skill_config(domain: str):
    template = ROOT / "skills/maintenance-review/config.json"
    config = json.loads(template.read_text(encoding="utf-8-sig"))
    raw = (ROOT / f"docs/run/{domain}.json").read_bytes()
    bundle = load_scope(raw, domain)
    config.update(dataset=domain, asset_ids=list(VERSIONS[domain]), aliases=bundle["aliases"],
                  relations=list(RELATIONS[domain]), max_retries=1)
    if domain == "fixture":
        config.update(standard_id="TEST-01", version="T1", item="candidate_review")
    if not set(config["relations"]) <= {r["type"] for r in bundle["relations"]}:
        raise ValueError("Relation outside snapshot")
    if not any(e["role"] == "standard" and all(e["fields"].get(k) == config[k]
               for k in ("standard_id", "version", "item")) for e in bundle["evidence"]):
        raise ValueError("Standard outside snapshot")
    return config
