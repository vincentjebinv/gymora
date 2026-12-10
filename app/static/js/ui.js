/* GYMORA UI helpers: toasts, modals, dropdowns, sidebar, loading, empty states, validation. */
(function (global) {
  'use strict';
  const FT = (global.GYMORA = global.GYMORA || {});

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /* ---------- Toasts ---------- */
  function toast(message, type = 'info', timeout = 4500) {
    let stack = document.getElementById('toast-stack');
    if (!stack) {
      stack = document.createElement('div');
      stack.id = 'toast-stack';
      stack.className = 'toast-stack';
      stack.setAttribute('role', 'status');
      stack.setAttribute('aria-live', 'polite');
      document.body.appendChild(stack);
    }
    const el = document.createElement('div');
    el.className = `toast toast--${type}`;
    el.textContent = message;
    stack.appendChild(el);
    setTimeout(() => el.remove(), timeout);
  }

  /* ---------- Modals (focus trap, Esc, backdrop) ---------- */
  const modalState = { last: null };
  function openModal(id) {
    const m = document.getElementById(id);
    if (!m) return;
    modalState.last = document.activeElement;
    m.classList.add('is-open');
    m.setAttribute('aria-hidden', 'false');
    const f = m.querySelector('input, select, textarea, button:not([data-modal-close])') || m.querySelector('button');
    if (f) f.focus();
  }
  function closeModal(m) {
    if (typeof m === 'string') m = document.getElementById(m);
    if (!m) return;
    m.classList.remove('is-open');
    m.setAttribute('aria-hidden', 'true');
    if (modalState.last) modalState.last.focus();
  }
  document.addEventListener('click', (e) => {
    const opener = e.target.closest('[data-modal-open]');
    if (opener) return openModal(opener.dataset.modalOpen);
    const closer = e.target.closest('[data-modal-close]');
    if (closer) return closeModal(closer.closest('.modal'));
    if (e.target.classList.contains('modal')) closeModal(e.target);
  });
  document.addEventListener('keydown', (e) => {
    const open = document.querySelector('.modal.is-open');
    if (!open) return;
    if (e.key === 'Escape') return closeModal(open);
    if (e.key === 'Tab') {
      const focusables = open.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])');
      if (!focusables.length) return;
      const first = focusables[0], last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });

  /* Promise-based confirmation using the #confirm-modal partial */
  function confirmDialog({ title = 'Are you sure?', message = '', confirmText = 'Confirm', danger = false } = {}) {
    const m = document.getElementById('confirm-modal');
    if (!m) return Promise.resolve(window.confirm(message || title));
    m.querySelector('[data-confirm-title]').textContent = title;
    m.querySelector('[data-confirm-message]').textContent = message;
    const ok = m.querySelector('[data-confirm-ok]');
    ok.textContent = confirmText;
    ok.className = `btn ${danger ? 'btn--danger' : 'btn--primary'}`;
    openModal('confirm-modal');
    return new Promise((resolve) => {
      const done = (val) => { ok.onclick = null; cancel.onclick = null; closeModal(m); resolve(val); };
      const cancel = m.querySelector('[data-confirm-cancel]');
      ok.onclick = () => done(true);
      cancel.onclick = () => done(false);
    });
  }

  /* ---------- Dropdowns ---------- */
  document.addEventListener('click', (e) => {
    const trigger = e.target.closest('[data-dropdown]');
    document.querySelectorAll('.dropdown.is-open').forEach((d) => {
      if (!trigger || d !== trigger.closest('.dropdown')) {
        d.classList.remove('is-open');
        const b = d.querySelector('[data-dropdown]');
        if (b) b.setAttribute('aria-expanded', 'false');
      }
    });
    if (trigger) {
      const d = trigger.closest('.dropdown');
      const open = d.classList.toggle('is-open');
      trigger.setAttribute('aria-expanded', String(open));
    }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') document.querySelectorAll('.dropdown.is-open').forEach((d) => d.classList.remove('is-open'));
  });

  /* ---------- Sidebar ---------- */
  function initSidebar() {
    const app = document.querySelector('.app');
    if (!app) return;
    try { if (localStorage.getItem('ft.sidebar') === 'collapsed') app.classList.add('is-collapsed'); } catch (_) {}
    document.querySelectorAll('[data-sidebar-collapse]').forEach((b) =>
      b.addEventListener('click', () => {
        const c = app.classList.toggle('is-collapsed');
        b.setAttribute('aria-expanded', String(!c));
        try { localStorage.setItem('ft.sidebar', c ? 'collapsed' : 'expanded'); } catch (_) {}
      }));
    document.querySelectorAll('[data-sidebar-open]').forEach((b) =>
      b.addEventListener('click', () => app.classList.toggle('is-mobile-open')));
    app.addEventListener('click', (e) => {
      if (app.classList.contains('is-mobile-open') && !e.target.closest('.sidebar') && !e.target.closest('[data-sidebar-open]')) {
        app.classList.remove('is-mobile-open');
      }
    });
  }

  /* ---------- Loading / empty / error states ---------- */
  const loading = (el) => { el.innerHTML = '<div class="spinner" role="status" aria-label="Loading"></div>'; };
  function empty(el, { icon = 'bi-inbox', title = 'Nothing here yet', text = '' } = {}) {
    el.innerHTML = `<div class="empty"><i class="bi ${esc(icon)}" aria-hidden="true"></i><h3>${esc(title)}</h3><p>${esc(text)}</p></div>`;
  }
  function errorState(el, message, onRetry) {
    el.innerHTML = `<div class="empty"><i class="bi bi-exclamation-triangle" aria-hidden="true"></i><h3>Something went wrong</h3><p>${esc(message)}</p>${onRetry ? '<button class="btn btn--ghost btn--sm" data-retry>Try again</button>' : ''}</div>`;
    if (onRetry) el.querySelector('[data-retry]').addEventListener('click', onRetry);
  }
  function setBusy(btn, busy) {
    btn.classList.toggle('is-loading', busy);
    btn.disabled = busy;
    btn.setAttribute('aria-busy', String(busy));
  }

  /* ---------- Form validation ---------- */
  const rules = {
    required: (v) => (v.trim() ? '' : 'This field is required.'),
    email: (v) => (!v || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v) ? '' : 'Enter a valid email address.'),
    phone: (v) => (!v || /^[+\d][\d\s-]{7,14}$/.test(v) ? '' : 'Enter a valid phone number.'),
    minlength: (v, n) => (!v || v.length >= +n ? '' : `Must be at least ${n} characters.`),
  };
  function setFieldError(input, msg) {
    const field = input.closest('.field');
    if (!field) return;
    field.classList.toggle('has-error', !!msg);
    let err = field.querySelector('.field__error');
    if (!err) { err = document.createElement('div'); err.className = 'field__error'; err.id = `${input.id || input.name}-err`; field.appendChild(err); }
    err.textContent = msg || '';
    input.setAttribute('aria-invalid', msg ? 'true' : 'false');
    if (msg) input.setAttribute('aria-describedby', err.id); else input.removeAttribute('aria-describedby');
  }
  /* Usage: <input data-validate="required|email|minlength:8"> */
  function validateForm(form) {
    let ok = true, firstBad = null;
    form.querySelectorAll('[data-validate]').forEach((input) => {
      let msg = '';
      for (const spec of input.dataset.validate.split('|')) {
        const [name, arg] = spec.split(':');
        if (rules[name]) msg = rules[name](input.value, arg);
        if (msg) break;
      }
      setFieldError(input, msg);
      if (msg) { ok = false; firstBad = firstBad || input; }
    });
    if (firstBad) firstBad.focus();
    return ok;
  }
  /* Show backend validation errors ({field: message}) on a form */
  function applyServerErrors(form, fieldErrors) {
    Object.entries(fieldErrors || {}).forEach(([name, msg]) => {
      const input = form.querySelector(`[name="${CSS.escape(name)}"]`);
      if (input) setFieldError(input, Array.isArray(msg) ? msg[0] : msg);
    });
  }

  /* ---------- Misc ---------- */
  function initPasswordToggles() {
    document.querySelectorAll('[data-toggle-password]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const input = document.getElementById(btn.dataset.togglePassword);
        const show = input.type === 'password';
        input.type = show ? 'text' : 'password';
        btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
        btn.querySelector('i').className = `bi ${show ? 'bi-eye-slash' : 'bi-eye'}`;
      });
    });
  }
  function debounce(fn, ms = 300) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

  FT.UI = { esc, toast, openModal, closeModal, confirmDialog, loading, empty, errorState, setBusy, validateForm, applyServerErrors, setFieldError, debounce };

  document.addEventListener('DOMContentLoaded', () => {
    initSidebar();
    initPasswordToggles();
    document.querySelectorAll('form[data-validate-form]').forEach((f) => {
      f.setAttribute('novalidate', '');
      f.addEventListener('submit', (e) => { if (!validateForm(f)) e.preventDefault(); });
    });
  });
})(window);
