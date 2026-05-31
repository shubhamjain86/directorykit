"""
platform_detector.py — Multi-signal CMS / platform detection.

Uses HTML patterns, asset URL hostnames, meta generators, and URL structures.
No external dependencies — pure Python.

Usage:
    from platform_detector import detect_platform
    cms, confidence = detect_platform(pages, domain)
    # → ("WordPress", 0.95) or ("unknown", 0.0)
"""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlparse


# ── Detection signal registry ──────────────────────────────────────────────────
# Each entry: signals that, when matched, increase confidence for a platform.
# Weight of each signal reflects how unique/reliable it is.

_PLATFORM_SIGNALS: dict[str, list[tuple[str, float, str]]] = {
    # (signal_type, weight, pattern)
    # signal_types: "url", "html_content", "meta_generator", "html_class", "asset_host"
    "WordPress": [
        ("url",            0.9, r"/wp-content/"),
        ("url",            0.9, r"/wp-json/"),
        ("url",            0.8, r"/wp-includes/"),
        ("html_content",   0.9, r'wp-content'),
        ("html_content",   0.9, r'wp-json'),
        ("html_content",   0.8, r'wp-includes'),
        ("meta_generator", 0.95, r"wordpress"),
        ("html_content",   0.7, r'class="wp-block'),
        ("html_content",   0.7, r'class="wp-'),
        ("html_content",   0.6, r"woocommerce"),
        ("asset_url",      0.9, r"/wp-content/"),
        ("asset_url",      0.9, r"/wp-json/"),
        ("asset_url",      0.8, r"/wp-includes/"),
    ],
    "Shopify": [
        ("url",            0.9, r"cdn\.shopify"),
        ("url",            0.9, r"myshopify\.com"),
        ("url",            0.8, r"/collections/"),
        ("url",            0.8, r"/products/"),
        ("html_content",   0.9, r'Shopify\.theme'),
        ("html_content",   0.8, r'"shopify"'),
        ("html_content",   0.7, r'data-shopify'),
        ("asset_host",     0.9, r"cdn\.shopifycdn\.com"),
    ],
    "Squarespace": [
        ("meta_generator", 0.95, r"squarespace"),
        ("html_content",   0.9, r"squarespace"),
        ("url",            0.9, r"static1\.squarespace\.com"),
        ("html_content",   0.8, r"data-squarespace"),
        ("asset_host",     0.9, r"static\d*\.squarespace\.com"),
    ],
    "Wix": [
        ("html_content",   0.9, r"wixsite\.com"),
        ("html_content",   0.9, r"static\.wixstatic\.com"),
        ("html_content",   0.8, r"wix-code"),
        ("asset_host",     0.9, r"static\.wixstatic\.com"),
        ("url",            0.8, r"wixsite\.com"),
    ],
    "Webflow": [
        ("url",            0.9, r"webflow\.io"),
        ("meta_generator", 0.95, r"webflow"),
        ("html_content",   0.8, r"data-wf-"),
        ("asset_host",     0.9, r"uploads-ssl\.webflow\.com"),
        ("asset_host",     0.9, r"assets-global\.website-files\.com"),
    ],
    "Framer": [
        ("html_content",   0.9, r"framer\.com"),
        ("asset_host",     0.9, r"framerusercontent\.com"),
        ("html_content",   0.8, r"framer-motion"),
        ("meta_generator", 0.9, r"framer"),
    ],
    "Ghost": [
        ("meta_generator", 0.95, r"ghost"),
        ("url",            0.9, r"/ghost/"),
        ("html_content",   0.8, r"ghost-"),
        ("html_content",   0.7, r"kg-card"),
    ],
    "Next.js": [
        ("html_content",   0.9, r"__NEXT_DATA__"),
        ("url",            0.8, r"/_next/"),
        ("html_content",   0.7, r"_next/static"),
        ("html_content",   0.7, r"next/image"),
    ],
    "Nuxt": [
        ("html_content",   0.9, r"__NUXT_DATA__"),
        ("html_content",   0.8, r"/_nuxt/"),
        ("html_content",   0.7, r"nuxt-"),
    ],
    "Gatsby": [
        ("html_content",   0.9, r"___gatsby"),
        ("html_content",   0.8, r"gatsby-"),
        ("url",            0.7, r"/static/[a-f0-9]{20}"),
    ],
    "Drupal": [
        ("meta_generator", 0.95, r"drupal"),
        ("url",            0.8, r"/sites/default/files/"),
        ("url",            0.8, r"/sites/all/"),
        ("html_content",   0.7, r"drupal"),
    ],
    "Joomla": [
        ("meta_generator", 0.95, r"joomla"),
        ("url",            0.8, r"/components/com_"),
        ("html_content",   0.7, r"joomla"),
    ],
    "Hugo": [
        ("meta_generator", 0.95, r"hugo"),
        ("html_content",   0.6, r"theme-hugo"),
    ],
    "HubSpot CMS": [
        ("html_content",   0.9, r"hubspot\.com"),
        ("url",            0.9, r"hs-scripts\.com"),
        ("html_content",   0.8, r"hbspt\."),
        ("asset_host",     0.9, r"f\.hubspotusercontent"),
    ],
}


