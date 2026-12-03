# ISP Social Navigation Replit Pilot (`social-nav-pilot` Branch)

Operational guide and technical architecture for running the non-static **Social Navigation Pilot** of the University of Pittsburgh Intelligent Systems Program (ISP) website on **Replit**, using **FastAPI + Uvicorn + PostgreSQL (`psycopg`)** while keeping the `main` branch 100% static for GitHub Pages.

---

## 1. Branch Strategy (`social-nav-pilot` vs. `main`)

The pilot lives on a dedicated git branch (`social-nav-pilot`, branched from `main` at `03e6e46`) inside `andrewnoonan2004/ISP-Website-Redesign` rather than in a separate repository:

- **Control vs. Experimental Isolation:** `.github/workflows/pages.yml` builds and deploys only on pushes to `main`. Commits and pushes to `social-nav-pilot` never alter or disrupt the static GitHub Pages control deployment.
- **Shared Source of Truth:** Program catalog data, Faculty Explorer profiles, Pitt brand tokens (`redesign/assets/tokens.css`), static accessibility/brand checks (`redesign/scripts/check.py`), and regression suites stay synchronized via `git merge main`.
- **Zero Static Leakage:** `redesign/scripts/build.py` emits `<meta name="social-api-base" content="">` cleanly into static HTML. Static builds never emit social API requests or 404s; the FastAPI server dynamically activates the pilot layer only when serving `redesign/dist/` dynamically.

---

## 2. Replit Deployment & Environment Setup

### 2.1 Import & Branch Selection
1. In Replit, select **Import from GitHub** and choose `andrewnoonan2004/ISP-Website-Redesign`.
2. Switch the active Git branch in Replit's Git pane to **`social-nav-pilot`**.
3. Confirm Replit picks up [`.replit`](.replit) and [`replit.nix`](replit.nix) (Python 3.12 + PostgreSQL client tools + [`requirements.txt`](requirements.txt)).

### 2.2 Database Provisioning (`psycopg`)
1. Open **Tools -> Database -> PostgreSQL** in Replit and provision a managed PostgreSQL instance.
2. Replit injects `DATABASE_URL` automatically into the runtime environment. `SocialStore` (`server/store.py`) automatically connects via `psycopg` and initializes tables idempotently on startup (`social_events`, `social_flags`, `social_tips`, and `social_meta`).
3. **Local Fallback:** When `DATABASE_URL` is empty or unset (such as local unit/E2E runs), `SocialStore` automatically falls back to local SQLite at `server/data/social_nav.db` (ignored by `.gitignore`).

### 2.3 Replit Secrets & Environment Variables

| Variable | Default / Required | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Auto (Replit PostgreSQL); empty uses SQLite | PostgreSQL connection URI consumed by `psycopg` in `server/store.py`. |
| `ADMIN_TOKEN` | **Required Secret** | Bearer token protecting `/api/social/admin/*` and unlocking the `/admin/social` moderation console. |
| `SOCIAL_HASH_SALT` | **Recommended Secret** | Per-deployment secret salt combined with the UTC date (`YYYY-MM-DD`) and client IP+User-Agent for anonymous daily session HMACs. |
| `SOCIAL_K_THRESHOLD` | `3` (configured in `.replit` and `app.py`) | Minimum distinct anonymized session count (`k`) required before any target cue, co-navigation trail, or trending query becomes visible. |
| `SOCIAL_FLAG_THRESHOLD` | `2` (configured in `.replit` and `app.py`) | Number of distinct session freshness flags before automatic review threshold notice triggers. |
| `SOCIAL_RATE_LIMIT` | `180` (`server/app.py`) | Per-client-IP sliding-window limit (requests per 60 seconds) on public write endpoints (`/event`, `/flag`, `/tip`). |

### 2.4 Build, Run & Hosting Tier
- **Build command (`.replit`):** `pip install -r requirements.txt && python3 redesign/scripts/build.py`
- **Run command (`.replit`):** `python3 -m uvicorn server.app:app --host 0.0.0.0 --port ${PORT:-8000}` (exposed via internal port `8000` -> external `80`).
- **Deployment Target Recommendation:** Use **Replit Reserved VM** (recommended so in-memory rate limits stay unified and Replit PostgreSQL connections stay warm without cold-start spikes) or Cloud Run Autoscale (`deploymentTarget = "cloudrun"` in `.replit`) backed by Replit PostgreSQL.

