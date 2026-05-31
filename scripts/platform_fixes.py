"""
platform_fixes.py — CMS-specific fix recipes for common SEO issues.

Maps (issue_key, cms) → {fixable, difficulty, steps, workaround, limitation_note}.
Consumed by seo_auditor.py to enrich Issue objects.
Rendered as "Fix in [CMS]" blocks in PDF and Markdown reports.

Difficulty levels:
  easy   — UI click, no code, < 2 min
  medium — a plugin/app install or a single config change
  hard   — code edit, file edit, or complex workflow
  blocked — platform limitation; can't be fixed without migration
"""
from __future__ import annotations

from typing import Optional


# ── Recipe type ────────────────────────────────────────────────────────────────

class PlatformFix:
    def __init__(
        self,
        fixable: bool,
        difficulty: str,     # easy | medium | hard | blocked
        steps: list[str],
        workaround: str = "",
        limitation_note: str = "",
        score_impact_note: str = "",
    ):
        self.fixable = fixable
        self.difficulty = difficulty
        self.steps = steps
        self.workaround = workaround
        self.limitation_note = limitation_note
        self.score_impact_note = score_impact_note

    def to_dict(self) -> dict:
        return {
            "fixable": self.fixable,
            "difficulty": self.difficulty,
            "steps": self.steps,
            "workaround": self.workaround,
            "limitation_note": self.limitation_note,
            "score_impact_note": self.score_impact_note,
        }


# ── Recipe registry ─────────────────────────────────────────────────────────────
# Keys: (issue_key, cms_lower)
# cms_lower is the lowercase platform name from platform_detector.py

_RECIPES: dict[tuple[str, str], PlatformFix] = {}


def _r(issue_key: str, cms: str, fix: PlatformFix):
    _RECIPES[(issue_key, cms.lower())] = fix


# ─────────────────────────────────────────────────────────────────
# META DESCRIPTION
# ─────────────────────────────────────────────────────────────────

_r("missing_meta_description", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Install Yoast SEO or Rank Math (free) if not already installed.",
        "Go to the page/post in wp-admin → scroll to the Yoast/Rank Math SEO block.",
        "Click 'Edit snippet' → fill in the Meta description field (140–160 chars).",
        "Click 'Update' to save.",
    ],
))

_r("missing_meta_description", "shopify", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Shopify Admin → Online Store → Pages (or Products/Collections) → select the page.",
        "Scroll to 'Search engine listing preview' → click 'Edit website SEO'.",
        "Fill in the Description field (140–160 chars, include primary keyword).",
        "Click 'Save'.",
    ],
))

_r("missing_meta_description", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open the page in Squarespace editor → click the gear icon (Page Settings).",
        "Go to the 'SEO' tab.",
        "Fill in 'SEO Description' (140–160 chars).",
        "Click 'Save'.",
    ],
))

_r("missing_meta_description", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open the page in Wix Editor → click the page name in Pages menu → SEO (Google).",
        "Or: Wix Dashboard → SEO → SEO Settings → select the page.",
        "Fill in 'Meta Description' (140–160 chars).",
        "Click 'Save & Publish'.",
    ],
))

_r("missing_meta_description", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open page in Webflow Designer → click the page settings icon (top-left).",
        "Go to 'SEO Settings' tab.",
        "Fill in 'Meta Description' (140–160 chars).",
        "Publish the site.",
    ],
))

_r("missing_meta_description", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open the page in Framer → right-click the page name → 'Page Settings'.",
        "Fill in 'Meta Description' under SEO.",
        "Publish.",
    ],
))

_r("missing_meta_description", "ghost", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open the post/page in Ghost editor.",
        "Click the gear icon (Post settings) on the right sidebar.",
        "Scroll to 'Meta description' → fill in (140–160 chars).",
        "Update the post.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# TITLE TAG
# ─────────────────────────────────────────────────────────────────

_r("missing_title", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Install Yoast SEO or Rank Math if not installed.",
        "Edit the page/post → Yoast/Rank Math SEO block → 'Edit snippet'.",
        "Fill in the SEO Title field (50–70 chars).",
        "Click 'Update'.",
    ],
))

_r("missing_title", "shopify", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Shopify Admin → select the page/product → 'Edit website SEO'.",
        "Fill in 'Page title' (50–70 chars).",
        "Click 'Save'.",
    ],
))

_r("missing_title", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Page Settings → SEO tab → fill in 'SEO Title' (50–70 chars).",
    ],
))

_r("missing_title", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Wix Editor → page SEO settings → fill in 'Title Tag' (50–70 chars).",
    ],
))

# ─────────────────────────────────────────────────────────────────
# SCHEMA / STRUCTURED DATA
# ─────────────────────────────────────────────────────────────────

_r("missing_schema_homepage", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Install Yoast SEO Premium or Schema Pro (paid) for full Organization schema.",
        "Yoast → SEO → Search Appearance → General → fill in Organization Name, Logo.",
        "Or: add JSON-LD manually via Appearance → Theme Editor → header.php (inside <head>).",
        "Validate at https://search.google.com/test/rich-results",
    ],
    workaround="Free: add schema via a <script> block in Appearance → Widgets → Header area.",
))

_r("missing_schema_homepage", "shopify", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Install the 'JSON-LD for SEO' app from the Shopify App Store (paid) for automatic schema.",
        "Or: Shopify Admin → Online Store → Themes → Edit Code.",
        "Open theme.liquid → add the JSON-LD <script> block just before </head>.",
        "Paste the Organization + WebSite schema from your DirectoryKit schema report.",
        "Click 'Save'.",
    ],
))

