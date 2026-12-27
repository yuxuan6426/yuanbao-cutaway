"""Tencent Yuanbao SearchPro discovery and Wikimedia Commons public-domain admission."""
from __future__ import annotations

import datetime
import hashlib
import html
import json
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

USER_AGENT = "YuanbaoCutaway/1.1 (https://github.com/yuxuan6426/yuanbao-cutaway)"
SEARCHPRO_URL = "https://api.wsa.cloud.tencent.com/SearchPro"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
COMMONS_HOST = "commons.wikimedia.org"
UPLOAD_HOST = "upload.wikimedia.org"

ALLOWED_LICENSES = frozenset({"Public domain", "CC0", "CC0 1.0"})
MEDIA_EXT_RE = re.compile(r"\.(jpg|jpeg|png|webm|ogv|mp4)$", re.I)
TOKEN_RE = re.compile(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{2,}")
HTML_TAG_RE = re.compile(r"<[^>]+>")

MAX_FILE_BYTES = 65 * 1024 * 1024
MAX_CANDIDATES_PER_CUE = 4


def clean_text(raw: str) -> str:
    """Strip HTML tags and normalize whitespace from Commons metadata fields."""
    text = HTML_TAG_RE.sub(" ", raw or "")
    return " ".join(html.unescape(text).split())


def _extract_tokens(query: str) -> list[str]:
    return [tok for tok in TOKEN_RE.findall(query.lower()) if tok not in {"the", "and", "for", "with"}]


def _post_searchpro(query: str, cnt: int = 10, retries: int = 1) -> dict[str, Any]:
    api_key = os.environ.get("TENCENTCLOUD_WSA_APIKEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "Missing TENCENTCLOUD_WSA_APIKEY environment variable. "
            "Configure your Tencent Cloud SearchPro API key before running live retrieval."
        )

    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = requests.post(
                SEARCHPRO_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json={"Query": query, "Site": COMMONS_HOST, "Cnt": cnt},
                timeout=24,
                allow_redirects=False,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise
    assert last_exc is not None
    raise last_exc


def rank_pages(query: str, pages: list[Any] | None) -> list[tuple[int, str, str]]:
    """Filter SearchPro results to Wikimedia Commons media files and rank by entity token overlap."""
    tokens = _extract_tokens(query)
    has_ascii = bool(re.search(r"[a-z]", query.lower()))
    ranked: list[tuple[int, str, str]] = []
    seen_names: set[str] = set()

    for page in pages or []:
        entry = json.loads(page) if isinstance(page, str) else page
        if not isinstance(entry, dict):
            continue
        meta = entry.get("display") or {}
        url = (meta.get("url") or entry.get("url") or "").strip()
        raw_title = (meta.get("title") or entry.get("title") or "").strip()
        name = re.sub(r"^(?:File|文件):", "", raw_title)
        name = name.split(" - Wikimedia Commons")[0].strip()

        if urlparse(url).hostname != COMMONS_HOST:
            continue
        if not MEDIA_EXT_RE.search(name):
            continue
        norm_key = name.lower()
        if norm_key in seen_names:
            continue

        title_lower = name.lower()
        passage_lower = str(entry.get("passage") or "").lower()
        title_hits = sum(tok in title_lower for tok in tokens)
        passage_hits = sum(tok in passage_lower for tok in tokens)
        score = title_hits * 3 + (1 if passage_hits else 0)

        if title_hits > 0 or (not has_ascii and tokens and passage_hits > 0):
            seen_names.add(norm_key)
            ranked.append((score, name, url))

    return sorted(ranked, key=lambda item: (-item[0], item[1]))


def discover(query: str, cnt: int = 10) -> list[tuple[int, str, str]]:
    """Query Tencent Yuanbao SearchPro restricted to Wikimedia Commons media files."""
    payload = _post_searchpro(query, cnt=cnt)
    pages = (payload.get("Response") or {}).get("Pages") or []
    return rank_pages(query, pages)


def obtain(name: str, out: Path) -> dict[str, Any]:
    """Verify Public Domain / CC0 metadata on Wikimedia Commons, download, and fingerprint."""
    resp = requests.get(
        COMMONS_API,
        params={
            "action": "query",
            "titles": f"File:{name}",
            "prop": "imageinfo",
            "iiprop": "extmetadata|url|size",
            "format": "json",
        },
        headers={"User-Agent": USER_AGENT},
        timeout=18,
    )
    resp.raise_for_status()

    pages = (resp.json().get("query") or {}).get("pages") or {}
    if not pages:
        raise ValueError("missing metadata")
    page_data = next(iter(pages.values()))
    imageinfo = page_data.get("imageinfo")
    if not imageinfo:
        raise ValueError("missing imageinfo")

    info = imageinfo[0]
    extmeta = info.get("extmetadata") or {}
    license_name = ((extmeta.get("LicenseShortName") or {}).get("value") or "").strip()
    if license_name not in ALLOWED_LICENSES:
        raise ValueError(f"license: {license_name or 'unknown'}")

    url = (info.get("url") or "").split("?")[0]
    parsed = urlparse(url)
    expected_size = int(info.get("size") or 0)
    if (
        parsed.scheme != "https"
        or parsed.netloc != UPLOAD_HOST
        or expected_size <= 0
        or expected_size > MAX_FILE_BYTES
    ):
        raise ValueError("size or domain")

    with requests.get(
        url,
        headers={"User-Agent": USER_AGENT},
        timeout=32,
        stream=True,
        allow_redirects=False,
    ) as stream:
        if stream.status_code != 200:
            raise ValueError(f"download {stream.status_code}")
        buf = bytearray()
        for chunk in stream.iter_content(65536):
            buf.extend(chunk)
            if len(buf) > MAX_FILE_BYTES:
                raise ValueError("size")

    if len(buf) != expected_size:
        raise ValueError("incomplete")

    sha256 = hashlib.sha256(buf).hexdigest()
    ext = name.rsplit(".", 1)[1].lower()
    filename = f"{sha256[:16]}.{ext}"
    (Path(out) / filename).write_bytes(buf)

    artist = clean_text((extmeta.get("Artist") or {}).get("value") or "")
    return {
        "name": name,
        "sha256": sha256,
        "file": filename,
        "source": info.get("descriptionurl", ""),
        "url": url,
        "license": license_name,
        "artist": artist,
        "retrieved": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


def select(
    query: str,
    out: Path,
    used: set[str],
    errors: list[list[str]],
    max_candidates: int = MAX_CANDIDATES_PER_CUE,
) -> dict[str, Any] | None:
    """Pick the first verified, non-duplicate public-domain candidate for a cue query."""
    for _score, name, url in discover(query)[:max_candidates]:
        try:
            item = obtain(name, out)
            if item["sha256"] in used:
                errors.append([name, "duplicate sha256"])
                continue
            item.update(search_result=url, query=query)
            return item
        except Exception as exc:
            reason = str(exc)[:100] if isinstance(exc, ValueError) else type(exc).__name__
            errors.append([name, reason])
    return None
