/* Progressive Non-Static Social Navigation Controller for Pitt ISP Replit Pilot */
(() => {
  const apiMeta = document.querySelector('meta[name="social-api-base"]');
  const targetsMeta = document.querySelector('meta[name="social-targets"]');
  const demoMeta = document.querySelector('meta[name="social-demo-data"]');

  const API_BASE = (apiMeta ? apiMeta.getAttribute('content') || '' : '').trim();
  const TARGETS_URL = (targetsMeta ? targetsMeta.getAttribute('content') || '' : 'assets/social-targets.json').trim();
  const DEMO_URL = (demoMeta ? demoMeta.getAttribute('content') || '' : 'assets/social-demo.json').trim();

  const VALID_COHORTS = new Set(['all', 'prospective', 'ms', 'phd', 'researcher']);
  const STORAGE_KEYS = {
    cohort: 'isp_social_cohort_v1',
    plan: 'isp_social_plan_v1',
    visited: 'isp_social_visited_v1',
    optOut: 'isp_social_optout_v1',
    session: 'isp_social_session_v1',
    demo: 'isp_social_demo_v1',
    prevPage: 'isp_social_prev_page_v1',
    helpfulLocal: 'isp_social_helpful_v1',
  };

  const pilotShell = document.getElementById('social-pilot-shell');
  const demoBanner = document.getElementById('social-demo-banner');
  const demoToggleBtn = document.getElementById('social-demo-toggle');
  const demoExitBtn = document.getElementById('social-demo-exit');
  const privacyToggleBtn = document.getElementById('social-privacy-toggle');
  const cohortBtns = [...document.querySelectorAll('.social-cohort-btn[data-cohort]')];
  const planOpenBtn = document.getElementById('social-plan-open');
  const planCountEl = document.getElementById('social-plan-count');
  const planFab = document.getElementById('social-plan-fab');
  const planFabCountEl = document.getElementById('social-plan-fab-count');
  const announcer = document.getElementById('social-live-announcer');

  if (!pilotShell) return;

  function detectPageSlug() {
    const seg = window.location.pathname.split('/').pop() || 'index.html';
    const clean = seg.split('?')[0].split('#')[0].toLowerCase();
    if (!clean) return 'index';
    return clean.endsWith('.html') ? clean.slice(0, -5) : clean;
  }

  const PAGE_SLUG = detectPageSlug();
  const PAGE_TARGET_ID = `page:${PAGE_SLUG}`;

  function safeReadJson(store, key, fallback) {
    try {
      const raw = store.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function safeWriteJson(store, key, val) {
    try {
      store.setItem(key, JSON.stringify(val));
    } catch {
      // Ignore storage quota errors
    }
  }

  function getOrCreateSessionId() {
    try {
      let sid = window.sessionStorage.getItem(STORAGE_KEYS.session);
      if (!sid) {
        const bytes = new Uint8Array(12);
        if (window.crypto && window.crypto.getRandomValues) {
          window.crypto.getRandomValues(bytes);
          sid = [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');
        } else {
          sid = `${Date.now().toString(16)}${Math.random().toString(16).slice(2, 10)}`;
        }
        window.sessionStorage.setItem(STORAGE_KEYS.session, sid);
      }
      return sid;
    } catch {
      return 'ephemeral';
    }
  }

  const SESSION_ID = getOrCreateSessionId();

  function hasBrowserPrivacySignal() {
    return (
      navigator.globalPrivacyControl === true ||
      String(navigator.doNotTrack || '') === '1' ||
      String(window.doNotTrack || '') === '1'
    );
  }

  function isOptedOut() {
    if (hasBrowserPrivacySignal()) return true;
    try {
      return window.localStorage.getItem(STORAGE_KEYS.optOut) === '1';
    } catch {
      return false;
    }
  }

  function setOptOut(flag) {
    try {
      window.localStorage.setItem(STORAGE_KEYS.optOut, flag ? '1' : '0');
    } catch {
      // Ignore
    }
  }

  function getCohort() {
    const params = new URLSearchParams(window.location.search);
    const urlCohort = (params.get('cohort') || '').toLowerCase();
    if (VALID_COHORTS.has(urlCohort)) {
      try {
        window.localStorage.setItem(STORAGE_KEYS.cohort, urlCohort);
      } catch {}
      return urlCohort;
    }
    try {
      const saved = window.localStorage.getItem(STORAGE_KEYS.cohort) || 'all';
      return VALID_COHORTS.has(saved) ? saved : 'all';
    } catch {
      return 'all';
    }
  }

  function setCohort(next) {
    const val = VALID_COHORTS.has(next) ? next : 'all';
    try {
      window.localStorage.setItem(STORAGE_KEYS.cohort, val);
    } catch {}
    currentCohort = val;
    syncCohortUI();
  }

  function getInitialDemoMode() {
    const params = new URLSearchParams(window.location.search);
    if (params.get('demo') === '1') {
      try {
        window.sessionStorage.setItem(STORAGE_KEYS.demo, '1');
      } catch {}
      return true;
    }
    if (params.get('demo') === '0') {
      try {
        window.sessionStorage.setItem(STORAGE_KEYS.demo, '0');
      } catch {}
      return false;
    }
    try {
      return window.sessionStorage.getItem(STORAGE_KEYS.demo) === '1';
    } catch {
      return false;
    }
  }

  let currentCohort = getCohort();
  let isDemoMode = getInitialDemoMode();
  let targetsData = { targets: {}, topic_crosslinks: {}, allowed_queries: [] };
  let targetsPromise = null;
  let demoDataCache = null;
  let currentSignals = null;
  let activeModalInfo = null;

  function announce(msg) {
    if (announcer) {
      announcer.textContent = msg;
    }
  }

  function mkEl(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined) el.textContent = text;
    return el;
  }

  function getSavedPlan() {
    const arr = safeReadJson(window.localStorage, STORAGE_KEYS.plan, []);
    return Array.isArray(arr) ? arr.filter((x) => typeof x === 'string') : [];
  }

  function setSavedPlan(items) {
    const unique = [...new Set(items)];
    safeWriteJson(window.localStorage, STORAGE_KEYS.plan, unique);
    updatePlanCount();
    syncSaveButtons();
    return unique;
  }

  function getVisitedMap() {
    const obj = safeReadJson(window.localStorage, STORAGE_KEYS.visited, {});
    return obj && typeof obj === 'object' ? obj : {};
  }

  function markVisited(targetId) {
    const map = getVisitedMap();
    if (!map[targetId]) {
      map[targetId] = Date.now();
      safeWriteJson(window.localStorage, STORAGE_KEYS.visited, map);
    }
  }

  function getHelpfulLocalMap() {
    const obj = safeReadJson(window.localStorage, STORAGE_KEYS.helpfulLocal, {});
    return obj && typeof obj === 'object' ? obj : {};
  }

  function markHelpfulLocal(targetId) {
    const map = getHelpfulLocalMap();
    map[targetId] = true;
    safeWriteJson(window.localStorage, STORAGE_KEYS.helpfulLocal, map);
  }

  function updatePlanCount() {
    const count = getSavedPlan().length;
    if (planCountEl) planCountEl.textContent = String(count);
    if (planFabCountEl) planFabCountEl.textContent = String(count);
    if (planFab) planFab.hidden = count === 0;
  }

  async function loadTargets() {
    if (targetsPromise) return targetsPromise;
    targetsPromise = fetch(TARGETS_URL)
      .then((r) => (r.ok ? r.json() : targetsData))
      .then((data) => {
        if (data && data.targets) targetsData = data;
        return targetsData;
      })
      .catch(() => targetsData);
    return targetsPromise;
  }

  async function loadDemoStatic(pageSlug, cohort) {
    if (!demoDataCache) {
      const resp = await fetch(DEMO_URL);
      demoDataCache = await resp.json();
    }
    const allBucket = (demoDataCache.cohorts && demoDataCache.cohorts.all) || {};
    const cBucket = (demoDataCache.cohorts && demoDataCache.cohorts[cohort]) || {};
    const mergedItems = { ...(allBucket.items || {}) };
    if (cohort !== 'all' && cBucket.items) {
      Object.assign(mergedItems, cBucket.items);
    }
    const coNav =
      (cBucket.co_navigation && cBucket.co_navigation[pageSlug]) ||
      (allBucket.co_navigation && allBucket.co_navigation[pageSlug]) ||
      (allBucket.co_navigation && allBucket.co_navigation.index) ||
      [];
    const trending = cBucket.trending_queries || allBucket.trending_queries || [];
    const pageTarget = `page:${pageSlug}`;
    const tips = (demoDataCache.peer_tips || []).filter(
      (t) => t.target_id === pageTarget && (cohort === 'all' || t.cohort === cohort || t.cohort === 'all')
    );
    return {
      mode: 'demo',
      is_demo: true,
      notice: demoDataCache.notice || 'Simulated usability-pilot dataset',
      page: pageSlug,
      cohort,
      items: mergedItems,
      co_navigation: coNav.slice(0, 4),
      trending_queries: trending.slice(0, 6),
      flag_alerts: demoDataCache.flag_alerts || {},
      peer_tips: tips,
    };
  }

  async function fetchSignals() {
    const mode = isDemoMode ? 'demo' : 'live';
    if (API_BASE) {
      try {
        const url = `${API_BASE}/signals?page=${encodeURIComponent(PAGE_SLUG)}&cohort=${encodeURIComponent(currentCohort)}&mode=${mode}`;
        const resp = await fetch(url);
        if (resp.ok) {
          return await resp.json();
        }
      } catch {
        // Fallback cleanly if API is temporarily unreachable
      }
    }
    if (isDemoMode) {
      try {
        return await loadDemoStatic(PAGE_SLUG, currentCohort);
      } catch {
        return null;
      }
    }
    return null;
  }

  function sendBeaconEvent(payload) {
    if (!API_BASE || isDemoMode || isOptedOut()) return;
    const body = JSON.stringify({
      ...payload,
      cohort: currentCohort,
      session_id: SESSION_ID,
    });
    const url = `${API_BASE}/event`;
    try {
      fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Social-Session': SESSION_ID,
        },
        body,
        keepalive: true,
      }).catch(() => {});
    } catch {
      // Never throw on telemetry
    }
  }

  function syncCohortUI() {
    cohortBtns.forEach((btn) => {
      const active = btn.dataset.cohort === currentCohort;
      btn.setAttribute('aria-pressed', String(active));
    });
  }

  function syncDemoUI() {
    if (demoToggleBtn) {
      demoToggleBtn.setAttribute('aria-pressed', String(isDemoMode));
      demoToggleBtn.textContent = isDemoMode ? 'Demo mode: On' : 'Demo mode: Off';
    }
    if (demoBanner) {
      demoBanner.hidden = !isDemoMode;
    }
  }

  function syncPrivacyUI() {
    if (!privacyToggleBtn) return;
    const gpc = hasBrowserPrivacySignal();
    const optedOut = isOptedOut();
    privacyToggleBtn.setAttribute('aria-pressed', String(!optedOut));
    if (gpc) {
      privacyToggleBtn.textContent = 'Footprints: Paused (GPC/DNT)';
      privacyToggleBtn.disabled = true;
    } else {
      privacyToggleBtn.disabled = false;
      privacyToggleBtn.textContent = optedOut ? 'Footprints: Paused' : 'Footprints: On';
    }
  }

  // ---------------------------------------------------------------------------
  // Accessible Focus-Trapped Modals (Plan, Flag, Tip)
  // ---------------------------------------------------------------------------
  function getFocusable(dialogEl) {
    return [
      ...dialogEl.querySelectorAll(
        'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
      ),
    ].filter((el) => !el.hidden && !el.closest('[hidden]') && getComputedStyle(el).display !== 'none');
  }

  function openModal(backdropId, dialogId, triggerEl, onAfterOpen) {
    closeActiveModal();
    const backdrop = document.getElementById(backdropId);
    const dialog = document.getElementById(dialogId);
    if (!backdrop || !dialog) return;
    activeModalInfo = {
      backdrop,
      dialog,
      trigger: triggerEl || document.activeElement,
    };
    backdrop.hidden = false;
    dialog.hidden = false;
    document.body.classList.add('search-modal-open');
    if (onAfterOpen) onAfterOpen(dialog);
    const focusables = getFocusable(dialog);
    if (focusables.length) focusables[0].focus();
    else dialog.focus();
  }

  function closeActiveModal() {
    if (!activeModalInfo) return;
    const { backdrop, dialog, trigger } = activeModalInfo;
    backdrop.hidden = true;
    dialog.hidden = true;
    document.body.classList.remove('search-modal-open');
    activeModalInfo = null;
    if (trigger && document.contains(trigger) && typeof trigger.focus === 'function') {
      trigger.focus();
    }
  }

  document.addEventListener('keydown', (event) => {
    if (!activeModalInfo) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      closeActiveModal();
      return;
    }
    if (event.key === 'Tab') {
      const focusables = getFocusable(activeModalInfo.dialog);
      if (!focusables.length) {
        event.preventDefault();
        activeModalInfo.dialog.focus();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && (!activeModalInfo.dialog.contains(document.activeElement) || document.activeElement === first)) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (!activeModalInfo.dialog.contains(document.activeElement) || document.activeElement === last)) {
        event.preventDefault();
        first.focus();
      }
    }
  });

  ['social-plan-backdrop', 'social-flag-backdrop', 'social-tip-backdrop'].forEach((bid) => {
    const bd = document.getElementById(bid);
    if (bd) {
      bd.addEventListener('click', (e) => {
        if (e.target === bd) closeActiveModal();
      });
    }
  });
  ['social-plan-close', 'social-flag-close', 'social-flag-cancel', 'social-tip-close', 'social-tip-cancel'].forEach((cid) => {
    const btn = document.getElementById(cid);
    if (btn) btn.addEventListener('click', closeActiveModal);
  });

  // ---------------------------------------------------------------------------
  // My ISP Plan Shortlist Modal & Shareable Link
  // ---------------------------------------------------------------------------
  async function renderPlanModal() {
    await loadTargets();
    const listEl = document.getElementById('social-plan-list');
    const statusEl = document.getElementById('social-plan-status');
    if (!listEl || !statusEl) return;
    const saved = getSavedPlan();
    listEl.replaceChildren();
    if (!saved.length) {
      statusEl.textContent = 'No saved items yet. Use "Save to plan" buttons on courses, faculty, funding, or student guides.';
      return;
    }
    statusEl.textContent = `${saved.length} saved ${saved.length === 1 ? 'item' : 'items'} in My ISP Plan.`;
    for (const tid of saved) {
      const meta = targetsData.targets[tid] || { title: tid, url: 'index.html', kind: 'item' };
      const li = mkEl('li', 'social-plan-item');
      const info = mkEl('div', 'social-plan-item-info');
      info.append(mkEl('span', 'social-plan-item-kind', meta.kind || 'item'));
      const a = mkEl('a', '', meta.title || tid);
      a.href = meta.url || 'index.html';
      a.addEventListener('click', () => closeActiveModal());
      info.append(a);
      const rmBtn = mkEl('button', 'social-action-btn', 'Remove');
      rmBtn.type = 'button';
      rmBtn.setAttribute('aria-label', `Remove ${meta.title || tid} from My ISP Plan`);
      rmBtn.addEventListener('click', () => {
        toggleSaveTarget(tid, rmBtn);
        renderPlanModal();
      });
      li.append(info, rmBtn);
      listEl.append(li);
    }
  }

  function toggleSaveTarget(targetId, btnEl) {
    const saved = getSavedPlan();
    const exists = saved.includes(targetId);
    const next = exists ? saved.filter((id) => id !== targetId) : [...saved, targetId];
    setSavedPlan(next);
    sendBeaconEvent({
      event_type: exists ? 'unsave' : 'save',
      target_id: targetId,
    });
    const meta = targetsData.targets[targetId];
    const label = meta ? meta.title : targetId;
    announce(exists ? `Removed ${label} from My ISP Plan.` : `Saved ${label} to My ISP Plan.`);
    if (btnEl && btnEl.classList.contains('social-save-btn')) {
      btnEl.focus();
    }
  }

  function syncSaveButtons() {
    const savedSet = new Set(getSavedPlan());
    document.querySelectorAll('.social-save-btn[data-target-id]').forEach((btn) => {
      const tid = btn.dataset.targetId || '';
      const active = savedSet.has(tid);
      btn.setAttribute('aria-pressed', String(active));
      btn.textContent = active ? '✓ Saved in plan' : '+ Save to plan';
    });
  }

  if (planOpenBtn) {
    planOpenBtn.addEventListener('click', () => {
      openModal('social-plan-backdrop', 'social-plan-dialog', planOpenBtn, () => {
        renderPlanModal();
      });
    });
  }
  if (planFab) {
    planFab.addEventListener('click', () => {
      openModal('social-plan-backdrop', 'social-plan-dialog', planFab, () => {
        renderPlanModal();
      });
    });
  }

  const copyPlanBtn = document.getElementById('social-plan-copy');
  if (copyPlanBtn) {
    copyPlanBtn.addEventListener('click', async () => {
      const saved = getSavedPlan();
      const statusEl = document.getElementById('social-plan-status');
      if (!saved.length) {
        if (statusEl) statusEl.textContent = 'Save at least one item before copying a plan link.';
        return;
      }
      const u = new URL(window.location.href);
      u.searchParams.set('plan', saved.join(','));
      const shareUrl = u.toString();
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(shareUrl);
        }
        if (statusEl) statusEl.textContent = `Copied shareable link (${saved.length} items): ${shareUrl}`;
      } catch {
        if (statusEl) statusEl.textContent = `Shareable link: ${shareUrl}`;
      }
    });
  }

  const clearPlanBtn = document.getElementById('social-plan-clear');
  if (clearPlanBtn) {
    clearPlanBtn.addEventListener('click', () => {
      setSavedPlan([]);
      renderPlanModal();
      announce('Cleared all saved items from My ISP Plan.');
    });
  }

  async function importSharedPlanFromUrl() {
    const params = new URLSearchParams(window.location.search);
    const planParam = (params.get('plan') || '').trim();
    if (!planParam) return;
    await loadTargets();
    const incoming = planParam
      .split(',')
      .map((s) => s.trim())
      .filter((id) => Boolean(targetsData.targets[id]));
    if (!incoming.length) return;
    const merged = setSavedPlan([...getSavedPlan(), ...incoming]);
    announce(`Loaded ${incoming.length} shared items into My ISP Plan (${merged.length} total).`);
  }

  // ---------------------------------------------------------------------------
  // Flag & Peer Tip Modal Forms
  // ---------------------------------------------------------------------------
  function openFlagModal(targetId, label, triggerEl) {
    openModal('social-flag-backdrop', 'social-flag-dialog', triggerEl, () => {
      const tidInput = document.getElementById('social-flag-target-id');
      const labelEl = document.getElementById('social-flag-target-label');
      const detailsEl = document.getElementById('social-flag-details');
      const statusEl = document.getElementById('social-flag-status');
      if (tidInput) tidInput.value = targetId;
      if (labelEl) labelEl.textContent = `Course: ${label}`;
      if (detailsEl) detailsEl.value = '';
      if (statusEl) {
        statusEl.hidden = true;
        statusEl.textContent = '';
      }
    });
  }

  function openTipModal(targetId, label, triggerEl) {
    openModal('social-tip-backdrop', 'social-tip-dialog', triggerEl, () => {
      const tidInput = document.getElementById('social-tip-target-id');
      const labelEl = document.getElementById('social-tip-target-label');
      const bodyEl = document.getElementById('social-tip-body');
      const statusEl = document.getElementById('social-tip-status');
      if (tidInput) tidInput.value = targetId;
      if (labelEl) labelEl.textContent = `Page / Section: ${label}`;
      if (bodyEl) bodyEl.value = '';
      if (statusEl) {
        statusEl.hidden = true;
        statusEl.textContent = '';
      }
    });
  }

  const flagForm = document.getElementById('social-flag-form');
  if (flagForm) {
    flagForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const tid = document.getElementById('social-flag-target-id')?.value || '';
      const reason = document.getElementById('social-flag-reason')?.value || 'prereq_changed';
      const details = document.getElementById('social-flag-details')?.value || '';
      const statusEl = document.getElementById('social-flag-status');
      if (isDemoMode || !API_BASE) {
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.textContent = isDemoMode
            ? 'Demo Mode active: flag submission previewed without writing to the live database.'
            : 'Static preview mode: live flag submission is active on the Replit pilot server.';
        }
        return;
      }
      try {
        const resp = await fetch(`${API_BASE}/flag`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Social-Session': SESSION_ID },
          body: JSON.stringify({
            target_id: tid,
            reason,
            details,
            cohort: currentCohort,
            session_id: SESSION_ID,
          }),
        });
        const resData = await resp.json();
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.textContent = resp.ok
            ? resData.recorded
              ? 'Thank you — verification flag submitted for ISP moderation.'
              : 'Your session already submitted this flag today.'
            : resData.detail || 'Could not submit flag.';
        }
        if (resp.ok) refreshSignalsAndRender();
      } catch {
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.textContent = 'Network error submitting flag.';
        }
      }
    });
  }

  const tipForm = document.getElementById('social-tip-form');
  if (tipForm) {
    tipForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const tid = document.getElementById('social-tip-target-id')?.value || PAGE_TARGET_ID;
      const role = document.getElementById('social-tip-role')?.value || 'Current MS student';
      const body = document.getElementById('social-tip-body')?.value || '';
      const statusEl = document.getElementById('social-tip-status');
      if (isDemoMode || !API_BASE) {
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.textContent = isDemoMode
            ? 'Demo Mode active: peer tip submission previewed without writing to the live database.'
            : 'Static preview mode: live tip moderation is active on the Replit pilot server.';
        }
        return;
      }
      try {
        const resp = await fetch(`${API_BASE}/tip`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Social-Session': SESSION_ID },
          body: JSON.stringify({
            target_id: tid,
            cohort: currentCohort,
            author_role: role,
            body,
            session_id: SESSION_ID,
          }),
        });
        const resData = await resp.json();
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.textContent = resp.ok
            ? 'Thank you — your tip is queued in /admin/social for moderator approval before appearing publicly.'
            : resData.detail || 'Could not submit peer tip.';
        }
      } catch {
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.textContent = 'Network error submitting tip.';
        }
      }
    });
  }

  // ---------------------------------------------------------------------------
  // Activity Meters, Inline Controls, Trending Search, Cross-Links & Trails
  // ---------------------------------------------------------------------------
  function buildMeterBadge(itemMetric) {
    if (!itemMetric || !itemMetric.level) return null;
    const badge = mkEl('span', 'social-meter-badge');
    badge.dataset.level = itemMetric.level;

    const bars = mkEl('span', 'social-meter-bars');
    bars.setAttribute('aria-hidden', 'true');
    bars.append(mkEl('span', 'social-meter-bar'), mkEl('span', 'social-meter-bar'), mkEl('span', 'social-meter-bar'));

    const parts = [itemMetric.label || 'Peer activity'];
    if (itemMetric.saves > 0) parts.push(`${itemMetric.saves} saved`);
    const textSpan = mkEl('span', '', parts.join(' · '));
    badge.append(bars, textSpan);
    return badge;
  }

  function makeSaveButton(targetId, label) {
    const btn = mkEl('button', 'social-action-btn social-save-btn');
    btn.type = 'button';
    btn.dataset.targetId = targetId;
    btn.setAttribute('aria-label', `Save ${label} to My ISP Plan`);
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleSaveTarget(targetId, btn);
    });
    return btn;
  }

  function makeHelpfulButton(targetId, label, count) {
    const helpfulMap = getHelpfulLocalMap();
    const used = Boolean(helpfulMap[targetId]);
    const btn = mkEl(
      'button',
      'social-action-btn social-helpful-btn',
      count > 0 ? `Helpful (${count})` : 'Helpful'
    );
    btn.type = 'button';
    btn.dataset.targetId = targetId;
    btn.setAttribute('aria-pressed', String(used));
    btn.setAttribute('aria-label', `Mark ${label} helpful`);
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (getHelpfulLocalMap()[targetId]) {
        announce(`Already marked ${label} helpful in this browser.`);
        return;
      }
      markHelpfulLocal(targetId);
      btn.setAttribute('aria-pressed', 'true');
      const nextCount = count + 1;
      btn.textContent = `Helpful (${nextCount})`;
      sendBeaconEvent({ event_type: 'helpful', target_id: targetId });
      announce(`Marked ${label} helpful.`);
    });
    return btn;
  }

  function clearInjectedNodes(root = document) {
    root.querySelectorAll('.social-cue-row, .social-flag-alert, .social-inline-actions').forEach((n) => n.remove());
  }

  function renderCoursesSignals(signals) {
    const rows = [...document.querySelectorAll('tr.course-row[data-target-id], tr.program-course-row[data-target-id]')];
    if (!rows.length) return;
    const items = (signals && signals.items) || {};
    const alerts = (signals && signals.flag_alerts) || {};
    const isExplorerTable = Boolean(document.getElementById('course-table'));

    for (const row of rows) {
      const code = row.dataset.courseCode || '';
      const rawTid = row.dataset.targetId || '';
      const tid = rawTid.includes(':') ? rawTid : `course:${rawTid.replace(/^course-/, '')}`;
      const metric = items[tid];
      row.dataset.peerScore = metric ? String(metric.score || 0) : '0';

      const firstCell = row.querySelector('td');
      if (firstCell && metric) {
        const cueRow = mkEl('div', 'social-cue-row');
        const meter = buildMeterBadge(metric);
        if (meter) cueRow.append(meter);
        firstCell.append(cueRow);
      }

      const alert = alerts[tid];
      if (firstCell && alert) {
        const alertEl = mkEl(
          'div',
          'social-flag-alert',
          `${alert.status === 'confirmed' ? 'Verified note' : 'Peer verification flag'} (${alert.count}): ${alert.reason_summary}${alert.admin_note ? ` — ${alert.admin_note}` : ''}`
        );
        firstCell.append(alertEl);
      }

      if (isExplorerTable && row.classList.contains('course-row')) {
        const lastCell = row.querySelector('td:last-child');
        if (lastCell) {
          const actions = mkEl('div', 'social-inline-actions');
          actions.append(makeSaveButton(tid, code));
          const flagBtn = mkEl('button', 'social-action-btn social-flag-btn', 'Flag outdated');
          flagBtn.type = 'button';
          flagBtn.setAttribute('aria-label', `Flag outdated catalog or PeopleSoft info for ${code}`);
          flagBtn.addEventListener('click', () => openFlagModal(tid, code, flagBtn));
          actions.append(flagBtn);
          lastCell.append(actions);
        }
      }
    }
  }

  function renderResourcesSignals(signals) {
    if (PAGE_SLUG !== 'resources') return;
    const detailsList = [...document.querySelectorAll('main details[id]')];
    const items = (signals && signals.items) || {};
    const visited = getVisitedMap();

    for (const det of detailsList) {
      const gid = det.id;
      const tid = `guide:${gid}`;
      const summary = det.querySelector('summary');
      const titleText = summary ? summary.textContent.trim() : gid;
      const metric = items[tid];

      if (!det.dataset.socialBound) {
        det.dataset.socialBound = '1';
        det.addEventListener('toggle', () => {
          if (det.open) {
            markVisited(tid);
            sendBeaconEvent({ event_type: 'expand', target_id: tid });
          }
        });
      }

      if (metric || visited[tid]) {
        const cueRow = mkEl('div', 'social-cue-row');
        const meter = buildMeterBadge(metric);
        if (meter) cueRow.append(meter);
        if (visited[tid]) cueRow.append(mkEl('span', 'social-visited-badge', 'Previously viewed'));
        if (summary) summary.after(cueRow);
      }

      const actions = mkEl('div', 'social-inline-actions');
      actions.append(
        makeSaveButton(tid, titleText),
        makeHelpfulButton(tid, titleText, metric ? metric.helpful || 0 : 0)
      );
      det.append(actions);
    }
  }

  function renderPeopleSignals(signals) {
    if (PAGE_SLUG !== 'people') return;
    const cards = [...document.querySelectorAll('.person-card[id^="person-"]')];
    const items = (signals && signals.items) || {};
    const visited = getVisitedMap();

    for (const card of cards) {
      const slug = card.id.replace(/^person-/, '');
      const tid = `person:${slug}`;
      const name = card.dataset.name || slug;
      const metric = items[tid];
      card.dataset.peerScore = metric ? String(metric.score || 0) : '0';

      const detailsEl = card.querySelector('details');
      if (detailsEl && !detailsEl.dataset.socialBound) {
        detailsEl.dataset.socialBound = '1';
        detailsEl.addEventListener('toggle', () => {
          if (detailsEl.open) {
            markVisited(tid);
            sendBeaconEvent({ event_type: 'view', target_id: tid });
          }
        });
      }

      if (metric || visited[tid]) {
        const cueRow = mkEl('div', 'social-cue-row');
        const meter = buildMeterBadge(metric);
        if (meter) cueRow.append(meter);
        if (visited[tid]) cueRow.append(mkEl('span', 'social-visited-badge', 'Previously viewed'));
        if (detailsEl) detailsEl.before(cueRow);
        else card.append(cueRow);
      }

      const actions = mkEl('div', 'social-inline-actions');
      actions.append(makeSaveButton(tid, name));
      if (detailsEl) detailsEl.before(actions);
      else card.append(actions);
    }

    // Topic chips activity badges
    document.querySelectorAll('.topic-chip[data-topic-chip]').forEach((chip) => {
      const topicVal = chip.dataset.topicChip || '';
      if (!topicVal) return;
      const meta = targetsData.topic_crosslinks && targetsData.topic_crosslinks[topicVal];
      if (!meta) return;
      const tid = `topic:${meta.slug}`;
      const metric = items[tid];
      chip.dataset.peerLevel = metric ? metric.level : '';
    });
  }

  function renderFundingSignals(signals) {
    if (PAGE_SLUG !== 'funding') return;
    const items = (signals && signals.items) || {};
    const ids = ['phd-funding', 'ms-funding', 'travel-grants', 'external-and-university-aid'];
    for (const fid of ids) {
      const sec = document.getElementById(fid);
      if (!sec) continue;
      const tid = `funding:${fid}`;
      const h2 = sec.querySelector('h2');
      const label = h2 ? h2.textContent.trim() : fid;
      const metric = items[tid];
      if (metric && h2) {
        const cueRow = mkEl('div', 'social-cue-row');
        const meter = buildMeterBadge(metric);
        if (meter) cueRow.append(meter);
        h2.after(cueRow);
      }
      const actions = mkEl('div', 'social-inline-actions');
      actions.append(
        makeSaveButton(tid, label),
        makeHelpfulButton(tid, label, metric ? metric.helpful || 0 : 0)
      );
      if (h2) h2.after(actions);
    }
  }

  function renderTrendingSearchBars(signals) {
    const queries = (signals && signals.trending_queries) || [];
    const bars = [
      { el: document.getElementById('site-search-trending'), scope: 'modal' },
      { el: document.getElementById('search-page-trending'), scope: 'page' },
    ];
    for (const { el, scope } of bars) {
      if (!el) continue;
      el.replaceChildren();
      if (!queries.length) {
        el.hidden = true;
        continue;
      }
      el.hidden = false;
      el.append(mkEl('span', 'search-trending-label', isDemoMode ? 'Sample popular searches:' : 'Popular peer searches:'));
      for (const qItem of queries.slice(0, 6)) {
        const chip = mkEl(
          'button',
          'social-trending-chip',
          qItem.count ? `${qItem.query} (${qItem.count})` : qItem.query
        );
        chip.type = 'button';
        chip.addEventListener('click', () => {
          if (typeof window.__ispSetSearchQuery === 'function') {
            window.__ispSetSearchQuery(qItem.query, scope);
          }
        });
        el.append(chip);
      }
    }
  }

  function renderCoNavAndTipsBand(signals) {
    const existing = document.getElementById('social-insights-band');
    if (existing) existing.remove();
    const mainEl = document.getElementById('main');
    if (!mainEl) return;

    const trails = (signals && signals.co_navigation) || [];
    const tips = (signals && signals.peer_tips) || [];
    const showTipsCard = Boolean(API_BASE || isDemoMode || tips.length > 0);
    if (!trails.length && !showTipsCard) return;

    const band = mkEl('section', 'social-insights-band');
    band.id = 'social-insights-band';
    band.setAttribute('aria-label', 'Peer navigation trails and community tips');

    const wrap = mkEl('div', 'wrap social-insights-grid');

    if (trails.length) {
      const panel = mkEl('div', 'social-insight-panel');
      const cohortLabel = currentCohort === 'all' ? 'ISP visitors' : `${currentCohort.toUpperCase()} peers`;
      panel.append(
        mkEl('h2', '', `Where ${cohortLabel} go next`),
        mkEl('p', '', isDemoMode ? 'Simulated next steps commonly explored after this page:' : 'Common next pages visited by peers from here:')
      );
      const ul = mkEl('ul', 'social-trail-list');
      for (const tr of trails.slice(0, 4)) {
        const li = mkEl('li');
        const a = mkEl('a', 'social-trail-link');
        a.href = tr.url;
        a.append(
          mkEl('span', '', `${tr.label} →`),
          mkEl('span', 'social-trail-count', `${tr.count} visits`)
        );
        li.append(a);
        ul.append(li);
      }
      panel.append(ul);
      wrap.append(panel);
    }

    if (showTipsCard) {
      const tipPanel = mkEl('div', 'social-insight-panel');
      tipPanel.append(
        mkEl('h2', '', 'Community navigation tips'),
        mkEl(
          'p',
          '',
          tips.length
            ? 'Reviewed peer notes for navigating this page:'
            : 'No peer tips published for this page yet. Submit a short navigation tip for advisor/admin review.'
        )
      );
      if (tips.length) {
        const ul = mkEl('ul', 'social-tips-list');
        for (const tip of tips) {
          const li = mkEl('li', 'social-tip-item');
          li.append(
            mkEl('span', 'social-tip-meta', tip.author_role || 'ISP community'),
            mkEl('span', '', tip.body)
          );
          ul.append(li);
        }
        tipPanel.append(ul);
      }
      const footerRow = mkEl('div', 'social-tip-footer');
      const tipBtn = mkEl('button', 'button button-secondary', 'Share a navigation tip');
      tipBtn.type = 'button';
      tipBtn.id = 'social-open-tip-btn';
      tipBtn.addEventListener('click', () => {
        const meta = targetsData.targets[PAGE_TARGET_ID];
        openTipModal(PAGE_TARGET_ID, meta ? meta.title : PAGE_SLUG, tipBtn);
      });
      footerRow.append(tipBtn);
      tipPanel.append(footerRow);
      wrap.append(tipPanel);
    }

    band.append(wrap);
    mainEl.append(band);
  }

  async function renderTopicCrossLinks(selectedTopic) {
    const box = document.getElementById('topic-cross-links');
    if (!box) return;
    await loadTargets();
    const meta = selectedTopic && targetsData.topic_crosslinks && targetsData.topic_crosslinks[selectedTopic];
    if (!meta) {
      box.hidden = true;
      box.replaceChildren();
      return;
    }
    box.replaceChildren();
    box.append(mkEl('strong', '', `Explore ${selectedTopic} across ISP:`));
    const rgLink = mkEl('a', '', `Research group: ${meta.research_group_title} →`);
    rgLink.href = meta.research_group_url;
    const courseLink = mkEl('a', '', `Related courses (${meta.courses_query}) →`);
    courseLink.href = `courses.html?q=${encodeURIComponent(meta.courses_query)}`;
    box.append(rgLink, courseLink);
    box.hidden = false;
  }

  async function refreshSignalsAndRender() {
    await loadTargets();
    currentSignals = await fetchSignals();
    clearInjectedNodes(document);
    renderCoursesSignals(currentSignals);
    renderResourcesSignals(currentSignals);
    renderPeopleSignals(currentSignals);
    renderFundingSignals(currentSignals);
    renderTrendingSearchBars(currentSignals);
    renderCoNavAndTipsBand(currentSignals);
    const activeTopicSel = document.getElementById('people-topic');
    if (activeTopicSel) renderTopicCrossLinks(activeTopicSel.value || '');
    syncSaveButtons();
    document.dispatchEvent(new CustomEvent('isp:social-updated', { detail: { cohort: currentCohort, demo: isDemoMode } }));
  }

  // ---------------------------------------------------------------------------
  // Event Bindings & Initialization
  // ---------------------------------------------------------------------------
  pilotShell.hidden = false;
  syncCohortUI();
  syncDemoUI();
  syncPrivacyUI();
  updatePlanCount();

  cohortBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.dataset.cohort || 'all';
      setCohort(next);
      refreshSignalsAndRender();
      announce(`Switched peer cohort view to ${next}.`);
    });
  });

  if (demoToggleBtn) {
    demoToggleBtn.addEventListener('click', () => {
      isDemoMode = !isDemoMode;
      try {
        window.sessionStorage.setItem(STORAGE_KEYS.demo, isDemoMode ? '1' : '0');
      } catch {}
      syncDemoUI();
      refreshSignalsAndRender();
      announce(isDemoMode ? 'Demo mode enabled: showing simulated peer cues.' : 'Returned to live pilot mode.');
    });
  }

  if (demoExitBtn) {
    demoExitBtn.addEventListener('click', () => {
      isDemoMode = false;
      try {
        window.sessionStorage.setItem(STORAGE_KEYS.demo, '0');
      } catch {}
      syncDemoUI();
      refreshSignalsAndRender();
      if (demoToggleBtn) demoToggleBtn.focus();
      announce('Switched back to live pilot mode.');
    });
  }

  if (privacyToggleBtn) {
    privacyToggleBtn.addEventListener('click', () => {
      if (hasBrowserPrivacySignal()) return;
      const nextOptOut = !isOptedOut();
      setOptOut(nextOptOut);
      syncPrivacyUI();
      announce(nextOptOut ? 'Anonymous footprint recording paused.' : 'Anonymous footprint recording enabled.');
    });
  }

  // Track Faculty Explorer topic selection + render structural crosslinks
  let lastTopicTracked = '';
  document.addEventListener('isp:people-filtered', (e) => {
    const det = (e && e.detail) || {};
    renderTopicCrossLinks(det.topic || '');
    if (det.topic && det.topic !== lastTopicTracked) {
      lastTopicTracked = det.topic;
      loadTargets().then(() => {
        const meta = targetsData.topic_crosslinks && targetsData.topic_crosslinks[det.topic];
        if (meta) {
          sendBeaconEvent({ event_type: 'view', target_id: `topic:${meta.slug}` });
        }
      });
    }
  });

  // Track allow-listed site search queries (debounced)
  let searchTimer = null;
  document.addEventListener('isp:search-executed', (e) => {
    const q = (e && e.detail && e.detail.query) || '';
    if (!q || !API_BASE) return;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      sendBeaconEvent({
        event_type: 'search',
        target_id: 'page:search',
        query_term: q,
      });
    }, 600);
  });

  // Expose footer moderation link ONLY when served by the FastAPI server
  if (API_BASE) {
    const footerList = document.getElementById('footer-stay-connected');
    if (footerList && !document.getElementById('footer-admin-link')) {
      const prefix = window.location.pathname.startsWith('/ISP-Website-Redesign/')
        ? '/ISP-Website-Redesign/'
        : '';
      const li = mkEl('li');
      const a = mkEl('a', '', 'Social pilot moderation');
      a.id = 'footer-admin-link';
      a.href = `${prefix}admin/social`;
      li.append(a);
      footerList.append(li);
    }
  }

  // Record page visit + co-navigation transition + run initial hydration
  markVisited(PAGE_TARGET_ID);
  let prevPage = '';
  try {
    prevPage = window.sessionStorage.getItem(STORAGE_KEYS.prevPage) || '';
    window.sessionStorage.setItem(STORAGE_KEYS.prevPage, PAGE_TARGET_ID);
  } catch {}

  importSharedPlanFromUrl().then(() => refreshSignalsAndRender()).then(() => {
    if (targetsData.targets[PAGE_TARGET_ID]) {
      sendBeaconEvent({ event_type: 'view', target_id: PAGE_TARGET_ID });
      if (prevPage && prevPage !== PAGE_TARGET_ID && targetsData.targets[prevPage]) {
        sendBeaconEvent({
          event_type: 'transition',
          prev_target_id: prevPage,
          target_id: PAGE_TARGET_ID,
        });
      }
    }
  });
})();