---

## 3. Architecture & Privacy Guardrails

1. **Progressive Enhancement Switch (`redesign/src/layout.html` + `server/app.py`):**
   - `redesign/scripts/build.py` generates static HTML under `redesign/` and `redesign/dist/` with `<meta name="social-api-base" content="">`.
   - `server/app.py` serves `redesign/dist/` under both `/` and `/ISP-Website-Redesign/`, injecting `<meta name="social-api-base" content="/api/social">` (or `/ISP-Website-Redesign/api/social`) at response time while keeping static CSS/JS asset `?v=` hashes intact.
2. **`k`-Anonymity & 14-Day Decay (`server/store.py`):**
   - Weighted activity scores decay smoothly (`exp(-age / 14 days)`), keeping recent course registration and advising interest prominent without hoarding stale traffic.
   - Any target, search term, or co-navigation transition with fewer than `k` distinct anonymized session hashes is suppressed before hitting the wire.
3. **Zero PII Retention & Client Opt-Out:**
   - Raw IPs and full User-Agent headers are never persisted; telemetry keys use a daily HMAC-SHA256 `session_hash` that rotates every UTC midnight.
   - Requests carrying `DNT: 1` or `Sec-GPC: 1` headers automatically disable write telemetry server-side (`telemetry_allowed: false`).
   - Visitors can toggle **`Footprints: On` / `Footprints: Paused`** (`#social-privacy-toggle`) in the pilot bar at any time; when paused (or in Demo Mode), `redesign/assets/social-nav.js` dispatches zero write beacons.
4. **Search Query Allow-List (`redesign/assets/social-targets.json`):**
   - `build_social_targets.py` compiles a canonical registry of 272 targets (pages, courses, faculty/people, research topics, resource guides, funding sections) and 40 curated queries + course codes + faculty surnames (`allowed_queries`). Free-text strings entered by users that do not match the allow-list are ignored rather than stored, preventing inadvertent PII collection.

---

## 4. Implemented Feature Groups & Demo Mode

### Group 1: Cohort Lens
- Accessible bar (`#social-pilot-shell`) directly under the sticky navigation bar allows switching between **`All`**, **`Prospective`**, **`MS`**, **`PhD`**, and **`Researcher`** peer lenses (`?cohort=...` URL sync + `localStorage`).

### Group 2: Activity / Popularity Cues
- **Accessible 3-Bar Meters & Badges:** Courses, Faculty/People cards, Research pages, and Resources sections display a Pitt-token 3-bar visual indicator paired with explicit non-color text (`Growing interest`, `Active peer interest`, `Often explored by peers`) and `aria-label` descriptions.
- **Session Breadcrumbs & Peer Sorting:** Shows subtle `Previously viewed` markers for items visited earlier and adds **`Most explored by peers`** (`#course-sort` on `courses.html`) and **`Most saved by peers`** (`#people-sort` on `people.html`).

### Group 3: Trending Peer Searches
- **Search Modal (`#site-search-trending`) & Search Page (`#search-page-trending`):** Displays top allow-listed peer queries reaching the `k`-threshold as one-click shortcut chips that populate and run site search immediately.

### Group 4: Co-Navigation Trails & Structural Cross-Links
- **"Where peers go next" (`#social-insights-band`):** Aggregates `transition` events (`prev_target_id -> target_id`) meeting the `k`-threshold to highlight common next steps (e.g., Home -> Courses -> Registration Guides).
- **Topic <-> Research Group <-> Course Cross-Links (`#topic-cross-links`):** Selecting curated research topic chips on `people.html` (e.g., `Machine learning and reasoning`) surfaces direct links to the corresponding ISP research group page and pre-filtered `courses.html?q=...` catalog queries.

### Group 5: Personal Shortlist (`My ISP Plan`)
- One-click **`+ Save to plan`** actions across courses, faculty profiles, funding options, and advising guides save items to the browser's plan (`localStorage`), accessible via **`My ISP Plan (N)`** in the pilot bar or the desktop bottom-right floating action button (`#social-plan-fab`, hidden on `<= 760px` mobile viewports to avoid obscuring copy).
- Focus-trapped modal (`#social-plan-dialog`, `Escape` close + focus restoration) lets students review saved items, remove entries, and generate a **`?plan=course:...,person:...`** shareable link for advising meetings or peers.

