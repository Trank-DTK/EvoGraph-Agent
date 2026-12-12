"""Parse trusted local extracts. No network, graph or model access."""
import csv
import hashlib
import io
import json
import re
import struct


LABELS = {
    "设备编号": "device", "型号": "model", "修订版": "revision", "现象": "symptom",
    "故障": "fault", "原因": "cause", "措施": "action", "候选件": "candidate",
    "原件": "part", "条件": "restrictions", "单元": "unit_id", "记录": "observation",
    "数量": "quantity", "单位": "unit", "脚注": "footnote", "出处": "reference",
}
COLUMNS = {
    "configuration": {"型号", "修订版", "原件"},
    "fitment": {"原件", "候选件", "型号", "修订版", "条件"},
    "observation": {"设备编号", "单元", "记录"},
}
MODALITIES = {"fault": "text", "document": "text", "standard": "text",
              "plate": "image", **dict.fromkeys(COLUMNS, "table")}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def required(obj, names):
    if not isinstance(obj, dict):
        raise ValueError("需要 JSON 对象")
    for key in names:
        if not isinstance(obj.get(key), str) or not obj[key].strip():
            raise ValueError("缺失或无效字段 " + key)


def read_local(folder, name):
    path = (folder / name).resolve()
    if folder not in path.parents:
        raise ValueError("资料路径超出清单目录")
    return path.read_bytes()


def sections(text, role):
    lines = text.splitlines()
    headings = []
    start = 0
    for i, line in enumerate(lines + ["# EOF"]):
        match = re.match(r"^(#{1,6})\s+(.+)", line)
        if not match:
            continue
        part = lines[start:i]
        if any(s.strip() and not s.startswith("#") for s in part):
            fields = {}
            for s in part:
                kv = re.split(r"[：:]", s, maxsplit=1)
                if len(kv) == 2 and kv[0].strip() in LABELS:
                    key = LABELS[kv[0].strip()]
                    if key in fields:
                        raise ValueError("同一章节字段重复，请拆分记录 " + key)
                    fields[key] = kv[1].strip()
            if role == "fault":
                required(fields, ("device", "symptom"))
            loc = {"section": " / ".join(h for _, h in headings),
                   "line_start": start + 1, "line_end": i}
            yield loc, "\n".join(part), fields
        level = len(match[1])
        headings = [(n, title) for n, title in headings if n < level]
        headings.append((level, match[2]))
        start = i


def column_name(index):
    name = ""
    while index:
        index, offset = divmod(index - 1, 26)
        name = chr(65 + offset) + name
    return name


def tables(text, role):
    rows = csv.reader(io.StringIO(text, newline=""), strict=True)
    header = [s.strip() for s in next(rows, [])]
    missing = COLUMNS[role].difference(header)
    if missing or len(set(header)) != len(header) or "" in header:
        raise ValueError("表头重复、空白或缺列 " + ", ".join(sorted(missing)))
    for row, cells in enumerate(rows, 2):
        if not cells:
            continue
        if len(cells) != len(header):
            raise ValueError("表格列数不一致，记录 %d" % row)
        raw = dict(zip(header, cells))
        fields = {LABELS.get(k, k): v.strip() for k, v in raw.items()}
        loc = {"row": row, "columns": {k: column_name(n) + str(row)
                                      for n, k in enumerate(header, 1)}, "cells": raw}
        if raw.get("原页"):
            loc["page"] = int(raw["原页"])
        if raw.get("图号"):
            loc["figure"] = raw["图号"]
        if role == "fitment":
            conditions = {}
            for item in fields["restrictions"].split(";"):
                if item.strip() in ("", "-"):
                    continue
                key, sep, val = item.partition("=")
                key, val = key.strip(), val.strip()
                if not sep or not key or not val or key in conditions or key in ("model", "revision"):
                    raise ValueError("条件须为不重复的 key=value")
                conditions[key] = val
            fields["conditions"] = conditions
        yield loc, " | ".join(k + "=" + v for k, v in raw.items()), fields


