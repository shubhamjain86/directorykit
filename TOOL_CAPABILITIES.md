# DirectoryKit — SEO Audit Platform: Technical Capabilities

## What This Is

A fully custom, Python-based SEO audit platform built from scratch. It takes any live URL and produces a multi-format, enterprise-grade SEO audit with zero dependency on third-party SaaS tools. Built for consulting use — designed to justify ₹15–25K per report.

---

## Pipeline Architecture

```
URL input
  → crawl4ai (Playwright/Chromium, JS-rendered) + requests fallback
  → Google PageSpeed Insights API v5 (Lighthouse + CrUX field data)
  → Google Search Console API (OAuth 2.0, pure requests)
  → SEO Auditor (scoring engine, 100+ signal checks)
  → Report Builder (WeasyPrint PDF, Jinja2 HTML template)
  → Schema Generator (JSON-LD per page type)
  → AI-Ready Markdown Export
  → FastAPI web UI (SSE live streaming)
```

---

## Core Modules

### `crawl_site.py` (22KB)
- Full JS-rendered crawl via **crawl4ai + Playwright/Chromium** with requests fallback
- Extracts per-page: title, H1 count, meta description, canonical URL, OG tags, schema types, word count, internal/external link counts, viewport, charset, HTTPS, noindex, hreflang, image alt coverage, page type classification
- **Page type classifier**: homepage, product, listing, detail, blog_post, profile, location, pricing, about, legal, contact, technical — CMS-aware (Shopify, WordPress, Next.js)
- **Sitemap discovery**: parses robots.txt + 4 common sitemap paths
- **`assess_crawl_health()`**: detects bot-blocked crawls via 5 signals (failure rate, identical titles, bot-protection HTML signatures, indexable page count, seed/result ratio). Flags status as `healthy / degraded / blocked`.
- **`fingerprint_site()`**: detects site type (ecommerce, directory, SaaS, blog, job board, etc.), CMS, YMYL classification

### `seo_auditor.py` (45KB)
Full scoring engine across 5 categories (max 100pts):

| Category | Max | Key checks |
|---|---|---|
| Technical | 30 | HTTPS, canonical, mixed content, noindex leaks, hreflang consistency, robots.txt, sitemap, viewport, charset, pagination |
| Meta | 25 | Title length/uniqueness, meta descriptions, OG tags, duplicate detection (pagination-aware) |
| Content | 25 | H1 presence, word count, thin content, image alt text (decorative-filtered), schema coverage |
| Schema | 20 | JSON-LD presence by page type, rich result opportunities |
| Performance | 20 | **CrUX field data floor + Lighthouse lab score** — real users FAST = min 16/20, AVERAGE = min 8/20 (never penalises a fast site because Lighthouse throttles aggressively) |

**GSC issue thresholds** (evidence-based, not noise):
- Avg position flag: requires ≥1,000 impressions
- CTR per query flag: requires ≥20 impressions per query
- Traffic flag: requires ≥100 impressions (new sites excluded)

### `pagespeed.py` (14KB)
- Calls Google PSI API v5 — Lighthouse (lab) + CrUX (real users) per URL
- Smart page selection: skips noindexed pages, query-string URLs, non-representative duplicates
- Deduplicates by page type for `--psi-all`: tests representative samples per type, not 150 identical job listings
- Aggregates CrUX `field_overall` across pages → `crux_overall` (FAST/AVERAGE/SLOW) used to floor performance score
- Connect/read timeout tuple `(10, 60)` — prevents SYN_SENT network hangs
- Retry on timeout, skip and continue on persistent failure

### `gsc_connector.py` (11KB)
- Full Google Search Console OAuth 2.0 integration — pure `requests`, no httplib2
- Token caching via pickle, auto-refresh before expiry
- Fetches: clicks, impressions, avg position, CTR per query (90-day window)
- Identifies `poor_ctr_queries`: ranking queries with statistically meaningful impression counts where CTR is below position-adjusted benchmark
- 90s timeout on analytics POST (GSC API is legitimately slow)

### `schema_generator.py` (21KB)
- Generates copy-paste-ready JSON-LD blocks per detected page type
- **Site-type-aware**: job boards get `JobPosting` schema (not `LocalBusiness`), detected via domain + page title heuristics
- Detects existing schema implementations on crawled pages → marks as ✅ Already Implemented rather than re-suggesting
- Covers: Organization, WebSite, Product, JobPosting, ItemList, Article, FAQPage, BreadcrumbList, LocalBusiness
- Outputs full implementation checklist + validation commands