_r("missing_schema_homepage", "squarespace", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Go to Settings → Advanced → Code Injection → Header.",
        "Paste the JSON-LD <script> block from your schema report.",
        "Click 'Save'.",
    ],
    workaround="Code injection is available on Business plan and above.",
    limitation_note="Squarespace does not support per-page code injection on Basic plans.",
))

_r("missing_schema_homepage", "wix", PlatformFix(
    fixable=False, difficulty="blocked",
    steps=[],
    limitation_note=(
        "Wix blocks custom JSON-LD schema injection on most pages. "
        "Wix adds its own schema automatically, but it does not include Organization.sameAs "
        "or other AI-citation signals."
    ),
    workaround=(
        "On Wix Business/eCommerce: use the Wix SEO app's structured data settings. "
        "For full schema control, evaluate migrating to Webflow or Shopify."
    ),
    score_impact_note="Platform limitation — estimated −2 to −4 score impact.",
))

_r("missing_schema_homepage", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open page settings (gear icon) → 'Custom Code' tab → 'Head Code'.",
        "Paste the JSON-LD <script> block from your schema report.",
        "Publish.",
    ],
))

_r("missing_schema_homepage", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Site Settings → General → 'Custom Code' → 'Start of <head>'.",
        "Paste the JSON-LD <script> block from your schema report.",
        "Publish.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# AI BOT ACCESS (robots.txt)
# ─────────────────────────────────────────────────────────────────

_r("ai_search_bot_blocked", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Install Yoast SEO → SEO → Tools → File Editor → robots.txt.",
        "Remove or edit any 'Disallow: /' rules for OAI-SearchBot, PerplexityBot, Claude-SearchBot.",
        "Or: edit /robots.txt directly via FTP/File Manager in cPanel.",
        "Verify at https://www.robotstxt.org/robotstxt.html",
    ],
))

_r("ai_search_bot_blocked", "shopify", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Shopify Admin → Online Store → Themes → Edit Code.",
        "Find or create templates/robots.liquid",
        "Remove the Disallow lines for AI search bots.",
        "Shopify auto-generates robots.txt — you override it via this template.",
        "Test: https://your-store.myshopify.com/robots.txt",
    ],
    limitation_note="Shopify requires a custom robots.liquid template to override the default.",
))

_r("ai_search_bot_blocked", "squarespace", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Settings → SEO → Crawlers (on Business plan and above).",
        "Enable access for all crawlers, or use the 'robots.txt' option if available.",
    ],
    limitation_note="Squarespace's robots.txt is partially managed — check Settings → SEO for crawler controls.",
))

_r("ai_search_bot_blocked", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Project Settings → SEO → Robots.txt.",
        "Remove any Disallow rules for OAI-SearchBot, PerplexityBot, Claude-SearchBot.",
        "Publish.",
    ],
))

_r("ai_search_bot_blocked", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Site Settings → General → SEO → Robots.txt.",
        "Remove Disallow rules for AI search bots.",
        "Publish.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# INDEXNOW
# ─────────────────────────────────────────────────────────────────

_r("missing_indexnow", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Install the 'Microsoft Bing Webmaster Tools' plugin (free) — enables IndexNow automatically.",
        "Or: Yoast SEO Premium → Features → IndexNow toggle → Enable.",
        "Or: Rank Math → General Settings → IndexNow → Enable.",
        "Verify: go to Bing Webmaster Tools → IndexNow tab to confirm submissions are logged.",
    ],
))

_r("missing_indexnow", "shopify", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Shopify natively supports IndexNow — it may already be enabled.",
        "Verify: Settings → Search Engine Indexing (in some plans) or check via Bing Webmaster Tools.",
        "If not auto-enabled: install the 'Bing Shopping' or Bing Webmaster Tools channel.",
    ],
    limitation_note="Shopify Plus and newer standard plans include IndexNow natively.",
))

_r("missing_indexnow", "webflow", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Generate an IndexNow key at https://www.bing.com/indexnow",
        "Upload the key file ({key}.txt) to your Webflow project via Assets.",
        "Add <meta name='indexnow' content='{key}'> via custom code in site settings.",
        "Submit pages via the IndexNow API: POST https://api.indexnow.org/IndexNow",
    ],
))

# ─────────────────────────────────────────────────────────────────
# HREFLANG
# ─────────────────────────────────────────────────────────────────

_r("hreflang_partial", "wordpress", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Install WPML (paid) or Polylang (free) for full multilingual + hreflang support.",
        "WPML automatically adds hreflang tags to all translated pages.",
        "Verify: SEO → Tools → Bulk Editor or check page source for <link rel='alternate' hreflang='...'>.",
    ],
))

_r("hreflang_partial", "shopify", PlatformFix(
    fixable=True, difficulty="hard",
    steps=[
        "Use Shopify Markets (built-in) for multi-language stores — it handles hreflang automatically.",
        "For custom implementations: edit theme.liquid to add hreflang in <head> conditionally.",
        "Or: use the Weglot or Langify apps for managed multilingual + hreflang.",
    ],
))

_r("hreflang_partial", "squarespace", PlatformFix(
    fixable=False, difficulty="blocked",
    steps=[],
    limitation_note="Squarespace does not support hreflang tags natively. The platform has no built-in multilingual system.",
    workaround="Use Weglot (paid plugin) which injects hreflang via JS — partial solution.",
    score_impact_note="Platform limitation — hreflang cannot be fully implemented on Squarespace without a third-party service.",
))

