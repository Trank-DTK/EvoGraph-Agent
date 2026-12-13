"""Optional source-level cross-check. Read user-supplied official archives, never download."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

from data_pipeline.parsers import sha
from scripts.ict_marine import build, require, verify


def check(folder):
    import pypdfium2 as pdf

    pack = build()
    verify(pack)
    for name, source in pack["sources"].items():
        require(sha((folder / name).read_bytes()) == source["sha256"], "original mismatch " + name)
    root = ET.parse(folder / "part111.xml")
    require(root.findtext("FDSYS/DATE") == "2024-10-01", "CFR edition")
    for card in pack["sections"]:
        section, = root.findall("." + card["source_xpath"])
        raw = " ".join("".join(section.itertext()).split())
        require(sha(raw.encode()) == card["text_sha256"], card["clause"])
    for name in ("y24.pdf", "y25.pdf"):
        doc = pdf.PdfDocument(folder / name)
        try:
            def text(number):
                page = doc[int(number) - 1]
                return " ".join(page.get_textpage().get_text_bounded().split())

            for row in pack["cases"]:
                if row["source"] != name:
                    continue
                body = text(row["page"])
                for key in ("case_id", "report", "vessel", "location", "date", "group", "issued", "damage"):
                    require(row[key] in body, row["case_id"] + " " + key)
                if row["finding"]:
                    require("PROBABLE CAUSE" in text(row["finding_page"]), "cause locator")
            for p in pack["photos"]:
                if p["source"] != name:
                    continue
                page = doc[p["page"] - 1]
                require("Source: Coast Guard" in text(p["page"]), "caption")
                image, = [o for o in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE])
                          if [round(x, 1) for x in o.get_bounds()] == p["box_pt"]]
                require(list(image.get_px_size()) == p["pixels"] and sha(bytes(image.get_data())) == p["sha256"],
                        "original JPEG " + p["file"])
        finally:
            doc.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    check(parser.parse_args().folder)
    print("Verified three archives, case fields, section text and JPEG streams.")
