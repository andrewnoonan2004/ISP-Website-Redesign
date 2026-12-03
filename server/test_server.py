"""Unit and integration tests for the FastAPI + dual SQLite/PostgreSQL social navigation server."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.app import create_app
from server.store import SocialStore, translate_qmark_sql

REPO_ROOT = Path(__file__).resolve().parents[1]


class SocialNavServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'test_social.db'
        self.store = SocialStore(
            database_url='',
            sqlite_path=self.db_path,
            hash_salt='unit-test-salt',
        )
        self.app = create_app(
            store=self.store,
            admin_token='secret-admin-token',
            k_threshold=3,
            flag_threshold=2,
            rate_limit_per_min=500,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_qmark_to_postgres_translation(self):
        sql = 'SELECT * FROM social_events WHERE cohort = ? AND created_at >= ?'
        self.assertEqual(
            translate_qmark_sql(sql, 'postgres'),
            'SELECT * FROM social_events WHERE cohort = %s AND created_at >= %s',
        )
        self.assertEqual(translate_qmark_sql(sql, 'sqlite'), sql)

    def test_health_and_html_api_base_injection_root_and_subpath(self):
        h = self.client.get('/api/social/health')
        self.assertEqual(h.status_code, 200)
        body = h.json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['backend'], 'sqlite')
        self.assertGreaterEqual(body['targets_count'], 270)

        root_html = self.client.get('/index.html')
        self.assertEqual(root_html.status_code, 200)
        self.assertIn('<meta name="social-api-base" content="/api/social">', root_html.text)

        sub_html = self.client.get('/ISP-Website-Redesign/courses.html')
        self.assertEqual(sub_html.status_code, 200)
        self.assertIn('<meta name="social-api-base" content="/ISP-Website-Redesign/api/social">', sub_html.text)

        admin_html = self.client.get('/admin/social')
        self.assertEqual(admin_html.status_code, 200)
        self.assertIn('href="/assets/styles.css"', admin_html.text)
        self.assertIn('href="/assets/social-nav.css"', admin_html.text)
        self.assertIn("'X-Admin-Token': tok", admin_html.text)

        admin_sub = self.client.get('/ISP-Website-Redesign/admin/social')
        self.assertEqual(admin_sub.status_code, 200)
        self.assertIn('href="/ISP-Website-Redesign/assets/styles.css"', admin_sub.text)

    def test_vercel_preview_without_live_configuration(self):
        with patch.dict(os.environ, {'VERCEL': '1'}, clear=True):
            app = create_app()
        self.addCleanup(app.state.store.close)
        with TestClient(app) as client:
            for prefix in ('', '/ISP-Website-Redesign'):
                with self.subTest(prefix=prefix):
                    root = client.get(f'{prefix}/')
                    self.assertEqual(root.status_code, 200)
                    self.assertIn('<meta name="social-api-base" content="">', root.text)
                    api = f'{prefix}/api/social'
                    self.assertEqual(client.get(f'{api}/health').json()['backend'], 'demo')
                    self.assertTrue(client.get(f'{api}/signals?mode=demo').json()['is_demo'])
                    self.assertEqual(client.get(f'{api}/signals').status_code, 503)
                    self.assertEqual(client.get(f'{prefix}/admin/social').status_code, 503)
                    self.assertEqual(client.post(f'{api}/event', json={
                        'event_type': 'view', 'target_id': 'page:index',
                    }).status_code, 503)

    def test_k_anonymity_suppression_reveal_cohorts_and_privacy_signals(self):
        # 1. Privacy DNT / Sec-GPC headers suppress recording
        r_dnt = self.client.post(
            '/api/social/event',
            json={'event_type': 'view', 'target_id': 'course:issp-2071', 'cohort': 'ms', 'session_id': 's1'},
            headers={'DNT': '1'},
        )
        self.assertEqual(r_dnt.status_code, 200)
        self.assertFalse(r_dnt.json()['recorded'])

        r_gpc = self.client.post(
            '/api/social/event',
            json={'event_type': 'view', 'target_id': 'course:issp-2071', 'cohort': 'ms', 'session_id': 's1'},
            headers={'Sec-GPC': '1'},
        )
        self.assertFalse(r_gpc.json()['recorded'])

        # 2. Below k=3 (2 distinct sessions), count MUST remain suppressed
        for sess in ('s1', 's2'):
            res = self.client.post(
                '/api/social/event',
                json={'event_type': 'view', 'target_id': 'course:issp-2071', 'cohort': 'ms', 'session_id': sess},
            )
            self.assertTrue(res.json()['recorded'])
        # Repeat from same session s1 must be deduplicated
        dup = self.client.post(
            '/api/social/event',
            json={'event_type': 'view', 'target_id': 'course:issp-2071', 'cohort': 'ms', 'session_id': 's1'},
        )
        self.assertFalse(dup.json()['recorded'])

        sig_below = self.client.get('/api/social/signals?page=courses&cohort=ms').json()
        self.assertNotIn('course:issp-2071', sig_below['items'])

        # 3. 3rd distinct session reaches k=3 -> revealed for ms and all, suppressed for phd
        self.client.post(
            '/api/social/event',
            json={'event_type': 'save', 'target_id': 'course:issp-2071', 'cohort': 'ms', 'session_id': 's3'},
        )
        sig_ms = self.client.get('/api/social/signals?page=courses&cohort=ms').json()
        self.assertIn('course:issp-2071', sig_ms['items'])
        self.assertEqual(sig_ms['items']['course:issp-2071']['distinct_sessions'], 3)
        self.assertEqual(sig_ms['items']['course:issp-2071']['saves'], 1)

        sig_phd = self.client.get('/api/social/signals?page=courses&cohort=phd').json()
        self.assertNotIn('course:issp-2071', sig_phd['items'])

        # 4. unsave removes active save cleanly
        self.client.post(
            '/api/social/event',
            json={'event_type': 'unsave', 'target_id': 'course:issp-2071', 'cohort': 'ms', 'session_id': 's3'},
        )
        sig_after_unsave = self.client.get('/api/social/signals?page=courses&cohort=ms').json()
        self.assertNotIn('course:issp-2071', sig_after_unsave['items'])

    def test_search_pii_allowlist_and_co_navigation_trails(self):
        # Arbitrary free-text query (potential PII) is never stored
        pii = self.client.post(
            '/api/social/event',
            json={'event_type': 'search', 'target_id': 'page:search', 'query_term': 'John Doe 412-555-0100', 'session_id': 's1'},
        )
        self.assertEqual(pii.status_code, 200)
        self.assertFalse(pii.json()['recorded'])
        self.assertEqual(pii.json()['reason'], 'query_not_allowlisted')

        # Canonical query across k=3 distinct sessions appears in trending_queries
        for sess in ('s1', 's2', 's3'):
            self.client.post(
                '/api/social/event',
                json={'event_type': 'search', 'target_id': 'page:search', 'query_term': 'pitt2pitt', 'cohort': 'ms', 'session_id': sess},
            )
            self.client.post(
                '/api/social/event',
                json={
                    'event_type': 'transition',
                    'prev_target_id': 'page:index',
                    'target_id': 'page:courses',
                    'cohort': 'ms',
                    'session_id': sess,
                },
            )

        sig = self.client.get('/api/social/signals?page=index&cohort=ms').json()
        self.assertEqual(sig['trending_queries'][0]['query'], 'Pitt2Pitt')
        self.assertEqual(sig['co_navigation'][0]['target_id'], 'page:courses')

    def test_flags_tips_moderation_and_admin_auth(self):
        # Unauthenticated admin overview rejected
        unauth = self.client.get('/api/social/admin/overview')
        self.assertEqual(unauth.status_code, 401)

        overview = self.client.get(
            '/api/social/admin/overview',
            headers={'X-Admin-Token': 'secret-admin-token'},
        )
        self.assertEqual(overview.status_code, 200)
        self.assertEqual(overview.json()['total_events'], 0)

        # Submit freshness flag (below threshold=2 until 2nd session or admin confirmation)
        f1 = self.client.post(
            '/api/social/flag',
            json={
                'target_id': 'course:issp-2180',
                'reason': 'prereq_changed',
                'details': 'PeopleSoft PLAN rule appears updated for MS.',
                'cohort': 'ms',
                'session_id': 's1',
            },
        )
        self.assertEqual(f1.status_code, 200)
        flag_id = f1.json()['id']

        sig_before = self.client.get('/api/social/signals?page=courses').json()
        self.assertNotIn('course:issp-2180', sig_before['flag_alerts'])

        # Admin confirms flag -> immediately surfaced with admin_note
        mod_f = self.client.post(
            f'/api/social/admin/flags/{flag_id}',
            json={'action': 'confirm', 'admin_note': 'Verified with SCI Records.'},
            headers={'Authorization': 'Bearer secret-admin-token'},
        )
        self.assertEqual(mod_f.status_code, 200)

        sig_after_flag = self.client.get('/api/social/signals?page=courses').json()
        self.assertIn('course:issp-2180', sig_after_flag['flag_alerts'])
        self.assertEqual(sig_after_flag['flag_alerts']['course:issp-2180']['status'], 'confirmed')

        # Submit peer tip -> stays hidden while pending -> visible once approved
        t1 = self.client.post(
            '/api/social/tip',
            json={
                'target_id': 'page:courses',
                'cohort': 'ms',
                'author_role': 'Current MS student',
                'body': 'Check PeopleSoft class numbers before sending your permission request email.',
                'session_id': 's2',
            },
        )
        self.assertEqual(t1.status_code, 200)
        tip_id = t1.json()['id']

        sig_pending = self.client.get('/api/social/signals?page=courses&cohort=ms').json()
        self.assertEqual(sig_pending['peer_tips'], [])

        self.client.post(
            f'/api/social/admin/tips/{tip_id}',
            json={'action': 'approve'},
            headers={'Authorization': 'Bearer secret-admin-token'},
        )
        sig_approved = self.client.get('/api/social/signals?page=courses&cohort=ms').json()
        self.assertEqual(len(sig_approved['peer_tips']), 1)
        self.assertIn('PeopleSoft class numbers', sig_approved['peer_tips'][0]['body'])

    def test_demo_mode_endpoint_returns_labeled_simulated_data(self):
        res = self.client.get('/api/social/signals?page=courses&cohort=ms&mode=demo')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['is_demo'])
        self.assertEqual(data['mode'], 'demo')
        self.assertIn('Simulated', data['notice'])
        self.assertGreaterEqual(len(data['trending_queries']), 3)


if __name__ == '__main__':
    unittest.main()
