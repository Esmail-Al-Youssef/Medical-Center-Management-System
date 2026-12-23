(function () {
  'use strict';
  var root = document.documentElement;
  var script = document.currentScript;
  var resetUrl = '/accounts/password-reset/';
  try {
    if (script && script.src) {
      var parsed = new URL(script.src, window.location.href);
      resetUrl = parsed.searchParams.get('reset') || resetUrl;
    }
  } catch (_) {}

  function cookieValue(name) {
    var prefix = name + '=';
    var found = document.cookie.split(';').map(function (item) { return item.trim(); })
      .filter(function (item) { return item.indexOf(prefix) === 0; })[0];
    return found ? decodeURIComponent(found.slice(prefix.length)) : '';
  }
  function readStorage(key) {
    try { return window.localStorage.getItem(key); } catch (_) { return null; }
  }
  var savedTheme = readStorage('medical-center-theme');
  if (savedTheme !== 'dark' && savedTheme !== 'light') {
    savedTheme = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
  }
  var savedLang = readStorage('medical-center-lang');
  if (savedLang !== 'ar' && savedLang !== 'en') {
    savedLang = cookieValue('django_language') || root.lang || 'ar';
  }
  if (savedLang !== 'ar' && savedLang !== 'en') savedLang = 'ar';
  root.setAttribute('data-theme', savedTheme);
  root.setAttribute('lang', savedLang);
  root.setAttribute('dir', savedLang === 'ar' ? 'rtl' : 'ltr');

  function persistLanguage(lang) {
    try { window.localStorage.setItem('medical-center-lang', lang); } catch (_) {}
    document.cookie = 'django_language=' + encodeURIComponent(lang) + '; path=/; max-age=31536000; samesite=lax';
    root.setAttribute('lang', lang);
    root.setAttribute('dir', lang === 'ar' ? 'rtl' : 'ltr');
  }
  function attach() {
    var languageToggle = document.getElementById('languageToggle');
    if (languageToggle) {
      languageToggle.addEventListener('click', function (event) {
        event.preventDefault();
        event.stopImmediatePropagation();
        var nextLanguage = (readStorage('medical-center-lang') || root.lang) === 'ar' ? 'en' : 'ar';
        persistLanguage(nextLanguage);
        window.location.reload();
      }, true);
    }
    var forgot = document.getElementById('forgotPassword');
    if (forgot) {
      forgot.addEventListener('click', function (event) {
        event.preventDefault();
        event.stopImmediatePropagation();
        window.location.assign(resetUrl);
      }, true);
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', attach, { once: true });
  else attach();
})();