_r("hreflang_partial", "wix", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Wix Multilingual app (in App Market) adds hreflang automatically for translated sites.",
        "Enable Wix Multilingual → add language variants → hreflang is auto-generated.",
    ],
    limitation_note="Requires Wix Business plan or above for the Multilingual app.",
))

# ─────────────────────────────────────────────────────────────────
# PAGE SPEED / LCP
# ─────────────────────────────────────────────────────────────────

_r("poor_lcp", "wordpress", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Install WP Rocket or LiteSpeed Cache (paid/free) for page caching + image optimization.",
        "Enable lazy loading for all images except the hero/above-fold image.",
        "Add <link rel='preload'> for the LCP image in <head> (ask developer or use WP Rocket's 'Preload LCP image' setting).",
        "Compress images to WebP using Smush or ShortPixel.",
        "Enable CDN (Cloudflare free plan or WP Rocket CDN).",
    ],
))

_r("poor_lcp", "shopify", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Switch to a performance-optimized theme (Dawn, Sense, or similar Shopify 2.0 themes).",
        "Compress product/hero images to WebP (Shopify auto-converts, but reduce original file size).",
        "Enable Shopify's built-in CDN (on by default) — verify via Network tab in DevTools.",
        "Remove heavy third-party apps that inject JavaScript (review Apps → Manage Apps).",
        "For LCP image: add fetchpriority='high' to the hero img tag in theme.liquid.",
    ],
    limitation_note="Shopify's shared hosting limits server-side caching options.",
))

_r("poor_lcp", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Compress all images before uploading — Squarespace doesn't auto-optimize on upload.",
        "Use .webp format images where possible.",
        "Remove heavy custom fonts or reduce font variants.",
        "Remove/disable any third-party scripts in Settings → Advanced → Code Injection.",
    ],
    limitation_note="Squarespace's hosting infrastructure limits advanced caching and CDN control. Consider switching if LCP is a critical business metric.",
    score_impact_note="Platform has moderate LCP optimization ceiling — some LCP improvement is possible but full control requires custom hosting.",
))

_r("poor_lcp", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Compress images before uploading (Wix doesn't optimize original uploads).",
        "Use Wix Image Optimizer in the Media Manager.",
        "Remove unused Wix apps that add JavaScript.",
        "In Wix Editor: defer loading of elements below the fold.",
    ],
    limitation_note="Wix has limited LCP optimization controls — infrastructure is fully managed.",
    score_impact_note="Wix's platform architecture makes LCP optimization difficult. Sites requiring <2.0s LCP typically need migration.",
))

_r("poor_lcp", "webflow", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Assets panel → compress images and convert to WebP before uploading.",
        "For the hero/LCP image: add loading='eager' and fetchpriority='high' in the image settings.",
        "Enable Webflow's CDN (on by default via Fastly).",
        "Remove unused interactions/animations on the initial viewport.",
        "Site Settings → Performance → enable 'Minify CSS/JS'.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# MISSING H1
# ─────────────────────────────────────────────────────────────────

_r("missing_h1", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Edit the page/post in WordPress editor.",
        "The page title (at the top of the editor) should render as an <h1> tag — verify this is filled in.",
        "If using a page builder (Elementor, Divi): ensure the first heading block is set to H1.",
        "Check: right-click → Inspect on the page → search for <h1> in the DOM.",
    ],
))

_r("missing_h1", "shopify", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Product/collection/page title is the H1 — ensure it's filled in.",
        "If customizing theme: Themes → Edit Code → find the template file and verify {{ page.title }} renders as <h1>.",
    ],
))

_r("missing_h1", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open page in Designer → add a Heading element → set Tag to H1.",
        "Each page should have exactly one H1 element at the top of the main content.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# HTTPS
# ─────────────────────────────────────────────────────────────────

_r("http_not_https", "wordpress", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Install a free SSL certificate via Let's Encrypt (through your hosting control panel).",
        "In WordPress: Settings → General → change WordPress Address and Site Address to https://.",
        "Install 'Really Simple SSL' plugin to handle 301 redirects automatically.",
        "In Cloudflare (if used): SSL/TLS → Always Use HTTPS → enable.",
    ],
))

_r("http_not_https", "shopify", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Shopify handles SSL automatically for all stores — no action needed.",
        "If using a custom domain: Shopify Admin → Domains → ensure 'Redirect all traffic to this domain' is enabled.",
        "Shopify auto-provisions SSL and forces HTTPS.",
    ],
))

_r("http_not_https", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Squarespace provides free SSL on all plans automatically.",
        "Settings → Domains → enable 'SSL'.",
        "If already on HTTPS and some pages load HTTP assets: Settings → Advanced → check for mixed content.",
    ],
))

_r("http_not_https", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Wix provides free SSL on all sites.",
        "Wix Dashboard → Settings → Domain → check SSL is enabled.",
        "If seeing mixed content: Wix Editor → check for externally linked HTTP resources.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# OPEN GRAPH
# ─────────────────────────────────────────────────────────────────

_r("missing_og_tags", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Yoast SEO → SEO → Social → fill in default OG image, title, description.",
        "Per-page: Yoast block → Social tab → override OG image and description.",
        "Rank Math: Appearance → Rank Math block → Social tab.",
    ],
))

_r("missing_og_tags", "shopify", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Most Shopify themes include OG tags automatically from product/page metadata.",
        "Check theme.liquid for <meta property='og:...' > tags.",
        "If missing: edit theme.liquid to add standard OG tags using product.featured_image and product.title.",
    ],
))

