#!/usr/bin/env python3
"""
app.py — FastAPI web UI for the SEO Audit Tool.

Run with:
    source .venv/bin/activate
    uvicorn app:app --host 0.0.0.0 --port 8000 --reload
"""

import asyncio
import glob
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

# Load .env file for local development (Railway injects env vars directly)
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env", override=False)
except ImportError:
    pass

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Auth + rate limiting
# ---------------------------------------------------------------------------

security = HTTPBasic(auto_error=False)

# Set DEMO_PASSWORD env var to enable password protection.
# Leave unset (or empty) for open access (e.g. local dev).
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "")
DEMO_USER     = os.environ.get("DEMO_USER", "demo")

def require_auth(credentials: HTTPBasicCredentials = Depends(security)):
    """HTTP Basic Auth — only active when DEMO_PASSWORD env var is set."""
    if not DEMO_PASSWORD:
        return  # open access in local dev
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Basic"},
        )
    ok_user = secrets.compare_digest(credentials.username.encode(), DEMO_USER.encode())
    ok_pass = secrets.compare_digest(credentials.password.encode(), DEMO_PASSWORD.encode())
    if not (ok_user and ok_pass):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect credentials",
            headers={"WWW-Authenticate": "Basic"},
        )

# Simple in-memory rate limiter: max 3 audits per IP per hour
_rate_store: Dict[str, list] = defaultdict(list)
RATE_LIMIT   = int(os.environ.get("RATE_LIMIT_PER_HOUR", "3"))
RATE_WINDOW  = 3600  # seconds

def check_rate_limit(request: Request):
    if not DEMO_PASSWORD:
        return  # no rate limiting in local dev
    ip  = request.client.host
    now = time.time()
    _rate_store[ip] = [t for t in _rate_store[ip] if now - t < RATE_WINDOW]
    if len(_rate_store[ip]) >= RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit: max {RATE_LIMIT} audits per hour per IP.",
        )
    _rate_store[ip].append(now)

# ---------------------------------------------------------------------------
# Download token security
# Set DOWNLOAD_SECRET env var in production. A random fallback is generated
# at startup so historical IDs are stable within a process lifetime.
# ---------------------------------------------------------------------------
_DOWNLOAD_SECRET: bytes = os.environ.get("DOWNLOAD_SECRET", "").encode() or secrets.token_bytes(32)


def _stable_job_id(file_path: Path) -> str:
    """
    Compute a stable, unguessable job ID for a historical audit file.
    HMAC-SHA256 of the file stem with _DOWNLOAD_SECRET → URL-safe hex.
    Same input produces the same output as long as the secret is unchanged.
    """
    return hmac.new(_DOWNLOAD_SECRET, file_path.stem.encode(), hashlib.sha256).hexdigest()[:24]  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).parent
OUTPUTS_DIR = BASE_DIR / "outputs"
REPORTS_DIR = OUTPUTS_DIR / "reports"
STATIC_DIR = BASE_DIR / "static"
import sys as _sys
# Use the same Python that's running this process (works in venv, Docker, Railway)
VENV_PYTHON = _sys.executable

app = FastAPI(title="SEO Audit Tool", version="1.0.0")

# Serve static files (index.html, etc.)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# ---------------------------------------------------------------------------
# In-memory job store
# ---------------------------------------------------------------------------

jobs: Dict[str, Dict[str, Any]] = {}
# Structure per job:
# {
#   "process": asyncio.subprocess.Process | None,
#   "output_lines": list[str],
#   "status": "running" | "completed" | "failed",
#   "pdf_path": str | None,
#   "audit_json_path": str | None,
#   "url": str,
#   "domain": str,
#   "started_at": str,
# }


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class AuditRequest(BaseModel):
    url: str
    tier: str = "starter"
    # Custom overrides (used when tier == "custom")
    max_pages: Optional[int] = None
    psi_pages: Optional[int] = None   # 0=none, 1=homepage, 5=top5, 20=top20
    psi_all: Optional[bool] = None
    gsc: Optional[bool] = None
    schema_export: Optional[bool] = None
    md: Optional[bool] = None         # AI-Ready Markdown export
    claude_fixes: Optional[bool] = None  # Claude Haiku fix suggestions


