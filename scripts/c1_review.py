"""Scope of the A-team confirmation in issue 7. Never an OEM or publication approval."""
from evidence.bundle import active, build

REVIEW = "https://github.com/Trank-DTK/EvoGraph-Agent/issues/7#issuecomment-7671450044"
BASE = "2c376badf7fe6b6496abab19254754bdf06b80a7"
N4_ID = "ev-7368536b7cc1934f9afcd22c"
N4_SHA = "d888b25fdaba14f2727800a2c306ed4875c4cac69d3725ee4dba6337f3ab30db"
SOURCES = {
    "N1": ("DCA00MM030", "https://www.ntsb.gov/investigations/Pages/DCA00MM030.aspx",
           "7e1ed4e42f862800a3856807fd2a3fd63aeeff4d51580c77b8997b5a4d540aa8"),
    "N2": ("NTSB/MAR-01/02", "https://www.ntsb.gov/investigations/AccidentReports/Reports/MAR0102.pdf#page=25",
           "b7cccf7034a2a17310fd7c138b5afd2b1757a8f913479373cd9130cb198f600e"),
}


def reviewed_sources(root, pack=None):
    """Rebuild the reviewed rows and prevent carrying confirmation into another edition."""
    original = build(root / "examples/public/manifest.json")
    for aid, expected in SOURCES.items():
        asset, = [a for a in original["assets"] if a["asset_id"] == aid]
        if (asset["origin"], asset["source_uri"], asset["content_hash"]) != expected or asset["version"] != "extract-1":
            raise ValueError("C1 reviewed source changed: " + aid)
        if pack is not None:
            assets = [a for a in pack["assets"] if a["asset_id"] == aid and a["version"] == "extract-1"]
            if assets != [asset] or pack["active_versions"].get(aid) != "extract-1":
                raise ValueError("C1 source metadata mismatch: " + aid)
    if pack is not None:
        def rows(bundle):
            return sorted((e for e in active(bundle) if e["asset_id"] in SOURCES), key=lambda e: e["evidence_id"])
        if rows(pack) != rows(original):
            raise ValueError("C1 source rows mismatch")
    return original
