"""
md_reporter.py — Generate an AI-optimized Markdown audit report from audit JSON.

Usage:
    python3 md_reporter.py outputs/audit_example_com.json
    python3 md_reporter.py outputs/audit_example_com.json --output outputs/report_example.md

Or import and call:
    from md_reporter import build_md_report
    md = build_md_report(audit_data, "outputs/report_example.md")
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from datetime import datetime


# ─────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────

def _fmt_psi(value, suffix: str = "/100") -> str:
    """Format a PSI numeric value for display; returns 'N/A' when None."""
    if value is None:
        return "N/A"
    return f"{value}{suffix}"


def _trunc(url: str, n: int = 60) -> str:
    """Truncate URL for display in tables."""
    if len(url) <= n:
        return url
    # Strip scheme for display
    short = url.replace("https://", "").replace("http://", "")
    if len(short) <= n:
        return short
    return short[:n - 1] + "…"


def _priority_emoji(priority: str) -> str:
    return {
        "critical": "🔴 CRITICAL",
        "high":     "🟠 HIGH",
        "medium":   "🟡 MEDIUM",
        "low":      "⚪ LOW",
    }.get(priority.lower(), priority.upper())


def _score_status(score, max_score) -> str:
    if score is None:
        return "⚪ N/A"
    pct = score / max_score if max_score else 0
    if pct >= 0.85:
        return "✅ Good"
    if pct >= 0.6:
        return "⚠️ Fair"
    return "❌ Poor"


def _cwv_emoji(status: str) -> str:
    return {
        "good":             "✅",
        "needs_improvement":"⚠️",
        "poor":             "❌",
    }.get(status or "", "⚪")


def _cwv_label(status: str) -> str:
    return {
        "good":             "Good",
        "needs_improvement":"Needs work",
        "poor":             "Poor",
    }.get(status or "", "N/A")


def _perf_status(score) -> str:
    if score is None:
        return "⚪"
    if score >= 90:
        return "✅"
    if score >= 75:
        return "⚠️"
    return "❌"


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    """Render a Markdown table."""
    sep = ["-" * max(len(h), 3) for h in headers]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines)


def _format_date(ts: str) -> str:
    """Format ISO timestamp to YYYY-MM-DD."""
    try:
        return datetime.fromisoformat(ts).strftime("%Y-%m-%d")
    except Exception:
        return ts[:10] if ts else "unknown"


# ─────────────────────────────────────────────────────────────
# SECTION BUILDERS
# ─────────────────────────────────────────────────────────────

def _section_header(audit_data: dict) -> str:
    import os as _os
    domain    = audit_data.get("domain", "unknown")
    scores    = audit_data.get("scores", {})
    stats     = audit_data.get("stats", {})
    ts        = _format_date(audit_data.get("audit_timestamp", ""))
    total     = scores.get("total", "N/A")
    grade     = scores.get("grade", "?")
    pages_crawled = stats.get("pages_crawled", 0)
    brand_name = _os.environ.get("BRAND_NAME", "DirectoryKit")

    lines = [
        f"# {brand_name} — SEO Audit Report: {domain}",
        f"**Score:** {total}/100 · **Grade:** {grade} · **Audited:** {ts} · **Pages crawled:** {pages_crawled}",
        "",
        "> This file is optimized for AI-assisted implementation. See \"How to use\" below.",
    ]
    return "\n".join(lines)


def _section_how_to_use() -> str:
    return """\
