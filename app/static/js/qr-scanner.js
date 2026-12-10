/* Admin QR scanner. The browser only reads the code and shows the server's verdict; it never approves entry. */
(function () {
  'use strict';
  const { Api, UI } = window.GYMORA;
  const $ = (id) => document.getElementById(id);
  const startBtn = $('scan-start'), stopBtn = $('scan-stop'), state = $('scan-state'), msg = $('scan-msg'), result = $('scan-result');
  let scanner = null, busy = false, lastToken = '', lastAt = 0;

  function setState(text, cls) { state.textContent = text; state.className = 'badge badge--' + cls; }

  function show(r) {
    const tone = r.approved ? 'success' : (r.status === 'DUPLICATE' ? 'warning' : 'error');
    const icon = r.approved ? 'bi-check-circle-fill' : (r.status === 'DUPLICATE' ? 'bi-exclamation-circle-fill' : 'bi-x-circle-fill');
    const m = r.member;
    let html = `<div class="verdict verdict--${tone}"><i class="bi ${icon}" aria-hidden="true"></i><div><strong>${UI.esc(r.message)}</strong>`;
    if (r.reason) html += `<p>${UI.esc(r.reason)}</p>`;
    html += '</div></div>';
    if (m) {
      html += `<dl class="kv kv--compact">
        <div><dt>Name</dt><dd>${UI.esc(m.name)}</dd></div><div><dt>Member ID</dt><dd>${UI.esc(m.member_id)}</dd></div>
        <div><dt>Plan</dt><dd>${UI.esc(m.plan)}</dd></div><div><dt>Expiry</dt><dd>${UI.esc(m.expiry)}</dd></div>
        <div><dt>Status</dt><dd><span class="badge badge--${m.status === 'ACTIVE' ? 'success' : m.status === 'EXPIRING_SOON' ? 'warning' : m.status === 'SUSPENDED' ? 'grey' : 'error'}">${UI.esc(m.status.replace('_', ' '))}</span></dd></div>
        <div><dt>Trainer</dt><dd>${UI.esc(m.trainer)}</dd></div>
        ${r.entry_time ? `<div><dt>Entry time</dt><dd>${UI.esc(r.entry_time)}</dd></div>` : ''}
        ${r.exit_time ? `<div><dt>Exit time</dt><dd>${UI.esc(r.exit_time)}</dd></div>` : ''}
      </dl>`;
    }
    if (r.note) html += `<div class="alert alert--warning">${UI.esc(r.note)}</div>`;
    result.innerHTML = html;
  }

  async function verify(payload) {
    if (busy) return;
    busy = true;
    setState('Checking…', 'info');
    try {
      const r = await Api.post(window.QR_VERIFY_URL, payload).catch((err) => {
        if (err.payload && err.payload.message) return err.payload;
        throw err;
      });
      show(r);
      setState(r.approved ? 'Approved' : 'Rejected', r.approved ? 'success' : 'error');
    } catch (err) {
      result.innerHTML = '';
      UI.errorState(result, err.message);
      setState('Error', 'error');
    } finally {
      busy = false;
      if (scanner) setTimeout(() => scanner && setState('Scanning…', 'warning'), 2500);
    }
  }

  async function start() {
    if (!window.Html5Qrcode) { msg.textContent = 'The scanner library could not load. Check your connection or use manual lookup.'; return; }
    scanner = new Html5Qrcode('qr-reader');
    try {
      await scanner.start({ facingMode: 'environment' }, { fps: 10, qrbox: { width: 240, height: 240 } }, (text) => {
        const now = Date.now();
        if (text === lastToken && now - lastAt < 5000) return; // ignore the same frame repeating
        lastToken = text; lastAt = now;
        verify({ token: text });
      });
      startBtn.disabled = true; stopBtn.disabled = false;
      setState('Scanning…', 'warning'); msg.textContent = 'Hold the member\'s QR code in front of the camera.';
    } catch (err) {
      scanner = null;
      msg.textContent = 'Could not start the camera: ' + (err && err.message ? err.message : err) + '. Allow camera permission, or use manual lookup.';
      setState('Camera unavailable', 'error');
    }
  }

  async function stop() {
    if (!scanner) return;
    try { await scanner.stop(); scanner.clear(); } catch (_) { /* already stopped */ }
    scanner = null;
    startBtn.disabled = false; stopBtn.disabled = true;
    setState('Scanner stopped', 'grey'); msg.textContent = 'Scanner stopped.';
  }

  startBtn.addEventListener('click', start);
  stopBtn.addEventListener('click', stop);
  $('manual-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const v = $('manual-id').value.trim();
    if (!v) { UI.toast('Enter a member ID first.', 'warning'); return; }
    verify({ member_code: v });
  });
})();
