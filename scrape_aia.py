#!/usr/bin/env python3
"""Download publicly listed AIA Hong Kong product information.

This script only reads public marketing pages and product brochures on
https://www.aia.com.hk/zh-hk . It does not log in, does not buy policies,
and it skips paths blocked by robots.txt (agent portals, buy-online, claims).

Intended for personal study / archive. AIA owns the copyright in the
downloaded text and PDFs — do not republish them.
"""

from __future__ import annotations

import argparse
import csv
import html as html_lib
import json
import random
import re
import sys
import time
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.aia.com.hk"
LANG = "zh-hk"
SITEMAP_URL = f"{BASE_URL}/{LANG}/sitemap.xml"
USER_AGENT = (
    "AIAProductArchive/1.0 "
    "(+https://github.com/scott3129/Download; personal research)"
)

# Public listing JSON used by the website itself.
CATEGORY_JSON_PATHS = [
    "health",
    "life",
    "save",
    "invest",
    "general-insurance",
    "group-insurance",
    "employee-voluntary-solutions",
]

CATEGORY_LABELS = {
    "health": "健康",
    "life": "人壽",
    "save": "儲蓄",
    "invest": "投資",
    "general-insurance": "一般保險",
    "group-insurance": "團體保險",
    "employee-voluntary-solutions": "僱員自選方案",
    "mpf": "強積金",
    "orso": "公積金",
    "macau-pension": "澳門退休金",
    "vhis": "自願醫保計劃",
    "medical": "醫療保障",
    "critical-illness": "危疾保障",
}

BROCHURE_PAGES = [
    f"{BASE_URL}/{LANG}/help-and-support/product-brochures-individuals",
    f"{BASE_URL}/{LANG}/help-and-support/product-brochures-corporations",
]

# Listing / article pages that are not a single product.
NON_PRODUCT_SLUGS = {
    "explore-more",
    "useful-tools-and-information",
    "further-product-information",
    "investment-information",
    "medical-protection",
    "critical-illness",
    "voluntary-health-insurance-scheme",
    "severity-based-health-protection",
    "accident-and-other-protections",
    "savings",
    "retirement",
    "insurance-with-investment-focus",
    "employee-voluntary-solutions",
    "sme-solutions",
    "tailor-made-solutions",
    "value-added-services",
    "knowledge-and-insight",
    "faq-mpf",
    "list",
    "glossary-for-insurance-terminology",
    "important-note-for-plan-change",
    "participating-products",
    "new-useful-information",
    "new-useful-tools",
    "mpf-products-services",
    "orso-products-services",
    "macau-pension-product-services",
    "group-insurance-journey-employer",
    "group-insurance-journey-member",
    "employer-mpf-orso-macau-pension",
}

PRODUCT_PDF_HINTS = (
    "/pdf/products/",
    "/pdf/product-brochure/",
    "/product-brochure/",
)

WS_RE = re.compile(r"\s+")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def overview_value(overview: dict[str, str], *needles: str) -> str:
    for key, value in (overview or {}).items():
        if any(needle in key for needle in needles):
            return value
    return ""


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        value = value.get_text(" ", strip=True) if hasattr(value, "get_text") else str(value)
    return WS_RE.sub(" ", value.replace("\xa0", " ")).strip()


def normalize_pdf_url(url: str) -> str:
    """Turn AEM download wrappers into a normal PDF URL."""
    url = url.split("?")[0].split("#")[0]
    url = re.sub(r"\.coredownload(?:\.inline)?\.pdf$", "", url, flags=re.I)
    if not url.lower().endswith(".pdf"):
        url = url + ".pdf" if ".pdf" in url.lower() else url
    return url


def is_blocked_pdf(url: str) -> bool:
    lower = url.lower()
    return any(
        bit in lower
        for bit in (
            "/form-library/claims/",
            "/premieragency/",
            "/aia-connect",
        )
    )


def is_product_pdf(url: str) -> bool:
    lower = url.lower()
    if not lower.endswith(".pdf") or is_blocked_pdf(url):
        return False
    return any(hint in lower for hint in PRODUCT_PDF_HINTS)


def is_downloadable_pdf(url: str) -> bool:
    lower = url.lower()
    if not lower.endswith(".pdf") or is_blocked_pdf(url):
        return False
    host = urlparse(url).netloc
    return host.endswith("aia.com.hk") or host == ""


