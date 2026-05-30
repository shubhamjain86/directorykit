#!/usr/bin/env python3
"""
audit_pipeline.py — Single-command full SEO audit pipeline.
URL in → PDF out. No repo. No credentials. Any site.

Usage:
  python3 audit_pipeline.py https://example.com
  python3 audit_pipeline.py https://example.com --mode quick
  python3 audit_pipeline.py https://example.com --schema-only
  python3 audit_pipeline.py https://example.com --max-pages 30

This is the only script you need to run. It orchestrates all others.
"""
import sys
import os
import json
import argparse
import subprocess
from datetime import datetime
from urllib.parse import urlparse

# Add scripts dir to path
sys.path.insert(0, os.path.dirname(__file__))

from crawl_site import main as crawl_main, crawl_with_requests, extract_page_signals, fingerprint_site
from seo_auditor import run_audit
from report_builder import build_report
from md_reporter import build_md_report

# PSI import (optional — only if pagespeed module exists)
try:
    from pagespeed import run_psi_audit
    PSI_AVAILABLE = True
except ImportError:
    PSI_AVAILABLE = False


def _resolve_gsc_connector(gsc_property: str = None):
    """
    Build and return a (GSCConnector, site_url) tuple.

    Auth priority:
      1. GSC_SERVICE_ACCOUNT_FILE env var
      2. GSC_OAUTH_CLIENT_FILE env var
      3. credentials/gsc_token.pkl cache exists  → OAuth with cached token
      4. credentials/client_secret_*.json glob   → OAuth with that client file
    """
    import glob as _glob
    from gsc_connector import GSCConnector

    scripts_dir = os.path.dirname(__file__)
    project_dir = os.path.dirname(scripts_dir)
    creds_dir   = os.path.join(project_dir, "credentials")

    sa_file = os.environ.get("GSC_SERVICE_ACCOUNT_FILE")
    cs_file = os.environ.get("GSC_OAUTH_CLIENT_FILE")

    if sa_file:
        connector = GSCConnector(service_account_file=sa_file)
    elif cs_file:
        connector = GSCConnector(client_secrets_file=cs_file)
    else:
        token_cache = os.path.join(creds_dir, "gsc_token.pkl")
        if os.path.exists(token_cache):
            connector = GSCConnector(token_cache=token_cache)
        else:
            # Glob for OAuth client secret file
            matches = _glob.glob(os.path.join(creds_dir, "client_secret_*.json"))
            if matches:
                connector = GSCConnector(
                    client_secrets_file=matches[0],
                    token_cache=token_cache,
                )
            else:
                raise FileNotFoundError(
                    "No GSC credentials found. Provide GSC_SERVICE_ACCOUNT_FILE or "
                    "GSC_OAUTH_CLIENT_FILE env var, or place credentials in credentials/."
                )

    return connector, gsc_property


