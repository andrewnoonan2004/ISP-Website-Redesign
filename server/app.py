"""FastAPI application serving the ISP redesign plus live non-static social navigation APIs."""
from __future__ import annotations

from collections import defaultdict, deque
import mimetypes
import os
from pathlib import Path
import secrets
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from server.store import REPO_ROOT, SocialStore

SUBPATH_PREFIX = '/ISP-Website-Redesign'
DEFAULT_DIST_DIR = REPO_ROOT / 'redesign/dist'

mimetypes.add_type('application/javascript', '.mjs')
mimetypes.add_type('application/javascript', '.js')
mimetypes.add_type('application/json', '.json')
mimetypes.add_type('text/css', '.css')
mimetypes.add_type('image/webp', '.webp')


class EventIn(BaseModel):
    event_type: str = Field(..., min_length=1, max_length=32)
    target_id: str = Field(..., min_length=1, max_length=160)
    prev_target_id: str = Field('', max_length=160)
    query_term: str = Field('', max_length=120)
    cohort: str = Field('all', max_length=32)
    session_id: str = Field('', max_length=128)


class FlagIn(BaseModel):
    target_id: str = Field(..., min_length=1, max_length=160)
    reason: str = Field(..., min_length=1, max_length=64)
    details: str = Field('', max_length=280)
    cohort: str = Field('all', max_length=32)
    session_id: str = Field('', max_length=128)


class TipIn(BaseModel):
    target_id: str = Field(..., min_length=1, max_length=160)
    cohort: str = Field('all', max_length=32)
    author_role: str = Field(..., min_length=2, max_length=64)
    body: str = Field(..., min_length=15, max_length=320)
    session_id: str = Field('', max_length=128)


class ModerateFlagIn(BaseModel):
    action: str = Field(..., min_length=1, max_length=24)
    admin_note: str = Field('', max_length=280)


class ModerateTipIn(BaseModel):
    action: str = Field(..., min_length=1, max_length=24)


