"""
seo_auditor.py — Run full SEO audit on crawled page data.
Input: crawl JSON from crawl_site.py
Output: scored audit JSON with prioritized fix list

Usage: python3 seo_auditor.py outputs/crawl_example_com_20260326.json
"""
import json
import sys
import argparse
import os
from datetime import datetime
from dataclasses import dataclass, field, asdict
from typing import List, Optional

try:
    import textstat
    TEXTSTAT_AVAILABLE = True
except ImportError:
    TEXTSTAT_AVAILABLE = False


@dataclass
class Issue:
    priority: str     # critical | high | medium | low
    category: str     # technical | meta | content | schema | eeat
    issue: str
    detail: str
    fix: str
    affected_urls: List[str] = field(default_factory=list)
    impact_estimate: str = ""


PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def run_audit(crawl_data: dict) -> dict:
    fingerprint   = crawl_data.get("fingerprint", {})
    pages         = crawl_data.get("pages", [])
    crawl_health  = crawl_data.get("crawl_health", {})
    domain        = fingerprint.get("domain", "unknown")
    site_type     = fingerprint.get("detected_type", "general")
    is_ymyl       = fingerprint.get("is_ymyl", False)

    live = [p for p in pages if not p.get("crawl_failed")]

    if not live:
        return {
            "domain": domain,
            "error": "No pages successfully crawled",
            "scores": {"total": 0, "grade": "F"},
            "crawl_health": crawl_health,
        }

    issues: List[Issue] = []

    # ── PSI data ──────────────────────────────────────────────
    psi_data    = crawl_data.get("psi_data", {})
    psi_summary = psi_data.get("summary", {})
    psi_results = psi_data.get("results", [])
    has_psi     = bool(psi_summary and psi_summary.get("avg_mobile_score") is not None)

    # ─────────────────────────────────────────────
    # HELPER FILTERS
    # ─────────────────────────────────────────────
    # "indexable" = pages that Google is expected to index.
    # Noindexed pages and technical files (XML sitemaps, robots.txt) don't
    # need titles, H1s, meta descriptions, canonicals, or OG tags — Google
    # never sees them in search results.
    _NON_CONTENT_TYPES = {"technical", "legal", "contact"}

    def is_indexable(p: dict) -> bool:
        """True if the page is a real SEO-relevant indexable page."""
        return (
            not p.get("is_noindex")
            and p.get("page_type") not in _NON_CONTENT_TYPES
        )

    # For the noindex audit check, we only want to flag pages that SHOULD be
    # indexed but aren't — i.e., content pages (not app/tool/auth pages).
    # App pages that have query-string params or known app paths are assumed
    # intentionally noindexed and should not be flagged.
    def is_should_be_indexed(p: dict) -> bool:
        """True if noindex on this page is likely a mistake (not intentional)."""
        from urllib.parse import urlparse
        parsed = urlparse(p.get("url", ""))
        # Pages with query strings are often app/tool pages — likely intentional
        if parsed.query:
            return False
        path = parsed.path.rstrip("/")
        # Known app/auth/tool path prefixes — always intentional
        _APP_PREFIXES = (
            "/create", "/editor", "/sign-in", "/login", "/signin",
            "/logout", "/account", "/dashboard", "/settings",
            "/cart", "/checkout", "/my-", "/app",
        )
        if any(path.startswith(pfx) for pfx in _APP_PREFIXES):
            return False
        # Only flag content page types
        return p.get("page_type") in {
            "homepage", "product", "listing", "blog_post",
            "pricing", "about", "detail", "generic",
        }

    # De-duplicate pages by normalised URL (strip trailing slash) so that
    # https://example.com and https://example.com/ don't count twice.
    seen_norm: set = set()
    deduped_live: list = []
    for p in live:
        norm = p.get("url", "").rstrip("/")
        if norm not in seen_norm:
            seen_norm.add(norm)
            deduped_live.append(p)
    live = deduped_live

    # ─────────────────────────────────────────────
    # TECHNICAL (max 30)
    # ─────────────────────────────────────────────
    tech_score = 30

    # HTTPS
    http_pages = [p["url"] for p in live if not p.get("is_https", True)]
    if http_pages:
        tech_score -= 8
        issues.append(Issue(
            priority="critical", category="technical",
            issue="Pages not served over HTTPS",
            detail=f"{len(http_pages)} page(s) on HTTP: {http_pages[0]}",
            fix="Enforce HTTPS at server/CDN level. All HTTP requests must 301-redirect to HTTPS. In Cloudflare: SSL/TLS → Always Use HTTPS.",
            affected_urls=http_pages[:5],
            impact_estimate="Security + Google ranking factor. Likely causing trust warnings in Chrome.",
        ))

    # Missing canonicals — only flag indexable pages (not noindexed, not technical files)
    missing_can = [p["url"] for p in live if not p.get("canonical") and is_indexable(p)]
    if missing_can:
        tech_score -= min(8, len(missing_can) * 2)
        issues.append(Issue(
            priority="critical", category="technical",
            issue=f"Missing canonical tags ({len(missing_can)} pages)",
            detail=f"Pages without canonical: {', '.join(missing_can[:3])}{'...' if len(missing_can) > 3 else ''}",
            fix="Add <link rel='canonical' href='{{FULL_URL}}'> to <head> of every page. For CMS: Yoast/RankMath handles this. For custom code: set dynamically per page URL.",
            affected_urls=missing_can[:10],
            impact_estimate="Duplicate content risk — Google may index wrong version of pages.",
        ))

    # Noindex on pages that should be indexed (content pages, no query string, not app paths)
    noindex = [p["url"] for p in live if p.get("is_noindex") and is_should_be_indexed(p)]
    if noindex:
        tech_score -= min(8, len(noindex) * 4)
        issues.append(Issue(
            priority="critical", category="technical",
            issue=f"Content pages unexpectedly blocked from indexing ({len(noindex)} pages)",
            detail=f"noindex found on pages that appear to be content pages: {', '.join(noindex[:3])}",
            fix="Remove 'noindex' from robots meta tag on these pages. Check: CMS settings, .htaccess, plugin configs. Note: app/tool/login pages with noindex are usually intentional.",
            affected_urls=noindex[:10],
            impact_estimate="These pages will not appear in Google search results.",
        ))

    # Missing viewport — only flag indexable HTML pages (not XML sitemaps, not noindexed)
    no_viewport = [p["url"] for p in live if not p.get("has_viewport") and is_indexable(p)]
    if no_viewport:
        tech_score -= min(5, len(no_viewport) * 2)
        issues.append(Issue(
            priority="high", category="technical",
            issue=f"Missing viewport meta tag ({len(no_viewport)} pages)",
            detail=f"Affected: {', '.join(no_viewport[:3])}",
            fix="Add to every page <head>: <meta name='viewport' content='width=device-width, initial-scale=1.0'>",
            affected_urls=no_viewport[:10],
            impact_estimate="Mobile usability failure — Google uses mobile-first indexing.",
        ))

    # Sitemap — check crawled technical pages OR fingerprint.sitemap_urls_found
    # (fingerprint stores URLs declared in robots.txt via Sitemap: directives)
    sitemap_pages = [p for p in pages if "sitemap" in p.get("url","").lower()]
    has_sitemap = (
        bool(sitemap_pages and not sitemap_pages[0].get("crawl_failed"))
        or bool(fingerprint.get("sitemap_urls_found"))
    )

    if not has_sitemap:
        tech_score -= 5
        issues.append(Issue(
            priority="high", category="technical",
            issue="No sitemap.xml detected",
            detail=f"Checked common sitemap locations — none found or accessible",
            fix=f"Create sitemap.xml at https://{domain}/sitemap.xml listing all indexable pages. Submit to Google Search Console. For WordPress: use Yoast. For Next.js: add app/sitemap.ts.",
            impact_estimate="Google may miss crawling important pages without a sitemap.",
        ))

    # Robots.txt
    robots_pages = [p for p in pages if "robots.txt" in p.get("url","")]
    has_robots = bool(robots_pages and not robots_pages[0].get("crawl_failed"))
    if not has_robots:
        tech_score -= 4
        issues.append(Issue(
            priority="medium", category="technical",
            issue="No robots.txt detected",
            detail=f"https://{domain}/robots.txt not found",
            fix=f"Create robots.txt at site root:\nUser-agent: *\nAllow: /\nSitemap: https://{domain}/sitemap.xml",
            impact_estimate="Crawlers may behave unpredictably without explicit crawl directives.",
        ))

    # Hreflang — if ANY page has hreflang, check that ALL indexable pages have it
    # (partial hreflang implementation causes "hreflang errors" in GSC)
    indexable_pages = [p for p in live if is_indexable(p)]
    pages_with_hreflang = [p for p in indexable_pages if p.get("has_hreflang")]
    if pages_with_hreflang:
        pages_missing_hreflang = [p for p in indexable_pages if not p.get("has_hreflang")]
        if pages_missing_hreflang:
            tech_score -= min(4, len(pages_missing_hreflang))
            issues.append(Issue(
                priority="high", category="technical",
                issue=f"Partial hreflang implementation — {len(pages_missing_hreflang)} pages missing hreflang tags",
                detail=f"{len(pages_with_hreflang)} pages have hreflang but {len(pages_missing_hreflang)} do not. Partial implementation causes GSC errors.",
                fix="Hreflang must be on ALL pages or Google ignores it entirely. Add hreflang tags to every page, or use a sitemap-level hreflang implementation.",
                affected_urls=[p["url"] for p in pages_missing_hreflang[:10]],
                impact_estimate="Partial hreflang causes Google to serve the wrong language version to international users.",
            ))
    elif len(indexable_pages) > 5 and fingerprint.get("cms_hint") != "unknown":
        # Site has enough pages — note hreflang absence as informational if multilingual signals exist
        # (only flag if the site appears to target multiple languages, detected via page structure)
        pass  # Don't flag absence of hreflang unless we detect language signals

    tech_score = max(0, tech_score)

    # ─────────────────────────────────────────────
    # META (max 25)
    # ─────────────────────────────────────────────
    meta_score = 25

    # Missing titles — only flag indexable pages (skip XML sitemaps, robots.txt, noindexed)
    no_title = [p for p in live if not p.get("title") and is_indexable(p)]
    if no_title:
        meta_score -= min(10, len(no_title) * 3)
        issues.append(Issue(
            priority="critical", category="meta",
            issue=f"Missing <title> tags ({len(no_title)} pages)",
            detail=f"Affected: {', '.join(p['url'] for p in no_title[:3])}",
            fix="Every page needs a unique <title> (50-60 chars). Format: '{Primary Keyword} in {Location} | {Brand}' or '{Product Name} — {Key Benefit} | {Brand}'.",
            affected_urls=[p["url"] for p in no_title[:10]],
            impact_estimate="Critical ranking signal — missing title means Google writes its own, usually poorly.",
        ))

    # Title too long
    long_title = [p for p in live if 0 < p.get("title_len", 0) > 60]
    if long_title:
        meta_score -= min(4, len(long_title))
        issues.append(Issue(
            priority="medium", category="meta",
            issue=f"Title tags over 60 characters — truncated in search results ({len(long_title)} pages)",
            detail=f"Example: '{long_title[0]['title'][:70]}...' ({long_title[0]['title_len']} chars)",
            fix="Shorten to 50-60 characters. Use: '{Keyword} | {Brand}' pattern. Remove filler words.",
            affected_urls=[p["url"] for p in long_title[:10]],
        ))

    # Duplicate titles — only among indexable pages; skip junk/cookie-consent titles
    _JUNK_TITLE_LOWER = {
        "cookies button", "accept cookies", "cookie settings", "cookie policy",
        "privacy settings", "accept all cookies", "consent settings", "manage consent",
        "cookie preferences", "cookies", "we use cookies", "loading", "untitled",
    }
    def _is_paginated_url(url: str) -> bool:
        from urllib.parse import urlparse as _up2, parse_qs as _pqs
        parsed = _up2(url)
        qs = _pqs(parsed.query)
        if any(k in qs for k in ("page", "p", "pg", "paged", "offset", "start")):
            return True
        import re as _re
        return bool(_re.search(r"/page/\d+", parsed.path))

    title_map: dict = {}
    for p in live:
        if not is_indexable(p):
            continue
        if _is_paginated_url(p.get("url", "")):
            continue  # paginated pages legitimately share titles
        t = p.get("title", "").strip()
        if t and t.lower() not in _JUNK_TITLE_LOWER:
            title_map.setdefault(t, []).append(p["url"])
    dupe_titles = {t: urls for t, urls in title_map.items() if len(urls) > 1}
    if dupe_titles:
        meta_score -= min(8, len(dupe_titles) * 2)
        example = next(iter(dupe_titles.items()))
        issues.append(Issue(
            priority="high", category="meta",
            issue=f"Duplicate title tags across multiple pages ({len(dupe_titles)} duplicate sets)",
            detail=f"'{example[0]}' appears on {len(example[1])} pages",
            fix="Each page needs a unique title. Include differentiating variables: city name, product name, category, year. Templates outputting the same title indicate a config issue.",
            impact_estimate="Google treats duplicate titles as low-quality content signals.",
        ))

    # Missing meta descriptions — only indexable pages
    no_desc = [p for p in live if not p.get("meta_desc") and is_indexable(p)]
    if no_desc:
        meta_score -= min(7, len(no_desc) * 2)
        issues.append(Issue(
            priority="high", category="meta",
            issue=f"Missing meta descriptions ({len(no_desc)} pages)",
            detail=f"Affected: {', '.join(p['url'] for p in no_desc[:3])}",
            fix="Add meta description (140-160 chars) to every page. Include primary keyword + compelling reason to click. Google often rewrites descriptions but having them improves CTR by 5-15%.",
            affected_urls=[p["url"] for p in no_desc[:10]],
            impact_estimate="Meta descriptions directly influence CTR in search results. 5-15% CTR lift is typical after adding compelling descriptions.",
        ))

    # Missing OG tags — only indexable pages
    no_og = [p for p in live if not p.get("has_og") and is_indexable(p)]
    if no_og:
        meta_score -= min(4, len(no_og) // 3)
        issues.append(Issue(
            priority="medium", category="meta",
            issue=f"Missing Open Graph tags ({len(no_og)} pages)",
            detail="OG tags control how pages appear when shared on WhatsApp, LinkedIn, Twitter.",
            fix="Add to every page: og:title, og:description, og:image (1200x630px), og:url. For WordPress: Yoast. For custom: add to <head> template.",
            affected_urls=[p["url"] for p in no_og[:10]],
            impact_estimate="Every share without OG tags shows an unformatted preview — hurts click-through from social and messaging platforms.",
        ))

    meta_score = max(0, meta_score)

    # ─────────────────────────────────────────────
    # CONTENT (max 25)
    # ─────────────────────────────────────────────
    content_score = 25

    # Missing H1 — only indexable pages (skip noindexed app pages, technical files)
    no_h1 = [p for p in live if p.get("h1_count", 0) == 0 and is_indexable(p)
             and p.get("page_type") not in ["legal","contact"]]
    if no_h1:
        content_score -= min(8, len(no_h1) * 2)
        issues.append(Issue(
            priority="critical", category="content",
            issue=f"Missing H1 heading ({len(no_h1)} pages)",
            detail=f"Affected: {', '.join(p['url'] for p in no_h1[:3])}",
            fix="Add exactly one H1 to each page containing the primary keyword. It should be the first visible heading — typically the page's main topic or title.",
            affected_urls=[p["url"] for p in no_h1[:10]],
            impact_estimate="H1 is the primary on-page keyword signal for Google.",
        ))

    # Multiple H1s — informational only (Google confirmed not a ranking factor)
    multi_h1 = [p for p in live if p.get("h1_count", 0) > 1 and is_indexable(p)]
    if multi_h1:
        issues.append(Issue(
            priority="low", category="content",
            issue=f"Multiple H1 tags on same page ({len(multi_h1)} pages)",
            detail=f"Example: {multi_h1[0]['url']} has {multi_h1[0]['h1_count']} H1 tags. Note: Google has confirmed multiple H1s are not a ranking factor.",
            fix="Optional: consolidate to one H1 for cleaner structure. Not urgent — this does not affect rankings.",
            affected_urls=[p["url"] for p in multi_h1[:10]],
            impact_estimate="Cosmetic/structural concern only. No direct ranking impact per Google.",
        ))

    # Thin content — only indexable pages, exclude types where thin content is expected
    thin = [p for p in live if p.get("word_count", 0) < 300 and is_indexable(p)
            and p.get("page_type") not in ["homepage","contact","legal","pricing"]]
    if thin:
        content_score -= min(10, len(thin) * 2)
        issues.append(Issue(
            priority="high", category="content",
            issue=f"Thin content — pages under 300 words ({len(thin)} pages)",
            detail=f"Lowest: {min(thin, key=lambda x: x.get('word_count',0))['url']} "
                   f"({min(thin, key=lambda x: x.get('word_count',0)).get('word_count',0)} words)",
            fix="Expand each page to 300+ words of unique, useful content. Options: add FAQ section (5-8 questions), add descriptive intro, add related items section, add comparison table.",
            affected_urls=[p["url"] for p in thin[:10]],
            impact_estimate="Google thin-content filter can suppress entire domains with too many sub-300-word pages.",
        ))

    # Images missing alt
    total_imgs_missing = sum(p.get("images_missing_alt", 0) for p in live)
    if total_imgs_missing > 3:
        content_score -= min(5, total_imgs_missing // 3)
        issues.append(Issue(
            priority="medium", category="content",
            issue=f"Images missing descriptive alt text ({total_imgs_missing} images)",
            detail="Alt text is required for accessibility compliance and image search indexing.",
            fix="Add descriptive alt text to all content images. Pattern: describe what's shown + include relevant keyword where natural. Decorative images: use alt='' (empty, not missing).",
            impact_estimate="Missing alt text loses image search traffic and can trigger accessibility audit failures (WCAG 2.1 Level AA).",
        ))

    content_score = max(0, content_score)

    # ─────────────────────────────────────────────
    # SCHEMA (max 20)
    # ─────────────────────────────────────────────
    schema_score = 20

    # Homepage schema
    homepage = next((p for p in live if p.get("page_type") == "homepage"), None)
    if homepage and not homepage.get("has_schema"):
        schema_score -= 6
        issues.append(Issue(
            priority="high", category="schema",
            issue="No structured data (JSON-LD) on homepage",
            detail="Google cannot identify the site's entity type or build a Knowledge Panel.",
            fix="Add Organization + WebSite schema to homepage. Minimum required fields: @type, name, url, logo. This enables Google Knowledge Graph recognition and sitelinks.",
            impact_estimate="Missing entity recognition — site appears as an unknown entity to Google.",
        ))

    # Count schema coverage by page type — only indexable pages matter for rich results
    ptype_coverage: dict = {}
    for p in live:
        if not is_indexable(p):
            continue
        ptype = p.get("page_type", "generic")
        if ptype not in ptype_coverage:
            ptype_coverage[ptype] = {"total": 0, "with_schema": 0}
        ptype_coverage[ptype]["total"] += 1
        if p.get("has_schema"):
            ptype_coverage[ptype]["with_schema"] += 1

    # Rich result opportunity pages — schema recommendations are site-type aware
    SCHEMA_BY_SITE = {
        "saas": {
            "product":   "SoftwareApplication + FAQPage → enables app rich results in search",
            "listing":   "ItemList + FAQPage → enables FAQ accordions in search",
            "detail":    "SoftwareApplication + FAQPage → enables feature/tool rich results",
            "blog_post": "Article + FAQPage → enables article rich results",
            "pricing":   "FAQPage → enables FAQ accordions in search",
        },
        "ecommerce": {
            "product":   "Product + AggregateRating → enables price/rating in search",
            "listing":   "ItemList → enables product list rich results",
            "detail":    "Product + AggregateRating → enables price/rating in search",
            "blog_post": "Article + FAQPage → enables article rich results",
            "pricing":   "FAQPage → enables FAQ accordions in search",
        },
        "local_biz": {
            "product":   "Product + AggregateRating → enables price/rating in search",
            "listing":   "ItemList + FAQPage → enables FAQ accordions in search",
            "detail":    "LocalBusiness / ProfessionalService → enables address/hours in search",
            "blog_post": "Article + FAQPage → enables article rich results",
            "location":  "LocalBusiness + FAQPage → enables map pack appearance",
            "pricing":   "FAQPage → enables FAQ accordions in search",
        },
    }
    # Default fallback for unrecognized site types
    SCHEMA_DEFAULT = {
        "product":   "Product + AggregateRating → enables price/rating in search",
        "listing":   "ItemList + FAQPage → enables FAQ accordions in search",
        "detail":    "WebPage + FAQPage → enables FAQ rich results in search",
        "blog_post": "Article + FAQPage → enables article rich results",
        "location":  "LocalBusiness + FAQPage → enables map pack appearance",
        "pricing":   "FAQPage → enables FAQ accordions in search",
    }
    SCHEMA_MAP = SCHEMA_BY_SITE.get(site_type, SCHEMA_DEFAULT)
    for ptype, smap in SCHEMA_MAP.items():
        cov = ptype_coverage.get(ptype, {})
        total = cov.get("total", 0)
        with_schema = cov.get("with_schema", 0)
        if total >= 2 and with_schema / total < 0.5:
            schema_score -= 3
            issues.append(Issue(
                priority="high", category="schema",
                issue=f"Schema gap: {ptype} pages missing structured data ({total - with_schema}/{total})",
                detail=f"Only {with_schema}/{total} {ptype} pages have schema. Recommended: {smap.split('→')[0].strip()}",
                fix=f"Add {smap.split('→')[0].strip()} JSON-LD to all {ptype} pages. {smap.split('→')[1].strip() if '→' in smap else ''}",
                impact_estimate=f"Missing rich results: {smap.split('→')[1].strip() if '→' in smap else 'higher CTR from search results'}.",
            ))

    # Invalid schema JSON
    invalid_schema = [p["url"] for p in live if not p.get("schema_valid", True)]
    if invalid_schema:
        schema_score -= min(5, len(invalid_schema) * 2)
        issues.append(Issue(
            priority="high", category="schema",
            issue=f"Invalid JSON-LD found ({len(invalid_schema)} pages)",
            detail=f"Schema blocks with malformed JSON: {', '.join(invalid_schema[:3])}",
            fix="Validate JSON-LD at https://search.google.com/test/rich-results. Common cause: unescaped quotes in description strings. Fix with JSON.stringify() or ensure proper escaping.",
            affected_urls=invalid_schema[:10],
        ))

    schema_score = max(0, schema_score)

    # ─────────────────────────────────────────────
    # PERFORMANCE (max 20) — requires PSI data
    # ─────────────────────────────────────────────
    perf_score = None  # None = not measured (PSI not run)

    if has_psi:
        perf_score = 20
        mob_score   = psi_summary.get("avg_mobile_score", 0) or 0
        lcp_status  = psi_summary.get("worst_lcp_status")
        cls_status  = psi_summary.get("worst_cls_status")
        tbt_status  = psi_summary.get("worst_tbt_status")
        ttfb_status = psi_summary.get("worst_ttfb_status")
        crux_overall      = psi_summary.get("crux_overall")       # "FAST"|"AVERAGE"|"SLOW"|None
        crux_pages        = psi_summary.get("crux_pages_measured", 0)

        # ── Lab score (Lighthouse) ────────────────────────────────────────────
        # Lighthouse uses aggressive CPU/network throttling — results often look
        # worse than real-user experience, especially for CDN-heavy or SSR sites.
        if mob_score >= 90:
            lab_perf = 20
        elif mob_score >= 75:
            lab_perf = 16
        elif mob_score >= 50:
            lab_perf = 10
        elif mob_score >= 25:
            lab_perf = 5
        else:
            lab_perf = 0

        # ── CrUX field data floor (real users take priority over lab) ─────────
        # If real users report FAST/AVERAGE we never let the lab drag score below
        # a credible minimum. Without CrUX data we fall back to lab score.
        if crux_overall == "FAST" and crux_pages >= 1:
            crux_floor = 16   # real users are fast — at least 16/20
        elif crux_overall == "AVERAGE" and crux_pages >= 1:
            crux_floor = 8    # real users are average — at least 8/20
        else:
            crux_floor = 0    # SLOW or no data — no floor, lab score stands

        perf_score = max(lab_perf, crux_floor)

        # LCP issues
        if lcp_status == "poor":
            perf_score = max(0, perf_score - 4)
            worst_lcp_ms = psi_summary.get("worst_lcp_ms", 0)
            issues.append(Issue(
                priority="critical", category="performance",
                issue=f"Poor LCP — page takes {round(worst_lcp_ms/1000, 1)}s to load main content",
                detail=f"Largest Contentful Paint: {round(worst_lcp_ms/1000, 1)}s (Google threshold: under 2.5s = Good, over 4s = Poor)",
                fix="Priority fixes: compress and lazy-load hero images, eliminate render-blocking JS/CSS, use a CDN, enable server-side caching. LCP image should be preloaded with <link rel='preload'>.",
                impact_estimate="Poor LCP is a direct Google ranking signal (Core Web Vitals). Fixing LCP typically improves mobile rankings within 3-4 weeks of re-crawl.",
            ))
        elif lcp_status == "needs_improvement":
            perf_score = max(0, perf_score - 2)
            worst_lcp_ms = psi_summary.get("worst_lcp_ms", 0)
            issues.append(Issue(
                priority="high", category="performance",
                issue=f"LCP needs improvement — {round(worst_lcp_ms/1000, 1)}s (target: under 2.5s)",
                detail=f"LCP of {round(worst_lcp_ms/1000, 1)}s is in Google's 'Needs Improvement' range (2.5–4s).",
                fix="Optimize the largest element on each page (usually hero image or H1 block): compress images to WebP, add width/height attributes, preload the LCP image, use HTTP/2.",
                impact_estimate="Improving LCP to under 2.5s qualifies the site for Google's 'Good' CWV badge and positive ranking signal.",
            ))

        # CLS issues
        if cls_status == "poor":
            perf_score = max(0, perf_score - 3)
            worst_cls = psi_summary.get("worst_cls", 0)
            issues.append(Issue(
                priority="high", category="performance",
                issue=f"Poor CLS — layout shifts while page loads (CLS: {round(worst_cls, 3)})",
                detail=f"Cumulative Layout Shift: {round(worst_cls, 3)} (threshold: under 0.1 = Good, over 0.25 = Poor). Elements are moving after initial render.",
                fix="Add explicit width/height to all images and video elements. Avoid inserting content above existing content. Reserve space for ads/embeds. Don't use FOUT fonts without size-adjust.",
                impact_estimate="Poor CLS frustrates users — buttons shift before click. Direct Core Web Vitals ranking factor.",
            ))
        elif cls_status == "needs_improvement":
            worst_cls = psi_summary.get("worst_cls", 0)
            issues.append(Issue(
                priority="medium", category="performance",
                issue=f"CLS needs improvement (CLS: {round(worst_cls, 3)}, target: under 0.1)",
                detail=f"Some layout shift detected. Reserve space for dynamic elements and set image dimensions.",
                fix="Add width/height attributes to all images. Set min-height on ad slots and dynamic content containers. Test with Chrome DevTools → Performance tab.",
                impact_estimate="Reducing CLS improves user experience and CWV score.",
            ))

        # TBT/Responsiveness
        if tbt_status == "poor":
            perf_score = max(0, perf_score - 3)
            worst_tbt = psi_summary.get("worst_tbt_ms", 0)
            issues.append(Issue(
                priority="high", category="performance",
                issue=f"Poor responsiveness — Total Blocking Time {worst_tbt}ms (target: under 200ms)",
                detail=f"TBT of {worst_tbt}ms indicates heavy JavaScript blocking the main thread. This affects INP (Interaction to Next Paint) — a Core Web Vitals metric.",
                fix="Defer non-critical JavaScript with async/defer. Break up long tasks (>50ms) into smaller chunks. Remove unused third-party scripts. Use a Web Worker for heavy computation.",
                impact_estimate="High TBT makes the page feel unresponsive. INP is a Core Web Vitals metric since March 2024.",
            ))
        elif tbt_status == "needs_improvement":
            worst_tbt = psi_summary.get("worst_tbt_ms", 0)
            issues.append(Issue(
                priority="medium", category="performance",
                issue=f"Responsiveness needs improvement — TBT {worst_tbt}ms (target: under 200ms)",
                detail=f"JavaScript is blocking the main thread for {worst_tbt}ms total.",
                fix="Audit JavaScript bundles with Chrome DevTools → Coverage tab. Defer analytics and chat widgets. Tree-shake unused code.",
                impact_estimate="Reducing TBT improves perceived interactivity and INP score.",
            ))

        # TTFB
        if ttfb_status == "poor":
            worst_ttfb = psi_summary.get("worst_ttfb_ms", 0)
            issues.append(Issue(
                priority="high", category="performance",
                issue=f"Slow server response time — TTFB {round(worst_ttfb/1000, 2)}s (target: under 0.8s)",
                detail=f"Time To First Byte of {round(worst_ttfb/1000, 2)}s. The server is slow to respond before any rendering can start.",
                fix="Enable server-side caching (Redis/Varnish). Use a CDN (Cloudflare, Fastly). Upgrade hosting if on shared hosting. For dynamic sites: add database query caching, reduce server-side processing.",
                impact_estimate="TTFB is the foundation of all other speed metrics. Slow TTFB blocks everything else.",
            ))

        # Top opportunities from Lighthouse
        top_opps = psi_summary.get("top_opportunities", [])
        if top_opps and mob_score < 80:
            opp_titles = "; ".join(o["title"] for o in top_opps[:3])
            issues.append(Issue(
                priority="medium", category="performance",
                issue=f"Lighthouse identified {len(top_opps)} performance opportunities",
                detail=f"Top opportunities: {opp_titles}",
                fix="Run a fresh Lighthouse audit in Chrome DevTools → Lighthouse tab for full details and code-level recommendations. Address the 'Opportunities' section in priority order.",
                impact_estimate="Implementing the top Lighthouse opportunities typically improves Performance score by 10-20 points.",
            ))

        perf_score = max(0, perf_score)

    # ─────────────────────────────────────────────
    # EEAT (advisory for YMYL sites — doesn't affect score but adds recommendations)
    # ─────────────────────────────────────────────
    if is_ymyl:
        has_about = any(p.get("page_type") == "about" for p in live)
        has_privacy = any("privacy" in p.get("url","").lower() for p in live)
        any_privacy_link = any(p.get("has_privacy_link") for p in live)

        if not has_privacy and not any_privacy_link:
            issues.append(Issue(
                priority="high", category="eeat",
                issue="No Privacy Policy page — required for YMYL sites",
                detail="Health, legal, and financial sites require a Privacy Policy for GDPR/compliance and Google trust signals.",
                fix=f"Create /privacy page, link from footer on all pages. Minimum content: data collected, how it's used, contact for data requests.",
                impact_estimate="YMYL trust failure — may suppress rankings on health/legal/financial queries.",
            ))

        if not has_about:
            issues.append(Issue(
                priority="medium", category="eeat",
                issue="No About page — weakens EEAT for YMYL site",
                detail="Google requires demonstrable expertise for YMYL content. No About page = unknown author/organization.",
                fix="Create /about page: who runs the site, relevant credentials/experience, data sourcing methodology, physical address or contact info.",
            ))

    # ─────────────────────────────────────────────
    # GSC DATA (informational — no score changes)
    # ─────────────────────────────────────────────
    gsc_data = crawl_data.get("gsc_data")
    if gsc_data and not gsc_data.get("error"):
        total_clicks      = gsc_data.get("total_clicks", 0)
        total_impressions = gsc_data.get("total_impressions", 0)
        avg_position      = gsc_data.get("avg_position", 0)
        poor_ctr_queries  = gsc_data.get("poor_ctr_queries", [])

        # Flag: zero clicks despite meaningful impression volume.
        # We require ≥100 impressions before flagging — below that the site is
        # simply too new / unindexed for the data to be actionable. Flagging
        # "no traffic" on a 2-week-old site with 50 impressions is noise.
        GSC_MIN_IMPRESSIONS_FOR_TRAFFIC_FLAG = 100
        if total_clicks == 0 and total_impressions >= GSC_MIN_IMPRESSIONS_FOR_TRAFFIC_FLAG and len(live) > 0:
            issues.append(Issue(
                priority="high", category="gsc",
                issue=(
                    f"No organic clicks despite {total_impressions:,} impressions — "
                    f"pages are visible but not compelling enough to click"
                ),
                detail=(
                    f"The site has {len(live)} crawlable pages and {total_impressions:,} impressions "
                    f"in {gsc_data.get('date_range_days', 90)} days, but zero clicks. "
                    f"Google is showing the site in results, but titles/descriptions are not "
                    f"compelling users to click through."
                ),
                fix=(
                    "Rewrite title tags to be action-oriented and keyword-rich. "
                    "Add meta descriptions to every page (140–160 chars). "
                    "Check that pages ranking aren't noindex or blocked by robots.txt."
                ),
                impact_estimate="Even a 1% CTR on current impressions would drive meaningful traffic.",
            ))

        # Flag: average ranking position too low (not on page 1)
        # Threshold: only meaningful with 1,000+ impressions.
        # Below that the average is dominated by branded / accidental queries
        # on a young site and is not actionable.
        GSC_MIN_IMPRESSIONS_FOR_POSITION = 1000
        if avg_position > 30 and total_impressions >= GSC_MIN_IMPRESSIONS_FOR_POSITION:
            issues.append(Issue(
                priority="medium", category="gsc",
                issue=(
                    f"Average ranking position {avg_position} — pages are not on page 1 "
                    f"for any significant queries"
                ),
                detail=(
                    f"Average position {avg_position} across {total_impressions:,} impressions. "
                    f"Page 1 results (positions 1–10) capture ~92% of clicks; "
                    f"positions beyond 30 receive negligible traffic."
                ),
                fix=(
                    "Focus content on fewer, more targeted keywords. "
                    "Build internal links to priority pages. "
                    "Improve content depth and E-E-A-T signals. "
                    "Earn backlinks to pages you want to rank higher."
                ),
                impact_estimate="Moving from position 30+ to page 1 can increase organic clicks by 10–50x.",
            ))

        # Flag: poor CTR queries (top 3 by impression volume)
        # Minimum 20 impressions per query — anything below is statistical noise
        # and produces unactionable, embarrassing recommendations.
        GSC_MIN_IMPRESSIONS_PER_QUERY = 20
        actionable_ctr_rows = [
            r for r in poor_ctr_queries
            if r.get("impressions", 0) >= GSC_MIN_IMPRESSIONS_PER_QUERY
        ]
        for row in actionable_ctr_rows[:3]:
            keys    = row.get("keys", [])
            query   = keys[0] if keys else row.get("query", "unknown")
            pos     = round(row.get("position", 0), 1)
            ctr_pct = round(row.get("ctr", 0) * 100, 2)
            impr    = row.get("impressions", 0)

            # Expected CTR benchmarks
            if pos <= 3:
                expected = "10–20%"
            elif pos <= 5:
                expected = "5–10%"
            else:
                expected = "2–5%"

            issues.append(Issue(
                priority="medium", category="gsc",
                issue=(
                    f"Low CTR for '{query}' — ranking position {pos} "
                    f"but only {ctr_pct}% CTR (expected {expected})"
                ),
                detail=(
                    f"'{query}' has {impr:,} impressions at position {pos} "
                    f"but only {ctr_pct}% CTR. "
                    f"Users are seeing this result but not clicking."
                ),
                fix=(
                    "Rewrite the title tag and meta description for this page to be more "
                    "compelling. Include the keyword naturally, add a clear value proposition, "
                    "and use a call-to-action. Consider adding schema markup to enable rich results."
                ),
                impact_estimate=(
                    f"Improving CTR from {ctr_pct}% to {expected} for '{query}' "
                    f"could add {int(impr * 0.05):,}–{int(impr * 0.15):,} extra clicks/period."
                ),
            ))

    # ─────────────────────────────────────────────
    # FINAL SCORING
    # ─────────────────────────────────────────────
    if perf_score is not None:
        raw_total = tech_score + meta_score + content_score + schema_score + perf_score
        raw_max   = 120
    else:
        raw_total = tech_score + meta_score + content_score + schema_score
        raw_max   = 100

    total = round(raw_total / raw_max * 100)
    grade = "A" if total >= 85 else "B" if total >= 70 else "C" if total >= 55 else "D"

    issues.sort(key=lambda i: PRIORITY_ORDER.get(i.priority, 9))

    # Summary counts
    issue_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for i in issues:
        issue_counts[i.priority] = issue_counts.get(i.priority, 0) + 1

    return {
        "domain": domain,
        "site_type": site_type,
        "is_ymyl": is_ymyl,
        "cms_hint": fingerprint.get("cms_hint", "unknown"),
        "audit_timestamp": datetime.now().isoformat(),
        "scores": {
            "total": total,
            "grade": grade,
            "technical": tech_score,
            "technical_max": 30,
            "meta": meta_score,
            "meta_max": 25,
            "content": content_score,
            "content_max": 25,
            "schema": schema_score,
            "schema_max": 20,
            "performance": perf_score,
            "performance_max": 20 if perf_score is not None else None,
            "has_performance_data": perf_score is not None,
        },
        "stats": {
            "pages_crawled": len(live),
            "pages_indexable": len(indexable_pages),
            "crawl_failures": len(pages) - len(live),
            "page_types_found": list(ptype_coverage.keys()),
            "pages_with_schema": sum(1 for p in indexable_pages if p.get("has_schema")),
            "pages_with_title": sum(1 for p in indexable_pages if p.get("title")),
            "pages_with_h1": sum(1 for p in indexable_pages if p.get("h1_count", 0) > 0),
            "avg_word_count": int(
                sum(p.get("word_count",0) for p in indexable_pages)
                / max(len(indexable_pages), 1)
            ),
        },
        "issue_summary": issue_counts,
        "schema_coverage": ptype_coverage,
        "crawl_health": crawl_health,
        "psi_data": psi_data if has_psi else None,
        "gsc_data": gsc_data if (gsc_data and not gsc_data.get("error")) else None,
        "issues": [asdict(i) for i in issues],
        "top_10_fixes": [
            {
                "rank": idx + 1,
                "priority": i.priority,
                "category": i.category,
                "issue": i.issue,
                "fix": i.fix,
                "impact": i.impact_estimate,
            }
            for idx, i in enumerate(issues[:10])
        ],
        "executive_summary_data": {
            "grade": grade,
            "total_score": total,
            "critical_count": issue_counts.get("critical", 0),
            "high_count": issue_counts.get("high", 0),
            "biggest_issue": issues[0].issue if issues else "No issues found",
            "biggest_fix": issues[0].fix if issues else "",
            "quick_win": next((i.issue for i in issues if i.priority == "medium"), None),
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Score SEO audit from crawl data")
    parser.add_argument("crawl_json", help="Path to crawl JSON from crawl_site.py")
    parser.add_argument("--output", help="Output path for audit JSON")
    args = parser.parse_args()

    with open(args.crawl_json) as f:
        crawl_data = json.load(f)

    print(f"[audit] Processing {len(crawl_data.get('pages',[]))} pages...")
    audit = run_audit(crawl_data)

    # Auto-name output
    domain = audit["domain"].replace(".", "_")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = args.output or f"outputs/audit_{domain}_{ts}.json"

    os.makedirs(os.path.dirname(out_path) if os.path.dirname(out_path) else ".", exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(audit, f, indent=2)

    s = audit["scores"]
    ic = audit["issue_summary"]
    print(f"\n{'='*50}")
    print(f"  SEO AUDIT: {audit['domain']}")
    print(f"  Score: {s['total']}/100  Grade: {s['grade']}")
    print(f"  Technical: {s['technical']}/{s['technical_max']}  "
          f"Meta: {s['meta']}/{s['meta_max']}  "
          f"Content: {s['content']}/{s['content_max']}  "
          f"Schema: {s['schema']}/{s['schema_max']}")
    print(f"  Issues: {ic.get('critical',0)} critical, {ic.get('high',0)} high, "
          f"{ic.get('medium',0)} medium, {ic.get('low',0)} low")
    print(f"  Output: {out_path}")
    print(f"{'='*50}\n")
    return out_path


if __name__ == "__main__":
    main()
