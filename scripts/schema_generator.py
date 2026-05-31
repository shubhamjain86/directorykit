"""
schema_generator.py — Auto-generate JSON-LD schema for any site.
Input: crawled pages (from crawl_site.py output)
Output: Markdown file with copy-paste schema blocks per page type

Usage: python3 schema_generator.py outputs/crawl_example_com.json
"""
import json
import sys
import os
import argparse
from datetime import datetime
from urllib.parse import urlparse


# Note: FAQPage rich results were restricted to gov/health sites by Google in August 2023.
# Use HowTo for instructional content, Article for editorial content, WebPage as a fallback.
SCHEMA_MAP = {
    "homepage": {
        "types": ["Organization", "WebSite"],
        "rich_result": "Sitelinks Search Box, Knowledge Panel",
    },
    "product": {
        "types": ["Product", "AggregateRating", "Offer"],
        "rich_result": "Price, rating stars, availability in search results",
    },
    "listing": {
        "types": ["ItemList"],
        "rich_result": "List rich results in search",
    },
    "detail": {
        "types": ["LocalBusiness"],
        "rich_result": "Address, hours, ratings in search results",
    },
    "profile": {
        "types": ["LocalBusiness"],
        "rich_result": "Business details, star ratings in search results",
    },
    "blog_post": {
        "types": ["Article"],
        "rich_result": "Article rich results, AI citation signals (datePublished, author, image)",
    },
    "location": {
        "types": ["LocalBusiness"],
        "rich_result": "Map pack appearance, address in search",
    },
    "pricing": {
        "types": ["WebPage"],
        "rich_result": "Page entity understanding; use HowTo if page has step-by-step instructions",
    },
    "about": {
        "types": ["Organization"],
        "rich_result": "Entity recognition, Knowledge Panel",
    },
}


def build_homepage_schema(domain: str, page: dict) -> list:
    return [
        {
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": "{SITE_NAME}",
            "url": f"https://{domain}",
            "logo": {
                "@type": "ImageObject",
                "url": f"https://{domain}/logo.png"
            },
            "description": page.get("meta_desc") or "{SITE_DESCRIPTION}",
            "contactPoint": {
                "@type": "ContactPoint",
                "contactType": "customer support",
                "email": "{CONTACT_EMAIL}"
            },
            "sameAs": [
                "{LINKEDIN_URL}",
                "{TWITTER_URL}"
            ]
        },
        {
            "@context": "https://schema.org",
            "@type": "WebSite",
            "name": "{SITE_NAME}",
            "url": f"https://{domain}",
            "potentialAction": {
                "@type": "SearchAction",
                "target": {
                    "@type": "EntryPoint",
                    "urlTemplate": f"https://{domain}/search?q={{search_term_string}}"
                },
                "query-input": "required name=search_term_string"
            }
        }
    ]


def build_product_schema(domain: str, page: dict) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": page.get("h1_text") or page.get("title") or "{PRODUCT_NAME}",
        "description": page.get("meta_desc") or "{PRODUCT_DESCRIPTION}",
        "url": page.get("url"),
        "image": [f"https://{domain}/images/product-main.jpg"],
        "brand": {
            "@type": "Brand",
            "name": "{BRAND_NAME}"
        },
        "offers": {
            "@type": "Offer",
            "priceCurrency": "{CURRENCY_CODE}",
            "price": "{PRICE}",
            "availability": "https://schema.org/InStock",
            "url": page.get("url"),
            "seller": {
                "@type": "Organization",
                "name": "{SELLER_NAME}"
            }
        },
        "aggregateRating": {
            "@type": "AggregateRating",
            "ratingValue": "{RATING_0_TO_5}",
            "reviewCount": "{TOTAL_REVIEWS}",
            "bestRating": "5",
            "worstRating": "1"
        }
    }


def build_local_business_schema(domain: str, page: dict, schema_type: str = "LocalBusiness") -> dict:
    return {
        "@context": "https://schema.org",
        "@type": schema_type,
        "name": page.get("h1_text") or "{BUSINESS_NAME}",
        "description": page.get("meta_desc") or "{BUSINESS_DESCRIPTION}",
        "url": page.get("url"),
        "image": f"https://{domain}/images/business.jpg",
        "address": {
            "@type": "PostalAddress",
            "streetAddress": "{STREET_ADDRESS}",
            "addressLocality": "{CITY}",
            "addressRegion": "{STATE}",
            "postalCode": "{PINCODE}",
            "addressCountry": "IN"
        },
        "geo": {
            "@type": "GeoCoordinates",
            "latitude": "{LATITUDE}",
            "longitude": "{LONGITUDE}"
        },
        "telephone": "{PHONE_NUMBER}",
        "openingHoursSpecification": [
            {
                "@type": "OpeningHoursSpecification",
                "dayOfWeek": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
                "opens": "09:00",
                "closes": "18:00"
            }
        ],
        "aggregateRating": {
            "@type": "AggregateRating",
            "ratingValue": "{RATING}",
            "reviewCount": "{REVIEW_COUNT}"
        }
    }