class SlidingRateLimiter:
    def __init__(self, max_per_minute: int = 180) -> None:
        self.max_per_minute = max(1, int(max_per_minute))
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            dq = self._hits[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= self.max_per_minute:
                return False
            dq.append(now)
            return True


def _render_admin_html(api_base: str, site_prefix: str = '/') -> str:
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="social-api-base" content="{api_base}">
<title>Social Navigation Moderation &amp; Telemetry | Intelligent Systems Program</title>
<link rel="stylesheet" href="{site_prefix}assets/styles.css">
<link rel="stylesheet" href="{site_prefix}assets/social-nav.css">
</head>
<body>
<a class="skip" href="#main">Skip to main content</a>
<header class="site-banner">
<div class="university"><div class="wrap"><span>University of Pittsburgh</span><a href="{site_prefix}index.html">Back to ISP Pilot Home →</a></div></div>
<div class="wrap masthead"><a class="site-name" href="{site_prefix}index.html">Intelligent Systems Program</a><span class="mark-placeholder">Social Navigation Pilot<br>Moderation Console</span></div>
</header>
<main id="main" tabindex="-1">
<section class="page-heading"><div class="wrap"><nav class="breadcrumb" aria-label="Breadcrumb"><a href="{site_prefix}index.html">Home</a> / <span aria-current="page">Social Navigation Moderation</span></nav><h1>Social Navigation Moderation</h1><p>Review crowdsourced course freshness flags, approve or reject peer navigation tips, and export anonymized telemetry snapshots.</p></div></section>
<section class="section wrap prose">
<div class="notice"><strong>Access notice.</strong> This moderation console requires the Replit <code>ADMIN_TOKEN</code> secret. All analytics exclude IPs, cookies, and unverified free-text search strings.</div>
<form id="admin-auth-form" class="social-admin-auth">
<label for="admin-token-input">Admin moderation token</label>
<div class="search-input-row">
<input type="password" id="admin-token-input" name="token" autocomplete="off" placeholder="Enter ADMIN_TOKEN secret">
<button type="submit" class="button">Sign in &amp; load queue</button>
<button type="button" id="admin-export-btn" class="button button-secondary" hidden>Export JSON summary</button>
</div>
</form>
<p id="admin-status" class="search-status" role="status" aria-live="polite">Enter your ADMIN_TOKEN to view live moderation queues.</p>
<div id="admin-dashboard" hidden>
<h2>Pilot activity overview</h2>
<div id="admin-kpis" class="funding-grid"></div>
<h2>Course freshness flags</h2>
<div id="admin-flags-list"></div>
<h2>Pending &amp; moderated peer tips</h2>
<div id="admin-tips-list"></div>
</div>
</section>
</main>
<footer><div class="wrap"><p><strong>Intelligent Systems Program</strong> · Social Navigation Replit Pilot · Moderation Console</p></div></footer>
<script>
(() => {{
  const meta = document.querySelector('meta[name="social-api-base"]');
  const apiBase = meta ? meta.getAttribute('content') : '/api/social';
  const form = document.getElementById('admin-auth-form');
  const tokenInput = document.getElementById('admin-token-input');
  const exportBtn = document.getElementById('admin-export-btn');
  const statusEl = document.getElementById('admin-status');
  const dash = document.getElementById('admin-dashboard');
  const kpisEl = document.getElementById('admin-kpis');
  const flagsEl = document.getElementById('admin-flags-list');
  const tipsEl = document.getElementById('admin-tips-list');
  let currentData = null;

  const saved = sessionStorage.getItem('isp_social_admin_token') || '';
  if (saved) tokenInput.value = saved;

  function getHeaders() {{
    const tok = (tokenInput.value || '').trim();
    return {{ 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + tok }};
  }}

  async function loadOverview() {{
    const tok = (tokenInput.value || '').trim();
    if (!tok) {{
      statusEl.textContent = 'Enter ADMIN_TOKEN first.';
      return;
    }}
    statusEl.textContent = 'Loading moderation queues...';
    const resp = await fetch(apiBase + '/admin/overview', {{ headers: getHeaders() }});
    if (!resp.ok) {{
      dash.hidden = true;
      exportBtn.hidden = true;
      let detail = '';
      try {{
        const errPayload = await resp.json();
        detail = errPayload && errPayload.detail ? errPayload.detail : '';
      }} catch {{}}
      statusEl.textContent =
        resp.status === 401
          ? 'Unauthorized: check ADMIN_TOKEN.'
          : (detail || 'Error loading moderation console (HTTP ' + resp.status + ').');
      return;
    }}
    sessionStorage.setItem('isp_social_admin_token', tok);
    const data = await resp.json();
    currentData = data;
    dash.hidden = false;
    exportBtn.hidden = false;
    statusEl.textContent = 'Connected to ' + data.backend + ' storage · ' + data.total_events + ' recorded pilot events.';
    renderOverview(data);
  }}

  function mkEl(tag, cls, text) {{
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
  }}

  function renderOverview(data) {{
    kpisEl.replaceChildren();
    const cards = [
      ['Storage backend', data.backend.toUpperCase()],
      ['Total recorded events', String(data.total_events)],
      ['Open / confirmed flags', String(data.flags.filter(f => f.status !== 'dismissed').length)],
      ['Pending peer tips', String(data.tips.filter(t => t.status === 'pending').length)],
    ];
    for (const [k, v] of cards) {{
      const card = mkEl('article', 'funding-card');
      card.append(mkEl('p', 'eyebrow', k), mkEl('h3', '', v));
      kpisEl.append(card);
    }}

    flagsEl.replaceChildren();
    if (!data.flags.length) {{
      flagsEl.append(mkEl('p', '', 'No course freshness flags submitted yet.'));
    }} else {{
      for (const f of data.flags) {{
        const box = mkEl('div', 'social-mod-card');
        box.append(
          mkEl('p', 'social-mod-meta', f.status.toUpperCase() + ' · ' + f.label + ' (' + f.reason_label + ')'),
          mkEl('p', '', f.details || 'No extra note provided.')
        );
        const row = mkEl('div', 'req-actions');
        const noteInput = document.createElement('input');
        noteInput.type = 'text';
        noteInput.value = f.admin_note || '';
        noteInput.placeholder = 'Optional note shown on course row';
        noteInput.setAttribute('aria-label', 'Admin verification note for ' + f.label);
        const confirmBtn = mkEl('button', 'button', 'Confirm warning');
        confirmBtn.type = 'button';
        confirmBtn.addEventListener('click', () => moderateFlag(f.id, 'confirm', noteInput.value));
        const dismissBtn = mkEl('button', 'button button-secondary', 'Dismiss');
        dismissBtn.type = 'button';
        dismissBtn.addEventListener('click', () => moderateFlag(f.id, 'dismiss', noteInput.value));
        row.append(noteInput, confirmBtn, dismissBtn);
        box.append(row);
        flagsEl.append(box);
      }}
    }}

    tipsEl.replaceChildren();
    if (!data.tips.length) {{
      tipsEl.append(mkEl('p', '', 'No peer navigation tips submitted yet.'));
    }} else {{
      for (const tip of data.tips) {{
        const box = mkEl('div', 'social-mod-card');
        box.append(
          mkEl('p', 'social-mod-meta', tip.status.toUpperCase() + ' · ' + tip.target_label + ' · ' + tip.author_role + ' (' + tip.cohort + ')'),
          mkEl('p', '', tip.body)
        );
        const row = mkEl('div', 'req-actions');
        const approveBtn = mkEl('button', 'button', 'Approve tip');
        approveBtn.type = 'button';
        approveBtn.addEventListener('click', () => moderateTip(tip.id, 'approve'));
        const rejectBtn = mkEl('button', 'button button-secondary', 'Reject');
        rejectBtn.type = 'button';
        rejectBtn.addEventListener('click', () => moderateTip(tip.id, 'reject'));
        row.append(approveBtn, rejectBtn);
        box.append(row);
        tipsEl.append(box);
      }}
    }}
  }}

  async function moderateFlag(id, action, adminNote) {{
    await fetch(apiBase + '/admin/flags/' + id, {{
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({{ action, admin_note: adminNote }}),
    }});
    await loadOverview();
  }}

  async function moderateTip(id, action) {{
    await fetch(apiBase + '/admin/tips/' + id, {{
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({{ action }}),
    }});
    await loadOverview();
  }}

  form.addEventListener('submit', (e) => {{
    e.preventDefault();
    loadOverview();
  }});
  exportBtn.addEventListener('click', () => {{
    if (!currentData) return;
    const blob = new Blob([JSON.stringify(currentData, null, 2)], {{ type: 'application/json' }});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'isp-social-nav-summary.json';
    a.click();
  }});
  if (saved) loadOverview();
}})();
</script>
</body>
</html>'''


def create_app(
    *,
    store: SocialStore | None = None,
    dist_dir: Path | str | None = None,
    admin_token: str | None = None,
    k_threshold: int | None = None,
    flag_threshold: int | None = None,
    rate_limit_per_min: int | None = None,
) -> FastAPI:
    resolved_dist = Path(dist_dir) if dist_dir else DEFAULT_DIST_DIR
    hosted = os.environ.get('VERCEL') == '1'
    if not hosted and not resolved_dist.exists():
        fallback = REPO_ROOT / 'redesign'
        resolved_dist = fallback

    resolved_admin_token = (
        os.environ.get('ADMIN_TOKEN', '') if admin_token is None else str(admin_token)
    ).strip()
    database_url = os.environ.get('DATABASE_URL', '').strip()
    live_enabled = not hosted or (
        database_url.startswith(('postgresql://', 'postgres://'))
        and bool(resolved_admin_token)
        and bool(os.environ.get('SOCIAL_HASH_SALT', '').strip())
    )
    if store is not None:
        resolved_store = store
    elif live_enabled:
        resolved_store = SocialStore()
    else:
        resolved_store = SocialStore(database_url='', sqlite_path=':memory:')
    k_val = int(
        os.environ.get('SOCIAL_K_THRESHOLD', '3') if k_threshold is None else k_threshold
    )
    flag_val = int(
        os.environ.get('SOCIAL_FLAG_THRESHOLD', '2')
        if flag_threshold is None
        else flag_threshold
    )
    limiter = SlidingRateLimiter(
        int(
            os.environ.get('SOCIAL_RATE_LIMIT', '180')
            if rate_limit_per_min is None
            else rate_limit_per_min
        )
    )

    app = FastAPI(title='Pitt ISP Social Navigation Pilot', docs_url=None, redoc_url=None)
    app.state.store = resolved_store

    def require_live() -> None:
        if not live_enabled:
            raise HTTPException(status_code=503, detail='Live social navigation is disabled.')

    def require_admin(authorization: str | None, x_admin_token: str | None) -> None:
        if not resolved_admin_token:
            raise HTTPException(
                status_code=503,
                detail='ADMIN_TOKEN secret is not configured on the server.',
            )
        token = (x_admin_token or '').strip()
        if not token and authorization and authorization.lower().startswith('bearer '):
            token = authorization[7:].strip()
        if not token or not secrets.compare_digest(token, resolved_admin_token):
            raise HTTPException(status_code=401, detail='Invalid or missing admin token.')

    def has_privacy_opt_out(request: Request) -> bool:
        dnt = (request.headers.get('dnt') or '').strip()
        gpc = (request.headers.get('sec-gpc') or '').strip()
        return dnt == '1' or gpc == '1'

    def resolve_session_token(request: Request, body_session: str) -> str:
        hdr = (request.headers.get('x-social-session') or '').strip()
        if body_session.strip():
            return body_session.strip()
        if hdr:
            return hdr
        ua = request.headers.get('user-agent') or 'ua'
        host = request.client.host if request.client else 'local'
        return f'{host}:{ua[:40]}'

    def enforce_rate_limit(request: Request, session_token: str) -> None:
        client_host = request.client.host if request.client else 'local'
        key = f'{client_host}:{session_token[:24]}'
        if not limiter.allow(key):
            raise HTTPException(status_code=429, detail='Too many requests; slow down.')

    api = APIRouter()

    @api.get('/health')
    def health() -> dict[str, Any]:
        return {
            'ok': True,
            'backend': resolved_store.backend if live_enabled else 'demo',
            'k_threshold': k_val,
            'flag_threshold': flag_val,
            'targets_count': len(resolved_store.targets),
        }

    @api.get('/signals')
    def get_signals(
        page: str = Query('index', max_length=80),
        cohort: str = Query('all', max_length=32),
        mode: str = Query('live', max_length=16),
    ) -> dict[str, Any]:
        if mode.lower() == 'demo':
            return resolved_store.load_demo_payload(page_slug=page, cohort=cohort)
        require_live()
        return resolved_store.get_signals(
            page_slug=page,
            cohort=cohort,
            k_threshold=k_val,
            flag_threshold=flag_val,
        )

    @api.post('/event', dependencies=[Depends(require_live)])
    def post_event(payload: EventIn, request: Request) -> dict[str, Any]:
        if has_privacy_opt_out(request):
            return {'ok': True, 'recorded': False, 'reason': 'privacy_signal'}
        sess = resolve_session_token(request, payload.session_id)
        enforce_rate_limit(request, sess)
        try:
            return resolved_store.record_event(
                event_type=payload.event_type,
                target_id=payload.target_id,
                prev_target_id=payload.prev_target_id,
                query_term=payload.query_term,
                cohort=payload.cohort,
                session_token=sess,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post('/flag', dependencies=[Depends(require_live)])
    def post_flag(payload: FlagIn, request: Request) -> dict[str, Any]:
        sess = resolve_session_token(request, payload.session_id)
        enforce_rate_limit(request, sess)
        try:
            return resolved_store.submit_flag(
                target_id=payload.target_id,
                reason=payload.reason,
                details=payload.details,
                cohort=payload.cohort,
                session_token=sess,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post('/tip', dependencies=[Depends(require_live)])
    def post_tip(payload: TipIn, request: Request) -> dict[str, Any]:
        sess = resolve_session_token(request, payload.session_id)
        enforce_rate_limit(request, sess)
        try:
            return resolved_store.submit_tip(
                target_id=payload.target_id,
                cohort=payload.cohort,
                author_role=payload.author_role,
                body=payload.body,
                session_token=sess,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.get('/admin/overview', dependencies=[Depends(require_live)])
    def admin_overview(
        authorization: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        require_admin(authorization, x_admin_token)
        return resolved_store.get_admin_overview()

    @api.post('/admin/flags/{flag_id}', dependencies=[Depends(require_live)])
    def admin_flag(
        flag_id: int,
        payload: ModerateFlagIn,
        authorization: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        require_admin(authorization, x_admin_token)
        try:
            return resolved_store.moderate_flag(flag_id, payload.action, payload.admin_note)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post('/admin/tips/{tip_id}', dependencies=[Depends(require_live)])
    def admin_tip(
        tip_id: int,
        payload: ModerateTipIn,
        authorization: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        require_admin(authorization, x_admin_token)
        try:
            return resolved_store.moderate_tip(tip_id, payload.action)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    app.include_router(api, prefix='/api/social')
    app.include_router(api, prefix=f'{SUBPATH_PREFIX}/api/social')

    @app.get('/admin/social', response_class=HTMLResponse, dependencies=[Depends(require_live)])
    def admin_console_root() -> HTMLResponse:
        return HTMLResponse(_render_admin_html('/api/social', '/'))

    @app.get(f'{SUBPATH_PREFIX}/admin/social', response_class=HTMLResponse, dependencies=[Depends(require_live)])
    def admin_console_subpath() -> HTMLResponse:
        return HTMLResponse(_render_admin_html(f'{SUBPATH_PREFIX}/api/social', f'{SUBPATH_PREFIX}/'))

    def serve_static_path(rel_path: str, api_base: str) -> Response:
        cleaned = rel_path.lstrip('/')
        if not cleaned:
            cleaned = 'index.html'
        if cleaned == 'favicon.ico':
            fav = resolved_dist / 'favicon.ico'
            if not fav.is_file():
                return Response(status_code=204)

        candidate = (resolved_dist / cleaned).resolve()
        dist_root = resolved_dist.resolve()
        if candidate != dist_root and dist_root not in candidate.parents:
            raise HTTPException(status_code=403, detail='Forbidden')

        if candidate.is_dir():
            candidate = candidate / 'index.html'
        if not candidate.is_file():
            raise HTTPException(status_code=404, detail='Not found')

        if candidate.suffix.lower() == '.html' and live_enabled:
            raw_html = candidate.read_text(encoding='utf-8')
            injected = raw_html.replace(
                '<meta name="social-api-base" content="">',
                f'<meta name="social-api-base" content="{api_base}">',
            )
            return HTMLResponse(injected)

        media_type, _ = mimetypes.guess_type(str(candidate))
        return FileResponse(candidate, media_type=media_type or 'application/octet-stream')

    @app.get(f'{SUBPATH_PREFIX}')
    @app.get(f'{SUBPATH_PREFIX}/')
    def subpath_index() -> Response:
        return serve_static_path('index.html', f'{SUBPATH_PREFIX}/api/social')

    @app.get(f'{SUBPATH_PREFIX}/{{file_path:path}}')
    def subpath_files(file_path: str) -> Response:
        return serve_static_path(file_path, f'{SUBPATH_PREFIX}/api/social')

    @app.get('/')
    def root_index() -> Response:
        return serve_static_path('index.html', '/api/social')

    @app.get('/{file_path:path}')
    def root_files(file_path: str) -> Response:
        if file_path.startswith('api/'):
            return JSONResponse({'detail': 'Not found'}, status_code=404)
        return serve_static_path(file_path, '/api/social')

    return app


def get_app() -> FastAPI:
    return create_app()


app = create_app()
