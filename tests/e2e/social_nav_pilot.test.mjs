/**
 * Live FastAPI + Headless Chromium E2E tests for the social-nav-pilot branch.
 * Tests all 6 social navigation feature groups, k-anonymity, Demo Mode,
 * moderation workflow (/admin/social), privacy opt-out, WCAG AA contrast, and 320px responsiveness.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { after, before, describe, test } from 'node:test';
import { connectBrowser } from './lib/cdp.mjs';
import {
  auditPageContrast,
  auditPageStructure,
  checkNoHorizontalOverflow,
  pageUrl,
  withPage,
} from './lib/helpers.mjs';

const ADMIN_TOKEN = process.env.E2E_ADMIN_TOKEN || 'pilot-test-secret';
const SHOT_DIR = process.env.E2E_SHOT_DIR || '';

function assertZeroRuntimeErrors(page, contextLabel) {
  assert.equal(
    page.localFailedRequests.length,
    0,
    `Unexpected local HTTP/network failures on ${contextLabel}: ${JSON.stringify(page.localFailedRequests)}`
  );
  assert.equal(
    page.pageErrors.length,
    0,
    `Unexpected uncaught page errors on ${contextLabel}: ${JSON.stringify(page.pageErrors)}`
  );
  assert.equal(
    page.consoleErrors.length,
    0,
    `Unexpected console errors on ${contextLabel}: ${JSON.stringify(page.consoleErrors)}`
  );
}

async function saveShot(page, name, fullPage = false) {
  if (!SHOT_DIR) return;
  fs.mkdirSync(SHOT_DIR, { recursive: true });
  await page._settleFrames(2);
  if (fullPage) {
    const m = await page.evaluate(() => ({
      width: window.innerWidth,
      height: Math.min(16000, Math.max(window.innerHeight, document.documentElement.scrollHeight)),
    }));
    const res = await page.send('Page.captureScreenshot', {
      format: 'png',
      fromSurface: true,
      captureBeyondViewport: true,
      clip: { x: 0, y: 0, width: m.width, height: m.height, scale: 1 },
    });
    fs.writeFileSync(path.join(SHOT_DIR, name), Buffer.from(res.data, 'base64'));
  } else {
    const res = await page.send('Page.captureScreenshot', {
      format: 'png',
      fromSurface: true,
    });
    fs.writeFileSync(path.join(SHOT_DIR, name), Buffer.from(res.data, 'base64'));
  }
}

async function seedEvent(payload, headers = {}) {
  const resp = await fetch(pageUrl('api/social/event'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...headers },
    body: JSON.stringify(payload),
  });
  assert.equal(resp.status, 200);
  return await resp.json();
}

describe('Social Navigation Replit Pilot E2E', () => {
  let browser;

  before(async () => {
    browser = await connectBrowser(process.env.E2E_WS_URL);
  });

  after(async () => {
    if (browser) await browser.close();
  });

  test('SN-01: Live server injects social-api-base meta, renders cohort bar, and keeps skip-link Tab #1', async () => {
    await withPage(browser, { width: 1440, height: 900 }, async (page) => {
      const nav = await page.goto(pageUrl('index.html'));
      assert.equal(nav.status, 200);
      assertZeroRuntimeErrors(page, 'index.html');

      await page.waitFor(() => {
        const shell = document.getElementById('social-pilot-shell');
        return Boolean(shell && !shell.hidden);
      }, { timeoutMs: 4000 });

      const metaContent = await page.evaluate(() => {
        const m = document.querySelector('meta[name="social-api-base"]');
        return m ? m.getAttribute('content') : '';
      });
      assert.equal(metaContent, '/api/social');

      await page.pressKey('Tab');
      const skipFocused = await page.evaluate(() => {
        const el = document.activeElement;
        return Boolean(el && el.classList.contains('skip'));
      });
      assert.equal(skipFocused, true, 'First Tab press must still focus Skip to main content');
    });
  });

  test('SN-02: k-anonymity suppresses <3 sessions and reveals >=3 footprints, co-navigation trails, and trending searches', async () => {
    // Seed 2 distinct sessions for ISSP 2071 (still below k=3)
    for (const s of ['k1', 'k2']) {
      await seedEvent({ event_type: 'view', target_id: 'course:issp-2071', cohort: 'ms', session_id: s });
    }
    const belowResp = await fetch(pageUrl('api/social/signals?page=courses&cohort=ms'));
    const belowData = await belowResp.json();
    assert.equal(Boolean(belowData.items['course:issp-2071']), false, 'Count < k=3 must remain suppressed');

    // Add 3rd session + additional MS signals meeting k=3
    await seedEvent({ event_type: 'save', target_id: 'course:issp-2071', cohort: 'ms', session_id: 'k3' });
    for (const s of ['k1', 'k2', 'k3']) {
      await seedEvent({ event_type: 'save', target_id: 'course:infsci-2440', cohort: 'ms', session_id: s });
      await seedEvent({ event_type: 'view', target_id: 'course:infsci-2440', cohort: 'ms', session_id: s });
      await seedEvent({ event_type: 'expand', target_id: 'guide:registration', cohort: 'ms', session_id: s });
      await seedEvent({ event_type: 'view', target_id: 'person:peter-brusilovsky', cohort: 'ms', session_id: s });
      await seedEvent({ event_type: 'search', target_id: 'page:search', query_term: 'ISSP 2071', cohort: 'ms', session_id: s });
      await seedEvent({ event_type: 'search', target_id: 'page:search', query_term: 'permission number', cohort: 'ms', session_id: s });
      await seedEvent({
        event_type: 'transition',
        prev_target_id: 'page:index',
        target_id: 'page:courses',
        cohort: 'ms',
        session_id: s,
      });
    }

    await withPage(browser, { width: 1440, height: 900 }, async (page) => {
      await page.goto(pageUrl('index.html?cohort=ms'));
      await page.waitFor(
        () => Boolean(document.querySelector('#social-insights-band .social-trail-link')),
        { timeoutMs: 4000, message: 'Expected co-navigation trail on index.html once >=3 transitions exist' }
      );
      await saveShot(page, '01-home-live-pilot-desktop-1440.png', true);

      // Verify courses.html displays peer meters and sorts by peer score
      await page.goto(pageUrl('courses.html?cohort=ms&sort=popular'));
      await page.waitFor(
        () => Boolean(document.querySelector('#course-table .social-meter-badge')),
        { timeoutMs: 4000, message: 'Expected peer meter badge on courses.html' }
      );
      const topCode = await page.evaluate(() => {
        const firstRow = document.querySelector('#course-table tbody tr.course-row');
        return firstRow ? firstRow.dataset.courseCode : '';
      });
      assert.equal(topCode, 'INFSCI 2440', 'Most explored course should sort first');

      // Verify trending search chips appear on search.html and populate search when clicked
      await page.goto(pageUrl('search.html?cohort=ms'));
      await page.waitFor(
        () => document.querySelectorAll('#search-page-trending .social-trending-chip').length >= 2,
        { timeoutMs: 4000 }
      );
      await saveShot(page, '07-search-trending-chips-desktop-1440.png', false);
      await page.click('#search-page-trending .social-trending-chip');
      const searchVal = await page.evaluate(() => document.getElementById('search-page-input').value);
      assert.ok(searchVal.length > 0, 'Clicking trending chip should populate search input');
    });
  });

  test('SN-03 & SN-04: Cohort switching scopes cues and Faculty Explorer topic chips show structural cross-links', async () => {
    await withPage(browser, { width: 1440, height: 900 }, async (page) => {
      await page.goto(pageUrl('people.html'));
      await page.click('.social-cohort-btn[data-cohort="ms"]');
      const msPressed = await page.evaluate(() =>
        document.querySelector('.social-cohort-btn[data-cohort="ms"]').getAttribute('aria-pressed')
      );
      assert.equal(msPressed, 'true');

      // Click curated research topic chip -> verify structural cross-links appear
      await page.click('.topic-chip[data-topic-chip="Machine learning and reasoning"]');
      await page.waitFor(() => {
        const box = document.getElementById('topic-cross-links');
        return Boolean(box && !box.hidden && box.querySelectorAll('a').length >= 2);
      }, { timeoutMs: 4000 });

      const links = await page.evaluate(() =>
        [...document.querySelectorAll('#topic-cross-links a')].map((a) => a.getAttribute('href'))
      );
      assert.ok(links.some((h) => h.includes('research--machine-learning-and-decision-making-group.html')));
      assert.ok(links.some((h) => h.includes('courses.html?q=')));
      await saveShot(page, '06-people-social-crosslinks-desktop-1440.png', false);
    });
  });

  test('SN-05: Resources helpfulness votes, My ISP Plan shortlist FAB/modal focus trap, and ?plan= sharing', async () => {
    await withPage(browser, { width: 1440, height: 900 }, async (page) => {
      await page.goto(pageUrl('resources.html?cohort=ms'));
      await page.waitFor(
        () => Boolean(document.querySelector('details#registration .social-helpful-btn')),
        { timeoutMs: 4000 }
      );
      await page.click('details#registration .social-helpful-btn');
      const helpfulState = await page.evaluate(() => {
        const b = document.querySelector('details#registration .social-helpful-btn');
        return { pressed: b.getAttribute('aria-pressed'), text: b.textContent };
      });
      assert.equal(helpfulState.pressed, 'true');
      assert.match(helpfulState.text, /Helpful \(1\)/);
      await saveShot(page, '05-resources-guides-helpful-desktop-1440.png', false);

      // Save guide to plan -> verify FAB appears -> open modal -> verify Tab trap & Escape
      await page.click('details#registration .social-save-btn');
      await page.waitFor(() => {
        const fab = document.getElementById('social-plan-fab');
        return Boolean(fab && !fab.hidden);
      }, { timeoutMs: 3000 });

      await page.click('#social-plan-open');
      await page.waitFor(() => !document.getElementById('social-plan-dialog').hidden, { timeoutMs: 3000 });
      for (let i = 0; i < 6; i++) {
        await page.pressKey('Tab');
        const inside = await page.evaluate(() =>
          document.getElementById('social-plan-dialog').contains(document.activeElement)
        );
        assert.equal(inside, true, 'Tab must stay trapped inside My ISP Plan modal');
      }
      await saveShot(page, '08-shortlist-my-isp-plan-modal-1440.png', false);
      await page.pressKey('Escape');
      await page.waitFor(() => document.getElementById('social-plan-dialog').hidden, { timeoutMs: 3000 });

      // Import via shared ?plan= URL
      await page.goto(pageUrl('index.html?plan=course:issp-2071,person:peter-brusilovsky'));
      await page.waitFor(
        () => Number(document.getElementById('social-plan-count').textContent) >= 2,
        { timeoutMs: 3000 }
      );
    });
  });

  test('SN-06: Course freshness flag & pending peer tip -> /admin/social moderation -> surfaced live on courses.html', async () => {
    await withPage(browser, { width: 1440, height: 900 }, async (page) => {
      await page.goto(pageUrl('courses.html?cohort=ms'));
      await page.waitFor(
        () => Boolean(document.querySelector('#course-issp-2180 .social-flag-btn')),
        { timeoutMs: 4000 }
      );

      // Submit course flag via modal
      await page.click('#course-issp-2180 .social-flag-btn');
      await page.waitFor(() => !document.getElementById('social-flag-dialog').hidden, { timeoutMs: 3000 });
      await page.evaluate(() => {
        document.getElementById('social-flag-details').value = 'PeopleSoft lists PHD plan rule; confirm MS eligibility.';
      });
      await saveShot(page, '04-courses-flag-modal-desktop-1440.png', false);
      await page.click('#social-flag-form button[type="submit"]');
      await page.waitFor(
        () => !document.getElementById('social-flag-status').hidden,
        { timeoutMs: 4000 }
      );
      await page.pressKey('Escape');

      // Submit peer tip via modal -> verify hidden while pending
      await page.click('#social-open-tip-btn');
      await page.waitFor(() => !document.getElementById('social-tip-dialog').hidden, { timeoutMs: 3000 });
      await page.evaluate(() => {
        document.getElementById('social-tip-body').value = 'Verify your 5-digit PeopleSoft class number before sending an SCI permission request.';
      });
      await page.click('#social-tip-form button[type="submit"]');
      await page.waitFor(
        () => /queued/i.test(document.getElementById('social-tip-status').textContent || ''),
        { timeoutMs: 4000 }
      );
      await page.pressKey('Escape');

      // Open /admin/social -> sign in -> confirm flag & approve tip
      const adminNav = await page.goto(pageUrl('admin/social'));
      assert.equal(adminNav.status, 200);
      assertZeroRuntimeErrors(page, 'admin/social');
      await page.evaluate((tok) => {
        document.getElementById('admin-token-input').value = tok;
      }, ADMIN_TOKEN);
      await page.click('#admin-auth-form button[type="submit"]');
      await page.waitFor(
        () => !document.getElementById('admin-dashboard').hidden,
        { timeoutMs: 4000, message: 'Admin dashboard did not unlock' }
      );

      // Confirm flag + approve tip
      await page.evaluate(() => {
        const note = document.querySelector('#admin-flags-list input[type="text"]');
        if (note) note.value = 'Confirmed against 2026-2027 catalog review.';
      });
      await page.click('#admin-flags-list button.button');
      await page.waitFor(
        () => /CONFIRMED/i.test(document.getElementById('admin-flags-list').textContent || ''),
        { timeoutMs: 4000 }
      );
      await page.click('#admin-tips-list button.button');
      await page.waitFor(
        () => /APPROVED/i.test(document.getElementById('admin-tips-list').textContent || ''),
        { timeoutMs: 4000 }
      );
      await page.evaluate(() => window.scrollTo(0, 0));
      await saveShot(page, '09-admin-moderation-console-1440.png', true);

      // Verify live on courses.html
      await page.goto(pageUrl('courses.html?cohort=ms'));
      await page.waitFor(
        () => Boolean(document.querySelector('#course-issp-2180 .social-flag-alert')) &&
              Boolean(document.querySelector('.social-tips-list .social-tip-item')),
        { timeoutMs: 4000, message: 'Confirmed flag and approved tip should appear on courses.html' }
      );
      await page.evaluate(() => {
        const el = document.querySelector('#course-issp-2180');
        if (el) el.scrollIntoView({ behavior: 'instant', block: 'center' });
      });
      await saveShot(page, '03-courses-social-footprints-desktop-1440.png', false);
    });
  });

  test('SN-07 & SN-08: Demo Mode (?demo=1) & Footprints pause toggle never write live telemetry', async () => {
    const beforeOverview = await fetch(pageUrl('api/social/admin/overview'), {
      headers: { Authorization: `Bearer ${ADMIN_TOKEN}` },
    }).then((r) => r.json());

    await withPage(browser, { width: 1440, height: 900 }, async (page) => {
      await page.goto(pageUrl('index.html?demo=1'));
      await page.waitFor(
        () => !document.getElementById('social-demo-banner').hidden &&
              Boolean(document.querySelector('#social-insights-band .social-trail-link')),
        { timeoutMs: 4000 }
      );
      await saveShot(page, '02-home-demo-mode-desktop-1440.png', false);

      // Check WCAG contrast in Demo Mode (including banner!)
      const contrast = await auditPageContrast(page);
      assert.equal(contrast.ok, true, `Demo mode contrast violations: ${JSON.stringify(contrast.violations)} / ${JSON.stringify(contrast.goldOnLightViolations)}`);

      // Switch out of demo mode, pause footprints, then interact
      await page.click('#social-demo-exit');
      await page.waitFor(() => document.getElementById('social-demo-banner').hidden, { timeoutMs: 3000 });
      await page.click('#social-privacy-toggle');
      const paused = await page.evaluate(() =>
        document.getElementById('social-privacy-toggle').getAttribute('aria-pressed') === 'false'
      );
      assert.equal(paused, true);

      await page.goto(pageUrl('resources.html'));
      await page.click('details#aar .social-helpful-btn');
    });

    const afterOverview = await fetch(pageUrl('api/social/admin/overview'), {
      headers: { Authorization: `Bearer ${ADMIN_TOKEN}` },
    }).then((r) => r.json());
    assert.equal(
      afterOverview.total_events,
      beforeOverview.total_events,
      'Demo Mode and Paused Footprints must never write events to live database'
    );
  });

  test('SN-09: Mobile 375x812 & 320x568 zero horizontal overflow + WCAG AA structure across social pilot pages', async () => {
    for (const vp of [
      { width: 375, height: 812, shot: '10-mobile-courses-social-375.png', route: 'courses.html?demo=1' },
      { width: 320, height: 568, shot: '11-mobile-home-social-320.png', route: 'index.html?demo=1' },
    ]) {
      await withPage(browser, { width: vp.width, height: vp.height, mobile: true }, async (page) => {
        for (const route of ['index.html?demo=1', 'courses.html?demo=1', 'resources.html?demo=1', 'people.html?demo=1', 'funding.html?demo=1', 'search.html?demo=1']) {
          const nav = await page.goto(pageUrl(route));
          assert.equal(nav.status, 200);
          await page.waitFor(() => !document.getElementById('social-pilot-shell').hidden, { timeoutMs: 3000 });
          const ov = await checkNoHorizontalOverflow(page);
          assert.equal(ov.ok, true, `${route} overflowed at ${vp.width}px: ${JSON.stringify(ov)}`);
          const st = await auditPageStructure(page);
          assert.equal(st.ok, true, `${route} structure issue: ${JSON.stringify(st)}`);
          const cr = await auditPageContrast(page);
          assert.equal(cr.ok, true, `${route} contrast issue: ${JSON.stringify(cr)}`);
        }
        await page.goto(pageUrl(vp.route));
        await page.waitFor(() => !document.getElementById('social-demo-banner').hidden, { timeoutMs: 3000 });
        await saveShot(page, vp.shot, false);
      });
    }
  });
});
