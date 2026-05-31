"""
report_builder.py — Render audit JSON to branded PDF.
Input: audit JSON from seo_auditor.py
Output: client-facing PDF report

Usage: python3 report_builder.py outputs/audit_example_com.json
"""
import json
import sys
import os
import argparse
from datetime import datetime

try:
    from jinja2 import Environment, BaseLoader
    JINJA2_AVAILABLE = True
except ImportError:
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "jinja2", "--break-system-packages", "-q"])
    from jinja2 import Environment, BaseLoader
    JINJA2_AVAILABLE = True

try:
    from weasyprint import HTML as WPHtml
    WEASYPRINT_AVAILABLE = True
except ImportError:
    WEASYPRINT_AVAILABLE = False


# ─────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────

def trunc_url(url: str, n: int = 65) -> str:
    """Truncate a URL to n chars for display."""
    if len(url) <= n:
        return url
    parsed = url.replace("https://", "").replace("http://", "")
    return parsed[:n] + "…"


def grade_color(grade: str) -> str:
    return {"A": "#16a34a", "B": "#2563eb", "C": "#d97706", "D": "#dc2626"}.get(grade, "#dc2626")


def grade_bg(grade: str) -> str:
    return {"A": "#dcfce7", "B": "#dbeafe", "C": "#fef3c7", "D": "#fee2e2"}.get(grade, "#fee2e2")


def score_bar_color(cat: str) -> str:
    return {"technical": "#3b82f6", "meta": "#8b5cf6", "content": "#f59e0b", "schema": "#10b981"}.get(cat, "#3b82f6")


def priority_bg(p: str) -> str:
    return {"critical": "#fff1f2", "high": "#fffbeb", "medium": "#eff6ff", "low": "#f8fafc"}.get(p, "#f8fafc")


def priority_border(p: str) -> str:
    return {"critical": "#e11d48", "high": "#f59e0b", "medium": "#3b82f6", "low": "#cbd5e1"}.get(p, "#cbd5e1")


def badge_bg(p: str) -> str:
    return {"critical": "#fecdd3", "high": "#fde68a", "medium": "#bfdbfe", "low": "#e2e8f0"}.get(p, "#e2e8f0")


def badge_color(p: str) -> str:
    return {"critical": "#e11d48", "high": "#b45309", "medium": "#1d4ed8", "low": "#64748b"}.get(p, "#64748b")


def cwv_color(status: str) -> str:
    return {"good": "#16a34a", "needs_improvement": "#d97706", "poor": "#dc2626"}.get(status or "", "#94a3b8")

def cwv_label(status: str) -> str:
    return {"good": "Good", "needs_improvement": "Needs Improvement", "poor": "Poor"}.get(status or "", "N/A")

def perf_score_color(score) -> str:
    if score is None: return "#94a3b8"
    if score >= 90: return "#16a34a"
    if score >= 75: return "#d97706"
    return "#dc2626"


# ─────────────────────────────────────────────────────────────
# HTML TEMPLATE
# ─────────────────────────────────────────────────────────────