## How to Use This File With AI
Paste this file into Claude, ChatGPT, or Cursor and use prompts like:
- "Fix the Critical issue #1 for a Next.js site"
- "Write the schema markup for the homepage based on the schema section"
- "Draft the missing meta descriptions for the pages listed in issue #3"
- "Explain the LCP fix in issue #2 for a non-technical stakeholder"\
"""


def _section_score_summary(audit_data: dict) -> str:
    scores = audit_data.get("scores", {})
    cats = [
        ("Technical",      scores.get("technical"),      scores.get("technical_max",      25)),
        ("Meta",           scores.get("meta"),            scores.get("meta_max",           25)),
        ("Content",        scores.get("content"),         scores.get("content_max",        25)),
        ("Schema",         scores.get("schema"),          scores.get("schema_max",         15)),
        ("AI Visibility",  scores.get("ai_visibility"),   scores.get("ai_visibility_max",  15)),
        ("Performance",    scores.get("performance"),     scores.get("performance_max",    20)),
    ]

    rows = []
    for cat, score, mx in cats:
        if score is None and cat in ("Performance", "AI Visibility"):
            rows.append([cat, "N/A", str(mx) if mx else "—", "⚪ Not measured"])
        elif score is None:
            rows.append([cat, "N/A", str(mx) if mx else "—", "⚪ N/A"])
        else:
            rows.append([cat, f"{score}/{mx}", str(mx), _score_status(score, mx)])

    total = scores.get("total", "N/A")
    grade = scores.get("grade", "?")
    header_line = f"## Score Summary\n**Overall: {total}/100 · Grade {grade}**\n"
    table = _md_table(["Category", "Score", "Max", "Status"], rows)
    return header_line + "\n" + table


def _section_issues(audit_data: dict) -> str:
    issues = audit_data.get("issues", [])
    if not issues:
        return "## Issues\n\nNo issues detected."

    # Sort: critical → high → medium → low
    priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    sorted_issues = sorted(issues, key=lambda i: priority_order.get(i.get("priority", "low"), 4))

    lines = ["## Issues"]
    issue_summary = audit_data.get("issue_summary", {})
    c = issue_summary.get("critical", 0)
    h = issue_summary.get("high", 0)
    m = issue_summary.get("medium", 0)
    lo = issue_summary.get("low", 0)
    lines.append(f"**Summary:** 🔴 {c} Critical · 🟠 {h} High · 🟡 {m} Medium · ⚪ {lo} Low\n")

    for idx, issue in enumerate(sorted_issues, start=1):
        priority  = issue.get("priority", "low")
        category  = issue.get("category", "").title()
        title     = issue.get("issue", "Untitled issue")
        detail    = issue.get("detail", "")
        fix       = issue.get("fix", "")
        impact    = issue.get("impact_estimate", "")
        affected  = issue.get("affected_urls", [])

        lines.append(f"### Issue {idx} · {_priority_emoji(priority)} · {category}")
        lines.append(f"**Title:** {title}")

        if detail:
            lines.append(f"**Detail:** {detail}")

        if fix:
            lines.append("**Fix:**")
            # If fix contains angle brackets (HTML/XML) wrap in code block
            if "<" in fix and ">" in fix:
                lines.append("```")
                lines.append(fix)
                lines.append("```")
            else:
                lines.append(fix)

        if impact:
            lines.append(f"**Impact:** {impact}")

        if affected:
            if len(affected) == 0:
                lines.append("**Affected pages:** Site-wide")
            elif len(affected) <= 5:
                for u in affected:
                    lines.append(f"- {_trunc(u)}")
            else:
                for u in affected[:5]:
                    lines.append(f"- {_trunc(u)}")
                lines.append(f"- … and {len(affected) - 5} more")
        else:
            lines.append("**Affected pages:** Site-wide")

        # CMS-specific fix block
        platform_fix = issue.get("platform_fix")
        if platform_fix:
            cms = platform_fix.get("cms", "unknown")
            diff = platform_fix.get("difficulty", "")
            steps = platform_fix.get("steps", [])
            workaround = platform_fix.get("workaround", "")
            limitation = platform_fix.get("limitation_note", "")
            _diff_emoji = {"easy": "🟢", "medium": "🟡", "hard": "🔴", "blocked": "⛔"}.get(diff, "")
            lines.append(f"\n**Fix in {cms}** {_diff_emoji} _{diff.title()}_")
            if limitation:
                lines.append(f"> ⚠️ {limitation}")
            if steps:
                for step in steps:
                    lines.append(f"1. {step}" if steps.index(step) == 0 else f"{steps.index(step) + 1}. {step}")
            if workaround:
                lines.append(f"*Workaround: {workaround}*")

        # Claude Haiku copy-paste fix block
        claude_fix = issue.get("claude_fix")
        if claude_fix and not claude_fix.get("error"):
            fix_text = claude_fix.get("fix_text", "")
            fix_type = claude_fix.get("fix_type", "prose")
            eta = claude_fix.get("estimated_minutes")
            eta_str = f" · ⏱ {eta} min" if eta else ""
            lines.append(f"\n**✦ Claude Fix** _{fix_type.title()}{eta_str}_")
            lines.append(fix_text)

        lines.append("")

    return "\n".join(lines)


def _section_page_speed(audit_data: dict) -> str:
    psi = audit_data.get("psi_data")
    if not psi:
        return ""

    results  = psi.get("results", [])
    summary  = psi.get("summary", {})

    if not results:
        return ""

    avg_mob  = summary.get("avg_mobile_score")
    avg_desk = summary.get("avg_desktop_score")

    lines = ["## Page Speed (Core Web Vitals)"]
    lines.append(f"**Average Mobile Score:** {_fmt_psi(avg_mob)} · **Average Desktop Score:** {_fmt_psi(avg_desk)}\n")

    # Group results by URL, pairing mobile and desktop
    url_data: dict[str, dict] = {}
    for r in results:
        url  = r.get("url", "")
        strat = r.get("strategy", "mobile")
        if url not in url_data:
            url_data[url] = {}
        url_data[url][strat] = r

    lines.append("### Per-Page Results")
    headers = ["Page", "Mobile", "Desktop", "LCP", "CLS", "TBT", "Status"]
    rows = []
    for url, strategies in url_data.items():
        mob  = strategies.get("mobile", {})
        desk = strategies.get("desktop", {})

        mob_score  = _fmt_psi(mob.get("performance_score"))
        desk_score = _fmt_psi(desk.get("performance_score"))
        lcp_display = mob.get("lcp_display", "N/A")
        cls_display = mob.get("cls_display", "N/A")
        tbt_display = mob.get("tbt_display", "N/A")
        lcp_status  = mob.get("lcp_status", "")

        # Overall page status — driven by LCP
        if lcp_status == "poor":
            page_status = "❌ Poor"
        elif lcp_status == "needs_improvement":
            page_status = "⚠️ Needs work"
        else:
            page_status = "✅ Good"

        page_label = _trunc(url, 40)
        rows.append([page_label, str(mob_score), str(desk_score), lcp_display, cls_display, tbt_display, page_status])

    lines.append(_md_table(headers, rows))
    lines.append("")

    # Top Lighthouse opportunities
    top_opps = summary.get("top_opportunities", [])
    if top_opps:
        lines.append("### Top Lighthouse Opportunities")
        for i, opp in enumerate(top_opps[:5], start=1):
            opp_title  = opp.get("title", "")
            savings_ms = opp.get("total_savings_ms", 0)
            if savings_ms:
                lines.append(f"{i}. {opp_title} — potential saving: {round(savings_ms/1000, 1)}s")
            else:
                lines.append(f"{i}. {opp_title}")
        lines.append("")

    # Worst CWV callouts
    worst_lcp_status = summary.get("worst_lcp_status", "")
    worst_cls_status = summary.get("worst_cls_status", "")
    worst_tbt_status = summary.get("worst_tbt_status", "")

    cwv_lines = []
    if worst_lcp_status:
        lcp_ms = summary.get("worst_lcp_ms", 0)
        cwv_lines.append(f"- **Worst LCP:** {round(lcp_ms/1000,1)}s {_cwv_emoji(worst_lcp_status)} {_cwv_label(worst_lcp_status)} (target: <2.0s)")
    if worst_cls_status:
        cls_val = summary.get("worst_cls", 0)
        cwv_lines.append(f"- **Worst CLS:** {round(cls_val,3)} {_cwv_emoji(worst_cls_status)} {_cwv_label(worst_cls_status)} (target: <0.1)")
    if worst_tbt_status:
        tbt_ms = summary.get("worst_tbt_ms", 0)
        cwv_lines.append(f"- **Worst TBT:** {tbt_ms}ms {_cwv_emoji(worst_tbt_status)} {_cwv_label(worst_tbt_status)} (target: <200ms)")
    if cwv_lines:
        lines.append("### Core Web Vitals (Worst Case)")
        lines.extend(cwv_lines)
        lines.append("")

    return "\n".join(lines)


def _section_gsc(audit_data: dict) -> str:
    gsc = audit_data.get("gsc_data")
    if not gsc or gsc.get("error"):
        return ""

    clicks      = gsc.get("total_clicks", 0)
    impressions = gsc.get("total_impressions", 0)
    ctr         = gsc.get("avg_ctr", 0.0)
    position    = gsc.get("avg_position", 0.0)
    days        = gsc.get("date_range_days", 90)

    ctr_display = f"{round(ctr * 100, 1)}%" if isinstance(ctr, float) else f"{ctr}%"
    pos_display = f"{round(float(position), 1)}" if position else "N/A"

    lines = [f"## Search Console Performance (Last {days} Days)"]
    lines.append(f"**Clicks:** {clicks:,} · **Impressions:** {impressions:,} · **Avg CTR:** {ctr_display} · **Avg Position:** {pos_display}\n")

    # Top queries
    queries = gsc.get("top_queries", [])
    if queries:
        lines.append("### Top Queries")
        headers = ["Query", "Clicks", "Impressions", "CTR", "Position"]
        rows = []
        for q in queries[:20]:
            q_ctr = q.get("ctr", 0)
            q_ctr_str = f"{round(q_ctr * 100, 1)}%" if isinstance(q_ctr, float) else f"{q_ctr}%"
            rows.append([
                _trunc(q.get("query", ""), 40),
                str(q.get("clicks", 0)),
                str(q.get("impressions", 0)),
                q_ctr_str,
                str(round(float(q.get("position", 0)), 1)),
            ])
        lines.append(_md_table(headers, rows))
        lines.append("")

    # Quick wins: rank 5–20, 200+ impressions
    quick_wins = [
        q for q in queries
        if 5 <= float(q.get("position", 999)) <= 20
        and q.get("impressions", 0) >= 200
    ]
    lines.append("### Quick Wins (Rank 5–20 with 200+ impressions)")
    if quick_wins:
        for q in quick_wins[:10]:
            lines.append(f"- **{q.get('query')}** — position {round(float(q.get('position',0)),1)}, {q.get('impressions',0)} impressions")
    else:
        lines.append("None identified.")
    lines.append("")

    # Poor CTR queries (ranked but low CTR)
    poor_ctr = [
        q for q in queries
        if float(q.get("position", 999)) <= 20
        and q.get("impressions", 0) >= 50
        and float(q.get("ctr", 1)) < 0.03
    ]
    if poor_ctr:
        lines.append("### Poor CTR Queries (ranking but not clicking)")
        headers = ["Query", "Position", "CTR", "Expected CTR"]
        rows = []
        for q in poor_ctr[:10]:
            pos = round(float(q.get("position", 0)), 1)
            # Rough expected CTR based on position
            expected = "15–20%" if pos <= 3 else ("5–10%" if pos <= 5 else "2–5%")
            q_ctr = q.get("ctr", 0)
            q_ctr_str = f"{round(float(q_ctr) * 100, 1)}%" if q_ctr else "0.0%"
            rows.append([_trunc(q.get("query", ""), 40), str(pos), q_ctr_str, expected])
        lines.append(_md_table(headers, rows))
        lines.append("")

    return "\n".join(lines)


def _section_schema(audit_data: dict) -> str:
    coverage = audit_data.get("schema_coverage", {})
    if not coverage:
        return ""

    lines = ["## Schema Markup Coverage"]
    headers = ["Page Type", "Pages", "With Schema", "Coverage"]
    rows = []
    for ptype, data in coverage.items():
        total      = data.get("total", 0)
        with_s     = data.get("with_schema", 0)
        if total == 0:
            pct_label = "⚪ N/A"
        elif with_s == total:
            pct_label = f"✅ {round(with_s/total*100)}%"
        elif with_s > 0:
            pct_label = f"⚠️ {round(with_s/total*100)}%"
        else:
            pct_label = f"❌ 0%"
        rows.append([ptype.title(), str(total), str(with_s), pct_label])

    lines.append(_md_table(headers, rows))
    lines.append("")
    return "\n".join(lines)


def _section_page_inventory(audit_data: dict) -> str:
    pages = audit_data.get("pages", [])
    if not pages:
        # Fall back to stats summary if no page list available
        stats = audit_data.get("stats", {})
        lines = ["## Page Inventory"]
        lines.append(f"*{stats.get('pages_crawled', 0)} pages crawled · {stats.get('pages_indexable', 0)} indexable*")
        lines.append("")
        lines.append("*Detailed page inventory requires the crawl data.*")
        return "\n".join(lines)

    # Filter to indexable only
    indexable = [p for p in pages if not p.get("is_noindex") and not p.get("crawl_failed")]
    if not indexable:
        indexable = pages

    lines = ["## Page Inventory"]
    lines.append(f"*Showing {min(50, len(indexable))} of {len(indexable)} indexable pages.*\n")

    headers = ["URL", "Type", "Title", "H1", "Words", "Issues"]
    rows = []
    for p in indexable[:50]:
        url    = _trunc(p.get("url", ""), 55)
        ptype  = p.get("page_type", "generic")
        title  = "✓" if p.get("title") else "❌"
        h1     = "✓" if (p.get("h1_text") or p.get("h1_count", 0) > 0) else "❌"
        words  = str(p.get("word_count", "?"))
        # Build mini issues list
        page_issues = []
        if not p.get("title"):
            page_issues.append("no title")
        if not p.get("h1_text") and p.get("h1_count", 0) == 0:
            page_issues.append("no H1")
        if not p.get("meta_desc") and not p.get("meta_description"):
            page_issues.append("no meta desc")
        if not p.get("has_schema"):
            page_issues.append("no schema")
        issue_str = ", ".join(page_issues) if page_issues else "✓"
        rows.append([url, ptype, title, h1, words, issue_str])

    lines.append(_md_table(headers, rows))
    lines.append("")
    return "\n".join(lines)


def _section_technical_signals(audit_data: dict) -> str:
    stats  = audit_data.get("stats", {})
    issues = audit_data.get("issues", [])
    pages  = audit_data.get("pages", [])

    # Derive signals from issue titles and stats
    issue_titles = " ".join(i.get("issue", "").lower() for i in issues)

    has_sitemap  = "sitemap" not in issue_titles or "missing sitemap" not in issue_titles
    has_robots   = "robots" not in issue_titles
    https_ok     = "http://" not in issue_titles and "mixed content" not in issue_titles

    pages_crawled   = stats.get("pages_crawled", 0)
    pages_indexable = stats.get("pages_indexable", 0)

    # Count canonicals and noindex from pages if available
    canonical_count = sum(1 for p in pages if p.get("canonical")) if pages else None
    noindex_pages   = [p for p in pages if p.get("is_noindex")] if pages else []

    lines = ["## Technical Signals"]

    # Robots.txt
    robots_found = not any("robots.txt" in i.get("issue", "").lower() and "missing" in i.get("issue", "").lower() for i in issues)
    lines.append(f"- **robots.txt:** {'✅ Found' if robots_found else '❌ Not found'}")

    # Sitemap
    sitemap_found = not any("sitemap" in i.get("issue", "").lower() and "missing" in i.get("issue", "").lower() for i in issues)
    lines.append(f"- **Sitemap:** {'✅ Found' if sitemap_found else '❌ Not found'}")

    # HTTPS
    https_issues = any("http" in i.get("issue", "").lower() and "not" in i.get("issue", "").lower() for i in issues)
    lines.append(f"- **HTTPS:** {'✅ All pages' if not https_issues else '❌ Issues detected'}")

    # Canonical tags
    if canonical_count is not None:
        lines.append(f"- **Canonical tags:** ✅ Present on {canonical_count}/{pages_crawled} pages")
    else:
        lines.append(f"- **Canonical tags:** See issue list")

    # Noindex
    if noindex_pages:
        noindex_urls = [_trunc(p.get("url", ""), 50) for p in noindex_pages[:5]]
        lines.append(f"- **Noindex pages:** {len(noindex_pages)} pages:")
        for u in noindex_urls:
            lines.append(f"  - {u}")
    else:
        noindex_count = pages_crawled - pages_indexable
        if noindex_count > 0:
            lines.append(f"- **Noindex pages:** {noindex_count} pages")
        else:
            lines.append(f"- **Noindex pages:** None detected")

    # H1 coverage
    pages_with_h1 = stats.get("pages_with_h1", 0)
    lines.append(f"- **H1 coverage:** {pages_with_h1}/{pages_crawled} pages have H1")

    # Title coverage
    pages_with_title = stats.get("pages_with_title", 0)
    lines.append(f"- **Title coverage:** {pages_with_title}/{pages_crawled} pages have title tag")

    # Avg word count
    avg_words = stats.get("avg_word_count", 0)
    words_status = "✅" if avg_words >= 500 else ("⚠️" if avg_words >= 300 else "❌")
    lines.append(f"- **Avg word count:** {avg_words} words/page {words_status}")

    # Schema
    pages_with_schema = stats.get("pages_with_schema", 0)
    schema_status = "✅" if pages_with_schema >= pages_crawled * 0.8 else ("⚠️" if pages_with_schema > 0 else "❌")
    lines.append(f"- **Schema markup:** {pages_with_schema}/{pages_crawled} pages {schema_status}")

    # PageSpeed Insights scores — show with caveat when partial data
    psi = audit_data.get("psi_data") or audit_data.get("crawl_data", {}).get("psi_data")
    if psi:
        psi_summary = psi.get("summary", {})
        mob = psi_summary.get("avg_mobile_score")
        desk = psi_summary.get("avg_desktop_score")
        results = psi.get("results", [])
        n_attempted = len(psi.get("pages_tested", [])) if psi.get("pages_tested") else len(set(r.get("url") for r in results if r))
        mob_ok  = sum(1 for r in results if r and r.get("strategy") == "mobile"  and r.get("performance_score") is not None)
        desk_ok = sum(1 for r in results if r and r.get("strategy") == "desktop" and r.get("performance_score") is not None)
        caveat  = f" *(based on {mob_ok}/{n_attempted} pages — {n_attempted - mob_ok} timed out)*" if mob_ok < n_attempted else ""
        mob_str  = _fmt_psi(mob) if mob is not None else "N/A"
        desk_str = _fmt_psi(desk) if desk is not None else "N/A"
        mob_icon  = "✅" if mob  and mob  >= 90 else ("⚠️" if mob  and mob  >= 50 else "❌")
        desk_icon = "✅" if desk and desk >= 90 else ("⚠️" if desk and desk >= 50 else "❌")
        lines.append(f"- **PageSpeed (Mobile):** {mob_icon} {mob_str}{caveat}")
        lines.append(f"- **PageSpeed (Desktop):** {desk_icon} {desk_str}")
        lcp = psi_summary.get("worst_lcp_ms")
        if lcp:
            lcp_s = round(lcp / 1000, 1)
            lcp_icon = "✅" if lcp < 2000 else ("⚠️" if lcp < 4000 else "❌")
            lines.append(f"- **Worst LCP:** {lcp_icon} {lcp_s}s")

    lines.append("")
    return "\n".join(lines)


def _section_ai_visibility(audit_data: dict) -> str:
    """Render the AI Visibility / GEO section from ai_visibility data in crawl_data."""
    # ai_visibility_data is the full detailed scan result (bot matrix, GEO signals etc.)
    # scores.ai_visibility is just the numeric score — check both
    ai_data = (
        audit_data.get("ai_visibility_data")
        or audit_data.get("ai_visibility")
        or audit_data.get("crawl_data", {}).get("ai_visibility")
    )
    scores = audit_data.get("scores", {})
    ai_score = scores.get("ai_visibility")
    ai_max = scores.get("ai_visibility_max", 15)

    if not ai_data and ai_score is None:
        return ""

    lines = ["## AI Visibility & GEO (Generative Engine Optimization)"]
    lines.append(
        "> **2026 context:** AI Overviews appear on 48% of Google queries. "
        "Structured-data pages get cited 73% more often. AI citation is decoupled from organic rank — "
        "a #5 result can be cited; #1 may not be.\n"
    )

    if ai_score is not None:
        status = "✅" if ai_score >= 12 else ("⚠️" if ai_score >= 7 else "❌")
        lines.append(f"**AI Visibility Score: {ai_score}/{ai_max}** {status}\n")

    if not ai_data:
        lines.append("*AI Visibility scan was not run for this audit.*\n")
        return "\n".join(lines)

    # ── Bot access matrix ───────────────────────────────────────
    lines.append("### AI Bot Access Matrix\n")
    bot_matrix = ai_data.get("bot_matrix", [])
    if bot_matrix:
        _tier_labels = {"search": "Search/Retrieval", "user_fetch": "User-Fetch", "training": "Training"}
        _access_icons = {"allowed": "✅ Allowed", "blocked": "❌ Blocked", "unknown": "⚪ Unknown"}
        _rec_labels = {"ALLOW": "Must allow for citations", "OWNER_CHOICE": "Your choice"}

        headers = ["Bot", "Operator", "Tier", "Status", "Recommendation"]
        rows = []
        for b in bot_matrix:
            rows.append([
                b["agent"],
                b["label"],
                _tier_labels.get(b["tier"], b["tier"]),
                _access_icons.get(b["access"], b["access"]),
                _rec_labels.get(b["rec"], b["rec"]),
            ])
        lines.append(_md_table(headers, rows))

    # Perplexity stealth note
    caveat = ai_data.get("stealth_caveat")
    if caveat:
        lines.append(f"\n> ⚠️ **{caveat}**\n")

    # ── llms.txt ────────────────────────────────────────────────
    llms = ai_data.get("llms_txt", {})
    present = llms.get("present", False)
    lines.append(f"\n### llms.txt\n")
    lines.append(f"**Status:** {'✅ Present' if present else '⚪ Not found'}")
    lines.append(f"_{llms.get('note', '')}_\n")

    # ── IndexNow ────────────────────────────────────────────────
    indexnow = ai_data.get("indexnow", {})
    detected = indexnow.get("detected", False)
    lines.append(f"### IndexNow (Bing/Copilot Indexing)\n")
    lines.append(f"**Status:** {'✅ Detected' if detected else '❌ Not detected'}")
    lines.append(f"_{indexnow.get('note', '')}_\n")

    lines.append("---")
    return "\n".join(lines)


def _section_footer(audit_data: dict) -> str:
    import os as _os
    domain     = audit_data.get("domain", "unknown")
    ts         = _format_date(audit_data.get("audit_timestamp", ""))
    brand_name = _os.environ.get("BRAND_NAME", "DirectoryKit")
    brand_url  = _os.environ.get("BRAND_FOOTER", "directorykit.io")
    return (
        "---\n"
        f"*Generated by {brand_name} · {brand_url} · {domain} · {ts}*\n"
        f"*To re-audit: `python3 scripts/audit_pipeline.py https://{domain} --max-pages 100 --psi-pages 20`*"
    )


# ─────────────────────────────────────────────────────────────
# MAIN ENTRY POINT
# ─────────────────────────────────────────────────────────────

def build_md_report(audit_data: dict, output_path: str) -> str:
    """
    Generate an AI-ready Markdown report from audit_data.
    Writes to output_path and returns the markdown string.
    """
    sections = [
        _section_header(audit_data),
        "",
        _section_how_to_use(),
        "",
        _section_score_summary(audit_data),
        "",
        _section_issues(audit_data),
        _section_ai_visibility(audit_data),
        _section_page_speed(audit_data),
        _section_gsc(audit_data),
        _section_schema(audit_data),
        _section_page_inventory(audit_data),
        _section_technical_signals(audit_data),
        _section_footer(audit_data),
    ]

    # Filter out empty strings from missing optional sections
    md = "\n".join(s for s in sections)

    # Ensure output directory exists
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(md)

    return md


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Generate AI-optimized Markdown report from audit JSON"
    )
    parser.add_argument("audit_json", help="Path to audit JSON file")
    parser.add_argument("--output", "-o", default=None,
                        help="Output path for .md file (default: same dir as JSON, .md extension)")
    args = parser.parse_args()

    if not os.path.exists(args.audit_json):
        print(f"Error: file not found: {args.audit_json}", file=sys.stderr)
        sys.exit(1)

    with open(args.audit_json, encoding="utf-8") as f:
        audit_data = json.load(f)

    output_path = args.output
    if not output_path:
        base = os.path.splitext(args.audit_json)[0]
        output_path = base + ".md"

    md = build_md_report(audit_data, output_path)
    print(f"MD report written: {output_path}")
    print(f"Size: {len(md)} chars ({len(md.encode('utf-8'))} bytes)")


if __name__ == "__main__":
    main()