def display_label(slug: str) -> str:
    return CATEGORY_LABELS.get(slug, slug.replace("-", " "))


def public_product_url(path: str) -> str:
    path = path.replace("/content/hk-wise", "")
    path = path.removesuffix(".html")
    if path.startswith("http"):
        return path
    return urljoin(BASE_URL + "/", path.lstrip("/"))


def tag_leaf(tag: str | None) -> str:
    if not tag:
        return ""
    return tag.rsplit("/", 1)[-1]


class PoliteSession:
    """HTTP session with robots.txt checks, retries, and a delay."""

    def __init__(self, delay: float, timeout: int) -> None:
        self.delay = delay
        self.timeout = timeout
        self.last_request = 0.0
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept-Language": "zh-HK,zh;q=0.9,en;q=0.5",
            }
        )
        self.robots = urllib.robotparser.RobotFileParser()
        robots_url = f"{BASE_URL}/robots.txt"
        try:
            resp = self.session.get(robots_url, timeout=timeout)
            resp.raise_for_status()
            self.robots.parse(resp.text.splitlines())
        except requests.RequestException as exc:
            print(f"[warn] 讀不到 robots.txt，改用較保守規則: {exc}", file=sys.stderr)
            self.robots = None

    def allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        path = parsed.path or "/"
        blocked_bits = (
            "/aia-connect/",
            "/customer-corner/",
            "/buy-online",
            "/agent-info",
            "/premieragency/",
            "/form-library/claims/",
            "/mypage-vitality/",
            "/mypage-tools/",
        )
        if any(bit in path for bit in blocked_bits):
            return False
        if self.robots is None:
            return True
        return self.robots.can_fetch(USER_AGENT, url) or self.robots.can_fetch("*", url)

    def _sleep(self) -> None:
        if self.delay <= 0:
            return
        elapsed = time.monotonic() - self.last_request
        wait = self.delay + random.uniform(0, 0.4)
        if elapsed < wait:
            time.sleep(wait - elapsed)

    def get(self, url: str, *, binary: bool = False) -> requests.Response | None:
        if not self.allowed(url):
            print(f"[skip] robots.txt 不允許: {url}")
            return None
        self._sleep()
        last_error: Exception | None = None
        for attempt in range(1, 5):
            try:
                self.last_request = time.monotonic()
                resp = self.session.get(url, timeout=self.timeout, stream=binary)
                if resp.status_code in {429, 500, 502, 503, 504}:
                    time.sleep(min(2**attempt, 20))
                    continue
                resp.raise_for_status()
                return resp
            except requests.RequestException as exc:
                last_error = exc
                time.sleep(min(2**attempt, 20))
        print(f"[error] 下載失敗 {url}: {last_error}", file=sys.stderr)
        return None

    def get_text(self, url: str) -> str | None:
        resp = self.get(url)
        if resp is None:
            return None
        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text

    def get_json(self, url: str) -> Any | None:
        text = self.get_text(url)
        if text is None:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None


def discover_from_listings(http: PoliteSession) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for cat in CATEGORY_JSON_PATHS:
        url = f"{BASE_URL}/content/hk-wise/{LANG}/products/{cat}.model.json"
        print(f"[list] {cat}")
        data = http.get_json(url)
        products = (data or {}).get("products") if isinstance(data, dict) else None
        if not products:
            continue
        for item in products:
            page_url = public_product_url(item.get("path") or item.get("id") or "")
            if not page_url:
                continue
            slug = urlparse(page_url).path.rstrip("/").rsplit("/", 1)[-1]
            if slug in NON_PRODUCT_SLUGS:
                continue
            record = {
                "url": page_url,
                "name": clean_text(item.get("title") or item.get("name")),
                "description": clean_text(item.get("description")),
                "category": tag_leaf((item.get("category") or [None])[0]) or cat,
                "subcategory": [
                    x.get("title") or tag_leaf(x.get("id"))
                    for x in (item.get("subcategoryWithTitle") or [])
                ],
                "is_popular": bool(item.get("isPopular")),
                "is_new": bool(item.get("isNew")),
                "is_online": bool(item.get("isOnlineProduct")),
                "is_vitality": bool(item.get("isVitality")),
                "listing_path": item.get("path") or item.get("id"),
                "source": "category-json",
                "sort_index": len(found),
            }
            found[page_url] = record
    return list(found.values())


