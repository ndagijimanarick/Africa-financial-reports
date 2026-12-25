#!/usr/bin/env python3
"""
Robust downloader for country reports from africanfinancials.com (set COUNTRY_NAME/COUNTRY_CODE below).

Why this version:
- The country listing pages can hit Cloudflare 403 around deeper pagination.
- The company pages are more reliable and expose document links (often with ?doctype=...).
- So this script discovers the target country's companies, crawls each company page, extracts document
  pages, fetches the Google Drive file ID, and downloads the files.

Default behavior (per your request):
- Country: set by COUNTRY_NAME / COUNTRY_CODE
- Period: Fiscal Year (FY) only
- Include all report types
- Download files + save metadata CSV

Requirements:
    pip install requests beautifulsoup4

Run:
    python download_rwanda_reports.py
"""

from __future__ import annotations

import csv
import os
import re
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# =========================
# CONFIG
# =========================
BASE_URL = "https://africanfinancials.com"

# Set the target country here.
# Examples:
#   COUNTRY_NAME = "Rwanda"; COUNTRY_CODE = "rw"
#   COUNTRY_NAME = "Kenya";  COUNTRY_CODE = "ke"
COUNTRY_NAME = "Zimbabwe"
COUNTRY_CODE = "zw"  # used in /company/{code}-... and /document/{code}-... URLs

COUNTRY_COMPANIES_URL = f"{BASE_URL}/african-listed-companies/?wpv-tax-country={COUNTRY_CODE}"
COUNTRY_LISTING_URL = f"{BASE_URL}/{COUNTRY_NAME.lower()}-listed-company-documents/"  # fallback source

PERIOD_FILTER = "FY"  # "FY" for fiscal year only, or None for all periods
INCLUDE_ALL_REPORT_TYPES = True
REPORT_TYPE_FILTER = None  # used only when INCLUDE_ALL_REPORT_TYPES=False

DOWNLOAD_FILES = True
OUTPUT_DIR = Path(r"G:\openzimbabwe")
SKIP_EXISTING = True

# Safety/perf
MAX_COMPANY_PAGES = None  # e.g. 2 for testing
MAX_LISTING_PAGES = None  # fallback source
TIMEOUT = 60
SLEEP_BETWEEN_REQUESTS_SEC = 1.0
MAX_RETRIES = 5
RETRY_BACKOFF_SEC = 3.0

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://africanfinancials.com/",
    "Connection": "keep-alive",
}


@dataclass
class ReportRecord:
    country: str
    company: str
    title: str
    report_type: str
    year: str
    period: str
    published: str
    source_page: str
    document_page_url: str
    download_url: str
    local_path: str
    status: str


def safe_name(text: str, max_len: int = 160) -> str:
    text = (text or "").strip()
    text = re.sub(r'[\\/:*?"<>|]+', "_", text)
    text = re.sub(r"\s+", " ", text).strip()
    return (text[:max_len].rstrip(" .") or "unknown")                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             