_r("missing_og_tags", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Page Settings → Social Image → upload a 1200x630px image.",
        "Squarespace auto-generates og:title and og:description from page title/content.",
        "Verify with the Facebook Sharing Debugger: https://developers.facebook.com/tools/debug/",
    ],
))

_r("missing_og_tags", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Wix Dashboard → SEO → Social Share → set a default OG image (1200x630px) and description.",
        "Per-page: open the page → Settings → Social Share → override image and description.",
        "Publish the site after saving.",
    ],
))

_r("missing_og_tags", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Page Settings (top-left gear icon) → Open Graph → fill in OG Title, Description, and Image.",
        "Upload a 1200x630px image for the OG Image field.",
        "For CMS collections: bind OG fields to CMS fields in the Collection page template.",
        "Publish after saving.",
    ],
))

_r("missing_og_tags", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Right-click the page in the layers panel → Page Settings → Social tab.",
        "Fill in Social Title, Social Description, and upload a Social Image (1200x630px).",
        "Publish the site.",
    ],
))

_r("missing_og_tags", "ghost", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Post/Page editor → Settings (gear icon) → Twitter card and Facebook card sections.",
        "Upload a custom social image (1200x630px) and set title/description per post.",
        "Global defaults: Ghost Admin → Settings → General → Facebook and Twitter card settings.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# TITLE TAG — fill gaps (Webflow, Framer, Ghost)
# ─────────────────────────────────────────────────────────────────

_r("missing_title", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open page in Webflow Designer → click the Settings gear (top-left) → SEO Settings.",
        "Fill in 'Title Tag' (50–60 chars).",
        "For CMS pages: bind the Title field to a CMS field in the Collection page template.",
        "Publish the site.",
    ],
))

_r("missing_title", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Right-click the page → Page Settings → SEO tab.",
        "Fill in 'Title' (50–60 chars).",
        "Publish the site.",
    ],
))

_r("missing_title", "ghost", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Post/Page editor → Settings (gear icon) → Meta data section.",
        "Fill in 'Meta title' (50–60 chars).",
        "If blank, Ghost uses the post title as the page title — ensure the post title is descriptive.",
        "Update the post/page.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# H1 — fill gaps (Squarespace, Wix, Framer, Ghost)
# ─────────────────────────────────────────────────────────────────

_r("missing_h1", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open the page in the Squarespace editor.",
        "Click 'Edit' on the main content area → add a Text block.",
        "Set the text style to 'Heading 1' from the format dropdown.",
        "Type the primary keyword phrase as your H1 text.",
        "Save and publish.",
    ],
))

_r("missing_h1", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open the page in Wix Editor.",
        "Add a Text element (+ → Text → Heading).",
        "Select the text → Text Settings → set style to 'Heading 1'.",
        "Position it as the first visible heading on the page.",
        "Save and Publish.",
    ],
))

_r("missing_h1", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Open the page in Framer Designer.",
        "Add a Text layer → in the right panel set 'Tag' to 'h1'.",
        "Enter the primary keyword phrase as the heading text.",
        "Publish the site.",
    ],
))

_r("missing_h1", "ghost", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "In the Ghost editor, the post/page title automatically renders as an <h1> on the frontend.",
        "Ensure your post title is set and is descriptive — do not leave it as 'Untitled'.",
        "If your theme overrides the H1 rendering, edit the post.hbs template to include {{title}} in an <h1> tag.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# CANONICAL TAGS
# ─────────────────────────────────────────────────────────────────

_r("missing_canonical", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Yoast SEO and Rank Math both auto-add canonical tags to every page — verify the plugin is active.",
        "To set a custom canonical: Edit the page → Yoast block → Advanced tab → Canonical URL.",
        "If not using an SEO plugin: add to your theme's <head>: <link rel='canonical' href='<?php echo get_permalink(); ?>'>",
    ],
))

_r("missing_canonical", "shopify", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Shopify themes include canonical tags automatically — check your theme.liquid for: <link rel='canonical' href='{{ canonical_url }}'>",
        "If missing: Themes → Edit Code → theme.liquid → add the canonical tag inside <head>.",
        "For collection/product pages Shopify sets the canonical to the primary URL automatically.",
    ],
))

_r("missing_canonical", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Squarespace automatically adds canonical tags to all pages — no action required in normal operation.",
        "If pages are missing canonicals, check Settings → Advanced → Code Injection for any conflicting <head> code.",
        "Remove any custom canonical tags in Code Injection that may be overriding or duplicating.",
    ],
))

_r("missing_canonical", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Wix automatically adds canonical tags to published pages.",
        "If a page shows no canonical, go to Wix Dashboard → SEO → SEO Settings → select the page → check Canonical URL.",
        "You can set a custom canonical: SEO Settings → Canonical URL → enter the preferred URL.",
        "Ensure the page is published (draft pages don't get canonicals).",
    ],
))

_r("missing_canonical", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Webflow adds canonical tags automatically on publish.",
        "To set a custom canonical: Page Settings → SEO Settings → Canonical URL field.",
        "For CMS collection pages: bind the Canonical URL to a CMS field if you need per-item overrides.",
        "Publish the site after making changes.",
    ],
))

_r("missing_canonical", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Framer adds canonical tags automatically on publish.",
        "To override: Page Settings → SEO → Canonical URL field.",
        "Publish the site.",
    ],
))

