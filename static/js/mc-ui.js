/* Navigation motion, sign-out screen, toasts and double-submit protection. Classic deferred script (no imports).
   Every behaviour is progressive: without JS (or with motion off) the site works exactly as plain HTML. */
(() => {
  'use strict';
  const root = document.documentElement;
  const SAFETY_MS = 3000; // no transition may hold the user longer than this
  const motionOn = () => root.dataset.motionActive === '1';
  const cssTime = (name, fallback) => {
    const raw = getComputedStyle(root).getPropertyValue(name).trim();
    const value = parseFloat(raw);
    if (!Number.isFinite(value)) return fallback;
    return raw.endsWith('ms') ? value : value * 1000;
  };
  const supportsViewTransitions = 'CSSViewTransitionRule' in window;
  const isPrintUrl = (url) => /\/print(\/|$)/i.test(url.pathname);
  const optedOut = (element) => !!(element && element.closest && element.closest('[data-no-transition]'));

  /* ---------- 1) Page transitions ---------- */
  let lastTrigger = null;
  document.addEventListener('click', (event) => {
    lastTrigger = event.target instanceof Element ? event.target.closest('a, button') : null;
  }, true);
  document.addEventListener('submit', (event) => { lastTrigger = event.target; }, true);

  if (supportsViewTransitions) {
    // Cross-document View Transitions are declared in CSS (@view-transition). Here we only opt specific navigations out.
    window.addEventListener('pageswap', (event) => {
      try {
        if (!event.viewTransition) return;
        const destination = event.activation && event.activation.entry ? new URL(event.activation.entry.url) : null;
        if (optedOut(lastTrigger) || isPrintUrl(window.location) || (destination && isPrintUrl(destination))) event.viewTransition.skipTransition();
      } catch (error) { /* never block navigation */ }
    });
    window.addEventListener('pagereveal', (event) => {
      try { if (event.viewTransition && isPrintUrl(window.location)) event.viewTransition.skipTransition(); } catch (error) { /* ignore */ }
    });
  } else if (motionOn()) {
    // Fallback for browsers without cross-document View Transitions: fade in on arrival, fade out on link clicks.
    root.classList.add('mc-entering');
    window.setTimeout(() => root.classList.remove('mc-entering'), Math.min(cssTime('--mc-motion-page-in', 800), SAFETY_MS) + 100);
    document.addEventListener('click', (event) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || !motionOn()) return;
      const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
      if (!link || (link.target && link.target !== '_self') || link.hasAttribute('download') || optedOut(link)) return;
      let url;
      try { url = new URL(link.href, window.location.href); } catch (error) { return; }
      if (url.origin !== window.location.origin || !/^https?:$/.test(url.protocol) || isPrintUrl(url)) return;
      if (url.pathname === window.location.pathname && url.search === window.location.search && (url.hash || link.getAttribute('href').charAt(0) === '#')) return;
      event.preventDefault();
      root.classList.add('mc-leaving');
      window.setTimeout(() => { window.location.href = link.href; }, Math.min(cssTime('--mc-motion-page-out', 450), SAFETY_MS));
    });
    window.addEventListener('pageshow', (event) => { if (event.persisted) root.classList.remove('mc-leaving'); });
  }

  /* ---------- 2) Sign-out screen (the form stays a normal POST) ---------- */
  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute('data-logout')) return;
    if (form.dataset.logoutBusy) { event.preventDefault(); return; }
    if (!motionOn()) return; // motion off: submit immediately
    event.preventDefault();
    form.dataset.logoutBusy = '1';
    const screen = document.createElement('div');
    screen.className = 'mc-logout-screen';
    screen.setAttribute('role', 'status');
    screen.innerHTML = '<svg class="mc-i" aria-hidden="true"><use href="#i-logout"/></svg><p></p>';
    screen.querySelector('p').textContent = form.dataset.logoutText || '';
    document.body.appendChild(screen);
    const wait = Math.min(cssTime('--mc-motion-exit-logout', 1200), SAFETY_MS);
    let sent = false;
    const send = () => { if (sent) return; sent = true; form.submit(); };
    window.setTimeout(send, wait);
    window.setTimeout(send, wait + 500); // safety net (idempotent)
  });

  /* ---------- 2b) data-confirm: تأكيد قبل الإرسال (بديل onsubmit المضمَّن، متوافق مع CSP) ---------- */
  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (form instanceof HTMLFormElement && form.hasAttribute('data-confirm') && !window.confirm(form.getAttribute('data-confirm'))) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);

  /* ---------- branch switcher: submit on change (CSP-safe) ---------- */
  document.addEventListener('change', (event) => {
    const el = event.target;
    if (el instanceof HTMLSelectElement && el.hasAttribute('data-autosubmit') && el.form) el.form.submit();
  });

  /* ---------- 3) Busy state: no double submits ---------- */
  const busyForms = new WeakSet();
  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.hasAttribute('data-logout') || form.hasAttribute('data-no-busy')) return;
    if (event.defaultPrevented || (form.target && form.target !== '_self')) return; // e.g. onsubmit="return confirm(...)" said no
    if (busyForms.has(form)) { event.preventDefault(); return; }
    busyForms.add(form);
    form.setAttribute('aria-busy', 'true');
    const button = event.submitter || form.querySelector('[type="submit"]');
    if (button) {
      button.classList.add('is-busy');
      if (button.dataset.busyText) { button.dataset.idleText = button.textContent; button.textContent = button.dataset.busyText; }
    }
    const reset = () => {
      busyForms.delete(form);
      form.removeAttribute('aria-busy');
      form.querySelectorAll('.is-busy').forEach((item) => {
        item.classList.remove('is-busy');
        if (item.dataset.idleText) { item.textContent = item.dataset.idleText; delete item.dataset.idleText; }
      });
    };
    window.setTimeout(reset, 10000); // a download or blocked navigation must not leave the form locked
    window.addEventListener('pageshow', (pageEvent) => { if (pageEvent.persisted) reset(); }, { once: true });
  });

  /* ---------- 4) Django messages -> toasts (plain alerts without JS) ---------- */
  const messages = document.querySelector('.mc-messages');
  if (messages) {
    messages.dataset.toasts = '1';
    const leave = (alert) => {
      if (alert.dataset.leaving) return;
      alert.dataset.leaving = '1';
      alert.classList.add('is-leaving');
      window.setTimeout(() => alert.remove(), motionOn() ? cssTime('--mc-motion-toast', 350) : 0);
    };
    messages.querySelectorAll('.alert').forEach((alert) => {
      const close = alert.querySelector('.btn-close');
      if (close) { close.removeAttribute('data-bs-dismiss'); close.addEventListener('click', () => leave(alert)); }
      const sticky = /alert-(danger|error)/.test(alert.className);
      let timer = window.setTimeout(() => leave(alert), sticky ? 12000 : 6000);
      const hold = () => window.clearTimeout(timer);
      const resume = () => { timer = window.setTimeout(() => leave(alert), 2500); };
      alert.addEventListener('mouseenter', hold);
      alert.addEventListener('mouseleave', resume);
      alert.addEventListener('focusin', hold);
      alert.addEventListener('focusout', resume);
    });
  }
})();