### Group 6: Direct Social Signals & Moderation Console (`/admin/social`)
- **Guide Helpfulness (`Helpful (N)`):** Upvote toggles on expandable registration/policy guides (`resources.html`) and funding options (`funding.html`).
- **Course Freshness Flags (`#social-flag-dialog`):** `Flag outdated` button on course rows lets students flag possible prerequisite, enrollment plan, or PeopleSoft discrepancies (`open` -> reviewed by advisors in `/admin/social` -> `confirmed` displays an amber AA warning card directly on that course row).
- **Moderated Peer Tips (`#social-tip-dialog`):** Visitors can submit short navigation tips (`Share a navigation tip`); all submissions stay hidden in `pending` state until approved by an advisor/admin in `/admin/social`.
- **Admin Moderation Console (`/admin/social`):** Protected by Bearer `ADMIN_TOKEN`; surfaces live event KPIs, storage backend (`postgres` or `sqlite`), flag confirm/dismiss controls with optional review note, tip approve/reject queue, and JSON telemetry summary export.

### Demo Mode Switch (`?demo=1` / `Demo mode: On`)
- Toggling **`Demo mode: On`** (`#social-demo-toggle`) or visiting any page with `?demo=1` loads curated, explicitly labeled simulated data from `redesign/assets/social-demo.json` (`is_demo: true`), reveals the high-contrast `#social-demo-banner` (**"Usability Pilot Preview (Simulated Data)"** with **`Switch to Live Pilot`** button), and never writes events, flags, or tips to the live database.

---

## 5. API Reference

All `/api/social/*` endpoints are mounted at both `/api/social/...` and `/ISP-Website-Redesign/api/social/...`:

| Method & Path | Auth | Description |
| --- | --- | --- |
| `GET /api/social/health` | Public | Returns storage backend (`postgres`/`sqlite`), `k_threshold`, `flag_threshold`, and telemetry opt-out status (`telemetry_allowed`). |
| `GET /api/social/signals` | Public | Returns `k`-anonymous weighted scores (`items`), co-navigation `trails`, allow-listed `trending` searches, `approved_tips`, and `confirmed_flags` filtered by `cohort` & `page`. |
| `POST /api/social/event` | Public (rate-limited, opt-out respected) | Records an allow-listed `view`, `save`, `unsave`, `helpful`, `expand`, `search`, or `transition` event using daily HMAC `session_hash`. |
| `POST /api/social/flag` | Public (rate-limited, opt-out respected) | Submits a structured course freshness flag (`course:...`) into the `open` moderation queue. |
| `POST /api/social/tip` | Public (rate-limited, opt-out respected) | Submits a peer navigation tip into the `pending` moderation queue (never public until approved). |
| `GET /api/social/admin/overview` | `Bearer ADMIN_TOKEN` | Returns pilot telemetry counts, all flags, all pending/moderated tips, and JSON snapshot data. |
| `POST /api/social/admin/flags/{flag_id}` | `Bearer ADMIN_TOKEN` | Marks a flag `confirmed` (with advisor note surfaced on `courses.html`) or `dismissed`. |
| `POST /api/social/admin/tips/{tip_id}` | `Bearer ADMIN_TOKEN` | Marks a peer tip `approved` (surfaced in `#social-insights-band`) or `rejected`. |
| `GET /admin/social` | HTML shell; API calls require `Bearer ADMIN_TOKEN` | Serves the Pitt-branded moderation & telemetry export dashboard. |

---

## 6. Local Development & Verification Commands

```bash
# 1. Build static output, social targets registry/demo JSON, brand & AA lint checks, and 27 script unit tests
python3 redesign/scripts/build.py

# 2. Run FastAPI + SocialStore backend unit suite (6 tests)
python3 -m unittest server/test_server.py -v

# 3. Start local FastAPI + uvicorn dev server (SQLite fallback when DATABASE_URL is unset)
ADMIN_TOKEN=dev-secret PYTHONPATH=. python3 -m uvicorn server.app:app --host 127.0.0.1 --port 8000

# 4. Run full live FastAPI + Headless Chromium social pilot E2E suite (7 tests, SN-01..SN-09)
python3 server/run_pilot_e2e.py

# 5. Re-capture verification screenshots to docs/screenshots/after-2026-12-03/
python3 server/run_pilot_e2e.py --screenshots
```