def plates(image, ocr, asset):
    if len(image) < 24 or not image.startswith(b"\x89PNG\r\n\x1a\n") or image[12:16] != b"IHDR":
        raise ValueError("铭牌请导出为 PNG")
    width, height = struct.unpack(">II", image[16:24])
    if (width, height) != (ocr.get("width"), ocr.get("height")) or sha(image) != ocr.get("image_sha256"):
        raise ValueError("OCR 与原图哈希或尺寸不一致")
    required(ocr, ["engine"])
    required(asset, ["caption"])
    edits = asset.get("reviewed_lines", {})
    lines = ocr.get("lines")
    if not isinstance(lines, list) or not lines:
        raise ValueError("缺少 OCR 行数据")
    if set(edits) - {str(i) for i in range(1, len(lines) + 1)}:
        raise ValueError("校正行不存在")
    labels = {"DEVICE": "device", "MODEL": "model", "REV": "revision", **LABELS}
    for i, line in enumerate(lines, 1):
        required(line, ["text"])
        x, y, right, bottom = line["box"]
        if not (0 <= x < right <= width and 0 <= y < bottom <= height):
            raise ValueError("OCR 区域越界")
        original = line["text"]
        value = edits.get(str(i), original)
        loc = {"box": line["box"], "image_size": [width, height], "line": i,
               "caption": asset["caption"], "engine": ocr["engine"], "ocr_text": original}
        if value != original:
            loc["corrected"] = value
        fields = {}
        pair = re.split(r"[\s：:]+", value.strip(), maxsplit=1)
        if len(pair) == 2 and pair[0].upper() in labels:
            fields[labels[pair[0].upper()]] = pair[1].strip()
        confidence = line.get("confidence")
        if confidence is not None:
            if not 0 <= confidence <= 1:
                raise ValueError("confidence 应在 0 到 1 之间")
            loc["confidence"] = confidence
        if re.search(r"[?？�]", value) or ((line.get("uncertain") or
                (confidence is not None and confidence < 0.9)) and str(i) not in edits):
            loc["pending"] = True
        yield loc, value, fields


def standards(text, version):
    cards = json.loads(text)
    if not isinstance(cards, list):
        raise ValueError("条款卡应为数组")
    seen = set()
    for index, card in enumerate(cards):
        required(card, ("issuer", "standard_id", "title", "version", "clause",
                        "object_type", "item", "text"))
        if card["version"] != version:
            raise ValueError("条款版次和资产版次不一致")
        extra = card.get("also_applies_to", [])
        if not isinstance(extra, list) or not all(isinstance(s, str) and s.strip() for s in extra):
            raise ValueError("扩展对象应为类型数组")
        key = (card["standard_id"], card["clause"])
        if key in seen:
            raise ValueError("同一版次条款重复")
        seen.add(key)
        for name in ("scope", "requires"):
            rules = card.get(name)
            if not isinstance(rules, dict) or not rules or not all(
                    k.strip() and (type(v) is bool or (isinstance(v, str) and v.strip()))
                    for k, v in rules.items()):
                raise ValueError("条款范围与要求须有显式布尔或文本条件")
        yield {"json_pointer": "/" + str(index), "clause": card["clause"]}, card["text"], card


def parse_asset(folder, spec):
    required(spec, ("file", "role", "asset_id", "version", "source_uri", "use"))
    role = spec["role"]
    if role not in MODALITIES:
        raise ValueError("不支持的资料角色 " + role)
    raw = read_local(folder, spec["file"])
    asset = dict(spec, modality=MODALITIES[role], content_hash=sha(raw))
    if role == "plate":
        required(spec, ["ocr"])
        sidecar = read_local(folder, spec["ocr"])
        asset["ocr_hash"] = sha(sidecar)
        records = plates(raw, json.loads(sidecar.decode("utf-8-sig")), spec)
    else:
        text = raw.decode("utf-8-sig")
        if role in COLUMNS:
            records = tables(text, role)
        elif role == "standard":
            records = standards(text, spec["version"])
        else:
            records = sections(text, role)
    parts = list(records)
    if not parts:
        raise ValueError("资产无可定位片段 " + spec["file"])
    return asset, parts
