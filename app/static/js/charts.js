/* Dashboard charts. Each <canvas data-chart-url data-chart-key data-chart-type> loads real data from the backend. */
(function () {
  'use strict';
  const cache = {};
  const palette = ['#FF7A00', '#FF9F43', '#22C55E', '#F59E0B', '#EF4444'];

  function fetchOnce(url) {
    cache[url] = cache[url] || window.GYMORA.Api.get(url);
    return cache[url];
  }

  async function draw(canvas) {
    const holder = canvas.parentElement;
    try {
      if (typeof Chart === 'undefined') throw new Error('The chart library could not load. Check your internet connection and try again.');
      const data = (await fetchOnce(canvas.dataset.chartUrl))[canvas.dataset.chartKey];
      const type = canvas.dataset.chartType || 'bar';
      const total = (data.datasets[0].data || []).reduce((a, b) => a + b, 0);
      if (!total) { window.GYMORA.UI.empty(holder, { icon: 'bi-bar-chart', title: 'No data yet', text: 'This chart fills in as activity is recorded.' }); return; }
      const round = type === 'doughnut' || type === 'pie';
      data.datasets.forEach((d) => {
        d.backgroundColor = round ? ['#22C55E', '#F59E0B'] : 'rgba(255,122,0,.55)';
        d.borderColor = round ? '#202429' : '#FF7A00';
        d.borderWidth = round ? 2 : (type === 'line' ? 2 : 1);
        if (type === 'line') { d.tension = .3; d.fill = true; d.backgroundColor = 'rgba(255,122,0,.15)'; }
        if (type === 'bar') d.borderRadius = 6;
      });
      new Chart(canvas, {
        type, data,
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: { legend: { display: round, labels: { color: '#A0A5AB' } } },
          scales: round ? {} : {
            x: { ticks: { color: '#A0A5AB' }, grid: { display: false } },
            y: { beginAtZero: true, ticks: { color: '#A0A5AB', precision: 0 }, grid: { color: '#2c3138' } },
          },
        },
      });
    } catch (err) {
      window.GYMORA.UI.errorState(holder, err.message, () => window.location.reload());
    }
  }
  document.addEventListener('DOMContentLoaded', () => document.querySelectorAll('canvas[data-chart-url]').forEach(draw));
})();