def _all_html(pages: list[dict]) -> str:
    """Collect all raw HTML text from crawled pages for pattern matching."""
    parts = []
    for p in pages[:20]:
        if p.get("crawl_failed"):
            continue
        for key in ("raw_html", "html", "body_text"):
            val = p.get(key)
            if val and isinstance(val, str):
                parts.append(val[:10_000])
                break
    return " ".join(parts)


def _all_urls(pages: list[dict]) -> str:
    return " ".join(p.get("url", "") for p in pages if not p.get("crawl_failed"))


def _meta_generators(pages: list[dict]) -> list[str]:
    out = []
    for p in pages:
        for key in ("meta_generator", "generator"):
            v = p.get(key)
            if v and isinstance(v, str):
                out.append(v.lower())
    return out


def detect_platform(pages: list[dict], domain: str) -> tuple[str, float]:
    """
    Detect CMS/platform from crawl data.

    Returns (platform_name, confidence_0_to_1).
    confidence ≥ 0.7 = high confidence; < 0.3 = guess; 0.0 = unknown.
    """
    if not pages:
        return "unknown", 0.0

    all_html_lower = _all_html(pages).lower()
    all_urls_lower = _all_urls(pages).lower()
    generators = _meta_generators(pages)

    # Extract asset hostnames from image/script/link src/href patterns
    asset_hosts: set[str] = set()
    for m in re.finditer(r'(?:src|href)=["\']https?://([^/"\']+)', all_html_lower):
        asset_hosts.add(m.group(1))

    # Extract full asset URLs (src/href values, both relative and absolute)
    asset_urls_str = " ".join(
        m.group(1)
        for m in re.finditer(r'(?:src|href)=["\']([^"\']+)["\']', all_html_lower)
    )

    scores: dict[str, float] = {}
    # Track whether any single signal with weight >= 0.9 fired (high-confidence shortcut)
    high_confidence_match: dict[str, float] = {}

    for platform, signals in _PLATFORM_SIGNALS.items():
        score = 0.0
        for sig_type, weight, pattern in signals:
            try:
                matched = False
                if sig_type == "url":
                    matched = bool(re.search(pattern, all_urls_lower, re.I))
                elif sig_type == "html_content":
                    matched = bool(re.search(pattern, all_html_lower, re.I))
                elif sig_type == "meta_generator":
                    matched = any(re.search(pattern, g, re.I) for g in generators)
                elif sig_type == "asset_host":
                    matched = any(re.search(pattern, h, re.I) for h in asset_hosts)
                elif sig_type == "asset_url":
                    matched = bool(re.search(pattern, asset_urls_str, re.I))
                elif sig_type == "html_class":
                    matched = bool(re.search(pattern, all_html_lower, re.I))
                if matched:
                    score += weight
                    if weight >= 0.9:
                        high_confidence_match[platform] = max(
                            high_confidence_match.get(platform, 0.0), weight
                        )
            except re.error:
                pass
        if score > 0:
            scores[platform] = score

    if not scores:
        return "unknown", 0.0

    best = max(scores, key=lambda k: scores[k])
    best_score = scores[best]

    # A single high-confidence signal (weight ≥ 0.9) is sufficient for detection.
    # e.g. /wp-content/ in any asset URL → ("wordpress", 0.9) immediately.
    if best in high_confidence_match:
        confidence = high_confidence_match[best]
        return best, round(confidence, 2)

    # Normalize: each platform has different max possible score
    max_possible = sum(w for _, w, _ in _PLATFORM_SIGNALS.get(best, []))
    if max_possible == 0:
        confidence = 0.0
    else:
        confidence = min(1.0, best_score / max_possible)

    # Require at least one weak signal above noise threshold
    if best_score < 0.7:
        return "unknown", 0.0

    return best, round(confidence, 2)