_r("missing_canonical", "ghost", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Ghost adds canonical tags automatically via the {{ghost_head}} helper.",
        "Verify your theme's default.hbs template contains {{ghost_head}} inside the <head> tag.",
        "If using a custom canonical: Post/Page settings → Code injection → add a <link rel='canonical'> tag.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# SITEMAP
# ─────────────────────────────────────────────────────────────────

_r("missing_sitemap", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Install Yoast SEO, Rank Math, or All-in-One SEO (free) if not installed.",
        "The plugin auto-generates a sitemap at https://{domain}/sitemap.xml (or /sitemap_index.xml).",
        "Submit to Google Search Console: Search Console → Sitemaps → enter your sitemap URL → Submit.",
    ],
))

_r("missing_sitemap", "shopify", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Shopify auto-generates a sitemap at https://{domain}/sitemap.xml — no setup required.",
        "Verify by visiting https://{domain}/sitemap.xml in a browser.",
        "Submit to Google Search Console: Sitemaps → enter /sitemap.xml → Submit.",
        "If the sitemap isn't found, check your robots.txt isn't blocking /sitemap.xml.",
    ],
))

_r("missing_sitemap", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Squarespace auto-generates a sitemap at https://{domain}/sitemap.xml — no setup required.",
        "Verify it exists by visiting https://{domain}/sitemap.xml.",
        "Submit to Google Search Console: Sitemaps → enter /sitemap.xml → Submit.",
    ],
))

_r("missing_sitemap", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Wix auto-generates a sitemap — accessible at https://{domain}/sitemap.xml.",
        "Dashboard → SEO Wiz → check sitemap submission status.",
        "Submit to Google Search Console: Sitemaps → enter /sitemap.xml → Submit.",
    ],
))

_r("missing_sitemap", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Project Settings → SEO → enable 'Auto-generate sitemap'.",
        "Publish the site — sitemap will appear at https://{domain}/sitemap.xml.",
        "Submit to Google Search Console.",
    ],
))

_r("missing_sitemap", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Framer auto-generates a sitemap on publish — no setup required.",
        "Site Settings → SEO → verify 'Sitemap' is enabled.",
        "Submit https://{domain}/sitemap.xml to Google Search Console.",
    ],
))

_r("missing_sitemap", "ghost", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Ghost auto-generates a sitemap at https://{domain}/sitemap.xml — no setup required.",
        "Verify by visiting https://{domain}/sitemap.xml.",
        "Submit to Google Search Console.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# ROBOTS.TXT — missing
# ─────────────────────────────────────────────────────────────────

_r("missing_robots_txt", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Yoast SEO: go to Yoast → Tools → File Editor → edit the virtual robots.txt.",
        "Add: User-agent: * / Allow: / / Sitemap: https://{domain}/sitemap.xml",
        "Alternatively create a physical robots.txt file at your site root via FTP or cPanel File Manager.",
    ],
))

_r("missing_robots_txt", "shopify", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Shopify generates robots.txt automatically — it should always be present.",
        "To customise: Themes → Edit Code → add robots.txt.liquid file (requires Shopify 2.0 theme).",
        "Add the file with content: {{ 'true' | robots_txt }} to use Shopify's default rules.",
        "If the file is missing entirely, contact Shopify Support — it may indicate a domain misconfiguration.",
    ],
))

_r("missing_robots_txt", "squarespace", PlatformFix(
    fixable=False, difficulty="blocked",
    steps=[],
    limitation_note=(
        "Squarespace manages robots.txt automatically and does not allow direct file creation or editing "
        "on Personal/Business plans. Business+ plan: Settings → Marketing → SEO → Crawler Access. "
        "You cannot create a custom robots.txt file from scratch on Squarespace."
    ),
    workaround="Use meta robots tags on individual pages instead of robots.txt directives.",
))

_r("missing_robots_txt", "wix", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Wix Dashboard → Marketing & SEO → SEO → Advanced SEO → robots.txt.",
        "Edit the robots.txt content in the provided editor.",
        "This feature is available on all paid plans. Free Wix sites use a default robots.txt.",
    ],
    limitation_note="robots.txt editing is not available on the Wix free plan.",
))

_r("missing_robots_txt", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Project Settings → SEO → Robots.txt → paste your robots.txt content.",
        "Minimum content: User-agent: * / Allow: / / Sitemap: https://{domain}/sitemap.xml",
        "Publish the site.",
    ],
))

_r("missing_robots_txt", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Site Settings → SEO → Robots.txt → paste your robots.txt rules.",
        "Publish the site.",
    ],
))

_r("missing_robots_txt", "ghost", PlatformFix(
    fixable=True, difficulty="hard",
    steps=[
        "Ghost(Pro) managed hosting: robots.txt is managed by Ghost — contact support to request changes.",
        "Self-hosted Ghost: create robots.txt at your site's public root directory (e.g. /var/www/ghost/content/public/).",
        "Minimum content: User-agent: * / Allow: / / Sitemap: https://{domain}/sitemap.xml",
    ],
    limitation_note="Ghost(Pro) hosted plans do not allow direct robots.txt editing.",
))

# ─────────────────────────────────────────────────────────────────
# ROBOTS.TXT BLOCKING ALL CRAWLERS — critical
# ─────────────────────────────────────────────────────────────────

_r("robots_blocks_all", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "If using Yoast SEO: Yoast → Tools → File Editor → find 'Disallow: /' under User-agent: * → remove it.",
        "Replace with: User-agent: * / Allow: /",
        "If no SEO plugin: edit /robots.txt directly via FTP or cPanel File Manager.",
        "ALSO check: Settings → Reading → confirm 'Discourage search engines from indexing' is NOT ticked.",
        "After fixing, use Google Search Console → URL Inspection to request re-indexing of key pages.",
    ],
))

