const root = document.documentElement;
const themeButton = document.getElementById('mcThemeToggle');
const languageForm = document.getElementById('mcLanguageForm');
const languageButton = document.getElementById('mcLanguageToggle');
const fullscreenButton = document.getElementById('mcFullscreenBtn');
const motionOff = () => root.dataset.motionActive === '0';
const reducedMotion = motionOff();

const updateThemeButton = (theme) => {
  if (!themeButton) return;
  const isLight = theme === 'light';
  const label = themeButton.getAttribute(isLight ? 'data-label-dark' : 'data-label-light');
  themeButton.setAttribute('aria-pressed', String(isLight));
  if (label) {
    themeButton.setAttribute('aria-label', label);
    themeButton.title = label;
  }
};

const applyTheme = (theme) => {
  root.dataset.theme = theme;
  updateThemeButton(theme);
  try {
    window.localStorage.setItem('medical-center-theme', theme);
  } catch {
    // Keep the in-memory theme switch working when storage is blocked.
  }
};

const switchTheme = () => {
  const nextTheme = root.dataset.theme === 'light' ? 'dark' : 'light';
  const change = () => applyTheme(nextTheme);
  if (!reducedMotion && typeof document.startViewTransition === 'function') {
    try {
      document.startViewTransition(change);
      return;
    } catch {
      // Continue with an immediate theme update if the transition cannot start.
    }
  }
  change();
};

if (themeButton) {
  updateThemeButton(root.dataset.theme ?? 'dark');
  themeButton.addEventListener('click', switchTheme);
}

if (languageForm && languageButton) {
  languageButton.addEventListener('click', () => {
    const nextLanguage = root.lang === 'ar' ? 'en' : 'ar';
    try {
      window.localStorage.setItem('medical-center-lang', nextLanguage);
    } catch {
      // The Django language cookie and form submission remain authoritative.
    }
    const languageField = languageForm.querySelector('input[name="language"]');
    if (languageField) languageField.value = nextLanguage;
    languageForm.submit();
  });
}

if (fullscreenButton && document.fullscreenEnabled) {
  fullscreenButton.hidden = false;
  fullscreenButton.addEventListener('click', async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await document.documentElement.requestFullscreen();
      }
    } catch {
      // Fullscreen is optional and may be denied by the browser or device policy.
    }
  });
}


const revealItems = document.querySelectorAll('.mc-reveal');
if (revealItems.length) {
  const canUseScrollTimeline = window.CSS?.supports?.('animation-timeline: view()') ?? false;
  if (reducedMotion || canUseScrollTimeline || !('IntersectionObserver' in window)) {
    revealItems.forEach((item) => item.classList.add('is-visible'));
  } else {
    const revealObserver = new IntersectionObserver((entries, observer) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const item = entry.target;
        item.classList.add('is-visible');
        if (typeof item.animate === 'function') {
          item.animate(
            [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'translateY(0)' }],
            { duration: 480, delay: Number(item.dataset.revealDelay ?? 0), easing: 'cubic-bezier(.2,.7,.2,1)', fill: 'both' },
          );
        }
        observer.unobserve(item);
      });
    }, { threshold: 0.08, rootMargin: '0px 0px -24px 0px' });
    revealItems.forEach((item) => revealObserver.observe(item));
  }
}

const countTargets = document.querySelectorAll('[data-count]');
const formatCount = (value, element) => {
  const decimals = Math.max(0, Math.min(4, Number(element.dataset.countDecimals ?? 0)));
  const formatted = new Intl.NumberFormat(root.lang || 'en', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
  return `${element.dataset.countPrefix ?? ''}${formatted}${element.dataset.countSuffix ?? ''}`;
};

const animateCount = (element) => {
  const target = Number(element.dataset.count);
  if (!Number.isFinite(target)) return;
  if (reducedMotion) {
    element.textContent = formatCount(target, element);
    return;
  }
  const duration = Math.max(250, Math.min(1800, Number(element.dataset.countDuration ?? 850)));
  const start = performance.now();
  const update = (now) => {
    const progress = Math.min(1, (now - start) / duration);
    const eased = 1 - ((1 - progress) ** 3);
    element.textContent = formatCount(target * eased, element);
    if (progress < 1) requestAnimationFrame(update);
    else if (typeof element.animate === 'function') element.animate([{ opacity: .88 }, { opacity: 1 }], { duration: 180, easing: 'ease-out' });
  };
  requestAnimationFrame(update);
};

if (countTargets.length) {
  if (reducedMotion || !('IntersectionObserver' in window)) {
    countTargets.forEach(animateCount);
  } else {
    const countObserver = new IntersectionObserver((entries, observer) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        animateCount(entry.target);
        observer.unobserve(entry.target);
      });
    }, { threshold: 0.25 });
    countTargets.forEach((item) => countObserver.observe(item));
  }
}


/* Sidebar: keep scroll position between page loads and mark the single best-matching link as current. */
const sidebar = document.getElementById('appSidebar');
if (sidebar) {
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && sidebar.classList.contains('show')) {
      window.bootstrap?.Collapse?.getInstance(sidebar)?.hide();
    }
  });
  const links = [...sidebar.querySelectorAll('a.nav-link[href]')];
  const path = window.location.pathname;
  let best = null;
  let bestLength = 0;
  for (const link of links) {
    const target = new URL(link.getAttribute('href'), window.location.origin).pathname;
    const matches = target === '/' ? path === '/' : path === target || path.startsWith(target.endsWith('/') ? target : `${target}/`);
    if (matches && target.length > bestLength) {
      best = link;
      bestLength = target.length;
    }
  }
  if (best) {
    for (const link of links) {
      link.classList.remove('active');
      link.removeAttribute('aria-current');
    }
    best.classList.add('active');
    best.setAttribute('aria-current', 'page');
  }
  const storageKey = 'medical-center-sidebar-scroll';
  let restored = false;
  try {
    const saved = Number(window.sessionStorage.getItem(storageKey));
    if (Number.isFinite(saved) && saved > 0) {
      sidebar.scrollTop = saved;
      restored = true;
    }
  } catch {
    // Scroll restoration is only a convenience.
  }
  if (!restored && best) best.scrollIntoView({ block: 'center' });
  const save = () => {
    try {
      window.sessionStorage.setItem(storageKey, String(sidebar.scrollTop));
    } catch {
      // Ignore blocked storage.
    }
  };
  sidebar.addEventListener('scroll', save, { passive: true });
  window.addEventListener('pagehide', save);
}

/* Ctrl+K / Cmd+K (or "/" outside inputs) focuses the global search box. */
{
  const box = document.getElementById('mc-global-search');
  if (box) {
    document.addEventListener('keydown', (event) => {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((event.target || {}).tagName || '') || (event.target || {}).isContentEditable;
      if (((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') || (event.key === '/' && !typing)) {
        event.preventDefault();
        box.focus();
        box.select();
      }
    });
  }
}