def run_pipeline(
    url: str,
    mode: str = "full",         # "full" | "quick" | "schema-only" | "quick-pitch"
    max_pages: int = 50,
    output_dir: str = "outputs",
    psi_key: str = None,
    psi_pages: int = None,      # 0=none, 1=homepage, 5=top5, 20=top20; None=use psi_all
    psi_all: bool = False,
    gsc: bool = False,
    gsc_property: str = None,
    quick_pitch: bool = False,
    generate_md: bool = False,
    generate_schema: bool = False,   # generate schema snippets alongside a full audit
):
    domain = urlparse(url).netloc.replace("www.", "")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(f"{output_dir}/reports", exist_ok=True)

    print(f"\n{'━'*55}")
    print(f"  SEO AUDIT PIPELINE")
    print(f"  Target: {url}")
    print(f"  Mode: {mode.upper()}")
    print(f"{'━'*55}\n")

    # ── STEP 1: CRAWL ──────────────────────────────────────────
    print("[1/3] Crawling site...")

    crawl_pages = 5 if mode == "quick" else max_pages
    print(f"      Target: up to {crawl_pages} pages", flush=True)

    try:
        import asyncio
        try:
            from crawl4ai import AsyncWebCrawler
            from crawl_site import crawl_with_crawl4ai, fingerprint_site as fp
            print("      Using crawl4ai (JS rendering enabled)", flush=True)
            pages = asyncio.run(crawl_with_crawl4ai(url, crawl_pages))
        except ImportError:
            print("      crawl4ai not found — using requests fallback")
            pages = crawl_with_requests(url, crawl_pages)
    except Exception as e:
        print(f"      Crawl error: {e}")
        print("      Trying requests fallback...")
        pages = crawl_with_requests(url, crawl_pages)

    # Also try to check sitemap and robots
    # Import sitemap discovery helper to find robots.txt-declared sitemaps
    try:
        from crawl_site import _discover_sitemaps
        discovered_sitemap_urls = _discover_sitemaps(domain)
    except Exception:
        discovered_sitemap_urls = [f"https://{domain}/sitemap.xml"]

    # Resolve paths to check: discovered sitemaps + robots.txt
    sitemap_and_robots_urls = discovered_sitemap_urls + [f"https://{domain}/robots.txt"]
    for check_url in sitemap_and_robots_urls:
        path = "/" + check_url.split(domain, 1)[-1].lstrip("/")
        if not any(path in p.get("url","") for p in pages):
            try:
                import requests as _req
                r = _req.get(check_url, timeout=10, headers={"User-Agent": "SEOAuditBot/1.0"})
                if r.status_code == 200:
                    pages.append({
                        "url": check_url,
                        "page_type": "technical",
                        "crawl_failed": False,
                        "title": "",
                        "has_schema": False,
                        "word_count": 0,
                        "h1_count": 0,
                        "canonical": "",
                        "is_https": check_url.startswith("https"),
                        "has_viewport": False,
                        "is_noindex": False,
                        "meta_desc": "",
                        "title_len": 0,
                        "meta_desc_len": 0,
                        "schema_types": [],
                        "schema_valid": True,
                        "has_og": False,
                        "og_tags": {},
                        "twitter_tags": {},
                        "robots_meta": "",
                        "h1_text": "",
                        "h2_count": 0,
                        "images_total": 0,
                        "images_missing_alt": 0,
                        "internal_link_count": 0,
                        "external_link_count": 0,
                        "has_privacy_link": False,
                        "has_terms_link": False,
                        "canonical_matches_url": False,
                        "has_charset": False,
                    })
            except Exception:
                pass

    fingerprint = fingerprint_site(pages, domain)

    # ── CRAWL HEALTH ASSESSMENT ─────────────────────────────────
    from crawl_site import assess_crawl_health
    crawl_health = assess_crawl_health(pages, crawl_pages)
    if crawl_health["status"] == "blocked":
        print(f"      ⚠ CRAWL BLOCKED — {crawl_health['warnings'][0]}", flush=True)
    elif crawl_health["status"] == "degraded":
        print(f"      ⚠ CRAWL DEGRADED — {crawl_health['warnings'][0]}", flush=True)
    else:
        print(f"      ✓ Crawl healthy — {crawl_health['pages_indexable']} indexable pages", flush=True)

    crawl_data = {"fingerprint": fingerprint, "pages": pages, "crawl_health": crawl_health}

    # ── STEP 1b: PAGE SPEED (optional) ─────────────────────────
    effective_key = psi_key or os.environ.get("PSI_API_KEY", "")
    run_psi = PSI_AVAILABLE and effective_key and mode not in ("schema-only",)
    # Determine PSI page count
    # psi_pages=0 → skip; psi_pages=1/5/20 → top-N; psi_pages=-1 or psi_all → all
    effective_psi_pages = psi_pages  # may be None
    if quick_pitch:
        effective_psi_pages = 1   # homepage only for quick pitch
    if run_psi:
        if psi_all or effective_psi_pages == -1:
            print("[1b/3] Running PageSpeed Insights (all pages)...")
            psi_data = run_psi_audit(pages, api_key=effective_key, all_pages=True)
        elif effective_psi_pages == 0:
            print("[1b/3] PageSpeed Insights: skipped (psi_pages=0)")
            psi_data = None
        else:
            n = effective_psi_pages if effective_psi_pages else 5
            print(f"[1b/3] Running PageSpeed Insights (top {n} pages)...")
            psi_data = run_psi_audit(pages, api_key=effective_key, all_pages=False, max_representative=n)
        if psi_data:
            crawl_data["psi_data"] = psi_data
            s = psi_data.get("summary", {})
            mob = s.get("avg_mobile_score", "N/A")
            desk = s.get("avg_desktop_score", "N/A")
            print(f"      ✓ Mobile: {mob}/100  Desktop: {desk}/100 | {len(psi_data.get('pages_tested', []))} pages tested")
    elif PSI_AVAILABLE and not effective_key and mode not in ("schema-only",):
        print("[1b/3] PageSpeed Insights: skipped (set PSI_API_KEY env var or pass --psi-key)")

    # ── STEP 2.5: GSC DATA (optional) ──────────────────────────
    if gsc and mode != "schema-only":
        print("[2.5/3] Fetching GSC data...")
        try:
            # Auto-detect property URL if not provided
            effective_property = gsc_property
            if not effective_property:
                effective_property = f"sc-domain:{domain}"

            connector, _ = _resolve_gsc_connector(effective_property)
            gsc_data = connector.fetch_all(effective_property)
            crawl_data["gsc_data"] = gsc_data

            if gsc_data.get("error"):
                print(f"      ⚠ GSC warning: {gsc_data['error']}")
            else:
                print(
                    f"      ✓ GSC: {gsc_data['total_clicks']:,} clicks, "
                    f"{gsc_data['total_impressions']:,} impressions, "
                    f"avg pos {gsc_data['avg_position']} over {gsc_data['date_range_days']} days"
                )
        except Exception as e:
            print(f"      ✗ GSC fetch failed: {e}")
            crawl_data["gsc_data"] = {"error": str(e)}

    crawl_path = f"{output_dir}/crawl_{domain.replace('.','_')}_{ts}.json"
    with open(crawl_path, "w") as f:
        json.dump(crawl_data, f, indent=2)

    live = sum(1 for p in pages if not p.get("crawl_failed"))
    print(f"      ✓ {live} pages crawled | Site type: {fingerprint['detected_type']} | "
          f"YMYL: {fingerprint['is_ymyl']}")

    if mode == "schema-only":
        # ── SCHEMA ONLY MODE ──────────────────────────────────────
        print("[2/3] Generating schema markup...")
        from schema_generator import generate_schema_snippets
        schema_md = generate_schema_snippets(pages, domain, fingerprint["detected_type"])
        schema_path = f"{output_dir}/schema_{domain.replace('.','_')}_{ts}.md"
        with open(schema_path, "w") as f:
            f.write(schema_md)
        print(f"      ✓ Schema snippets saved: {schema_path}")
        print(f"\n{'━'*55}")
        print(f"  DONE — Schema file: {schema_path}")
        print(f"{'━'*55}\n")
        return {"schema_path": schema_path}

    # ── STEP 2: AUDIT ──────────────────────────────────────────
    print("[2/3] Running SEO audit...")
    audit_data = run_audit(crawl_data)
    audit_path = f"{output_dir}/audit_{domain.replace('.','_')}_{ts}.json"
    with open(audit_path, "w") as f:
        json.dump(audit_data, f, indent=2)

    s = audit_data["scores"]
    ic = audit_data["issue_summary"]
    print(f"      ✓ Score: {s['total']}/100 (Grade {s['grade']}) | "
          f"{ic.get('critical',0)} critical, {ic.get('high',0)} high issues")

    if mode == "quick":
        # Quick mode: print summary only, no PDF
        print(f"\n{'━'*55}")
        print(f"  QUICK AUDIT SUMMARY: {domain}")
        print(f"  Score: {s['total']}/100  Grade: {s['grade']}")
        print(f"  Tech: {s['technical']}/30  Meta: {s['meta']}/25  "
              f"Content: {s['content']}/25  Schema: {s['schema']}/20")
        print(f"\n  TOP 3 ISSUES:")
        for fix in audit_data["top_10_fixes"][:3]:
            print(f"  {fix['rank']}. [{fix['priority'].upper()}] {fix['issue']}")
        print(f"{'━'*55}\n")
        return {"audit_path": audit_path, "scores": s}

    # ── STEP 3: PDF REPORT ────────────────────────────────────
    print("[3/3] Building PDF report...")
    report_path = f"{output_dir}/reports/SEO_Audit_{domain.replace('.','_')}_{ts}.pdf"
    result_path = build_report(audit_data, report_path)
    print(f"      ✓ Report ready: {result_path}")

    # ── STEP 3b: AI MARKDOWN REPORT (optional) ────────────────
    md_path = None
    if generate_md:
        md_path = f"{output_dir}/report_{domain.replace('.','_')}_{ts}.md"
        build_md_report(audit_data, md_path)
        print(f"      ✓ AI Report: {md_path}")

    # ── STEP 3c: SCHEMA SNIPPETS (optional — premium / custom) ─
    schema_path = None
    if generate_schema:
        print("[3c/3] Generating schema snippets...")
        from schema_generator import generate_schema_snippets
        schema_md = generate_schema_snippets(pages, domain, fingerprint["detected_type"])
        schema_path = f"{output_dir}/schema_{domain.replace('.','_')}_{ts}.md"
        with open(schema_path, "w") as f:
            f.write(schema_md)
        print(f"      ✓ Schema snippets saved: {schema_path}")

    print(f"\n{'━'*55}")
    print(f"  AUDIT COMPLETE: {domain}")
    print(f"  Score: {s['total']}/100  Grade: {s['grade']}")
    print(f"  Critical: {ic.get('critical',0)}  High: {ic.get('high',0)}  "
          f"Medium: {ic.get('medium',0)}")
    print(f"\n  Files:")
    print(f"  • Crawl data:  {crawl_path}")
    print(f"  • Audit JSON:  {audit_path}")
    print(f"  • PDF Report:  {result_path}")
    if md_path:
        print(f"  • AI Report:   {md_path}")
    if schema_path:
        print(f"  • Schema:      {schema_path}")
    print(f"{'━'*55}\n")

    result = {
        "domain": domain,
        "scores": s,
        "issue_summary": ic,
        "crawl_path": crawl_path,
        "audit_path": audit_path,
        "report_path": result_path,
    }
    if md_path:
        result["md_path"] = md_path
    if schema_path:
        result["schema_path"] = schema_path
    return result


