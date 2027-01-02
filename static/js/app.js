/**
 * CampusTransit shared browser helpers:
 * - Mobile drawer toggle
 * - CSRF token retrieval
 * - WebSocket auto-reconnect helper
 * - Relative timestamp formatter
 */
(function () {
  window.CampusTransit = window.CampusTransit || {};

  // Mobile sidebar drawer
  function initDrawer() {
    const btn = document.getElementById('mobile-menu-btn');
    const closeBtn = document.getElementById('mobile-close-btn');
    const drawer = document.getElementById('mobile-drawer');
    const backdrop = document.getElementById('mobile-drawer-backdrop');
    if (btn && drawer) btn.addEventListener('click', () => drawer.removeAttribute('hidden'));
    if (closeBtn && drawer) closeBtn.addEventListener('click', () => drawer.setAttribute('hidden', ''));
    if (backdrop && drawer) backdrop.addEventListener('click', () => drawer.setAttribute('hidden', ''));
  }

  // Django CSRF helper
  window.CampusTransit.getCookie = function (name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return parts.pop().split(';').shift();
    return '';
  };

  window.CampusTransit.csrfToken = function () {
    // Always prefer the live csrftoken cookie first so multi-tab login/logout never sends a stale meta token.
    const cookieToken = window.CampusTransit.getCookie('csrftoken');
    if (cookieToken) return cookieToken;
    const meta = document.querySelector('meta[name="csrf-token"]');
    return (meta && meta.content) || '';
  };

  // Safe JSON fetch wrapper with automatic one-shot CSRF refresh retry on 403 CSRF failure
  window.CampusTransit.apiFetch = async function (url, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    const isMutating = !['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method);
    const buildHeaders = () => Object.assign(
      { 'Content-Type': 'application/json' },
      isMutating ? { 'X-CSRFToken': window.CampusTransit.csrfToken() } : {},
      options.headers || {}
    );
    let resp = await fetch(url, Object.assign({ credentials: 'same-origin' }, options, { headers: buildHeaders() }));
    let data = {};
    try { data = await resp.json(); } catch (e) { data = {}; }

    if (!resp.ok && resp.status === 403 && /csrf/i.test(data.error || '') && isMutating) {
      // Refresh cookie once from server before failing
      await fetch(window.location.href, { credentials: 'same-origin' });
      resp = await fetch(url, Object.assign({ credentials: 'same-origin' }, options, { headers: buildHeaders() }));
      try { data = await resp.json(); } catch (e) { data = {}; }
    }

    if (!resp.ok) {
      const err = new Error(data.error || `Request failed (${resp.status})`);
      err.status = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  };

  // Auto-reconnecting WebSocket client with graceful HTTP-polling fallback (e.g. serverless deployments)
  window.CampusTransit.connectSocket = function (path, onMessage, onStatus) {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${proto}//${window.location.host}${path}`;
    let socket = null;
    let closedByUser = false;
    let everOpened = false;
    let initialFailures = 0;
    let retryMs = 1500;
    const maxInitialFailures = 2;

    function open() {
      if (closedByUser) return;
      try {
        socket = new WebSocket(url);
      } catch (e) {
        initialFailures += 1;
        if (!everOpened && initialFailures >= maxInitialFailures) {
          if (onStatus) onStatus('polling');
          return;
        }
        if (onStatus) onStatus('disconnected');
        setTimeout(open, retryMs);
        return;
      }
      socket.onopen = function () {
        everOpened = true;
        initialFailures = 0;
        retryMs = 1500;
        if (onStatus) onStatus('connected');
      };
      socket.onmessage = function (evt) {
        try {
          const msg = JSON.parse(evt.data);
          if (onMessage) onMessage(msg);
        } catch (e) { /* ignore malformed frame */ }
      };
      socket.onclose = function () {
        if (closedByUser) return;
        if (!everOpened) {
          initialFailures += 1;
          if (initialFailures >= maxInitialFailures) {
            if (onStatus) onStatus('polling');
            return;
          }
        }
        if (onStatus) onStatus('disconnected');
        setTimeout(open, retryMs);
        retryMs = Math.min(10000, retryMs * 1.5);
      };
      socket.onerror = function () {
        if (socket) socket.close();
      };
    }

    open();
    return {
      close() {
        closedByUser = true;
        if (socket) socket.close();
      },
    };
  };

  // Human-readable relative time
  window.CampusTransit.formatAgo = function (isoString) {
    if (!isoString) return 'No GPS data';
    const diffSec = Math.max(0, Math.floor((Date.now() - new Date(isoString).getTime()) / 1000));
    if (diffSec < 5) return 'Just now';
    if (diffSec < 60) return `${diffSec}s ago`;
    const mins = Math.floor(diffSec / 60);
    if (mins < 60) return `${mins}m ago`;
    return `${Math.floor(mins / 60)}h ago`;
  };

  window.CampusTransit.toast = function (message, type = 'success') {
    const container = document.getElementById('ct-toast-container');
    if (!container) return;
    const el = document.createElement('div');
    const styles = type === 'error'
      ? 'bg-light-error-container text-light-on-error-container border-light-error'
      : type === 'warning'
        ? 'bg-warning-container text-on-warning-container border-warning'
        : 'bg-success-container text-on-success-container border-success';
    el.className = `px-4 py-2.5 rounded-md border shadow-sm font-label text-label-md flex items-center gap-2 ${styles}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3800);
  };

  document.addEventListener('DOMContentLoaded', initDrawer);
})();
