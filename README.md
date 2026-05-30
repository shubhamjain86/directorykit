# DirectoryKit — AI-Powered SEO Audit Platform

A full-stack SEO audit platform that crawls any live website and produces scored, prioritised, client-ready reports. Built for agency use — no SaaS subscriptions required.

**Live demo:** _(deploy link goes here)_

---

## What It Does

Enter any URL → get a complete SEO audit in minutes:

- **Technical SEO** — HTTPS, canonicals, noindex, sitemap, robots, hreflang, crawl health
- **On-Page** — titles, meta descriptions, H1s, OG tags, duplicate detection
- **Content** — word count, thin content, image alt coverage, heading structure  
- **Schema** — JSON-LD detection + auto-generated snippets per page type
- **Performance** — Google PageSpeed Insights (Lighthouse + CrUX real-user data)
- **GSC Integration** — clicks, impressions, CTR, position data (self-hosted only)
- **AI-Ready Export** — structured Markdown optimised for Claude/ChatGPT implementation

### Output formats
| Tier | PDF | AI Markdown | Schema JSON-LD | Raw JSON |
|------|-----|-------------|----------------|----------|
| Quick Pitch | ✓ | — | — | — |
| Starter | ✓ | — | — | ✓ |
| Standard | ✓ | — | — | ✓ |
| Deep Dive | ✓ | ✓ | — | ✓ |
| Premium | ✓ | ✓ | ✓ | ✓ |

---

## Local Setup

```bash
git clone https://github.com/YOUR_USERNAME/directorykit.git
cd directorykit

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

# Optional: set your free Google PSI API key (25K calls/day)
export PSI_API_KEY=your_key_here

uvicorn app:app --host 0.0.0.0 --port 8000 --reload
# Open http://localhost:8000
```

---

## Deploy to Railway (recommended)

[![Deploy on Railway](https://railway.app/button.svg)](https://railway.app/new/template)

1. Fork this repo
2. Create a new Railway project → Deploy from GitHub repo
3. Set environment variables in Railway dashboard:

| Variable | Required | Description |
|---|---|---|
| `PSI_API_KEY` | Recommended | Google PageSpeed Insights API key (free, 25K/day) |
| `DEMO_PASSWORD` | Recommended | Password for HTTP Basic Auth (leave empty for open) |
| `DEMO_USER` | Optional | Username for Basic Auth (default: `demo`) |
| `ENABLE_GSC` | Optional | Set to `1` to enable GSC OAuth (self-hosted only) |
| `RATE_LIMIT_PER_HOUR` | Optional | Max audits per IP per hour (default: 3) |

4. Deploy — Railway auto-detects the Dockerfile

---

## Architecture

```
FastAPI (SSE streaming) 
  → audit_pipeline.py subprocess
    → crawl_site.py (crawl4ai + Playwright)
    → pagespeed.py (Google PSI API v5)
    → gsc_connector.py (Google Search Console OAuth)
    → seo_auditor.py (scoring engine, 100+ signals)
    → report_builder.py (WeasyPrint PDF)
    → schema_generator.py (JSON-LD per page type)
    → md_reporter.py (AI-ready Markdown)
```

**Tech stack:** Python 3.11, FastAPI, crawl4ai, Playwright, BeautifulSoup4, WeasyPrint, Jinja2, Google APIs

---

## Scoring

| Category | Max | Key signals |
|---|---|---|
| Technical | 30 | HTTPS, canonicals, crawlability, indexation |
| Meta | 25 | Titles, descriptions, OG tags |
| Content | 25 | H1s, word count, alt text, structure |
| Schema | 20 | JSON-LD presence, rich result opportunities |
| Performance | 20 | CrUX field data floor + Lighthouse lab score |

**CrUX-aware scoring:** Real-user field data takes priority over Lighthouse lab scores. A CDN-heavy site with FAST real-user experience will never score 0/20 just because Lighthouse's throttled test environment is pessimistic.

---

## GSC Integration (self-hosted)

Google Search Console requires OAuth — the site owner must authenticate once.

```bash
# One-time OAuth setup (opens browser)
python3 scripts/gsc_connector.py

# Then run with GSC enabled
ENABLE_GSC=1 uvicorn app:app --port 8000
```

---

## License

MIT