def normalize_space(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    return s
                                                                                                                                                                                                                                                                                                                                                                                                                                                                    

def get_with_retries(session: requests.Session, url: str, **kwargs) -> requests.Response:
    last_exc = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = session.get(url, timeout=TIMEOUT, allow_redirects=True, **kwargs)
            if resp.status_code in {403, 429, 500, 502, 503, 504}:
                last_exc = RuntimeError(f"HTTP {resp.status_code} for {url}")
                wait = RETRY_BACKOFF_SEC * attempt
                print(f"  ! HTTP {resp.status_code} (attempt {attempt}/{MAX_RETRIES}) {url}")
                print(f"    retrying in {wait:.1f}s...")
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp
        except Exception as e:
            last_exc = e
            if attempt >= MAX_RETRIES:
                break
            wait = RETRY_BACKOFF_SEC * attempt
            print(f"  ! Request error (attempt {attempt}/{MAX_RETRIES}) for {url}: {e}")
            print(f"    retrying in {wait:.1f}s...")
            time.sleep(wait)
    raise RuntimeError(f"Failed to fetch {url}: {last_exc}")


def get_soup(session: requests.Session, url: str) -> BeautifulSoup:
    resp = get_with_retries(session, url)
    return BeautifulSoup(resp.text, "html.parser")


def extract_company_links(session: requests.Session) -> list[dict]:
    company_marker = f"/company/{COUNTRY_CODE}-"
    companies = []
    seen = set()

    def add_company(name: str, url: str) -> bool:
        url = urljoin(BASE_URL, url.strip())
        if company_marker not in url:
            return False
        if not url.endswith("/"):
            url += "/"
        if url in seen:
            return False
        seen.add(url)
        companies.append({"name": normalize_space(name) or url.rstrip("/").split("/")[-1].upper(), "url": url})
        return True

    def parse_page(soup: BeautifulSoup) -> int:
        added = 0
        for a in soup.select(f'a[href*="{company_marker}"]'):
            href = (a.get("href") or "").strip()
            name = normalize_space(a.get_text(" ", strip=True))
            if href and add_company(name, href):
                added += 1
        return added

    def detect_last_page(soup: BeautifulSoup) -> int:
        max_page = 1
        for a in soup.select("a[href]"):
            href = a.get("href", "")
            if f"wpv-tax-country={COUNTRY_CODE}" not in href:
                continue
            m = re.search(r"/page/(\d+)/", href)
            if m:
                max_page = max(max_page, int(m.group(1)))
            txt = normalize_space(a.get_text(" ", strip=True))
            if txt.isdigit():
                max_page = max(max_page, int(txt))
        return max_page

    # Source A: country-filtered company list pages (best when available)
    try:
        first = get_soup(session, COUNTRY_COMPANIES_URL)
        last_page = detect_last_page(first)
        print(f"Country company list pages detected: {last_page}")
        for page_num in range(1, last_page + 1):
            if page_num == 1:
                soup = first
            else:
                page_url = f"{BASE_URL}/african-listed-companies/page/{page_num}/?wpv-tax-country={COUNTRY_CODE}"
                try:
                    soup = get_soup(session, page_url)
                except Exception as e:
                    print(f"  ! Could not read company list page {page_num}: {e}")
                    break
            added = parse_page(soup)
            print(f"  [company list page {page_num}] +{added} companies")
            if page_num < last_page:
                time.sleep(SLEEP_BETWEEN_REQUESTS_SEC)
    except Exception as e:
        print(f"  ! Company list scan failed: {e}")

    # Source B: company sitemap (reliable fallback; catches companies missed due to 403 pagination)
    try:
        resp = get_with_retries(session, f"{BASE_URL}/company-sitemap.xml")
        urls = re.findall(r"<loc>(https://africanfinancials\.com/company/" + re.escape(COUNTRY_CODE) + r"-[^<]+)</loc>", resp.text)
        added = 0
        for url in urls:
            slug = url.rstrip("/").split("/")[-1]
            name_guess = slug.upper()
            if add_company(name_guess, url):
                added += 1
        print(f"  [company sitemap] +{added} companies")
    except Exception as e:
        print(f"  ! Company sitemap fallback failed: {e}")

    # Try to enrich names by visiting company pages only when name is guessed from slug (optional lightweight)
    # (skip to keep scan fast; document pages will provide company names anyway)

    return companies


def extract_doc_links_from_html(html: str, base_url: str) -> list[str]:
    # Catches /document/{code}-... with optional query (?doctype=...)
    doc_marker = f"/document/{COUNTRY_CODE}-"
    urls = re.findall(rf'https?://africanfinancials\.com{re.escape(doc_marker)}[^"\'\s<>]+', html, flags=re.IGNORECASE)
    # Also relative links
    rels = re.findall(rf'href=["\']({re.escape(doc_marker)}[^"\']+)["\']', html, flags=re.IGNORECASE)
    for r in rels:
        urls.append(urljoin(base_url, r))
    # Normalize & dedupe while preserving order
    out = []
    seen = set()
    for u in urls:
        u = u.replace("&amp;", "&").strip()
        # remove fragment
        u = u.split("#")[0]
        if not u:
            continue
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def detect_company_last_page(soup: BeautifulSoup, company_url: str) -> int:
    max_page = 1
    for a in soup.select("a[href]"):
        href = a.get("href", "")
        if company_url.rstrip("/") not in href:
            continue
        m = re.search(r"/page/(\d+)/?", href)
        if m:
            max_page = max(max_page, int(m.group(1)))
        txt = normalize_space(a.get_text(" ", strip=True))
        if txt.isdigit():
            max_page = max(max_page, int(txt))
    return max_page


def iter_company_pages(session: requests.Session, company: dict) -> Iterable[tuple[int, str, BeautifulSoup, str]]:
    first = get_soup(session, company["url"])
    last_page = detect_company_last_page(first, company["url"])
    if MAX_COMPANY_PAGES is not None:
        last_page = min(last_page, MAX_COMPANY_PAGES)
    # yield first page
    html = str(first)
    yield 1, company["url"], first, html
    for page_num in range(2, last_page + 1):
        url = urljoin(company["url"], f"page/{page_num}/")
        soup = get_soup(session, url)
        yield page_num, url, soup, str(soup)
        time.sleep(SLEEP_BETWEEN_REQUESTS_SEC)


def extract_drive_file_id(page_html: str, soup: BeautifulSoup) -> str:
    iframe = soup.select_one('iframe[src*="drive.google.com/file/d/"]')
    if iframe and iframe.get("src"):
        m = re.search(r"/file/d/([a-zA-Z0-9_-]+)", iframe["src"])
        if m:
            return m.group(1)
    m = re.search(r"https://drive\.google\.com/file/d/([a-zA-Z0-9_-]+)", page_html)
    if m:
        return m.group(1)
    return ""


def extract_direct_file_url(page_html: str, soup: BeautifulSoup, page_url: str) -> str:
    # Fallback for pages that host files directly (non-Google Drive)
    candidates = []
    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        if not href:
            continue
        full = urljoin(page_url, href)
        low = full.lower()
        text = normalize_space(a.get_text(" ", strip=True)).lower()
        if any(low.endswith(ext) or f".{ext.strip('.')}" in low for ext in [".pdf", ".xlsx", ".xls", ".doc", ".docx", ".zip"]):
            score = 0
            if "download" in low or "download" in text:
                score += 3
            if "wp-content/uploads" in low:
                score += 2
            if low.endswith(".pdf"):
                score += 1
            candidates.append((score, full))
    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        return candidates[0][1]

    # Regex fallback
    m = re.search(r'https?://[^\s"\']+\.(?:pdf|xlsx|xls|docx|doc|zip)(?:\?[^\s"\']*)?', page_html, re.IGNORECASE)
    if m:
        return m.group(0)
    return ""


def extract_detail_metadata(soup: BeautifulSoup) -> dict:
    meta = {
        "company": "",
        "title": "",
        "report_type": "",
        "year": "",
        "period": "",
        "published": "",
        "country": COUNTRY_NAME,
    }
    h1 = soup.find("h1")
    if h1:
        meta["title"] = normalize_space(h1.get_text(" ", strip=True))
    company_a = soup.select_one(f'a[href*="/company/{COUNTRY_CODE}-"]')
    if company_a:
        meta["company"] = normalize_space(company_a.get_text(" ", strip=True))

    for a in soup.select("a[href]"):
        href = a.get("href", "")
        txt = normalize_space(a.get_text(" ", strip=True))
        if not txt:
            continue
        if "/document-type/" in href and not meta["report_type"]:
            meta["report_type"] = txt
        elif "/doc-year/" in href and not meta["year"]:
            meta["year"] = txt
        elif "/document-period/" in href and not meta["period"]:
            meta["period"] = txt
        elif "/tax-country/" in href:
            meta["country"] = txt

    page_text = normalize_space(soup.get_text(" | ", strip=True))
    m_pub = re.search(r"Published On:\s*([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})", page_text)
    if not m_pub:
        m_pub = re.search(r"Published:\s*([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})", page_text)
    if m_pub:
        meta["published"] = m_pub.group(1)

    title = meta["title"] or ""
    if not meta["year"]:
        m = re.search(r"\b(20\d{2})\b", title)
        if m:
            meta["year"] = m.group(1)
    if not meta["period"]:
        m = re.search(r"\b(Q1|Q2|Q3|Q4|HY|FY)\b", title, re.IGNORECASE)
        if m:
            meta["period"] = m.group(1).upper()
        elif re.search(r"annual|abridged", f"{title} {meta['report_type']}", re.IGNORECASE):
            meta["period"] = "FY"
    if not meta["report_type"]:
        # Infer common types
        t = title.lower()
        for name in ["Annual Report", "Interim Report", "Abridged Report", "Quarterly Report", "Presentation", "Prospectus", "Circular"]:
            if name.lower().replace(" report", "") in t or name.lower() in t:
                meta["report_type"] = name if name.endswith("s") else name
                break
        if not meta["report_type"]:
            meta["report_type"] = "Report"
    return meta


def build_drive_download_url(file_id: str) -> str:
    return f"https://drive.google.com/uc?export=download&id={file_id}"


def guess_filename_from_response(resp: requests.Response, fallback_name: str) -> str:
    cd = resp.headers.get("Content-Disposition", "") or ""
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd, re.IGNORECASE)
    if m:
        name = os.path.basename(m.group(1).strip())
        name = safe_name(name)
        if name:
            return name
    ctype = (resp.headers.get("Content-Type") or "").lower().split(";")[0].strip()
    ext_map = {
        "application/pdf": ".pdf",
        "application/vnd.ms-excel": ".xls",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
        "application/msword": ".doc",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
        "text/csv": ".csv",
        "application/zip": ".zip",
        "application/octet-stream": ".pdf",
    }
    ext = ext_map.get(ctype, "")
    name = safe_name(fallback_name)
    if ext and not name.lower().endswith(ext):
        name += ext
    if not os.path.splitext(name)[1]:
        name += ".bin"
    return name


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    i = 1
    while True:
        cand = path.with_name(f"{stem}_{i}{suffix}")
        if not cand.exists():
            return cand
        i += 1


