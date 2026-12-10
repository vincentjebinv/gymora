/* GYMORA API helper: one place for fetch, CSRF, errors and auth handling. */
(function (global) {
  'use strict';

  class ApiError extends Error {
    constructor(message, status, payload) {
      super(message);
      this.name = 'ApiError';
      this.status = status;
      this.payload = payload || null;
      // Field-level validation errors, if the backend sends them: { field: "message" }
      this.fieldErrors = (payload && (payload.errors || payload.field_errors)) || {};
    }
  }

  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : '';
  }

  async function request(url, { method = 'GET', body, params, headers = {}, signal } = {}) {
    const opts = {
      method,
      credentials: 'same-origin',
      headers: { Accept: 'application/json', ...headers },
      signal,
    };
    const token = csrfToken();
    if (token && method !== 'GET') opts.headers['X-CSRFToken'] = token;
    if (body instanceof FormData) {
      opts.body = body;
    } else if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    if (params) {
      const qs = new URLSearchParams(
        Object.entries(params).filter(([, v]) => v !== '' && v != null)
      ).toString();
      if (qs) url += (url.includes('?') ? '&' : '?') + qs;
    }

    let res;
    try {
      res = await fetch(url, opts);
    } catch (err) {
      if (err.name === 'AbortError') throw err;
      throw new ApiError('Network error. Check your connection and try again.', 0);
    }

    let payload = null;
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) {
      try { payload = await res.json(); } catch (_) { /* ignore */ }
    }

    if (res.status === 401) {
      // Session expired: send the user to the backend login page.
      const loginUrl = (document.body.dataset.loginUrl) || '/';
      window.location.assign(loginUrl);
      throw new ApiError('Your session has expired.', 401, payload);
    }
    if (res.status === 403) {
      throw new ApiError((payload && payload.message) || 'You do not have permission to do that.', 403, payload);
    }
    if (!res.ok) {
      const msg = (payload && (payload.message || payload.error)) || `Request failed (${res.status}).`;
      throw new ApiError(msg, res.status, payload);
    }
    return payload;
  }

  const Api = {
    request,
    get: (url, params, o) => request(url, { ...o, method: 'GET', params }),
    post: (url, body, o) => request(url, { ...o, method: 'POST', body }),
    put: (url, body, o) => request(url, { ...o, method: 'PUT', body }),
    patch: (url, body, o) => request(url, { ...o, method: 'PATCH', body }),
    del: (url, o) => request(url, { ...o, method: 'DELETE' }),
    ApiError,
  };

  global.GYMORA = global.GYMORA || {};
  global.GYMORA.Api = Api;
})(window);