# ---------------------------------------------------------------------------
# Tier configuration
# ---------------------------------------------------------------------------
# psi_pages: 0=no PSI, 1=homepage only, 5=top 5, 20=top 20, -1=all pages

TIER_CONFIG = {
    # ── New tier names (2026 positioning) ──────────────────────────────────────
    "snapshot":      {"max_pages": 10,  "psi_pages": 1,  "psi_all": False, "gsc": False, "schema": False, "md": False, "label": "Snapshot",           "snapshot": True},
    "audit":         {"max_pages": 50,  "psi_pages": 5,  "psi_all": False, "gsc": False, "schema": False, "md": False, "label": "Audit"},
    "audit-action":  {"max_pages": 100, "psi_pages": 20, "psi_all": False, "gsc": False, "schema": False, "md": True,  "label": "Audit + Action Plan", "claude_fixes": True,  "claude_model": "claude-haiku-4-5"},
    "strategic":     {"max_pages": 200, "psi_pages": -1, "psi_all": True,  "gsc": True,  "schema": True,  "md": True,  "label": "Strategic Audit",     "claude_fixes": True,  "claude_model": "claude-sonnet-4-5"},
    "custom":        {"max_pages": 50,  "psi_pages": 5,  "psi_all": False, "gsc": False, "schema": False, "md": False, "label": "Custom / Retainer"},
    # ── Legacy aliases (backward compatibility) ─────────────────────────────────
    "quick-pitch":   {"max_pages": 10,  "psi_pages": 1,  "psi_all": False, "gsc": False, "schema": False, "md": False, "label": "Snapshot",           "snapshot": True},
    "starter":       {"max_pages": 50,  "psi_pages": 5,  "psi_all": False, "gsc": False, "schema": False, "md": False, "label": "Audit"},
    "standard":      {"max_pages": 100, "psi_pages": 20, "psi_all": False, "gsc": False, "schema": False, "md": True,  "label": "Audit + Action Plan", "claude_fixes": True, "claude_model": "claude-haiku-4-5"},
    "deep-dive":     {"max_pages": 100, "psi_pages": 20, "psi_all": False, "gsc": False, "schema": False, "md": True,  "label": "Audit + Action Plan", "claude_fixes": True, "claude_model": "claude-haiku-4-5"},
    "premium":       {"max_pages": 200, "psi_pages": -1, "psi_all": True,  "gsc": True,  "schema": True,  "md": True,  "label": "Strategic Audit",     "claude_fixes": True, "claude_model": "claude-sonnet-4-5"},
}


# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------

def _domain_from_url(url: str) -> str:
    return urlparse(url).netloc.replace("www.", "")


def _find_audit_json_for_job(job_id: str) -> Optional[Path]:
    """Return the audit JSON path stored in the job, or search outputs/ if needed."""
    job = jobs.get(job_id)
    if job and job.get("audit_json_path"):
        p = Path(job["audit_json_path"])
        if p.exists():
            return p
    return None


def _detect_available_files(domain: str, ts_part: str) -> Dict[str, Any]:
    """
    Given a domain + timestamp stem, detect which output files exist.
    Returns a dict of file paths (absolute) keyed by type.
    """
    d = domain.replace(".", "_")
    files: Dict[str, Any] = {}

    # PDF report
    pdf = REPORTS_DIR / f"SEO_Audit_{d}_{ts_part}.pdf"
    if not pdf.exists():
        matches = list(REPORTS_DIR.glob(f"SEO_Audit_{d}_{ts_part}*.pdf"))
        pdf = matches[0] if matches else None
    if pdf and Path(pdf).exists():
        files["pdf"] = str(pdf)

    # Schema markdown
    schema = OUTPUTS_DIR / f"schema_{d}_{ts_part}.md"
    if not schema.exists():
        matches = list(OUTPUTS_DIR.glob(f"schema_{d}_{ts_part}*.md"))
        schema = matches[0] if matches else None
    if schema and Path(schema).exists():
        files["schema"] = str(schema)

    # AI Markdown report
    md_report = OUTPUTS_DIR / f"report_{d}_{ts_part}.md"
    if not md_report.exists():
        matches = list(OUTPUTS_DIR.glob(f"report_{d}_{ts_part}*.md"))
        md_report = matches[0] if matches else None
    if md_report and Path(md_report).exists():
        files["md_report"] = str(md_report)

    # Raw audit JSON (always exists if we got this far)
    audit_json = OUTPUTS_DIR / f"audit_{d}_{ts_part}.json"
    if audit_json.exists():
        files["audit_json"] = str(audit_json)

    # Raw crawl JSON
    crawl_json = OUTPUTS_DIR / f"crawl_{d}_{ts_part}.json"
    if not crawl_json.exists():
        matches = list(OUTPUTS_DIR.glob(f"crawl_{d}_*.json"))
        # pick closest timestamp
        crawl_json = matches[0] if matches else None
    if crawl_json and Path(crawl_json).exists():
        files["crawl_json"] = str(crawl_json)

    return files