_r("robots_blocks_all", "shopify", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Themes → Edit Code → templates/robots.txt.liquid (if it exists).",
        "Find 'Disallow: /' under User-agent: * and remove or replace with 'Allow: /'.",
        "If robots.txt.liquid doesn't exist, Shopify's default allows all crawlers — the block may be in a custom file.",
        "Save and verify by visiting https://{domain}/robots.txt.",
    ],
))

_r("robots_blocks_all", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "This usually means the site is in 'Private' or 'Coming Soon' mode, not a robots.txt file issue.",
        "Settings → Website → Site Availability → switch from 'Private' to 'Public'.",
        "On Business+ plan: Settings → Marketing → SEO → Crawler Access → ensure crawlers are allowed.",
        "Verify by visiting https://{domain}/robots.txt after publishing.",
    ],
    limitation_note="Squarespace does not expose direct robots.txt editing. 'Disallow: /' is set when the site is in Private or Coming Soon mode.",
))

_r("robots_blocks_all", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Check if the site is in 'Coming Soon' mode — Dashboard → Settings → Coming Soon → disable it.",
        "Dashboard → Marketing & SEO → SEO → Advanced SEO → robots.txt → remove 'Disallow: /'.",
        "Ensure 'Allow search engines to index the site' is ON in Dashboard → SEO → Settings.",
        "Publish the site and verify at https://{domain}/robots.txt.",
    ],
    limitation_note="Wix sets Disallow: / automatically when the site is in Coming Soon or Password Protected mode.",
))

_r("robots_blocks_all", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Project Settings → SEO → Robots.txt → find 'Disallow: /' and remove it.",
        "Replace with: User-agent: * / Allow: /",
        "Publish the site.",
        "Verify at https://{domain}/robots.txt.",
    ],
))

_r("robots_blocks_all", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Site Settings → SEO → Robots.txt → find 'Disallow: /' and delete it.",
        "Ensure at minimum: User-agent: * / Allow: /",
        "Publish and verify at https://{domain}/robots.txt.",
    ],
))

_r("robots_blocks_all", "ghost", PlatformFix(
    fixable=True, difficulty="hard",
    steps=[
        "Self-hosted: edit robots.txt at your site's public root — remove 'Disallow: /'.",
        "Ghost(Pro): contact Ghost support — they control robots.txt on managed hosting.",
        "After fixing, submit the homepage to Google Search Console → URL Inspection → Request Indexing.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# PRIVACY POLICY
# ─────────────────────────────────────────────────────────────────

_r("missing_privacy_policy", "wordpress", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Settings → Privacy → click 'Generate a Privacy Policy page' to use WordPress's built-in template.",
        "Review and customise the generated policy (add your specific data collection details).",
        "Appearance → Customizer → Menus → add the Privacy Policy page to your Footer menu.",
        "Alternatively: Pages → Add New → title 'Privacy Policy' → publish.",
    ],
))

_r("missing_privacy_policy", "shopify", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Shopify Admin → Settings → Legal → Privacy Policy → click 'Create from template'.",
        "Review and edit the generated policy — add your specific app and data details.",
        "Shopify automatically links the Privacy Policy in the checkout footer.",
        "Optionally add a link in your main footer: Online Store → Navigation → Footer menu.",
    ],
))

_r("missing_privacy_policy", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Pages panel → click + → Blank Page → name it 'Privacy Policy'.",
        "Add your policy content (use a free generator like Termly or iubenda if needed).",
        "Add to Footer navigation: Pages → Footer Navigation → drag the Privacy Policy page in.",
    ],
))

_r("missing_privacy_policy", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Wix Dashboard → Settings → Legal Pages → Privacy Policy → Generate or write your policy.",
        "Wix has a built-in Privacy Policy generator — use it as a starting point.",
        "The page is auto-linked in the Wix footer.",
        "Alternatively: Add Page from the Pages panel → name it Privacy Policy → publish.",
    ],
))

_r("missing_privacy_policy", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Designer → Pages panel → click + → Add Page → name it 'Privacy Policy'.",
        "Add a Rich Text block with your policy content.",
        "Add a link to the page in your global Footer component.",
        "Publish the site.",
    ],
))

_r("missing_privacy_policy", "framer", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Add a new Page → name it 'Privacy Policy'.",
        "Add a Text component with your policy content.",
        "Link to it from your site Footer component.",
        "Publish the site.",
    ],
))

_r("missing_privacy_policy", "ghost", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Ghost Admin → Pages → + New Page → title 'Privacy Policy'.",
        "Add your policy content.",
        "Ghost Admin → Settings → Navigation → add a Footer nav item linking to /privacy-policy/.",
        "Publish the page.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# IMAGES MISSING ALT TEXT
# ─────────────────────────────────────────────────────────────────

_r("images_missing_alt", "wordpress", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Media Library → select each image → fill in the 'Alternative Text' field → Update.",
        "For bulk fixes: install 'SEO Optimized Images' or 'Bulk Auto Generate Alt Text' plugin.",
        "In the block editor: click an image block → right panel → Image settings → Alt text field.",
        "Decorative images (spacers, backgrounds): use an empty alt attribute: alt='' (not missing).",
    ],
))