def build_item_list_schema(domain: str, page: dict) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": page.get("h1_text") or "{LIST_TITLE}",
        "description": page.get("meta_desc") or "{LIST_DESCRIPTION}",
        "url": page.get("url"),
        "numberOfItems": "{TOTAL_COUNT}",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": 1,
                "url": f"https://{domain}/{{ITEM_SLUG_1}}",
                "name": "{ITEM_NAME_1}"
            },
            {
                "@type": "ListItem",
                "position": 2,
                "url": f"https://{domain}/{{ITEM_SLUG_2}}",
                "name": "{ITEM_NAME_2}"
            }
        ]
    }


def build_faq_schema() -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": "{FAQ_QUESTION_1}",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": "{FAQ_ANSWER_1}"
                }
            },
            {
                "@type": "Question",
                "name": "{FAQ_QUESTION_2}",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": "{FAQ_ANSWER_2}"
                }
            },
            {
                "@type": "Question",
                "name": "{FAQ_QUESTION_3}",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": "{FAQ_ANSWER_3}"
                }
            }
        ]
    }


def build_article_schema(domain: str, page: dict) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": page.get("h1_text") or page.get("title") or "{ARTICLE_TITLE}",
        "description": page.get("meta_desc") or "{ARTICLE_DESCRIPTION}",
        "url": page.get("url"),
        "datePublished": "{DATE_PUBLISHED_ISO}",
        "dateModified": "{DATE_MODIFIED_ISO}",
        "author": {
            "@type": "Person",
            "name": "{AUTHOR_NAME}",
            "url": f"https://{domain}/about"
        },
        "publisher": {
            "@type": "Organization",
            "name": "{SITE_NAME}",
            "logo": {
                "@type": "ImageObject",
                "url": f"https://{domain}/logo.png"
            }
        },
        "image": {
            "@type": "ImageObject",
            "url": "{ARTICLE_IMAGE_URL}",
            "width": 1200,
            "height": 630
        }
    }


def build_breadcrumb_schema(page: dict, domain: str) -> dict:
    """Universal — add to every non-homepage page."""
    path_parts = urlparse(page.get("url","")).path.strip("/").split("/")
    items = [{"@type": "ListItem", "position": 1, "name": "Home", "item": f"https://{domain}"}]
    current = f"https://{domain}"
    for i, part in enumerate(path_parts[:-1], 2):
        current += f"/{part}"
        items.append({"@type": "ListItem", "position": i, "name": part.replace("-", " ").title(),
                      "item": current})
    items.append({"@type": "ListItem", "position": len(path_parts) + 1,
                  "name": path_parts[-1].replace("-", " ").title() if path_parts else "Page"})

    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": items
    }


def build_job_posting_schema(domain: str, page: dict) -> dict:
    """JobPosting schema for job board detail pages."""
    return {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": page.get("h1_text") or page.get("title") or "{JOB_TITLE}",
        "description": page.get("meta_desc") or "{JOB_DESCRIPTION}",
        "url": page.get("url"),
        "datePosted": "{DATE_POSTED}",
        "validThrough": "{EXPIRY_DATE}",
        "employmentType": "{EMPLOYMENT_TYPE}",
        "hiringOrganization": {
            "@type": "Organization",
            "name": "{COMPANY_NAME}",
            "sameAs": f"https://{domain}",
            "logo": f"https://{domain}/logo.png"
        },
        "jobLocation": {
            "@type": "Place",
            "address": {
                "@type": "PostalAddress",
                "addressLocality": "{CITY}",
                "addressRegion": "{STATE}",
                "addressCountry": "{COUNTRY_CODE}"
            }
        },
        "baseSalary": {
            "@type": "MonetaryAmount",
            "currency": "{CURRENCY}",
            "value": {
                "@type": "QuantitativeValue",
                "minValue": "{MIN_SALARY}",
                "maxValue": "{MAX_SALARY}",
                "unitText": "YEAR"
            }
        }
    }


