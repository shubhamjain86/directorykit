"""
pagespeed.py — Google PageSpeed Insights API integration.
Fetches Lighthouse + Core Web Vitals data for audited pages.

API key: set PSI_API_KEY env var, or pass api_key argument.
Without a key: works but rate-limited to ~2 req/min (31s delay between calls).
"""
import time
import os

try:
    import requests as _requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

PSI_API_BASE = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"

# CWV thresholds (Google's official values — updated March 2026 core update)
LCP_GOOD = 2000       # ms — tightened from 2500ms in March 2026 core update
LCP_POOR = 4000
INP_GOOD = 200        # ms — Interaction to Next Paint; equal ranking signal as of March 2026
INP_POOR = 500
CLS_GOOD = 0.1
CLS_POOR = 0.25
TBT_GOOD = 200        # ms — Total Blocking Time (Lighthouse lab proxy for INP)
TBT_POOR = 600
TTFB_GOOD = 800       # ms
TTFB_POOR = 1800


def _cwv_status(value, good, poor):
    if value is None:
        return None
    if value <= good:
        return "good"
    if value <= poor:
        return "needs_improvement"
    return "poor"


def _cwv_label(status):
    return {"good": "Good", "needs_improvement": "Needs Improvement", "poor": "Poor"}.get(status, "N/A")


def _cwv_color(status):
    return {"good": "#16a34a", "needs_improvement": "#d97706", "poor": "#dc2626"}.get(status, "#94a3b8")


def fetch_psi(url: str, api_key: str = None, strategy: str = "mobile") -> dict:
    """Call PSI API for one URL + strategy. Returns structured result dict."""
    if not REQUESTS_AVAILABLE:
        return {"url": url, "strategy": strategy, "error": "requests not installed", "performance_score": None}

    params = {"url": url, "strategy": strategy}
    if api_key:
        params["key"] = api_key

    try:
        # (connect_timeout, read_timeout) — 90s read gives Lighthouse enough time
        # for genuinely slow pages; some pages still time out if server is very slow
        resp = _requests.get(PSI_API_BASE, params=params, timeout=(10, 90))
        if resp.status_code != 200:
            # Parse Lighthouse error code for cleaner message (e.g. FAILED_DOCUMENT_REQUEST)
            try:
                err_body = resp.json()
                lh_err = (
                    err_body.get("lighthouseResult", {}).get("runtimeError", {}).get("code")
                    or err_body.get("error", {}).get("message", "")
                    or resp.text[:120]
                )
            except Exception:
                lh_err = resp.text[:120]
            return {"url": url, "strategy": strategy,
                    "error": f"PSI {resp.status_code}: {lh_err}", "performance_score": None}

        data = resp.json()
        lh = data.get("lighthouseResult", {})
        le = data.get("loadingExperience", {})

        audits = lh.get("audits", {})
        categories = lh.get("categories", {})

        # ── Core scores ──────────────────────────────────────
        perf_score = round((categories.get("performance", {}).get("score") or 0) * 100)

        def _num(audit_id):
            return audits.get(audit_id, {}).get("numericValue")

        def _disp(audit_id):
            return audits.get(audit_id, {}).get("displayValue", "N/A")

        lcp_ms   = _num("largest-contentful-paint")
        cls      = _num("cumulative-layout-shift")
        tbt_ms   = _num("total-blocking-time")
        fcp_ms   = _num("first-contentful-paint")
        ttfb_ms  = _num("server-response-time")
        si_ms    = _num("speed-index")

        # ── Field data (CrUX — real users) ───────────────────
        le_metrics  = le.get("metrics", {})
        field_lcp   = le_metrics.get("LARGEST_CONTENTFUL_PAINT_MS",          {}).get("category")
        field_inp   = le_metrics.get("EXPERIMENTAL_INTERACTION_TO_NEXT_PAINT", {}).get("category")
        field_cls   = le_metrics.get("CUMULATIVE_LAYOUT_SHIFT_SCORE",          {}).get("category")
        field_fcp   = le_metrics.get("FIRST_CONTENTFUL_PAINT_MS",              {}).get("category")
        field_overall = le.get("overall_category")
        has_field_data = bool(field_lcp or field_inp or field_cls)

        # ── Top opportunities (audits that save time) ─────────
        opportunities = []
        for audit_id, audit in audits.items():
            details = audit.get("details", {})
            savings = audit.get("numericValue") or 0
            if details.get("type") == "opportunity" and savings > 100:
                opportunities.append({
                    "title": audit.get("title", audit_id),
                    "savings_ms": round(savings),
                    "savings_display": audit.get("displayValue", ""),
                    "score": audit.get("score"),
                })
        opportunities.sort(key=lambda x: x["savings_ms"], reverse=True)

        # ── CWV status ────────────────────────────────────────
        lcp_status = _cwv_status(lcp_ms,  LCP_GOOD, LCP_POOR)
        cls_status = _cwv_status(cls,     CLS_GOOD, CLS_POOR)
        tbt_status = _cwv_status(tbt_ms,  TBT_GOOD, TBT_POOR)
        ttfb_status = _cwv_status(ttfb_ms, TTFB_GOOD, TTFB_POOR)

        return {
            "url":              url,
            "strategy":         strategy,
            "performance_score": perf_score,
            "lcp_ms":           round(lcp_ms)   if lcp_ms   is not None else None,
            "lcp_display":      _disp("largest-contentful-paint"),
            "lcp_status":       lcp_status,
            "cls":              round(cls, 3)    if cls      is not None else None,
            "cls_display":      _disp("cumulative-layout-shift"),
            "cls_status":       cls_status,
            "tbt_ms":           round(tbt_ms)    if tbt_ms   is not None else None,
            "tbt_display":      _disp("total-blocking-time"),
            "tbt_status":       tbt_status,
            "fcp_ms":           round(fcp_ms)    if fcp_ms   is not None else None,
            "fcp_display":      _disp("first-contentful-paint"),
            "ttfb_ms":          round(ttfb_ms)   if ttfb_ms  is not None else None,
            "ttfb_display":     _disp("server-response-time"),
            "ttfb_status":      ttfb_status,
            "si_ms":            round(si_ms)     if si_ms    is not None else None,
            "field_lcp":        field_lcp,
            "field_inp":        field_inp,
            "field_cls":        field_cls,
            "field_fcp":        field_fcp,
            "field_overall":    field_overall,
            "has_field_data":   has_field_data,
            "opportunities":    opportunities[:5],
            "error":            None,
        }

    except Exception as e:
        return {"url": url, "strategy": strategy, "error": str(e), "performance_score": None}


