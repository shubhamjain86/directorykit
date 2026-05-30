"""
crawl_site.py — crawl any live URL, extract SEO signals.
No repo access required. Works on any stack.

Usage: python3 crawl_site.py https://example.com [--max-pages 50]
"""
import asyncio
import json
import re
import sys
import argparse
from datetime import datetime
from urllib.parse import urlparse, urljoin

try:
    from bs4 import BeautifulSoup
except ImportError:
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "beautifulsoup4", "--break-system-packages", "-q"])
    from bs4 import BeautifulSoup

try:
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode
    CRAWL4AI_AVAILABLE = True
except ImportError:
    CRAWL4AI_AVAILABLE = False


BROWSER_CONFIG = None
CRAWL_CONFIG = None

if CRAWL4AI_AVAILABLE:
    BROWSER_CONFIG = BrowserConfig(
        browser_type="chromium",
        headless=True,
        enable_stealth=True,
        user_agent_mode="random",
        viewport_width=1920,
        viewport_height=1080,
        java_script_enabled=True,
        headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    CRAWL_CONFIG = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        page_timeout=30000,
        delay_before_return_html=2.0,
        # NOTE: css_selector intentionally omitted — using full page HTML so that
        # <head> signals (title, canonical, viewport, meta desc, OG) are preserved.
        word_count_threshold=10,
        exclude_external_links=True,
        exclude_social_media_links=True,
        magic=True,
    )


# ─────────────────────────────────────────────────────────────────
# FALLBACK: requests + BS4 (no playwright needed for static sites)
# ─────────────────────────────────────────────────────────────────
try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False


def fetch_fallback(url: str) -> dict:
    """Simple requests-based fetch for static/SSR sites."""
    if not REQUESTS_AVAILABLE:
        return {"url": url, "crawl_failed": True, "error": "no fetcher available"}
    try:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; SEOAuditBot/1.0)"}
        r = requests.get(url, headers=headers, timeout=15, allow_redirects=True)
        html = r.text
        final_url = r.url
        return {"url": final_url, "html": html, "text": extract_text(html), "ok": True}
    except Exception as e:
        return {"url": url, "crawl_failed": True, "error": str(e)}


