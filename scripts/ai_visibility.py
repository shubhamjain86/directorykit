"""
ai_visibility.py — Analyze AI bot access and GEO (Generative Engine Optimization) readiness.

Checks:
  1. Three-tier AI bot access via robots.txt (search/user-fetch/training)
  2. llms.txt presence (informational only — no scoring impact)
  3. IndexNow implementation (Bing/Copilot visibility)

2026 context:
  - AI Overviews appear on 48% of Google queries
  - Blocking search-tier bots (OAI-SearchBot, PerplexityBot, Claude-SearchBot) kills AI citations
  - Training bots (GPTBot, ClaudeBot) are owner's choice — blocking is legitimate
  - llms.txt: 844K+ sites have it; no major LLM uses it for citations; Google doesn't support it
  - IndexNow: 80M+ sites; Bing/Yandex/Naver support; Google does NOT
  - Perplexity stealth crawling: confirmed by Cloudflare Aug 2025 — some bots bypass robots.txt

Usage:
    from ai_visibility import analyze_ai_visibility
    result = analyze_ai_visibility("example.com", homepage_html="...")
"""
from __future__ import annotations

import re
import socket
import urllib.request
import urllib.robotparser
import urllib.error
from typing import Optional


# ── Three-tier AI bot registry (2026) ─────────────────────────────────────────

AI_BOTS: dict[str, list[dict]] = {
    "search": [
        {
            "agent": "OAI-SearchBot",
            "label": "OpenAI SearchGPT",
            "note": "Feeds ChatGPT search & AI answers — blocking suppresses ChatGPT citations",
            "rec": "ALLOW",
        },
        {
            "agent": "PerplexityBot",
            "label": "Perplexity",
            "note": "Feeds Perplexity.ai answers — blocking removes you from Perplexity results",
            "rec": "ALLOW",
        },
        {
            "agent": "Claude-SearchBot",
            "label": "Anthropic Claude Search",
            "note": "Feeds Claude's web search feature — blocking suppresses Claude citations",
            "rec": "ALLOW",
        },
        {
            "agent": "bingbot",
            "label": "Microsoft Bing / Copilot",
            "note": "Feeds Bing search + Microsoft Copilot AI answers",
            "rec": "ALLOW",
        },
        {
            "agent": "DuckAssistBot",
            "label": "DuckDuckGo AI",
            "note": "Feeds DuckAssist AI answers",
            "rec": "ALLOW",
        },
    ],
    "user_fetch": [
        {
            "agent": "ChatGPT-User",
            "label": "ChatGPT Browse Mode",
            "note": "Fetches pages on demand when a ChatGPT user asks about your site",
            "rec": "ALLOW",
        },
        {
            "agent": "Claude-User",
            "label": "Claude Browse Mode",
            "note": "Fetches pages on demand when a Claude user asks about your site",
            "rec": "ALLOW",
        },
        {
            "agent": "Perplexity-User",
            "label": "Perplexity On-Demand",
            "note": "Fetches pages live during Perplexity searches",
            "rec": "ALLOW",
        },
    ],
    "training": [
        {
            "agent": "GPTBot",
            "label": "OpenAI Training",
            "note": "Harvests content to train GPT models — no direct traffic return",
            "rec": "OWNER_CHOICE",
        },
        {
            "agent": "ClaudeBot",
            "label": "Anthropic Training",
            "note": "Harvests content to train Claude models — no direct traffic return",
            "rec": "OWNER_CHOICE",
        },
        {
            "agent": "Google-Extended",
            "label": "Google Gemini Training",
            "note": "Harvests content for Gemini/Bard training — separate from Googlebot crawling",
            "rec": "OWNER_CHOICE",
        },
        {
            "agent": "CCBot",
            "label": "Common Crawl",
            "note": "Builds public web corpus used by many open-source LLMs",
            "rec": "OWNER_CHOICE",
        },
        {
            "agent": "meta-externalagent",
            "label": "Meta Llama Training",
            "note": "Harvests content for Meta AI/Llama model training",
            "rec": "OWNER_CHOICE",
        },
        {
            "agent": "Applebot-Extended",
            "label": "Apple Intelligence Training",
            "note": "Harvests content for Apple Intelligence model training",
            "rec": "OWNER_CHOICE",
        },
        {
            "agent": "Amazonbot",
            "label": "Amazon AI",
            "note": "Harvests content for Alexa and Amazon AI training",
            "rec": "OWNER_CHOICE",
        },
    ],
}


_HEADERS = {"User-Agent": "SEOAuditBot/1.0 (GEO analysis)"}
_TIMEOUT = 8


