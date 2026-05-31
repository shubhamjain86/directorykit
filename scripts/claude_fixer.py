"""
claude_fixer.py — Generate copy-paste fix suggestions for the top issues using Claude Haiku.

Usage:
    from claude_fixer import generate_fixes
    fixes = generate_fixes(audit_data, max_issues=10)

Environment:
    ANTHROPIC_API_KEY — required
    CLAUDE_FIXER_MODEL — optional, defaults to claude-haiku-4-5
                         app.py sets this per-tier: Haiku for Audit + Action Plan,
                         Sonnet for Strategic Audit (better content rewrites + schema)
    CLAUDE_FIXER_CACHE_DIR — optional, defaults to outputs/fix_cache/

The fixer caches results keyed by (domain, issue_hash) to avoid re-billing on re-audits.
Each fix is a dict:
    {
        "issue_key": str,
        "title": str,
        "fix_text": str,         # copy-paste ready: code/config/HTML snippet or prose steps
        "fix_type": str,         # "code" | "config" | "prose"
        "estimated_minutes": int,
    }
"""

import os
import json
import hashlib
import time
from pathlib import Path
from typing import Optional

# ─── Model config ──────────────────────────────────────────────────────────────
DEFAULT_MODEL = os.environ.get("CLAUDE_FIXER_MODEL", "claude-haiku-4-5")
CACHE_DIR = Path(os.environ.get("CLAUDE_FIXER_CACHE_DIR", "outputs/fix_cache"))

# Max issues to generate fixes for per audit
MAX_ISSUES_DEFAULT = 10

# Priorities we'll generate fixes for (skip low — not worth API calls)
FIX_PRIORITIES = {"critical", "high", "medium"}


# ─── Cache helpers ─────────────────────────────────────────────────────────────

def _issue_hash(issue: dict) -> str:
    """Stable hash for an issue — same issue on same domain → same cache key."""
    key_parts = f"{issue.get('key','')}|{issue.get('title','')}|{issue.get('description','')[:120]}"
    return hashlib.sha256(key_parts.encode()).hexdigest()[:16]


def _cache_path(domain: str, issue_hash: str) -> Path:
    safe_domain = domain.replace(".", "_").replace("/", "_")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{safe_domain}_{issue_hash}.json"


def _load_cache(domain: str, issue_hash: str) -> Optional[dict]:
    p = _cache_path(domain, issue_hash)
    if p.exists():
        try:
            with open(p) as f:
                return json.load(f)
        except Exception:
            pass
    return None


def _save_cache(domain: str, issue_hash: str, result: dict):
    p = _cache_path(domain, issue_hash)
    try:
        with open(p, "w") as f:
            json.dump(result, f, indent=2)
    except Exception:
        pass


# ─── Prompt builder ────────────────────────────────────────────────────────────

def _build_prompt(issue: dict, audit_data: dict) -> str:
    domain = audit_data.get("domain", "the site")
    site_type = audit_data.get("site_type", "website")
    cms = audit_data.get("cms_hint", "unknown CMS")
    affected = issue.get("affected_urls", [])[:3]
    affected_str = "\n".join(f"  - {u}" for u in affected) if affected else "  (not specified)"

    return f"""You are an expert SEO engineer writing precise, copy-paste-ready fix instructions for a client.

SITE: {domain}
SITE TYPE: {site_type}
CMS / PLATFORM: {cms}

ISSUE:
Title: {issue.get('title', '')}
Category: {issue.get('category', '')}
Priority: {issue.get('priority', '')}
Description: {issue.get('description', '')}
Recommendation: {issue.get('recommendation', '')}

AFFECTED PAGES (sample):
{affected_str}

Write a concise, actionable fix. Follow these rules exactly:
1. Start with a one-sentence summary of what this fix achieves.
2. If a code/HTML/JSON-LD/config snippet is relevant, include it in a fenced code block. Make it ready to copy-paste — use placeholder values like {{PAGE_TITLE}}, {{DESCRIPTION}}, {{AUTHOR_NAME}} where site-specific values are needed.
3. If the fix is CMS-specific (WordPress, Shopify, Wix, etc.), give the exact UI path (e.g. "Shopify Admin → Online Store → Themes → Edit code → layout/theme.liquid").
4. Keep the total response under 300 words.
5. Do NOT include generic SEO advice — only the specific fix for this issue.
6. End with: "Estimated time: X minutes" where X is your honest estimate (1–120).

Output format:
FIX_TYPE: code|config|prose
---
[Your fix here]"""


# ─── Anthropic client (lazy init) ─────────────────────────────────────────────

_client = None