### `report_builder.py` (65KB)
- WeasyPrint PDF generation from Jinja2 HTML template
- **Crawl health banner**: blocked/degraded crawls get prominent amber/red warning on page 2 with exact failure reason
- Sections: Executive Summary → Technical → Meta → Content → Schema → Performance (CrUX comparison table) → GSC Search Console → 30-Day Fix Roadmap
- Issue rendering: priority badge (🔴 CRITICAL / 🟠 HIGH / 🟡 MEDIUM / ⚪ LOW), affected URL list, specific fix text, impact estimate
- Score bars, grade circle, quick-win highlights

### `md_reporter.py` (22KB)
- **AI-Ready Export**: structured Markdown optimised for pasting directly into Claude/ChatGPT/Cursor
- ~7–10KB per audit — far more information-dense than a PDF for AI consumption
- 10 sections: score summary table, numbered issues with priority emojis + code blocks, CWV table, GSC data, schema coverage, page inventory, technical signals
- Includes "How to use with AI" guidance block

### `audit_pipeline.py` (17KB)
- Orchestrates full pipeline: crawl → PSI → GSC → audit → PDF → schema → AI markdown
- 6 tiers: Quick Pitch (45s), Starter, Standard, Deep Dive, Premium (200 pages, all PSI, GSC, schema, AI export), Custom
- `--psi-pages 0/1/5/20/-1` granular PSI control
- Streams all output to stdout (flush=True) for SSE

### `app.py` — FastAPI Web UI
- SSE live log streaming during audit (real-time progress in browser)
- Tier selector UI with 6 cards
- Historical audit table with per-file download buttons: PDF / AI Report / Schema / JSON
- `/download/{job_id}/{file_type}` unified endpoint
- `assess_crawl_health` result surfaced in job metadata

---

## Output Formats Per Tier

| Tier | PDF | AI Markdown | Schema JSON-LD | Raw Audit JSON |
|---|---|---|---|---|
| Quick Pitch | ✓ teaser | — | — | — |
| Starter | ✓ full | — | — | ✓ |
| Standard | ✓ full | — | — | ✓ |
| Deep Dive | ✓ full | ✓ | — | ✓ |
| Premium | ✓ full | ✓ | ✓ | ✓ |
| Custom | configurable | configurable | configurable | ✓ |

---

## What Makes This Technically Exceptional

1. **CrUX-aware scoring** — the only audit tool that uses real-user field data as a floor for performance scoring. Lighthouse throttling routinely gives CDN-heavy sites 10–20/100 when real users experience sub-2s loads. This tool corrects that.

2. **Crawl blocker detection** — actively detects bot protection (Cloudflare, DataDome, Akamai) via 5 independent signals and labels the report "LIMITED DATA" rather than confidently presenting partial results.

3. **Evidence-based GSC thresholds** — refuses to flag queries with <20 impressions as "low CTR issues." A 3-impression query is noise, not a finding.

4. **Site-type-aware schema** — detects job boards, ecommerce, SaaS, directories and generates the correct schema type. Won't suggest LocalBusiness (address/phone/hours) for a job board.

5. **AI-Ready Export** — the `.md` output is structured specifically for LLM consumption: numbered issues, code blocks, priority emojis, no filler. A developer can paste it into Claude and say "fix issue #1 for a Next.js site" and get working code.

6. **Zero SaaS dependency** — runs entirely on free/owned APIs (PSI = free 25K/day, GSC = OAuth to client's own account). No Screaming Frog, no Ahrefs, no SEMrush. Marginal cost per audit: ~₹0.

7. **False positive discipline** — paginated pages excluded from duplicate title detection, multiple H1 downgraded to informational (Google confirmed not a ranking factor), noindexed app pages excluded from PSI scoring.

---

## Tech Stack

- Python 3.14, FastAPI, uvicorn (async, SSE)
- crawl4ai + Playwright/Chromium (JS rendering)
- BeautifulSoup4 (HTML parsing)
- WeasyPrint + Jinja2 (PDF generation)
- Google PSI API v5, Google Search Console API (OAuth2)
- requests (all external HTTP, explicit connect+read timeouts)
- Standard library only for everything else (no heavy ML deps)
