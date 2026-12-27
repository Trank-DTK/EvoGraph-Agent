"""Opt-in public illustration search with bounded previews and source links."""
import ipaddress
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from time import monotonic
from typing import Literal
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .media import MIB, jpeg, picture
from .providers import data_url, settings


class Illustration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["page", "tavily", "commons"]
    term: str = Field(min_length=1, max_length=800, pattern=r"\S")
    consent: Literal[True]


def public_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.port not in (None, 443) or len(url) > 2048 or "\\" in url
            or any(ord(c) < 33 for c in url)):
        raise ValueError("Public HTTPS only")
    host = parsed.hostname.encode("idna").decode("ascii")
    if not host.isascii() or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789.-" for c in host):
        raise ValueError("Invalid host")
    if "." not in host or host.rstrip(".").endswith((".local", ".internal", ".localhost", ".lan")):
        raise ValueError("Invalid domain")
    return host


def fetch(url, image):
    limit = 4*MIB if image else 2*MIB
    deadline = monotonic()+12
    with httpx.Client(trust_env=False, timeout=5, follow_redirects=False, limits=httpx.Limits(max_keepalive_connections=0)) as client:
        for _ in range(3):
            host = public_url(url)
            addresses = [ipaddress.ip_address(r[4][0]) for r in
                         socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)]
            # Some desktop DNS proxies synthesize benchmark IPs for all public names.
            # Accept only fixed/locally configured HTTPS hosts in this mode. Still
            # verify the hostname by TLS, disable redirects, never trust a URL parameter.
            trusted = {"en.wikipedia.org", "zh.wikipedia.org", "commons.wikimedia.org",
                       "upload.wikimedia.org", "thumb.wikimedia.org"}
            trusted.update(v.strip().lower() for v in (settings().get("MEDIA_PROXY_HOSTS") or "").split(","))
            synthetic = host in trusted and all(ip in ipaddress.IPv4Network("198.18.0.0/15") for ip in addresses)
            if not addresses or (not synthetic and any(
                    not ip.is_global or ip.is_multicast or ip.is_reserved for ip in addresses)):
                raise ValueError("Non-public destination")
            # Pin validated IPv4. Preserve hostname for TLS, certificate verification and Host.
            pinned = httpx.URL(url).copy_with(host=str(addresses[0]))
            headers = {"Host": host, "Accept-Encoding": "identity", "User-Agent": "EvoGraph/1.0 (image preview)"}
            client.cookies.clear()
            with client.stream("GET", pinned, headers=headers, extensions={"sni_hostname": host}) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                mime = r.headers.get("content-type", "").split(";")[0].lower()
                if (mime not in ({"image/jpeg", "image/png", "image/webp"} if image else {"text/html"})
                        or r.headers.get("content-encoding", "identity").lower() != "identity"):
                    raise ValueError("Unsupported content")
                buf = bytearray()
                for chunk in r.iter_raw():
                    if len(buf) + len(chunk) > limit or monotonic() > deadline:
                        raise ValueError("Response too large or slow")
                    buf.extend(chunk)
                return bytes(buf), url
    raise ValueError("Too many redirects")


class Gallery(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []

    def handle_starttag(self, tag, attrs):
        if len(self.items) >= 60:
            return
        values = dict(attrs)
        if tag == "img" and values.get("src"):
            self.items.append((values["src"], values.get("alt") or "网页图片"))
        if tag == "meta" and values.get("property") == "og:image" and values.get("content"):
            self.items.insert(0, (values["content"], "网页首图"))


def candidates(source, term):
    if source == "page":
        html, page = fetch(term, False)
        parser = Gallery()
        parser.feed(html.decode("utf8", errors="replace"))
        return [(urljoin(page, url), title, page) for url, title in parser.items]
    with httpx.Client(trust_env=False, timeout=15, headers={"User-Agent": "EvoGraph/1.0 (local image search)"}) as c:
        if source == "tavily":
            key = settings().get("TAVILY_API_KEY")
            if not key:
                raise HTTPException(409, "请在 .env 填写 TAVILY_API_KEY。")
            r = c.post("https://api.tavily.com/search", headers={"Authorization": "Bearer " + key},
                       json={"query": term, "include_images": True, "include_image_descriptions": True,
                             "max_results": 4, "search_depth": "basic"})
            images = r.raise_for_status().json().get("images", [])
            return [(v["url"], v.get("description") or term, v["url"]) if isinstance(v, dict)
                    else (v, term, v) for v in images]
        params = dict(action="query", generator="search", gsrsearch=term + " filetype:bitmap",
                      gsrnamespace=6, gsrlimit=6, prop="imageinfo", iiprop="url", iiurlwidth=640, format="json")
        r = c.get("https://commons.wikimedia.org/w/api.php", params=params)
        pages = r.raise_for_status().json().get("query", {}).get("pages", {})
        return [(info.get("thumburl", info["url"]), page["title"], info["descriptionurl"])
                for page in pages.values() for info in page.get("imageinfo", [])]


def preview(item):
    url, title, source = item
    try:
        public_url(source)
        raw, final = fetch(url, True)
        image = picture(raw)
        if min(image.size) < 90:
            return None
        return dict(preview=data_url("image/jpeg", jpeg(image, 620)), title=title[:140],
                    image=final, source=source)
    except Exception:
        return None


def illustrate(body):
    try:
        items = candidates(body.source, body.term.strip())
        unique = {}
        for item in items:
            unique.setdefault(item[0], item)
        with ThreadPoolExecutor(max_workers=3) as pool:
            images = [i for i in pool.map(preview, list(unique.values())[:6]) if i]
        return {"images": images[:3]}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "未能取得公开图片。请检查网络、授权、检索服务或 HTTPS 地址。") from None


