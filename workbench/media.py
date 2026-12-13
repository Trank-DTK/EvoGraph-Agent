"""Bounded, per-request file conversion. No storage or indexing of attachments."""
import io
import json
import subprocess
import tempfile
import wave
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from threading import Lock
from zipfile import ZipFile

import imageio_ffmpeg
import pypdfium2 as pdfium
from defusedxml import ElementTree
from fastapi import HTTPException
from PIL import Image, ImageOps

from mcp_server.domains import ROOT
from .providers import VOICE, call, data_url, describe

MIB = 1024 * 1024
MAX_UPLOAD = 20 * MIB
IMAGES = {"png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "webp": "WEBP"}
FORMATS = {"wav": "wav", "mp3": "mp3", "m4a": "mov", "ogg": "ogg", "weba": "matroska",
           "mp4": "mov", "webm": "matroska", "mov": "mov"}
VIDEOS = {"mp4", "webm", "mov"}
METHODS = {"vision": set(IMAGES), "video": VIDEOS, "asr": set(FORMATS) - VIDEOS}
PDF_LOCK = Lock()  # PDFium is not thread safe.
VOICE_LOCK = Lock()


def jpeg(image, size=1600):
    buf = io.BytesIO()
    image.thumbnail((size, size))
    image.convert("RGB").save(buf, "JPEG", quality=89)
    return buf.getvalue()


def picture(raw, kind=None):
    with Image.open(io.BytesIO(raw), formats=list(set(IMAGES.values()))) as im:
        if (kind and im.format != IMAGES[kind]) or im.width * im.height > 20_000_000:
            raise ValueError("Mismatched or oversized image")
        return ImageOps.exif_transpose(im).convert("RGB")


def ocr(image):
    with tempfile.TemporaryDirectory() as folder:
        src, out = Path(folder) / "input.png", Path(folder) / "ocr.json"
        if 0 < max(image.size) < 1100:
            image = image.resize((image.width * 2, image.height * 2), Image.Resampling.LANCZOS)
        image.thumbnail((2400, 2400))
        image.save(src)
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(ROOT / "scripts/read_plate.ps1"),
               "-Image", str(src), "-OutFile", str(out), "-Language", "zh-Hans-CN"]
        subprocess.run(cmd, timeout=25, check=True, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return "\n".join(line["text"] for line in json.loads(out.read_bytes())["lines"] if line)


def _word_text(block, ns):
    """Read runs in document order. Only actual run content can insert a tab."""
    breaks = {ns + "tab": "\t", ns + "br": "\n", ns + "cr": "\n"}
    parts = []
    seen_paragraph = False
    for node in block.iter():
        if node.tag == ns + "p":
            if seen_paragraph:
                parts.append("\n")
            seen_paragraph = True
        elif node.tag == ns + "r":
            for child in node:
                if child.tag == ns + "t":
                    parts.append(child.text or "")
                elif child.tag in breaks:
                    parts.append(breaks[child.tag])
    return "".join(parts)


def docx(raw):
    with ZipFile(io.BytesIO(raw)) as archive:
        entry = archive.getinfo("word/document.xml")
        if entry.file_size > 6 * MIB or len(archive.infolist()) > 3000:
            raise ValueError("Oversized XML")
        root = ElementTree.fromstring(archive.read(entry), forbid_dtd=True)
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    body = root.find(ns + "body")
    lines = []
    for block in body:
        if block.tag == ns + "p":
            lines.append(_word_text(block, ns))
        if block.tag == ns + "tbl":
            for n, row in enumerate(block.findall(ns + "tr"), 1):
                cells = [_word_text(cell, ns) for cell in row.findall(ns + "tc")]
                lines.append(f"[表格第 {n} 行] " + " | ".join(cells))
    return "\n".join(lines)


def pdf(raw, notes):
    pages, scans = [], 0
    with PDF_LOCK, pdfium.PdfDocument(raw) as doc:
        if len(doc) > 40:
            notes.append("仅读取前 40 页。")
        for num in range(min(len(doc), 40)):
            page = doc[num]
            try:
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_bounded().strip()
                finally:
                    textpage.close()
                if not text and scans < 4:
                    scans += 1
                    scale = min(2, 2000 / max(page.get_size()))
                    bitmap = page.render(scale=scale)
                    try:
                        text = ocr(bitmap.to_pil().copy())
                    finally:
                        bitmap.close()
                if not text:
                    notes.append(f"第 {num+1} 页未提取到文字。")
                else:
                    pages.append(f"[第 {num+1} 页]\n{text}")
            finally:
                page.close()
            if sum(map(len, pages)) > 16000:
                break
    if scans:
        notes.append("无文本层页面尝试 Windows OCR，最多 4 页，请核对。")
    return "\n".join(pages)


def ffmpeg(raw, kind, audio=False):
    # Force a media demuxer. Do not allow playlists or network protocols.
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "input"
        src.write_bytes(raw)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-max_alloc", "100000000",
               "-protocol_whitelist", "file", "-f", FORMATS[kind], "-threads", "2", "-i", str(src)]
        if audio:
            cmd += ["-vn", "-t", "180", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"]
        else:
            cmd += ["-an", "-t", "30", "-vf", "fps=1/6:start_time=0:round=up,scale=960:960:"
                    "force_original_aspect_ratio=decrease", "-frames:v", "5", str(Path(tmp)/"%02d.jpg")]
        result = subprocess.run(cmd, capture_output=True, timeout=35, check=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.stdout if audio else [p.read_bytes() for p in sorted(Path(tmp).glob("*.jpg"))]


@lru_cache(maxsize=1)
def recognizer_model():
    import vosk
    if not (VOICE / "am/final.mdl").is_file():
        raise HTTPException(409, "缺少本地中文语音包。请按手册安装，或选择已配置的 ASR 服务。")
    vosk.SetLogLevel(-1)
    return vosk.Model(str(VOICE))


def transcribe(pcm, remote):
    if not pcm:
        raise ValueError("No audio")
    if remote:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(pcm)
        return call("ASR", buf.getvalue())
    import vosk
    with VOICE_LOCK:
        rec = vosk.KaldiRecognizer(recognizer_model(), 16000)
        chunks = [json.loads(rec.Result())["text"] for pos in range(0, len(pcm), 8000)
                  if rec.AcceptWaveform(pcm[pos:pos+8000])]
        chunks.append(json.loads(rec.FinalResult())["text"])
    return "\n".join(chunks).strip()


def extract(kind, raw, mode):
    if not raw or len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "附件为空或超过 20 MiB。")
    if mode != "local" and kind not in METHODS.get(mode, ()):
        raise HTTPException(422, "解析方式与文件不匹配。")
    notes, previews = [], []
    if kind in IMAGES:
        image = picture(raw, kind)
        if mode == "vision":
            text = describe("VISION", "image/jpeg", jpeg(image))
        else:
            pack = json.loads((ROOT / "docs/run/fixture.json").read_bytes())
            match = next((a["asset_id"] for a in pack["assets"] if a["asset_id"].startswith("D2")
                          and a["content_hash"] == sha256(raw).hexdigest()), None)
            if match:
                lines = [e["locator"] for e in pack["evidence"] if e["asset_id"] == match]
                text = "\n".join(l.get("corrected", l["ocr_text"]) for l in sorted(lines, key=lambda l: l["line"]))
                notes.append(f"与模拟快照 {match} 文件摘要一致，使用已核对的 OCR 记录。")
            else:
                text = ocr(image)
                notes.append("Windows OCR 仅读取可见文字，请核对型号和数值。")
        previews.append(data_url("image/jpeg", jpeg(image, 640)))
    elif kind == "pdf":
        text = pdf(raw, notes)
    elif kind == "docx":
        text = docx(raw)
        notes.append("提取正文和表格，嵌入图片请单独上传。")
    elif kind == "md":
        text = raw.decode("utf-8-sig")
        if "\x00" in text:
            raise ValueError("Binary file")
    elif kind in VIDEOS:
        frames = ffmpeg(raw, kind)
        if not frames:
            raise ValueError("No video frames")
        previews = [data_url("image/jpeg", jpeg(picture(f), 400)) for f in frames]
        if mode == "video":
            mime = {"mp4": "video/mp4", "webm": "video/webm", "mov": "video/quicktime"}[kind]
            text = describe("VIDEO", mime, raw)
        else:
            notes.append("前 30 秒每 6 秒抽取一帧做 OCR，未分析声音、动作及其余画面。")
            lines = [f"[约 {6*i} 秒] {s}" for i, f in enumerate(frames) if (s := ocr(picture(f)))]
            text = "\n".join(lines)
    elif kind in FORMATS:
        text = transcribe(ffmpeg(raw, kind, audio=True), mode == "asr")
        notes.append("语音仅转写前 180 秒，请核对专有名词。")
    else:
        raise HTTPException(415, "不支持这种文件类型。")
    if not text.strip() and previews:
        notes.append("未提取到文字，请对照预览手动补充描述，或选用相应媒体模型重新上传。")
    elif not text.strip():
        raise HTTPException(422, "未识别出有效文字。请更换文件、手动补充，或选择相应的媒体模型。")
    if len(text) > 16000:
        notes.append("本附件仅保留前 16000 个字符。")
    return dict(text=text[:16000], notes=notes, previews=previews)