def build_job_listing_schema(domain: str, page: dict) -> dict:
    """ItemList schema for job board listing/search pages."""
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": page.get("h1_text") or "{JOBS_LIST_TITLE}",
        "description": page.get("meta_desc") or "{LIST_DESCRIPTION}",
        "url": page.get("url"),
        "numberOfItems": "{TOTAL_JOB_COUNT}",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": 1,
                "url": f"https://{domain}/jobs/{{JOB_SLUG_1}}",
                "name": "{JOB_TITLE_1}"
            },
            {
                "@type": "ListItem",
                "position": 2,
                "url": f"https://{domain}/jobs/{{JOB_SLUG_2}}",
                "name": "{JOB_TITLE_2}"
            }
        ]
    }


SCHEMA_BUILDERS = {
    "homepage": build_homepage_schema,
    "product":  lambda d, p: build_product_schema(d, p),
    "listing":  lambda d, p: build_item_list_schema(d, p),
    "detail":   lambda d, p: build_local_business_schema(d, p),
    "profile":  lambda d, p: build_local_business_schema(d, p),
    "location": lambda d, p: build_local_business_schema(d, p),
    "blog_post": lambda d, p: build_article_schema(d, p),
    "pricing":  lambda d, p: build_faq_schema(),
    "about":    lambda d, p: {"@context": "https://schema.org", "@type": "Organization",
                               "name": "{SITE_NAME}", "url": f"https://{d}",
                               "description": p.get("meta_desc") or "{DESCRIPTION}"},
}

# Per-site-type overrides: for certain detected site types, some page types
# need completely different schema (e.g. "detail" on a job board = JobPosting,
# not LocalBusiness which would be factually wrong).
# Blog/magazine/news/saas detail pages are content sections, not businesses —
# use Article or WebPage instead of LocalBusiness.
def _build_article_or_webpage(d, p):
    """For non-local-biz detail pages (e.g. /magazine/may-2026/): use Article or WebPage."""
    title = p.get("title", "") or p.get("h1_text", "")
    desc  = p.get("meta_desc", "")
    if p.get("word_count", 0) > 200:
        return {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": title or "{PAGE_TITLE}",
            "description": desc or "{PAGE_DESCRIPTION}",
            "url": p.get("url", f"https://{d}/"),
            "datePublished": "{DATE_PUBLISHED_ISO}",
            "dateModified": "{DATE_MODIFIED_ISO}",
            "author": {"@type": "Person", "name": "{AUTHOR_NAME}"},
            "publisher": {
                "@type": "Organization",
                "name": "{SITE_NAME}",
                "logo": {"@type": "ImageObject", "url": f"https://{d}/logo.png"},
            },
        }
    return {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": title or "{PAGE_TITLE}",
        "description": desc or "{PAGE_DESCRIPTION}",
        "url": p.get("url", f"https://{d}/"),
    }


SITE_TYPE_SCHEMA_OVERRIDES = {
    "directory": {
        "detail":  lambda d, p: build_job_posting_schema(d, p),
        "listing": lambda d, p: build_job_listing_schema(d, p),
        "profile": lambda d, p: build_job_posting_schema(d, p),
    },
    # Blog/magazine/news: detail pages are content, not local businesses
    "blog": {
        "detail": _build_article_or_webpage,
        "profile": _build_article_or_webpage,
    },
    "magazine": {
        "detail": _build_article_or_webpage,
        "profile": _build_article_or_webpage,
    },
    "news": {
        "detail": _build_article_or_webpage,
        "profile": _build_article_or_webpage,
    },
    "saas": {
        "detail": lambda d, p: {"@context": "https://schema.org", "@type": "WebPage",
                                 "name": p.get("title",""), "url": p.get("url","")},
        "profile": lambda d, p: {"@context": "https://schema.org", "@type": "WebPage",
                                  "name": p.get("title",""), "url": p.get("url","")},
    },
}

# Keywords that identify a job board regardless of detected site_type
JOB_BOARD_SIGNALS = ["job", "jobs", "career", "careers", "stellenangebote",
                     "emploi", "vacature", "lavoro", "trabajo"]


def _is_job_board(domain: str, pages: list) -> bool:
    """Heuristic: is this site a job board?"""
    d = domain.lower()
    if any(s in d for s in JOB_BOARD_SIGNALS):
        return True
    titles = " ".join((p.get("title", "") + " " + p.get("h1_text", "")).lower()
                      for p in pages[:20] if not p.get("crawl_failed"))
    job_hits = sum(1 for s in ["job", "career", "hiring", "vacancy", "position", "apply now"]
                   if s in titles)
    return job_hits >= 3


