/* Staff sign-in page behavior: language/theme controls and form UX. Classic deferred script, no inline handlers (CSP).
   Authentication itself is the real Django POST: this script only validates required fields client-side and then
   submits the form natively; it never simulates a sign-in. Language switching is handled by login-bridge.js (reload). */
(() => {
  'use strict';

  // Tell the next page it was reached from the login screen (mc-motion.js turns it into data-from="login" for the exit timing).
  window.addEventListener('pagehide', () => { try { window.sessionStorage.setItem('mc-from', 'login'); } catch (error) { /* ignore */ } });

  const root = document.documentElement;
  const state = { lang: 'ar', light: false };
  const $ = (id) => document.getElementById(id);

  const translations = {
    ar: {
      pageTitle: 'مركزنا الطبي | تسجيل الدخول', skip: 'انتقل إلى نموذج الدخول',
      brandName: 'مركزنا الطبي', brandSub: 'نظام إدارة المركز الطبي',
      kicker: 'بوابة الكوادر الطبية والإدارية', heroTitle: 'دقة سريرية. رعاية إنسانية.',
      heroDescription: 'منصة واحدة تربط المواعيد والسجلات الطبية والمختبر والصيدلية والمحاسبة، بصلاحيات منظّمة وخصوصية محفوظة لكل مستشفى.',
      featureOneTitle: 'خصوصية بالتصميم', featureOneText: 'عزل بيانات كل مستشفى ووصول حسب الدور',
      featureTwoTitle: 'سجل مترابط', featureTwoText: 'من الاستقبال إلى المختبر والصيدلية',
      featureThreeTitle: 'وصول موثّق', featureThreeText: 'تسجيل كل عملية وحماية بخطوتين',
      welcome: 'تسجيل الدخول', loginIntro: 'أدخل بيانات حسابك للمتابعة إلى نظام المركز الطبي',
      usernameLabel: 'اسم المستخدم', passwordLabel: 'كلمة المرور',
      usernameError: 'أدخل اسم المستخدم للمتابعة.', passwordError: 'أدخل كلمة المرور للمتابعة.',
      remember: 'تذكرني', forgot: 'نسيت كلمة المرور؟', loginButton: 'تسجيل الدخول', signingIn: 'جارٍ التحقق…',
      twofaNote: 'إذا كان حسابك مفعّلاً بالتحقق بخطوتين، سيُطلب منك رمز التحقق في الخطوة التالية.',
      accessPolicy: 'الحسابات تُنشأ وتُدار من قبل إدارة المركز. هذه البوابة مخصّصة للكوادر المخوّلة فقط.',
      portalLink: 'هل أنت مريض؟ انتقل إلى بوابة المريض',
      showPassword: 'إظهار كلمة المرور', hidePassword: 'إخفاء كلمة المرور',
      requiredFields: 'يرجى إدخال اسم المستخدم وكلمة المرور.', capsOn: 'مفتاح Caps Lock مفعّل.',
      resetInfo: 'لاستعادة كلمة المرور، استخدم إجراء الاستعادة المعتمد في المركز أو تواصل مع مسؤول النظام.',
      themeLabel: 'تبديل المظهر', languageLabel: 'Switch language'
    },
    en: {
      pageTitle: 'Our Medical Center | Sign in', skip: 'Skip to sign-in form',
      brandName: 'Medical Center', brandSub: 'Medical Center Management System',
      kicker: 'Clinical & administrative staff portal', heroTitle: 'Clinical precision. Human care.',
      heroDescription: 'One platform connecting appointments, medical records, laboratory, pharmacy and accounting, with organized permissions and privacy kept separate for every hospital.',
      featureOneTitle: 'Privacy by design', featureOneText: 'Each hospital\u2019s data is isolated; role-based access',
      featureTwoTitle: 'Connected record', featureTwoText: 'From reception to laboratory and pharmacy',
      featureThreeTitle: 'Accountable access', featureThreeText: 'Every action logged; two-step verification',
      welcome: 'Sign in', loginIntro: 'Enter your account details to continue to the medical center system',
      usernameLabel: 'Username', passwordLabel: 'Password',
      usernameError: 'Enter your username to continue.', passwordError: 'Enter your password to continue.',
      remember: 'Remember me', forgot: 'Forgot password?', loginButton: 'Sign in', signingIn: 'Verifying…',
      twofaNote: 'If your account uses two-step verification, you will be asked for the code in the next step.',
      accessPolicy: 'Accounts are created and managed by the center administration. This portal is for authorized staff only.',
      portalLink: 'Are you a patient? Go to the patient portal',
      showPassword: 'Show password', hidePassword: 'Hide password',
      requiredFields: 'Please enter your username and password.', capsOn: 'Caps Lock is on.',
      resetInfo: 'Use the center\u2019s approved recovery process or contact the system administrator to reset your password.',
      themeLabel: 'Toggle appearance', languageLabel: '\u062a\u0628\u062f\u064a\u0644 \u0627\u0644\u0644\u063a\u0629'
    }
  };
  const t = (key) => translations[state.lang][key];

  const languageToggle = $('languageToggle');
  const themeToggle = $('themeToggle');
  const toast = $('toast');
  const password = $('password');
  const togglePassword = $('togglePassword');
  const loginForm = $('loginForm');
  const username = $('username');
  const usernameError = $('usernameError');
  const passwordError = $('passwordError');
  const formAlert = $('formAlert');
  const loginButton = $('loginButton');
  const capsWarning = $('capsWarning');
  const cardContent = document.querySelector('.card-content');
  let toastTimer = 0;

  function setLanguage(lang) {
    state.lang = lang;
    document.title = t('pageTitle');
    try { localStorage.setItem('medical-center-lang', lang); } catch (_) { /* storage may be disabled */ }
    root.lang = lang;
    root.dir = lang === 'ar' ? 'rtl' : 'ltr';
    document.querySelectorAll('[data-i18n]').forEach((element) => {
      const key = element.getAttribute('data-i18n');
      if (translations[lang][key] !== undefined) element.textContent = translations[lang][key];
    });
    $('langAr').classList.toggle('active', lang === 'ar');
    $('langEn').classList.toggle('active', lang === 'en');
    languageToggle.setAttribute('aria-label', t('languageLabel'));
    themeToggle.setAttribute('aria-label', t('themeLabel'));
    togglePassword.setAttribute('aria-label', password.type === 'password' ? t('showPassword') : t('hidePassword'));
  }

  function setTheme(theme) {
    state.light = theme === 'light';
    root.setAttribute('data-theme', theme);
    themeToggle.setAttribute('aria-pressed', String(!state.light));
    try { localStorage.setItem('medical-center-theme', theme); } catch (_) { /* storage may be disabled */ }
  }

  function showToast(message) {
    toast.textContent = message;
    toast.classList.add('show');
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => toast.classList.remove('show'), 4200);
  }

  function shakeCard() { cardContent.classList.remove('shake'); void cardContent.offsetWidth; cardContent.classList.add('shake'); }
  function setFieldError(input, messageElement, invalid) {
    messageElement.classList.toggle('visible', invalid);
    input.setAttribute('aria-invalid', String(invalid));
    if (invalid) input.setAttribute('aria-describedby', messageElement.id); else input.removeAttribute('aria-describedby');
  }
  function setLoading(on) {
    const label = loginButton.querySelector('span[data-i18n]');
    const key = on ? loginButton.dataset.busy : loginButton.dataset.idle;
    loginButton.disabled = on;
    loginButton.classList.toggle('loading', on);
    loginButton.setAttribute('aria-busy', String(on));
    label.setAttribute('data-i18n', key);
    label.textContent = t(key);
  }

  languageToggle.addEventListener('click', () => setLanguage(state.lang === 'ar' ? 'en' : 'ar'));
  themeToggle.addEventListener('click', () => setTheme(state.light ? 'dark' : 'light'));

  const EYE = '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>';
  togglePassword.addEventListener('click', () => {
    const show = password.type === 'password';
    password.type = show ? 'text' : 'password';
    togglePassword.setAttribute('aria-pressed', String(show));
    togglePassword.setAttribute('aria-label', show ? t('hidePassword') : t('showPassword'));
    $('eyeIcon').innerHTML = show ? EYE : EYE + '<path d="m3 3 18 18"/>';
  });

  loginForm.addEventListener('submit', (event) => {
    formAlert.classList.remove('visible');
    const invalidUsername = !username.value.trim();
    const invalidPassword = !password.value;
    setFieldError(username, usernameError, invalidUsername);
    setFieldError(password, passwordError, invalidPassword);
    if (invalidUsername || invalidPassword) {
      event.preventDefault();
      showToast(t('requiredFields'));
      shakeCard();
      (invalidUsername ? username : password).focus();
      return;
    }
    setLoading(true); // the browser now submits the real form (CSRF token and next included)
  });

  const syncCaps = (event) => capsWarning.classList.toggle('visible', Boolean(event.getModifierState && event.getModifierState('CapsLock')));
  password.addEventListener('keydown', syncCaps);
  password.addEventListener('keyup', syncCaps);
  password.addEventListener('blur', () => capsWarning.classList.remove('visible'));
  username.addEventListener('input', () => { setFieldError(username, usernameError, false); formAlert.classList.remove('visible'); });
  password.addEventListener('input', () => { setFieldError(password, passwordError, false); formAlert.classList.remove('visible'); });
  // login-bridge.js normally navigates to the real password-reset page; this is only the fallback if it did not load.
  $('forgotPassword').addEventListener('click', () => showToast(t('resetInfo')));

  try {
    const savedTheme = localStorage.getItem('medical-center-theme');
    if (savedTheme === 'light' || savedTheme === 'dark') setTheme(savedTheme); else setTheme(root.getAttribute('data-theme') === 'dark' ? 'dark' : 'light');
    const savedLang = localStorage.getItem('medical-center-lang');
    setLanguage(savedLang === 'en' || savedLang === 'ar' ? savedLang : 'ar');
  } catch (_) { setLanguage('ar'); }
  // Back/forward cache can restore the page with the busy state still on.
  window.addEventListener('pageshow', (event) => { if (event.persisted) setLoading(false); });
  // Server-side error text (already rendered by Django) must stay visible after language application.
})();