def _parse_audit_json(path: Path) -> Dict[str, Any]:
    """Parse an audit JSON and return a summary dict including available downloads."""
    try:
        with open(path) as f:
            data = json.load(f)
        scores       = data.get("scores", {})
        issue_summary = data.get("issue_summary", {})
        domain = data.get("domain", "")
        ts_part = path.stem.replace(f"audit_{domain.replace('.', '_')}_", "")

        available = _detect_available_files(domain, ts_part)

        return {
            "domain":    domain,
            "score":     scores.get("total"),
            "grade":     scores.get("grade"),
            "critical":  issue_summary.get("critical", 0),
            "high":      issue_summary.get("high", 0),
            "medium":    issue_summary.get("medium", 0),
            "timestamp": data.get("audit_timestamp", ""),
            # Available downloads (absolute paths — converted to routes in _list_all_audit_jsons)
            "_available": available,
            "_ts_part":   ts_part,
        }
    except Exception:
        return {}


def _list_all_audit_jsons() -> list:
    """Scan outputs/ for audit_*.json files and return parsed summaries with download links."""
    results = []
    for p in sorted(OUTPUTS_DIR.glob("audit_*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        summary = _parse_audit_json(p)
        if not summary:
            continue

        # Resolve job_id
        job_id = None
        for jid, job in jobs.items():
            if job.get("audit_json_path") == str(p):
                job_id = jid
                break
        if not job_id:
            job_id = _stable_job_id(p)  # HMAC-based — unguessable, stable per file

        summary["job_id"] = job_id

        # Build per-file-type download routes
        available = summary.pop("_available", {})
        ts_part   = summary.pop("_ts_part", "")

        downloads: Dict[str, str] = {}
        if available.get("pdf"):
            downloads["pdf"] = f"/download/{job_id}/pdf"
        if available.get("schema"):
            downloads["schema"] = f"/download/{job_id}/schema"
        if available.get("md_report"):
            downloads["md_report"] = f"/download/{job_id}/md_report"
        if available.get("audit_json"):
            downloads["audit_json"] = f"/download/{job_id}/audit_json"
        if available.get("crawl_json"):
            downloads["crawl_json"] = f"/download/{job_id}/crawl_json"

        summary["downloads"] = downloads
        # Keep legacy field so old code still works
        summary["pdf_path_rel"] = downloads.get("pdf")

        # Store file paths in a server-side lookup keyed by job_id
        _download_registry[job_id] = available

        results.append(summary)
    return results


# File path registry: job_id → {pdf, schema, audit_json, crawl_json}
_download_registry: Dict[str, Dict[str, str]] = {}


# ---------------------------------------------------------------------------
# Output cleanup — keep disk usage bounded on hosted deployments
# ---------------------------------------------------------------------------

def _cleanup_old_outputs(keep: int = 20):
    """Delete oldest audit JSON/crawl JSON/PDF files beyond the keep limit."""
    try:
        patterns = [
            str(OUTPUTS_DIR / "audit_*.json"),
            str(OUTPUTS_DIR / "crawl_*.json"),
            str(REPORTS_DIR / "*.pdf"),
            str(OUTPUTS_DIR / "*.md"),
        ]
        for pattern in patterns:
            files = sorted(glob.glob(pattern), key=os.path.getmtime)
            for old in files[:-keep]:
                try:
                    os.remove(old)
                except OSError:
                    pass
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Background task: read process output
# ---------------------------------------------------------------------------

async def _run_audit_subprocess(job_id: str, cmd: list, env: dict):
    """Launch the audit subprocess and collect its output lines."""
    job = jobs[job_id]
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
            cwd=str(BASE_DIR),
        )
        job["process"] = process

        # Stream stdout line by line
        assert process.stdout is not None
        async for raw_line in process.stdout:
            line = raw_line.decode("utf-8", errors="replace").rstrip()
            job["output_lines"].append(line)

            # Detect audit JSON path from output
            if "Audit JSON:" in line or "audit_" in line.lower():
                for token in line.split():
                    if "audit_" in token and token.endswith(".json"):
                        candidate = Path(token) if Path(token).is_absolute() else BASE_DIR / token
                        if candidate.exists():
                            job["audit_json_path"] = str(candidate)

            # Detect PDF path from output
            if "Report ready:" in line or ".pdf" in line:
                for token in line.split():
                    if token.endswith(".pdf"):
                        candidate = Path(token) if Path(token).is_absolute() else BASE_DIR / token
                        job["pdf_path"] = str(candidate)

        await process.wait()
        rc = process.returncode

        if rc == 0:
            job["status"] = "completed"
            job["output_lines"].append("__AUDIT_COMPLETE__")
            _cleanup_old_outputs(keep=20)  # keep disk bounded

            # Post-completion: scan for the audit JSON if not found yet
            if not job.get("audit_json_path"):
                domain_safe = job["domain"].replace(".", "_")
                matches = sorted(
                    OUTPUTS_DIR.glob(f"audit_{domain_safe}_*.json"),
                    key=lambda x: x.stat().st_mtime,
                    reverse=True,
                )
                if matches:
                    job["audit_json_path"] = str(matches[0])

            # Parse the audit JSON to populate results
            if job.get("audit_json_path"):
                summary = _parse_audit_json(Path(job["audit_json_path"]))
                job["score"] = summary.get("score")
                job["grade"] = summary.get("grade")
                job["critical"] = summary.get("critical")
                job["high"] = summary.get("high")
                job["medium"] = summary.get("medium")
                if summary.get("pdf_path"):
                    job["pdf_path"] = summary["pdf_path"]
        else:
            job["status"] = "failed"
            job["output_lines"].append(f"__AUDIT_FAILED__ (exit code {rc})")

    except Exception as exc:
        job["status"] = "failed"
        job["output_lines"].append(f"__AUDIT_FAILED__ (exception: {exc})")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def index(_=Depends(require_auth)):
    html_path = STATIC_DIR / "index.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="index.html not found")
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/health")
async def health():
    return {"status": "ok", "demo_mode": bool(DEMO_PASSWORD)}


@app.post("/audit")
async def start_audit(req: AuditRequest, request: Request, _=Depends(require_auth)):
    """Start an audit job and return a job_id."""
    check_rate_limit(request)

    url = req.url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url  # auto-prepend instead of rejecting

    tier_key = req.tier.lower() if req.tier else "starter"
    if tier_key not in TIER_CONFIG:
        tier_key = "starter"
    tier = TIER_CONFIG[tier_key]

    # Custom overrides take precedence over tier defaults
    max_pages    = req.max_pages     if req.max_pages     is not None else tier["max_pages"]
    psi_pages    = req.psi_pages     if req.psi_pages     is not None else tier["psi_pages"]
    psi_all      = req.psi_all       if req.psi_all       is not None else tier["psi_all"]
    use_schema   = req.schema_export if req.schema_export is not None else tier.get("schema", False)
    generate_md  = req.md            if req.md            is not None else tier.get("md", False)
    use_claude_fixes = req.claude_fixes if req.claude_fixes is not None else tier.get("claude_fixes", False)

    # GSC: auto-enabled when local credentials exist (gsc_token.pkl or env vars).
    # On Railway/prod without credentials, GSC_DISABLED=true prevents attempts.
    # If enabled but the domain isn't in GSC, the pipeline silently skips it.
    _creds_dir = BASE_DIR / "credentials"
    _gsc_creds_available = (
        not os.environ.get("GSC_DISABLED")
        and (
            (_creds_dir / "gsc_token.pkl").exists()
            or bool(os.environ.get("GSC_SERVICE_ACCOUNT_FILE"))
            or bool(os.environ.get("GSC_OAUTH_CLIENT_FILE"))
            or os.environ.get("ENABLE_GSC", "0") == "1"
        )
    )
    # Pipeline auto-detects credentials — no --gsc flag needed when creds exist.
    # Only pass --gsc explicitly if forced via the request or tier wants it.
    use_gsc = bool(req.gsc) if req.gsc is not None else (tier.get("gsc", False) and _gsc_creds_available)

    job_id = str(uuid.uuid4())
    domain = _domain_from_url(url)

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    # Build subprocess command
    cmd = [
        VENV_PYTHON,
        "-u",   # unbuffered stdout — every print() streams to UI immediately
        str(BASE_DIR / "scripts" / "audit_pipeline.py"),
        url,
        "--max-pages", str(max_pages),
    ]
    if psi_all or psi_pages == -1:
        cmd.append("--psi-all")
    elif psi_pages and psi_pages > 0:
        cmd += ["--psi-pages", str(psi_pages)]
    if use_gsc:
        cmd.append("--gsc")
    if use_schema:
        cmd.append("--schema")   # generates schema snippets alongside the full audit
    if generate_md:
        cmd.append("--md")
    if use_claude_fixes:
        cmd.append("--claude-fixes")
    if tier.get("snapshot") or tier_key in ("quick-pitch", "snapshot"):
        cmd.append("--quick-pitch")

    # Propagate API keys from environment
    env = dict(os.environ)
    # Set Claude model for fix suggestions based on tier (Haiku for Audit, Sonnet for Strategic)
    claude_model = tier.get("claude_model", "claude-haiku-4-5")
    if use_claude_fixes:
        env["CLAUDE_FIXER_MODEL"] = claude_model

    jobs[job_id] = {
        "process": None,
        "output_lines": [],
        "status": "running",
        "pdf_path": None,
        "audit_json_path": None,
        "url": url,
        "domain": domain,
        "tier": tier_key,
        "started_at": datetime.now().isoformat(),
        "score": None,
        "grade": None,
        "critical": None,
        "high": None,
        "medium": None,
    }

    # Fire off the subprocess in the background
    asyncio.create_task(_run_audit_subprocess(job_id, cmd, env))

    return {"job_id": job_id, "domain": domain, "tier": tier_key}


@app.get("/stream/{job_id}")
async def stream_job(job_id: str):
    """SSE endpoint that streams stdout lines from the running audit."""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    async def event_generator():
        job = jobs[job_id]
        sent_index = 0

        while True:
            lines = job["output_lines"]
            while sent_index < len(lines):
                line = lines[sent_index]
                sent_index += 1
                # SSE format
                payload = json.dumps({"line": line})
                yield f"data: {payload}\n\n"

                if line in ("__AUDIT_COMPLETE__", ) or line.startswith("__AUDIT_FAILED__"):
                    # Send a final status event
                    status_payload = json.dumps({
                        "status": job["status"],
                        "score": job.get("score"),
                        "grade": job.get("grade"),
                        "critical": job.get("critical"),
                        "high": job.get("high"),
                        "medium": job.get("medium"),
                        "pdf_available": job.get("pdf_path") is not None and Path(job["pdf_path"]).exists() if job.get("pdf_path") else False,
                    })
                    yield f"event: done\ndata: {status_payload}\n\n"
                    return

            if job["status"] in ("completed", "failed"):
                # Drain any remaining lines
                lines = job["output_lines"]
                while sent_index < len(lines):
                    line = lines[sent_index]
                    sent_index += 1
                    payload = json.dumps({"line": line})
                    yield f"data: {payload}\n\n"

                status_payload = json.dumps({
                    "status": job["status"],
                    "score": job.get("score"),
                    "grade": job.get("grade"),
                    "critical": job.get("critical"),
                    "high": job.get("high"),
                    "medium": job.get("medium"),
                    "pdf_available": job.get("pdf_path") is not None and Path(job["pdf_path"]).exists() if job.get("pdf_path") else False,
                })
                yield f"event: done\ndata: {status_payload}\n\n"
                return

            await asyncio.sleep(0.2)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.get("/jobs")
async def list_jobs():
    """List completed audits by scanning outputs/ for audit JSONs."""
    return _list_all_audit_jsons()


@app.get("/report/{job_id}")
async def download_report(job_id: str):
    """Serve the PDF report for a given job."""
    # First check in-memory jobs
    job = jobs.get(job_id)
    pdf_path = None

    if job and job.get("pdf_path"):
        pdf_path = Path(job["pdf_path"])
    else:
        # For historical jobs: job_id is "historical_<stem>"
        if job_id.startswith("historical_"):
            stem = job_id[len("historical_"):]
            # stem like "audit_picsart_com_20260327_003421"
            # Derive domain + ts
            parts = stem.split("_", 1)
            if len(parts) == 2:
                rest = parts[1]  # e.g. "picsart_com_20260327_003421"
                # Find the audit JSON
                audit_json = OUTPUTS_DIR / f"{stem}.json"
                if audit_json.exists():
                    summary = _parse_audit_json(audit_json)
                    if summary.get("pdf_path"):
                        pdf_path = Path(summary["pdf_path"])

    if not pdf_path or not pdf_path.exists():
        raise HTTPException(status_code=404, detail="PDF report not found")

    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=pdf_path.name,
        headers={"Content-Disposition": f"attachment; filename={pdf_path.name}"},
    )