_r("images_missing_alt", "shopify", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Products → select a product → click on each product image → 'Edit alt text' → save.",
        "For pages: Online Store → Pages → edit the page → click an image → 'Edit image' → alt text.",
        "For theme images: Themes → Customize → click image blocks → fill in alt text field.",
        "Shopify does not have a bulk alt-text editor — each image must be updated individually.",
    ],
))

_r("images_missing_alt", "squarespace", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Click any image in the editor → pencil icon → 'Accessibility' tab → fill in 'Alt Text'.",
        "For Gallery blocks: click the gallery → pencil → each image has an individual alt text field.",
        "Background images used decoratively do not need alt text.",
    ],
))

_r("images_missing_alt", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Click the image in Wix Editor → Settings (gear icon) → 'What's in the image?' field → enter alt text.",
        "For ProGallery: click image → 'Manage Media' → select image → 'Alt Text' field.",
        "Publish after saving.",
    ],
))

_r("images_missing_alt", "webflow", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Select the image in Designer → right panel → 'Alt Text' field → enter description.",
        "For decorative images: tick 'Decorative' checkbox (sets alt='') instead of leaving blank.",
        "For CMS images: bind Alt Text to a CMS field to auto-populate across all collection items.",
        "Publish after changes.",
    ],
))

# ─────────────────────────────────────────────────────────────────
# AUTHOR BYLINES
# ─────────────────────────────────────────────────────────────────

_r("missing_author_bylines", "wordpress", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Post editor → 'Author' box in the sidebar → select the correct author for each post.",
        "Ensure author profiles are complete: Users → edit user → fill in bio, website, display name.",
        "For theme display: check your theme's single.php or post template includes <?php the_author_posts_link(); ?>",
        "For JSON-LD author schema: Rank Math → Schema → Article → add Author field with sameAs (LinkedIn URL).",
        "Plugin option: 'Simple Author Box' renders a byline/bio block below each post automatically.",
    ],
))

_r("missing_author_bylines", "squarespace", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Blog settings: Pages → Blog → gear icon → Blog Preferences → Author Display → show author name.",
        "Ensure each post has an author assigned: Edit post → Author field (right sidebar).",
        "For author bios: create an Author page manually and link from bylines.",
        "Squarespace does not auto-render author bio blocks — this requires custom code injection on Business+ plans.",
    ],
    limitation_note="Full author bio display with photo and bio text requires Business+ plan and Code Injection.",
))

_r("missing_author_bylines", "wix", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Wix Blog: Dashboard → Blog → Posts → select a post → Author field → assign the correct author.",
        "Set up author profiles: Dashboard → Blog → Authors → edit author profile (name, bio, photo).",
        "Wix Blog automatically displays the author byline on posts — verify it's shown in your blog post layout.",
        "Blog settings: Dashboard → Blog → Settings → Post Layout → ensure 'Author' is enabled in the post info display.",
    ],
))

_r("missing_author_bylines", "webflow", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "In your CMS Collection for blog posts, add a 'Author' reference field linking to an Authors collection.",
        "In the blog post template: add a 'Author Name' text element bound to the Author reference field.",
        "Add author bio, photo, and link elements similarly from the Authors collection.",
        "For Article JSON-LD schema: add an Embed element with structured data binding 'author.name' and 'author.sameAs' from CMS fields.",
    ],
))

_r("missing_author_bylines", "framer", PlatformFix(
    fixable=True, difficulty="medium",
    steps=[
        "Add an 'Author' field to your CMS collection for blog posts.",
        "In the post template, add a Text component bound to the Author CMS field.",
        "Add an author photo using an Image component bound to an author image CMS field.",
        "Publish the site after adding the components.",
    ],
))

_r("missing_author_bylines", "ghost", PlatformFix(
    fixable=True, difficulty="easy",
    steps=[
        "Ghost Admin → Staff → select the author → fill in bio, profile picture, social links.",
        "Post editor → Author field → assign the correct author to each post.",
        "Ghost themes that use {{author}} or {{authors}} helpers will render the byline automatically.",
        "If bylines don't appear, check your theme's post.hbs template includes {{#author}} ... {{/author}}.",
    ],
))


# ─────────────────────────────────────────────────────────────────
# GENERIC FALLBACK for "unknown" platform
# ─────────────────────────────────────────────────────────────────

