/* GYMORA page behaviours: confirm-before-submit forms, mark-as-done, notification read buttons. */
(function () {
  'use strict';
  const FT = window.GYMORA, UI = FT.UI, Api = FT.Api;

  // Any <form data-confirm="..."> asks first (accessible confirm dialog), then submits.
  document.addEventListener('submit', async (e) => {
    const form = e.target.closest('form[data-confirm]');
    if (!form || form.dataset.confirmed === '1') return;
    e.preventDefault();
    const danger = !!form.querySelector('.btn--danger');
    const ok = await UI.confirmDialog({ title: 'Please confirm', message: form.dataset.confirm, confirmText: 'Yes, continue', danger });
    if (ok) { form.dataset.confirmed = '1'; form.submit(); }
  });

  // Member marks an exercise done / not done through the authorised backend endpoint.
  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-complete-url]');
    if (!btn) return;
    UI.setBusy(btn, true);
    try {
      const r = await Api.post(btn.dataset.completeUrl, {});
      btn.classList.toggle('btn--primary', r.completed);
      btn.classList.toggle('btn--ghost', !r.completed);
      btn.textContent = r.completed ? 'Completed' : 'Mark as done';
      btn.setAttribute('aria-pressed', String(r.completed));
      btn.closest('.exercise').classList.toggle('is-done', r.completed);
      const bar = document.getElementById('plan-progress-bar'), txt = document.getElementById('plan-progress-text');
      if (bar) bar.style.width = r.progress + '%';
      if (txt) txt.textContent = `${r.done} of ${r.total} exercises done (${r.progress}%)`;
    } catch (err) { UI.toast(err.message, 'error'); }
    finally { UI.setBusy(btn, false); }
  });

  // Notifications: mark one / all as read.
  document.addEventListener('click', async (e) => {
    const one = e.target.closest('[data-read-url]');
    const all = e.target.closest('[data-read-all-url]');
    if (!one && !all) return;
    const btn = one || all;
    UI.setBusy(btn, true);
    try {
      await Api.post(btn.dataset.readUrl || btn.dataset.readAllUrl, {});
      if (one) {
        const li = document.getElementById(btn.dataset.target);
        if (li) { li.classList.remove('is-unread'); li.querySelector('.badge')?.remove(); }
        btn.remove();
      } else { window.location.reload(); }
    } catch (err) { UI.toast(err.message, 'error'); UI.setBusy(btn, false); }
  });
})();