def extract_text(html: str) -> str:
    """Strip HTML tags to get approximate word content."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return " ".join(soup.get_text(separator=" ").split())


# Titles that are cookie consent / UI overlay artifacts — not real page titles.
# Some GDPR tools (OneTrust, CookieYes) temporarily overwrite document.title.
_JUNK_TITLES = {
    "cookies button", "accept cookies", "cookie settings", "cookie policy",
    "privacy settings", "accept all cookies", "consent settings", "manage consent",
    "manage cookie settings", "cookie preferences", "cookies", "we use cookies",
    "this website uses cookies", "this site uses cookies", "cookie notice",
    "cookie consent", "gdpr consent", "dismiss", "close dialog", "close",
    "loading...", "loading", "untitled document", "untitled",
}


def extract_page_signals(url: str, html: str, text: str) -> dict:
    """Extract all auditable SEO signals from rendered HTML."""
    soup = BeautifulSoup(html, "html.parser")

    # Title — filter out cookie consent overlay artifacts
    title_tag = soup.find("title")
    title = title_tag.get_text(strip=True) if title_tag else ""
    if title.lower() in _JUNK_TITLES:
        title = ""

    # Meta description
    meta_desc = ""
    for selector in [
        {"name": re.compile(r"^description$", re.I)},
        {"property": re.compile(r"^og:description$", re.I)},
    ]:
        md = soup.find("meta", attrs=selector)
        if md:
            meta_desc = md.get("content", "")
            break

    # Canonical
    canonical = ""
    c = soup.find("link", rel=lambda r: r and "canonical" in (r if isinstance(r, list) else [r]))
    if c:
        canonical = c.get("href", "")

    # Headings
    h1_tags = soup.find_all("h1")
    h2_tags = soup.find_all("h2")
    h1_count = len(h1_tags)
    h1_text = h1_tags[0].get_text(strip=True) if h1_tags else ""

    # Schema
    schema_blocks = soup.find_all("script", type="application/ld+json")
    schema_types = []
    schema_valid = True
    for block in schema_blocks:
        try:
            data = json.loads(block.string or "{}")
            if "@graph" in data:
                for item in data["@graph"]:
                    t = item.get("@type", "")
                    if t:
                        schema_types.append(t)
            else:
                t = data.get("@type", "")
                if t:
                    schema_types.append(t if isinstance(t, str) else (t[0] if t else ""))
        except json.JSONDecodeError:
            schema_valid = False

    # OG tags
    og = {}
    for tag in soup.find_all("meta", property=re.compile(r"^og:", re.I)):
        og[tag.get("property", "")] = tag.get("content", "")

    # Twitter card
    twitter = {}
    for tag in soup.find_all("meta", attrs={"name": re.compile(r"^twitter:", re.I)}):
        twitter[tag.get("name", "")] = tag.get("content", "")

    # Robots meta
    robots_meta = ""
    rm = soup.find("meta", attrs={"name": re.compile(r"^robots$", re.I)})
    if rm:
        robots_meta = rm.get("content", "")

    # Viewport
    has_viewport = bool(soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)}))

    # Charset
    has_charset = bool(soup.find("meta", charset=True) or
                       soup.find("meta", attrs={"http-equiv": re.compile(r"content-type", re.I)}))

    # Images
    all_imgs = soup.find_all("img")
    imgs_missing_alt = sum(
        1 for img in all_imgs
        if img.get("alt", "").strip() in ["", "image", "img", "photo", "picture"]
    )

    # Internal links
    base_domain = urlparse(url).netloc
    all_links = soup.find_all("a", href=True)
    internal_links = []
    external_links = []
    for a in all_links:
        href = a.get("href", "")
        if not href or href.startswith("#") or href.startswith("javascript:"):
            continue
        if href.startswith("/") or base_domain in href:
            internal_links.append(href)
        elif href.startswith("http"):
            external_links.append(href)

    # Privacy/Terms links
    footer_links = soup.find("footer")
    footer_text = footer_links.get_text(" ", strip=True).lower() if footer_links else ""
    has_privacy_link = "privacy" in footer_text or bool(soup.find("a", href=re.compile(r"privacy", re.I)))
    has_terms_link = "terms" in footer_text or bool(soup.find("a", href=re.compile(r"terms|tos", re.I)))

    # Word count from visible text
    word_count = len(text.split()) if text else 0

    # HTTPS
    is_https = url.startswith("https://")

    # Hreflang tags — multilingual signal
    hreflang_tags = []
    for tag in soup.find_all("link", rel=lambda r: r and ("alternate" in (r if isinstance(r, list) else [r]))):
        hl = tag.get("hreflang", "")
        if hl:
            hreflang_tags.append(hl)
    has_hreflang = len(hreflang_tags) > 0

    return {
        "url": url,
        "page_type": classify_page_type(url, title, text[:500]),
        "title": title,
        "title_len": len(title),
        "meta_desc": meta_desc,
        "meta_desc_len": len(meta_desc),
        "canonical": canonical,
        "canonical_matches_url": canonical.rstrip("/") == url.rstrip("/") if canonical else False,
        "h1_count": h1_count,
        "h1_text": h1_text,
        "h2_count": len(h2_tags),
        "schema_types": schema_types,
        "has_schema": len(schema_types) > 0,
        "schema_valid": schema_valid,
        "og_tags": og,
        "has_og": bool(og.get("og:title")),
        "twitter_tags": twitter,
        "robots_meta": robots_meta,
        "is_noindex": "noindex" in robots_meta.lower(),
        "has_viewport": has_viewport,
        "has_charset": has_charset,
        "word_count": word_count,
        "images_total": len(all_imgs),
        "images_missing_alt": imgs_missing_alt,
        "internal_link_count": len(internal_links),
        "external_link_count": len(external_links),
        "has_privacy_link": has_privacy_link,
        "has_terms_link": has_terms_link,
        "is_https": is_https,
        "has_hreflang": has_hreflang,
        "hreflang_tags": hreflang_tags,
        "crawl_failed": False,
    }


def classify_page_type(url: str, title: str, text: str) -> str:
    path = urlparse(url).path.lower().rstrip("/")
    combined = (path + " " + title.lower() + " " + text.lower())

    if not path or path == "/":
        return "homepage"
    if any(x in path for x in ["/blog/", "/post/", "/article/", "/news/", "/stories/"]):
        return "blog_post"
    if any(x in path for x in ["/product/", "/products/", "/item/", "/shop/", "/buy/"]):
        return "product"
    if any(x in path for x in ["/category/", "/collection/", "/listing", "/search", "/filter"]):
        return "listing"
    if any(x in path for x in ["/about", "/about-us", "/who-we-are"]):
        return "about"
    if any(x in path for x in ["/contact", "/contact-us", "/reach-us"]):
        return "contact"
    if any(x in path for x in ["/pricing", "/plans", "/price", "/packages"]):
        return "pricing"
    if any(x in path for x in ["/privacy", "/terms", "/legal", "/disclaimer"]):
        return "legal"
    if any(x in path for x in ["/sitemap", "/robots"]):
        return "technical"
    if len(path.strip("/").split("/")) >= 2:
        return "detail"
    return "generic"


def fingerprint_site(pages: list, domain: str) -> dict:
    """Infer site type and characteristics from crawled pages."""
    all_text = " ".join(
        (p.get("title", "") + " " + p.get("h1_text", "") + " " + p.get("meta_desc", "")).lower()
        for p in pages if not p.get("crawl_failed")
    )

    SITE_SIGNALS = {
        "ecommerce":  ["add to cart", "buy now", "checkout", "product", "shop"],
        "directory":  ["listings", "find a", "verified", "registered", "directory"],
        "saas":       ["free trial", "sign up", "dashboard", "integrations", "features"],
        "blog":       ["min read", "posted by", "comments", "author"],
        "local_biz":  ["call us", "opening hours", "book appointment", "near me"],
        "healthcare": ["doctor", "clinic", "hospital", "patient", "appointment"],
        "legal":      ["lawyer", "attorney", "legal advice", "practice areas"],
        "edu":        ["course", "enroll", "certificate", "learn", "curriculum"],
    }

    scores = {k: sum(1 for s in v if s in all_text) for k, v in SITE_SIGNALS.items()}
    detected_type = max(scores, key=scores.get) if any(scores.values()) else "general"

    YMYL_TYPES = {"healthcare", "legal", "ecommerce"}
    is_ymyl = detected_type in YMYL_TYPES

    # Detect likely CMS from headers/patterns
    urls = [p.get("url","") for p in pages]
    cms_hint = "unknown"
    if any("wp-content" in u or "wp-json" in u for u in urls):
        cms_hint = "WordPress"
    elif any("_next" in u for u in urls):
        cms_hint = "Next.js"
    elif any("myshopify" in u or "/collections/" in u for u in urls):
        cms_hint = "Shopify"
    elif any("webflow" in u for u in urls):
        cms_hint = "Webflow"

    # Collect all sitemap URLs that were successfully reached (added as technical pages)
    sitemap_urls_found = [
        p.get("url", "") for p in pages
        if "sitemap" in p.get("url", "").lower() and not p.get("crawl_failed")
    ]

    return {
        "domain": domain,
        "detected_type": detected_type,
        "type_confidence_scores": scores,
        "is_ymyl": is_ymyl,
        "cms_hint": cms_hint,
        "page_count_crawled": len([p for p in pages if not p.get("crawl_failed")]),
        "page_types_found": list(set(p.get("page_type") for p in pages if not p.get("crawl_failed"))),
        "sitemap_urls_found": sitemap_urls_found,
        "audit_timestamp": datetime.now().isoformat(),
    }


# ─────────────────────────────────────────────────────────────────
# MAIN: crawl with fallback
# ─────────────────────────────────────────────────────────────────

def _discover_sitemaps(base_domain: str) -> list:
    """Find sitemap URLs by parsing robots.txt Sitemap directives first, then standard paths."""
    sitemap_urls = []
    if not REQUESTS_AVAILABLE:
        return sitemap_urls
    # 1. Check robots.txt for Sitemap: directives (most reliable)
    try:
        r = requests.get(
            f"https://{base_domain}/robots.txt",
            headers={"User-Agent": "SEOAuditBot/1.0"},
            timeout=10,
        )
        if r.status_code == 200:
            for line in r.text.splitlines():
                if line.lower().startswith("sitemap:"):
                    url = line.split(":", 1)[1].strip()
                    if url:
                        sitemap_urls.append(url)
    except Exception:
        pass
    # 2. Fall back to standard paths if robots.txt had none
    if not sitemap_urls:
        for path in ["/sitemap.xml", "/sitemap_index.xml"]:
            sitemap_urls.append(f"https://{base_domain}{path}")
    return sitemap_urls


async def crawl_with_crawl4ai(start_url: str, max_pages: int = 50) -> list:
    base_domain = urlparse(start_url).netloc
    visited = set()
    pages = []

    async with AsyncWebCrawler(config=BROWSER_CONFIG) as crawler:
        seeds = [start_url]

        # Discover sitemaps from robots.txt + standard paths
        sitemap_urls = _discover_sitemaps(base_domain)
        for sitemap_url in sitemap_urls:
            try:
                r = await crawler.arun(url=sitemap_url, config=CRAWL_CONFIG)
                if r.success and "<loc>" in (r.html or ""):
                    urls = re.findall(r"<loc>([^<]+)</loc>", r.html)
                    seeds.extend([u for u in urls if urlparse(u).netloc == base_domain][:40])
                    break
            except Exception:
                pass

        # Homepage links
        try:
            r = await crawler.arun(url=start_url, config=CRAWL_CONFIG)
            if r.success:
                for link in (r.links.get("internal", []) or []):
                    href = link.get("href", "")
                    if href and base_domain in href:
                        seeds.append(href)
        except Exception:
            pass

        unique_seeds = list(dict.fromkeys(seeds))[:max_pages]
        total = len(unique_seeds)
        print(f"      Crawling {total} URLs...", flush=True)

        for i, url in enumerate(unique_seeds, 1):
            if url in visited:
                continue
            visited.add(url)
            try:
                result = await asyncio.wait_for(
                    crawler.arun(url=url, config=CRAWL_CONFIG),
                    timeout=45
                )
                if not result.success:
                    if i % 10 == 0 or i == total:
                        print(f"      Crawled {i}/{total} pages ({len(pages)} ok)", flush=True)
                    continue
                page = extract_page_signals(url, result.html or "", result.markdown or "")
                pages.append(page)
                if i % 10 == 0 or i == total:
                    print(f"      Crawled {i}/{total} pages ({len(pages)} ok)", flush=True)
                await asyncio.sleep(0.5)
            except asyncio.TimeoutError:
                pages.append({"url": url, "crawl_failed": True, "error": "timeout"})
                if i % 10 == 0:
                    print(f"      Crawled {i}/{total} pages ({len(pages)} ok)", flush=True)
            except Exception as e:
                pages.append({"url": url, "crawl_failed": True, "error": str(e)})

    return pages


def crawl_with_requests(start_url: str, max_pages: int = 50) -> list:
    """Fallback crawler using requests library."""
    base_domain = urlparse(start_url).netloc
    visited = set()
    pages = []
    queue = [start_url]

    # Discover sitemaps from robots.txt + standard paths
    sitemap_urls = _discover_sitemaps(base_domain)
    for sitemap_url in sitemap_urls:
        result = fetch_fallback(sitemap_url)
        if not result.get("crawl_failed") and "<loc>" in result.get("html", ""):
            urls = re.findall(r"<loc>([^<]+)</loc>", result["html"])
            queue.extend([u for u in urls if base_domain in u][:40])
            break

    for url in queue[:max_pages]:
        if url in visited:
            continue
        visited.add(url)
        result = fetch_fallback(url)
        if result.get("crawl_failed"):
            pages.append(result)
            continue
        page = extract_page_signals(url, result["html"], result["text"])
        pages.append(page)

    return pages


def assess_crawl_health(pages: list, seeds_attempted: int) -> dict:
    """
    Detect whether the crawl was blocked, partially blocked, or successful.
    Call BEFORE scoring. Blocked/degraded status is surfaced in the report.
    """
    total    = len(pages)
    failed   = sum(1 for p in pages if p.get("crawl_failed"))
    success  = total - failed
    indexable = sum(
        1 for p in pages
        if not p.get("crawl_failed")
        and not p.get("is_noindex")
        and p.get("page_type") not in ("technical",)
        and "sitemap" not in p.get("url", "").lower()
        and "robots.txt" not in p.get("url", "").lower()
    )
    failure_rate = failed / max(total, 1)

    health = {
        "status": "healthy",
        "pages_attempted": seeds_attempted,
        "pages_crawled":   success,
        "pages_indexable": indexable,
        "failure_rate":    round(failure_rate, 2),
        "warnings":        [],
        "recommendations": [],
    }

    # Signal 1: high failure rate
    if failure_rate > 0.5:
        health["status"] = "blocked"
        health["warnings"].append(
            f"{failed}/{total} pages failed ({failure_rate:.0%} failure rate). "
            "Site likely has bot protection (Cloudflare, Akamai, DataDome, etc.)."
        )

    # Signal 2: very few indexable pages despite many seeds
    if seeds_attempted > 20 and indexable < 5 and health["status"] != "blocked":
        health["status"] = "blocked"
        health["warnings"].append(
            f"Only {indexable} indexable pages from {seeds_attempted} attempted. "
            "Crawl was throttled or blocked."
        )

    # Signal 3: all pages share identical titles → CAPTCHA/challenge page served
    if success >= 4:
        titles = [p.get("title", "") for p in pages if not p.get("crawl_failed")]
        unique_titles = {t for t in titles if t}
        if len(unique_titles) <= 1:
            health["status"] = "blocked"
            health["warnings"].append(
                "All crawled pages have identical titles — likely a CAPTCHA or "
                "bot-challenge page was served instead of real content."
            )

    # Signal 4: bot-protection signatures in first page HTML
    if success >= 1 and health["status"] != "blocked":
        first = next((p for p in pages if not p.get("crawl_failed")), None)
        if first:
            sample = (first.get("title", "") + " " + first.get("meta_desc", "")).lower()
            sigs = ["captcha", "challenge", "verify you are human", "access denied",
                    "cloudflare", "ddos protection", "checking your browser",
                    "datadome", "perimeterx", "incapsula"]
            hit = next((s for s in sigs if s in sample), None)
            if hit:
                health["status"] = "blocked"
                health["warnings"].append(
                    f"Bot protection signature detected ('{hit}'). "
                    "Crawled data may not reflect actual site content."
                )

    # Signal 5: degraded (not fully blocked, just limited)
    if health["status"] == "healthy" and indexable < 10 and seeds_attempted > 30:
        health["status"] = "degraded"
        health["warnings"].append(
            f"Only {indexable} indexable pages despite {seeds_attempted} URLs discovered. "
            "Some pages may have timed out or been rate-limited."
        )

    if health["status"] == "blocked":
        health["recommendations"] = [
            "Audit results are based on LIMITED DATA and may not represent the full site.",
            "Options: (1) Ask the site owner to whitelist the crawler IP, "
            "(2) Re-run with a longer delay between requests.",
        ]
    elif health["status"] == "degraded":
        health["recommendations"] = [
            "Results are directionally accurate but incomplete.",
            "Consider re-running with increased delays between requests.",
        ]

    return health


def main():
    parser = argparse.ArgumentParser(description="Crawl a website and extract SEO signals")
    parser.add_argument("url", help="Starting URL to crawl (e.g. https://example.com)")
    parser.add_argument("--max-pages", type=int, default=50)
    parser.add_argument("--output", help="Output JSON path (default: auto-named)")
    parser.add_argument("--mode", choices=["full","quick"], default="full",
                        help="full=50 pages, quick=5 pages")
    args = parser.parse_args()

    max_pages = 5 if args.mode == "quick" else args.max_pages
    domain = urlparse(args.url).netloc

    print(f"[crawl] Starting: {args.url} (max {max_pages} pages)")

    if CRAWL4AI_AVAILABLE:
        print("[crawl] Using crawl4ai (full JS rendering)")
        pages = asyncio.run(crawl_with_crawl4ai(args.url, max_pages))
    else:
        print("[crawl] crawl4ai not available — using requests fallback (static HTML only)")
        pages = crawl_with_requests(args.url, max_pages)

    fingerprint = fingerprint_site(pages, domain)

    output = {
        "fingerprint": fingerprint,
        "pages": pages,
    }

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = args.output or f"outputs/crawl_{domain.replace('.','_')}_{ts}.json"

    import os
    os.makedirs(os.path.dirname(out_path) if os.path.dirname(out_path) else ".", exist_ok=True)

    with open(out_path, "w") as f:
        json.dump(output, f, indent=2)

    crawled = sum(1 for p in pages if not p.get("crawl_failed"))
    failed = len(pages) - crawled
    print(f"[crawl] Done: {crawled} pages crawled, {failed} failures")
    print(f"[crawl] Site type: {fingerprint['detected_type']} | YMYL: {fingerprint['is_ymyl']}")
    print(f"[crawl] Output: {out_path}")
    return out_path


if __name__ == "__main__":
    main()