@app.get("/download/{job_id}/{file_type}")
async def download_file(job_id: str, file_type: str):
    """
    Unified download endpoint for any file type associated with a job.
    file_type: pdf | schema | audit_json | crawl_json
    """
    ALLOWED = {"pdf", "schema", "audit_json", "crawl_json", "md_report"}
    if file_type not in ALLOWED:
        raise HTTPException(status_code=400, detail=f"Unknown file_type '{file_type}'. Allowed: {ALLOWED}")

    # Ensure registry is populated
    if job_id not in _download_registry:
        _list_all_audit_jsons()  # populates registry

    # For live jobs, also check in-memory job store
    live_job = jobs.get(job_id)
    if live_job and file_type == "pdf" and live_job.get("pdf_path"):
        file_path = Path(live_job["pdf_path"])
    else:
        paths = _download_registry.get(job_id, {})
        raw = paths.get(file_type)
        if not raw:
            raise HTTPException(status_code=404, detail=f"No {file_type} available for this audit")
        file_path = Path(raw)

    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"{file_type} file not found on disk")

    MEDIA = {
        "pdf":        ("application/pdf",  file_path.name),
        "schema":     ("text/markdown",    file_path.name),
        "md_report":  ("text/markdown",    file_path.name),
        "audit_json": ("application/json", file_path.name),
        "crawl_json": ("application/json", file_path.name),
    }
    media_type, filename = MEDIA[file_type]
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=filename,
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.delete("/job/{job_id}")
async def delete_job(job_id: str, _=Depends(require_auth)):
    """
    Delete all files associated with a job (PDF, audit JSON, crawl JSON, MD report, schema).
    Also removes the job from the in-memory registry.
    """
    # Ensure registry is populated for historical jobs
    if job_id not in _download_registry:
        _list_all_audit_jsons()

    paths = _download_registry.get(job_id, {})
    if not paths and job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    deleted = []
    errors = []

    # Delete all known files for this job
    for file_key, file_path_str in paths.items():
        if file_path_str:
            p = Path(file_path_str)
            try:
                if p.exists():
                    p.unlink()
                    deleted.append(p.name)
            except Exception as e:
                errors.append(f"{p.name}: {e}")

    # Also clean up from live job store
    if job_id in jobs:
        job = jobs[job_id]
        # Kill subprocess if still running
        proc = job.get("process")
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        del jobs[job_id]

    # Remove from download registry
    _download_registry.pop(job_id, None)

    return {
        "deleted": deleted,
        "errors": errors,
        "job_id": job_id,
    }


@app.get("/job/{job_id}/status")
async def job_status(job_id: str):
    """Return the current status of a job."""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job_id,
        "status": job["status"],
        "domain": job["domain"],
        "score": job.get("score"),
        "grade": job.get("grade"),
        "critical": job.get("critical"),
        "high": job.get("high"),
        "medium": job.get("medium"),
        "pdf_available": (
            job.get("pdf_path") is not None and Path(job["pdf_path"]).exists()
            if job.get("pdf_path") else False
        ),
    }