REPORT_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }

  body {
    font-family: -apple-system, 'Helvetica Neue', Arial, sans-serif;
    font-size: 11px;
    color: #1e293b;
    line-height: 1.55;
    background: white;
  }

  /* ── PAGE WRAPPER ── */
  .page {
    width: 210mm;
    padding: 14mm 15mm 12mm 15mm;
    page-break-after: always;
  }
  .page:last-child { page-break-after: avoid; }
  .page-inner {
    page-break-before: always;
    padding: 14mm 15mm 12mm 15mm;
  }

  @page { size: A4; margin: 0; }

  /* ── TYPOGRAPHY ── */
  h1 { font-size: 24px; font-weight: 800; color: #0f172a; }
  h2 { font-size: 14px; font-weight: 700; color: #0f172a; margin: 14px 0 7px; }
  h3 { font-size: 11px; font-weight: 700; color: #334155; margin: 10px 0 5px; }
  p  { margin-bottom: 7px; color: #475569; font-size: 10.5px; }
  small { font-size: 9px; color: #94a3b8; }

  /* ── SECTION HEADER ── */
  .section-header {
    border-bottom: 3px solid #0f172a;
    padding-bottom: 10px;
    margin-bottom: 14px;
  }
  .section-header .eyebrow {
    font-size: 9px; font-weight: 700; letter-spacing: 0.1em;
    text-transform: uppercase; color: #64748b; margin-bottom: 3px;
  }
  .section-header h1 { font-size: 20px; }
  .section-header .subtitle { font-size: 10px; color: #64748b; margin-top: 3px; }

  /* ── PAGE FOOTER ── */
  .page-footer {
    margin-top: 16px;
    padding-top: 8px;
    border-top: 1px solid #e2e8f0;
    font-size: 8.5px;
    color: #94a3b8;
  }
  .page-footer table { width: 100%; }
  .page-footer td { padding: 0; }

  /* ── DIVIDER ── */
  .divider { height: 1px; background: #e2e8f0; margin: 12px 0; }

  /* ── SCORE BARS (table-based, WeasyPrint safe) ── */
  .score-table { width: 100%; border-collapse: collapse; }
  .score-table td { padding: 3px 0; vertical-align: middle; }
  .score-label { width: 75px; font-size: 10px; font-weight: 600; color: #475569; }
  .score-track { background: #f1f5f9; border-radius: 3px; height: 10px; }
  .score-fill  { height: 10px; border-radius: 3px; }
  .score-val   { width: 45px; font-size: 10px; font-weight: 700; color: #0f172a; padding-left: 8px; }

  /* ── GRADE BOX ── */
  .grade-box {
    display: inline-block;
    width: 88px; height: 88px;
    border-radius: 10px;
    text-align: center;
    padding-top: 14px;
    vertical-align: top;
  }
  .grade-letter { font-size: 40px; font-weight: 800; line-height: 1; display: block; }
  .grade-score  { font-size: 9px; font-weight: 600; letter-spacing: 0.05em; display: block; margin-top: 3px; }

  /* ── STAT CARDS (table-based) ── */
  .stat-table { width: 100%; border-collapse: separate; border-spacing: 8px 0; margin: 12px 0; }
  .stat-cell {
    background: #f8fafc; border-radius: 8px;
    padding: 10px; text-align: center;
    width: 25%;
  }
  .stat-num { font-size: 22px; font-weight: 800; color: #0f172a; }
  .stat-lbl { font-size: 8.5px; color: #94a3b8; font-weight: 500; margin-top: 2px; }

  /* ── ISSUE CARDS ── */
  .issue-card {
    border-radius: 6px;
    padding: 9px 11px;
    margin-bottom: 8px;
    page-break-inside: avoid;
  }
  .issue-title-row { margin-bottom: 5px; }
  .priority-badge {
    display: inline-block; padding: 1px 7px; border-radius: 8px;
    font-size: 8.5px; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.06em; vertical-align: middle;
  }
  .issue-title {
    font-size: 11px; font-weight: 700; color: #0f172a;
    vertical-align: middle; margin-left: 6px;
  }
  .issue-detail {
    font-size: 10px; color: #64748b; font-style: italic;
    margin-bottom: 6px; word-break: break-word;
  }
  .fix-label {
    font-size: 8.5px; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.07em; color: #94a3b8; margin-bottom: 2px;
  }
  .fix-text { font-size: 10px; color: #334155; word-break: break-word; }
  .impact-text {
    font-size: 9.5px; color: #64748b; font-style: italic;
    margin-top: 5px; padding-top: 5px;
    border-top: 1px solid rgba(0,0,0,0.06);
  }
  .affected-urls {
    margin-top: 5px;
    font-size: 8.5px; color: #94a3b8;
    word-break: break-all;
  }

  /* ── SCHEMA TABLE ── */
  .schema-table { width: 100%; border-collapse: collapse; margin: 10px 0; font-size: 10px; }
  .schema-table th {
    background: #f1f5f9; padding: 6px 9px;
    text-align: left; font-size: 9.5px; font-weight: 700; color: #475569;
    border-bottom: 2px solid #e2e8f0;
  }
  .schema-table td { padding: 6px 9px; border-bottom: 1px solid #f1f5f9; color: #334155; }
  .schema-table tr:last-child td { border-bottom: none; }
  .gap-ok   { color: #16a34a; font-weight: 700; }
  .gap-some { color: #d97706; font-weight: 700; }
  .gap-none { color: #dc2626; font-weight: 700; }

  /* ── ROADMAP ── */
  .roadmap-row { margin-bottom: 10px; page-break-inside: avoid; }
  .roadmap-week-badge {
    display: inline-block;
    background: #0f172a; color: white;
    border-radius: 5px; padding: 4px 10px;
    font-size: 9px; font-weight: 700;
    margin-bottom: 5px;
  }
  .roadmap-item {
    font-size: 10px; color: #334155; padding: 2px 0 2px 12px;
    border-left: 2px solid #e2e8f0; margin-left: 4px;
  }

  /* ── HIGHLIGHT BOX ── */
  .highlight-box {
    background: #f0f9ff; border-left: 3px solid #0ea5e9;
    border-radius: 0 6px 6px 0; padding: 10px 14px;
    margin: 10px 0; font-size: 10px; color: #0c4a6e;
    page-break-inside: avoid;
  }

  /* ── TIMELINE BOXES ── */
  .timeline-table { width: 100%; border-collapse: separate; border-spacing: 8px 0; margin: 10px 0; }
  .timeline-cell { border-radius: 7px; padding: 11px 10px; vertical-align: top; width: 33%; }
  .timeline-title { font-weight: 700; font-size: 11px; margin-bottom: 4px; }
  .timeline-text  { font-size: 9.5px; color: #334155; }

  /* ── COVER PAGE ── */
  .cover-page {
    width: 210mm;
    padding: 0;
    background: #0f172a;
    page-break-after: always;
  }
  .cover-top { padding: 22mm 18mm 0 18mm; }
  .cover-brand { font-size: 10px; font-weight: 700; letter-spacing: 0.15em;
    text-transform: uppercase; color: #64748b; margin-bottom: 60px; }
  .cover-grade-wrap { text-align: right; margin-bottom: 30px; }
  .cover-grade-box {
    display: inline-block; width: 110px; height: 110px;
    border-radius: 14px; text-align: center; padding-top: 18px;
  }
  .cover-grade-letter { font-size: 52px; font-weight: 800; line-height: 1; display: block; }
  .cover-grade-lbl    { font-size: 10px; font-weight: 600; display: block; margin-top: 2px; }
  .cover-domain { font-size: 32px; font-weight: 800; color: white; line-height: 1.1; margin-bottom: 8px; }
  .cover-subtitle { font-size: 13px; color: #94a3b8; margin-bottom: 24px; }
  .cover-divider { height: 1px; background: #1e293b; margin: 20px 0; }
  .cover-stats-table { width: 100%; border-collapse: collapse; }
  .cover-stat-cell { padding: 10px 0; text-align: center; }
  .cover-stat-num  { font-size: 26px; font-weight: 800; display: block; }
  .cover-stat-lbl  { font-size: 9px; color: #64748b; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.08em; display: block; margin-top: 2px; }
  .cover-spacer {
    /* fills remaining height so footer lands at bottom of the dark cover page */
    height: 50mm;
  }
  .cover-footer {
    padding: 14px 18mm;
    border-top: 1px solid #1e293b;
    font-size: 9px; color: #475569;
  }
  .cover-footer table { width: 100%; }

  /* ── CATEGORY INTRO BANNER ── */
  .cat-banner {
    border-radius: 8px;
    padding: 12px 14px;
    margin-bottom: 14px;
    page-break-inside: avoid;
  }
  .cat-banner-title { font-size: 13px; font-weight: 800; margin-bottom: 3px; }
  .cat-banner-sub   { font-size: 10px; }

  /* ── CODE SNIPPET ── */
  .code-box {
    background: #0f172a; color: #e2e8f0;
    border-radius: 6px; padding: 9px 12px;
    font-family: 'Courier New', Courier, monospace;
    font-size: 9px; margin: 7px 0;
    page-break-inside: avoid;
    word-break: break-all;
  }

  /* ── CWV GAUGE ── */
  .cwv-table { width: 100%; border-collapse: separate; border-spacing: 8px 0; margin: 10px 0; }
  .cwv-cell {
    background: #f8fafc; border-radius: 8px;
    padding: 10px 8px; text-align: center; vertical-align: top;
    width: 25%;
  }
  .cwv-metric { font-size: 18px; font-weight: 800; }
  .cwv-name   { font-size: 8px; color: #64748b; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.08em; margin-top: 2px; }
  .cwv-status { font-size: 9px; font-weight: 700; margin-top: 3px; border-radius: 4px;
    display: inline-block; padding: 1px 6px; }
  .cwv-threshold { font-size: 8px; color: #94a3b8; margin-top: 2px; }

  /* ── PSI SCORE RING (circle approximation via table) ── */
  .psi-score-box {
    display: inline-block; width: 80px; height: 80px;
    border-radius: 50%; text-align: center; padding-top: 20px;
    border: 6px solid;
  }
  .psi-score-num { font-size: 24px; font-weight: 800; display: block; line-height: 1; }
  .psi-score-lbl { font-size: 8px; font-weight: 600; display: block; margin-top: 2px; }
</style>
</head>
<body>

{# ═══════════════════════════ COVER PAGE ═══════════════════════════ #}
<div class="cover-page">
  <div class="cover-top">
    <div class="cover-brand">{% if brand_logo_html %}{{ brand_logo_html }}{% else %}{{ brand_name }}{% endif %} · SEO Audit Report</div>
    <table class="cover-stats-table" style="margin-bottom: 20px;">
      <tr>
        <td style="vertical-align:top; width:70%;">
          <div class="cover-domain">{{ audit.domain }}</div>
          <div class="cover-subtitle">
            {{ audit.site_type | title }} site
            {%- if audit.cms_hint != 'unknown' %} &nbsp;·&nbsp; {{ audit.cms_hint }}{% endif %}
            &nbsp;·&nbsp; {{ audit.stats.pages_crawled }} pages crawled
            &nbsp;·&nbsp; {{ audit.stats.pages_indexable }} indexable
          </div>
        </td>
        <td style="vertical-align:top; text-align:right; width:30%;">
          <div class="cover-grade-box" style="background:{{ grade_bg(audit.scores.grade) }};">
            <span class="cover-grade-letter" style="color:{{ grade_color(audit.scores.grade) }};">{{ audit.scores.grade }}</span>
            <span class="cover-grade-lbl"   style="color:{{ grade_color(audit.scores.grade) }};">{{ audit.scores.total }}/100</span>
          </div>
        </td>
      </tr>
    </table>

    <div class="cover-divider"></div>

    <table class="cover-stats-table">
      <tr>
        <td class="cover-stat-cell" style="border-right: 1px solid #1e293b;">
          <span class="cover-stat-num" style="color:#e11d48;">{{ audit.issue_summary.get('critical', 0) }}</span>
          <span class="cover-stat-lbl" style="color:#e11d48;">Critical Issues</span>
        </td>
        <td class="cover-stat-cell" style="border-right: 1px solid #1e293b;">
          <span class="cover-stat-num" style="color:#f59e0b;">{{ audit.issue_summary.get('high', 0) }}</span>
          <span class="cover-stat-lbl" style="color:#f59e0b;">High Priority</span>
        </td>
        <td class="cover-stat-cell" style="border-right: 1px solid #1e293b;">
          <span class="cover-stat-num" style="color:#3b82f6;">{{ audit.issue_summary.get('medium', 0) }}</span>
          <span class="cover-stat-lbl" style="color:#3b82f6;">Medium Priority</span>
        </td>
        <td class="cover-stat-cell">
          <span class="cover-stat-num" style="color:#94a3b8;">{{ audit.issues | length }}</span>
          <span class="cover-stat-lbl" style="color:#94a3b8;">Total Issues</span>
        </td>
      </tr>
    </table>

    <div class="cover-divider"></div>

    {# Category score bars on cover #}
    <div style="margin-top: 20px;">
      {% for cat, max_val, color in [('technical','25','#3b82f6'),('meta','25','#8b5cf6'),('content','25','#f59e0b'),('schema','15','#10b981'),('ai_visibility','15','#06b6d4')] + ([('performance','20','#f97316')] if audit.scores.has_performance_data else []) %}
      {% if audit.scores[cat] is not none %}
      {% set val = audit.scores[cat] %}
      {% set pct = (val / max_val|int * 100) | int %}
      <table class="score-table" style="margin-bottom: 6px;">
        <tr>
          <td class="score-label" style="color:#94a3b8;">{{ cat | title }}</td>
          <td>
            <div class="score-track">
              <div class="score-fill" style="width:{{ pct }}%; background:{{ color }};"></div>
            </div>
          </td>
          <td class="score-val" style="color:white;">{{ val }}/{{ max_val }}</td>
        </tr>
      </table>
      {% endif %}
      {% endfor %}
    </div>
  </div>

  <div class="cover-spacer"></div>
  <div class="cover-footer">
    <table>
      <tr>
        <td>Prepared by SEO Audit Pipeline</td>
        <td style="text-align:center;">Audit Date: {{ generated_date }}</td>
        <td style="text-align:right;">Confidential — For client use only</td>
      </tr>
    </table>
  </div>
</div>


{# ═══════════════════════════ PAGE 2: EXECUTIVE SUMMARY ═══════════════════════════ #}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Executive Summary</div>
    <h1>{{ audit.domain }}</h1>
    <div class="subtitle">Overall Score: {{ audit.scores.total }}/100 &nbsp;·&nbsp; Grade {{ audit.scores.grade }} &nbsp;·&nbsp; {{ audit.stats.pages_crawled }} pages crawled ({{ audit.stats.pages_indexable }} indexable) &nbsp;·&nbsp; {{ generated_date }}</div>
  </div>

  {# Score overview — table layout (WeasyPrint safe) #}
  <table style="width:100%; border-collapse:collapse; margin-bottom: 14px;">
    <tr>
      <td style="vertical-align:top; width:100px; padding-right:16px;">
        <div class="grade-box" style="background:{{ grade_bg(audit.scores.grade) }}; width:90px; height:90px;">
          <span class="grade-letter" style="color:{{ grade_color(audit.scores.grade) }};">{{ audit.scores.grade }}</span>
          <span class="grade-score"  style="color:{{ grade_color(audit.scores.grade) }};">{{ audit.scores.total }}/100</span>
        </div>
      </td>
      <td style="vertical-align:middle;">
        {% for cat, max_val, color in [('technical','25','#3b82f6'),('meta','25','#8b5cf6'),('content','25','#f59e0b'),('schema','15','#10b981'),('ai_visibility','15','#06b6d4')] + ([('performance','20','#f97316')] if audit.scores.has_performance_data else []) %}
      {% if audit.scores[cat] is not none %}
        {% set val = audit.scores[cat] %}
        {% set pct = (val / max_val|int * 100) | int %}
        <table class="score-table" style="margin-bottom: 5px;">
          <tr>
            <td class="score-label">{{ cat | title }}</td>
            <td>
              <div class="score-track">
                <div class="score-fill" style="width:{{ pct }}%; background:{{ color }};"></div>
              </div>
            </td>
            <td class="score-val">{{ val }}/{{ max_val }}</td>
          </tr>
        </table>
        {% endif %}
        {% endfor %}
      </td>
    </tr>
  </table>

  {# Key stat cards — table layout #}
  <table class="stat-table">
    <tr>
      <td class="stat-cell">
        <div class="stat-num" style="color:#e11d48;">{{ audit.issue_summary.get('critical', 0) }}</div>
        <div class="stat-lbl">Critical Issues</div>
      </td>
      <td class="stat-cell">
        <div class="stat-num" style="color:#d97706;">{{ audit.issue_summary.get('high', 0) }}</div>
        <div class="stat-lbl">High Priority</div>
      </td>
      <td class="stat-cell">
        <div class="stat-num">{{ audit.stats.pages_with_schema }}/{{ audit.stats.pages_crawled }}</div>
        <div class="stat-lbl">Pages with Schema</div>
      </td>
      <td class="stat-cell">
        <div class="stat-num">{{ audit.stats.pages_with_h1 }}/{{ audit.stats.pages_crawled }}</div>
        <div class="stat-lbl">Pages with H1</div>
      </td>
    </tr>
  </table>

  {% if crawl_health and crawl_health.status in ('blocked', 'degraded') %}
  <div style="margin-bottom:12px; padding:10px 14px; border-radius:6px;
    {% if crawl_health.status == 'blocked' %}
      background:#fff1f2; border-left:4px solid #e11d48;
    {% else %}
      background:#fffbeb; border-left:4px solid #f59e0b;
    {% endif %}
  ">
    <div style="font-weight:800; font-size:11px; margin-bottom:3px;
      {% if crawl_health.status == 'blocked' %}color:#9f1239;{% else %}color:#92400e;{% endif %}">
      {% if crawl_health.status == 'blocked' %}⚠ LIMITED CRAWL DATA — Bot Protection Detected{% else %}⚠ PARTIAL CRAWL — Some Pages Could Not Be Reached{% endif %}
    </div>
    <div style="font-size:10px; {% if crawl_health.status == 'blocked' %}color:#9f1239;{% else %}color:#92400e;{% endif %}">
      {{ crawl_health.warnings[0] if crawl_health.warnings else '' }}
      Scores are based on {{ crawl_health.pages_indexable }} indexable pages successfully crawled.
      {% if crawl_health.status == 'blocked' %}Results may not represent the full site.{% endif %}
    </div>
  </div>
  {% endif %}

  <div class="divider"></div>
  <h2>What This Audit Found</h2>

  {% if critical_issues %}
  <div class="highlight-box">
    <strong>Biggest Blocker:</strong> {{ critical_issues[0].issue }}<br>
    {{ critical_issues[0].detail }}<br>
    <em>Why it matters: {{ critical_issues[0].impact_estimate }}</em>
  </div>
  {% endif %}

  <p>
    <strong>{{ audit.domain }}</strong> scored <strong>{{ audit.scores.total }}/100 (Grade {{ audit.scores.grade }})</strong>
    across {{ audit.stats.pages_crawled }} pages crawled ({{ audit.stats.pages_indexable }} indexable HTML pages; the rest are app/tool pages, XML sitemaps, or robots.txt).
    {% if audit.issue_summary.get('critical', 0) > 0 %}
    There are <strong>{{ audit.issue_summary.get('critical', 0) }} critical issues</strong> that are
    actively blocking ranking potential and must be resolved before any other SEO investment has full effect.
    {% else %}
    No critical blockers found — focus shifts to the {{ audit.issue_summary.get('high', 0) }} high-priority items.
    {% endif %}
    {% if audit.issue_summary.get('high', 0) > 0 %}
    The <strong>{{ audit.issue_summary.get('high', 0) }} high-priority issues</strong>
    represent the highest-ROI fixes after critical items are addressed.
    {% endif %}
  </p>

  <p>
    Of the {{ audit.stats.pages_indexable }} indexable pages:
    <strong>{{ audit.stats.pages_with_title }}/{{ audit.stats.pages_indexable }}</strong> have a title tag,
    <strong>{{ audit.stats.pages_with_h1 }}/{{ audit.stats.pages_indexable }}</strong> have an H1 heading,
    <strong>{{ audit.stats.pages_with_schema }}/{{ audit.stats.pages_indexable }}</strong> have structured data (JSON-LD).
    Average word count: <strong>{{ audit.stats.avg_word_count }}</strong> words/page.
  </p>

  {% if audit.issue_summary.get('critical', 0) + audit.issue_summary.get('high', 0) > 0 %}
  <h2 style="margin-top:12px;">Top Issues at a Glance</h2>
  <table style="width:100%; border-collapse:collapse; font-size:10px;">
    <thead>
      <tr style="background:#f1f5f9;">
        <th style="padding:6px 9px; text-align:left; font-weight:700; color:#475569; border-bottom:2px solid #e2e8f0; width:24px;">#</th>
        <th style="padding:6px 9px; text-align:left; font-weight:700; color:#475569; border-bottom:2px solid #e2e8f0; width:80px;">Priority</th>
        <th style="padding:6px 9px; text-align:left; font-weight:700; color:#475569; border-bottom:2px solid #e2e8f0; width:70px;">Category</th>
        <th style="padding:6px 9px; text-align:left; font-weight:700; color:#475569; border-bottom:2px solid #e2e8f0;">Issue</th>
      </tr>
    </thead>
    <tbody>
      {% for fix in audit.top_10_fixes[:7] %}
      <tr style="border-bottom:1px solid #f1f5f9; page-break-inside:avoid;">
        <td style="padding:5px 9px; color:#94a3b8; font-weight:700;">{{ fix.rank }}</td>
        <td style="padding:5px 9px;">
          <span class="priority-badge" style="background:{{ badge_bg(fix.priority) }}; color:{{ badge_color(fix.priority) }};">{{ fix.priority }}</span>
        </td>
        <td style="padding:5px 9px; color:#64748b; text-transform:capitalize;">{{ fix.category }}</td>
        <td style="padding:5px 9px; color:#0f172a; font-weight:500;">{{ fix.issue | e }}</td>
      </tr>
      {% endfor %}
      {% if audit.issues | length > 7 %}
      <tr>
        <td colspan="4" style="padding:5px 9px; color:#94a3b8; font-size:9px; font-style:italic;">
          + {{ audit.issues | length - 7 }} more issues — see category deep dives on pages 3–6
        </td>
      </tr>
      {% endif %}
    </tbody>
  </table>
  {% endif %}

  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Page 2</td>
    </tr></table>
  </div>
</div>


{# ═══════════════════════════ PAGE 3: TECHNICAL SEO ═══════════════════════════ #}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Deep Dive — Technical SEO</div>
    <h1 style="font-size:18px;">Technical Health</h1>
    <div class="subtitle">
      Score: {{ audit.scores.technical }}/25
      &nbsp;·&nbsp;
      {% set tech_pct = (audit.scores.technical / 25 * 100) | int %}
      {% if tech_pct >= 80 %}Strong{% elif tech_pct >= 50 %}Needs work{% else %}Critical attention required{% endif %}
    </div>
  </div>

  {% set tech_pct = (audit.scores.technical / 25 * 100) | int %}
  <div class="cat-banner" style="background:{% if tech_pct >= 80 %}#f0fdf4{% elif tech_pct >= 50 %}#fffbeb{% else %}#fff1f2{% endif %}; border-left: 4px solid {% if tech_pct >= 80 %}#16a34a{% elif tech_pct >= 50 %}#f59e0b{% else %}#e11d48{% endif %};">
    <div class="cat-banner-title" style="color:{% if tech_pct >= 80 %}#166534{% elif tech_pct >= 50 %}#92400e{% else %}#9f1239{% endif %};">
      Technical SEO: {{ audit.scores.technical }}/25 ({{ tech_pct }}%)
    </div>
    <div class="cat-banner-sub" style="color:{% if tech_pct >= 80 %}#166534{% elif tech_pct >= 50 %}#92400e{% else %}#9f1239{% endif %};">
      Technical SEO covers crawlability, indexability, HTTPS, canonicalization, mobile readiness, and sitemap/robots.txt.
      These are foundational — all other SEO work is wasted if the technical layer is broken.
    </div>
  </div>

  {% set tech_issues = by_cat.get('technical', []) %}
  {% if tech_issues %}
    {% for issue in tech_issues %}
    {{ render_issue(issue) }}
    {% endfor %}
  {% else %}
  <p style="color:#16a34a; font-weight:600;">✓ No technical issues detected</p>
  {% endif %}

  {% if audit.scores.technical >= 28 %}
  <div class="highlight-box">
    <strong>Technical SEO is healthy.</strong> The site is properly configured for crawling and indexing.
    Maintain HTTPS, canonical tags, and a valid sitemap as the site grows.
  </div>
  {% endif %}

  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Page 3</td>
    </tr></table>
  </div>
</div>


{# ═══════════════════════════ PAGE 4: META & ON-PAGE ═══════════════════════════ #}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Deep Dive — Meta &amp; On-Page</div>
    <h1 style="font-size:18px;">Meta &amp; On-Page Signals</h1>
    <div class="subtitle">
      Score: {{ audit.scores.meta }}/25
      &nbsp;·&nbsp;
      {% set meta_pct = (audit.scores.meta / 25 * 100) | int %}
      {% if meta_pct >= 80 %}Strong{% elif meta_pct >= 50 %}Needs work{% else %}Critical attention required{% endif %}
    </div>
  </div>

  {% set meta_pct = (audit.scores.meta / 25 * 100) | int %}
  <div class="cat-banner" style="background:{% if meta_pct >= 80 %}#f0fdf4{% elif meta_pct >= 50 %}#fffbeb{% else %}#fff1f2{% endif %}; border-left: 4px solid {% if meta_pct >= 80 %}#16a34a{% elif meta_pct >= 50 %}#f59e0b{% else %}#e11d48{% endif %};">
    <div class="cat-banner-title" style="color:{% if meta_pct >= 80 %}#166534{% elif meta_pct >= 50 %}#92400e{% else %}#9f1239{% endif %};">
      Meta &amp; On-Page: {{ audit.scores.meta }}/25 ({{ meta_pct }}%)
    </div>
    <div class="cat-banner-sub" style="color:{% if meta_pct >= 80 %}#166534{% elif meta_pct >= 50 %}#92400e{% else %}#9f1239{% endif %};">
      Title tags and meta descriptions are the first thing users see in search results.
      They directly influence click-through rate (CTR). Missing or duplicate titles mean Google
      writes its own — almost always resulting in lower CTR and ranking.
    </div>
  </div>

  <h3>Best Practice Reference</h3>
  <table style="width:100%; border-collapse:collapse; font-size:9.5px; margin-bottom:12px;">
    <tr style="background:#f1f5f9;">
      <th style="padding:5px 8px; text-align:left; border-bottom:1px solid #e2e8f0;">Element</th>
      <th style="padding:5px 8px; text-align:left; border-bottom:1px solid #e2e8f0;">Target Length</th>
      <th style="padding:5px 8px; text-align:left; border-bottom:1px solid #e2e8f0;">Format</th>
    </tr>
    <tr><td style="padding:5px 8px; border-bottom:1px solid #f1f5f9;">Title Tag</td><td style="padding:5px 8px; border-bottom:1px solid #f1f5f9;">50–60 characters</td><td style="padding:5px 8px; border-bottom:1px solid #f1f5f9; color:#64748b;">Primary Keyword – Secondary | Brand</td></tr>
    <tr><td style="padding:5px 8px; border-bottom:1px solid #f1f5f9;">Meta Description</td><td style="padding:5px 8px; border-bottom:1px solid #f1f5f9;">140–160 characters</td><td style="padding:5px 8px; border-bottom:1px solid #f1f5f9; color:#64748b;">Include keyword + clear value prop + CTA</td></tr>
    <tr><td style="padding:5px 8px;">Open Graph Title</td><td style="padding:5px 8px;">40–60 characters</td><td style="padding:5px 8px; color:#64748b;">Matches title tag or social-optimised variant</td></tr>
  </table>

  {% set meta_issues = by_cat.get('meta', []) %}
  {% if meta_issues %}
    {% for issue in meta_issues %}
    {{ render_issue(issue) }}
    {% endfor %}
  {% else %}
  <p style="color:#16a34a; font-weight:600;">✓ No meta issues detected</p>
  {% endif %}

  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Page 4</td>
    </tr></table>
  </div>
</div>


{# ═══════════════════════════ PAGE 5: CONTENT QUALITY ═══════════════════════════ #}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Deep Dive — Content Quality</div>
    <h1 style="font-size:18px;">Content Quality</h1>
    <div class="subtitle">
      Score: {{ audit.scores.content }}/25
      &nbsp;·&nbsp; Avg. {{ audit.stats.avg_word_count }} words/page
      &nbsp;·&nbsp; {{ audit.stats.pages_with_h1 }}/{{ audit.stats.pages_crawled }} pages have H1
    </div>
  </div>

  {% set content_pct = (audit.scores.content / 25 * 100) | int %}
  <div class="cat-banner" style="background:{% if content_pct >= 80 %}#f0fdf4{% elif content_pct >= 50 %}#fffbeb{% else %}#fff1f2{% endif %}; border-left: 4px solid {% if content_pct >= 80 %}#16a34a{% elif content_pct >= 50 %}#f59e0b{% else %}#e11d48{% endif %};">
    <div class="cat-banner-title" style="color:{% if content_pct >= 80 %}#166534{% elif content_pct >= 50 %}#92400e{% else %}#9f1239{% endif %};">
      Content Quality: {{ audit.scores.content }}/25 ({{ content_pct }}%)
    </div>
    <div class="cat-banner-sub" style="color:{% if content_pct >= 80 %}#166534{% elif content_pct >= 50 %}#92400e{% else %}#9f1239{% endif %};">
      H1 headings signal the page topic to Google. Thin content (under 300 words) can trigger
      Google's quality filters, suppressing rankings for all pages on the domain.
      Alt text affects both image search visibility and accessibility compliance.
    </div>
  </div>

  <h3>Content Stats Summary</h3>
  <table style="width:100%; border-collapse:collapse; font-size:10px; margin-bottom:12px;">
    <tr style="background:#f1f5f9;">
      <th style="padding:5px 8px; text-align:left; border-bottom:1px solid #e2e8f0;">Metric</th>
      <th style="padding:5px 8px; text-align:left; border-bottom:1px solid #e2e8f0;">Count</th>
      <th style="padding:5px 8px; text-align:left; border-bottom:1px solid #e2e8f0;">Status</th>
    </tr>
    <tr><td style="padding:5px 8px; border-bottom:1px solid #f1f5f9;">Pages with H1</td>
        <td style="padding:5px 8px; border-bottom:1px solid #f1f5f9;">{{ audit.stats.pages_with_h1 }}/{{ audit.stats.pages_crawled }}</td>
        <td style="padding:5px 8px; border-bottom:1px solid #f1f5f9; {% if audit.stats.pages_with_h1 == audit.stats.pages_crawled %}color:#16a34a;font-weight:700;">✓ All pages{% else %}color:#dc2626;font-weight:700;">✗ {{ audit.stats.pages_crawled - audit.stats.pages_with_h1 }} missing{% endif %}</td>
    </tr>
    <tr><td style="padding:5px 8px; border-bottom:1px solid #f1f5f9;">Average word count</td>
        <td style="padding:5px 8px; border-bottom:1px solid #f1f5f9;">{{ audit.stats.avg_word_count }} words</td>
        <td style="padding:5px 8px; border-bottom:1px solid #f1f5f9; {% if audit.stats.avg_word_count >= 500 %}color:#16a34a;font-weight:700;">✓ Healthy{% elif audit.stats.avg_word_count >= 300 %}color:#d97706;font-weight:700;">⚠ Acceptable{% else %}color:#dc2626;font-weight:700;">✗ Too thin{% endif %}</td>
    </tr>
    <tr><td style="padding:5px 8px;">Pages with title</td>
        <td style="padding:5px 8px;">{{ audit.stats.pages_with_title }}/{{ audit.stats.pages_crawled }}</td>
        <td style="padding:5px 8px; {% if audit.stats.pages_with_title == audit.stats.pages_crawled %}color:#16a34a;font-weight:700;">✓ All pages{% else %}color:#dc2626;font-weight:700;">✗ {{ audit.stats.pages_crawled - audit.stats.pages_with_title }} missing{% endif %}</td>
    </tr>
  </table>

  {% set content_issues = by_cat.get('content', []) %}
  {% if content_issues %}
    {% for issue in content_issues %}
    {{ render_issue(issue) }}
    {% endfor %}
  {% else %}
  <p style="color:#16a34a; font-weight:600;">✓ No content quality issues detected</p>
  {% endif %}

  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Page 5</td>
    </tr></table>
  </div>
</div>


{# ═══════════════════════════ PAGE 6: SCHEMA & STRUCTURED DATA ═══════════════════════════ #}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Deep Dive — Structured Data</div>
    <h1 style="font-size:18px;">Schema &amp; Structured Data</h1>
    <div class="subtitle">
      Score: {{ audit.scores.schema }}/15
      &nbsp;·&nbsp; {{ audit.stats.pages_with_schema }}/{{ audit.stats.pages_crawled }} pages have schema markup
    </div>
  </div>

  {% set schema_pct = (audit.scores.schema / 15 * 100) | int %}
  <div class="cat-banner" style="background:#f0fdf4; border-left: 4px solid #10b981;">
    <div class="cat-banner-title" style="color:#166534;">
      What Schema Markup Does for Rankings
    </div>
    <div class="cat-banner-sub" style="color:#166534;">
      JSON-LD structured data enables <strong>rich results</strong> in Google Search — star ratings,
      FAQ dropdowns, prices, review counts, and more. Rich results typically achieve
      <strong>20–30% higher CTR</strong> than plain blue links. Each gap in the table below
      is a missed rich result opportunity.
    </div>
  </div>

  <h2>Schema Coverage by Page Type</h2>

  {% set SCHEMA_MAP = {
    'homepage': 'Organization + WebSite',
    'product': 'Product + AggregateRating',
    'listing': 'ItemList + FAQPage',
    'detail': 'SoftwareApplication / LocalBusiness + FAQPage',
    'blog_post': 'Article + FAQPage',
    'location': 'LocalBusiness + FAQPage',
    'pricing': 'FAQPage',
    'profile': 'Person / LocalBusiness',
    'about': 'Organization',
    'generic': 'WebPage + FAQPage',
  } %}

  <table class="schema-table">
    <thead>
      <tr>
        <th>Page Type</th>
        <th>Pages Found</th>
        <th>Have Schema</th>
        <th>Gap</th>
        <th>Recommended Schema</th>
        <th>Rich Result Unlocked</th>
      </tr>
    </thead>
    <tbody>
      {% for ptype, cov in audit.schema_coverage.items() if ptype not in ['legal','contact','technical'] %}
      {% set gap = cov.total - cov.with_schema %}
      {% set pct_covered = ((cov.with_schema / cov.total) * 100) | int if cov.total > 0 else 0 %}
      <tr>
        <td style="font-weight:600;">{{ ptype | title }}</td>
        <td>{{ cov.total }}</td>
        <td>{{ cov.with_schema }} ({{ pct_covered }}%)</td>
        <td class="{% if gap == 0 %}gap-ok{% elif gap < cov.total %}gap-some{% else %}gap-none{% endif %}">
          {% if gap == 0 %}✓ Complete{% elif gap == 1 %}1 missing{% else %}{{ gap }} missing{% endif %}
        </td>
        <td style="font-size:9px; color:#64748b;">{{ SCHEMA_MAP.get(ptype, 'WebPage') }}</td>
        <td style="font-size:9px; color:#64748b;">
          {% if ptype == 'product' %}Price + Rating stars
          {% elif ptype == 'listing' %}FAQ dropdown
          {% elif ptype in ['detail','profile'] %}Business info panel
          {% elif ptype == 'blog_post' %}Article rich result
          {% elif ptype == 'homepage' %}Knowledge Panel / Sitelinks
          {% elif ptype == 'pricing' %}FAQ dropdown
          {% else %}Enhanced result{% endif %}
        </td>
      </tr>
      {% endfor %}
    </tbody>
  </table>

  <div class="divider"></div>
  <h2>Schema Issues</h2>

  {% set schema_issues = by_cat.get('schema', []) %}
  {% if schema_issues %}
    {% for issue in schema_issues %}
    {{ render_issue(issue) }}
    {% endfor %}
  {% else %}
  <p style="color:#16a34a; font-weight:600;">✓ No schema issues detected</p>
  {% endif %}

  {% if audit.stats.pages_with_schema > 0 %}
  <div class="highlight-box" style="margin-top:10px;">
    <strong>{{ audit.stats.pages_with_schema }} pages</strong> already have schema markup — this is a good foundation.
    Priority should be extending coverage to the page types with gaps shown above,
    particularly those that unlock high-visibility rich results (FAQ, ratings, article).
  </div>
  {% endif %}

  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Page 6</td>
    </tr></table>
  </div>
</div>


{# ═══════════ PAGE 7: AI VISIBILITY / GEO ═══════════════════════════════ #}
{% if audit.ai_visibility_data or audit.scores.has_ai_visibility_data %}
{% set ai = audit.ai_visibility_data or {} %}
{% set ai_score = audit.scores.ai_visibility %}
{% set ai_max = audit.scores.ai_visibility_max or 15 %}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Deep Dive — AI Visibility</div>
    <h1 style="font-size:18px;">AI Visibility &amp; GEO (Generative Engine Optimization)</h1>
    <div class="subtitle">2026: AI Overviews appear on 48% of queries · Structured-data pages cited 73% more</div>
  </div>

  {# Score badge #}
  {% set ai_color = '#16a34a' if ai_score and ai_score >= 12 else ('#d97706' if ai_score and ai_score >= 7 else '#dc2626') %}
  <div class="cat-banner" style="background:{% if ai_score and ai_score >= 12 %}#f0fdf4{% elif ai_score and ai_score >= 7 %}#fffbeb{% else %}#fff1f2{% endif %}; border-left:4px solid {{ ai_color }}; margin-bottom:16px;">
    <div class="cat-banner-title" style="color:{{ ai_color }};">
      AI Visibility Score: {{ ai_score if ai_score is not none else 'N/A' }}/{{ ai_max }}
      {% if ai_score and ai_score >= 12 %} — Good{% elif ai_score and ai_score >= 7 %} — Needs Improvement{% elif ai_score %} — Critical Gaps{% endif %}
    </div>
    <div class="cat-banner-sub" style="font-size:10px; margin-top:4px; color:#475569;">
      This score measures whether AI systems (ChatGPT, Perplexity, Google AI Overviews, Copilot) can access,
      extract, and cite your content. A site can rank #1 organically but score 0/15 here — these are independent signals.
    </div>
  </div>

  {# Bot access matrix #}
  {% set bot_matrix = ai.get('bot_matrix', []) if ai else [] %}
  {% if bot_matrix %}
  <h2>AI Bot Access Matrix</h2>
  <table class="schema-table" style="margin-bottom:16px;">
    <thead>
      <tr>
        <th>Bot</th>
        <th>Operator</th>
        <th>Tier</th>
        <th>Access</th>
        <th>Recommendation</th>
      </tr>
    </thead>
    <tbody>
      {% for b in bot_matrix %}
      {% set tier_label = {'search': 'Search / Retrieval', 'user_fetch': 'User Fetch', 'training': 'Training'}.get(b.tier, b.tier) %}
      {% set access_color = '#16a34a' if b.access == 'allowed' else ('#dc2626' if b.access == 'blocked' else '#94a3b8') %}
      {% set access_icon = '✅ Allowed' if b.access == 'allowed' else ('❌ Blocked' if b.access == 'blocked' else '⚪ Unknown') %}
      <tr style="border-bottom:1px solid #f1f5f9;">
        <td style="font-weight:600; font-size:10px;">{{ b.agent }}</td>
        <td style="font-size:10px; color:#64748b;">{{ b.label }}</td>
        <td style="font-size:10px;">
          <span style="padding:2px 7px; border-radius:10px; font-size:9px; font-weight:600;
            background:{% if b.tier == 'search' %}#dbeafe{% elif b.tier == 'user_fetch' %}#dcfce7{% else %}#f3f4f6{% endif %};
            color:{% if b.tier == 'search' %}#1d4ed8{% elif b.tier == 'user_fetch' %}#166534{% else %}#374151{% endif %};">
            {{ tier_label }}
          </span>
        </td>
        <td style="color:{{ access_color }}; font-weight:600; font-size:10px;">{{ access_icon }}</td>
        <td style="font-size:9px; color:#475569;">{{ 'Must allow — direct citation channel' if b.rec == 'ALLOW' else 'Your choice — no direct traffic return' }}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>

  {% set stealth_caveat = ai.get('stealth_caveat') %}
  {% if stealth_caveat %}
  <div style="padding:8px 12px; background:#fffbeb; border:1px solid #fbbf24; border-radius:6px; font-size:9px; color:#92400e; margin-bottom:12px;">
    ⚠️ <strong>Note:</strong> {{ stealth_caveat }}
  </div>
  {% endif %}
  {% else %}
  <div style="padding:12px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px; color:#64748b; font-size:10px; margin-bottom:12px;">
    Bot matrix not available — AI Visibility scan was not included in this audit run.
  </div>
  {% endif %}

  {# GEO content signals from issues #}
  {% set ai_issues = [] %}
  {% for issue in audit.issues %}{% if issue.category == 'ai_visibility' %}{% set _ = ai_issues.append(issue) %}{% endif %}{% endfor %}
  {% if ai_issues %}
  <h2>AI Visibility Issues</h2>
  {% for issue in ai_issues %}
  {{ render_issue(issue) }}
  {% endfor %}
  {% endif %}

  {# llms.txt + IndexNow status #}
  {% set llms = ai.get('llms_txt', {}) if ai else {} %}
  {% set indexnow = ai.get('indexnow', {}) if ai else {} %}
  {% if llms or indexnow %}
  <div style="display:flex; gap:12px; margin-top:14px;">
    {% if llms %}
    <div style="flex:1; padding:10px 12px; background:{% if llms.present %}#f0fdf4{% else %}#f8fafc{% endif %}; border:1px solid {% if llms.present %}#86efac{% else %}#e2e8f0{% endif %}; border-radius:8px;">
      <div style="font-size:10px; font-weight:700; margin-bottom:4px;">llms.txt</div>
      <div style="font-size:11px;">{% if llms.present %}✅ Present{% else %}⚪ Not found{% endif %}</div>
      <div style="font-size:9px; color:#64748b; margin-top:3px;">{{ llms.note or 'No measurable SEO impact confirmed (May 2026).' }}</div>
    </div>
    {% endif %}
    {% if indexnow %}
    <div style="flex:1; padding:10px 12px; background:{% if indexnow.detected %}#f0fdf4{% else %}#fff1f2{% endif %}; border:1px solid {% if indexnow.detected %}#86efac{% else %}#fca5a5{% endif %}; border-radius:8px;">
      <div style="font-size:10px; font-weight:700; margin-bottom:4px;">IndexNow (Bing / Copilot)</div>
      <div style="font-size:11px;">{% if indexnow.detected %}✅ Detected{% else %}❌ Not detected{% endif %}</div>
      <div style="font-size:9px; color:#64748b; margin-top:3px;">{{ indexnow.note or 'Enables real-time Bing/Copilot indexing on publish.' }}</div>
    </div>
    {% endif %}
  </div>
  {% endif %}

  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Page 7</td>
    </tr></table>
  </div>
</div>
{% endif %}


{# ═══════════════════════════ PAGE 8: PAGE SPEED ═══════════════════════════ #}
{% if audit.psi_data %}
{% set psi = audit.psi_data %}
{% set ps = psi.summary %}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Deep Dive — Page Speed</div>
    <h1 style="font-size:18px;">Core Web Vitals &amp; Performance</h1>
    <div class="subtitle">
      Mobile: {% if ps.avg_mobile_score is not none %}{{ ps.avg_mobile_score }}/100{% else %}N/A{% endif %}
      &nbsp;·&nbsp; Desktop: {% if ps.avg_desktop_score is not none %}{{ ps.avg_desktop_score }}/100{% else %}N/A{% endif %}
      &nbsp;·&nbsp; {{ psi.pages_tested | length }} pages tested via Google PageSpeed Insights
    </div>
  </div>

  {# Banner #}
  {% set mob = ps.avg_mobile_score if ps.avg_mobile_score is not none else 0 %}
  <div class="cat-banner" style="background:{% if mob >= 90 %}#f0fdf4{% elif mob >= 75 %}#fffbeb{% elif mob >= 50 %}#fef3c7{% else %}#fff1f2{% endif %}; border-left: 4px solid {% if mob >= 90 %}#16a34a{% elif mob >= 75 %}#f59e0b{% elif mob >= 50 %}#d97706{% else %}#e11d48{% endif %};">
    <div class="cat-banner-title" style="color:{% if mob >= 90 %}#166534{% elif mob >= 75 %}#92400e{% elif mob >= 50 %}#92400e{% else %}#9f1239{% endif %};">
      Mobile Performance: {% if ps.avg_mobile_score is not none %}{{ ps.avg_mobile_score }}/100{% else %}N/A{% endif %}
      &nbsp;·&nbsp; Desktop: {% if ps.avg_desktop_score is not none %}{{ ps.avg_desktop_score }}/100{% else %}N/A{% endif %}
    </div>
    <div class="cat-banner-sub" style="color:#374151;">
      Core Web Vitals (LCP, CLS, INP) are direct Google ranking signals since 2021.
      Scores below 75 on mobile actively suppress rankings. Google's field data
      (from real Chrome users) is shown where available.
    </div>
  </div>

  {# CWV gauges — worst case across tested pages #}
  <h2>Core Web Vitals (Worst Case Across Tested Pages)</h2>
  <table class="cwv-table">
    <tr>
      {# LCP #}
      <td class="cwv-cell">
        {% set lcp_ms = ps.worst_lcp_ms %}
        {% set lcp_s = (lcp_ms / 1000) | round(2) if lcp_ms else None %}
        <div class="cwv-metric" style="color:{{ cwv_color(ps.worst_lcp_status) }};">
          {{ lcp_s }}s
        </div>
        <div class="cwv-name">LCP</div>
        <div class="cwv-status" style="background:{{ cwv_color(ps.worst_lcp_status) }}20; color:{{ cwv_color(ps.worst_lcp_status) }};">
          {{ cwv_label(ps.worst_lcp_status) }}
        </div>
        <div class="cwv-threshold">Good: &lt;2.0s</div>
      </td>
      {# CLS #}
      <td class="cwv-cell">
        {% set cls_val = ps.worst_cls %}
        <div class="cwv-metric" style="color:{{ cwv_color(ps.worst_cls_status) }};">
          {{ cls_val | round(3) if cls_val is not none else "N/A" }}
        </div>
        <div class="cwv-name">CLS</div>
        <div class="cwv-status" style="background:{{ cwv_color(ps.worst_cls_status) }}20; color:{{ cwv_color(ps.worst_cls_status) }};">
          {{ cwv_label(ps.worst_cls_status) }}
        </div>
        <div class="cwv-threshold">Good: &lt;0.1</div>
      </td>
      {# TBT (INP proxy) #}
      <td class="cwv-cell">
        {% set tbt_ms = ps.worst_tbt_ms %}
        <div class="cwv-metric" style="color:{{ cwv_color(ps.worst_tbt_status) }};">
          {{ tbt_ms }}ms
        </div>
        <div class="cwv-name">TBT (INP proxy)</div>
        <div class="cwv-status" style="background:{{ cwv_color(ps.worst_tbt_status) }}20; color:{{ cwv_color(ps.worst_tbt_status) }};">
          {{ cwv_label(ps.worst_tbt_status) }}
        </div>
        <div class="cwv-threshold">Good: &lt;200ms</div>
      </td>
      {# TTFB #}
      <td class="cwv-cell">
        {% set ttfb_ms = ps.worst_ttfb_ms %}
        {% set ttfb_s = (ttfb_ms / 1000) | round(2) if ttfb_ms else None %}
        <div class="cwv-metric" style="color:{{ cwv_color(ps.worst_ttfb_status) }};">
          {{ ttfb_s }}s
        </div>
        <div class="cwv-name">TTFB</div>
        <div class="cwv-status" style="background:{{ cwv_color(ps.worst_ttfb_status) }}20; color:{{ cwv_color(ps.worst_ttfb_status) }};">
          {{ cwv_label(ps.worst_ttfb_status) }}
        </div>
        <div class="cwv-threshold">Good: &lt;0.8s</div>
      </td>
    </tr>
  </table>

  <div class="divider"></div>

  {# Per-page scores table #}
  <h2>Per-Page Performance Scores</h2>
  <table style="width:100%; border-collapse:collapse; font-size:10px; margin-bottom:12px;">
    <thead>
      <tr style="background:#f1f5f9;">
        <th style="padding:5px 8px; text-align:left; border-bottom:2px solid #e2e8f0;">Page</th>
        <th style="padding:5px 8px; text-align:center; border-bottom:2px solid #e2e8f0; width:70px;">Mobile</th>
        <th style="padding:5px 8px; text-align:center; border-bottom:2px solid #e2e8f0; width:70px;">Desktop</th>
        <th style="padding:5px 8px; text-align:center; border-bottom:2px solid #e2e8f0; width:65px;">LCP</th>
        <th style="padding:5px 8px; text-align:center; border-bottom:2px solid #e2e8f0; width:60px;">CLS</th>
        <th style="padding:5px 8px; text-align:center; border-bottom:2px solid #e2e8f0; width:60px;">Field</th>
      </tr>
    </thead>
    <tbody>
      {% set pages_tested = psi.pages_tested %}
      {% for url in pages_tested %}
        {% set mob_r  = psi.results | selectattr("url","equalto",url) | selectattr("strategy","equalto","mobile")  | first | default({}) %}
        {% set desk_r = psi.results | selectattr("url","equalto",url) | selectattr("strategy","equalto","desktop") | first | default({}) %}
        {% set mob_score  = mob_r.performance_score %}
        {% set desk_score = desk_r.performance_score %}
        <tr style="border-bottom:1px solid #f1f5f9; page-break-inside:avoid;">
          <td style="padding:5px 8px; color:#334155; word-break:break-all; font-size:9px;">{{ trunc_url(url, 55) }}</td>
          <td style="padding:5px 8px; text-align:center; font-weight:700; color:{{ perf_score_color(mob_score) }};">
            {% if mob_score is not none %}{{ mob_score }}{% else %}—{% endif %}
          </td>
          <td style="padding:5px 8px; text-align:center; font-weight:700; color:{{ perf_score_color(desk_score) }};">
            {% if desk_score is not none %}{{ desk_score }}{% else %}—{% endif %}
          </td>
          <td style="padding:5px 8px; text-align:center; font-size:9px; color:{{ cwv_color(mob_r.lcp_status) }};">
            {{ mob_r.lcp_display | default("—") }}
          </td>
          <td style="padding:5px 8px; text-align:center; font-size:9px; color:{{ cwv_color(mob_r.cls_status) }};">
            {{ mob_r.cls_display | default("—") }}
          </td>
          <td style="padding:5px 8px; text-align:center; font-size:9px; font-weight:600;
              color:{{ cwv_color('good' if mob_r.field_overall == 'FAST' else ('needs_improvement' if mob_r.field_overall == 'AVERAGE' else 'poor')) }};">
            {% if mob_r.field_overall %}{{ mob_r.field_overall | title }}{% else %}<span style="color:#94a3b8;">No data</span>{% endif %}
          </td>
        </tr>
      {% endfor %}
    </tbody>
  </table>

  {# Top Opportunities #}
  {% if ps.top_opportunities %}
  <div class="divider"></div>
  <h2>Top Lighthouse Opportunities</h2>
  <p style="margin-bottom:8px;">These are the highest-impact performance improvements identified by Google Lighthouse across tested pages:</p>
  <table style="width:100%; border-collapse:collapse; font-size:10px;">
    <thead>
      <tr style="background:#f1f5f9;">
        <th style="padding:5px 8px; text-align:left; border-bottom:2px solid #e2e8f0;">#</th>
        <th style="padding:5px 8px; text-align:left; border-bottom:2px solid #e2e8f0;">Opportunity</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #e2e8f0; width:90px;">Est. Savings</th>
      </tr>
    </thead>
    <tbody>
      {% for opp in ps.top_opportunities %}
      <tr style="border-bottom:1px solid #f1f5f9; page-break-inside:avoid;">
        <td style="padding:5px 8px; color:#94a3b8; font-weight:700;">{{ loop.index }}</td>
        <td style="padding:5px 8px; color:#0f172a;">{{ opp.title }}</td>
        <td style="padding:5px 8px; text-align:right; color:#d97706; font-weight:700;">
          ~{{ (opp.total_savings_ms / 1000) | round(1) }}s
        </td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
  {% endif %}

  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Page 7</td>
    </tr></table>
  </div>
</div>
{% endif %}

{# ═══════════════════════════ GSC PAGE: SEARCH CONSOLE PERFORMANCE ═══════════════════════════ #}
{% if gsc_data %}
{% set gsc = gsc_data %}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Google Search Console Data</div>
    <h1 style="font-size:18px;">Search Console Performance</h1>
    <div class="subtitle">
      Last {{ gsc.date_range_days }} days &nbsp;·&nbsp;
      {{ gsc.total_clicks | int | string }} clicks &nbsp;·&nbsp;
      {{ gsc.total_impressions | int | string }} impressions &nbsp;·&nbsp;
      Avg position {{ gsc.avg_position }}
    </div>
  </div>

  {# 90-day summary table #}
  <h2>90-Day Summary</h2>
  <table style="width:100%; border-collapse:collapse; font-size:10px; margin-bottom:14px;">
    <thead>
      <tr style="background:#f1f5f9;">
        <th style="padding:6px 10px; text-align:left; border-bottom:2px solid #e2e8f0;">Metric</th>
        <th style="padding:6px 10px; text-align:right; border-bottom:2px solid #e2e8f0;">Value</th>
      </tr>
    </thead>
    <tbody>
      <tr style="border-bottom:1px solid #f1f5f9;">
        <td style="padding:5px 10px; color:#334155;">Total Clicks</td>
        <td style="padding:5px 10px; text-align:right; font-weight:700; color:#0f172a;">{{ "{:,}".format(gsc.total_clicks | int) }}</td>
      </tr>
      <tr style="border-bottom:1px solid #f1f5f9;">
        <td style="padding:5px 10px; color:#334155;">Total Impressions</td>
        <td style="padding:5px 10px; text-align:right; font-weight:700; color:#0f172a;">{{ "{:,}".format(gsc.total_impressions | int) }}</td>
      </tr>
      <tr style="border-bottom:1px solid #f1f5f9;">
        <td style="padding:5px 10px; color:#334155;">Average CTR</td>
        <td style="padding:5px 10px; text-align:right; font-weight:700; color:#0f172a;">{{ "%.2f"|format(gsc.avg_ctr * 100) }}%</td>
      </tr>
      <tr style="border-bottom:1px solid #f1f5f9;">
        <td style="padding:5px 10px; color:#334155;">Average Position</td>
        <td style="padding:5px 10px; text-align:right; font-weight:700; color:#0f172a;">{{ gsc.avg_position }}</td>
      </tr>
      <tr>
        <td style="padding:5px 10px; color:#334155;">Total Queries</td>
        <td style="padding:5px 10px; text-align:right; font-weight:700; color:#0f172a;">{{ "{:,}".format(gsc.total_rows | int) }}</td>
      </tr>
    </tbody>
  </table>

  {# Branded vs Unbranded bar (text-based) #}
  {% set total_c = gsc.total_clicks | int %}
  {% if total_c > 0 %}
  <h2>Branded vs. Unbranded Clicks</h2>
  {% set branded_c   = gsc.branded_clicks | int %}
  {% set unbranded_c = gsc.unbranded_clicks | int %}
  {% set branded_pct   = ((branded_c   / total_c) * 100) | int %}
  {% set unbranded_pct = ((unbranded_c / total_c) * 100) | int %}
  <table style="width:100%; border-collapse:collapse; font-size:10px; margin-bottom:14px;">
    <tr>
      <td style="width:110px; padding:4px 0; color:#475569; font-weight:600;">Branded</td>
      <td style="padding:4px 6px;">
        <div style="background:#f1f5f9; border-radius:3px; height:12px;">
          <div style="width:{{ branded_pct }}%; background:#6366f1; height:12px; border-radius:3px;"></div>
        </div>
      </td>
      <td style="width:80px; padding:4px 0 4px 8px; font-weight:700; color:#0f172a;">{{ "{:,}".format(branded_c) }} ({{ branded_pct }}%)</td>
    </tr>
    <tr>
      <td style="padding:4px 0; color:#475569; font-weight:600;">Unbranded</td>
      <td style="padding:4px 6px;">
        <div style="background:#f1f5f9; border-radius:3px; height:12px;">
          <div style="width:{{ unbranded_pct }}%; background:#10b981; height:12px; border-radius:3px;"></div>
        </div>
      </td>
      <td style="padding:4px 0 4px 8px; font-weight:700; color:#0f172a;">{{ "{:,}".format(unbranded_c) }} ({{ unbranded_pct }}%)</td>
    </tr>
  </table>
  {% endif %}

  {# Top 10 queries table #}
  {% if gsc.top_queries %}
  <h2>Top 10 Queries by Clicks</h2>
  <table style="width:100%; border-collapse:collapse; font-size:9.5px; margin-bottom:14px;">
    <thead>
      <tr style="background:#f1f5f9;">
        <th style="padding:5px 8px; text-align:left; border-bottom:2px solid #e2e8f0;">#</th>
        <th style="padding:5px 8px; text-align:left; border-bottom:2px solid #e2e8f0;">Query</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #e2e8f0; width:55px;">Clicks</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #e2e8f0; width:75px;">Impressions</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #e2e8f0; width:55px;">CTR</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #e2e8f0; width:60px;">Position</th>
      </tr>
    </thead>
    <tbody>
      {% for row in gsc.top_queries[:10] %}
      {% set q = row.keys[0] if row.keys else "—" %}
      <tr style="border-bottom:1px solid #f1f5f9; page-break-inside:avoid;">
        <td style="padding:4px 8px; color:#94a3b8; font-weight:700;">{{ loop.index }}</td>
        <td style="padding:4px 8px; color:#0f172a; word-break:break-word;">{{ q | e }}</td>
        <td style="padding:4px 8px; text-align:right; font-weight:700; color:#0f172a;">{{ "{:,}".format(row.clicks | int) }}</td>
        <td style="padding:4px 8px; text-align:right; color:#475569;">{{ "{:,}".format(row.impressions | int) }}</td>
        <td style="padding:4px 8px; text-align:right; color:#475569;">{{ "%.1f"|format(row.ctr * 100) }}%</td>
        <td style="padding:4px 8px; text-align:right; color:#475569;">{{ "%.1f"|format(row.position) }}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
  {% endif %}

  {# Quick wins table #}
  {% if gsc.quick_wins %}
  <h2>Quick Wins (Position 5–20, High Impressions)</h2>
  <p style="margin-bottom:6px; font-size:9.5px; color:#475569;">
    These queries rank on page 1–2 with high impression volume — small ranking improvements here yield significant traffic gains.
  </p>
  <table style="width:100%; border-collapse:collapse; font-size:9.5px; margin-bottom:14px;">
    <thead>
      <tr style="background:#fefce8;">
        <th style="padding:5px 8px; text-align:left; border-bottom:2px solid #fde68a;">Query</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #fde68a; width:75px;">Impressions</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #fde68a; width:55px;">Clicks</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #fde68a; width:60px;">Position</th>
      </tr>
    </thead>
    <tbody>
      {% for row in gsc.quick_wins %}
      {% set q = row.keys[0] if row.keys else "—" %}
      <tr style="border-bottom:1px solid #fef9c3; page-break-inside:avoid;">
        <td style="padding:4px 8px; color:#0f172a;">{{ q | e }}</td>
        <td style="padding:4px 8px; text-align:right; font-weight:700; color:#92400e;">{{ "{:,}".format(row.impressions | int) }}</td>
        <td style="padding:4px 8px; text-align:right; color:#475569;">{{ "{:,}".format(row.clicks | int) }}</td>
        <td style="padding:4px 8px; text-align:right; color:#475569;">{{ "%.1f"|format(row.position) }}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
  {% endif %}

  {# Poor CTR queries #}
  {% if gsc.poor_ctr_queries %}
  <h2>Low CTR Opportunities</h2>
  <p style="margin-bottom:6px; font-size:9.5px; color:#475569;">
    Queries ranking well but with below-expected click-through rates — better titles and meta descriptions can recover these clicks.
  </p>
  <table style="width:100%; border-collapse:collapse; font-size:9.5px; margin-bottom:14px;">
    <thead>
      <tr style="background:#fff1f2;">
        <th style="padding:5px 8px; text-align:left; border-bottom:2px solid #fecdd3;">Query</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #fecdd3; width:75px;">Impressions</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #fecdd3; width:55px;">CTR</th>
        <th style="padding:5px 8px; text-align:right; border-bottom:2px solid #fecdd3; width:60px;">Position</th>
      </tr>
    </thead>
    <tbody>
      {% for row in gsc.poor_ctr_queries %}
      {% set q = row.keys[0] if row.keys else "—" %}
      <tr style="border-bottom:1px solid #fff1f2; page-break-inside:avoid;">
        <td style="padding:4px 8px; color:#0f172a;">{{ q | e }}</td>
        <td style="padding:4px 8px; text-align:right; color:#475569;">{{ "{:,}".format(row.impressions | int) }}</td>
        <td style="padding:4px 8px; text-align:right; font-weight:700; color:#dc2626;">{{ "%.1f"|format(row.ctr * 100) }}%</td>
        <td style="padding:4px 8px; text-align:right; color:#475569;">{{ "%.1f"|format(row.position) }}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
  {% endif %}

  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Search Console</td>
    </tr></table>
  </div>
</div>
{% elif gsc_data is not none and gsc_data.error is defined %}
{# GSC was requested but returned an error — show placeholder #}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Google Search Console Data</div>
    <h1 style="font-size:18px;">Search Console Performance</h1>
    <div class="subtitle">GSC data not available for this report</div>
  </div>
  <div class="highlight-box" style="background:#fff7ed; border-left-color:#f97316;">
    <strong>GSC Not Connected</strong><br>
    Search Console data could not be retrieved: {{ gsc_data.error | e }}<br><br>
    <strong>To connect GSC for future audits:</strong><br>
    1. Run the pipeline with <code>--gsc</code> and valid credentials<br>
    2. Service account: set <code>GSC_SERVICE_ACCOUNT_FILE</code> env var<br>
    3. OAuth: place <code>client_secret_*.json</code> in the <code>credentials/</code> directory
  </div>
  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Search Console</td>
    </tr></table>
  </div>
</div>
{% endif %}


{# ═══════════════════════════ PAGE 7: PRIORITY ROADMAP ═══════════════════════════ #}
<div class="page">
  <div class="section-header">
    <div class="eyebrow">Action Plan</div>
    <h1 style="font-size:18px;">30-Day Priority Roadmap</h1>
    <div class="subtitle">Fix in order shown — critical issues block all other SEO work</div>
  </div>

  <div class="roadmap-row">
    <div class="roadmap-week-badge">Week 1 — Critical</div>
    {% set crit_list = audit.issues | selectattr('priority', 'equalto', 'critical') | list %}
    {% if crit_list %}
      {% for issue in crit_list %}
      <div class="roadmap-item">
        <strong>{{ issue.issue | e }}</strong> —
        {{ issue.fix | truncate(120) | e }}
      </div>
      {% endfor %}
    {% else %}
    <div class="roadmap-item" style="color:#16a34a;">✓ No critical issues — move directly to Week 2</div>
    {% endif %}
  </div>

  <div class="roadmap-row" style="margin-top:8px;">
    <div class="roadmap-week-badge" style="background:#f59e0b;">Week 2 — High Priority</div>
    {% set high_list = audit.issues | selectattr('priority', 'equalto', 'high') | list %}
    {% if high_list %}
      {% for issue in high_list %}
      <div class="roadmap-item">
        <strong>{{ issue.issue | e }}</strong> —
        {{ issue.fix | truncate(120) | e }}
      </div>
      {% endfor %}
    {% else %}
    <div class="roadmap-item" style="color:#16a34a;">✓ No high priority issues</div>
    {% endif %}
  </div>

  <div class="roadmap-row" style="margin-top:8px;">
    <div class="roadmap-week-badge" style="background:#3b82f6;">Weeks 3–4 — Medium Priority</div>
    {% set med_list = audit.issues | selectattr('priority', 'equalto', 'medium') | list %}
    {% if med_list %}
      {% for issue in med_list %}
      <div class="roadmap-item">
        <strong>{{ issue.issue | e }}</strong> —
        {{ issue.fix | truncate(120) | e }}
      </div>
      {% endfor %}
    {% else %}
    <div class="roadmap-item" style="color:#16a34a;">✓ No medium priority issues</div>
    {% endif %}
  </div>

  <div class="divider"></div>
  <h2>Expected Impact Timeline</h2>

  <table class="timeline-table">
    <tr>
      <td class="timeline-cell" style="background:#f0fdf4;">
        <div class="timeline-title" style="color:#16a34a;">2–4 Weeks</div>
        <div class="timeline-text">Google re-crawls fixed pages. Schema rich results appear in Search Console. Indexing errors resolve. Canonical consolidation takes effect.</div>
      </td>
      <td class="timeline-cell" style="background:#eff6ff;">
        <div class="timeline-title" style="color:#2563eb;">4–8 Weeks</div>
        <div class="timeline-text">Title/meta fixes show as CTR improvements in GSC. Thin content fixes begin ranking for long-tail queries. Mobile usability improvements indexed.</div>
      </td>
      <td class="timeline-cell" style="background:#fefce8;">
        <div class="timeline-title" style="color:#d97706;">8–12 Weeks</div>
        <div class="timeline-text">Full ranking improvement measurable. Schema markup showing in rich results. Overall organic traffic increase visible in analytics.</div>
      </td>
    </tr>
  </table>

  <div class="divider"></div>
  <h2>Quick Wins (Start Today)</h2>
  <p>These medium-priority items have a high effort-to-impact ratio and can be resolved quickly:</p>
  {% for issue in quick_wins %}
  <div style="background:#f8fafc; border-radius:6px; padding:8px 11px; margin-bottom:6px; page-break-inside:avoid;">
    <span class="priority-badge" style="background:#bfdbfe; color:#1d4ed8;">quick win</span>
    <span style="font-size:10.5px; font-weight:600; margin-left:6px; color:#0f172a;">{{ issue.issue | e }}</span>
    <div style="font-size:9.5px; color:#64748b; margin-top:4px;">{{ issue.fix | truncate(160) | e }}</div>
  </div>
  {% else %}
  <p style="color:#16a34a; font-weight:600;">✓ All medium-priority items are already listed in the roadmap above.</p>
  {% endfor %}

  <div class="divider"></div>
  <p style="font-size:9.5px; color:#94a3b8; font-style:italic; margin-top:8px;">
    This report was generated via automated crawl analysis of the live site on {{ generated_date }}.
    Results reflect the state of the site at audit time. Re-audit after implementing fixes to verify
    resolution and track score improvement. For traffic-layer analysis, connect Google Search Console.
  </p>

  <div class="page-footer">
    <table><tr>
      <td>{{ audit.domain }} · SEO Audit Report</td>
      <td style="text-align:center;">Confidential · {{ generated_date }}</td>
      <td style="text-align:right;">Page {{ 8 if audit.psi_data else 7 }}</td>
    </tr></table>
  </div>
</div>


</body>
</html>"""


# ─────────────────────────────────────────────────────────────
# JINJA2 MACRO: render a single issue card
# We define this as a callable passed into the template context.
# ─────────────────────────────────────────────────────────────

ISSUE_CARD_MACRO = """
{%- macro render_issue(issue) -%}
<div class="issue-card" style="background:{{ priority_bg(issue.priority) }}; border-left: 4px solid {{ priority_border(issue.priority) }};">
  <div class="issue-title-row">
    <span class="priority-badge" style="background:{{ badge_bg(issue.priority) }}; color:{{ badge_color(issue.priority) }};">{{ issue.priority }}</span>
    <span class="issue-title">{{ issue.issue | e }}</span>
  </div>
  {% if issue.detail %}
  <div class="issue-detail">{{ issue.detail | e }}</div>
  {% endif %}
  <div class="fix-label">How to Fix</div>
  <div class="fix-text">{{ issue.fix | e }}</div>
  {% if issue.impact_estimate %}
  <div class="impact-text">&#9654; Business impact: {{ issue.impact_estimate | e }}</div>
  {% endif %}
  {% if issue.affected_urls %}
  <div class="affected-urls">
    <strong>Affected URLs:</strong><br>
    {% for url in issue.affected_urls[:5] %}
    {{ trunc_url(url) }}<br>
    {% endfor %}
    {% if issue.affected_urls | length > 5 %}
    <em>… and {{ issue.affected_urls | length - 5 }} more</em>
    {% endif %}
  </div>
  {% endif %}
  {% if issue.platform_fix and issue.platform_fix.steps %}
  <div style="margin-top:8px; padding:8px 10px; background:#f0fdf4; border:1px solid #bbf7d0; border-radius:5px;">
    <div style="font-size:9.5px; font-weight:700; color:#166534; letter-spacing:.04em; margin-bottom:5px; text-transform:uppercase;">
      Fix in {{ issue.platform_fix.cms }}
      {%- set _d = issue.platform_fix.difficulty -%}
      {%- if _d == 'easy' %} &nbsp;·&nbsp; Easy{%- elif _d == 'medium' %} &nbsp;·&nbsp; Medium{%- elif _d == 'hard' %} &nbsp;·&nbsp; Hard{%- elif _d == 'blocked' %} &nbsp;·&nbsp; ⚠ Platform Blocked{%- endif %}
    </div>
    {% if issue.platform_fix.limitation_note %}
    <div style="font-size:9px; color:#92400e; margin-bottom:5px; font-style:italic;">⚠ {{ issue.platform_fix.limitation_note | e }}</div>
    {% endif %}
    {% for step in issue.platform_fix.steps %}
    <div style="font-size:9px; color:#166534; padding:1px 0; line-height:1.5;">{{ loop.index }}. {{ step | e }}</div>
    {% endfor %}
    {% if issue.platform_fix.workaround %}
    <div style="font-size:9px; color:#6b7280; margin-top:4px; font-style:italic;">Workaround: {{ issue.platform_fix.workaround | e }}</div>
    {% endif %}
  </div>
  {% endif %}
  {% if issue.claude_fix and not issue.claude_fix.error %}
  <div style="margin-top:10px; padding:10px 12px; background:#f0f9ff; border:1px solid #bae6fd; border-radius:6px;">
    <div style="font-size:10px; font-weight:700; color:#0369a1; letter-spacing:.04em; margin-bottom:6px;">
      ✦ CLAUDE FIX
      {% if issue.claude_fix.fix_type %} · {{ issue.claude_fix.fix_type | upper }}{% endif %}
      {% if issue.claude_fix.estimated_minutes %} · ⏱ {{ issue.claude_fix.estimated_minutes }} min{% endif %}
    </div>
    <div style="font-size:10px; color:#1e3a5f; white-space:pre-wrap; font-family:monospace; line-height:1.5;">{{ issue.claude_fix.fix_text | e }}</div>
  </div>
  {% endif %}
</div>
{%- endmacro -%}
"""


def build_report(audit_data: dict, output_path: str):
    """Render audit JSON to PDF."""
    issues = audit_data.get("issues", [])

    # Group by priority
    critical = [i for i in issues if i["priority"] == "critical"]
    high     = [i for i in issues if i["priority"] == "high"]

    # Group by category
    by_cat = {c: [i for i in issues if i["category"] == c]
              for c in ["technical", "meta", "content", "schema", "eeat"]}

    # Quick wins: medium priority issues (first 3)
    quick_wins = [i for i in issues if i["priority"] == "medium"][:3]

    # GSC data — passed through from seo_auditor (None if not present or errored)
    gsc_data = audit_data.get("gsc_data")

    # Build the full template: macro definition + report HTML
    full_template = ISSUE_CARD_MACRO + REPORT_HTML

    env = Environment(loader=BaseLoader())
    env.globals.update(
        grade_color=grade_color,
        grade_bg=grade_bg,
        priority_bg=priority_bg,
        priority_border=priority_border,
        badge_bg=badge_bg,
        badge_color=badge_color,
        score_bar_color=score_bar_color,
        trunc_url=trunc_url,
        cwv_color=cwv_color,
        cwv_label=cwv_label,
        perf_score_color=perf_score_color,
    )
    tmpl = env.from_string(full_template)

    # White-label / branding
    brand_name   = os.environ.get("BRAND_NAME", "DirectoryKit")
    brand_color  = os.environ.get("BRAND_PRIMARY_HEX", "#3b82f6")
    brand_footer = os.environ.get("BRAND_FOOTER", "directorykit.io")
    _logo_path   = os.environ.get("BRAND_LOGO_PATH", "")
    brand_logo_html = ""
    if _logo_path and os.path.isfile(_logo_path):
        import base64, mimetypes
        mime = mimetypes.guess_type(_logo_path)[0] or "image/png"
        with open(_logo_path, "rb") as _f:
            b64 = base64.b64encode(_f.read()).decode()
        brand_logo_html = f'<img src="data:{mime};base64,{b64}" style="height:32px; max-width:140px; object-fit:contain;" alt="{brand_name} logo">'

    crawl_health = audit_data.get("crawl_health", {})
    # Inject ai_visibility_data into the audit dict so the Jinja template can access it
    if "ai_visibility_data" not in audit_data:
        audit_data = dict(audit_data)  # shallow copy — don't mutate caller's dict
        audit_data["ai_visibility_data"] = None
    html_content = tmpl.render(
        audit=audit_data,
        generated_date=datetime.now().strftime("%B %d, %Y"),
        critical_issues=critical,
        high_issues=high,
        by_cat=by_cat,
        quick_wins=quick_wins,
        gsc_data=gsc_data,
        crawl_health=crawl_health,
        brand_name=brand_name,
        brand_color=brand_color,
        brand_footer=brand_footer,
        brand_logo_html=brand_logo_html,
    )

    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)

    if WEASYPRINT_AVAILABLE:
        WPHtml(string=html_content).write_pdf(output_path)
        print(f"[report] PDF saved: {output_path}")
    else:
        html_path = output_path.replace(".pdf", ".html")
        with open(html_path, "w") as f:
            f.write(html_content)
        print(f"[report] WeasyPrint not available — HTML saved: {html_path}")
        output_path = html_path

    return output_path


def build_snapshot(audit_data: dict, output_path: str):
    """
    Render a 2-page Snapshot teaser PDF.
    Page 1: Score gauge, grade, top 3 critical issues (names only), AI Visibility hook, CTA.
    Page 2: Tier comparison table + positioning statement.
    """
    # Brand / white-label
    brand_name    = os.environ.get("BRAND_NAME", "DirectoryKit")
    brand_color   = os.environ.get("BRAND_PRIMARY_HEX", "#3b82f6")
    brand_footer  = os.environ.get("BRAND_FOOTER", "directorykit.io")
    _logo_path    = os.environ.get("BRAND_LOGO_PATH", "")
    brand_logo_html = ""
    if _logo_path and os.path.isfile(_logo_path):
        import base64, mimetypes
        mime = mimetypes.guess_type(_logo_path)[0] or "image/png"
        with open(_logo_path, "rb") as _f:
            b64 = base64.b64encode(_f.read()).decode()
        brand_logo_html = f'<img src="data:{mime};base64,{b64}" style="height:28px; max-width:120px; object-fit:contain;" alt="{brand_name} logo">'
    brand_display = brand_logo_html if brand_logo_html else f'<span style="font-size:18px; font-weight:800; color:{brand_color};">{brand_name}</span>'

    scores  = audit_data.get("scores", {})
    domain  = audit_data.get("domain", "your site")
    issues  = audit_data.get("issues", [])
    ic      = audit_data.get("issue_summary", {})

    total_score = scores.get("total", 0)
    grade       = scores.get("grade", "F")
    ai_score    = scores.get("ai_visibility")
    ai_max      = scores.get("ai_visibility_max", 15)

    # Top 3 critical/high issues — names only (no fix detail)
    top_issues = [i for i in issues if i.get("priority") in ("critical", "high")][:3]
    if not top_issues:
        top_issues = issues[:3]

    # Grade colors
    g_color = grade_color(grade)
    g_bg    = grade_bg(grade)

    # Gauge arc percentage
    arc_pct = min(max(total_score, 0), 100)

    # AI Visibility row
    ai_row = ""
    if ai_score is not None:
        ai_color = "#16a34a" if ai_score >= 10 else ("#d97706" if ai_score >= 6 else "#dc2626")
        ai_row = f"""
        <tr>
          <td style="padding:6px 12px; color:#475569; font-size:11px;">AI Visibility / GEO</td>
          <td style="padding:6px 12px; font-weight:700; color:{ai_color}; font-size:11px; text-align:right;">{ai_score}/{ai_max}</td>
        </tr>"""
        ai_hook = f"""
        <div style="margin:20px 0; padding:14px 16px; background:#f0f9ff; border-left:4px solid #0ea5e9; border-radius:6px;">
          <div style="font-size:11px; color:#0369a1; font-weight:700; margin-bottom:4px;">AI VISIBILITY SCORE: {ai_score}/{ai_max}</div>
          <div style="font-size:10px; color:#1e3a5f; line-height:1.5;">
            ChatGPT, Perplexity, and Google AI Overviews appear on 48% of searches.
            {'Your site has significant gaps in AI citation readiness.' if ai_score < 8 else 'Your site has some AI citation opportunities to capture.'}
            The full audit shows exactly which AI bots are blocked or can&apos;t extract citable answers — and the exact fixes.
          </div>
        </div>"""
    else:
        ai_hook = ""

    # Issue rows
    priority_icons = {"critical": "🔴", "high": "🟠", "medium": "🟡"}
    issue_rows_html = ""
    for iss in top_issues:
        icon = priority_icons.get(iss.get("priority", ""), "⚪")
        issue_rows_html += f"""
        <div style="padding:8px 12px; margin-bottom:6px; background:#fff; border:1px solid #e2e8f0; border-radius:6px; display:flex; align-items:flex-start; gap:8px;">
          <span style="font-size:13px; flex-shrink:0;">{icon}</span>
          <div>
            <div style="font-size:11px; font-weight:600; color:#0f172a;">{iss.get('issue','')}</div>
            <div style="font-size:10px; color:#64748b; margin-top:2px;">{iss.get('category','').title()} · {iss.get('priority','').title()}</div>
          </div>
        </div>"""

    score_rows = ""
    for cat, max_v in [("technical", 25), ("meta", 25), ("content", 25), ("schema", 15)]:
        v = scores.get(cat)
        if v is not None:
            pct = int(v / max_v * 100)
            bar_color = "#16a34a" if pct >= 80 else ("#d97706" if pct >= 60 else "#dc2626")
            score_rows += f"""
            <tr>
              <td style="padding:5px 12px; color:#475569; font-size:10px; text-transform:capitalize;">{cat}</td>
              <td style="padding:5px 12px;">
                <div style="display:flex; align-items:center; gap:8px;">
                  <div style="width:80px; height:6px; background:#e2e8f0; border-radius:3px; overflow:hidden;">
                    <div style="width:{pct}%; height:100%; background:{bar_color}; border-radius:3px;"></div>
                  </div>
                  <span style="font-size:10px; color:#1e293b; font-weight:600;">{v}/{max_v}</span>
                </div>
              </td>
            </tr>"""
        score_rows += ai_row if cat == "schema" else ""

    snapshot_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  @page {{ size: A4; margin: 0; }}
  body {{ font-family: -apple-system, 'Inter', sans-serif; color: #0f172a; background: #fff; }}
  .page {{ width: 210mm; min-height: 297mm; padding: 28px 32px; page-break-after: always; }}
  .page:last-child {{ page-break-after: avoid; }}
</style>
</head>
<body>

<!-- PAGE 1: Score + Issues + AI hook -->
<div class="page" style="background: #fff;">

  <!-- Header -->
  <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:20px; padding-bottom:14px; border-bottom:2px solid {brand_color};">
    <div>
      {brand_display}
      <div style="font-size:11px; color:#64748b; margin-top:2px;">SEO + AI Visibility Snapshot</div>
    </div>
    <div style="text-align:right;">
      <div style="font-size:11px; color:#64748b;">{domain}</div>
      <div style="font-size:10px; color:#94a3b8; margin-top:1px;">{datetime.now().strftime("%B %Y")}</div>
    </div>
  </div>

  <!-- Score gauge + grade -->
  <div style="display:flex; align-items:center; gap:28px; margin-bottom:20px;">
    <div style="text-align:center; flex-shrink:0;">
      <div style="width:110px; height:110px; border-radius:50%; background:conic-gradient({g_color} {arc_pct}%, #e2e8f0 {arc_pct}%); display:flex; align-items:center; justify-content:center; position:relative;">
        <div style="width:82px; height:82px; border-radius:50%; background:#fff; display:flex; flex-direction:column; align-items:center; justify-content:center;">
          <div style="font-size:26px; font-weight:800; color:{g_color}; line-height:1;">{total_score}</div>
          <div style="font-size:10px; color:#94a3b8;">/ 100</div>
        </div>
      </div>
      <div style="margin-top:8px; display:inline-block; padding:3px 14px; background:{g_bg}; border-radius:12px; font-size:14px; font-weight:800; color:{g_color};">Grade {grade}</div>
    </div>
    <div style="flex:1;">
      <div style="font-size:15px; font-weight:700; color:#0f172a; margin-bottom:8px;">SEO Score Breakdown</div>
      <table style="width:100%; border-collapse:collapse;">
        {score_rows}
      </table>
    </div>
  </div>

  <!-- Issue summary chips -->
  <div style="display:flex; gap:10px; margin-bottom:18px;">
    <div style="padding:6px 14px; background:#fff1f2; border-radius:20px; font-size:11px; color:#e11d48; font-weight:600;">{ic.get('critical', 0)} Critical</div>
    <div style="padding:6px 14px; background:#fffbeb; border-radius:20px; font-size:11px; color:#b45309; font-weight:600;">{ic.get('high', 0)} High</div>
    <div style="padding:6px 14px; background:#eff6ff; border-radius:20px; font-size:11px; color:#1d4ed8; font-weight:600;">{ic.get('medium', 0)} Medium</div>
  </div>

  <!-- Top 3 issues (names only) -->
  <div style="font-size:12px; font-weight:700; color:#0f172a; margin-bottom:10px;">Top Issues Found</div>
  {issue_rows_html}

  <!-- AI Visibility hook -->
  {ai_hook}

  <!-- CTA -->
  <div style="margin-top:auto; padding:16px 18px; background:{brand_color}; border-radius:10px; color:#fff;">
    <div style="font-size:13px; font-weight:700; margin-bottom:4px;">Get the full 40-page action plan</div>
    <div style="font-size:10px; opacity:.9; line-height:1.5;">
      This snapshot covers the top surface findings. The full audit includes every issue with step-by-step CMS-specific fixes,
      Core Web Vitals analysis, AI bot access review, E-E-A-T assessment, and copy-paste code snippets —
      delivered as a board-ready PDF within 24 hours.
    </div>
    <div style="margin-top:8px; font-size:11px; font-weight:700;">{brand_footer}</div>
  </div>

</div>

<!-- PAGE 2: Tier comparison -->
<div class="page" style="background: #f8fafc;">

  <!-- Header -->
  <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:22px; padding-bottom:14px; border-bottom:2px solid {brand_color};">
    <div style="font-size:16px; font-weight:800; color:{brand_color};">Audit Tiers &amp; Pricing</div>
    <div style="font-size:10px; color:#94a3b8;">{brand_footer}</div>
  </div>

  <table style="width:100%; border-collapse:collapse; font-size:10px;">
    <thead>
      <tr style="background:{brand_color}; color:#fff;">
        <th style="padding:10px 12px; text-align:left; border-radius:6px 0 0 0;">Tier</th>
        <th style="padding:10px 12px; text-align:center;">Snapshot</th>
        <th style="padding:10px 12px; text-align:center;">Audit</th>
        <th style="padding:10px 12px; text-align:center; background:#2563eb;">Audit + Action Plan</th>
        <th style="padding:10px 12px; text-align:center; border-radius:0 6px 0 0;">Strategic Audit</th>
      </tr>
    </thead>
    <tbody>
      <tr style="background:#fff;">
        <td style="padding:8px 12px; color:#475569; font-weight:600;">Price</td>
        <td style="padding:8px 12px; text-align:center; color:#16a34a; font-weight:700;">Free</td>
        <td style="padding:8px 12px; text-align:center; font-weight:700;">₹7,500</td>
        <td style="padding:8px 12px; text-align:center; font-weight:800; color:#2563eb; background:#eff6ff;">₹15,000</td>
        <td style="padding:8px 12px; text-align:center; font-weight:700;">₹25,000</td>
      </tr>
      <tr style="background:#f8fafc;">
        <td style="padding:8px 12px; color:#475569;">Crawl depth</td>
        <td style="padding:8px 12px; text-align:center;">10 pages</td>
        <td style="padding:8px 12px; text-align:center;">50 pages</td>
        <td style="padding:8px 12px; text-align:center; background:#eff6ff; font-weight:600;">100 pages</td>
        <td style="padding:8px 12px; text-align:center;">200 pages</td>
      </tr>
      <tr style="background:#fff;">
        <td style="padding:8px 12px; color:#475569;">Core Web Vitals</td>
        <td style="padding:8px 12px; text-align:center;">Homepage</td>
        <td style="padding:8px 12px; text-align:center;">Top 5 pages</td>
        <td style="padding:8px 12px; text-align:center; background:#eff6ff; font-weight:600;">Top 20 pages</td>
        <td style="padding:8px 12px; text-align:center;">All pages</td>
      </tr>
      <tr style="background:#f8fafc;">
        <td style="padding:8px 12px; color:#475569;">AI Visibility / GEO</td>
        <td style="padding:8px 12px; text-align:center;">Score only</td>
        <td style="padding:8px 12px; text-align:center;">✓ Full</td>
        <td style="padding:8px 12px; text-align:center; background:#eff6ff; font-weight:600;">✓ Full + fixes</td>
        <td style="padding:8px 12px; text-align:center;">✓ + competitor</td>
      </tr>
      <tr style="background:#fff;">
        <td style="padding:8px 12px; color:#475569;">LLM Briefing Doc</td>
        <td style="padding:8px 12px; text-align:center; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; background:#eff6ff; font-weight:600; color:#16a34a;">✓ Included</td>
        <td style="padding:8px 12px; text-align:center; color:#16a34a;">✓ Included</td>
      </tr>
      <tr style="background:#f8fafc;">
        <td style="padding:8px 12px; color:#475569;">Claude copy-paste fixes</td>
        <td style="padding:8px 12px; text-align:center; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; background:#eff6ff; font-weight:600; color:#16a34a;">Top 10 issues</td>
        <td style="padding:8px 12px; text-align:center; color:#16a34a;">Top 10 issues</td>
      </tr>
      <tr style="background:#fff;">
        <td style="padding:8px 12px; color:#475569;">GSC traffic data</td>
        <td style="padding:8px 12px; text-align:center; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; background:#eff6ff; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; color:#16a34a;">✓ Real data</td>
      </tr>
      <tr style="background:#f8fafc;">
        <td style="padding:8px 12px; color:#475569;">Schema JSON-LD export</td>
        <td style="padding:8px 12px; text-align:center; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; background:#eff6ff; color:#94a3b8;">—</td>
        <td style="padding:8px 12px; text-align:center; color:#16a34a;">✓ Included</td>
      </tr>
    </tbody>
  </table>

  <!-- Positioning statement -->
  <div style="margin-top:24px; padding:16px 18px; background:#fff; border:1px solid #e2e8f0; border-radius:10px;">
    <div style="font-size:12px; font-weight:700; color:#0f172a; margin-bottom:6px;">Why {brand_name}?</div>
    <div style="font-size:10px; color:#475569; line-height:1.6;">
      The only SEO audit that scores your site on traditional search <em>and</em> GEO — whether ChatGPT, Claude, Gemini,
      and Perplexity can find, extract, and cite you. Every finding includes a specific fix for your CMS — Shopify,
      WordPress, Webflow, Wix, Squarespace, or custom code. No subscriptions, no dashboards — a board-ready PDF delivered within 24 hours.
    </div>
  </div>

  <!-- Add-ons -->
  <div style="margin-top:16px;">
    <div style="font-size:11px; font-weight:700; color:#0f172a; margin-bottom:8px;">À La Carte Add-ons</div>
    <div style="display:flex; flex-wrap:wrap; gap:8px;">
      <div style="padding:5px 12px; background:#fff; border:1px solid #e2e8f0; border-radius:16px; font-size:10px; color:#475569;">Extra competitor benchmark <strong>₹3,000</strong></div>
      <div style="padding:5px 12px; background:#fff; border:1px solid #e2e8f0; border-radius:16px; font-size:10px; color:#475569;">Content rewrites (top 10 pages) <strong>₹5,000</strong></div>
      <div style="padding:5px 12px; background:#fff; border:1px solid #e2e8f0; border-radius:16px; font-size:10px; color:#475569;">30-day re-audit <strong>₹3,000</strong></div>
      <div style="padding:5px 12px; background:#fff; border:1px solid #e2e8f0; border-radius:16px; font-size:10px; color:#475569;">White-label / agency branding <strong>₹5,000</strong></div>
      <div style="padding:5px 12px; background:#fff; border:1px solid #e2e8f0; border-radius:16px; font-size:10px; color:#475569;">Live walkthrough call (60 min) <strong>₹5,000</strong></div>
    </div>
  </div>

  <!-- Footer -->
  <div style="margin-top:20px; text-align:center; font-size:9px; color:#94a3b8;">
    {brand_name} · {brand_footer} · Generated {datetime.now().strftime("%B %d, %Y")}
  </div>

</div>

</body>
</html>"""

    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)

    if WEASYPRINT_AVAILABLE:
        WPHtml(string=snapshot_html).write_pdf(output_path)
        print(f"[snapshot] PDF saved: {output_path}")
    else:
        html_path = output_path.replace(".pdf", ".html")
        with open(html_path, "w") as f:
            f.write(snapshot_html)
        print(f"[snapshot] WeasyPrint not available — HTML saved: {html_path}")
        output_path = html_path

    return output_path


def main():
    parser = argparse.ArgumentParser(description="Build PDF report from audit JSON")
    parser.add_argument("audit_json", help="Path to audit JSON from seo_auditor.py")
    parser.add_argument("--output", help="Output path for PDF")
    args = parser.parse_args()

    with open(args.audit_json) as f:
        audit_data = json.load(f)

    domain = audit_data.get("domain", "unknown").replace(".", "_")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = args.output or f"outputs/reports/SEO_Audit_{domain}_{ts}.pdf"

    result = build_report(audit_data, out_path)

    score = audit_data["scores"]
    print(f"\n  Report ready: {result}")
    print(f"  Score: {score['total']}/100  Grade: {score['grade']}")
    print(f"  Critical: {audit_data['issue_summary'].get('critical',0)}  "
          f"High: {audit_data['issue_summary'].get('high',0)}\n")

    return result


if __name__ == "__main__":
    main()
