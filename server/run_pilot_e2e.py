#!/usr/bin/env python3
"""Run the live FastAPI + Headless Chromium social navigation E2E suite (and optional screenshots)."""
from __future__ import annotations

import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / 'tests/e2e'))
import run_e2e  # noqa: E402


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def main() -> int:
    chromium_bin = run_e2e.find_chromium_binary()
    node_bin = run_e2e.find_node_binary()
    assert chromium_bin, 'Chromium binary not found'
    assert node_bin, 'Node binary not found'

    port = free_port()
    admin_token = 'pilot-test-secret'
    tmp_dir = pathlib.Path(tempfile.mkdtemp(prefix='isp_social_e2e_'))
    db_path = tmp_dir / 'pilot_e2e.db'
    profile_dir = tmp_dir / 'profile'
    profile_dir.mkdir(mode=0o700)
    stderr_log = tmp_dir / 'chromium.stderr.log'
    stderr_fp = open(stderr_log, 'wb')

    env = os.environ.copy()
    env.update({
        'PYTHONPATH': str(REPO_ROOT),
        'DATABASE_URL': '',
        'ADMIN_TOKEN': admin_token,
        'SOCIAL_K_THRESHOLD': '3',
        'SOCIAL_FLAG_THRESHOLD': '2',
        'SOCIAL_RATE_LIMIT': '1000',
    })

    # Launch uvicorn against a dedicated temp SQLite store using a small launcher snippet
    uvicorn_code = (
        'import os, uvicorn; '
        'from server.store import SocialStore; '
        'from server.app import create_app; '
        f'store = SocialStore(database_url="", sqlite_path={str(db_path)!r}, hash_salt="e2e-salt"); '
        f'app = create_app(store=store, admin_token={admin_token!r}, k_threshold=3, flag_threshold=2, rate_limit_per_min=1000); '
        f'uvicorn.run(app, host="127.0.0.1", port={port}, log_level="warning")'
    )
    server_proc = subprocess.Popen(
        [sys.executable, '-c', uvicorn_code],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )

    chromium_proc = subprocess.Popen(
        [
            chromium_bin,
            '--headless=new',
            '--remote-debugging-port=0',
            f'--user-data-dir={profile_dir}',
            '--no-sandbox',
            '--disable-gpu',
            '--disable-dev-shm-usage',
            '--no-first-run',
            '--no-default-browser-check',
            '--disable-extensions',
            '--disable-background-networking',
            '--disable-sync',
            '--mute-audio',
            'about:blank',
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=stderr_fp,
        start_new_session=True,
    )

    try:
        # Wait for FastAPI health endpoint
        health_url = f'http://127.0.0.1:{port}/api/social/health'
        for _ in range(60):
            try:
                with urllib.request.urlopen(health_url, timeout=1) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.2)
        else:
            out = server_proc.stdout.read().decode('utf-8', errors='replace') if server_proc.stdout else ''
            raise RuntimeError(f'FastAPI pilot server failed to boot:\n{out}')

        ws_url = run_e2e.discover_ws_url(chromium_proc, profile_dir, stderr_log, timeout_s=15.0)
        test_env = os.environ.copy()
        test_env.update({
            'E2E_WS_URL': ws_url,
            'E2E_BASE_URL': f'http://127.0.0.1:{port}',
            'E2E_SUBPATH_URL': f'http://127.0.0.1:{port}/ISP-Website-Redesign',
            'E2E_SITE_DIR': str(REPO_ROOT / 'redesign/dist'),
            'E2E_REPO_ROOT': str(REPO_ROOT),
            'E2E_ADMIN_TOKEN': admin_token,
        })
        if '--screenshots' in sys.argv:
            test_env['E2E_SHOT_DIR'] = str(REPO_ROOT / 'docs/screenshots/after-2026-12-03')

        res = subprocess.run(
            [
                node_bin,
                '--test',
                '--experimental-test-isolation=none',
                '--test-concurrency=1',
                '--test-reporter=spec',
                str(REPO_ROOT / 'tests/e2e/social_nav_pilot.test.mjs'),
            ],
            env=test_env,
            cwd=str(REPO_ROOT),
        )
        return res.returncode
    finally:
        chromium_proc.terminate()
        server_proc.terminate()
        for p in (chromium_proc, server_proc):
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        stderr_fp.close()


if __name__ == '__main__':
    sys.exit(main())