def main():
    parser = argparse.ArgumentParser(
        description="SEO Audit Pipeline — URL in, PDF out",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 audit_pipeline.py https://example.com
  python3 audit_pipeline.py https://example.com --mode quick
  python3 audit_pipeline.py https://example.com --mode schema-only
  python3 audit_pipeline.py https://example.com --max-pages 30
        """
    )
    parser.add_argument("url", help="URL to audit (e.g. https://example.com)")
    parser.add_argument("--mode", choices=["full", "quick", "schema-only"], default="full",
                        help="full=PDF report, quick=terminal summary, schema-only=schema snippets")
    parser.add_argument("--max-pages", type=int, default=50,
                        help="Max pages to crawl (default: 50)")
    parser.add_argument("--output-dir", default="outputs",
                        help="Output directory (default: outputs/)")
    parser.add_argument("--psi-key", default=None,
                        help="Google PageSpeed Insights API key (or set PSI_API_KEY env var)")
    parser.add_argument("--psi-pages", type=int, default=None,
                        help="Number of pages to test with PSI: 0=none, 1=homepage, 5=top5, 20=top20, -1=all")
    parser.add_argument("--psi-all", action="store_true",
                        help="Run PSI on ALL crawled pages (equivalent to --psi-pages -1)")
    parser.add_argument("--quick-pitch", action="store_true", default=False,
                        help="Generate a 2-page teaser report instead of full audit (lead magnet mode)")
    parser.add_argument("--gsc", action="store_true", default=False,
                        help="Fetch Google Search Console data (requires OAuth or service account credentials)")
    parser.add_argument("--gsc-property", default=None,
                        help="GSC property URL, e.g. sc-domain:example.com or https://example.com/. "
                             "If omitted, auto-detected from site URL as sc-domain:{domain}. "
                             "Also honours GSC_OAUTH_CLIENT_FILE and GSC_SERVICE_ACCOUNT_FILE env vars.")
    parser.add_argument("--md", action="store_true", default=False,
                        help="Generate AI-ready Markdown report alongside PDF "
                             "(included in Deep Dive, Premium, Custom tiers)")
    parser.add_argument("--schema", action="store_true", default=False,
                        help="Generate JSON-LD schema snippets alongside the full audit PDF "
                             "(included in Premium tier)")
    args = parser.parse_args()

    result = run_pipeline(
        url=args.url,
        mode=args.mode,
        max_pages=args.max_pages,
        output_dir=args.output_dir,
        psi_key=args.psi_key,
        psi_pages=args.psi_pages,
        psi_all=args.psi_all,
        gsc=args.gsc,
        gsc_property=args.gsc_property,
        quick_pitch=args.quick_pitch,
        generate_md=args.md,
        generate_schema=args.schema,
    )

    return result


if __name__ == "__main__":
    main()