def _get_schema_builder(ptype: str, site_type: str, domain: str, pages: list):
    """Return the right schema builder for this page type + site type combination."""
    # Job boards always use JobPosting for detail pages regardless of site_type label
    if _is_job_board(domain, pages):
        overrides = SITE_TYPE_SCHEMA_OVERRIDES.get("directory", {})
    else:
        overrides = SITE_TYPE_SCHEMA_OVERRIDES.get(site_type, {})
    return overrides.get(ptype) or SCHEMA_BUILDERS.get(ptype)


def _detect_existing_schema_types(pages: list) -> set:
    """
    Scan crawled page schema_types fields (if available) to find
    schema already implemented on the site.
    """
    existing = set()
    for p in pages:
        for stype in p.get("schema_types", []):
            existing.add(stype)
    return existing


def get_placeholder_notes(schema_json: dict) -> list:
    """Find all {PLACEHOLDER} values that need to be replaced."""
    import re
    schema_str = json.dumps(schema_json)
    placeholders = re.findall(r'\{([A-Z_]+)\}', schema_str)
    return list(set(placeholders))


def generate_schema_snippets(pages: list, domain: str, site_type: str) -> str:
    """Generate schema markdown for all detected page types."""
    live = [p for p in pages if not p.get("crawl_failed")]
    page_types = list(set(p.get("page_type") for p in live))
    existing_schema_types = _detect_existing_schema_types(live)
    is_job = _is_job_board(domain, live)

    sections = []
    sections.append(f"""# Schema Markup — {domain}

**Generated:** {datetime.now().strftime('%B %d, %Y')}  
**Site type:** {site_type}  
**Pages crawled:** {len(live)}

## How to Use This File

1. For each page type in your site, find the matching section below
2. Replace all `{{PLACEHOLDER}}` values with real data
3. Add the JSON-LD block inside `<head>` as `<script type="application/ld+json">`
4. Add BreadcrumbList to every non-homepage page (template at bottom)
5. Validate at: https://search.google.com/test/rich-results

> **Important:** Replace ALL `{{PLACEHOLDER}}` values before deploying.
> Deploying with placeholders will fail Google's rich result validation.

---
""")

    # Always include homepage schema
    if "homepage" in page_types or True:
        hp = next((p for p in live if p.get("page_type") == "homepage"), live[0] if live else {})
        schemas = build_homepage_schema(domain, hp)
        smap = SCHEMA_MAP.get("homepage", {})

        sections.append(f"""## Homepage Schema

**Rich results unlocked:** {smap.get('rich_result', 'Site recognition')}  
**Pages this applies to:** Homepage (`/` or `/index.html`)  

Add both blocks to your homepage `<head>`:

### Block 1: Organization

```json
{json.dumps(schemas[0], indent=2)}
```

### Block 2: WebSite (enables Search Box in Google)

```json
{json.dumps(schemas[1], indent=2)}
```

**Placeholders to fill:**
{chr(10).join(f'- `{{{p}}}` — replace with actual value' for p in get_placeholder_notes(schemas[0]) + get_placeholder_notes(schemas[1]))}

---
""")

    # Generate for each detected page type
    for ptype in page_types:
        if ptype in ["homepage", "legal", "technical", "contact"]:
            continue

        builder = _get_schema_builder(ptype, site_type, domain, live)
        if not builder:
            continue

        sample = next((p for p in live if p.get("page_type") == ptype), None)
        if not sample:
            continue

        count = sum(1 for p in live if p.get("page_type") == ptype)

        # Determine schema type label and rich result description
        if is_job and ptype in ("detail", "profile"):
            schema_types_label = "JobPosting"
            rich_result = "Salary, location, employment type in search results"
        elif is_job and ptype == "listing":
            schema_types_label = "ItemList (Job Listings)"
            rich_result = "Job listing rich results"
        else:
            smap = SCHEMA_MAP.get(ptype, {"rich_result": "Rich results", "types": []})
            schema_types_label = ", ".join(smap.get("types", [ptype]))
            rich_result = smap.get("rich_result", "Rich results")

        try:
            schema = builder(domain, sample)
        except Exception:
            continue

        # Check if this schema type is already implemented
        schema_at_type = schema.get("@type", "")
        already_done = schema_at_type in existing_schema_types
        status_note = (
            f"\n> ✅ **Already implemented** — `{schema_at_type}` schema detected on this site. "
            f"Verify it matches the template below and covers all required fields.\n"
            if already_done else ""
        )

        # FAQPage rich results were restricted to gov/health sites by Google (August 2023).
        # Only include for healthcare/government site types; show a note for all others.
        include_faq = (site_type in ("healthcare", "government", "legal")
                       and ptype in ["listing", "detail", "profile", "location", "blog_post", "pricing"]
                       and not is_job)

        sections.append(f"""## {ptype.replace('_',' ').title()} Pages ({count} found)

**Schema type:** `{schema_types_label}`
**Rich results unlocked:** {rich_result}
**Pages this applies to:** All {ptype.replace('_',' ')} pages
**Example page:** `{sample.get('url', '')}`
{status_note}
### Schema Block

```json
{json.dumps(schema, indent=2)}
```

**Placeholders to fill:**
{chr(10).join(f'- `{{{p}}}` — replace with actual value' for p in get_placeholder_notes(schema)) or '- (All fields populated from crawled data — verify accuracy)'}

{f"""### FAQPage Schema (add alongside above)

Add this separately if the page has a FAQ section:

```json
{json.dumps(build_faq_schema(), indent=2)}
```

Populate with real questions. Pull from Google Search Console "People Also Ask" queries for this page type.
""" if include_faq else (f"""### Note: FAQPage Not Recommended for This Site Type

Google restricted FAQPage rich results to government and health sites in August 2023.
Adding FAQPage schema to general commercial sites will be parsed but will **not** generate
FAQ accordions in search results. Use these alternatives instead:

- **HowTo** — if the page has step-by-step instructions (e.g. "How to set up X")
- **QAPage** — for single-question answer pages
- Focus on `Article` + `datePublished`/`dateModified` + `author` for content pages (AI citation signals)

""" if ptype in ["listing", "detail", "profile", "location", "blog_post", "pricing"] and not is_job else "")}
---
""")

    # Universal: BreadcrumbList
    sample_detail = next((p for p in live if p.get("page_type") not in ["homepage","legal","technical"]), None)
    if sample_detail:
        bc = build_breadcrumb_schema(sample_detail, domain)
        sections.append(f"""## BreadcrumbList (Add to Every Non-Homepage Page)

**Rich results unlocked:** Breadcrumb navigation in search results  
**Pages this applies to:** ALL pages except homepage  

This schema is the same pattern for every page — just update position/name/item for each level.

```json
{json.dumps(bc, indent=2)}
```

Adjust `name` and `item` values per page. The `position` numbers must be sequential starting from 1.

---
""")

    sections.append(f"""## Implementation Checklist

- [ ] Replace all `{{PLACEHOLDER}}` values with real data
- [ ] Add schema to homepage (Organization + WebSite)
- [ ] Add schema to each page type listed above
- [ ] Add BreadcrumbList to all non-homepage pages
- [ ] Validate each block: https://search.google.com/test/rich-results
- [ ] Submit sitemap to Google Search Console after deployment
- [ ] Check Rich Results report in GSC 2-4 weeks after deployment

## Validation Commands (Run After Implementation)

```bash
# Check JSON-LD is valid in your HTML files
python3 -c "
import re, json, glob
for path in glob.glob('**/*.html', recursive=True):
    html = open(path).read()
    for i, block in enumerate(re.findall(r'<script type=.application/ld\\+json.>(.*?)</script>', html, re.DOTALL)):
        try:
            json.loads(block)
            print(f'OK: {{path}} block {{i+1}}')
        except Exception as e:
            print(f'FAIL: {{path}} block {{i+1}}: {{e}}')
"
```

*Generated by SEO Audit Pipeline — {domain} — {datetime.now().strftime('%B %d, %Y')}*
""")

    return "\n".join(sections)


def main():
    parser = argparse.ArgumentParser(description="Generate schema snippets from crawl data")
    parser.add_argument("crawl_json", help="Path to crawl JSON from crawl_site.py")
    parser.add_argument("--output", help="Output path for schema markdown")
    args = parser.parse_args()

    with open(args.crawl_json) as f:
        crawl_data = json.load(f)

    fingerprint = crawl_data.get("fingerprint", {})
    pages = crawl_data.get("pages", [])
    domain = fingerprint.get("domain", "unknown")
    site_type = fingerprint.get("detected_type", "general")

    print(f"[schema] Generating schema for {domain}...")
    md = generate_schema_snippets(pages, domain, site_type)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = args.output or f"outputs/schema_{domain.replace('.','_')}_{ts}.md"
    os.makedirs(os.path.dirname(out_path) if os.path.dirname(out_path) else ".", exist_ok=True)

    with open(out_path, "w") as f:
        f.write(md)

    print(f"[schema] Done — {out_path}")
    return out_path


if __name__ == "__main__":
    main()