def _free_bytes_for_path(path: Path) -> Optional[int]:
    try:
        import shutil
        return shutil.disk_usage(str(path)).free
    except Exception:
        return None


def _ensure_disk_space(path: Path, min_free_mb: int = 200) -> None:
    path.mkdir(parents=True, exist_ok=True)
    free = _free_bytes_for_path(path)
    if free is not None and free < min_free_mb * 1024 * 1024:
        raise RuntimeError(f"Low disk space ({free / (1024*1024):.1f} MB free) at {path}. Free up space or change OUTPUT_DIR.")


def _stream_response_to_file(resp: requests.Response, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with open(tmp, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 64):
                if chunk:
                    f.write(chunk)
        os.replace(tmp, dest)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        # If a partial destination was created, remove it
        try:
            if dest.exists() and dest.stat().st_size < 1024:
                dest.unlink()
        except Exception:
            pass
        raise


def download_google_drive_file(session: requests.Session, file_id: str, dest_dir: Path, fallback_name: str) -> str:
    dest_dir.mkdir(parents=True, exist_ok=True)
    _ensure_disk_space(dest_dir)
    base_url = "https://drive.google.com/uc?export=download"
    resp = get_with_retries(session, base_url, params={"id": file_id}, stream=True)

    content_type = (resp.headers.get("Content-Type") or "").lower()
    if "text/html" in content_type:
        html = resp.text
        confirm = None
        m = re.search(r"confirm=([0-9A-Za-z_]+)", html)
        if m:
            confirm = m.group(1)
        if not confirm:
            m2 = re.search(r'name="confirm"\s+value="([^"]+)"', html)
            if m2:
                confirm = m2.group(1)
        if confirm:
            resp = get_with_retries(session, base_url, params={"id": file_id, "confirm": confirm}, stream=True)
        else:
            m_uuid = re.search(r'name="uuid"\s+value="([^"]+)"', html)
            if m_uuid:
                resp = get_with_retries(
                    session,
                    "https://drive.usercontent.google.com/download",
                    params={"id": file_id, "export": "download", "confirm": "t", "uuid": m_uuid.group(1)},
                    stream=True,
                )
            else:
                dbg = dest_dir / (safe_name(fallback_name) + "_gdrive_error.html")
                dbg.write_text(html, encoding="utf-8", errors="ignore")
                raise RuntimeError(f"Google Drive returned HTML (saved {dbg.name})")

    filename = guess_filename_from_response(resp, fallback_name)
    dest = unique_path(dest_dir / filename)
    _stream_response_to_file(resp, dest)

    if dest.stat().st_size < 1024:
        with open(dest, "rb") as f:
            head = f.read(512).lower()
        if b"<html" in head or b"<!doctype html" in head:
            try:
                dest.unlink()
            except Exception:
                pass
            raise RuntimeError(f"Downloaded HTML instead of file: {dest.name}")
    return str(dest)


def download_direct_file(session: requests.Session, url: str, dest_dir: Path, fallback_name: str) -> str:
    dest_dir.mkdir(parents=True, exist_ok=True)
    _ensure_disk_space(dest_dir)
    resp = get_with_retries(session, url, stream=True)
    filename = guess_filename_from_response(resp, fallback_name)
    dest = unique_path(dest_dir / filename)
    _stream_response_to_file(resp, dest)
    if dest.stat().st_size < 1024:
        with open(dest, "rb") as f:
            head = f.read(512).lower()
        if b"<html" in head or b"<!doctype html" in head:
            try:
                dest.unlink()
            except Exception:
                pass
            raise RuntimeError(f"Downloaded HTML instead of file: {dest.name}")
    return str(dest)


def passes_filters(rec: ReportRecord) -> bool:
    if PERIOD_FILTER and (rec.period or "").strip().upper() != PERIOD_FILTER.upper():
        return False
    if not INCLUDE_ALL_REPORT_TYPES and REPORT_TYPE_FILTER:
        if REPORT_TYPE_FILTER.lower() not in (rec.report_type or "").lower():
            return False
    # Keep only documents for the target country code (URLs use /document/{code}-...)
    m = re.search(r"/document/([a-z]{2})-", (rec.document_page_url or "").lower())
    if m and m.group(1) != COUNTRY_CODE.lower():
        return False
    return True


def save_csv(csv_path: Path, records: list[ReportRecord]) -> None:
    if not records:
        return
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(asdict(records[0]).keys())
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in records:
            w.writerow(asdict(r))


def collect_document_urls_from_company(session: requests.Session, company: dict) -> list[tuple[str, str]]:
    """Return list of (doc_url, source_page_url)."""
    found = []
    seen = set()
    try:
        page_iter = iter_company_pages(session, company)
    except Exception as e:
        print(f"  ! Could not open company page {company['url']}: {e}")
        return found

    page_num = 0
    while True:
        try:
            page_num, page_url, soup, html = next(page_iter)
        except StopIteration:
            break
        except Exception as e:
            print(f"  ! Stopped company scan at page {page_num + 1}: {e}")
            break

        doc_urls = extract_doc_links_from_html(html, page_url)
        # also parse anchors (more precise)
        for a in soup.select(f'a[href*="/document/{COUNTRY_CODE}-"]'):
            href = (a.get("href") or "").strip()
            if href:
                doc_urls.append(urljoin(page_url, href))
        # dedupe preserve order
        page_new = []
        for u in doc_urls:
            u = u.split("#")[0]
            if f"/document/{COUNTRY_CODE}-" not in u:
                continue
            if u in seen:
                continue
            seen.add(u)
            page_new.append(u)
        if page_new:
            print(f"  [company page {page_num}] found {len(page_new)} new docs")
        for u in page_new:
            found.append((u, page_url))
        time.sleep(SLEEP_BETWEEN_REQUESTS_SEC)
    return found


def collect_document_urls_from_rwanda_listing_fallback(session: requests.Session) -> list[tuple[str, str]]:
    """Fallback crawl of country listing pages; stops gracefully on repeated 403s."""
    found = []
    seen = set()
    # detect last page from page 1
    try:
        soup = get_soup(session, COUNTRY_LISTING_URL)
    except Exception as e:
        print(f"  ! Could not read {COUNTRY_NAME} listing fallback: {e}")
        return found

    max_page = 1
    listing_path = f"/{COUNTRY_NAME.lower()}-listed-company-documents/page/"
    for a in soup.select(f'a[href*="{listing_path}"]'):
        href = a.get("href", "")
        m = re.search(r"/page/(\d+)/?", href)
        if m:
            max_page = max(max_page, int(m.group(1)))
        txt = normalize_space(a.get_text(" ", strip=True))
        if txt.isdigit():
            max_page = max(max_page, int(txt))
    if MAX_LISTING_PAGES is not None:
        max_page = min(max_page, MAX_LISTING_PAGES)
    print(f"Fallback listing pages detected: {max_page}")

    def parse_listing_page(page_url: str, page_soup: BeautifulSoup):
        for a in page_soup.select(f'a[href*="/document/{COUNTRY_CODE}-"]'):
            href = (a.get("href") or "").strip()
            if not href:
                continue
            u = urljoin(page_url, href).split("#")[0]
            if u in seen:
                continue
            seen.add(u)
            found.append((u, page_url))

    parse_listing_page(COUNTRY_LISTING_URL, soup)
    for page_num in range(2, max_page + 1):
        url = urljoin(COUNTRY_LISTING_URL, f"page/{page_num}/")
        try:
            s = get_soup(session, url)
        except Exception as e:
            print(f"  ! Fallback listing stopped at page {page_num}: {e}")
            break
        before = len(found)
        parse_listing_page(url, s)
        print(f"  [listing page {page_num}] +{len(found)-before} docs")
        time.sleep(SLEEP_BETWEEN_REQUESTS_SEC)
    return found


def load_existing_urls(csv_path: Path) -> set[str]:
    done = set()
    if not csv_path.exists():
        return done
    try:
        with open(csv_path, newline='', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                url = (row.get('document_page_url') or '').strip()
                status = (row.get('status') or '').strip()
                if url and status in {'downloaded', 'already_downloaded', 'no_file_id_found'}:
                    done.add(url)
    except Exception:
        pass
    return done


def warm_up(session: requests.Session) -> None:
    try:
        get_with_retries(session, BASE_URL + '/')
        time.sleep(1)
    except Exception as e:
        print(f'Warm-up failed (continuing): {e}')


def load_existing_csv_records(csv_path: Path) -> list[ReportRecord]:
    records: list[ReportRecord] = []
    if not csv_path.exists():
        return records
    try:
        with open(csv_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                records.append(ReportRecord(**{k: row.get(k, "") for k in ReportRecord.__dataclass_fields__.keys()}))
    except Exception:
        return []
    return records


def load_already_handled_urls(csv_path: Path) -> set[str]:
    done = set()
    for r in load_existing_csv_records(csv_path):
        if r.document_page_url and r.status in {"downloaded", "already_downloaded", "no_file_id_found"}:
            done.add(r.document_page_url)
    return done


def warm_up(session: requests.Session) -> None:
    # A small warm-up request can reduce immediate Cloudflare challenges on some routes.
    try:
        get_with_retries(session, BASE_URL + "/")
        time.sleep(1)
    except Exception as e:
        print(f"Warm-up failed (continuing): {e}")


def main() -> None:
    session = make_session()
    warm_up(session)
    warm_up(session)
    output_base = OUTPUT_DIR / safe_name(COUNTRY_NAME)
    output_base.mkdir(parents=True, exist_ok=True)
    csv_path = output_base / "reports_metadata.csv"

    # 1) Discover {COUNTRY_NAME} companies
    companies = extract_company_links(session)
    if not companies:
        raise SystemExit("No {COUNTRY_NAME} company links found. Check network/site structure.")
    print(f"Found {len(companies)} {COUNTRY_NAME} companies:")
    for c in companies:
        print(f" - {c['name']} ({c['url']})")

    # 2) Collect all document URLs from company pages (primary, reliable)
    doc_sources: list[tuple[str, str]] = []
    seen_docs = set()
    for idx, company in enumerate(companies, start=1):
        print(f"\n[{idx}/{len(companies)}] Scanning company: {company['name']}")
        try:
            company_docs = collect_document_urls_from_company(session, company)
        except Exception as e:
            print(f"  ! Failed scanning company {company['name']}: {e}")
            continue
        added = 0
        for doc_url, source_page in company_docs:
            if doc_url in seen_docs:
                continue
            seen_docs.add(doc_url)
            doc_sources.append((doc_url, source_page))
            added += 1
        print(f"  Added {added} unique docs (running total: {len(doc_sources)})")
        time.sleep(SLEEP_BETWEEN_REQUESTS_SEC)

    # 3) Fallback: also scan {COUNTRY_NAME} listing pages (may hit 403 later, but we stop gracefully)
    print("\nScanning {COUNTRY_NAME} listing pages as fallback (to catch any docs missed by company pages)...")
    fallback_docs = collect_document_urls_from_rwanda_listing_fallback(session)
    added_fb = 0
    for doc_url, source_page in fallback_docs:
        if doc_url in seen_docs:
            continue
        seen_docs.add(doc_url)
        doc_sources.append((doc_url, source_page))
        added_fb += 1
    print(f"Fallback added {added_fb} new docs. Total unique docs: {len(doc_sources)}")

    # 4) Process each document page
    records: list[ReportRecord] = load_existing_csv_records(csv_path)
    processed = set()
    already_handled = load_already_handled_urls(csv_path)
    if records:
        print(f"Loaded {len(records)} existing CSV records ({len(already_handled)} already handled URLs)")
    for i, (doc_url, source_page) in enumerate(doc_sources, start=1):
        if doc_url in processed:
            continue
        processed.add(doc_url)
        if doc_url in already_handled:
            continue

        print(f"\n[{i}/{len(doc_sources)}] Document: {doc_url}")
        try:
            resp = get_with_retries(session, doc_url)
            soup = BeautifulSoup(resp.text, "html.parser")
            meta = extract_detail_metadata(soup)
            file_id = extract_drive_file_id(resp.text, soup)
        except Exception as e:
            rec = ReportRecord(
                country=COUNTRY_NAME, company="UnknownCompany", title="Unknown", report_type="Report",
                year="UnknownYear", period="UnknownPeriod", published="", source_page=source_page,
                document_page_url=doc_url, download_url="", local_path="", status=f"detail_fetch_failed: {e}",
            )
            records.append(rec)
            save_csv(csv_path, records)
            print(f"  ! Detail fetch failed: {e}")
            time.sleep(SLEEP_BETWEEN_REQUESTS_SEC)
            continue

        rec = ReportRecord(
            country=meta.get("country") or COUNTRY_NAME,
            company=meta.get("company") or "UnknownCompany",
            title=meta.get("title") or "Untitled",
            report_type=meta.get("report_type") or "Report",
            year=meta.get("year") or "UnknownYear",
            period=meta.get("period") or "UnknownPeriod",
            published=meta.get("published") or "",
            source_page=source_page,
            document_page_url=doc_url,
            download_url=build_drive_download_url(file_id) if file_id else "",
            local_path="",
            status="found",
        )

        if not passes_filters(rec):
            print(f"  - Skipped by filter (period={rec.period}, type={rec.report_type})")
            # don't keep filtered rows in final CSV; keep console clean
            time.sleep(SLEEP_BETWEEN_REQUESTS_SEC)
            continue

        if DOWNLOAD_FILES:
            direct_url = extract_direct_file_url(resp.text, soup, doc_url)
            if not file_id and direct_url:
                rec.download_url = direct_url

            if not file_id and not direct_url:
                rec.status = "no_file_id_found"
                print("  ! No downloadable file found (no Google Drive ID / direct file link)")
            else:
                year_folder = safe_name(rec.year or "UnknownYear")
                type_folder = safe_name(rec.report_type or "Report")
                company_folder = safe_name(rec.company or "UnknownCompany")
                dest_dir = output_base / year_folder / type_folder / company_folder
                base_name = safe_name(f"{rec.year}_{rec.period}_{rec.company}_{rec.title}")
                existing = None
                if dest_dir.exists():
                    for p in dest_dir.glob(base_name + ".*"):
                        if p.is_file() and p.stat().st_size > 1024:
                            existing = p
                            break
                if SKIP_EXISTING and existing:
                    rec.local_path = str(existing)
                    rec.status = "already_downloaded"
                    print(f"  - Already exists: {existing.name}")
                else:
                    try:
                        print(f"  - Downloading ({rec.report_type}, {rec.year}, {rec.period})")
                        if file_id:
                            rec.local_path = download_google_drive_file(session, file_id, dest_dir, base_name + ".pdf")
                        else:
                            rec.local_path = download_direct_file(session, direct_url, dest_dir, base_name)
                        rec.status = "downloaded"
                        print(f"    Saved: {rec.local_path}")
                    except Exception as e:
                        rec.status = f"download_failed: {e}"
                        print(f"    ! Download failed: {e}")

        records.append(rec)
        if i % 10 == 0:
            try:
                save_csv(csv_path, records)
                print(f"  (progress saved: {len(records)} matching records)")
            except OSError as e:
                print(f"  ! Could not save progress CSV: {e}")
        time.sleep(SLEEP_BETWEEN_REQUESTS_SEC)

    save_csv(csv_path, records)

    downloaded = sum(1 for r in records if r.status == "downloaded")
    already = sum(1 for r in records if r.status == "already_downloaded")
    failed = [r for r in records if "failed" in (r.status or "") or r.status == "no_file_id_found"]

    print("\n====================")
    print("Done.")
    print(f"Matching records saved: {len(records)}")
    print(f"Downloaded now:         {downloaded}")
    print(f"Already existed:        {already}")
    print(f"Failed / no file:       {len(failed)}")
    print(f"Metadata CSV:           {csv_path}")
    print(f"Output folder:          {output_base.resolve()}")
    if failed:
        print("\nFailed items (first 20):")
        for r in failed[:20]:
            print(f"- {r.status} | {r.title} | {r.document_page_url}")
    print("====================")


if __name__ == "__main__":
    main()
