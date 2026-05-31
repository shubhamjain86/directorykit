"""
gsc_connector.py — Google Search Console integration.

Uses pure `requests` for all API calls (avoids httplib2 timeout issues).

Two auth methods:
  1. Service Account (recommended for agencies) — client adds your service
     account email as a GSC user, you use a JSON key file.
  2. OAuth (for one-off) — browser-based user login flow, token cached locally.

Usage:
  # Service account (preferred):
  gsc = GSCConnector(service_account_file="credentials/gsc_service_account.json")

  # OAuth:
  gsc = GSCConnector(client_secrets_file="credentials/gsc_oauth_client.json")

  data = gsc.fetch_all(site_url="sc-domain:example.com")
"""

import os
import datetime
import requests
from pathlib import Path

try:
    from google.oauth2 import service_account
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    import pickle
    GOOGLE_AVAILABLE = True
except ImportError:
    GOOGLE_AVAILABLE = False

SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
GSC_BASE = "https://www.googleapis.com/webmasters/v3"

# ── Thresholds for issue flagging ─────────────────────────────────────────────
POSITION_QUICKWIN_LOW  = 5.0
POSITION_QUICKWIN_HIGH = 20.0
QUICKWIN_IMPRESSIONS   = 200


class GSCConnector:
    def __init__(
        self,
        service_account_file: str = None,
        client_secrets_file: str = None,
        token_cache: str = "credentials/gsc_token.pkl",
    ):
        if not GOOGLE_AVAILABLE:
            raise ImportError(
                "Google API packages not installed.\n"
                "Run: pip install google-auth google-auth-oauthlib"
            )
        self._sa_file     = service_account_file
        self._cs_file     = client_secrets_file
        self._token_cache = token_cache
        self._creds       = None

    # ── Auth ──────────────────────────────────────────────────────────────────

    def _get_token(self) -> str:
        """
        Return a valid Bearer token string.
        - Service account: uses google-auth to generate token, no browser needed.
        - OAuth: loads cached pickle; re-runs browser flow only if no cache exists.
        """
        if self._sa_file:
            # Service account — generate token via google-auth
            creds = service_account.Credentials.from_service_account_file(
                self._sa_file, scopes=SCOPES
            )
            # Use requests to fetch token (avoids httplib2 entirely)
            import google.auth.transport.requests as ga_requests
            creds.refresh(ga_requests.Request(session=requests.Session()))
            return creds.token

        # OAuth — load from pickle cache
        cache = Path(self._token_cache)
        creds = None
        if cache.exists():
            with open(cache, "rb") as f:
                creds = pickle.load(f)

        if creds and creds.token and not creds.expired:
            return creds.token

        if creds and creds.expired and creds.refresh_token:
            # Refresh using plain requests session
            import google.auth.transport.requests as ga_requests
            try:
                creds.refresh(ga_requests.Request(session=requests.Session()))
                with open(cache, "wb") as f:
                    pickle.dump(creds, f)
                return creds.token
            except Exception as refresh_err:
                err_str = str(refresh_err).lower()
                if "invalid_client" in err_str or "invalid_grant" in err_str:
                    # Stale token — delete cache so next run prompts fresh auth
                    try:
                        cache.unlink()
                    except Exception:
                        pass
                    raise ValueError(
                        "GSC OAuth token expired and cannot be refreshed (invalid_client). "
                        "Re-authenticate: delete credentials/gsc_token.pkl and re-run with --gsc "
                        "to trigger a fresh browser login, or download a new OAuth client secret "
                        "from Google Cloud Console → APIs & Services → Credentials."
                    ) from refresh_err
                raise

        # No valid cache — run browser flow
        if not self._cs_file:
            raise ValueError("Provide service_account_file or client_secrets_file.")
        flow = InstalledAppFlow.from_client_secrets_file(self._cs_file, SCOPES)
        creds = flow.run_local_server(port=8080, open_browser=True)
        cache.parent.mkdir(exist_ok=True)
        with open(cache, "wb") as f:
            pickle.dump(creds, f)
        return creds.token

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._get_token()}"}

    # ── API calls (pure requests) ──────────────────────────────────────────────

    def list_sites(self) -> list:
        """Return all GSC properties the credential has access to."""
        r = requests.get(f"{GSC_BASE}/sites", headers=self._headers(), timeout=20)
        r.raise_for_status()
        return [s["siteUrl"] for s in r.json().get("siteEntry", [])]

    def fetch_search_analytics(
        self,
        site_url: str,
        days: int = 90,
        row_limit: int = 1000,
        dimensions: list = None,
    ) -> list:
        """Fetch query+page analytics for the past `days` days."""
        end   = datetime.date.today() - datetime.timedelta(days=3)
        start = end - datetime.timedelta(days=days)

        body = {
            "startDate":  str(start),
            "endDate":    str(end),
            "dimensions": dimensions or ["query", "page"],
            "rowLimit":   row_limit,
            "dataState":  "final",
        }
        encoded = requests.utils.quote(site_url, safe="")
        r = requests.post(
            f"{GSC_BASE}/sites/{encoded}/searchAnalytics/query",
            headers={**self._headers(), "Content-Type": "application/json"},
            json=body,
            timeout=90,
        )
        r.raise_for_status()
        return r.json().get("rows", [])

    # ── Main audit entry point ─────────────────────────────────────────────────

    def fetch_all(self, site_url: str, days: int = 90) -> dict:
        """
        Fetch everything useful for an SEO audit.
        Returns a dict merged into crawl_data["gsc_data"].
        """
        print(f"      Fetching GSC data for {site_url} ({days} days)...")

        rows = self.fetch_search_analytics(site_url, days=days)
        if not rows:
            return {
                "error": (
                    "No GSC data — check site URL format matches GSC property exactly "
                    "(e.g. sc-domain:example.com or https://example.com/)"
                ),
                "rows": [],
            }

        total_clicks      = sum(r["clicks"]      for r in rows)
        total_impressions = sum(r["impressions"]  for r in rows)
        avg_ctr           = total_clicks / total_impressions if total_impressions else 0
        avg_position      = (
            sum(r["position"] * r["impressions"] for r in rows) / max(total_impressions, 1)
        )

        top_queries = sorted(rows, key=lambda r: r["clicks"], reverse=True)[:20]

        quick_wins = sorted(
            [
                r for r in rows
                if POSITION_QUICKWIN_LOW <= r.get("position", 99) <= POSITION_QUICKWIN_HIGH
                and r.get("impressions", 0) >= QUICKWIN_IMPRESSIONS
            ],
            key=lambda r: r["impressions"],
            reverse=True,
        )[:10]

        poor_ctr = []
        for r in rows:
            pos = r.get("position", 99)
            ctr = r.get("ctr", 0)
            if   pos <= 3  and ctr < 0.10: poor_ctr.append(r)
            elif pos <= 5  and ctr < 0.05: poor_ctr.append(r)
            elif pos <= 10 and ctr < 0.02: poor_ctr.append(r)
        poor_ctr.sort(key=lambda r: r["impressions"], reverse=True)

        # Branded vs non-branded (rough heuristic)
        domain_word = (
            site_url.replace("sc-domain:", "")
                    .replace("https://", "")
                    .replace("http://", "")
                    .split("/")[0]
                    .split(".")[0]
                    .lower()
        )
        branded_clicks   = sum(r["clicks"] for r in rows if domain_word in (r.get("keys", [""])[0] or "").lower())
        unbranded_clicks = total_clicks - branded_clicks

        return {
            "site_url":          site_url,
            "date_range_days":   days,
            "total_clicks":      total_clicks,
            "total_impressions": total_impressions,
            "avg_ctr":           round(avg_ctr, 4),
            "avg_position":      round(avg_position, 1),
            "branded_clicks":    branded_clicks,
            "unbranded_clicks":  unbranded_clicks,
            "top_queries":       top_queries,
            "quick_wins":        quick_wins,
            "poor_ctr_queries":  poor_ctr[:10],
            "total_rows":        len(rows),
            "error":             None,
        }