def discover_from_sitemap(http: PoliteSession) -> list[str]:
    xml = http.get_text(SITEMAP_URL) or ""
    urls = re.findall(r"<loc>\s*(.*?)\s*</loc>", xml)
    product_urls = []
    prefix = f"{BASE_URL}/{LANG}/products/"
    for raw in urls:
        url = html_lib.unescape(raw).rstrip("/")
        if not url.startswith(prefix):
            continue
        parts = url[len(prefix) :].split("/")
        if len(parts) != 2:
            continue
        if parts[1] in NON_PRODUCT_SLUGS:
            continue
        product_urls.append(url)
    return sorted(set(product_urls))


def _payload_from_data_form(raw: str) -> list[dict[str, Any]]:
    if not raw:
        return []
    for candidate in (raw, html_lib.unescape(raw)):
        try:
            data = json.loads(candidate)
            if isinstance(data, list):
                return [row for row in data if isinstance(row, dict)]
        except json.JSONDecodeError:
            continue
    return []


def parse_brochure_catalog(html: str, page_url: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    soup = BeautifulSoup(html, "lxml")
    for node in soup.find_all(attrs={"data-form": True}):
        for row in _payload_from_data_form(node.get("data-form") or ""):
            url = urljoin(BASE_URL, normalize_pdf_url(row.get("url") or ""))
            if not is_product_pdf(url):
                continue
            items.append(
                {
                    "name": clean_text(row.get("answer")),
                    "topic": clean_text(row.get("topic")),
                    "section": clean_text(row.get("question")),
                    "pdf_url": url,
                    "source_page": page_url,
                }
            )

    for node in soup.select("[data-documentslabel]"):
        name = clean_text(node.get("data-documentslabel"))
        link = node.find("a", href=True)
        if not name or not link:
            continue
        url = urljoin(BASE_URL, normalize_pdf_url(link["href"]))
        if not is_product_pdf(url):
            continue
        items.append(
            {
                "name": name,
                "topic": "",
                "section": "",
                "pdf_url": url,
                "source_page": page_url,
            }
        )
    return items


def parse_product_page(html: str, url: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    hero = soup.select_one("[data-cmp-is='productoverview-v3']") or soup.select_one(
        ".cmp-productoverviewhero"
    )
    name = ""
    if hero and hero.get("data-productname"):
        name = clean_text(hero["data-productname"])
    if not name:
        h1 = soup.find("h1")
        name = clean_text(h1.get_text(" ", strip=True) if h1 else "")
    if not name:
        title = soup.find("title")
        name = clean_text((title.get_text() if title else "").split("|")[0])

    description = ""
    desc_node = soup.select_one(".cmp-productoverviewhero__description--text")
    if desc_node:
        description = clean_text(desc_node.get_text(" ", strip=True))

    overview: dict[str, str] = {}
    for item in soup.select(".cmp-productoverviewhero__information--item"):
        label = clean_text(item.select_one(".cmp-productoverviewhero__subtitle"))
        value = clean_text(item.select_one(".cmp-productoverviewhero__year"))
        if label and value:
            overview[label] = value

    features: list[dict[str, str]] = []
    for perk in soup.select(".cmp-featuredperk-v2"):
        title = clean_text(perk.select_one(".title"))
        content = clean_text(perk.select_one(".content"))
        if title or content:
            features.append({"title": title, "content": content})

    documents: list[dict[str, str]] = []
    seen_pdfs: set[str] = set()
    for link in soup.select("a[href]"):
        href = link.get("href") or ""
        abs_url = urljoin(BASE_URL, normalize_pdf_url(href))
        if not is_downloadable_pdf(abs_url) or abs_url in seen_pdfs:
            continue
        seen_pdfs.add(abs_url)
        documents.append(
            {
                "label": clean_text(link.get_text(" ", strip=True)) or Path(urlparse(abs_url).path).name,
                "url": abs_url,
            }
        )

    jumps = soup.select_one("[data-cmp-is='jumplinks']")
    category = ""
    subcategories: list[str] = []
    if jumps:
        category = tag_leaf(jumps.get("data-productcategory"))
        raw_subs = jumps.get("data-subcategories") or ""
        subcategories = [tag_leaf(part) for part in raw_subs.split(",") if part.strip()]

    text_soup = BeautifulSoup(str(soup), "lxml")
    for sel in (
        "nav",
        "footer",
        "[data-cmp-is='hk-leadsgenerationform-v2']",
        ".cmp-leadsgenerationform",
        ".modal",
        "[data-cmp-is='navigation2']",
        "[data-cmp-is='hk-logindropdown-v2']",
    ):
        for node in text_soup.select(sel):
            node.decompose()
    main = text_soup.find("main") or text_soup
    page_text = clean_text(main.get_text(" ", strip=True))[:20000]

    return {
        "url": url,
        "name": name,
        "description": description,
        "category": category,
        "subcategories": subcategories,
        "overview": overview,
        "features": features,
        "documents": documents,
        "page_text": page_text,
    }


def unique_brochures(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    merged: dict[str, dict[str, str]] = {}
    for row in rows:
        key = row["pdf_url"]
        if key not in merged:
            merged[key] = row
            continue
        for field in ("name", "topic", "section"):
            if not merged[key].get(field) and row.get(field):
                merged[key][field] = row[field]
    return list(merged.values())


def safe_filename(name: str, fallback: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", name).strip("._")
    return (cleaned or fallback)[:120]


def download_pdf(http: PoliteSession, url: str, dest: Path) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return True
    resp = http.get(url, binary=True)
    if resp is None:
        return False
    content_type = (resp.headers.get("Content-Type") or "").lower()
    data = resp.content
    if "pdf" not in content_type and not data.startswith(b"%PDF"):
        print(f"[warn] 不是 PDF，略過: {url}")
        return False
    dest.write_bytes(data)
    return True


def write_outputs(
    out_dir: Path,
    products: list[dict[str, Any]],
    brochures: list[dict[str, str]],
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "products.json").write_text(
        json.dumps(products, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "brochures.json").write_text(
        json.dumps(brochures, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    csv_path = out_dir / "products.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "name",
                "category",
                "subcategories",
                "url",
                "description",
                "protection_period",
                "issue_age",
                "document_count",
                "pdf_files",
            ],
        )
        writer.writeheader()
        for product in products:
            overview = product.get("overview") or {}
            writer.writerow(
                {
                    "name": product.get("name", ""),
                    "category": product.get("category_label") or display_label(product.get("category", "")),
                    "subcategories": " / ".join(product.get("subcategories") or []),
                    "url": product.get("url", ""),
                    "description": product.get("description", ""),
                    "protection_period": overview_value(overview, "保障期"),
                    "issue_age": overview_value(overview, "投保年齡"),
                    "document_count": len(product.get("documents") or []),
                    "pdf_files": "; ".join(
                        Path(item).name
                        for item in product.get("downloaded_pdfs") or []
                    ),
                }
            )

    lines = [
        "# AIA 香港公開產品資料",
        "",
        f"抓取時間（UTC）：{utc_now()}",
        f"產品頁：{len(products)}",
        f"產品簡介 PDF：{len(brochures)}",
        "",
        "資料來自友邦保險香港公開網站，僅供個人參考，請勿再發布。",
        "",
    ]
    for product in products:
        lines.append(f"## {product.get('name') or '(未命名)'}")
        lines.append(f"- 網址：{product.get('url')}")
        if product.get("category"):
            lines.append(
                f"- 類別：{product.get('category_label') or display_label(product['category'])}"
            )
        if product.get("description"):
            lines.append(f"- 簡介：{product['description']}")
        for key, value in (product.get("overview") or {}).items():
            lines.append(f"- {key}：{value}")
        for doc in product.get("documents") or []:
            lines.append(f"- 文件：{doc.get('label')} — {doc.get('url')}")
        lines.append("")
    (out_dir / "index.md").write_text("\n".join(lines), encoding="utf-8")


def merge_product(base: dict[str, Any], page: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key in ("name", "description", "category"):
        if page.get(key):
            merged[key] = page[key]
    if page.get("subcategories"):
        chinese = merged.get("subcategory") or []
        merged["subcategories"] = chinese or [display_label(s) for s in page["subcategories"]]
    elif merged.get("subcategory"):
        merged["subcategories"] = merged["subcategory"]
    merged["category_label"] = display_label(merged.get("category") or "")
    merged["overview"] = page.get("overview") or {}
    merged["features"] = page.get("features") or []
    merged["documents"] = page.get("documents") or []
    merged["page_text"] = page.get("page_text") or ""
    merged["scraped_at"] = utc_now()
    return merged


def run(args: argparse.Namespace) -> int:
    out_dir = Path(args.output)
    pdf_dir = out_dir / "pdfs"
    http = PoliteSession(delay=args.delay, timeout=args.timeout)

    print("=== 1) 讀取公開產品目錄 ===")
    listed = discover_from_listings(http)
    by_url = {item["url"]: item for item in listed}
    if args.include_sitemap:
        for url in discover_from_sitemap(http):
            by_url.setdefault(url, {"url": url, "name": "", "source": "sitemap"})
    products = sorted(
        by_url.values(),
        key=lambda item: (
            CATEGORY_JSON_PATHS.index(item.get("category"))
            if item.get("category") in CATEGORY_JSON_PATHS
            else 99,
            item.get("sort_index", 10_000),
            item.get("name") or item["url"],
        ),
    )
    if args.limit:
        products = products[: args.limit]
    print(f"找到 {len(products)} 個產品頁")

    print("=== 2) 下載產品頁內容 ===")
    detailed: list[dict[str, Any]] = []
    all_pdfs: dict[str, str] = {}
    for index, product in enumerate(products, start=1):
        url = product["url"]
        print(f"[{index}/{len(products)}] {product.get('name') or url}")
        html = http.get_text(url)
        if html is None:
            product["error"] = "download_failed"
            detailed.append(product)
            continue
        page = parse_product_page(html, url)
        merged = merge_product(product, page)
        merged["downloaded_pdfs"] = []
        for doc in merged["documents"]:
            all_pdfs.setdefault(doc["url"], doc["label"])
        detailed.append(merged)

    print("=== 3) 讀取產品簡介目錄 ===")
    brochures: list[dict[str, str]] = []
    for page_url in BROCHURE_PAGES:
        print(f"[brochures] {page_url}")
        html = http.get_text(page_url)
        if html:
            brochures.extend(parse_brochure_catalog(html, page_url))
    brochures = unique_brochures(brochures)
    for item in brochures:
        if not args.limit:
            all_pdfs.setdefault(item["pdf_url"], item["name"])
    print(f"找到 {len(brochures)} 份產品簡介 PDF")

    if args.skip_pdfs:
        print("=== 4) 已跳過 PDF 下載 ===")
    else:
        print(f"=== 4) 下載 {len(all_pdfs)} 份 PDF ===")
        url_to_file: dict[str, str] = {}
        used_names: set[str] = set()
        for index, (pdf_url, label) in enumerate(all_pdfs.items(), start=1):
            filename = safe_filename(Path(urlparse(pdf_url).path).name, f"file-{index}.pdf")
            if not filename.lower().endswith(".pdf"):
                filename += ".pdf"
            dest = pdf_dir / filename
            n = 1
            while dest.name in used_names:
                dest = pdf_dir / f"{Path(filename).stem}-{n}{Path(filename).suffix}"
                n += 1
            used_names.add(dest.name)
            print(f"[{index}/{len(all_pdfs)}] {dest.name}")
            ok = download_pdf(http, pdf_url, dest)
            if ok:
                url_to_file[pdf_url] = str(dest.relative_to(out_dir))
        for product in detailed:
            product["downloaded_pdfs"] = [
                url_to_file[doc["url"]]
                for doc in product.get("documents") or []
                if doc["url"] in url_to_file
            ]
        for item in brochures:
            item["local_file"] = url_to_file.get(item["pdf_url"], "")

    print("=== 5) 寫出 JSON / CSV / 目錄 ===")
    write_outputs(out_dir, detailed, brochures)
    print(f"完成。檔案在：{out_dir.resolve()}")
    print("接下來可用：python upload_to_google_drive.py")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="下載友邦保險香港網站的公開產品資料（新手版）"
    )
    parser.add_argument(
        "-o",
        "--output",
        default="output",
        help="儲存資料夾（預設 output）",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.5,
        help="每次請求之間最少等待秒數（預設 1.5）",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30,
        help="每個網頁逾時秒數（預設 30）",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="只抓前 N 個產品，方便先試跑",
    )
    parser.add_argument(
        "--skip-pdfs",
        action="store_true",
        help="只抓文字，不下載 PDF",
    )
    parser.add_argument(
        "--include-sitemap",
        action="store_true",
        help="額外從網站地圖補抓產品頁",
    )
    return parser


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