HEADING = re.compile(r"^#{1,5} ")
BOLD_HEADING = re.compile(r"^\*\*([^*]+)\*\*[：:]?$")
SENSITIVE = ("附件", "工单", "内部", "机密", "保密", "密码", "密钥", "凭据", "账号",
             "联系人", "电话", "身份证", "token", "password", "secret", "api key",
             "confidential", "internal")
# Only these constant search strings can leave the workbench. Never concatenate
# model text, names, identifiers or fragments from an attachment into a query.
PUBLIC_TOPICS = (
    (r"(?<![a-z])argo\s+commodore(?![a-z])", "Argo Commodore 事故"),
    (r"(?<![a-z])columbia(?![a-z])", "Columbia 事故"),
    (r"主?配电[板柜]|switchboard", "marine switchboard"),
    (r"断路器|circuit breaker", "marine circuit breaker"),
    (r"滑油|润滑油|lubricating oil", "marine engine lubrication"),
    (r"柴油机|船舶主机|船用主机|marine diesel", "marine diesel engine"),
    (r"发电机|generator", "marine generator"),
    (r"液压系统|hydraulics", "marine hydraulics"),
    (r"螺旋桨|propeller", "ship propeller"),
    (r"船舶火灾|机舱起火|ship fire", "ship fire"),
    (r"机舱|engine room", "ship engine room"),
    (r"油轮|油船|oil tanker", "oil tanker"),
    (r"集装箱船|container ship", "container ship"),
    (r"散货船|bulk carrier", "bulk carrier"),
    (r"客轮|客船|passenger ship", "passenger ship"),
    (r"船舶|轮船|\bship\b", "ship"),
)
MAX_SECTIONS = 2
MAX_IMAGES = 3

# Commons has few case-specific photos. Search for equipment in these two
# published examples, and label the results as illustrations in the UI.
COMMONS_QUERIES = {
    "Columbia 事故": "intitle:switchboard ship",
    "Argo Commodore 事故": 'intitle:"ship" "engine room"',
    "marine switchboard": "intitle:switchboard ship",
    "ship engine room": 'intitle:"ship" "engine room"',
}


def sections(answer):
    """Split an answer exactly like the browser renderer: every heading starts a section."""
    result, current, fence = [], None, None
    for raw in (answer or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if fence:
            current["lines"].append(line)
            if line.startswith(fence):
                fence = None
            continue
        if line.startswith(("```", "~~~")):
            if current is None:
                current = {"index": 0, "heading": "", "lines": []}
                result.append(current)
            current["lines"].append(line)
            fence = line[:3]
            continue
        bold = BOLD_HEADING.match(line)
        if HEADING.match(line) or bold:
            heading = bold[1] if bold else line.lstrip("#").strip()
            current = {"index": len(result), "heading": heading, "lines": []}
            result.append(current)
        elif current is None:
            current = {"index": 0, "heading": "", "lines": [line]}
            result.append(current)
        else:
            current["lines"].append(line)
    return result


def search_term(section):
    """Short public keyword from a section heading or first line. Never the full answer."""
    text = section["heading"] or next(iter(section["lines"]), "")
    if not text:
        return ""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+|[\w.+-]+@[\w.-]+", " ", text)
    text = text.casefold()
    if any(word in text for word in SENSITIVE) or re.search(r"\d{7,}", text):
        return ""
    return next((term for pattern, term in PUBLIC_TOPICS if re.search(pattern, text)), "")


def auto_source():
    return "tavily" if (settings().get("TAVILY_API_KEY") or "").strip() else "commons"


def auto_illustrate(answer, source=None):
    """Search at most two public keywords and return images grouped by answer section."""
    source = source or auto_source()
    secs = sections(answer)
    terms = {}
    for section in secs:
        term = search_term(section)
        if term:
            query = COMMONS_QUERIES.get(term, term) if source == "commons" else term
            terms.setdefault(query, (section["index"], term))
            if len(terms) == MAX_SECTIONS:
                break
    result = dict(source=source, status="empty", sections=[])
    if not terms:
        return result
    failed, total = False, 0
    for query, (index, term) in terms.items():
        try:
            items = candidates(source, query)
        except Exception:
            failed = True
            continue
        unique = {}
        for item in items:
            unique.setdefault(item[0], item)
        with ThreadPoolExecutor(max_workers=3) as pool:
            images = [i for i in pool.map(preview, list(unique.values())[:4]) if i]
        if not images:
            continue
        room = MAX_IMAGES - total
        group = images[:min(2, room)]
        result["sections"].append(dict(index=index, term=term, images=group))
        total += len(group)
        if total >= MAX_IMAGES:
            break
    if result["sections"]:
        result["status"] = "ok"
    elif failed:
        result["status"] = "unavailable"
    return result