# ── CLI test helper ────────────────────────────────────────────────────────────

def test_connection(site_url: str, sa_file: str = None, cs_file: str = None):
    try:
        gsc = GSCConnector(service_account_file=sa_file, client_secrets_file=cs_file)

        print("  Listing accessible GSC properties...")
        sites = gsc.list_sites()
        print(f"  ✓ Connected — {len(sites)} propert{'y' if len(sites)==1 else 'ies'}:")
        for s in sites:
            marker = " ← target" if site_url in s or s in site_url else ""
            print(f"      {s}{marker}")

        print(f"\n  Fetching search analytics for {site_url}...")
        data = gsc.fetch_all(site_url)

        if data.get("error"):
            print(f"  ✗ {data['error']}")
            return

        print(f"  ✓ GSC data fetched:")
        print(f"      Period:       Last {data['date_range_days']} days")
        print(f"      Clicks:       {data['total_clicks']:,}")
        print(f"      Impressions:  {data['total_impressions']:,}")
        print(f"      Avg CTR:      {data['avg_ctr']*100:.1f}%")
        print(f"      Avg Position: {data['avg_position']}")
        print(f"      Queries:      {data['total_rows']}")
        print(f"      Quick wins:   {len(data['quick_wins'])} (rank 5–20, 200+ impressions)")
        print(f"      Poor CTR:     {len(data['poor_ctr_queries'])} queries below expected CTR")
        if data["top_queries"]:
            print(f"\n  Top 5 queries:")
            for row in data["top_queries"][:5]:
                q = row["keys"][0]
                print(f"      pos {row['position']:5.1f}  {row['clicks']:4} clicks  {row['impressions']:6} impr  {q}")

    except Exception as e:
        import traceback
        print(f"  ✗ Error: {e}")
        traceback.print_exc()


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python gsc_connector.py <site_url> --sa  credentials/service_account.json")
        print("  python gsc_connector.py <site_url> --oauth credentials/oauth_client.json")
        sys.exit(1)

    site = sys.argv[1]
    sa   = None
    cs   = None

    args = sys.argv[2:]
    for i, arg in enumerate(args):
        if arg == "--sa"    and i + 1 < len(args): sa = args[i + 1]
        if arg == "--oauth" and i + 1 < len(args): cs = args[i + 1]

    if not sa and not cs:
        sa = os.environ.get("GSC_SERVICE_ACCOUNT_FILE")
        cs = os.environ.get("GSC_OAUTH_CLIENT_FILE")

    test_connection(site, sa_file=sa, cs_file=cs)