def _get_client():
    global _client
    if _client is not None:
        return _client

    try:
        import anthropic
    except ImportError:
        import subprocess, sys
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "anthropic", "--break-system-packages", "-q"],
            check=False,
        )
        import anthropic

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "ANTHROPIC_API_KEY environment variable not set. "
            "Claude fix suggestions require an Anthropic API key."
        )
    _client = anthropic.Anthropic(api_key=api_key)
    return _client


# ─── Single-issue fix ──────────────────────────────────────────────────────────

def _generate_single_fix(issue: dict, audit_data: dict) -> dict:
    """Call Claude (model set by CLAUDE_FIXER_MODEL env var) for one issue. Returns fix dict."""
    prompt = _build_prompt(issue, audit_data)
    client = _get_client()

    try:
        response = client.messages.create(
            model=DEFAULT_MODEL,
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
    except Exception as e:
        return {
            "issue_key": issue.get("key", ""),
            "title": issue.get("title", ""),
            "fix_text": f"[Fix generation failed: {e}]",
            "fix_type": "prose",
            "estimated_minutes": None,
            "error": str(e),
        }

    # Parse fix_type from first line
    fix_type = "prose"
    if raw.startswith("FIX_TYPE:"):
        first_line, _, body = raw.partition("\n")
        raw_type = first_line.replace("FIX_TYPE:", "").strip().lower()
        if raw_type in ("code", "config", "prose"):
            fix_type = raw_type
        # Remove the separator line if present
        body = body.lstrip("-").strip()
        fix_text = body
    else:
        fix_text = raw

    # Extract estimated minutes
    estimated_minutes = None
    for line in fix_text.splitlines():
        if "estimated time:" in line.lower():
            import re
            m = re.search(r"(\d+)", line)
            if m:
                estimated_minutes = int(m.group(1))
            break

    return {
        "issue_key": issue.get("key", ""),
        "title": issue.get("title", ""),
        "fix_text": fix_text,
        "fix_type": fix_type,
        "estimated_minutes": estimated_minutes,
    }


# ─── Main entry point ──────────────────────────────────────────────────────────

def generate_fixes(audit_data: dict, max_issues: int = MAX_ISSUES_DEFAULT) -> list[dict]:
    """
    Generate Claude Haiku fix suggestions for the top issues in audit_data.

    Returns a list of fix dicts, one per issue. Results are cached on disk
    keyed by (domain, issue_hash) — re-audits reuse cached fixes at zero cost.
    """
    domain = audit_data.get("domain", "unknown")
    issues = audit_data.get("issues", [])

    # Filter to actionable priorities, sort by priority weight
    priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    actionable = [
        i for i in issues
        if i.get("priority") in FIX_PRIORITIES
    ]
    actionable.sort(key=lambda i: priority_order.get(i.get("priority", "low"), 3))
    actionable = actionable[:max_issues]

    fixes = []
    for issue in actionable:
        ih = _issue_hash(issue)
        cached = _load_cache(domain, ih)
        if cached:
            print(f"[claude_fixer] cache hit: {issue.get('key','?')}")
            fixes.append(cached)
            continue

        print(f"[claude_fixer] generating fix: {issue.get('key','?')} ({issue.get('priority','')})")
        result = _generate_single_fix(issue, audit_data)
        _save_cache(domain, ih, result)
        fixes.append(result)

        # Small rate-limit courtesy pause between API calls
        time.sleep(0.3)

    return fixes


# ─── Attach fixes to audit_data in-place ──────────────────────────────────────

def attach_fixes_to_audit(audit_data: dict, max_issues: int = MAX_ISSUES_DEFAULT) -> dict:
    """
    Generate fixes and embed them into audit_data["claude_fixes"].
    Also stamps each matching issue with issue["claude_fix"] = fix dict.
    Returns modified audit_data (mutates in-place).
    """
    fixes = generate_fixes(audit_data, max_issues=max_issues)
    audit_data["claude_fixes"] = fixes

    # Index fixes by issue_key for quick lookup
    fix_by_key = {f["issue_key"]: f for f in fixes}

    for issue in audit_data.get("issues", []):
        key = issue.get("key", "")
        if key in fix_by_key:
            issue["claude_fix"] = fix_by_key[key]

    return audit_data


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python3 claude_fixer.py <audit_json_path>")
        sys.exit(1)

    with open(sys.argv[1]) as f:
        data = json.load(f)

    result = attach_fixes_to_audit(data)
    print(f"\nGenerated {len(result.get('claude_fixes', []))} fixes.")
    for fix in result.get("claude_fixes", []):
        print(f"\n{'='*60}")
        print(f"Issue: {fix['title']}")
        print(f"Type:  {fix['fix_type']}  |  ETA: {fix.get('estimated_minutes','?')} min")
        print(f"---")
        print(fix["fix_text"][:500])
