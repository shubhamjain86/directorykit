# DirectoryKit — SEO Audit Pipeline
## Command Reference & Tiered Options

---

## One-Time Setup

```bash
cd /Users/Shubham/Desktop/directorykit
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

### Persistent API Keys (add to ~/.zshrc)
```bash
export PSI_API_KEY=REDACTED_PSI_KEY
export GSC_CREDENTIALS=/Users/Shubham/Desktop/directorykit/credentials/gsc_service_account.json
```

---

## Every Session

```bash
cd /Users/Shubham/Desktop/directorykit
source .venv/bin/activate
```

---

## Tier 1 — Basic Audit (no API keys needed)

Crawl → SEO audit → PDF report. Works on any site, no credentials.

```bash
# Full audit — 50 pages, PDF output
python3 scripts/audit_pipeline.py https://client-site.com

# Limit pages (faster, good for quick check)
python3 scripts/audit_pipeline.py https://client-site.com --max-pages 20

# Quick terminal summary only (no PDF, 5 pages, ~60 seconds)
python3 scripts/audit_pipeline.py https://client-site.com --mode quick

# Schema markup only — generates JSON-LD snippets to give dev team
python3 scripts/audit_pipeline.py https://client-site.com --mode schema-only

# Custom output folder (e.g. per-client)
python3 scripts/audit_pipeline.py https://client-site.com --output-dir outputs/acme-corp
```

**Output:** `outputs/reports/SEO_Audit_<domain>_<timestamp>.pdf`

---

## Tier 2 — Standard Audit + PageSpeed (PSI key required)

Everything in Tier 1, plus Core Web Vitals and Lighthouse scores for top pages.

```bash
# PSI on top 5 representative pages (homepage + pricing + blog + listing + detail)
# = 10 API calls (5 pages × mobile + desktop)
python3 scripts/audit_pipeline.py https://client-site.com --psi-key $PSI_API_KEY

# Or if PSI_API_KEY is already exported:
python3 scripts/audit_pipeline.py https://client-site.com

# With page limit
python3 scripts/audit_pipeline.py https://client-site.com --max-pages 30
```

**PSI adds to report:** Page 7 with LCP/CLS/TBT/TTFB gauges, per-page mobile+desktop scores,
Lighthouse opportunities, field data from real Chrome users.

---

## Tier 3 — Full Audit (PSI on all pages)

PSI tested on every indexable page crawled. Use when client wants comprehensive CWV coverage.

```bash
# PSI on ALL indexable crawled pages (skips noindexed + XML files)
python3 scripts/audit_pipeline.py https://client-site.com --psi-all

# Full crawl + PSI all pages
python3 scripts/audit_pipeline.py https://client-site.com --max-pages 50 --psi-all
```

**Quota:** ~50 pages × 2 = 100 API calls. Free tier allows 25,000/day.

---

## Tier 4 — Premium (GSC Integration)

Adds real search performance data: top queries, impressions, CTR, ranking positions,
quick-win opportunities, and poor-CTR queries (title/meta issues).

```bash
# Test GSC connection first
python3 scripts/gsc_connector.py https://client-site.com \
  --sa credentials/gsc_service_account.json

# Full audit with GSC (--gsc flag reads GSC_SERVICE_ACCOUNT_FILE env var)
GSC_SERVICE_ACCOUNT_FILE=credentials/gsc_service_account.json \
python3 scripts/audit_pipeline.py https://client-site.com --max-pages 100 --psi-all --gsc

# OAuth method (for your own sites)
python3 scripts/gsc_connector.py https://yoursite.com \
  --oauth credentials/gsc_oauth_client.json
```

**What GSC adds:** top 20 queries, quick wins (rank 5–20 with high impressions),
poor-CTR queries, branded vs unbranded split, avg position + CTR trends.

---

## Individual Scripts (run steps separately)

```bash
# Step 1: Crawl only — saves crawl JSON
python3 scripts/crawl_site.py https://client-site.com --max-pages 50

# Step 2: Audit only — from existing crawl JSON
python3 scripts/seo_auditor.py outputs/crawl_example_com_20260327.json

# Step 3: PDF only — from existing audit JSON
python3 scripts/report_builder.py outputs/audit_example_com_20260327.json

# Step 4: Schema snippets — from existing crawl JSON
python3 scripts/schema_generator.py outputs/crawl_example_com_20260327.json
```

Useful when re-running the report after fixing an issue without re-crawling.

---

## All Flags Reference

| Flag | Default | Description |
|---|---|---|
| `--mode full` | default | Crawl + audit + PDF |
| `--mode quick` | — | 5 pages, terminal summary only, no PDF |
| `--mode schema-only` | — | Crawl + generate JSON-LD schema snippets |
| `--max-pages N` | 50 | Max pages to crawl |
| `--output-dir PATH` | `outputs/` | Where to save all output files |
| `--psi-key KEY` | env var | Google PSI API key |
| `--psi-all` | false | PSI on all indexable pages (vs top 5) |

---

## Output Files

All saved to `outputs/` (or your `--output-dir`):

| File | Description |
|---|---|
| `crawl_<domain>_<ts>.json` | Raw crawl data — all page signals |
| `audit_<domain>_<ts>.json` | Scored audit with all issues |
| `reports/SEO_Audit_<domain>_<ts>.pdf` | Client-facing PDF report |
| `schema_<domain>_<ts>.md` | Schema-only mode: JSON-LD snippets |

---

## Tiered Pricing Guide

| Tier | What's Included | Suggested Price |
|---|---|---|
| **Basic** | Crawl + audit PDF (50 pages) | ₹8,000–12,000 |
| **Standard** | Basic + PSI top 5 pages (CWV + Lighthouse) | ₹15,000–20,000 |
| **Full** | Standard + PSI all pages | ₹25,000–35,000 |
| **Premium** | Full + GSC integration (real query/ranking data) | ₹40,000–60,000 |
| **Retainer** | Monthly re-audit to track score improvement | ₹10,000–20,000/mo |

---

## GSC Integration — How to Get Access From a Client

Google Search Console uses OAuth 2.0 (not a simple API key).
**Easiest method for an agency: Service Account**

### One-time setup (you do this once):
1. Go to [console.cloud.google.com](https://console.cloud.google.com)
2. **APIs & Services → Library** → Enable "Google Search Console API"
3. **IAM & Admin → Service Accounts → Create Service Account**
   - Name: `seo-audit-bot` (anything)
   - Download the JSON key file → save as `credentials/gsc_service_account.json`
4. Copy the service account email (looks like `seo-audit-bot@project-id.iam.gserviceaccount.com`)

### Per-client setup (client does this in 2 minutes):
Send the client this instruction:
> "Please add `seo-audit-bot@your-project.iam.gserviceaccount.com` as a user in your
> Google Search Console property (Settings → Users and permissions → Add user → Full access).
> This lets us pull your search performance data for the audit."

### What GSC data adds to the audit:
- **Top 100 queries** — what keywords the site ranks for, impressions, CTR, avg position
- **Page-level performance** — which pages get traffic vs which are invisible
- **Index coverage** — pages Google has indexed, excluded, or errored on
- **Manual actions** — any Google penalties applied to the site
- **Core Web Vitals (field data)** — real user CWV from Google's own Chrome data

---

## Notes

- Reports auto-named with timestamp — safe to run multiple times on same site
- PSI calls are rate-limited: with API key ~0.5s/call, without key ~31s/call
- PSI skips noindexed pages and XML sitemaps (they'd give misleading scores)
- Re-run audit from saved crawl JSON after fixing issues to see score change
- crawl4ai (JS rendering) used by default; falls back to requests for static sites