def select_psi_pages(pages: list, all_pages: bool = False, max_representative: int = 5) -> list:
    """Pick which pages to run PSI on.

    Only tests indexable pages — noindexed pages (app tools, editors, login pages)
    give misleading PSI scores because they require auth or are JS apps that
    Google never actually crawls or ranks.

    Even with all_pages=True we cap at PSI_MAX_TOTAL and PSI_MAX_PER_TYPE per
    page type. Job boards, e-commerce, and directories can have hundreds of
    structurally identical pages — testing all of them wastes quota and time
    without adding signal. The cap still gives full coverage of every distinct
    page template on the site.
    """
    from urllib.parse import urlparse as _up
    from collections import defaultdict

    PSI_MAX_TOTAL    = 50   # absolute ceiling even with all_pages=True
    PSI_MAX_PER_TYPE =  5   # representatives per page type

    def _is_psi_candidate(p: dict) -> bool:
        if p.get("crawl_failed"):
            return False
        if p.get("page_type") in ("technical",):
            return False
        if p.get("is_noindex"):
            return False
        # Skip query-string URLs — usually dynamic app states, not real pages
        if _up(p.get("url", "")).query:
            return False
        return True

    candidates = [p for p in pages if _is_psi_candidate(p)]

    if all_pages:
        # Smart sampling: up to PSI_MAX_PER_TYPE per page type, hard cap PSI_MAX_TOTAL.
        # This prevents 150 identical job-listing or product pages drowning the audit.
        by_type = defaultdict(list)
        for p in candidates:
            by_type[p.get("page_type", "generic")].append(p["url"])

        selected = []
        # Homepage always first
        for url in by_type.get("homepage", [])[:1]:
            selected.append(url)

        priority = ["pricing", "listing", "blog_post", "product", "detail",
                    "generic", "about", "contact", "legal"]
        for ptype in priority:
            for url in by_type.get(ptype, [])[:PSI_MAX_PER_TYPE]:
                if url not in selected:
                    selected.append(url)
                if len(selected) >= PSI_MAX_TOTAL:
                    break
            if len(selected) >= PSI_MAX_TOTAL:
                break

        print(f"      PSI page selection: {len(candidates)} candidates → {len(selected)} sampled "
              f"(≤{PSI_MAX_PER_TYPE}/type, cap {PSI_MAX_TOTAL})", flush=True)
        return selected

    selected = []
    # Always homepage first
    for p in candidates:
        if p.get("page_type") == "homepage":
            if p["url"] not in selected:
                selected.append(p["url"])
            break

    # One of each content type in priority order
    for ptype in ("pricing", "listing", "blog_post", "product", "detail", "generic", "about"):
        if len(selected) >= max_representative:
            break
        for p in candidates:
            if p.get("page_type") == ptype and p["url"] not in selected:
                selected.append(p["url"])
                break

    return selected


