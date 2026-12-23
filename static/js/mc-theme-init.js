const root = document.documentElement;
let theme = null;

try {
  theme = window.localStorage.getItem('medical-center-theme');
} catch {
  // Storage may be unavailable in private browsing or restricted contexts.
}

if (theme !== 'dark' && theme !== 'light') {
  theme = window.matchMedia?.('(prefers-color-scheme: light)')?.matches ? 'light' : 'dark';
}

// Locale and text direction are server-owned; only the theme is initialized here.
root.dataset.theme = theme;
