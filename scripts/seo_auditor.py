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
    category: str     # technical | meta | content | schema | performance | ai_visibility
    issue: str
    detail: str
    fix: str
    affected_urls: List[str] = field(default_factory=list)
    impact_estimate: str = ""
    platform_fix: Optional[dict] = field(default=None)  # CMS-specific fix from platform_fixes.py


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

    # ── Platform fix helper — available for ALL issue categories ──────────────
    # Loaded once here so every issues.append() below can use _issue_with_fix().
    _PLATFORM_FIXES_AVAILABLE = False
    try:
        from platform_fixes import resolve_fix as _resolve_fix
        _PLATFORM_FIXES_AVAILABLE = True
    except ImportError:
        pass

    cms_hint = fingerprint.get("cms_hint", "unknown")
    _base_ctx = {"domain": domain}   # always substituted into recipe step strings

    def _issue_with_fix(issue_key: str, context: dict = None, **kwargs) -> Issue:
        """Create an Issue and attach a CMS-specific platform fix if one exists."""
        iss = Issue(**kwargs)
        if _PLATFORM_FIXES_AVAILABLE:
            ctx = dict(_base_ctx)
            if context:
                ctx.update(context)
            pfix = _resolve_fix(issue_key, cms_hint, ctx)
            if pfix:
                iss.platform_fix = pfix
        return iss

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
    # TECHNICAL (max 25) — 5pts redistributed to AI Visibility
    # ─────────────────────────────────────────────
    tech_score = 25

    # HTTPS
    http_pages = [p["url"] for p in live if not p.get("is_https", True)]
    if http_pages:
        tech_score -= 8
        issues.append(_issue_with_fix(
            "http_not_https",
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
        issues.append(_issue_with_fix(
            "missing_canonical",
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
        issues.append(_issue_with_fix(
            "missing_sitemap",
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
        issues.append(_issue_with_fix(
            "missing_robots_txt",
            priority="medium", category="technical",
            issue="No robots.txt detected",
            detail=f"https://{domain}/robots.txt not found",
            fix=f"Create robots.txt at site root:\nUser-agent: *\nAllow: /\nSitemap: https://{domain}/sitemap.xml",
            impact_estimate="Crawlers may behave unpredictably without explicit crawl directives.",
        ))
    else:
        # Check for catastrophic Disallow: / blocking all crawlers
        robots_text = ""
        if robots_pages:
            robots_text = (robots_pages[0].get("text", "") or "").lower()
        # Pattern: User-agent: * followed by Disallow: / (with no subsequent Allow: /)
        import re as _re_robots
        _ua_star = _re_robots.search(r"user-agent\s*:\s*\*", robots_text)
        _disallow_all = _re_robots.search(r"disallow\s*:\s*/\s*(?:\n|$)", robots_text)
        _allow_override = _re_robots.search(r"allow\s*:\s*/(?:\s|\n|$)", robots_text)
        if _ua_star and _disallow_all and not _allow_override:
            tech_score -= 15  # catastrophic — dominates the score
            issues.append(_issue_with_fix(
                "robots_blocks_all",
                priority="critical", category="technical",
                issue="robots.txt blocks ALL crawlers (Disallow: /)",
                detail=(
                    "The robots.txt file contains 'User-agent: * / Disallow: /' with no Allow override. "
                    "This prevents Google, Bing, and ALL other crawlers from indexing any page on the site. "
                    "This is the single most common cause of sudden complete ranking loss."
                ),
                fix=(
                    "Edit /robots.txt immediately. Replace:\n"
                    "  User-agent: *\n  Disallow: /\n\nWith:\n"
                    "  User-agent: *\n  Allow: /\n"
                    f"  Sitemap: https://{domain}/sitemap.xml\n\n"
                    "After fixing, request re-indexing in Google Search Console (URL Inspection tool)."
                ),
                impact_estimate="CRITICAL: Site is invisible to all search engines. This must be fixed before any other SEO work.",
            ))

    # Hreflang — only flag partial implementation when site actually has multilingual content.
    # Single-language sites with one x-default tag should NOT trigger this check.
    indexable_pages = [p for p in live if is_indexable(p)]
    from urllib.parse import urlparse as _urlparse_h, parse_qs as _pqs_h
    import re as _re_h
    # Detect genuine multilingual signals: multiple distinct html_lang values,
    # or path-based language prefixes like /en/, /hi/, /es/
    distinct_langs = {p.get("html_lang", "") for p in indexable_pages if p.get("html_lang")}
    has_lang_paths = any(
        _re_h.match(r"^/[a-z]{2}(/|$)", _urlparse_h(p.get("url", "")).path)
        for p in indexable_pages
    )
    is_multilingual = len(distinct_langs) > 1 or has_lang_paths

    pages_with_hreflang = [p for p in indexable_pages if p.get("has_hreflang")]
    if pages_with_hreflang and is_multilingual:
        pages_missing_hreflang = [p for p in indexable_pages if not p.get("has_hreflang")]
        if pages_missing_hreflang:
            tech_score -= min(4, len(pages_missing_hreflang))
            issues.append(_issue_with_fix(
                "hreflang_partial",
                priority="high", category="technical",
                issue=f"Partial hreflang implementation — {len(pages_missing_hreflang)} pages missing hreflang tags",
                detail=f"{len(pages_with_hreflang)} pages have hreflang but {len(pages_missing_hreflang)} do not. Partial implementation causes GSC errors.",
                fix="Hreflang must be on ALL pages or Google ignores it entirely. Add hreflang tags to every page, or use a sitemap-level hreflang implementation.",
                affected_urls=[p["url"] for p in pages_missing_hreflang[:10]],
                impact_estimate="Partial hreflang causes Google to serve the wrong language version to international users.",
            ))

    tech_score = max(0, tech_score)

    # ─────────────────────────────────────────────
    # META (max 25)
    # ─────────────────────────────────────────────
    meta_score = 25

    # Missing titles — only flag indexable pages (skip XML sitemaps, robots.txt, noindexed)
    no_title = [p for p in live if not p.get("title") and is_indexable(p)]
    if no_title:
        meta_score -= min(10, len(no_title) * 3)
        issues.append(_issue_with_fix(
            "missing_title",
            priority="critical", category="meta",
            issue=f"Missing <title> tags ({len(no_title)} pages)",
            detail=f"Affected: {', '.join(p['url'] for p in no_title[:3])}",
            fix="Every page needs a unique <title> (50-60 chars). Format: '{Primary Keyword} in {Location} | {Brand}' or '{Product Name} — {Key Benefit} | {Brand}'.",
            affected_urls=[p["url"] for p in no_title[:10]],
            impact_estimate="Critical ranking signal — missing title means Google writes its own, usually poorly.",
        ))

    # Title too long — Google truncates around 580px (roughly 70 chars).
    # 51-70 chars is the healthy band. Flag >70 as truncation risk, <30 as too short.
    long_title = [p for p in live if p.get("title_len", 0) > 70 and is_indexable(p)]
    if long_title:
        meta_score -= min(4, len(long_title))
        issues.append(Issue(
            priority="medium", category="meta",
            issue=f"Title tags over 70 characters — likely truncated in search results ({len(long_title)} pages)",
            detail=f"Example: '{long_title[0]['title'][:80]}…' ({long_title[0]['title_len']} chars). Google truncates titles around 580px width (≈70 chars).",
            fix="Shorten to 51–70 characters. Use: '{Primary Keyword} | {Brand}' pattern. Keep the keyword near the start.",
            affected_urls=[p["url"] for p in long_title[:10]],
        ))
    # Short titles — informational flag
    short_title = [p for p in live if 0 < p.get("title_len", 0) < 30 and is_indexable(p)]
    if short_title:
        issues.append(Issue(
            priority="low", category="meta",
            issue=f"Title tags under 30 characters — may not be descriptive enough ({len(short_title)} pages)",
            detail=f"Example: '{short_title[0]['title']}' ({short_title[0]['title_len']} chars). Short titles miss keyword opportunities.",
            fix="Expand to 51–70 characters. Include the primary keyword and brand name.",
            affected_urls=[p["url"] for p in short_title[:10]],
        ))

    # Duplicate titles — only among indexable pages; skip junk/cookie-consent titles
    _JUNK_TITLE_LOWER = {
        "cookies button", "accept cookies", "cookie settings", "cookie policy",
        "privacy settings", "accept all cookies", "consent settings", "manage consent",
        "cookie preferences", "cookies", "we use cookies", "loading", "untitled",
    }
    def _is_paginated_url(url: str) -> bool:
        from urllib.parse import urlparse as _up2, parse_qs as _pqs
        import re as _re
        parsed = _up2(url)
        qs = _pqs(parsed.query)
        # Query-string pagination patterns
        if any(k in qs for k in ("page", "p", "pg", "paged", "offset", "start", "from")):
            return True
        path = parsed.path
        # Path-based pagination patterns (WordPress, Ghost, custom)
        return bool(_re.search(
            r"(/page/\d+|/p/\d+|/page-\d+|-\d+/$|/\d+/$)", path
        ))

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
        meta_score -= min(5, len(dupe_titles) * 1)
        example = next(iter(dupe_titles.items()))
        issues.append(Issue(
            priority="high", category="meta",
            issue=f"Duplicate title tags across multiple pages ({len(dupe_titles)} duplicate sets)",
            detail=f"'{example[0]}' appears on {len(example[1])} pages",
            fix="Each page needs a unique title. Include differentiating variables: city name, product name, category, year. Templates outputting the same title indicate a config issue.",
            impact_estimate="Google treats duplicate titles as low-quality content signals.",
        ))

    # Missing meta descriptions — only indexable pages.
    # Note: Google often auto-generates descriptions from page content (and sometimes
    # outperforms hand-written ones), so this is MEDIUM priority — not high.
    no_desc = [p for p in live if not p.get("meta_desc") and is_indexable(p)]
    if no_desc:
        meta_score -= min(5, len(no_desc) * 1)
        issues.append(_issue_with_fix(
            "missing_meta_description",
            priority="medium", category="meta",
            issue=f"Missing meta descriptions ({len(no_desc)} pages)",
            detail=f"Affected: {', '.join(p['url'] for p in no_desc[:3])}. Google auto-generates descriptions when absent but hand-written ones typically improve CTR.",
            fix="Add meta description (140–160 chars) to priority pages. Include primary keyword + clear value proposition. Google may still rewrite it — that's normal.",
            affected_urls=[p["url"] for p in no_desc[:10]],
            impact_estimate="Adding compelling meta descriptions typically lifts CTR by 5–15% on pages where Google uses yours.",
        ))

    # Missing OG tags — only indexable pages
    no_og = [p for p in live if not p.get("has_og") and is_indexable(p)]
    if no_og:
        meta_score -= min(4, len(no_og) // 3)
        issues.append(_issue_with_fix(
            "missing_og_tags",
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

    # Missing H1 — only indexable pages; also skip error pages (404/410/500) and
    # pages whose title suggests a "not found" state.
    def _is_error_page(p: dict) -> bool:
        status = p.get("status_code", 200) or 200
        if status in (404, 410, 500, 502, 503):
            return True
        title_lower = (p.get("title") or "").lower()
        return any(kw in title_lower for kw in ("404", "not found", "page not found", "error 4"))

    no_h1 = [p for p in live if p.get("h1_count", 0) == 0 and is_indexable(p)
             and p.get("page_type") not in ["legal", "contact"]
             and not _is_error_page(p)]
    if no_h1:
        content_score -= min(8, len(no_h1) * 2)
        issues.append(_issue_with_fix(
            "missing_h1",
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

    # Thin content — exclude page types where brevity is legitimate by site type.
    # E-commerce product pages, listing pages, and detail pages are intentionally
    # compact — flagging them as "thin" produces false positives that destroy trust.
    _THIN_EXCLUDE = {
        "ecommerce": {"product", "listing", "detail", "homepage", "contact", "legal", "pricing", "location"},
        "directory":  {"listing", "detail", "location", "homepage", "contact", "legal"},
        "local_biz":  {"location", "detail", "homepage", "contact", "legal", "pricing"},
        "saas":       {"homepage", "pricing", "contact", "legal"},
    }
    thin_exclude = _THIN_EXCLUDE.get(site_type, {"homepage", "contact", "legal", "pricing"})
    thin = [p for p in live if p.get("word_count", 0) < 300 and is_indexable(p)
            and p.get("page_type") not in thin_exclude]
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
        issues.append(_issue_with_fix(
            "images_missing_alt",
            priority="medium", category="content",
            issue=f"Images missing descriptive alt text ({total_imgs_missing} images)",
            detail="Alt text is required for accessibility compliance and image search indexing.",
            fix="Add descriptive alt text to all content images. Pattern: describe what's shown + include relevant keyword where natural. Decorative images: use alt='' (empty, not missing).",
            impact_estimate="Missing alt text loses image search traffic and can trigger accessibility audit failures (WCAG 2.1 Level AA).",
        ))

    # ── Topic-cluster orphan detection (Sprint 4) ──────────────────────────────
    # Build inbound internal-link count for each page URL.
    # Pages with ≤1 inbound internal link (excluding nav/footer patterns) are
    # "orphans" that don't earn topical authority signals in Google's link graph.
    from urllib.parse import urlparse as _up
    _url_to_inbound: dict = {}
    for p in live:
        p_url_norm = p.get("url", "").rstrip("/")
        if p_url_norm not in _url_to_inbound:
            _url_to_inbound[p_url_norm] = 0
        for out_href in p.get("internal_links_out", []):
            # Normalise relative → absolute
            if out_href.startswith("/"):
                base = f"https://{domain}"
                out_href = base + out_href
            out_norm = out_href.rstrip("/")
            if out_norm and out_norm != p_url_norm:
                _url_to_inbound[out_norm] = _url_to_inbound.get(out_norm, 0) + 1

    content_pages = [
        p for p in live if is_indexable(p)
        and p.get("page_type") in ("blog_post", "article", "product")
        and p.get("word_count", 0) >= 200
    ]
    orphan_pages = [
        p for p in content_pages
        if _url_to_inbound.get(p.get("url", "").rstrip("/"), 0) <= 1
    ]
    if len(orphan_pages) >= 3 and len(content_pages) > 0:
        orphan_pct = len(orphan_pages) / len(content_pages)
        if orphan_pct >= 0.4:
            content_score -= min(6, len(orphan_pages) // 2)
            issues.append(Issue(
                priority="high", category="content",
                issue=f"Topical authority gap — orphan content pages ({len(orphan_pages)} pages with ≤1 inbound internal link)",
                detail=(
                    f"{len(orphan_pages)} of {len(content_pages)} content pages ({int(orphan_pct*100)}%) "
                    f"receive ≤1 internal link from other pages. Google's MUVERA algorithm uses link "
                    f"topology to assess topical authority clusters. Orphan pages don't accumulate authority."
                ),
                fix=(
                    "Build topic clusters: create or update pillar pages that link to all related sub-pages. "
                    "Each content page should receive internal links from at least 2–3 related pages. "
                    "Add a 'Related articles' or 'You may also like' section at the bottom of each post."
                ),
                affected_urls=[p["url"] for p in orphan_pages[:10]],
                impact_estimate=(
                    "Google's March 2026 core update rewarded sites with strong topical cluster depth. "
                    "Connecting orphan pages can improve rankings across the entire topic cluster."
                ),
            ))

    # ── Semantic Depth / MUVERA readiness (Sprint 4) ───────────────────────────
    # Google's MUVERA algorithm (June 2025) uses multi-vector retrieval and rewards
    # topical depth, factual specificity, and structured content. Surface issues for
    # content pages that score poorly on these signals.
    _sem_content = [
        p for p in live if is_indexable(p)
        and p.get("page_type") in ("blog_post", "article")
        and p.get("word_count", 0) >= 300
    ]
    if _sem_content:
        low_factual = [p for p in _sem_content if p.get("factual_density", 0) < 1.0]
        no_lists    = [p for p in _sem_content if not p.get("has_list") and not p.get("has_table")]
        no_summary  = [p for p in _sem_content if not p.get("has_summary_block") and not p.get("snippet_eligible")]

        # Only raise issue if majority of content pages are affected
        if len(low_factual) / len(_sem_content) >= 0.6:
            issues.append(Issue(
                priority="medium", category="content",
                issue=f"Low factual density — content lacks specific data points ({len(low_factual)} pages)",
                detail=(
                    f"Google's MUVERA algorithm rewards pages with factual specificity. "
                    f"{len(low_factual)} content pages have fewer than 1 statistic, percentage, or date per 100 words."
                ),
                fix=(
                    "Add specific data points to each content page: statistics with sources, percentages, "
                    "dates, measurements, or research citations. Example: instead of 'many users' write '68% of users (Source: Study, 2025)'. "
                    "Aim for ≥2 verifiable data points per 100 words."
                ),
                affected_urls=[p["url"] for p in low_factual[:5]],
                impact_estimate="Pages with factual specificity are 4.3× more likely to be cited in AI Overviews.",
            ))

        if len(no_lists) / len(_sem_content) >= 0.6:
            issues.append(Issue(
                priority="low", category="content",
                issue=f"Missing structured content (lists/tables) on content pages ({len(no_lists)} pages)",
                detail=(
                    "AI systems (ChatGPT, Perplexity, Google AI Overviews) extract structured content — "
                    f"bullet lists, numbered steps, and comparison tables — far more reliably than prose paragraphs. "
                    f"{len(no_lists)} content pages have no lists or tables."
                ),
                fix=(
                    "Add at least one structured element to each content page: "
                    "a bulleted summary, numbered how-to steps, or a comparison table. "
                    "Position a key takeaways list near the top for maximum AI citation lift."
                ),
                affected_urls=[p["url"] for p in no_lists[:5]],
                impact_estimate="Structured content pages see up to +73% AI Overview citation rate vs. unstructured pages.",
            ))

    content_score = max(0, content_score)

    # ─────────────────────────────────────────────
    # SCHEMA (max 15) — 5pts redistributed to AI Visibility
    # ─────────────────────────────────────────────
    schema_score = 15

    # Homepage schema
    homepage = next((p for p in live if p.get("page_type") == "homepage"), None)
    if homepage and not homepage.get("has_schema"):
        schema_score -= 4
        issues.append(_issue_with_fix(
            "missing_schema_homepage",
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
    # Note: FAQPage rich results were restricted to gov/health sites in August 2023.
    # HowTo is the replacement for instructional/feature pages; Article for content pages.
    SCHEMA_BY_SITE = {
        "saas": {
            "product":   "SoftwareApplication → enables app rich results in search",
            "listing":   "ItemList → enables product list rich results",
            "detail":    "SoftwareApplication → enables feature/tool rich results",
            "blog_post": "Article → enables article rich results and AI citation signals",
            "pricing":   "WebPage → improves page entity understanding",
        },
        "ecommerce": {
            "product":   "Product + AggregateRating → enables price/rating in search",
            "listing":   "ItemList → enables product list rich results",
            "detail":    "Product + AggregateRating → enables price/rating in search",
            "blog_post": "Article → enables article rich results and AI citation signals",
            "pricing":   "WebPage → improves page entity understanding",
        },
        "local_biz": {
            "product":   "Product + AggregateRating → enables price/rating in search",
            "listing":   "ItemList → enables product list rich results",
            "detail":    "LocalBusiness / ProfessionalService → enables address/hours in search",
            "blog_post": "Article → enables article rich results and AI citation signals",
            "location":  "LocalBusiness → enables map pack appearance",
            "pricing":   "WebPage → improves page entity understanding",
        },
    }
    # Default fallback for unrecognized site types
    SCHEMA_DEFAULT = {
        "product":   "Product + AggregateRating → enables price/rating in search",
        "listing":   "ItemList → enables product list rich results",
        "detail":    "WebPage → improves entity understanding for search",
        "blog_post": "Article → enables article rich results and AI citation signals",
        "location":  "LocalBusiness → enables map pack appearance",
        "pricing":   "WebPage → improves page entity understanding",
    }
    SCHEMA_MAP = SCHEMA_BY_SITE.get(site_type, SCHEMA_DEFAULT)
    for ptype, smap in SCHEMA_MAP.items():
        cov = ptype_coverage.get(ptype, {})
        total = cov.get("total", 0)
        with_schema = cov.get("with_schema", 0)
        # Fire at ≥1 for high-value page types where even one unoptimized page matters
        _min_pages = 1 if ptype in ("product", "blog_post", "homepage") else 2
        if total >= _min_pages and with_schema / total < 0.5:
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

        # LCP issues — threshold tightened to 2.0s Good per March 2026 core update
        if lcp_status == "poor":
            perf_score = max(0, perf_score - 4)
            worst_lcp_ms = psi_summary.get("worst_lcp_ms", 0)
            issues.append(_issue_with_fix(
                "poor_lcp",
                priority="critical", category="performance",
                issue=f"Poor LCP — page takes {round(worst_lcp_ms/1000, 1)}s to load main content",
                detail=f"Largest Contentful Paint: {round(worst_lcp_ms/1000, 1)}s (Good: under 2.0s, Poor: over 4.0s — threshold tightened in March 2026 core update).",
                fix="Priority fixes: compress and lazy-load hero images, eliminate render-blocking JS/CSS, use a CDN, enable server-side caching. LCP image should be preloaded with <link rel='preload'>.",
                impact_estimate="Poor LCP is a direct Google ranking signal (Core Web Vitals). Fixing LCP typically improves mobile rankings within 3-4 weeks of re-crawl.",
            ))
        elif lcp_status == "needs_improvement":
            perf_score = max(0, perf_score - 2)
            worst_lcp_ms = psi_summary.get("worst_lcp_ms", 0)
            issues.append(_issue_with_fix(
                "poor_lcp",
                priority="high", category="performance",
                issue=f"LCP needs improvement — {round(worst_lcp_ms/1000, 1)}s (target: under 2.0s)",
                detail=f"LCP of {round(worst_lcp_ms/1000, 1)}s is in Google's 'Needs Improvement' range (2.0–4.0s). Google's March 2026 core update tightened the Good threshold from 2.5s to 2.0s.",
                fix="Optimize the largest element on each page (usually hero image or H1 block): compress images to WebP, add width/height attributes, preload the LCP image, use HTTP/2.",
                impact_estimate="Improving LCP to under 2.0s qualifies the site for Google's 'Good' CWV badge and positive ranking signal.",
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

        # INP (Interaction to Next Paint) — confirmed equal ranking signal March 2026
        # CrUX reports INP as a category; surface when real-user data shows SLOW/AVERAGE.
        inp_category = (psi_summary.get("worst_inp_category") or "").upper()
        inp_pages = psi_summary.get("crux_pages_with_inp", 0)
        if inp_pages > 0 and inp_category in ("SLOW", "AVERAGE"):
            inp_priority = "high" if inp_category == "SLOW" else "medium"
            perf_score = max(0, perf_score - (3 if inp_category == "SLOW" else 1))
            issues.append(Issue(
                priority=inp_priority, category="performance",
                issue=f"Real-user INP is {inp_category.title()} (target: under 200ms) — confirmed equal ranking signal",
                detail=(
                    f"CrUX field data across {inp_pages} page(s) shows INP is {inp_category.title()}. "
                    "INP (Interaction to Next Paint) measures responsiveness to all clicks and taps. "
                    "As of March 2026, INP is an equal ranking signal alongside LCP and CLS — "
                    "sites with SLOW INP see an average −0.8 position drop."
                ),
                fix=(
                    "Reduce JavaScript execution time: defer non-critical scripts, break up long tasks (>50ms), "
                    "use requestAnimationFrame for visual updates, avoid synchronous XHR. "
                    "Audit with Chrome DevTools → Performance Insights → INP breakdown. "
                    "TBT in Lighthouse is a lab proxy — prioritize CrUX INP for actual ranking impact."
                ),
                impact_estimate=f"Fixing INP to under 200ms directly improves Core Web Vitals ranking signals.",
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
    # EEAT — December 2025: now applies to ALL sites, not just YMYL
    # ─────────────────────────────────────────────
    has_about = any(p.get("page_type") == "about" for p in live)
    has_privacy = any("privacy" in p.get("url","").lower() for p in live)
    any_privacy_link = any(p.get("has_privacy_link") for p in live)

    # Privacy policy: critical for YMYL, high for all others
    if not has_privacy and not any_privacy_link:
        issues.append(_issue_with_fix(
            "missing_privacy_policy",
            priority="critical" if is_ymyl else "high", category="eeat",
            issue="No Privacy Policy page — required for GDPR compliance and Google trust signals",
            detail=(
                "Health, legal, and financial sites require a Privacy Policy. "
                "As of December 2025, E-E-A-T signals apply to ALL sites. "
                "Missing privacy policy = reduced trust signals for Google's quality raters."
            ),
            fix="Create /privacy page, link from footer on all pages. Minimum content: data collected, how it's used, contact for data requests.",
            impact_estimate="Trust failure — may suppress rankings. Required for GDPR. All sites need this post-December 2025 E-E-A-T expansion.",
        ))

    # About page: required for all content sites
    # Only flag if crawl was large enough to reasonably expect the about page,
    # OR if the homepage explicitly links to /about (proving it exists but wasn't crawled).
    if not has_about and site_type in ("blog", "news", "saas", "ecommerce", "healthcare", "legal", "finance"):
        pages_crawled = len(live)
        # Check if homepage links to an about page — if so, it exists but wasn't crawled
        homepage_links = []
        if homepage:
            homepage_links = homepage.get("internal_links_out", [])
        homepage_links_to_about = any("about" in (href or "").lower() for href in homepage_links)

        if pages_crawled < 30:
            # Too small a sample — skip this check; about page may simply not have been reached
            pass  # don't append the issue
        elif homepage_links_to_about:
            # Homepage links to an about page — it exists, just wasn't crawled; don't flag
            pass
        else:
            issues.append(Issue(
                priority="high" if is_ymyl else "medium", category="eeat",
                issue="No About page — weakens E-E-A-T across all site types (Google December 2025)",
                detail=(
                    "Google's December 2025 E-E-A-T expansion requires demonstrable expertise for all sites, not just YMYL. "
                    "No About page = unknown author/organization = reduced trust signals."
                ),
                fix="Create /about page: who runs the site, relevant credentials/experience, contact info, and (for content sites) editorial standards. Link from header navigation and footer.",
            ))

    # Bylines on content pages — for sites with blog/article content
    content_pages = [p for p in live if p.get("page_type") == "blog_post" and is_indexable(p)]
    if content_pages:
        pages_with_byline = sum(1 for p in content_pages if p.get("has_byline"))
        byline_pct = pages_with_byline / len(content_pages)
        if byline_pct < 0.5:
            issues.append(_issue_with_fix(
                "missing_author_bylines",
                priority="medium", category="eeat",
                issue=f"Author bylines missing on {len(content_pages) - pages_with_byline}/{len(content_pages)} content pages",
                detail=(
                    "Author attribution is an E-E-A-T signal for all sites since December 2025. "
                    "Pages without visible bylines receive weaker expertise signals from Google quality raters. "
                    "Article schema with author.sameAs (linking to LinkedIn or Wikipedia) is the strongest signal."
                ),
                fix=(
                    "Add a visible author byline to every content page. "
                    "Include: author name (linked to author bio page), publication date, last updated date. "
                    "In schema: Article with author as Person, include sameAs pointing to LinkedIn profile."
                ),
                impact_estimate="E-E-A-T improvement across all content. Author attribution is a top GEO citation signal — AI Overview citations 4.3× higher for pages with clear authorship.",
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
    # AI VISIBILITY / GEO (max 15)
    # 2026: AI Overviews on 48% of queries; structured data → +73% citation boost
    # ─────────────────────────────────────────────
    ai_score = 15
    ai_data = crawl_data.get("ai_visibility", {})
    ai_inputs = ai_data.get("ai_score_inputs", {})

    # Signal 1: AI search bot access (4 pts)
    if ai_data:
        search_blocked = ai_data.get("search_bots_blocked", [])
        all_search_allowed = ai_inputs.get("all_search_bots_allowed", True)
        robots_found = ai_inputs.get("robots_found", True)

        if search_blocked:
            blocked_count = len(search_blocked)
            ai_score -= min(4, blocked_count * 2)
            severity = "critical" if blocked_count >= 3 else "high"
            issues.append(_issue_with_fix(
                "ai_search_bot_blocked",
                priority=severity, category="ai_visibility",
                issue=f"{blocked_count} AI search bot(s) blocked — reducing ChatGPT/Perplexity/Claude citation potential",
                detail=(
                    f"Blocked: {', '.join(search_blocked)}. "
                    "These are search/retrieval bots that index your content for AI-generated answers. "
                    "Blocking them prevents your site from being cited in ChatGPT, Perplexity, Claude, and Microsoft Copilot responses. "
                    "AI Overviews now appear on 48% of Google queries (2026) — AI citation is a primary traffic channel."
                ),
                fix=(
                    f"Edit /robots.txt to allow these bots: {', '.join(search_blocked)}. "
                    "Add 'User-agent: {bot}\\nAllow: /' for each. "
                    "Training bots (GPTBot, ClaudeBot) can remain blocked — that's your choice. "
                    "Only search/retrieval bots need to be allowed for citation."
                ),
                impact_estimate=(
                    "Sites unblocking AI search bots saw +186% AI-attributed traffic in 90 days (2026 data). "
                    "AI citation is now decoupled from organic rank — a #5 result can be cited; #1 may not."
                ),
            ))
        elif not robots_found:
            issues.append(Issue(
                priority="medium", category="ai_visibility",
                issue="robots.txt not found — AI bot access is undefined",
                detail="Without robots.txt, AI bots default to full access (which is good for citations), but you have no control over training bots.",
                fix="Create /robots.txt with explicit Allow rules for search-tier bots and optional Disallow for training bots (GPTBot, ClaudeBot, Google-Extended) if you want to opt out of training data collection.",
                impact_estimate="Low immediate risk (bots default to allow), but adding robots.txt gives explicit control over training bot access.",
            ))
    else:
        # No AI visibility scan was run — don't penalize
        ai_score = None

    # Signal 2: IndexNow (1 pt)
    if ai_data and ai_inputs.get("indexnow_detected"):
        pass  # Full points for IndexNow
    elif ai_data and not ai_inputs.get("indexnow_detected"):
        ai_score = max(0, (ai_score or 15) - 1) if ai_score is not None else None
        issues.append(_issue_with_fix(
            "missing_indexnow",
            priority="low", category="ai_visibility",
            issue="IndexNow not detected — Bing/Copilot indexing relies on standard crawl schedule",
            detail=(
                "IndexNow enables real-time URL submission to Bing, Yandex, and Naver when content is published or updated. "
                "Microsoft reports 22% of Bing clicked results come from IndexNow submissions (Dec 2025). "
                "Google does NOT support IndexNow — this is purely for Bing/Copilot visibility."
            ),
            fix=(
                "WordPress: install Microsoft Bing Webmaster Tools plugin (free) or enable in Yoast SEO Premium / Rank Math. "
                "Shopify: may be built-in on newer plans — check Bing Webmaster Tools. "
                "Cloudflare: enabled for all paid plans (Q4 2025). "
                "Custom sites: generate a key at indexnow.org, upload key file, POST to api.indexnow.org on publish."
            ),
            impact_estimate="Faster Bing/Copilot indexing — especially valuable for news/content sites publishing frequently.",
        ))

    # Signal 3: GEO content structure signals (from crawl data)
    # Check: datePublished/dateModified on content pages via schema (Article schema includes these)
    article_pages = [p for p in live if p.get("page_type") == "blog_post" and is_indexable(p)]
    article_with_schema = [p for p in article_pages if "Article" in p.get("schema_types", [])]
    if article_pages and len(article_with_schema) / len(article_pages) < 0.5:
        # Article schema is the main carrier of datePublished/dateModified for AI citation
        if ai_score is not None:
            ai_score = max(0, ai_score - 2)
        issues.append(_issue_with_fix(
            "missing_schema_homepage",  # closest match for schema fix recipe
            priority="medium", category="ai_visibility",
            issue=f"Article schema lacks AI citation fields on {len(article_pages) - len(article_with_schema)}/{len(article_pages)} content pages",
            detail=(
                "Pages have JSON-LD schema but are missing the Article-specific fields that AI systems use for citations: datePublished, dateModified, and author with sameAs. "
                "Article schema carries datePublished, dateModified, and author.sameAs — "
                "the top structural signals for AI Overview citation. "
                "85% of AI Overview citations were published in the last 2 years; "
                "recently updated content appears 4.3× more in AI answers (2026 research). "
                "65% of ChatGPT-cited pages include structured data."
            ),
            fix=(
                "Add Article JSON-LD to all blog/content pages. Include: headline, datePublished (ISO 8601), "
                "dateModified, author (Person with sameAs pointing to LinkedIn/Wikipedia), "
                "image (1200x630px), publisher (Organization). "
                "This is the highest-leverage AI citation improvement for content sites."
            ),
            impact_estimate="+73% citation boost from structured data (2026 GEO research). Article schema is the #1 AI citation enabler for content sites.",
        ))

    # Ensure ai_score doesn't go negative
    if ai_score is not None:
        ai_score = max(0, ai_score)

    # ─────────────────────────────────────────────
    # FINAL SCORING
    # ─────────────────────────────────────────────
    if perf_score is not None and ai_score is not None:
        raw_total = tech_score + meta_score + content_score + schema_score + perf_score + ai_score
        raw_max   = 105 + 20  # 105 base + 20 performance
    elif perf_score is not None:
        raw_total = tech_score + meta_score + content_score + schema_score + perf_score
        raw_max   = 110
    elif ai_score is not None:
        raw_total = tech_score + meta_score + content_score + schema_score + ai_score
        raw_max   = 105
    else:
        raw_total = tech_score + meta_score + content_score + schema_score
        raw_max   = 90  # 25+25+25+15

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
            "technical_max": 25,
            "meta": meta_score,
            "meta_max": 25,
            "content": content_score,
            "content_max": 25,
            "schema": schema_score,
            "schema_max": 15,
            "ai_visibility": ai_score,
            "ai_visibility_max": 15 if ai_score is not None else None,
            "has_ai_visibility_data": ai_score is not None,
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
        # ai_visibility_data carries the full bot matrix, GEO signals, llms.txt, IndexNow
        # for reporters (scores.ai_visibility carries just the numeric score)
        "ai_visibility_data": ai_data if ai_data else None,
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
