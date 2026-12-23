/* منتقي التاريخ والوقت والشهر (بدل عناصر المتصفح الأصلية التي تُرسم بحروف معكوسة وأرقام هندية في الواجهات العربية).
   تحسين تدريجي: بدون JS يبقى الحقل الأصلي type=date/time/month. القيمة المرسلة للخادم ثابتة دائماً:
   date=YYYY-MM-DD ، time=HH:MM ، month=YYYY-MM  (أرقام لاتينية). بلا مكتبات خارجية ولا أنماط مضمّنة. */
(() => {
  'use strict';
  const AR = (document.documentElement.lang || '').toLowerCase().startsWith('ar');
  const T = AR ? {
    months: ['كانون الثاني', 'شباط', 'آذار', 'نيسان', 'أيار', 'حزيران', 'تموز', 'آب', 'أيلول', 'تشرين الأول', 'تشرين الثاني', 'كانون الأول'],
    days: ['ح', 'ن', 'ث', 'ر', 'خ', 'ج', 'س'], // مرتّبة من الأحد؛ يبدأ العرض بالسبت
    weekStart: 6, today: 'اليوم', yesterday: 'أمس', pickMonth: 'اختيار الشهر والسنة', clear: 'مسح', open: 'فتح المنتقي', prev: 'السابق', next: 'التالي',
    hour: 'الساعة', minute: 'الدقيقة', now: 'الآن', invalid: 'قيمة غير صالحة', ok: 'تم',
    ph: { date: 'اختر التاريخ', time: 'اختر الوقت', month: 'اختر الشهر' },
  } : {
    months: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'],
    days: ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'],
    weekStart: 0, today: 'Today', yesterday: 'Yesterday', pickMonth: 'Pick month and year', clear: 'Clear', open: 'Open picker', prev: 'Previous', next: 'Next',
    hour: 'Hour', minute: 'Minute', now: 'Now', invalid: 'Invalid value', ok: 'Done',
    ph: { date: 'YYYY-MM-DD', time: 'HH:MM', month: 'YYYY-MM' },
  };
  const SELECTOR = 'input[type="date"], input[type="time"], input[type="month"]';
  const pad = (n, w = 2) => String(n).padStart(w, '0');
  const latin = (s) => s.replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)))
    .replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d)));
  const daysIn = (y, m) => new Date(y, m + 1, 0).getDate();
  const iso = (y, m, d) => `${pad(y, 4)}-${pad(m + 1)}-${pad(d)}`;
  const parseDate = (v) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v || '');
    if (!m) return null;
    const y = +m[1], mo = +m[2] - 1, d = +m[3];
    return mo >= 0 && mo < 12 && d >= 1 && d <= daysIn(y, mo) ? { y, m: mo, d } : null;
  };
  const parseMonth = (v) => {
    const m = /^(\d{4})-(\d{2})$/.exec(v || '');
    return m && +m[2] >= 1 && +m[2] <= 12 ? { y: +m[1], m: +m[2] - 1 } : null;
  };
  const parseTime = (v) => {
    const m = /^(\d{2}):(\d{2})$/.exec(v || '');
    return m && +m[1] < 24 && +m[2] < 60 ? { h: +m[1], i: +m[2] } : null;
  };
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  };
  const btn = (cls, text, label) => {
    const b = el('button', cls, text);
    b.type = 'button';
    if (label) b.setAttribute('aria-label', label);
    return b;
  };

  let openPopup = null;
  const closeAll = () => { if (openPopup) { openPopup.close(); openPopup = null; } };
  document.addEventListener('mousedown', (e) => { if (openPopup && !openPopup.wrap.contains(e.target) && !(openPopup.body && openPopup.body.contains(e.target))) closeAll(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeAll(); });

  const mask = (type, raw) => {
    const d = latin(raw).replace(/\D/g, '');
    if (type === 'date') return d.slice(0, 4) + (d.length > 4 ? '-' + d.slice(4, 6) : '') + (d.length > 6 ? '-' + d.slice(6, 8) : '');
    if (type === 'month') return d.slice(0, 4) + (d.length > 4 ? '-' + d.slice(4, 6) : '');
    return d.slice(0, 2) + (d.length > 2 ? ':' + d.slice(2, 4) : '');
  };

  // قيم الخادم المبدئية قد تأتي بصيغة مختلفة (وقت بثوانٍ 09:00:00، أو تاريخ 11/12/2026): نحوّلها للصيغة الثابتة.
  const normalize = (type, raw) => {
    const v = latin(String(raw || '')).trim();
    if (!v) return '';
    let m;
    if (type === 'time') return (m = /^(\d{1,2}):(\d{2})(?::\d{2}(?:\.\d+)?)?$/.exec(v)) ? `${pad(+m[1])}:${m[2]}` : v;
    if (type === 'date') {
      if ((m = /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})/.exec(v))) return `${m[1]}-${pad(+m[2])}-${pad(+m[3])}`;
      if ((m = /^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/.exec(v))) return `${m[3]}-${pad(+m[2])}-${pad(+m[1])}`;
      return v;
    }
    return (m = /^(\d{4})[-/.](\d{1,2})/.exec(v)) ? `${m[1]}-${pad(+m[2])}` : v;
  };

  const enhance = (input) => {
    const type = input.type;
    if (input.dataset.mcPicker || !T.ph[type]) return;
    input.dataset.mcPicker = type;
    const minStr = input.getAttribute('min') || '';
    const maxStr = input.getAttribute('max') || '';
    const wrap = el('span', 'mc-date-wrap');
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    const initial = normalize(type, input.value);
    input.type = 'text';
    input.value = initial;
    input.setAttribute('autocomplete', 'off');
    input.setAttribute('inputmode', 'numeric');
    input.setAttribute('dir', 'ltr');
    input.setAttribute('placeholder', T.ph[type]);
    input.setAttribute('title', { date: 'YYYY-MM-DD', time: 'HH:MM', month: 'YYYY-MM' }[type]);
    input.setAttribute('maxlength', type === 'date' ? '10' : type === 'month' ? '7' : '5');
    input.classList.add('mc-date-input');
    const toggle = btn('mc-date-btn', '', T.open);
    toggle.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      (type === 'time'
        ? '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'
        : '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M8 3v4M16 3v4M3 10h18"/>') + '</svg>';
    wrap.appendChild(toggle);

    const parse = type === 'date' ? parseDate : type === 'month' ? parseMonth : parseTime;
    const fire = () => {
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
    };
    const setValue = (v) => { input.value = v; input.setCustomValidity(''); fire(); };
    const validate = () => {
      const v = input.value.trim();
      const ok = !v || (parse(v) && (!minStr || v >= minStr) && (!maxStr || v <= maxStr));
      input.setCustomValidity(ok ? '' : T.invalid);
      return ok;
    };
    input.addEventListener('input', () => {
      const next = mask(type, input.value);
      if (next !== input.value) input.value = next;
      validate();
    });
    input.addEventListener('blur', validate);
    input.addEventListener('keydown', (e) => { if (e.key === 'ArrowDown' && !openPopup) { e.preventDefault(); open(); } });

    let popup = null;
    const state = { y: 0, m: 0, view: 'days' };
    const build = () => {
      const pop = el('div', 'mc-pop');
      pop.setAttribute('role', 'dialog');
      pop.addEventListener('mousedown', (e) => e.preventDefault());
      popup.body = pop;
      return pop;
    };
    const place = () => {
      if (!popup || !popup.body) return;
      const pop = popup.body, r = wrap.getBoundingClientRect();
      const vw = document.documentElement.clientWidth, vh = window.innerHeight;
      pop.style.minWidth = Math.max(280, Math.round(r.width)) + 'px';
      const w = pop.offsetWidth, h = pop.offsetHeight;
      let left = AR ? r.right - w : r.left;
      left = Math.max(8, Math.min(left, vw - w - 8));
      let top = r.bottom + 6;
      if (top + h > vh - 8 && r.top - h - 6 > 8) top = r.top - h - 6;
      top = Math.max(8, Math.min(top, vh - h - 8));
      pop.style.left = left + 'px';
      pop.style.top = top + 'px';
    };
    const render = () => {
      renderBody();
      place();
    };
    const renderBody = () => {
      const pop = popup.body;
      pop.replaceChildren();
      const cur = parse(input.value);
      const now = new Date();
      if (type === 'time') return renderTime(pop, cur);
      const head = el('div', 'mc-pop-head');
      const step = (delta) => {
        if (type === 'month' || state.view === 'months') state.y += delta; else { state.m += delta; if (state.m < 0) { state.m = 11; state.y -= 1; } if (state.m > 11) { state.m = 0; state.y += 1; } }
        render();
      };
      const prev = btn('mc-pop-nav', AR ? '›' : '‹', T.prev), next = btn('mc-pop-nav', AR ? '‹' : '›', T.next);
      prev.addEventListener('click', () => step(-1)); next.addEventListener('click', () => step(1));
      const monthsView = type === 'month' || state.view === 'months';
      let title;
      if (type === 'date') {
        title = btn('mc-pop-title mc-pop-title-btn', monthsView ? String(state.y) : `${T.months[state.m]} ${state.y}`, T.pickMonth);
        title.addEventListener('click', () => { state.view = monthsView ? 'days' : 'months'; render(); });
      } else title = el('span', 'mc-pop-title', String(state.y));
      head.append(AR ? next : prev, title, AR ? prev : next);
      if (type === 'date' && !monthsView) {
        const yPrev = btn('mc-pop-nav mc-pop-year', '«', T.prev), yNext = btn('mc-pop-nav mc-pop-year', '»', T.next);
        yPrev.addEventListener('click', () => { state.y -= 1; render(); }); yNext.addEventListener('click', () => { state.y += 1; render(); });
        head.prepend(AR ? yNext : yPrev); head.append(AR ? yPrev : yNext);
      }
      pop.appendChild(head);
      if (monthsView) {
        const grid = el('div', 'mc-pop-months');
        T.months.forEach((name, i) => {
          const v = `${pad(state.y, 4)}-${pad(i + 1)}`;
          const b = btn('mc-pop-cell' + (cur && cur.y === state.y && cur.m === i ? ' is-selected' : ''), name);
          if ((minStr && v < minStr.slice(0, 7)) || (maxStr && v > maxStr.slice(0, 7))) b.disabled = true;
          b.addEventListener('click', () => {
            if (type === 'date') { state.m = i; state.view = 'days'; render(); return; }
            setValue(v); closeAll(); input.focus();
          });
          grid.appendChild(b);
        });
        pop.appendChild(grid);
      } else {
        const names = el('div', 'mc-pop-week');
        for (let i = 0; i < 7; i++) names.appendChild(el('span', '', T.days[(T.weekStart + i) % 7]));
        pop.appendChild(names);
        const grid = el('div', 'mc-pop-days');
        const firstDow = new Date(state.y, state.m, 1).getDay(); // 0=الأحد
        const lead = (firstDow - T.weekStart + 7) % 7;
        for (let i = 0; i < lead; i++) grid.appendChild(el('span', 'mc-pop-gap'));
        for (let d = 1; d <= daysIn(state.y, state.m); d++) {
          const v = iso(state.y, state.m, d);
          const isToday = d === now.getDate() && state.m === now.getMonth() && state.y === now.getFullYear();
          const b = btn('mc-pop-cell' + (cur && cur.y === state.y && cur.m === state.m && cur.d === d ? ' is-selected' : '') + (isToday ? ' is-today' : ''), String(d));
          if ((minStr && v < minStr) || (maxStr && v > maxStr)) b.disabled = true;
          b.addEventListener('click', () => { setValue(v); closeAll(); input.focus(); });
          grid.appendChild(b);
        }
        pop.appendChild(grid);
      }
      const foot = el('div', 'mc-pop-foot');
      const todayBtn = btn('mc-pop-link', T.today);
      todayBtn.addEventListener('click', () => {
        const v = type === 'month' ? `${pad(now.getFullYear(), 4)}-${pad(now.getMonth() + 1)}` : iso(now.getFullYear(), now.getMonth(), now.getDate());
        setValue(v); closeAll(); input.focus();
      });
      const clearBtn = btn('mc-pop-link', T.clear);
      clearBtn.addEventListener('click', () => { setValue(''); closeAll(); input.focus(); });
      foot.append(todayBtn);
      if (type === 'date') {
        const yBtn = btn('mc-pop-link', T.yesterday);
        yBtn.addEventListener('click', () => { const y = new Date(now.getTime() - 86400000); setValue(iso(y.getFullYear(), y.getMonth(), y.getDate())); closeAll(); input.focus(); });
        foot.append(yBtn);
      }
      foot.append(clearBtn);
      pop.appendChild(foot);
    };
    const renderTime = (pop, cur) => {
      let h = cur ? cur.h : null, i = cur ? cur.i : null;
      const commit = () => { if (h != null && i != null) setValue(`${pad(h)}:${pad(i)}`); };
      const cols = el('div', 'mc-pop-time');
      const hoursCol = el('div', 'mc-pop-col'); hoursCol.appendChild(el('div', 'mc-pop-colhead', T.hour));
      const hoursGrid = el('div', 'mc-pop-grid6');
      for (let x = 0; x < 24; x++) {
        const b = btn('mc-pop-cell' + (h === x ? ' is-selected' : ''), pad(x));
        b.addEventListener('click', () => { h = x; if (i == null) i = 0; commit(); render(); });
        hoursGrid.appendChild(b);
      }
      hoursCol.appendChild(hoursGrid);
      const minCol = el('div', 'mc-pop-col'); minCol.appendChild(el('div', 'mc-pop-colhead', T.minute));
      const minGrid = el('div', 'mc-pop-grid4');
      for (let x = 0; x < 60; x += 5) {
        const b = btn('mc-pop-cell' + (i === x ? ' is-selected' : ''), pad(x));
        b.addEventListener('click', () => { i = x; if (h == null) h = 0; commit(); render(); });
        minGrid.appendChild(b);
      }
      minCol.appendChild(minGrid);
      cols.append(hoursCol, minCol);
      pop.appendChild(cols);
      const foot = el('div', 'mc-pop-foot');
      const nowBtn = btn('mc-pop-link', T.now);
      nowBtn.addEventListener('click', () => { const d = new Date(); setValue(`${pad(d.getHours())}:${pad(d.getMinutes())}`); closeAll(); input.focus(); });
      const clearBtn = btn('mc-pop-link', T.clear);
      clearBtn.addEventListener('click', () => { setValue(''); closeAll(); input.focus(); });
      const done = btn('mc-pop-link mc-pop-done', T.ok);
      done.addEventListener('click', () => { closeAll(); input.focus(); });
      foot.append(nowBtn, clearBtn, done);
      pop.appendChild(foot);
    };
    const open = () => {
      if (openPopup && openPopup.wrap === wrap) return closeAll();
      closeAll();
      const cur = parse(input.value);
      const d = new Date();
      state.view = 'days';
      state.y = cur ? cur.y : d.getFullYear();
      state.m = cur && cur.m != null ? cur.m : d.getMonth();
      const onMove = () => place();
      popup = { wrap, body: null, close: () => {
        if (popup && popup.body) popup.body.remove();
        window.removeEventListener('resize', onMove); window.removeEventListener('scroll', onMove, true);
        toggle.setAttribute('aria-expanded', 'false');
      } };
      document.body.appendChild(build());
      window.addEventListener('resize', onMove); window.addEventListener('scroll', onMove, true);
      toggle.setAttribute('aria-expanded', 'true');
      render();
      openPopup = popup;
    };
    toggle.addEventListener('click', open);
    input.addEventListener('dblclick', open);
    validate();
  };

  const scan = (node) => {
    if (!(node instanceof Element)) return;
    if (node.matches(SELECTOR)) enhance(node);
    node.querySelectorAll(SELECTOR).forEach(enhance);
  };
  const run = () => {
    scan(document.body);
    new MutationObserver((records) => records.forEach((r) => r.addedNodes.forEach(scan)))
      .observe(document.body, { childList: true, subtree: true });
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run); else run();
})();