def run_psi_audit(pages: list, api_key: str = None, all_pages: bool = False, max_representative: int = 5) -> dict:
    """
    Run PSI for selected pages (mobile + desktop).
    Returns dict with 'results' list and 'summary' aggregate.
    """
    key = api_key or os.environ.get("PSI_API_KEY", "")
    urls = select_psi_pages(pages, all_pages=all_pages, max_representative=max_representative)

    if not urls:
        return {"results": [], "pages_tested": [], "summary": {}}

    # Without an API key PSI allows only 2 req/min (31s between calls).
    # Cap at 10 pages to keep runtime sane; Premium users should set PSI_API_KEY.
    if not key and len(urls) > 10:
        print(f"      ⚠ No PSI_API_KEY set — capping PSI at 10 pages (had {len(urls)})")
        print(f"      Set PSI_API_KEY env var to test all pages (free, 25k/day quota)")
        urls = urls[:10]

    n_calls = len(urls) * 2
    print(f"      PageSpeed Insights: {len(urls)} pages × 2 strategies = {n_calls} API calls")
    if not key:
        est = round(n_calls * 31 / 60, 1)
        print(f"      No API key — rate-limited (~31s between calls, est. {est} min)")

    # Delay between calls: with key ~0.5s, without key ~31s (2/min limit)
    delay = 0.5 if key else 31.0

    results = []
    for i, url in enumerate(urls):
        for strategy in ("mobile", "desktop"):
            short = (url[:55] + "…") if len(url) > 55 else url
            print(f"      [{i+1}/{len(urls)}] [{strategy:7}] {short}")
            # Retry once on transient errors (timeout, 400 Lighthouse errors, 500s)
            result = fetch_psi(url, api_key=key or None, strategy=strategy)
            _err = result.get("error", "")
            _retryable = _err and any(x in _err.lower() for x in ("timeout", "psi 400", "psi 5", "failed_document"))
            if _retryable:
                print(f"      ⚠ Transient error on {short} [{strategy}] — retrying in 3s...")
                time.sleep(3)
                result = fetch_psi(url, api_key=key or None, strategy=strategy)
            if result.get("error"):
                _disp_err = result["error"][:90]
                print(f"      ✗ Skipping {short} [{strategy}]: {_disp_err}")
            results.append(result)
            if not (url == urls[-1] and strategy == "desktop"):
                time.sleep(delay)

    # ── Aggregate summary (from mobile results) ───────────────
    mobile_ok  = [r for r in results if r.get("strategy") == "mobile"  and not r.get("error") and r.get("performance_score") is not None]
    desktop_ok = [r for r in results if r.get("strategy") == "desktop" and not r.get("error") and r.get("performance_score") is not None]

    def _avg(lst, key):
        vals = [v for v in (r.get(key) for r in lst) if v is not None]
        return round(sum(vals) / len(vals)) if vals else None

    def _worst(lst, key):
        vals = [v for v in (r.get(key) for r in lst) if v is not None]
        return max(vals) if vals else None

    avg_mobile  = _avg(mobile_ok,  "performance_score")
    avg_desktop = _avg(desktop_ok, "performance_score")
    worst_lcp   = _worst(mobile_ok, "lcp_ms")
    worst_cls   = _worst(mobile_ok, "cls")
    worst_tbt   = _worst(mobile_ok, "tbt_ms")
    worst_ttfb  = _worst(mobile_ok, "ttfb_ms")

    # Deduplicated top opportunities across all mobile pages
    opp_map: dict = {}
    for r in mobile_ok:
        for opp in r.get("opportunities", []):
            title = opp["title"]
            opp_map[title] = opp_map.get(title, 0) + opp["savings_ms"]
    top_opps = sorted(opp_map.items(), key=lambda x: x[1], reverse=True)[:5]

    # ── Aggregate CrUX field data across all mobile results ───────────────────
    # field_overall: "FAST" | "AVERAGE" | "SLOW" | None (no CrUX data for this URL)
    field_counts: dict = {"FAST": 0, "AVERAGE": 0, "SLOW": 0}
    pages_with_field = 0
    for r in mobile_ok:
        fo = (r.get("field_overall") or "").upper()
        if fo in field_counts:
            field_counts[fo] += 1
            pages_with_field += 1

    # Dominant field category: the category covering the most pages
    crux_overall = None
    if pages_with_field > 0:
        crux_overall = max(field_counts, key=lambda k: field_counts[k])
        if field_counts[crux_overall] == 0:
            crux_overall = None

    # ── INP (Interaction to Next Paint) — equal ranking signal since March 2026 ──
    # CrUX returns INP as a category string ("FAST"/"SLOW"/"AVERAGE"), not ms values.
    # We aggregate worst-case category across all pages that have field INP data.
    inp_categories = [r.get("field_inp") for r in mobile_ok if r.get("field_inp")]
    _inp_rank = {"FAST": 0, "AVERAGE": 1, "SLOW": 2}
    worst_inp_category = None
    crux_pages_with_inp = len(inp_categories)
    if inp_categories:
        worst_inp_category = max(inp_categories, key=lambda c: _inp_rank.get((c or "").upper(), -1))

    return {
        "results":       results,
        "pages_tested":  urls,
        "summary": {
            "avg_mobile_score":    avg_mobile,
            "avg_desktop_score":   avg_desktop,
            "worst_lcp_ms":        worst_lcp,
            "worst_lcp_status":    _cwv_status(worst_lcp,  LCP_GOOD,  LCP_POOR),
            "worst_cls":           worst_cls,
            "worst_cls_status":    _cwv_status(worst_cls,  CLS_GOOD,  CLS_POOR),
            "worst_tbt_ms":        worst_tbt,
            "worst_tbt_status":    _cwv_status(worst_tbt,  TBT_GOOD,  TBT_POOR),
            "worst_ttfb_ms":       worst_ttfb,
            "worst_ttfb_status":   _cwv_status(worst_ttfb, TTFB_GOOD, TTFB_POOR),
            "top_opportunities":   [{"title": t, "total_savings_ms": s} for t, s in top_opps],
            # CrUX real-user field data aggregates
            "crux_overall":        crux_overall,       # "FAST" | "AVERAGE" | "SLOW" | None
            "crux_field_counts":   field_counts,
            "crux_pages_measured": pages_with_field,
            # INP field data — equal ranking signal as of March 2026
            "worst_inp_category":       worst_inp_category,   # "FAST"|"AVERAGE"|"SLOW"|None
            "crux_pages_with_inp":      crux_pages_with_inp,
        },
    }


# ── Helpers used by report_builder ────────────────────────────────────────────
def cwv_label(status):  return _cwv_label(status)
def cwv_color(status):  return _cwv_color(status)
