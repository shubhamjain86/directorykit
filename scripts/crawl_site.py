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
    """Strip HTML tags to get approximate word content.
    Prefers <main> or <article> over full body to avoid nav/footer inflation (B19).
    """
    soup = BeautifulSoup(html, "html.parser")
    # Try semantic content containers first
    container = soup.find("main") or soup.find("article")
    if container:
        for tag in container(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        return " ".join(container.get_text(separator=" ").split())
    # Fallback: strip noise from full body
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

    # Images — only flag alt attribute that is completely absent, or filled with
    # meaningless placeholder text. alt="" is the W3C-correct marker for decorative
    # images and must NOT be flagged as missing.
    all_imgs = soup.find_all("img")
    _PLACEHOLDER_ALTS = {"image", "img", "photo", "picture", "untitled", "graphic"}
    imgs_missing_alt = sum(
        1 for img in all_imgs
        if "alt" not in img.attrs
        or img.get("alt", "").strip().lower() in _PLACEHOLDER_ALTS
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

    # html[lang] attribute — extracted here for hreflang multilingual gating
    html_tag = soup.find("html")
    html_lang = html_tag.get("lang", "") if html_tag else ""

    # ── E-E-A-T signals (2026 — now applies to ALL sites, not just YMYL) ──────
    # Byline / author attribution
    has_byline = bool(
        soup.find(attrs={"rel": "author"})
        or soup.find(class_=re.compile(r"byline|author", re.I))
        or soup.find("meta", attrs={"name": re.compile(r"^author$", re.I)})
        or soup.find(attrs={"itemprop": "author"})
    )
    # Author schema (Person with sameAs = authoritative identity)
    has_author_person_schema = any(
        t in ("Person", "Author") for t in schema_types
    )
    # dateModified visible — evergreen content should be updated
    date_modified = ""
    for meta_dm in soup.find_all("meta", attrs={"property": re.compile(r"article:modified_time", re.I)}):
        date_modified = meta_dm.get("content", "")
        break
    if not date_modified:
        for time_tag in soup.find_all("time", attrs={"itemprop": re.compile(r"dateModified", re.I)}):
            date_modified = time_tag.get("datetime", "")
            break
    has_date_modified = bool(date_modified)
    # datePublished
    date_published = ""
    for meta_dp in soup.find_all("meta", attrs={"property": re.compile(r"article:published_time", re.I)}):
        date_published = meta_dp.get("content", "")
        break
    if not date_published:
        for time_tag in soup.find_all("time", attrs={"itemprop": re.compile(r"datePublished", re.I)}):
            date_published = time_tag.get("datetime", "")
            break
    has_date_published = bool(date_published)
    # Outbound citation density — links to authoritative domains
    _AUTHORITY_DOMAINS = re.compile(
        r'\.(gov|edu|org)\b|wikipedia\.org|pubmed\.ncbi\.nlm\.nih\.gov|'
        r'reuters\.com|apnews\.com|bbc\.com|nytimes\.com|theguardian\.com', re.I
    )
    outbound_authority_links = sum(
        1 for href in external_links
        if _AUTHORITY_DOMAINS.search(href)
    )

    # ── MUVERA / Semantic Depth signals (Sprint 4) ─────────────────────────────
    # Google's MUVERA algorithm (June 2025) rewards topical depth, factual
    # specificity, and semantic entity coverage. These signals proxy for that.

    # Factual density: numbers, dates, percentages per 100 words
    _fact_patterns = re.compile(
        r'\b\d{1,3}(?:,\d{3})*(?:\.\d+)?%|\b\d{4}\b|\b\d+\s*(?:million|billion|thousand)\b'
        r'|\b\d+\s*(?:ms|px|kb|mb|gb|mph|kg|km|mi)\b',
        re.I
    )
    factual_count = len(_fact_patterns.findall(text)) if text else 0
    factual_density = round(factual_count / (word_count / 100), 2) if word_count >= 50 else 0.0

    # Heading frequency: h2 headings per 100 words (healthy ≥ 0.4)
    heading_frequency = round(len(h2_tags) / (word_count / 100), 2) if word_count >= 50 else 0.0

    # List / table presence in content area
    content_area = soup.find("main") or soup.find("article") or soup.find("body")
    has_list = bool(content_area and (content_area.find("ul") or content_area.find("ol"))) if content_area else False
    has_table = bool(content_area and content_area.find("table")) if content_area else False

    # Snippet-eligible: H2 as question + direct-answer paragraph immediately after (≤70 words)
    snippet_eligible = False
    if content_area:
        for h2 in (content_area.find_all("h2") or []):
            h2_txt = h2.get_text(" ", strip=True)
            if "?" in h2_txt or h2_txt.lower().startswith(("what", "how", "why", "when", "is ", "can ", "does ", "do ")):
                next_p = h2.find_next_sibling("p")
                if next_p:
                    p_words = len(next_p.get_text(" ", strip=True).split())
                    if 30 <= p_words <= 80:
                        snippet_eligible = True
                        break

    # Summary / TL;DR block present
    has_summary_block = bool(
        soup.find(class_=re.compile(r"summary|tldr|key.takeaways?|at.a.glance|highlights?", re.I))
        or soup.find(id=re.compile(r"summary|tldr|key.takeaways?", re.I))
    )

    # Semantic HTML completeness
    has_main_tag    = bool(soup.find("main"))
    has_article_tag = bool(soup.find("article"))

    # ── CMS detection signals (from HTML source — not from page URLs) ──────────
    # meta[name=generator] is the most reliable CMS signal
    cms_signals: list[str] = []
    gen_tag = soup.find("meta", attrs={"name": re.compile(r"^generator$", re.I)})
    gen_content = (gen_tag.get("content", "") if gen_tag else "").lower()
    # Scan link/script src and href for asset path fingerprints
    asset_paths = " ".join(
        tag.get("src", "") + " " + tag.get("href", "")
        for tag in soup.find_all(["script", "link"])
    )
    if "wordpress" in gen_content or "/wp-content/" in asset_paths or "/wp-json/" in asset_paths:
        cms_signals.append("WordPress")
    elif "next.js" in gen_content or "_next/static" in asset_paths:
        cms_signals.append("Next.js")
    elif "shopify" in gen_content or "cdn.shopify.com" in asset_paths or "/collections/" in url:
        cms_signals.append("Shopify")
    elif "squarespace" in gen_content or "static.squarespace.com" in asset_paths:
        cms_signals.append("Squarespace")
    elif "wix.com" in gen_content or "static.wixstatic.com" in asset_paths:
        cms_signals.append("Wix")
    elif "webflow" in gen_content or "assets.website-files.com" in asset_paths:
        cms_signals.append("Webflow")
    elif "ghost" in gen_content or "/ghost/api/" in asset_paths:
        cms_signals.append("Ghost")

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
        "html_lang": html_lang,
        # E-E-A-T signals (2026 — applies to all sites)
        "has_byline": has_byline,
        "has_author_person_schema": has_author_person_schema,
        "has_date_modified": has_date_modified,
        "has_date_published": has_date_published,
        "date_modified": date_modified,
        "date_published": date_published,
        "outbound_authority_links": outbound_authority_links,
        # MUVERA / Semantic Depth signals
        "factual_density": factual_density,
        "heading_frequency": heading_frequency,
        "has_list": has_list,
        "has_table": has_table,
        "snippet_eligible": snippet_eligible,
        "has_summary_block": has_summary_block,
        "has_main_tag": has_main_tag,
        "has_article_tag": has_article_tag,
        # Internal links as list (for orphan detection)
        "internal_links_out": internal_links,
        # CMS detection signals (aggregated in fingerprint_site)
        "cms_signals": cms_signals,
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
    # Single-segment slug-style path (e.g. /my-article-title) with hyphens and
    # substantial length is almost always an article — not a generic page.
    segments = [s for s in path.strip("/").split("/") if s]
    if len(segments) == 1 and "-" in segments[0] and len(segments[0]) > 12:
        return "blog_post"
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
        # blog/magazine signals weighted heavier — must beat topic-keyword matches
        "blog":       ["min read", "posted by", "comments", "author", "byline",
                       "written by", "published by", "editorial", "journalist"],
        "news":       ["breaking news", "reporter", "correspondent", "news desk",
                       "press release", "bureau", "exclusive"],
        "local_biz":  ["call us", "opening hours", "book appointment", "near me", "get directions"],
        # YMYL types — only classify when signals are unambiguous (structural, not topic)
        "healthcare": ["book a consultation", "find a doctor", "schedule appointment",
                       "patient portal", "our physicians", "medical team", "clinic hours"],
        "legal":      ["lawyer", "attorney", "legal advice", "practice areas",
                       "free consultation", "law firm", "barrister"],
        "finance":    ["interest rate", "mortgage", "loan calculator", "credit score",
                       "investment portfolio", "open an account", "brokerage",
                       "insurance premium", "sum assured", "savings account", "ifsc"],
        "crypto":     ["blockchain", "cryptocurrency", "staking", "defi", "nft", "web3",
                       "wallet address", "smart contract"],
        "edu":        ["course", "enroll", "certificate", "curriculum", "syllabus", "tuition"],
    }

    scores = {k: sum(1 for s in v if s in all_text) for k, v in SITE_SIGNALS.items()}

    # Structural blog signals (stronger than keyword matches in body text)
    # 1. Pages with Article schema type
    article_schema_pages = sum(
        1 for p in pages
        if not p.get("crawl_failed") and "Article" in p.get("schema_types", [])
    )
    if article_schema_pages >= 2:
        scores["blog"] = scores.get("blog", 0) + article_schema_pages * 2

    # 2. Page-type distribution — if ≥30% of crawled pages are blog_post, this is a blog/magazine
    ok_pages = [p for p in pages if not p.get("crawl_failed")]
    if ok_pages:
        blog_post_ratio = sum(1 for p in ok_pages if p.get("page_type") == "blog_post") / len(ok_pages)
        if blog_post_ratio >= 0.30:
            scores["blog"] = scores.get("blog", 0) + round(blog_post_ratio * 10)

    detected_type = max(scores, key=scores.get) if any(scores.values()) else "general"

    # Require at least 2 distinct YMYL signal hits before classifying as YMYL.
    # A lifestyle magazine that mentions "appointment" or "doctor" in an article
    # should NOT be classified as healthcare — that ruins the whole audit.
    YMYL_TYPES = {"healthcare", "legal", "finance", "crypto"}
    is_ymyl = (detected_type in YMYL_TYPES and scores.get(detected_type, 0) >= 2)

    # Detect CMS from per-page cms_signals (extracted from HTML in extract_page_signals)
    # Also fall back to URL-pattern matching for platforms that embed signals in page URLs
    cms_hint = "unknown"
    all_cms_signals = [
        sig for p in pages if not p.get("crawl_failed")
        for sig in p.get("cms_signals", [])
    ]
    if all_cms_signals:
        # Most common CMS signal wins
        from collections import Counter
        cms_hint = Counter(all_cms_signals).most_common(1)[0][0]
    else:
        # Fallback: URL-pattern matching (catches Shopify /collections/, Webflow hosting)
        urls = [p.get("url", "") for p in pages]
        if any("myshopify" in u or "/collections/" in u for u in urls):
            cms_hint = "Shopify"
        elif any("_next" in u for u in urls):
            cms_hint = "Next.js"
        elif any("webflow.io" in u for u in urls):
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

    # Signal 3: all pages share identical titles → CAPTCHA/challenge page served.
    # Exception: SPAs (Next.js, Nuxt, Gatsby, Vite) legitimately render a single
    # title on initial HTML before client-side routing sets per-route titles.
    # Detect framework signatures to avoid a false "blocked" verdict on SPAs.
    if success >= 4:
        titles = [p.get("title", "") for p in pages if not p.get("crawl_failed")]
        unique_titles = {t for t in titles if t}
        if len(unique_titles) <= 1:
            # Check if this is an SPA before flagging as blocked
            all_html = " ".join(
                p.get("title", "") + " " + p.get("meta_desc", "")
                for p in pages if not p.get("crawl_failed")
            )
            spa_signatures = ["__next_data__", "_next/", "nuxt", "gatsby", "__remix",
                              "vite", "react-root", "ng-version"]
            all_urls_text = " ".join(p.get("url", "") for p in pages)
            is_spa = any(sig in all_html.lower() or sig in all_urls_text.lower()
                         for sig in spa_signatures)
            if is_spa:
                health["warnings"].append(
                    "Single-page app detected — all pages share the same server-rendered title. "
                    "Ensure per-route title tags are set server-side (SSR/SSG) for Google to "
                    "index each page with a distinct title."
                )
            else:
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