_GENERIC_RECIPES: dict[str, PlatformFix] = {
    "missing_meta_description": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Locate the <head> section in your page template.",
            "Add: <meta name='description' content='140–160 char description with primary keyword'>",
            "Deploy the change.",
        ],
    ),
    "missing_title": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Locate the <head> section in your page template.",
            "Add or update: <title>Primary Keyword — Brand Name</title> (50–60 chars).",
            "Ensure each page has a unique title — use template variables if generating programmatically.",
            "Deploy the change.",
        ],
    ),
    "missing_h1": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Add a single <h1> tag to the main content area of each affected page.",
            "The H1 should contain the primary keyword for that page.",
            "Only one H1 per page — it should be the first heading the user sees.",
            "Deploy the change.",
        ],
    ),
    "missing_og_tags": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Add to each page's <head> section:",
            "<meta property='og:title' content='Page Title'>",
            "<meta property='og:description' content='150-char description'>",
            "<meta property='og:image' content='https://{domain}/og-image.jpg'> (1200x630px)",
            "<meta property='og:url' content='https://{domain}/page-url'>",
            "Verify with: https://developers.facebook.com/tools/debug/",
        ],
    ),
    "missing_canonical": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Add to each page's <head>: <link rel='canonical' href='FULL_PAGE_URL'>",
            "Use the preferred (canonical) version of the URL — always include or always omit www consistently.",
            "For dynamic sites: generate the canonical URL server-side from the current request URL.",
            "Deploy the change.",
        ],
    ),
    "missing_sitemap": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Generate an XML sitemap listing all indexable pages at https://{domain}/sitemap.xml",
            "For static sites: use a tool like xml-sitemaps.com to generate the sitemap.",
            "For dynamic sites: add sitemap generation to your framework (Next.js: app/sitemap.ts, Laravel: spatie/laravel-sitemap).",
            "Reference it in robots.txt: Sitemap: https://{domain}/sitemap.xml",
            "Submit to Google Search Console: Sitemaps → enter URL → Submit.",
        ],
    ),
    "missing_robots_txt": PlatformFix(
        fixable=True, difficulty="medium",
        steps=[
            "Create a robots.txt file at the root of your site (https://{domain}/robots.txt).",
            "Minimum safe content:",
            "  User-agent: *",
            "  Allow: /",
            "  Sitemap: https://{domain}/sitemap.xml",
            "Deploy the file — your server must serve it as text/plain.",
        ],
    ),
    "robots_blocks_all": PlatformFix(
        fixable=True, difficulty="medium",
        steps=[
            "URGENT: your robots.txt contains 'Disallow: /' which blocks ALL search engines.",
            "Edit your robots.txt file immediately.",
            "Remove the 'Disallow: /' line under User-agent: *",
            "Replace with: User-agent: * / Allow: /",
            "Verify the fix at https://{domain}/robots.txt",
            "Request re-indexing in Google Search Console → URL Inspection → Request Indexing.",
        ],
    ),
    "missing_privacy_policy": PlatformFix(
        fixable=True, difficulty="easy",
        steps=[
            "Create a Privacy Policy page using a generator (Termly, iubenda, or privacypolicygenerator.info).",
            "Host it at /privacy-policy/ on your site.",
            "Link to it from your site's footer on every page.",
            "If you collect any user data (analytics, forms, cookies), this page is legally required under GDPR.",
        ],
    ),
    "images_missing_alt": PlatformFix(
        fixable=True, difficulty="medium",
        steps=[
            "For each <img> tag missing an alt attribute: add alt='descriptive text about the image'.",
            "Describe what's shown + include a relevant keyword where natural.",
            "For purely decorative images (dividers, spacers): use alt='' (empty string, not missing).",
            "Deploy the change.",
        ],
    ),
    "http_not_https": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Obtain an SSL certificate (Let's Encrypt is free) and install on your server.",
            "Configure your web server (nginx/Apache) to redirect all HTTP traffic to HTTPS.",
            "Update all internal links and asset URLs to use https://",
            "Set HSTS header: Strict-Transport-Security: max-age=31536000 to lock in HTTPS.",
        ],
    ),
    "poor_lcp": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Identify the LCP element using Chrome DevTools → Performance → LCP marker.",
            "If it's an image: compress to WebP, add width/height attributes, add <link rel='preload' as='image'>.",
            "Enable server-side caching and use a CDN (Cloudflare free tier works).",
            "Remove render-blocking scripts/styles from <head> — defer non-critical JS.",
        ],
    ),
    "missing_author_bylines": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Add a visible author byline to each content/article page template.",
            "Include: author name, author bio link, publication date, and last-updated date.",
            "In JSON-LD Article schema: add 'author': {'@type': 'Person', 'name': '...', 'sameAs': 'LinkedIn URL'}.",
            "Deploy the template change — it will apply to all pages using that template.",
        ],
    ),
    "missing_schema_homepage": PlatformFix(
        fixable=True, difficulty="hard",
        steps=[
            "Add the Organization + WebSite JSON-LD from your schema report inside <head>.",
            "Validate at https://search.google.com/test/rich-results",
        ],
    ),
    "ai_search_bot_blocked": PlatformFix(
        fixable=True, difficulty="medium",
        steps=[
            "Edit /robots.txt at the root of your site.",
            "Remove any 'Disallow: /' rules for OAI-SearchBot, PerplexityBot, Claude-SearchBot.",
            "If you want to allow all search bots: add 'User-agent: *\\nAllow: /' as a baseline.",
        ],
    ),
}


def resolve_fix(
    issue_key: str,
    cms: str,
    context: Optional[dict] = None,
) -> Optional[dict]:
    """
    Return a CMS-specific fix dict for a given issue_key + CMS.

    issue_key: a short identifier matching the keys used in _RECIPES.
    cms: platform name from platform_detector (e.g. "WordPress", "Shopify").
    context: optional dict with template variables ({suggested_title}, etc.)

    Returns a dict ready for JSON serialization, or None if no recipe exists.
    """
    cms_lower = (cms or "").lower()

    fix = _RECIPES.get((issue_key, cms_lower))
    if fix is None and cms_lower in ("unknown", "", "custom"):
        fix = _GENERIC_RECIPES.get(issue_key)
    if fix is None:
        fix = _GENERIC_RECIPES.get(issue_key)

    if fix is None:
        return None

    d = fix.to_dict()
    if context:
        # Template variable substitution in step strings
        def _sub(s: str) -> str:
            for k, v in context.items():
                s = s.replace(f"{{{k}}}", str(v))
            return s
        d["steps"] = [_sub(s) for s in d["steps"]]
        d["workaround"] = _sub(d["workaround"])

    d["cms"] = cms or "unknown"
    d["issue_key"] = issue_key
    return d
