/* Light or dark, as the person chose it; without a choice, as the system has it. Runs before the page is drawn. */
(function () {
  'use strict';
  try { const t = localStorage.getItem('ontodesk.theme'); if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t; } catch (_) { /* no storage: the system decides */ }
})();
