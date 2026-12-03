"""Dual PostgreSQL (psycopg) + SQLite persistence layer for privacy-preserving social navigation."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGETS_PATH = REPO_ROOT / 'redesign/assets/social-targets.json'
DEFAULT_DEMO_PATH = REPO_ROOT / 'redesign/assets/social-demo.json'
DEFAULT_SQLITE_PATH = REPO_ROOT / 'server/data/social_nav.db'

VALID_EVENTS = frozenset({'view', 'expand', 'save', 'unsave', 'helpful', 'transition', 'search'})
VALID_COHORTS = frozenset({'all', 'prospective', 'ms', 'phd', 'researcher'})
VALID_FLAG_REASONS = frozenset({
    'prereq_changed',
    'not_offered_this_term',
    'permission_rule_changed',
    'other_catalog_mismatch',
})
REASON_LABELS = {
    'prereq_changed': 'Prerequisite or enrollment rule may have changed',
    'not_offered_this_term': 'Section may not be offered this term in PeopleSoft',
    'permission_rule_changed': 'Permission number process may have changed',
    'other_catalog_mismatch': 'Other catalog / schedule discrepancy',
}
VALID_AUTHOR_ROLES = frozenset({
    'Current MS student',
    'Current PhD student',
    'ISP alumnus/a',
    'ISP faculty / advisor',
    'Prospective applicant',
})


def clean_plain_text(text: str, max_len: int) -> str:
    stripped = re.sub(r'<[^>]*>', ' ', str(text or ''))
    stripped = re.sub(r'[\x00-\x1f\x7f]+', ' ', stripped)
    stripped = re.sub(r'\s+', ' ', stripped).strip()
    return stripped[:max_len]


def translate_qmark_sql(sql: str, backend: str) -> str:
    """Translate '?' SQLite placeholders to '%s' for psycopg PostgreSQL queries."""
    if backend == 'postgres':
        return sql.replace('?', '%s')
    return sql


class SocialStore:
    def __init__(
        self,
        database_url: str | None = None,
        sqlite_path: Path | str | None = None,
        targets_path: Path | str | None = None,
        demo_path: Path | str | None = None,
        hash_salt: str | None = None,
    ) -> None:
        raw_db_url = (
            os.environ.get('DATABASE_URL', '')
            if database_url is None
            else str(database_url)
        ).strip()
        if raw_db_url.startswith('postgres://'):
            raw_db_url = 'postgresql://' + raw_db_url[len('postgres://') :]

        self.database_url = raw_db_url
        self.backend = 'postgres' if self.database_url.startswith('postgresql://') else 'sqlite'
        self.sqlite_path = Path(sqlite_path) if sqlite_path else DEFAULT_SQLITE_PATH
        self.targets_path = Path(targets_path) if targets_path else DEFAULT_TARGETS_PATH
        self.demo_path = Path(demo_path) if demo_path else DEFAULT_DEMO_PATH
        self._lock = threading.RLock()
        self._conn = None

        salt_str = (
            hash_salt
            if hash_salt is not None
            else os.environ.get('SOCIAL_HASH_SALT', '')
        ).strip()
        self._hash_salt = salt_str.encode('utf-8') if salt_str else secrets.token_bytes(32)

        self.targets_payload = self._load_targets_payload()
        self.targets: dict[str, dict[str, Any]] = self.targets_payload['targets']
        self.allowed_queries_map: dict[str, str] = {
            q.strip().lower(): q.strip()
            for q in self.targets_payload.get('allowed_queries', [])
            if q.strip()
        }

        self._init_connection_and_schema()
        self._sync_allowed_targets()

    def _load_targets_payload(self) -> dict[str, Any]:
        if not self.targets_path.exists():
            raise FileNotFoundError(
                f'Missing {self.targets_path}. Run python3 redesign/scripts/build.py first.'
            )
        return json.loads(self.targets_path.read_text(encoding='utf-8'))

    def _init_connection_and_schema(self) -> None:
        if self.backend == 'postgres':
            import psycopg
            from psycopg.rows import dict_row

            self._conn = psycopg.connect(self.database_url, row_factory=dict_row, autocommit=True)
            id_col = 'id SERIAL PRIMARY KEY'
        else:
            if str(self.sqlite_path) != ':memory:':
                self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.sqlite_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute('PRAGMA journal_mode=WAL;')
            self._conn.execute('PRAGMA foreign_keys=ON;')
            id_col = 'id INTEGER PRIMARY KEY AUTOINCREMENT'

        ddl = [
            '''CREATE TABLE IF NOT EXISTS allowed_targets (
                target_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                page_slug TEXT NOT NULL,
                label TEXT NOT NULL,
                url TEXT NOT NULL
            )''',
            f'''CREATE TABLE IF NOT EXISTS social_events (
                {id_col},
                event_type TEXT NOT NULL,
                target_id TEXT NOT NULL,
                prev_target_id TEXT NOT NULL DEFAULT '',
                query_term TEXT NOT NULL DEFAULT '',
                cohort TEXT NOT NULL DEFAULT 'all',
                session_hash TEXT NOT NULL,
                created_at DOUBLE PRECISION NOT NULL
            )''',
            'CREATE INDEX IF NOT EXISTS idx_social_events_created ON social_events (created_at)',
            'CREATE INDEX IF NOT EXISTS idx_social_events_target ON social_events (target_id, event_type)',
            f'''CREATE TABLE IF NOT EXISTS course_freshness_flags (
                {id_col},
                target_id TEXT NOT NULL,
                reason TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                cohort TEXT NOT NULL DEFAULT 'all',
                session_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                admin_note TEXT NOT NULL DEFAULT '',
                created_at DOUBLE PRECISION NOT NULL,
                reviewed_at DOUBLE PRECISION
            )''',
            'CREATE INDEX IF NOT EXISTS idx_flags_target_status ON course_freshness_flags (target_id, status)',
            f'''CREATE TABLE IF NOT EXISTS peer_tips (
                {id_col},
                target_id TEXT NOT NULL,
                cohort TEXT NOT NULL DEFAULT 'all',
                author_role TEXT NOT NULL,
                body TEXT NOT NULL,
                session_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at DOUBLE PRECISION NOT NULL,
                reviewed_at DOUBLE PRECISION
            )''',
            'CREATE INDEX IF NOT EXISTS idx_tips_target_status ON peer_tips (target_id, status)',
        ]
        with self._lock:
            for stmt in ddl:
                self._exec(stmt)
            if self.backend == 'sqlite':
                self._conn.commit()

    def _exec(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        q = translate_qmark_sql(sql, self.backend)
        cur = self._conn.cursor()
        cur.execute(q, params)
        return cur

    def _fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        cur = self._exec(sql, params)
        rows = cur.fetchall()
        cur.close()
        return [dict(r) for r in rows]

    def _fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        cur = self._exec(sql, params)
        row = cur.fetchone()
        cur.close()
        return dict(row) if row is not None else None

    def _sync_allowed_targets(self) -> None:
        with self._lock:
            for tid, meta in self.targets.items():
                if self.backend == 'postgres':
                    self._exec(
                        '''INSERT INTO allowed_targets (target_id, kind, page_slug, label, url)
                           VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT (target_id) DO UPDATE SET
                             kind = EXCLUDED.kind,
                             page_slug = EXCLUDED.page_slug,
                             label = EXCLUDED.label,
                             url = EXCLUDED.url''',
                        (tid, meta['kind'], meta['page'], meta['title'], meta['url']),
                    )
                else:
                    self._exec(
                        '''INSERT OR REPLACE INTO allowed_targets (target_id, kind, page_slug, label, url)
                           VALUES (?, ?, ?, ?, ?)''',
                        (tid, meta['kind'], meta['page'], meta['title'], meta['url']),
                    )
            if self.backend == 'sqlite':
                self._conn.commit()

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def make_session_hash(self, raw_session: str) -> str:
        day_key = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        token = clean_plain_text(raw_session or 'anonymous', 128) or 'anonymous'
        msg = f'{day_key}:{token}'.encode('utf-8')
        return hmac.new(self._hash_salt, msg, hashlib.sha256).hexdigest()[:24]

    def load_demo_payload(self, page_slug: str = 'index', cohort: str = 'all') -> dict[str, Any]:
        demo = json.loads(self.demo_path.read_text(encoding='utf-8'))
        norm_page = self.normalize_page_slug(page_slug)
        norm_cohort = cohort if cohort in VALID_COHORTS else 'all'
        all_bucket = demo['cohorts'].get('all', {})
        cohort_bucket = demo['cohorts'].get(norm_cohort, {})

        merged_items = dict(all_bucket.get('items', {}))
        if norm_cohort != 'all':
            for tid, val in cohort_bucket.get('items', {}).items():
                merged_items[tid] = val

        co_nav_map = (
            cohort_bucket.get('co_navigation', {}).get(norm_page)
            or all_bucket.get('co_navigation', {}).get(norm_page)
            or all_bucket.get('co_navigation', {}).get('index', [])
        )
        trending = (
            cohort_bucket.get('trending_queries')
            or all_bucket.get('trending_queries')
            or []
        )
        tips = [
            tip
            for tip in demo.get('peer_tips', [])
            if tip.get('target_id') == f'page:{norm_page}'
            or norm_cohort == 'all'
            or tip.get('cohort') in (norm_cohort, 'all')
        ]
        # Prefer tips matching the current page first, then cohort-specific general tips
        page_tips = [t for t in tips if t.get('target_id') == f'page:{norm_page}']
        if not page_tips and norm_page in {'academics', 'ms', 'phd'}:
            page_tips = [t for t in tips if t.get('target_id') in {'page:courses', 'page:resources', 'page:funding'}][:2]

        return {
            'mode': 'demo',
            'is_demo': True,
            'notice': demo.get('notice', 'Simulated usability-pilot dataset'),
            'page': norm_page,
            'cohort': norm_cohort,
            'k_threshold': 1,
            'items': merged_items,
            'co_navigation': co_nav_map[:4],
            'trending_queries': trending[:6],
            'flag_alerts': demo.get('flag_alerts', {}),
            'peer_tips': page_tips[:4],
        }

    @staticmethod
    def normalize_page_slug(page_slug: str) -> str:
        s = (page_slug or 'index').strip().lower()
        if s.endswith('.html'):
            s = s[:-5]
        return s or 'index'

    def record_event(
        self,
        *,
        event_type: str,
        target_id: str,
        session_token: str,
        cohort: str = 'all',
        prev_target_id: str = '',
        query_term: str = '',
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        if event_type not in VALID_EVENTS:
            raise ValueError(f'Invalid event_type: {event_type}')
        norm_cohort = cohort if cohort in VALID_COHORTS else 'all'
        if target_id not in self.targets:
            raise ValueError(f'Unknown target_id: {target_id}')

        clean_prev = (prev_target_id or '').strip()
        if event_type == 'transition':
            if clean_prev not in self.targets or clean_prev == target_id:
                raise ValueError('Transition event requires distinct valid prev_target_id and target_id')
        elif clean_prev and clean_prev not in self.targets:
            clean_prev = ''

        canonical_query = ''
        if event_type == 'search':
            norm_q = clean_plain_text(query_term, 80).lower()
            canonical_query = self.allowed_queries_map.get(norm_q, '')
            if not canonical_query:
                return {'ok': True, 'recorded': False, 'reason': 'query_not_allowlisted'}

        ts = float(now_ts if now_ts is not None else time.time())
        sess_hash = self.make_session_hash(session_token)

        with self._lock:
            if event_type == 'unsave':
                cur = self._exec(
                    'DELETE FROM social_events WHERE event_type = ? AND target_id = ? AND session_hash = ?',
                    ('save', target_id, sess_hash),
                )
                removed = cur.rowcount or 0
                cur.close()
                if self.backend == 'sqlite':
                    self._conn.commit()
                return {'ok': True, 'recorded': True, 'removed_saves': removed}

            dedup_window = 86400.0 if event_type == 'save' else 1800.0
            cutoff = ts - dedup_window
            existing = self._fetchone(
                '''SELECT id FROM social_events
                   WHERE event_type = ? AND target_id = ? AND prev_target_id = ?
                     AND query_term = ? AND session_hash = ? AND created_at >= ?
                   LIMIT 1''',
                (event_type, target_id, clean_prev, canonical_query, sess_hash, cutoff),
            )
            if existing:
                return {'ok': True, 'recorded': False, 'reason': 'deduplicated'}

            cur = self._exec(
                '''INSERT INTO social_events
                   (event_type, target_id, prev_target_id, query_term, cohort, session_hash, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)''',
                (event_type, target_id, clean_prev, canonical_query, norm_cohort, sess_hash, ts),
            )
            cur.close()
            if self.backend == 'sqlite':
                self._conn.commit()

        return {'ok': True, 'recorded': True}

    def submit_flag(
        self,
        *,
        target_id: str,
        reason: str,
        details: str = '',
        cohort: str = 'all',
        session_token: str = 'anonymous',
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        if target_id not in self.targets or not target_id.startswith('course:'):
            raise ValueError('Freshness flags must reference a valid course target_id')
        if reason not in VALID_FLAG_REASONS:
            raise ValueError(f'Invalid flag reason: {reason}')
        norm_cohort = cohort if cohort in VALID_COHORTS else 'all'
        clean_details = clean_plain_text(details, 280)
        ts = float(now_ts if now_ts is not None else time.time())
        sess_hash = self.make_session_hash(session_token)

        with self._lock:
            existing = self._fetchone(
                '''SELECT id FROM course_freshness_flags
                   WHERE target_id = ? AND reason = ? AND session_hash = ? AND created_at >= ?
                   LIMIT 1''',
                (target_id, reason, sess_hash, ts - 86400.0),
            )
            if existing:
                return {'ok': True, 'recorded': False, 'reason': 'deduplicated', 'id': existing['id']}

            if self.backend == 'postgres':
                row = self._fetchone(
                    '''INSERT INTO course_freshness_flags
                       (target_id, reason, details, cohort, session_hash, status, created_at)
                       VALUES (?, ?, ?, ?, ?, 'open', ?) RETURNING id''',
                    (target_id, reason, clean_details, norm_cohort, sess_hash, ts),
                )
                flag_id = row['id'] if row else None
            else:
                cur = self._exec(
                    '''INSERT INTO course_freshness_flags
                       (target_id, reason, details, cohort, session_hash, status, created_at)
                       VALUES (?, ?, ?, ?, ?, 'open', ?)''',
                    (target_id, reason, clean_details, norm_cohort, sess_hash, ts),
                )
                flag_id = cur.lastrowid
                cur.close()
                self._conn.commit()

        return {'ok': True, 'recorded': True, 'id': flag_id}

    def submit_tip(
        self,
        *,
        target_id: str,
        cohort: str,
        author_role: str,
        body: str,
        session_token: str = 'anonymous',
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        if target_id not in self.targets:
            raise ValueError(f'Unknown target_id: {target_id}')
        norm_cohort = cohort if cohort in VALID_COHORTS else 'all'
        clean_role = clean_plain_text(author_role, 64)
        if clean_role not in VALID_AUTHOR_ROLES:
            raise ValueError('Invalid author_role selection')
        clean_body = clean_plain_text(body, 320)
        if len(clean_body) < 15:
            raise ValueError('Peer tip must be at least 15 characters')

        ts = float(now_ts if now_ts is not None else time.time())
        sess_hash = self.make_session_hash(session_token)

        with self._lock:
            if self.backend == 'postgres':
                row = self._fetchone(
                    '''INSERT INTO peer_tips
                       (target_id, cohort, author_role, body, session_hash, status, created_at)
                       VALUES (?, ?, ?, ?, ?, 'pending', ?) RETURNING id''',
                    (target_id, norm_cohort, clean_role, clean_body, sess_hash, ts),
                )
                tip_id = row['id'] if row else None
            else:
                cur = self._exec(
                    '''INSERT INTO peer_tips
                       (target_id, cohort, author_role, body, session_hash, status, created_at)
                       VALUES (?, ?, ?, ?, ?, 'pending', ?)''',
                    (target_id, norm_cohort, clean_role, clean_body, sess_hash, ts),
                )
                tip_id = cur.lastrowid
                cur.close()
                self._conn.commit()

        return {'ok': True, 'recorded': True, 'id': tip_id, 'status': 'pending'}

    def get_signals(
        self,
        *,
        page_slug: str = 'index',
        cohort: str = 'all',
        k_threshold: int = 3,
        flag_threshold: int = 2,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        norm_page = self.normalize_page_slug(page_slug)
        norm_cohort = cohort if cohort in VALID_COHORTS else 'all'
        ts = float(now_ts if now_ts is not None else time.time())
        window_start = ts - 30.0 * 86400.0
        half_life_sec = 14.0 * 86400.0

        with self._lock:
            if norm_cohort == 'all':
                events = self._fetchall(
                    '''SELECT event_type, target_id, prev_target_id, query_term, cohort, session_hash, created_at
                       FROM social_events
                       WHERE created_at >= ?''',
                    (window_start,),
                )
            else:
                events = self._fetchall(
                    '''SELECT event_type, target_id, prev_target_id, query_term, cohort, session_hash, created_at
                       FROM social_events
                       WHERE created_at >= ? AND cohort = ?''',
                    (window_start, norm_cohort),
                )

            flags_rows = self._fetchall(
                '''SELECT id, target_id, reason, details, session_hash, status, admin_note, created_at
                   FROM course_freshness_flags
                   WHERE status IN ('open', 'confirmed')
                   ORDER BY created_at DESC'''
            )

            if norm_cohort == 'all':
                tips_rows = self._fetchall(
                    '''SELECT id, target_id, cohort, author_role, body, reviewed_at, created_at
                       FROM peer_tips
                       WHERE status = 'approved'
                       ORDER BY COALESCE(reviewed_at, created_at) DESC'''
                )
            else:
                tips_rows = self._fetchall(
                    '''SELECT id, target_id, cohort, author_role, body, reviewed_at, created_at
                       FROM peer_tips
                       WHERE status = 'approved' AND cohort IN (?, 'all')
                       ORDER BY COALESCE(reviewed_at, created_at) DESC''',
                    (norm_cohort,),
                )

        # Aggregate item metrics with 14-day exponential decay + k-anonymity threshold
        item_stats: dict[str, dict[str, Any]] = {}
        co_nav_stats: dict[str, dict[str, Any]] = {}
        query_stats: dict[str, dict[str, Any]] = {}

        page_target = f'page:{norm_page}'

        for ev in events:
            age = max(0.0, ts - float(ev['created_at']))
            weight = math.exp(-age / half_life_sec)
            etype = ev['event_type']
            tid = ev['target_id']
            shash = ev['session_hash']

            if etype in {'view', 'expand', 'save', 'helpful'}:
                bucket = item_stats.setdefault(
                    tid,
                    {
                        'sessions': set(),
                        'views': 0,
                        'saves': 0,
                        'helpful': 0,
                        'decayed_views': 0.0,
                        'decayed_saves': 0.0,
                        'decayed_helpful': 0.0,
                    },
                )
                bucket['sessions'].add(shash)
                if etype in {'view', 'expand'}:
                    bucket['views'] += 1
                    bucket['decayed_views'] += weight
                elif etype == 'save':
                    bucket['saves'] += 1
                    bucket['decayed_saves'] += weight
                elif etype == 'helpful':
                    bucket['helpful'] += 1
                    bucket['decayed_helpful'] += weight

            elif etype == 'transition' and ev['prev_target_id'] == page_target:
                tb = co_nav_stats.setdefault(tid, {'sessions': set(), 'count': 0, 'weight': 0.0})
                tb['sessions'].add(shash)
                tb['count'] += 1
                tb['weight'] += weight

            elif etype == 'search' and ev['query_term']:
                q = ev['query_term']
                qb = query_stats.setdefault(q, {'sessions': set(), 'count': 0, 'weight': 0.0})
                qb['sessions'].add(shash)
                qb['count'] += 1
                qb['weight'] += weight

        items_out: dict[str, Any] = {}
        for tid, st in item_stats.items():
            if len(st['sessions']) < k_threshold:
                continue
            score = round(
                st['decayed_views'] + st['decayed_saves'] * 2.0 + st['decayed_helpful'] * 2.0,
                2,
            )
            if score >= max(8.0, k_threshold * 3.0):
                level, label = 'high', 'High peer activity'
            elif score >= max(3.5, k_threshold * 1.4):
                level, label = 'medium', 'Active this month'
            else:
                level, label = 'low', 'Growing interest'
            items_out[tid] = {
                'views': st['views'],
                'saves': st['saves'],
                'helpful': st['helpful'],
                'distinct_sessions': len(st['sessions']),
                'score': score,
                'level': level,
                'label': label,
            }

        co_nav_out = []
        for tid, st in co_nav_stats.items():
            if len(st['sessions']) < k_threshold or tid not in self.targets:
                continue
            meta = self.targets[tid]
            co_nav_out.append({
                'target_id': tid,
                'label': meta['title'],
                'url': meta['url'],
                'count': len(st['sessions']),
                '_weight': st['weight'],
            })
        co_nav_out.sort(key=lambda x: (-x['_weight'], -x['count'], x['label']))
        for row in co_nav_out:
            row.pop('_weight', None)

        trending_out = [
            {'query': q, 'count': len(st['sessions']), '_weight': st['weight']}
            for q, st in query_stats.items()
            if len(st['sessions']) >= k_threshold
        ]
        trending_out.sort(key=lambda x: (-x['_weight'], -x['count'], x['query']))
        for row in trending_out:
            row.pop('_weight', None)

        # Aggregate course freshness alerts
        grouped_flags: dict[str, dict[str, Any]] = {}
        for f in flags_rows:
            tid = f['target_id']
            grp = grouped_flags.setdefault(
                tid,
                {
                    'target_id': tid,
                    'sessions': set(),
                    'count': 0,
                    'confirmed': False,
                    'reasons': [],
                    'admin_note': '',
                },
            )
            grp['sessions'].add(f['session_hash'])
            grp['count'] += 1
            if f['status'] == 'confirmed':
                grp['confirmed'] = True
                if f['admin_note'] and not grp['admin_note']:
                    grp['admin_note'] = f['admin_note']
            rlabel = REASON_LABELS.get(f['reason'], f['reason'])
            if rlabel not in grp['reasons']:
                grp['reasons'].append(rlabel)

        flag_alerts_out: dict[str, Any] = {}
        for tid, grp in grouped_flags.items():
            if grp['confirmed'] or len(grp['sessions']) >= flag_threshold:
                flag_alerts_out[tid] = {
                    'target_id': tid,
                    'count': len(grp['sessions']),
                    'status': 'confirmed' if grp['confirmed'] else 'open',
                    'reason_summary': '; '.join(grp['reasons'][:2]),
                    'admin_note': grp['admin_note'],
                    'is_demo': False,
                }

        tips_out = []
        for t in tips_rows:
            meta = self.targets.get(t['target_id'])
            if not meta:
                continue
            if t['target_id'] == page_target or meta.get('page') == norm_page:
                tips_out.append({
                    'id': t['id'],
                    'target_id': t['target_id'],
                    'target_label': meta['title'],
                    'cohort': t['cohort'],
                    'author_role': t['author_role'],
                    'body': t['body'],
                    'is_demo': False,
                })

        return {
            'mode': 'live',
            'is_demo': False,
            'page': norm_page,
            'cohort': norm_cohort,
            'k_threshold': k_threshold,
            'flag_threshold': flag_threshold,
            'items': items_out,
            'co_navigation': co_nav_out[:4],
            'trending_queries': trending_out[:6],
            'flag_alerts': flag_alerts_out,
            'peer_tips': tips_out[:6],
        }

    def get_admin_overview(self) -> dict[str, Any]:
        with self._lock:
            event_counts = self._fetchall(
                'SELECT event_type, COUNT(*) AS cnt FROM social_events GROUP BY event_type ORDER BY cnt DESC'
            )
            cohort_counts = self._fetchall(
                'SELECT cohort, COUNT(*) AS cnt FROM social_events GROUP BY cohort ORDER BY cnt DESC'
            )
            top_targets = self._fetchall(
                '''SELECT target_id, COUNT(*) AS cnt, COUNT(DISTINCT session_hash) AS uniq
                   FROM social_events
                   GROUP BY target_id
                   ORDER BY cnt DESC, uniq DESC
                   LIMIT 15'''
            )
            flags = self._fetchall(
                '''SELECT id, target_id, reason, details, cohort, status, admin_note, created_at, reviewed_at
                   FROM course_freshness_flags
                   ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'confirmed' THEN 1 ELSE 2 END, created_at DESC
                   LIMIT 100'''
            )
            tips = self._fetchall(
                '''SELECT id, target_id, cohort, author_role, body, status, created_at, reviewed_at
                   FROM peer_tips
                   ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, created_at DESC
                   LIMIT 100'''
            )

        for t in top_targets:
            meta = self.targets.get(t['target_id'], {})
            t['label'] = meta.get('title', t['target_id'])
            t['url'] = meta.get('url', '')
        for f in flags:
            meta = self.targets.get(f['target_id'], {})
            f['label'] = meta.get('title', f['target_id'])
            f['reason_label'] = REASON_LABELS.get(f['reason'], f['reason'])
        for tip in tips:
            meta = self.targets.get(tip['target_id'], {})
            tip['target_label'] = meta.get('title', tip['target_id'])

        return {
            'backend': self.backend,
            'total_events': sum(r['cnt'] for r in event_counts),
            'events_by_type': event_counts,
            'events_by_cohort': cohort_counts,
            'top_targets': top_targets,
            'flags': flags,
            'tips': tips,
        }

    def moderate_flag(self, flag_id: int, action: str, admin_note: str = '') -> dict[str, Any]:
        if action not in {'confirm', 'dismiss', 'reopen'}:
            raise ValueError(f'Invalid flag action: {action}')
        status_map = {'confirm': 'confirmed', 'dismiss': 'dismissed', 'reopen': 'open'}
        new_status = status_map[action]
        clean_note = clean_plain_text(admin_note, 280)
        ts = time.time()

        with self._lock:
            existing = self._fetchone(
                'SELECT id FROM course_freshness_flags WHERE id = ?', (flag_id,)
            )
            if not existing:
                raise KeyError(f'Flag {flag_id} not found')
            cur = self._exec(
                '''UPDATE course_freshness_flags
                   SET status = ?, admin_note = ?, reviewed_at = ?
                   WHERE id = ?''',
                (new_status, clean_note, ts, flag_id),
            )
            cur.close()
            if self.backend == 'sqlite':
                self._conn.commit()
        return {'ok': True, 'id': flag_id, 'status': new_status, 'admin_note': clean_note}

    def moderate_tip(self, tip_id: int, action: str) -> dict[str, Any]:
        if action not in {'approve', 'reject', 'pending'}:
            raise ValueError(f'Invalid tip action: {action}')
        status_map = {'approve': 'approved', 'reject': 'rejected', 'pending': 'pending'}
        new_status = status_map[action]
        ts = time.time()

        with self._lock:
            existing = self._fetchone('SELECT id FROM peer_tips WHERE id = ?', (tip_id,))
            if not existing:
                raise KeyError(f'Tip {tip_id} not found')
            cur = self._exec(
                'UPDATE peer_tips SET status = ?, reviewed_at = ? WHERE id = ?',
                (new_status, ts, tip_id),
            )
            cur.close()
            if self.backend == 'sqlite':
                self._conn.commit()
        return {'ok': True, 'id': tip_id, 'status': new_status}