def _head(url: str) -> tuple[int, dict]:
    """Perform a HEAD request. Returns (status_code, headers_dict)."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            return resp.status, dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception:
        return 0, {}


def _get_text(url: str) -> tuple[int, str]:
    """GET a URL and return (status_code, body_text)."""
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            return resp.status, resp.read(32_768).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return 0, ""


def _parse_robots(domain: str) -> tuple[urllib.robotparser.RobotFileParser | None, str]:
    """Fetch and parse robots.txt. Returns (parser, raw_text)."""
    url = f"https://{domain}/robots.txt"
    status, body = _get_text(url)
    if status != 200 or not body.strip():
        # Try HTTP fallback
        url_http = f"http://{domain}/robots.txt"
        status, body = _get_text(url_http)
    if status != 200 or not body.strip():
        return None, ""
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(body.splitlines())
    return rp, body


def _check_bot_access(rp: urllib.robotparser.RobotFileParser | None, agent: str) -> str:
    """Returns 'allowed', 'blocked', or 'unknown'."""
    if rp is None:
        return "unknown"
    try:
        allowed = rp.can_fetch(agent, "/")
        return "allowed" if allowed else "blocked"
    except Exception:
        return "unknown"


def _check_llms_txt(domain: str) -> dict:
    """Check if /llms.txt is present."""
    status, _ = _head(f"https://{domain}/llms.txt")
    present = status == 200
    return {
        "present": present,
        "url": f"https://{domain}/llms.txt" if present else None,
        "note": (
            "Present — useful for developer IDE agents (Cursor, Cline, MCP servers). "
            "No measurable SEO or AI citation impact confirmed as of May 2026; "
            "Google does not support it."
            if present else
            "Not found — optional; no direct SEO or AI citation impact. "
            "Useful for developer tooling if your site has documentation."
        ),
        "score_impact": 0,
    }


def _check_indexnow(domain: str, homepage_html: str = "") -> dict:
    """Check for IndexNow implementation."""
    # Detection signals:
    # 1. <meta name="indexnow" ...> in homepage HTML
    # 2. <link rel="indexnow" ...> in homepage HTML
    # 3. Common key file patterns at root (we try /indexnow.txt and common CMS patterns)
    in_html = bool(re.search(r'indexnow', homepage_html or "", re.I))

    # Try common key file URL patterns (Bing plugin generates {apikey}.txt at root)
    # We just check if any *.txt at root returns 200 with an indexnow-compatible key
    # Since we don't know the key, we can only check the HTML and headers
    status_root, headers_root = _head(f"https://{domain}/indexnow.txt")
    has_key_file = status_root == 200

    detected = in_html or has_key_file
    return {
        "detected": detected,
        "in_html": in_html,
        "has_key_file": has_key_file,
        "note": (
            "IndexNow detected — supports real-time indexing on Bing, Yandex, Naver. "
            "Microsoft reports 22% of Bing clicked results from IndexNow submissions (Dec 2025). "
            "Note: Google does NOT support IndexNow."
            if detected else
            "IndexNow not detected — Bing/Copilot indexing relies on standard crawl schedule. "
            "WordPress (Yoast, Rank Math, Microsoft plugin) and Shopify have 1-click setup. "
            "Cloudflare expanded IndexNow to all paid plans (Q4 2025)."
        ),
    }


def analyze_ai_visibility(domain: str, homepage_html: str = "") -> dict:
    """
    Analyze AI bot access and GEO readiness for a domain.

    Returns a structured dict with:
      - robots_txt_status: 'found' | 'not_found'
      - bot_matrix: per-bot access status + tier
      - search_bots_blocked: list of blocked critical bots
      - llms_txt: {present, url, note}
      - indexnow: {detected, note}
      - ai_score_inputs: pre-computed signals for seo_auditor.py scoring
    """
    print(f"      [AI Visibility] Analyzing {domain}...", flush=True)

    rp, robots_raw = _parse_robots(domain)
    robots_found = rp is not None

    bot_matrix: list[dict] = []
    search_bots_blocked: list[str] = []
    user_fetch_blocked: list[str] = []
    all_search_allowed = True

    for tier, bots in AI_BOTS.items():
        for bot in bots:
            access = _check_bot_access(rp, bot["agent"])
            if tier == "search" and access == "blocked":
                search_bots_blocked.append(bot["agent"])
                all_search_allowed = False
            if tier == "user_fetch" and access == "blocked":
                user_fetch_blocked.append(bot["agent"])
            bot_matrix.append({
                "tier": tier,
                "agent": bot["agent"],
                "label": bot["label"],
                "access": access,
                "rec": bot["rec"],
                "note": bot["note"],
            })

    llms_txt = _check_llms_txt(domain)
    indexnow = _check_indexnow(domain, homepage_html)

    # ── Perplexity stealth note ────────────────────────────────────────────────
    # Cloudflare (Aug 2025) confirmed Perplexity rotates user-agents to bypass robots.txt.
    # If PerplexityBot is blocked, we add an honest caveat.
    perplexity_blocked = any(b["agent"] == "PerplexityBot" and b["access"] == "blocked"
                             for b in bot_matrix)
    stealth_caveat = (
        "Note: Perplexity has been found to use rotating user-agents that bypass robots.txt "
        "(Cloudflare, Aug 2025). Blocking PerplexityBot may not fully prevent Perplexity from "
        "crawling — but it does prevent proper attribution and citation in Perplexity results."
        if perplexity_blocked else None
    )

    return {
        "robots_txt_status": "found" if robots_found else "not_found",
        "robots_txt_url": f"https://{domain}/robots.txt",
        "bot_matrix": bot_matrix,
        "search_bots_blocked": search_bots_blocked,
        "user_fetch_bots_blocked": user_fetch_blocked,
        "all_search_tier_allowed": all_search_allowed,
        "llms_txt": llms_txt,
        "indexnow": indexnow,
        "stealth_caveat": stealth_caveat,
        # Pre-computed signals consumed by seo_auditor.py
        "ai_score_inputs": {
            "all_search_bots_allowed": all_search_allowed,
            "search_bots_blocked_count": len(search_bots_blocked),
            "indexnow_detected": indexnow["detected"],
            "robots_found": robots_found,
        },
    }
