"""Read-only retrieval checks on a standalone public extension."""
from collections import Counter

from evidence.bundle import build
from evidence.crosscheck import ROOT, require
from evidence.tools import EvidenceTools

MANIFEST = ROOT / "examples/public-marine/manifest.json"


def review_marine(pack):
    tools = EvidenceTools(pack)
    counts = Counter()
    rows = []
    require(pack["dataset"] == "public" and len(pack["assets"]) == len(pack["relations"]) == 10
            and all(r["type"] == "HAS_HISTORY" and r["status"] == "candidate" for r in pack["relations"]),
            "public marine scope")
    for asset in pack["assets"]:
        key = asset["asset_id"]
        name, = pack["aliases"]["SHIP-" + key]
        url = asset["source_uri"]
        require(asset["origin"] == key and url.lower().rstrip("/") ==
                "https://www.ntsb.gov/investigations/pages/" + key.lower() + ".aspx",
                "investigation URL mismatch")
        case = tools.search_faultcase(device=name)
        doc = tools.search_documents(question=key)
        require(case["status"] == doc["status"] == "ok"
                and len(case["evidence"]) == len(doc["evidence"]) == 1
                and case["evidence"] == doc["evidence"], "retrieval disagreement")
        hit = case["evidence"][0]
        fields = hit["fields"]
        require(hit["asset_id"] == key and hit["source_uri"] == url and name in hit["locator"]["section"]
                and fields["device"] == "SHIP-" + key and key in fields["reference"]
                and not {"candidate", "model", "revision", "part"}.intersection(fields),
                "wrong case or unsupported fitment")
        kind = asset["finding"]
        if kind == "unresolved":
            require("未确定" in fields["cause"], "unresolved source lost")
        elif kind == "control":
            require("蜡烛" in fields["cause"] and fields["fault"] == "非电气起火对照", "wrong control")
        else:
            require(kind == "probable", "unknown finding class")
        counts[kind] += 1
        rows.append(dict(investigation=key, vessel=name, finding=kind, evidence_id=hit["evidence_id"],
                         source_uri=url, version=hit["asset_version"], locator=hit["locator"]))
    require(counts == {"probable": 6, "unresolved": 3, "control": 1}, "unexpected sample scope")
    return dict(scope="independent public retrieval only", cases=len(rows), by_finding=dict(counts),
                lookups=2 * len(rows), records=rows)


def marine():
    return review_marine(build(MANIFEST))
