/* ==========================================================================
   千首名篇 · 以句定次 — 前端交互（纯原生 JS，离线可用）
   ========================================================================== */
(function () {
  'use strict';

  if (!window.CSS || !CSS.escape) {
    window.CSS = window.CSS || {};
    CSS.escape = s => String(s).replace(/[^a-zA-Z0-9_-]/g, ch => '\\' + ch.charCodeAt(0).toString(16) + ' ');
  }

  const DATA = window.POEMS_DATA;
  if (!DATA || !Array.isArray(DATA.poems) || !DATA.poems.length) {
    const listEl = document.getElementById('poem-list');
    if (listEl) {
      listEl.innerHTML = '<div class="empty-state" style="grid-column:1/-1"><p class="empty-title">数据文件未能载入</p><p class="empty-sub">请确认 data/poems.js 与 index.html 在同一目录下，然后刷新页面。</p></div>';
    }
    return;
  }

  const POEMS = DATA.poems.slice().sort((a, b) => a.r - b.r);
  const META = DATA.meta || {};
  const BY_ID = new Map(POEMS.map(p => [String(p.id), p]));
  const BY_RANK = new Map(POEMS.map(p => [p.r, p]));

  /* ---------------- 存储工具 ---------------- */
  const store = {
    get(k, fallback) {
      try { const v = localStorage.getItem(k); return v === null ? fallback : v; } catch (e) { return fallback; }
    },
    set(k, v) {
      try { localStorage.setItem(k, v); } catch (e) { /* file:// 受限时退化为内存态 */ }
    }
  };

  function loadFavs() {
    try {
      const arr = JSON.parse(store.get('poet1000.favs', '[]'));
      return new Set(Array.isArray(arr) ? arr.map(String) : []);
    } catch (e) { return new Set(); }
  }
  function saveFavs() {
    store.set('poet1000.favs', JSON.stringify(Array.from(state.favorites)));
  }

  function loadLikedSet() {
    try {
      const arr = JSON.parse(store.get('poet1000.liked', '[]'));
      return new Set(Array.isArray(arr) ? arr.map(String) : []);
    } catch (e) { return new Set(); }
  }
  function loadLikesMap() {
    try {
      const obj = JSON.parse(store.get('poet1000.likesCache', '{}'));
      if (!obj || typeof obj !== 'object') return {};
      const clean = {};
      Object.keys(obj).forEach(k => { clean[k] = Math.max(0, Number(obj[k]) || 0); });
      return clean;
    } catch (e) { return {}; }
  }
  function loadPendingLikes() {
    try {
      const obj = JSON.parse(store.get('poet1000.pendingLikes', '{}'));
      if (!obj || typeof obj !== 'object') return {};
      const clean = {};
      Object.keys(obj).forEach(k => {
        const d = Number(obj[k]);
        if (Number.isInteger(d) && d !== 0) clean[k] = d;
      });
      return clean;
    } catch (e) { return {}; }
  }

  /* ---------------- 文本工具 ---------------- */
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function cnNum(n) {
    const d = '零一二三四五六七八九';
    if (n < 10) return d[n];
    if (n < 20) return '十' + (n % 10 ? d[n % 10] : '');
    if (n < 100) return d[Math.floor(n / 10)] + '十' + (n % 10 ? d[n % 10] : '');
    if (n === 100) return '一百';
    if (n < 1000) {
      const head = d[Math.floor(n / 100)] + '百';
      const r = n % 100;
      if (!r) return head;
      if (r < 10) return head + '零' + d[r];
      return head + cnNum(r);
    }
    return '一千';
  }

  function volCn(vol) {
    const arr = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十'];
    return arr[Math.max(0, Math.min(9, (vol || 1) - 1))];
  }

  // spans 为 JS UTF-16 码元下标，用 slice 精确截取
  function inlineHighlightHTML(text, spans) {
    if (!Array.isArray(spans) || !spans.length) return esc(text);
    const clean = [];
    const sorted = spans.slice().sort((a, b) => a[0] - b[0]);
    for (const sp of sorted) {
      if (!sp || sp.length < 2) continue;
      const s = Math.max(0, Math.min(text.length, Number(sp[0])));
      const e = Math.max(0, Math.min(text.length, Number(sp[1])));
      const lastEnd = clean.length ? clean[clean.length - 1][1] : 0;
      if (e <= s || s < lastEnd) continue;
      clean.push([s, e]);
    }
    if (!clean.length) return esc(text);
    let out = '';
    let pos = 0;
    for (const [s, e] of clean) {
      out += esc(text.slice(pos, s));
      out += '<mark class="hl">' + esc(text.slice(s, e)) + '</mark>';
      pos = e;
    }
    out += esc(text.slice(pos));
    return out;
  }

  // 竖排：每个换行符分隔的诗文行各作一列，配合 row-reverse 从右向左排布
  function verticalLinesHTML(text, spans, preface) {
    const sp = Array.isArray(spans) ? spans : [];
    let out = '';
    if (preface) {
      out += '<div class="v-line v-preface">' + esc(preface) + '</div>';
    }
    const lines = String(text || '').split('\n');
    let offset = 0;
    for (const ln of lines) {
      const lineStart = offset;
      const lineEnd = offset + ln.length;
      if (ln.trim()) {
        const rel = [];
        for (const pair of sp) {
          if (!pair || pair.length < 2) continue;
          const s = Number(pair[0]), e = Number(pair[1]);
          if (s >= lineStart && e <= lineEnd && e > s) rel.push([s - lineStart, e - lineStart]);
        }
        out += '<div class="v-line">' + inlineHighlightHTML(ln, rel) + '</div>';
      }
      offset = lineEnd + 1;
    }
    return out;
  }

  function normalizeSearchToken(t) {
    return t.toLowerCase().replace(/[「」『』《》〈〉“”‘’"'\[\]（）()]/g, '');
  }

  const hayCache = new Map();
  function haystack(p) {
    let h = hayCache.get(p.id);
    if (!h) {
      h = [
        p.title, ...(p.aliases || []), p.author, p.dynasty, p.era, p.form, p.genre,
        p.quote, ...(p.qs || []).map(q => q.t), ...(p.alt || []), p.text,
        ...(p.tags || []), ...(p.allCollections || p.collections || [])
      ].join(' ').toLowerCase();
      hayCache.set(p.id, h);
    }
    return h;
  }

  const ICONS = {
    bookmark: '<svg class="ico"><use href="#i-bookmark"/></svg>',
    bookmarkFill: '<svg class="ico"><use href="#i-bookmark-fill"/></svg>',
    heart: '<svg class="ico"><use href="#i-heart"/></svg>',
    heartFill: '<svg class="ico"><use href="#i-heart-fill"/></svg>',
    external: '<svg class="ico"><use href="#i-external"/></svg>',
    sound: '<svg class="ico"><use href="#i-sound"/></svg>',
    stop: '<svg class="ico"><use href="#i-stop"/></svg>',
    copy: '<svg class="ico"><use href="#i-copy"/></svg>'
  };

  /* ---------------- 主题与收藏 ---------------- */
  const initialTheme = store.get('poet1000.theme', 'paper');
  document.documentElement.dataset.theme = initialTheme === 'night' ? 'night' : 'paper';

  const state = {
    q: '',
    era: 'all',
    genre: 'all',
    special: 'all',
    theme: '',
    author: '',
    view: store.get('poet1000.view', 'full') === 'quote' ? 'quote' : 'full',
    favorites: loadFavs(),
    liked: loadLikedSet(),
    likes: loadLikesMap(),
    likeRank: false,
    filtered: POEMS.slice(),
    expanded: new Set(),
    filtersCollapsed: window.innerWidth <= 860
  };

  /* ---------------- 元素缓存 ---------------- */
  const $ = id => document.getElementById(id);
  const els = {
    list: $('poem-list'),
    empty: $('empty-state'),
    listEnd: $('list-end'),
    search: $('search-input'),
    searchClear: $('search-clear'),
    searchKbd: document.querySelector('.search-kbd'),
    barSearchBtn: $('bar-search-btn'),
    barSearchDot: $('bar-search-dot'),
    searchPopover: $('search-popover'),
    searchPopoverMask: $('search-popover-mask'),
    eraChips: $('era-chips'),
    themeSelect: $('theme-select'),
    resultText: $('result-count-text'),
    activeFilters: $('active-filters'),
    resetBtn: $('reset-filters'),
    toolbar: $('toolbar'),
    catalog: $('catalog'),
    favCount: $('fav-count'),
    authorsChips: $('authors-chips'),
    volumesGrid: $('volumes-grid'),
    toast: $('toast'),
    backTopFab: $('back-top-fab'),

    poemModal: $('poem-modal'),
    modalScroll: $('modal-scroll'),
    modalRankLabel: $('modal-rank-label'),
    modalBanxinVol: $('modal-banxin-vol'),
    modalBadges: $('modal-badges'),
    modalTitle: $('modal-title'),
    modalAuthor: $('modal-author'),
    modalQuoteText: $('modal-quote-text'),
    modalQuoteCaption: $('modal-quote-caption'),
    moreQuotesBox: $('more-quotes-box'),
    moreQuotesChips: $('more-quotes-chips'),
    modalTextWrap: $('modal-text-wrap'),
    modalText: $('modal-text'),
    modalThemes: $('modal-themes'),
    modalSourceLinks: $('modal-source-links'),
    modalCounter: $('modal-counter'),
    modalFavBtn: $('modal-fav'),
    modalLikeBtn: $('modal-like'),
    likeRankBtn: $('like-rank-btn'),
    likeRankNotice: $('like-rank-notice'),
    brandVisit: $('brand-visit'),
    modalReadBtn: $('modal-read'),

    methodModal: $('method-modal')
  };

  let toastTimer = null;
  function toast(msg) {
    if (!els.toast) return;
    els.toast.textContent = msg;
    els.toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => els.toast.classList.remove('show'), 2400);
  }

  /* ---------------- 静态概览与十卷 ---------------- */
  let heroYesPoem = null;
  let heroGemPoem = null;

  function quoteTwoLineHTML(q) {
    const clean = String(q || '').replace(/[。！]$/, '');
    const idx = clean.indexOf('，');
    if (idx > 0 && clean.length - idx - 1 <= 12) {
      return esc(clean.slice(0, idx + 1)) + '<br />' + esc(clean.slice(idx + 1));
    }
    const half = Math.ceil(clean.length / 2);
    return esc(clean.slice(0, half)) + '<br />' + esc(clean.slice(half));
  }

  function initHeroExampleCards() {
    heroYesPoem = POEMS.find(p => p.author === '陆游' && p.title.includes('游山西村') && p.quote.includes('柳暗花明')) || POEMS[0];
    heroGemPoem = POEMS.find(p => p.author === '苏麟' && p.quote.includes('近水楼台')) || POEMS.find(p => p.gem) || POEMS[1];

    if ($('hero-yes-quote') && heroYesPoem) {
      $('hero-yes-quote').innerHTML = quoteTwoLineHTML(heroYesPoem.quote);
      $('hero-yes-meta-text').textContent = `〔${heroYesPoem.dynasty}〕${heroYesPoem.author}《${heroYesPoem.title}》`;
      $('hero-yes-rank').textContent = `第 ${heroYesPoem.r} 名`;
      $('hero-yes-card').title = `点击细读：${heroYesPoem.author}《${heroYesPoem.title}》`;
    }
    if ($('hero-gem-quote') && heroGemPoem) {
      $('hero-gem-quote').innerHTML = quoteTwoLineHTML(heroGemPoem.quote);
      $('hero-gem-meta-text').textContent = `〔${heroGemPoem.dynasty}〕${heroGemPoem.author}《${heroGemPoem.title}》`;
      $('hero-gem-rank').textContent = `第 ${heroGemPoem.r} 名`;
      $('hero-gem-card').title = `点击细读：${heroGemPoem.author}《${heroGemPoem.title}》（句红篇隐）`;
    }
  }

  function initOverview() {
    if ($('stat-count')) $('stat-count').textContent = '一千';
    if ($('stat-authors')) $('stat-authors').textContent = String(META.stats ? META.stats.authors : new Set(POEMS.map(p => p.author)).size);
    const gems = POEMS.filter(p => p.gem).length;
    if ($('stat-gems')) $('stat-gems').textContent = String(gems);

    const shiCount = POEMS.filter(p => p.genre === '诗').length;
    const ciCount = POEMS.filter(p => p.genre === '词').length;
    if ($('stat-genre-ratio')) $('stat-genre-ratio').textContent = `${shiCount} / ${ciCount}`;
    const genreShiBtn = document.querySelector('#genre-chips [data-genre="诗"]');
    const genreCiBtn = document.querySelector('#genre-chips [data-genre="词"]');
    if (genreShiBtn) genreShiBtn.innerHTML = `诗<small>${shiCount}</small>`;
    if (genreCiBtn) genreCiBtn.innerHTML = `词<small>${ciCount}</small>`;

    // 十卷目次卡
    let vhtml = '';
    for (let v = 1; v <= 10; v++) {
      const start = (v - 1) * 100 + 1;
      const end = v * 100;
      const slice = POEMS.filter(p => p.r >= start && p.r <= end);
      if (!slice.length) continue;
      const s1 = slice[0].quote.replace(/[。！]$/, '');
      const s2 = slice[Math.min(slice.length - 1, 6)].quote.replace(/[。！]$/, '');
      vhtml += `<button type="button" class="vol-card" data-vol="${v}" title="跳转至第 ${start}–${end} 名">
        <div class="vol-card-top"><span class="vol-card-name">卷${volCn(v)}</span><span class="vol-card-range">${start} — ${end}</span></div>
        <div class="vol-card-samples">${esc(s1)}<br />${esc(s2)}</div>
      </button>`;
    }
    els.volumesGrid.innerHTML = vhtml;

    // 朝代 chips（带数量）
    const eraDefs = [
      ['all', '全部'], ['先秦', '先秦'], ['两汉', '两汉'], ['魏晋南北朝', '魏晋南北朝'],
      ['隋唐', '隋唐'], ['五代', '五代'], ['宋', '宋'], ['金元', '金元'],
      ['明', '明'], ['清', '清'], ['近现代', '近现代']
    ];
    els.eraChips.innerHTML = eraDefs.map(([k, label]) => {
      const n = k === 'all' ? POEMS.length : POEMS.filter(p => p.era === k).length;
      return `<button type="button" class="chip${k === 'all' ? ' active' : ''}" data-era="${esc(k)}">${esc(label)}<small>${n}</small></button>`;
    }).join('');

    // 主题下拉（统计实际标签）
    const themeCounts = new Map();
    POEMS.forEach(p => (p.tags || []).forEach(t => themeCounts.set(t, (themeCounts.get(t) || 0) + 1)));
    const themes = Array.from(themeCounts.entries()).filter(([t]) => t !== '咏怀').sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh'));
    els.themeSelect.innerHTML = '<option value="">全部题材</option>' + themes.map(([t, n]) =>
      `<option value="${esc(t)}">${esc(t)}（${n}）</option>`
    ).join('');

    // 名家速选（前 22 位）
    const authorCounts = new Map();
    POEMS.forEach(p => authorCounts.set(p.author, (authorCounts.get(p.author) || 0) + 1));
    const topAuthors = Array.from(authorCounts.entries()).sort((a, b) => b[1] - a[1]).slice(0, 22);
    els.authorsChips.innerHTML = topAuthors.map(([a, n]) =>
      `<button type="button" class="author-chip" data-author="${esc(a)}" title="筛选 ${esc(a)} 的作品">${esc(a)}<small>${n}</small></button>`
    ).join('');
  }

  /* ---------------- 筛选逻辑 ---------------- */
  function hasActiveFilters() {
    return Boolean(
      state.q || state.era !== 'all' || state.genre !== 'all' || state.special !== 'all' ||
      state.theme || state.author
    );
  }

  function matchPoem(p) {
    if (state.era !== 'all' && p.era !== state.era) return false;
    if (state.genre !== 'all' && p.genre !== state.genre) return false;
    if (state.theme && !(p.tags || []).includes(state.theme)) return false;
    if (state.author && p.author !== state.author) return false;

    switch (state.special) {
      case 'gem': if (!p.gem) return false; break;
      case 'school': if (!p.school) return false; break;
      case 'tang300': if (!(p.allCollections || p.collections || []).includes('唐诗三百首')) return false; break;
      case 'song300': if (!(p.allCollections || p.collections || []).includes('宋词三百首')) return false; break;
      case 'shijing':
        if (!((p.allCollections || []).includes('诗经') || (p.allCollections || []).includes('楚辞') || p.form === '诗经' || p.form === '楚辞')) return false;
        break;
      case 'fav': if (!state.favorites.has(String(p.id))) return false; break;
      default: break;
    }

    if (state.q) {
      const tokens = state.q.split(/\s+/).map(t => t.trim()).filter(Boolean);
      const hay = haystack(p);
      for (let tok of tokens) {
        let m;
        if ((m = tok.match(/^#(\d{1,4})$/))) {
          if (p.r !== Number(m[1])) return false;
        } else if ((m = tok.match(/^第(\d{1,4})名?$/))) {
          if (p.r !== Number(m[1])) return false;
        } else {
          tok = normalizeSearchToken(tok);
          if (tok && !hay.includes(tok)) return false;
        }
      }
    }
    return true;
  }

  function syncFilterUI() {
    // Era chips
    els.eraChips.querySelectorAll('[data-era]').forEach(b => {
      const on = b.dataset.era === state.era;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    // Genre chips
    document.querySelectorAll('#genre-chips [data-genre]').forEach(b => {
      const on = b.dataset.genre === state.genre;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    // Special chips
    document.querySelectorAll('#special-chips [data-special]').forEach(b => {
      const on = b.dataset.special === state.special;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    // View switch
    document.querySelectorAll('.view-switch [data-view]').forEach(b => {
      const on = b.dataset.view === state.view;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    // Theme select
    if (els.themeSelect.value !== state.theme) els.themeSelect.value = state.theme;
    // Author chips
    els.authorsChips.querySelectorAll('[data-author]').forEach(b => {
      b.classList.toggle('active', b.dataset.author === state.author);
    });

    // Search clear & kbd
    els.searchClear.hidden = !state.q;
    els.searchKbd.style.display = state.q ? 'none' : '';

    // Active filter tags (search / author / theme)
    let tagsHtml = '';
    if (state.q) {
      const qShort = state.q.length > 12 ? state.q.slice(0, 12) + '…' : state.q;
      tagsHtml += `<button type="button" class="active-filter-tag" data-clear="q" title="点击清除搜索词">搜索：${esc(qShort)} ✕</button>`;
    }
    if (state.author) tagsHtml += `<button type="button" class="active-filter-tag" data-clear="author" title="点击取消作者筛选">作者：${esc(state.author)} ✕</button>`;
    if (state.theme) tagsHtml += `<button type="button" class="active-filter-tag" data-clear="theme" title="点击取消题材筛选">题材：${esc(state.theme)} ✕</button>`;
    if (state.likeRank) tagsHtml += `<button type="button" class="active-filter-tag" data-clear="likeRank" title="退出点赞热榜，恢复原榜名次顺序">按点赞排序中 ✕</button>`;
    els.activeFilters.innerHTML = tagsHtml;

    // 点赞热榜切换状态
    if (els.likeRankBtn) {
      els.likeRankBtn.classList.toggle('active', state.likeRank);
      els.likeRankBtn.setAttribute('aria-pressed', state.likeRank ? 'true' : 'false');
      const heartUse = els.likeRankBtn.querySelector('use');
      if (heartUse) heartUse.setAttribute('href', state.likeRank ? '#i-heart-fill' : '#i-heart');
    }
    if (els.likeRankNotice) els.likeRankNotice.hidden = !state.likeRank;

    els.resetBtn.hidden = !hasActiveFilters();

    // 放大镜按钮的搜索状态提示
    if (els.barSearchBtn) {
      els.barSearchBtn.classList.toggle('has-query', Boolean(state.q));
      els.barSearchBtn.setAttribute('aria-label', state.q ? `搜索诗词（当前搜索：${state.q}）` : '搜索诗词');
    }
    if (els.barSearchDot) els.barSearchDot.hidden = !state.q;
    const popHint = $('search-popover-hint');
    if (popHint) {
      popHint.textContent = state.q
        ? `筛出 ${state.filtered.length} 首 · 点「完成」查看`
        : '搜名句、篇名或作者；输入名次回车直达';
    }

    // Fav count
    els.favCount.textContent = String(state.favorites.size);
    els.favCount.classList.toggle('nonzero', state.favorites.size > 0);
    els.barFavState = state.special === 'fav';

    // Toolbar collapsed class & 筛选按钮文案
    els.toolbar.classList.toggle('filters-collapsed', state.filtersCollapsed);
    const ftBtn = $('toolbar-filter-toggle');
    if (ftBtn) {
      ftBtn.setAttribute('aria-expanded', state.filtersCollapsed ? 'false' : 'true');
      const lbl = ftBtn.querySelector('span');
      if (lbl) lbl.textContent = state.filtersCollapsed ? '筛选' : '收起';
    }
    const feBtn = $('filter-expand');
    if (feBtn) feBtn.setAttribute('aria-expanded', state.filtersCollapsed ? 'false' : 'true');
  }

  /* ---------------- 卡片渲染 ---------------- */
  function badgeClass(b) {
    if (b === '句红篇隐') return 'badge badge-gem';
    if (/必背$/.test(b)) return 'badge badge-fav-school';
    return 'badge';
  }

  function cardHTML(p) {
    const idStr = esc(String(p.id));
    const fav = state.favorites.has(String(p.id));
    const isTop10 = p.r <= 10;
    const cardClasses = ['poem-card'];
    if (isTop10) cardClasses.push('is-top10');

    const crown = p.r === 1 ? '<span class="rank-crown c1" title="状元（科名次第戏称）">状元</span>'
      : p.r === 2 ? '<span class="rank-crown c2" title="榜眼（科名次第戏称）">榜眼</span>'
      : p.r === 3 ? '<span class="rank-crown c3" title="探花（科名次第戏称）">探花</span>' : '';

    // 卡片徽标：句红篇隐优先，随后选本/课本徽标
    let badges = '';
    if (p.gem) badges += `<span class="badge badge-gem" title="名句广为流传，而整首诗及篇名未必人人熟知">句红篇隐</span>`;
    const colls = (p.collections || []).slice(0, p.gem ? 2 : 3);
    colls.forEach(c => { badges += `<span class="${badgeClass(c)}">${esc(c)}</span>`; });

    const aliasesTitle = (p.aliases && p.aliases.length) ? `（又名：${p.aliases.join('、')}）` : '';
    const q = (p.qs && p.qs[0]) ? p.qs[0] : { t: p.quote, s: p.spans };
    const spans = (q && Array.isArray(q.s) && q.s.length) ? q.s : (p.spans || []);
    const quoteText = (q && q.t) || p.quote;

    let bodyHtml = '';
    if (state.view === 'full') {
      const linesCount = (p.text.match(/\n/g) || []).length + 1 + (p.preface ? 1 : 0);
      const totalChars = p.text.length + (p.preface ? p.preface.length : 0);
      const isLong = linesCount > 8 || totalChars > 190;
      const isExpanded = state.expanded.has(String(p.id));
      const clamped = isLong && !isExpanded;
      const preHtml = p.preface ? `<div class="verse-preface">${esc(p.preface)}</div>` : '';
      bodyHtml = `<div class="card-body-wrap${clamped ? ' is-clamped' : ''}">
        ${preHtml}
        <div class="card-verse${clamped ? ' is-clamped' : ''}">${inlineHighlightHTML(p.text, spans)}</div>
        ${isLong ? `<button type="button" class="expand-btn" data-act="expand" aria-expanded="${isExpanded ? 'true' : 'false'}">${isExpanded ? '收起原文 ▴' : `展读全篇（${linesCount} 行 · ${p.text.length} 字）▾`}</button>` : ''}
      </div>`;
    }

    return `<article class="${cardClasses.join(' ')}" data-id="${idStr}" data-rank="${p.r}">
      <div class="card-rank-col" title="本榜第 ${p.r} 名（按代表名句排序）">
        <div class="rank-num">${String(p.r).padStart(3, '0')}</div>
        <div class="rank-cn">第${cnNum(p.r)}</div>
        ${crown}
      </div>
      <div class="card-main">
        <div class="card-meta-top">
          <div class="meta-pills">
            <button type="button" class="pill" data-act="era" data-val="${esc(p.era)}" title="筛选 ${esc(p.era)} 作品">〔${esc(p.dynasty)}〕</button>
            <button type="button" class="pill pill-author" data-act="author" data-val="${esc(p.author)}" title="筛选作者：${esc(p.author)}">${esc(p.author)}</button>
            <button type="button" class="title-book-btn" data-act="open" title="细读全篇${esc(aliasesTitle)}">《${esc(p.title)}》</button>
            <span class="form-tag">${esc(p.form)}</span>
          </div>
          ${badges ? `<div class="meta-badges">${badges}</div>` : ''}
        </div>

        <div class="card-quote-wrap" data-act="open" role="button" tabindex="0" title="点击细读全篇">
          <div class="card-quote">${esc(quoteText)}</div>
          <div class="card-quote-sub">
            <span class="tier-label">${esc(p.tier)}</span>
            <span class="quote-hint">展卷细读 →</span>
          </div>
        </div>

        ${bodyHtml}

        <div class="card-foot">
          <button type="button" class="cact" data-act="open" title="打开古籍版框细读（可切换竖排）">细读</button>
          <button type="button" class="cact" data-act="read" title="语音吟诵代表名句">${ICONS.sound}<span>吟句</span></button>
          <button type="button" class="cact" data-act="copy" title="复制名句与出处">${ICONS.copy}<span>复制名句</span></button>
          <span class="foot-spacer"></span>
          <button type="button" class="cact cact-like${state.liked.has(String(p.r)) ? ' active' : ''}" data-act="like" aria-pressed="${state.liked.has(String(p.r)) ? 'true' : 'false'}" title="${state.liked.has(String(p.r)) ? '取消点赞' : '为这句点赞（不影响原榜名次）'}">${state.liked.has(String(p.r)) ? ICONS.heartFill : ICONS.heart}<span class="cact-like-num">${getLikeCount(p)}</span></button>
          <button type="button" class="cact cact-fav${fav ? ' active' : ''}" data-act="fav" aria-pressed="${fav ? 'true' : 'false'}" title="${fav ? '取消收藏' : '收藏此篇'}">${fav ? ICONS.bookmarkFill : ICONS.bookmark}</button>
          ${p.src ? `<a class="cact" href="${esc(p.src)}" target="_blank" rel="noopener noreferrer" data-act="ext" title="查看古诗文网（古文岛）原页（新窗口）" aria-label="查看原文出处">${ICONS.external}</a>` : ''}
        </div>
      </div>
    </article>`;
  }

  function volumeDividerHTML(vol, slice) {
    const start = (vol - 1) * 100 + 1;
    const end = Math.min(1000, vol * 100);
    const s = slice && slice.length ? slice[0].quote.replace(/[。！]$/, '') : '';
    return `<div class="volume-divider" id="vol-${vol}">
      <div class="vol-seal">卷${volCn(vol)}</div>
      <div class="vol-div-text">
        <div class="vol-div-title">第${volCn(vol)}卷</div>
        <div class="vol-div-range">本榜第 ${start} — ${end} 名</div>
      </div>
      <div class="vol-div-rule" aria-hidden="true"></div>
      ${s ? `<div class="vol-div-sample">${esc(s)}</div>` : ''}
    </div>`;
  }

  function renderList() {
    const filtered = state.filtered;
    els.list.classList.toggle('quote-mode', state.view === 'quote');
    els.empty.hidden = filtered.length > 0;
    els.listEnd.hidden = filtered.length === 0;

    if (!filtered.length) {
      els.list.innerHTML = '';
      return;
    }

    const showVolumes = !hasActiveFilters() && !state.likeRank;
    let html = '';
    let lastVol = 0;
    for (let i = 0; i < filtered.length; i++) {
      const p = filtered[i];
      if (showVolumes && p.vol !== lastVol) {
        lastVol = p.vol;
        const blockSlice = POEMS.filter(x => x.vol === lastVol).slice(0, 1);
        html += volumeDividerHTML(lastVol, blockSlice);
      }
      html += cardHTML(p);
    }
    els.list.innerHTML = html;
  }

  function applyFilters(opts = {}) {
    const { scroll = false } = opts;
    state.filtered = POEMS.filter(matchPoem);
    if (state.likeRank) {
      state.filtered.sort((a, b) => (getLikeCount(b) - getLikeCount(a)) || (a.r - b.r));
    }

    const total = POEMS.length;
    if (state.likeRank) {
      els.resultText.textContent = hasActiveFilters()
        ? `点赞热榜 · 筛出 ${state.filtered.length} / ${total} 首`
        : `点赞热榜 · 按全站获赞数排序（共 ${state.filtered.length} 首）`;
    } else if (state.special === 'fav' && !hasOtherThanFav()) {
      els.resultText.textContent = state.filtered.length
        ? `我的书签：共 ${state.filtered.length} 首`
        : '我的书签还是空的（点卡片右下角书签即可收藏）';
    } else if (state.filtered.length === total && !hasActiveFilters()) {
      els.resultText.textContent = `共一千首 · 以代表名句知名度为次`;
    } else {
      els.resultText.textContent = `筛出 ${state.filtered.length} / ${total} 首`;
    }

    syncFilterUI();
    renderList();

    if (scroll) {
      const top = els.catalog.getBoundingClientRect().top + window.scrollY - 70;
      if (window.scrollY > top + 40) {
        window.scrollTo({ top, behavior: 'smooth' });
      }
    }
  }

  /* ---------------- 窄屏放大镜搜索弹层与响应式归位 ---------------- */
  const compactMedia = window.matchMedia ? window.matchMedia('(max-width: 860px)') : null;
  let searchPopoverOpen = false;

  function isCompactLayout() {
    return compactMedia ? compactMedia.matches : window.innerWidth <= 860;
  }

  function syncResponsivePlacement() {
    const compact = isCompactLayout();
    const toolbarRowMain = document.querySelector('#toolbar .toolbar-row-main');
    const resultTools = document.querySelector('#toolbar .result-tools');
    const searchWrapEl = document.querySelector('#toolbar .search-wrap') || document.querySelector('#search-popover .search-wrap');
    const viewSwitchEl = toolbarRowMain.querySelector('.view-switch') || $('mobile-view-slot').querySelector('.view-switch');
    const jumpBoxEl = resultTools.querySelector('.jump-box') || $('mobile-jump-slot').querySelector('.jump-box');
    const popoverBody = $('search-popover-body');
    const extras = $('mobile-filter-extras');

    const viewSlot = $('mobile-view-slot');
    const likeRankBtnEl = els.likeRankBtn;

    if (compact) {
      if (searchWrapEl.parentElement !== popoverBody) popoverBody.appendChild(searchWrapEl);
      if (viewSwitchEl.parentElement !== viewSlot) viewSlot.appendChild(viewSwitchEl);
      if (likeRankBtnEl && likeRankBtnEl.parentElement !== viewSlot) viewSlot.appendChild(likeRankBtnEl);
      if (jumpBoxEl.parentElement !== $('mobile-jump-slot')) $('mobile-jump-slot').appendChild(jumpBoxEl);
      extras.hidden = false;
    } else {
      if (searchPopoverOpen) closeSearchPopover({ scrollToResults: false });
      if (viewSwitchEl.parentElement !== toolbarRowMain) toolbarRowMain.appendChild(viewSwitchEl);
      if (likeRankBtnEl && likeRankBtnEl.parentElement !== toolbarRowMain) toolbarRowMain.appendChild(likeRankBtnEl);
      if (searchWrapEl.parentElement !== toolbarRowMain) toolbarRowMain.insertBefore(searchWrapEl, viewSwitchEl);
      if (jumpBoxEl.parentElement !== resultTools) resultTools.insertBefore(jumpBoxEl, els.resetBtn);
      extras.hidden = true;
    }
  }

  function scrollToCatalogTop() {
    const barH = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--bar-h'), 10) || 56;
    const top = Math.max(0, els.catalog.getBoundingClientRect().top + window.scrollY - barH - 12);
    window.scrollTo({ top, behavior: 'smooth' });
  }

  function openSearchPopover() {
    if (!isCompactLayout()) {
      els.toolbar.scrollIntoView({ behavior: 'smooth', block: 'start' });
      els.search.focus({ preventScroll: true });
      return;
    }
    syncResponsivePlacement();
    searchPopoverOpen = true;
    els.searchPopover.hidden = false;
    els.searchPopoverMask.hidden = false;
    els.barSearchBtn.setAttribute('aria-expanded', 'true');
    els.barSearchBtn.classList.add('active');
    applyFilters({ scroll: false });
    setTimeout(() => {
      if (!searchPopoverOpen) return;
      try {
        els.search.focus({ preventScroll: true });
        const len = els.search.value.length;
        els.search.setSelectionRange(len, len);
      } catch (e) {}
    }, 30);
  }

  function closeSearchPopover(opts = {}) {
    const { scrollToResults = false } = opts;
    searchPopoverOpen = false;
    if (els.searchPopover) els.searchPopover.hidden = true;
    if (els.searchPopoverMask) els.searchPopoverMask.hidden = true;
    if (els.barSearchBtn) {
      els.barSearchBtn.setAttribute('aria-expanded', 'false');
      els.barSearchBtn.classList.remove('active');
    }
    if (els.search && document.activeElement === els.search) els.search.blur();
    if (scrollToResults) scrollToCatalogTop();
  }

  function hasOtherThanFav() {
    return Boolean(state.q || state.era !== 'all' || state.genre !== 'all' || state.theme || state.author);
  }

  function resetFilters(scroll = true) {
    state.q = '';
    state.era = 'all';
    state.genre = 'all';
    state.special = 'all';
    state.theme = '';
    state.author = '';
    els.search.value = '';
    applyFilters({ scroll });
  }

  function jumpToRank(n) {
    n = Math.max(1, Math.min(1000, parseInt(n, 10) || 0));
    if (!n) return;
    const p = BY_RANK.get(n);
    if (!p) return;

    let card = els.list.querySelector(`.poem-card[data-rank="${n}"]`);
    if (!card) {
      resetFilters(false);
      card = els.list.querySelector(`.poem-card[data-rank="${n}"]`);
    }
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'center' });
      card.classList.remove('flash-card');
      void card.offsetWidth;
      card.classList.add('flash-card');
      setTimeout(() => card.classList.remove('flash-card'), 1900);
    } else {
      // 直接展读
      openPoemModal(p, POEMS);
    }
  }

  /* ---------------- 收藏 ---------------- */
  function toggleFav(id) {
    const key = String(id);
    const p = BY_ID.get(key);
    if (state.favorites.has(key)) {
      state.favorites.delete(key);
      toast(p ? `已移出书签：《${p.title}》` : '已移出书签');
    } else {
      state.favorites.add(key);
      toast(p ? `已加入书签：《${p.title}》` : '已加入书签');
    }
    saveFavs();
    // 若正在“我的收藏”视图，直接重排（移除取消项）
    if (state.special === 'fav') {
      applyFilters({ scroll: false });
    } else {
      // 局部更新卡片按钮与计数，不整表重排以保留滚动位置
      document.querySelectorAll(`.poem-card[data-id="${CSS.escape(key)}"] .cact-fav`).forEach(btn => {
        const on = state.favorites.has(key);
        btn.classList.toggle('active', on);
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
        btn.title = on ? '取消收藏' : '收藏此篇';
        btn.innerHTML = on ? ICONS.bookmarkFill : ICONS.bookmark;
      });
      syncFilterUI();
      updateModalFavBtn();
    }
  }

  /* ---------------- 全站点赞与到访人数（配合 /api 云函数；离线时本地降级） ---------------- */
  const API_ENABLED = location.protocol === 'http:' || location.protocol === 'https:';
  let pendingLikeDeltas = loadPendingLikes();
  let flushingLikes = false;

  function getLikeCount(p) {
    return Math.max(0, Number(state.likes[String(p.r)]) || 0);
  }
  function formatInt(n) {
    return Math.max(0, Number(n) || 0).toLocaleString('en-US');
  }
  function saveLiked() {
    store.set('poet1000.liked', JSON.stringify(Array.from(state.liked)));
  }
  function saveLikesCache() {
    store.set('poet1000.likesCache', JSON.stringify(state.likes));
  }
  function savePendingLikes() {
    store.set('poet1000.pendingLikes', JSON.stringify(pendingLikeDeltas));
  }

  let shownVisits = null;
  function setVisitText(n) {
    if (!els.brandVisit) return;
    const raw = Math.max(0, Number(n) || 0);
    const v = shownVisits == null ? raw : Math.max(shownVisits, raw);
    shownVisits = v;
    els.brandVisit.textContent = `${formatInt(v)} 人来过`;
    els.brandVisit.title = `全站累计到访人数：${v}（同一浏览器只计一次）`;
  }

  function paintLikeButton(btn, rankKey, animate) {
    const on = state.liked.has(rankKey);
    btn.classList.toggle('active', on);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.title = on ? '取消点赞' : '为这句点赞（不影响原榜名次）';
    btn.innerHTML = (on ? ICONS.heartFill : ICONS.heart) + `<span class="cact-like-num">${state.likes[rankKey] || 0}</span>`;
    if (animate) {
      btn.classList.remove('like-pop');
      void btn.offsetWidth;
      btn.classList.add('like-pop');
    }
  }

  function refreshLikeButtons(rankKey, animate = false) {
    const cards = rankKey != null
      ? document.querySelectorAll(`.poem-card[data-rank="${CSS.escape(String(rankKey))}"]`)
      : document.querySelectorAll('.poem-card');
    cards.forEach(card => {
      const btn = card.querySelector('.cact-like');
      if (btn) paintLikeButton(btn, String(card.dataset.rank), animate);
    });
    updateModalLikeBtn();
  }

  function toggleLike(p) {
    if (!p) return;
    const rk = String(p.r);
    const willLike = !state.liked.has(rk);
    if (willLike) state.liked.add(rk);
    else state.liked.delete(rk);
    saveLiked();

    state.likes[rk] = Math.max(0, getLikeCount(p) + (willLike ? 1 : -1));
    saveLikesCache();

    if (API_ENABLED) {
      pendingLikeDeltas[rk] = (Number(pendingLikeDeltas[rk]) || 0) + (willLike ? 1 : -1);
      if (!pendingLikeDeltas[rk]) delete pendingLikeDeltas[rk];
      savePendingLikes();
      flushPendingLikes();
    }
    refreshLikeButtons(rk, true);
  }

  async function flushPendingLikes() {
    if (flushingLikes || !API_ENABLED) return;
    flushingLikes = true;
    try {
      while (true) {
        const keys = Object.keys(pendingLikeDeltas);
        if (!keys.length) break;
        const rk = keys[0];
        const delta = pendingLikeDeltas[rk];
        delete pendingLikeDeltas[rk];
        savePendingLikes();
        try {
          const res = await fetch('/api/like', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ rank: Number(rk), delta }),
          });
          const j = res.ok ? await res.json().catch(() => null) : null;
          if (!j || !j.ok || typeof j.likes !== 'number') throw new Error('like api failed');
          const stillPending = Number(pendingLikeDeltas[rk]) || 0;
          state.likes[rk] = Math.max(0, j.likes + stillPending);
          saveLikesCache();
          refreshLikeButtons(rk, false);
        } catch (e) {
          pendingLikeDeltas[rk] = (Number(pendingLikeDeltas[rk]) || 0) + delta;
          savePendingLikes();
          break;
        }
      }
    } finally {
      flushingLikes = false;
    }
  }

  function applyServerStats(j) {
    if (!j || !j.ok) return;
    if (j.likes && typeof j.likes === 'object') {
      const next = {};
      Object.keys(j.likes).forEach(k => { next[k] = Math.max(0, Number(j.likes[k]) || 0); });
      Object.keys(pendingLikeDeltas).forEach(k => {
        next[k] = Math.max(0, (Number(next[k]) || 0) + pendingLikeDeltas[k]);
      });
      state.likes = next;
      saveLikesCache();
      refreshLikeButtons();
    }
    if (typeof j.visits === 'number' && isFinite(j.visits)) {
      store.set('poet1000.visitsCache', String(j.visits));
      setVisitText(j.visits);
    }
  }

  async function syncStatsFromServer() {
    if (!API_ENABLED) return;
    const needVisit = !store.get('poet1000.visited', '');
    const visitPromise = needVisit
      ? fetch('/api/visit', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: '{}',
        })
          .then(r => (r.ok ? r.json().catch(() => null) : null))
          .then(vj => {
            if (vj && vj.ok) {
              store.set('poet1000.visited', String(Date.now()));
              if (typeof vj.visits === 'number') {
                store.set('poet1000.visitsCache', String(vj.visits));
                setVisitText(vj.visits);
              }
            }
          })
          .catch(() => {})
      : Promise.resolve();

    const statsPromise = fetch('/api/stats', { cache: 'no-store' })
      .then(r => (r.ok ? r.json().catch(() => null) : null))
      .then(j => { if (j && j.ok) applyServerStats(j); })
      .catch(() => {});

    await Promise.all([visitPromise, statsPromise]);
    flushPendingLikes();
  }

  function initSocial() {
    const cachedVisits = Number(store.get('poet1000.visitsCache', ''));
    if (isFinite(cachedVisits) && cachedVisits > 0) setVisitText(cachedVisits);
    else if (!API_ENABLED) setVisitText(0);
    if (API_ENABLED) {
      syncStatsFromServer();
      window.addEventListener('online', () => { flushPendingLikes(); });
    }
  }

  /* ---------------- 剪贴板 ---------------- */
  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (e) { /* fallback below */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      const ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return ok;
    } catch (e) {
      return false;
    }
  }

  /* ---------------- 语音吟诵（Web Speech API 分句朗读，防长句中断） ---------------- */
  const speech = {
    session: 0,
    activeId: null,
    cardOnly: false,
    zhVoice: null
  };

  function pickVoice() {
    if (!('speechSynthesis' in window)) return;
    const voices = window.speechSynthesis.getVoices() || [];
    speech.zhVoice = voices.find(v => /^zh[-_]CN/i.test(v.lang)) ||
      voices.find(v => /^zh/i.test(v.lang)) ||
      voices.find(v => /Chinese|中文|普通话/i.test(v.name)) || null;
  }
  if ('speechSynthesis' in window) {
    pickVoice();
    window.speechSynthesis.onvoiceschanged = pickVoice;
  }

  function stopSpeech(silent) {
    speech.session += 1;
    speech.activeId = null;
    if ('speechSynthesis' in window) {
      try { window.speechSynthesis.cancel(); } catch (e) {}
    }
    updateSpeechButtons();
    if (!silent) toast('已停止吟诵');
  }

  function updateSpeechButtons() {
    const isReading = speech.activeId !== null;
    document.querySelectorAll('.cact-reading').forEach(b => {
      b.classList.remove('cact-reading');
      b.innerHTML = ICONS.sound + '<span>吟句</span>';
    });
    if (isReading && speech.cardOnly && speech.activeId) {
      document.querySelectorAll(`.poem-card[data-id="${CSS.escape(String(speech.activeId))}"] [data-act="read"]`).forEach(b => {
        b.classList.add('cact-reading');
        b.innerHTML = ICONS.stop + '<span>停</span>';
      });
    }
    if (els.modalReadBtn) {
      const modalReading = isReading && !speech.cardOnly;
      els.modalReadBtn.classList.toggle('reading-on', modalReading);
      els.modalReadBtn.innerHTML = modalReading
        ? ICONS.stop + '<span class="hide-xs">停止</span>'
        : ICONS.sound + '<span class="hide-xs">吟诵</span>';
    }
  }

  function speakTextChunks(text, onAllDone) {
    const chunks = [];
    const rawLines = String(text || '').split(/\n+/).map(s => s.trim()).filter(Boolean);
    for (const line of rawLines) {
      if (line.length <= 38) {
        chunks.push(line);
      } else {
        // 按分句切分，避免浏览器单次长句 15 秒中断问题
        const parts = line.match(/[^，。！？；]+[，。！？；]?/g) || [line];
        let buf = '';
        for (const part of parts) {
          if ((buf + part).length > 34 && buf) {
            chunks.push(buf);
            buf = part;
          } else {
            buf += part;
          }
        }
        if (buf) chunks.push(buf);
      }
    }
    if (!chunks.length) { onAllDone && onAllDone(); return; }

    const sid = ++speech.session;
    let doneCount = 0;
    let cancelled = false;

    speech.onCancelHook = () => { cancelled = true; };

    chunks.forEach((chunk, idx) => {
      const u = new SpeechSynthesisUtterance(chunk);
      u.lang = 'zh-CN';
      if (speech.zhVoice) u.voice = speech.zhVoice;
      u.rate = 0.8;
      u.pitch = 1.0;
      const finishOne = () => {
        if (cancelled || sid !== speech.session) return;
        doneCount += 1;
        if (doneCount >= chunks.length) {
          speech.activeId = null;
          updateSpeechButtons();
          if (onAllDone) onAllDone();
        }
      };
      u.onend = finishOne;
      u.onerror = finishOne;
      window.speechSynthesis.speak(u);
    });
  }

  function startSpeech(text, id, cardOnly) {
    if (!('speechSynthesis' in window) || typeof SpeechSynthesisUtterance === 'undefined') {
      toast('当前浏览器不支持语音吟诵，可换用 Edge / Chrome 试试');
      return;
    }
    if (speech.activeId !== null) stopSpeech(true);
    pickVoice();
    speech.activeId = id;
    speech.cardOnly = cardOnly;
    updateSpeechButtons();
    if (!cardOnly) toast('正在吟诵全篇，点「停止」可中止');
    speakTextChunks(text, () => {});
  }

  /* ---------------- 细读弹窗 ---------------- */
  const modal = {
    list: POEMS,
    index: 0,
    quoteIdx: 0,
    vertical: false,
    lastFocus: null,
    isOpen: false
  };

  function currentModalPoem() {
    return modal.list[modal.index] || null;
  }

  function openPoemModal(p, contextList, quoteIdx = 0, keepView = false) {
    if (!p) return;
    if (searchPopoverOpen) closeSearchPopover({ scrollToResults: false });
    stopSpeech(true);
    const ctx = (Array.isArray(contextList) && contextList.length) ? contextList : POEMS;
    let idx = ctx.findIndex(x => String(x.id) === String(p.id));
    let useList = ctx;
    if (idx < 0) {
      useList = POEMS;
      idx = POEMS.findIndex(x => String(x.id) === String(p.id));
    }
    if (idx < 0) return;

    if (!modal.isOpen) {
      modal.lastFocus = document.activeElement;
    }
    modal.list = useList;
    modal.index = idx;
    modal.quoteIdx = Math.max(0, Math.min((p.qs ? p.qs.length - 1 : 0), quoteIdx || 0));
    if (!keepView) modal.vertical = false;
    modal.isOpen = true;

    renderModal();
    els.poemModal.hidden = false;
    syncBodyScrollLock();

    const closeBtn = els.poemModal.querySelector('[data-close-modal]');
    if (closeBtn) closeBtn.focus({ preventScroll: true });

    try {
      history.replaceState(null, '', '#p-' + p.r);
    } catch (e) { /* ignore */ }
  }

  function closePoemModal() {
    if (!modal.isOpen) return;
    stopSpeech(true);
    modal.isOpen = false;
    els.poemModal.hidden = true;
    syncBodyScrollLock();
    try {
      history.replaceState(null, '', location.href.split('#')[0]);
    } catch (e) {}
    if (modal.lastFocus && typeof modal.lastFocus.focus === 'function' && document.contains(modal.lastFocus)) {
      try { modal.lastFocus.focus({ preventScroll: true }); } catch (e) {}
    }
  }

  function stepModal(delta) {
    if (!modal.isOpen || !modal.list.length) return;
    const len = modal.list.length;
    modal.index = (modal.index + delta + len) % len;
    modal.quoteIdx = 0;
    stopSpeech(true);
    renderModal();
    try {
      const p = currentModalPoem();
      if (p) history.replaceState(null, '', '#p-' + p.r);
    } catch (e) {}
  }

  function renderModal() {
    const p = currentModalPoem();
    if (!p) return;
    const qs = (p.qs && p.qs.length) ? p.qs : [{ t: p.quote, s: p.spans }];
    if (modal.quoteIdx >= qs.length) modal.quoteIdx = 0;
    const q = qs[modal.quoteIdx];

    const crowns = p.r === 1 ? ' · 状元' : p.r === 2 ? ' · 榜眼' : p.r === 3 ? ' · 探花' : '';
    els.modalRankLabel.textContent = `第 ${cnNum(p.r)} 名${crowns} · ${p.tier}`;
    els.modalBanxinVol.textContent = `卷${volCn(p.vol)}`;

    let badgeHtml = `<span class="badge">${esc(p.form)}</span><span class="badge">${esc(p.genre)}</span>`;
    if (p.gem) badgeHtml += '<span class="badge badge-gem">句红篇隐</span>';
    (p.allCollections || p.collections || []).forEach(c => {
      badgeHtml += `<span class="${badgeClass(c)}">${esc(c)}</span>`;
    });
    els.modalBadges.innerHTML = badgeHtml;

    els.modalTitle.textContent = p.title;
    els.modalAuthor.innerHTML = `〔${esc(p.dynasty)}〕 <button type="button" data-modal-author="${esc(p.author)}" title="筛选 ${esc(p.author)} 的全部入榜作品">${esc(p.author)}</button>`;

    // 别名小字
    let aliasDiv = document.querySelector('.modal-aliases');
    const showAliases = (p.aliases || []).filter(a => a && a !== p.title && a.length <= 40).slice(0, 3);
    if (showAliases.length) {
      if (!aliasDiv) {
        aliasDiv = document.createElement('div');
        aliasDiv.className = 'modal-aliases';
        els.modalAuthor.insertAdjacentElement('afterend', aliasDiv);
      }
      aliasDiv.textContent = '又名：' + showAliases.join('　·　');
      aliasDiv.style.display = '';
    } else if (aliasDiv) {
      aliasDiv.style.display = 'none';
    }

    els.modalQuoteText.textContent = q.t;
    els.modalQuoteCaption.textContent = modal.quoteIdx === 0
      ? `代表名句 · ${p.tier}`
      : `同篇佳句赏读中 · 可点下方名句切换`;

    if (qs.length > 1) {
      els.moreQuotesBox.hidden = false;
      els.moreQuotesChips.innerHTML = qs.map((qq, i) =>
        `<button type="button" class="mq-chip${i === modal.quoteIdx ? ' active' : ''}" data-mq="${i}" title="高亮此句">${i === 0 ? '代表句：' : ''}${esc(qq.t)}</button>`
      ).join('');
    } else {
      els.moreQuotesBox.hidden = true;
      els.moreQuotesChips.innerHTML = '';
    }

    // 正文横排/竖排
    const bookFrame = els.poemModal.querySelector('.book-frame');
    if (bookFrame) bookFrame.classList.toggle('vertical-book', modal.vertical);

    if (modal.vertical) {
      els.modalText.innerHTML = verticalLinesHTML(p.text, q.s || p.spans || [], p.preface || '');
      // 根据最长一行字数自适应字号，使常见律诗绝句整列一屏舒展可见、不被截断
      const maxLineChars = Math.max(1, ...p.text.split('\n').map(l => l.replace(/\s/g, '').length));
      const vf = Math.max(14, Math.min(23, Math.floor(340 / (maxLineChars * 1.28))));
      els.modalTextWrap.style.fontSize = vf + 'px';
      els.modalText.style.fontSize = vf + 'px';
      els.modalText.querySelectorAll('.v-line').forEach(vl => {
        vl.style.fontSize = vl.classList.contains('v-preface') ? Math.max(13, vf - 5) + 'px' : vf + 'px';
      });
      let mp = els.modalTextWrap.querySelector('.modal-preface-line');
      if (mp) mp.style.display = 'none';
    } else {
      els.modalTextWrap.style.fontSize = '';
      els.modalText.style.fontSize = '';
      els.modalText.innerHTML = inlineHighlightHTML(p.text, q.s || p.spans || []);
      let mp = els.modalTextWrap.querySelector('.modal-preface-line');
      if (!mp) {
        mp = document.createElement('div');
        mp.className = 'modal-preface-line';
        els.modalTextWrap.insertBefore(mp, els.modalText);
      }
      mp.textContent = p.preface || '';
      mp.style.display = p.preface ? '' : 'none';
    }
    els.modalText.classList.toggle('vertical-mode', modal.vertical);
    els.modalTextWrap.classList.toggle('vertical-mode', modal.vertical);
    document.querySelectorAll('[data-mview]').forEach(b => {
      const on = (b.dataset.mview === 'vertical') === modal.vertical;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });

    // 主题
    if (p.tags && p.tags.length) {
      els.modalThemes.innerHTML = p.tags.map(t => `<button type="button" class="modal-theme-chip" data-mtheme="${esc(t)}" title="按题材「${esc(t)}」筛选榜单">${esc(t)}</button>`).join('');
    } else {
      els.modalThemes.innerHTML = '';
    }

    // 来源链接
    let linksHtml = '';
    if (p.juv) linksHtml += `<a href="${esc(p.juv)}" target="_blank" rel="noopener noreferrer">名句原页 ${ICONS.external}</a>`;
    if (p.src) linksHtml += `<a href="${esc(p.src)}" target="_blank" rel="noopener noreferrer">原文出处（古诗文网 / 古文岛） ${ICONS.external}</a>`;
    els.modalSourceLinks.innerHTML = linksHtml || '<span>通行原文核校 · 离线收录</span>';

    els.modalCounter.textContent = `${modal.index + 1} / ${modal.list.length}`;
    updateModalFavBtn();
    updateModalLikeBtn();
    updateSpeechButtons();
    els.modalScroll.scrollTop = 0;
  }

  function updateModalFavBtn() {
    const p = currentModalPoem();
    if (!p || !els.modalFavBtn) return;
    const on = state.favorites.has(String(p.id));
    els.modalFavBtn.classList.toggle('fav-on', on);
    els.modalFavBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    els.modalFavBtn.innerHTML = (on ? ICONS.bookmarkFill : ICONS.bookmark) + `<span class="hide-xs">${on ? '已藏' : '收藏'}</span>`;
  }

  function updateModalLikeBtn() {
    const p = currentModalPoem();
    if (!p || !els.modalLikeBtn) return;
    const rk = String(p.r);
    const on = state.liked.has(rk);
    els.modalLikeBtn.classList.toggle('like-on', on);
    els.modalLikeBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    els.modalLikeBtn.title = on ? '取消点赞' : '为这篇点赞（不影响原榜名次）';
    els.modalLikeBtn.innerHTML = (on ? ICONS.heartFill : ICONS.heart) +
      `<span class="hide-xs">${on ? '已赞' : '点赞'}</span><span class="modal-like-count">${state.likes[rk] || 0}</span>`;
  }

  function syncBodyScrollLock() {
    const anyOpen = modal.isOpen || !els.methodModal.hidden;
    document.body.classList.toggle('modal-open', anyOpen);
  }

  function openMethodModal() {
    if (searchPopoverOpen) closeSearchPopover({ scrollToResults: false });
    modal.lastFocus = document.activeElement;
    els.methodModal.hidden = false;
    syncBodyScrollLock();
    const btn = els.methodModal.querySelector('[data-close-method]');
    if (btn) btn.focus({ preventScroll: true });
  }
  function closeMethodModal() {
    els.methodModal.hidden = true;
    syncBodyScrollLock();
    if (modal.lastFocus && document.contains(modal.lastFocus) && typeof modal.lastFocus.focus === 'function') {
      try { modal.lastFocus.focus({ preventScroll: true }); } catch (e) {}
    }
  }

  function randomPoem(excludeCurrent) {
    const pool = (state.filtered && state.filtered.length > 0 && state.special !== 'all')
      ? state.filtered
      : POEMS;
    let candidates = pool;
    if (excludeCurrent && currentModalPoem() && pool.length > 1) {
      candidates = pool.filter(x => x.id !== currentModalPoem().id);
    }
    if (!candidates.length) candidates = POEMS;
    const p = candidates[Math.floor(Math.random() * candidates.length)];
    const context = (state.filtered && state.filtered.length) ? state.filtered : POEMS;
    openPoemModal(p, context, 0, false);
  }

  /* ---------------- 古风书签海报 PNG ---------------- */
  function downloadPoster(p) {
    try {
      const W = 1080, H = 1560;
      const canvas = document.createElement('canvas');
      canvas.width = W;
      canvas.height = H;
      const ctx = canvas.getContext('2d');
      if (!ctx) { toast('当前浏览器不支持生成图片'); return; }

      // 宣纸底
      ctx.fillStyle = '#f4eee2';
      ctx.fillRect(0, 0, W, H);
      const vg = ctx.createRadialGradient(W / 2, H * 0.4, 100, W / 2, H / 2, H * 0.8);
      vg.addColorStop(0, 'rgba(255,252,245,0.35)');
      vg.addColorStop(1, 'rgba(196,180,145,0.18)');
      ctx.fillStyle = vg;
      ctx.fillRect(0, 0, W, H);

      // 古籍双线框
      ctx.strokeStyle = '#b7a78a';
      ctx.lineWidth = 3.5;
      ctx.strokeRect(46, 46, W - 92, H - 92);
      ctx.lineWidth = 1.2;
      ctx.strokeRect(62, 62, W - 124, H - 124);

      // 顶部题签横线与菱形
      ctx.fillStyle = '#9a7b3f';
      const drawDiamond = (cx, cy, r) => {
        ctx.beginPath();
        ctx.moveTo(cx, cy - r); ctx.lineTo(cx + r, cy); ctx.lineTo(cx, cy + r); ctx.lineTo(cx - r, cy); ctx.closePath();
        ctx.fill();
      };
      ctx.fillRect(210, 148, 230, 1.6);
      ctx.fillRect(W - 440, 148, 230, 1.6);
      drawDiamond(440, 148.8, 4);
      drawDiamond(W - 440, 148.8, 4);

      const kaiFont = 'KaiTi, STKaiti, "楷体", serif';
      const songFont = '"Songti SC", "STSong", SimSun, "宋体", serif';

      ctx.textAlign = 'center';
      ctx.fillStyle = '#5d564a';
      ctx.font = `32px ${songFont}`;
      ctx.fillText('千 首 名 篇', W / 2, 160);

      ctx.fillStyle = '#9c322b';
      ctx.font = `28px ${songFont}`;
      ctx.fillText(`第 ${cnNum(p.r)} 名 · ${p.tier}`, W / 2, 232);

      // 朱印（右上）
      ctx.save();
      ctx.translate(886, 270);
      ctx.rotate(-0.06);
      ctx.fillStyle = '#ab362d';
      ctx.beginPath();
      ctx.roundRect ? ctx.roundRect(-48, -48, 96, 96, 8) : ctx.rect(-48, -48, 96, 96);
      ctx.fill();
      ctx.strokeStyle = 'rgba(252,242,225,.8)';
      ctx.lineWidth = 2.5;
      ctx.strokeRect(-39, -39, 78, 78);
      ctx.fillStyle = '#faf2e2';
      ctx.font = `bold 37px ${kaiFont}`;
      ctx.fillText('千', 0, -4);
      ctx.fillText('诗', 0, 34);
      // 印泥斑驳细点
      let seed = p.r * 97 + 13;
      const rnd = () => { seed = (seed * 9301 + 49297) % 233280; return seed / 233280; };
      ctx.fillStyle = 'rgba(244,238,226,0.55)';
      for (let i = 0; i < 26; i++) {
        ctx.fillRect(-42 + rnd() * 84, -42 + rnd() * 84, 1 + rnd() * 2.5, 1 + rnd() * 2);
      }
      ctx.restore();

      // 标题与作者
      const tLen = p.title.length;
      const tSize = tLen > 18 ? 40 : tLen > 13 ? 48 : tLen > 9 ? 56 : 68;
      ctx.fillStyle = '#26241f';
      ctx.font = `bold ${tSize}px ${kaiFont}`;
      const titleLines = tLen > 20 ? [p.title.slice(0, Math.ceil(tLen / 2)), p.title.slice(Math.ceil(tLen / 2))] : [p.title];
      titleLines.forEach((tl, i) => {
        ctx.fillText(tl, W / 2, 356 + i * (tSize + 18));
      });
      const afterTitleY = 356 + (titleLines.length - 1) * (tSize + 18);

      ctx.fillStyle = '#665e51';
      ctx.font = `32px ${songFont}`;
      ctx.fillText(`〔${p.dynasty}〕 ${p.author}`, W / 2, afterTitleY + 72);

      // 代表句（去标点，作书法条幅行）
      const rawClauses = String(p.quote).split(/[，。！？；、\n]+/).map(s => s.trim()).filter(Boolean);
      const qLines = [];
      rawClauses.forEach(c => {
        if (c.length <= 12) qLines.push(c);
        else {
          for (let k = 0; k < c.length; k += 11) qLines.push(c.slice(k, k + 11));
        }
      });
      const maxQLineLen = Math.max(...qLines.map(l => l.length), 1);
      const qFontSize = maxQLineLen <= 6 ? 78 : maxQLineLen <= 8 ? 68 : maxQLineLen <= 10 ? 60 : 50;
      const lineH = qFontSize * 1.68;
      const blockH = qLines.length * lineH;
      const zoneTop = afterTitleY + 145;
      const zoneBottom = 1110;
      let startY = zoneTop + Math.max(0, (zoneBottom - zoneTop - blockH) * 0.42) + qFontSize * 0.8;

      ctx.fillStyle = '#2d2a23';
      ctx.font = `bold ${qFontSize}px ${kaiFont}`;
      qLines.forEach((line, i) => {
        ctx.fillText(line, W / 2, startY + i * lineH);
      });

      // 引首小章
      const firstLineW = Math.min(W - 200, qLines[0].length * qFontSize * 1.05);
      ctx.save();
      ctx.translate(W / 2 + firstLineW / 2 + 38, startY - qFontSize * 0.72);
      ctx.fillStyle = 'rgba(171,54,45,.86)';
      ctx.fillRect(-11, -26, 22, 40);
      ctx.restore();

      // 下部淡墨山水
      const drawMountainLayer = (baseY, amp, color, peaksShift) => {
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.moveTo(62, H - 62);
        ctx.lineTo(62, baseY);
        const steps = 14;
        for (let i = 0; i <= steps; i++) {
          const x = 62 + (W - 124) * (i / steps);
          const y = baseY - Math.abs(Math.sin(i * 1.7 + peaksShift)) * amp - Math.cos(i * 0.6 + peaksShift) * amp * 0.35;
          ctx.lineTo(x, y);
        }
        ctx.lineTo(W - 62, H - 62);
        ctx.closePath();
        ctx.fill();
      };
      // 让山水顶缘平滑些：二次曲线过渡
      const smoothRidge = (points, bottomY, fill) => {
        ctx.fillStyle = fill;
        ctx.beginPath();
        ctx.moveTo(62, bottomY);
        ctx.lineTo(points[0][0], points[0][1]);
        for (let i = 1; i < points.length - 1; i++) {
          const xc = (points[i][0] + points[i + 1][0]) / 2;
          const yc = (points[i][1] + points[i + 1][1]) / 2;
          ctx.quadraticCurveTo(points[i][0], points[i][1], xc, yc);
        }
        const last = points[points.length - 1];
        ctx.lineTo(last[0], last[1]);
        ctx.lineTo(W - 62, bottomY);
        ctx.closePath();
        ctx.fill();
      };
      smoothRidge([[62,1268],[165,1215],[255,1252],[355,1168],[450,1232],[565,1175],[670,1240],[790,1188],[900,1248],[1018,1200]], H - 62, 'rgba(85,88,79,0.13)');
      smoothRidge([[62,1330],[150,1265],[238,1310],[320,1255],[430,1338],[545,1290],[660,1350],[775,1268],[880,1330],[1018,1285]], H - 62, 'rgba(68,72,63,0.19)');
      smoothRidge([[62,1400],[135,1355],[225,1392],[330,1335],[445,1410],[600,1365],[720,1420],[845,1360],[940,1405],[1018,1380]], H - 62, 'rgba(52,57,49,0.28)');

      // 小舟剪影
      ctx.save();
      ctx.translate(565, 1372);
      ctx.fillStyle = 'rgba(40,40,35,.65)';
      ctx.beginPath();
      ctx.moveTo(-36, 0); ctx.quadraticCurveTo(0, 12, 38, -1); ctx.lineTo(28, 8); ctx.quadraticCurveTo(0, 15, -28, 7); ctx.closePath();
      ctx.fill();
      ctx.beginPath();
      ctx.arc(0, -13, 6, Math.PI, 0); ctx.fill();
      ctx.fillRect(-2, -9, 6, 10);
      ctx.strokeStyle = 'rgba(40,40,35,.65)';
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(16, 0); ctx.lineTo(28, -28); ctx.stroke();
      ctx.restore();

      // 底部署款（置于底部浅色条带）
      ctx.fillStyle = 'rgba(244,238,226,0.88)';
      ctx.fillRect(64, H - 122, W - 128, 60);
      ctx.fillStyle = '#6e6556';
      ctx.font = `24px ${songFont}`;
      ctx.fillText('以句定次 · 中国知名度最高的一千首诗词', W / 2, H - 84);

      canvas.toBlob(blob => {
        if (!blob) { toast('生成图片失败，请重试'); return; }
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${p.author}-${p.title}-第${p.r}名书签.png`.replace(/[\\/:*?"<>|]/g, '');
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(() => URL.revokeObjectURL(url), 4000);
        toast('古风书签图已生成，正在下载');
      }, 'image/png');
    } catch (e) {
      toast('生成书签图出错：' + (e && e.message ? e.message : ''));
    }
  }

  /* ---------------- 卷首画中句轮播与抽签 ---------------- */
  const heroState = { items: [], idx: 0, timer: null, hovering: false };

  function normLenStr(s) {
    return (s || '').replace(/[\s，。！？、；：·…—－“”‘’"'()（）]/g, '').length;
  }

  function initHeroPainting() {
    const shortOnes = POEMS.slice(0, 90).filter(p => normLenStr(p.quote) <= 16 && (p.quote.match(/[，。]/g) || []).length <= 2);
    const pool = [];
    const targetCount = Math.min(12, shortOnes.length);
    for (let i = 0; i < targetCount; i++) {
      const p = shortOnes[Math.floor(i * shortOnes.length / targetCount)];
      if (p && !pool.some(x => x.id === p.id)) pool.push(p);
    }
    heroState.items = pool.length ? pool : POEMS.slice(0, 12);
    heroState.idx = 0;
    paintInscription(heroState.items[0], true);
    scheduleHeroTimer();

    const leaf = $('album-leaf');
    if (leaf) {
      leaf.addEventListener('mouseenter', () => { heroState.hovering = true; clearInterval(heroState.timer); });
      leaf.addEventListener('mouseleave', () => { heroState.hovering = false; scheduleHeroTimer(); });
    }
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) clearInterval(heroState.timer);
      else scheduleHeroTimer();
    });
  }

  function splitInscriptionQuote(q) {
    const clean = String(q || '').replace(/[。！]$/, '').trim();
    const parts = clean.split(/[，。！？；]/).map(s => s.trim()).filter(Boolean);
    if (parts.length >= 2) {
      // 首句一列，其余合为下联一列
      const c1 = parts[0];
      const c2 = parts.slice(1).join('');
      return [c1, c2];
    }
    const half = Math.ceil(clean.length / 2);
    return [clean.slice(0, half), clean.slice(half)];
  }

  function paintInscription(p, immediate) {
    const ins = $('hero-painting-text');
    if (!p || !ins) return;
    const apply = () => {
      const [c1, c2] = splitInscriptionQuote(p.quote);
      $('inscription-quote').textContent = c1;
      const col2 = $('inscription-quote-2');
      col2.textContent = c2;
      col2.style.display = c2 ? '' : 'none';
      $('inscription-meta').textContent = `${p.dynasty} · ${p.author}`;
      $('inscription-caption').textContent = p.title;
      ins.dataset.id = String(p.id);
      ins.classList.remove('fading');
    };
    if (immediate) apply();
    else {
      ins.classList.add('fading');
      setTimeout(apply, 360);
    }
  }

  function nextHeroPoem() {
    if (!heroState.items.length) return;
    heroState.idx = (heroState.idx + 1) % heroState.items.length;
    paintInscription(heroState.items[heroState.idx], false);
  }

  function scheduleHeroTimer() {
    clearInterval(heroState.timer);
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    if (heroState.hovering || document.hidden) return;
    heroState.timer = setInterval(nextHeroPoem, 8000);
  }

  function openHeroExamplePoem() {
    const p = heroYesPoem || POEMS.find(x => x.author === '陆游' && x.title.includes('游山西村')) || POEMS[0];
    if (p) openPoemModal(p, POEMS, 0, false);
  }

  function openHeroGemPoem() {
    const p = heroGemPoem || POEMS.find(x => x.gem) || POEMS[1];
    if (p) openPoemModal(p, POEMS, 0, false);
  }

  /* ---------------- 筛选控件事件 ---------------- */
  function bindControls() {
    // 顶栏与全局主题
    $('theme-toggle').addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'night' ? 'paper' : 'night';
      document.documentElement.dataset.theme = next;
      store.set('poet1000.theme', next);
    });
    $('bar-random').addEventListener('click', () => randomPoem(false));
    $('hero-random').addEventListener('click', () => randomPoem(false));
    $('bar-fav').addEventListener('click', () => {
      state.special = state.special === 'fav' ? 'all' : 'fav';
      applyFilters({ scroll: true });
    });

    // 方法弹窗按钮
    document.querySelectorAll('[data-open-method]').forEach(b => {
      b.addEventListener('click', e => { e.preventDefault(); openMethodModal(); });
    });
    document.querySelectorAll('[data-close-method]').forEach(b => {
      b.addEventListener('click', e => { e.preventDefault(); closeMethodModal(); });
    });
    els.methodModal.addEventListener('click', e => {
      if (e.target === els.methodModal) closeMethodModal();
    });

    // 搜索
    let searchTimer = null;
    els.search.addEventListener('input', () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.q = els.search.value.trim();
        applyFilters({ scroll: false });
      }, 120);
    });
    els.search.addEventListener('keydown', e => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        if (els.search.value) {
          els.search.value = '';
          state.q = '';
          applyFilters({ scroll: false });
        }
        if (searchPopoverOpen) closeSearchPopover({ scrollToResults: false });
        else els.search.blur();
      } else if (e.key === 'Enter') {
        clearTimeout(searchTimer);
        state.q = els.search.value.trim();
        const v = state.q;
        // 若纯数字输入，回车直达名次
        if (/^\d{1,4}$/.test(v) && Number(v) >= 1 && Number(v) <= 1000) {
          e.preventDefault();
          applyFilters({ scroll: false });
          if (searchPopoverOpen) closeSearchPopover({ scrollToResults: false });
          jumpToRank(Number(v));
        } else if (searchPopoverOpen) {
          e.preventDefault();
          applyFilters({ scroll: false });
          closeSearchPopover({ scrollToResults: true });
        }
      }
    });
    els.searchClear.addEventListener('click', () => {
      els.search.value = '';
      state.q = '';
      applyFilters({ scroll: false });
      els.search.focus();
    });

    // 窄屏右上角放大镜与悬浮搜索框交互
    if (els.barSearchBtn) {
      els.barSearchBtn.addEventListener('click', () => {
        if (searchPopoverOpen) closeSearchPopover({ scrollToResults: false });
        else openSearchPopover();
      });
    }
    if (els.searchPopoverMask) {
      els.searchPopoverMask.addEventListener('click', () => {
        closeSearchPopover({ scrollToResults: Boolean(state.q) });
      });
    }
    $('search-popover-done').addEventListener('click', () => {
      clearTimeout(searchTimer);
      state.q = els.search.value.trim();
      applyFilters({ scroll: false });
      closeSearchPopover({ scrollToResults: true });
    });
    $('search-popover-clear').addEventListener('click', () => {
      els.search.value = '';
      state.q = '';
      applyFilters({ scroll: false });
      try { els.search.focus({ preventScroll: true }); } catch (e) {}
    });

    // 朝代 chips
    els.eraChips.addEventListener('click', e => {
      const b = e.target.closest('[data-era]');
      if (!b) return;
      state.era = b.dataset.era;
      applyFilters({ scroll: true });
    });
    // 体裁 chips
    $('genre-chips').addEventListener('click', e => {
      const b = e.target.closest('[data-genre]');
      if (!b) return;
      state.genre = b.dataset.genre;
      applyFilters({ scroll: true });
    });
    // 专题 chips
    $('special-chips').addEventListener('click', e => {
      const b = e.target.closest('[data-special]');
      if (!b) return;
      state.special = b.dataset.special;
      applyFilters({ scroll: true });
    });
    // 题材下拉
    els.themeSelect.addEventListener('change', () => {
      state.theme = els.themeSelect.value;
      applyFilters({ scroll: true });
    });
    // 显示视图切换（工具栏）
    document.querySelectorAll('.toolbar .view-switch [data-view]').forEach(b => {
      b.addEventListener('click', () => {
        state.view = b.dataset.view;
        store.set('poet1000.view', state.view);
        applyFilters({ scroll: false });
      });
    });

    // 点赞热榜切换（只改变展示顺序，不改动原榜名次）
    if (els.likeRankBtn) {
      els.likeRankBtn.addEventListener('click', async () => {
        const turningOn = !state.likeRank;
        state.likeRank = turningOn;
        if (turningOn) {
          state.filtersCollapsed = true;
          applyFilters({ scroll: false });
          scrollToCatalogTop();
          if (API_ENABLED) {
            try {
              const res = await fetch('/api/stats', { cache: 'no-store' });
              const j = res.ok ? await res.json().catch(() => null) : null;
              if (j && j.ok) {
                applyServerStats(j);
                if (state.likeRank) applyFilters({ scroll: false });
              }
            } catch (e) {}
          }
        } else {
          applyFilters({ scroll: false });
          scrollToCatalogTop();
        }
      });
    }
    const likeExitBtn = $('like-rank-exit');
    if (likeExitBtn) {
      likeExitBtn.addEventListener('click', () => {
        state.likeRank = false;
        applyFilters({ scroll: false });
        scrollToCatalogTop();
      });
    }

    // 清空筛选与清除单个筛选
    els.resetBtn.addEventListener('click', () => resetFilters(true));
    $('empty-reset').addEventListener('click', () => resetFilters(false));
    els.activeFilters.addEventListener('click', e => {
      const b = e.target.closest('[data-clear]');
      if (!b) return;
      if (b.dataset.clear === 'q') { state.q = ''; els.search.value = ''; }
      if (b.dataset.clear === 'author') state.author = '';
      if (b.dataset.clear === 'theme') state.theme = '';
      if (b.dataset.clear === 'likeRank') state.likeRank = false;
      applyFilters({ scroll: false });
    });

    // 筛选展开收起（统一 filtersCollapsed）
    $('toolbar-filter-toggle').addEventListener('click', () => {
      state.filtersCollapsed = !state.filtersCollapsed;
      state.filtersPinnedAt = Date.now();
      syncFilterUI();
    });
    $('filter-expand').addEventListener('click', () => {
      state.filtersCollapsed = !state.filtersCollapsed;
      syncFilterUI();
    });

    // 名次直达
    const doJump = () => {
      const v = parseInt($('rank-jump').value, 10);
      if (!v || v < 1 || v > 1000) {
        toast('请输入 1 至 1000 之间的名次');
        return;
      }
      jumpToRank(v);
    };
    $('rank-jump-btn').addEventListener('click', doJump);
    $('rank-jump').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); doJump(); } });

    // 名家筛选
    els.authorsChips.addEventListener('click', e => {
      const b = e.target.closest('[data-author]');
      if (!b) return;
      const a = b.dataset.author;
      state.author = state.author === a ? '' : a;
      applyFilters({ scroll: true });
    });

    // 十卷跳转
    els.volumesGrid.addEventListener('click', e => {
      const b = e.target.closest('[data-vol]');
      if (!b) return;
      const v = Number(b.dataset.vol);
      if (hasActiveFilters()) {
        resetFilters(false);
        toast(`已回到完整榜单，跳转至卷${volCn(v)}`);
      }
      requestAnimationFrame(() => {
        const target = $('vol-' + v);
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    });

    // 卡片事件委托
    els.list.addEventListener('click', e => {
      const actEl = e.target.closest('[data-act]');
      if (!actEl) return;
      const cardEl = actEl.closest('.poem-card');
      const act = actEl.dataset.act;
      if (act === 'ext') return; // 外链正常打开新窗口
      if (!cardEl) return;
      const p = BY_ID.get(cardEl.dataset.id);
      if (!p) return;

      switch (act) {
        case 'open':
          openPoemModal(p, state.filtered, 0, false);
          break;
        case 'like':
          toggleLike(p);
          break;
        case 'fav':
          toggleFav(p.id);
          break;
        case 'author': {
          const a = actEl.dataset.val;
          state.author = state.author === a ? '' : a;
          applyFilters({ scroll: true });
          if (state.author) toast(`已筛选作者：${state.author}（再次点击作者名可取消）`);
          break;
        }
        case 'era': {
          state.era = actEl.dataset.val;
          applyFilters({ scroll: true });
          break;
        }
        case 'read': {
          if (speech.activeId !== null && String(speech.activeId) === String(p.id) && speech.cardOnly) {
            stopSpeech(false);
          } else {
            startSpeech(p.quote, p.id, true);
          }
          break;
        }
        case 'copy': {
          const q = (p.qs && p.qs[0]) ? p.qs[0].t : p.quote;
          copyText(`「${q}」\n——〔${p.dynasty}〕${p.author}《${p.title}》`).then(ok => {
            toast(ok ? '已复制代表名句与出处' : '复制未成功，可在细读页手动选取');
          });
          break;
        }
        case 'expand': {
          const key = String(p.id);
          const wrap = actEl.closest('.card-body-wrap');
          const verse = wrap ? wrap.querySelector('.card-verse') : null;
          const willExpand = !state.expanded.has(key);
          if (willExpand) state.expanded.add(key);
          else state.expanded.delete(key);
          if (wrap) wrap.classList.toggle('is-clamped', !willExpand);
          if (verse) verse.classList.toggle('is-clamped', !willExpand);
          actEl.setAttribute('aria-expanded', willExpand ? 'true' : 'false');
          actEl.textContent = willExpand ? '收起原文 ▴' : `展读全篇（${(p.text.match(/\n/g) || []).length + 1} 行 · ${p.text.length} 字）▾`;
          break;
        }
        default: break;
      }
    });

    // 键盘触发 card 内 role=button 的 Enter/Space
    els.list.addEventListener('keydown', e => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const wrap = e.target.closest('.card-quote-wrap[data-act="open"]');
      if (wrap && e.target === wrap) {
        e.preventDefault();
        const cardEl = wrap.closest('.poem-card');
        const p = cardEl && BY_ID.get(cardEl.dataset.id);
        if (p) openPoemModal(p, state.filtered, 0, false);
      }
    });

    // 弹窗内控件
    els.poemModal.addEventListener('click', e => {
      if (e.target === els.poemModal) { closePoemModal(); return; }
      const closeBtn = e.target.closest('[data-close-modal]');
      if (closeBtn) { closePoemModal(); return; }

      const mv = e.target.closest('[data-mview]');
      if (mv) {
        modal.vertical = mv.dataset.mview === 'vertical';
        renderModal();
        return;
      }
      const mq = e.target.closest('[data-mq]');
      if (mq) {
        modal.quoteIdx = Number(mq.dataset.mq) || 0;
        renderModal();
        return;
      }
      const mt = e.target.closest('[data-mtheme]');
      if (mt) {
        state.theme = mt.dataset.mtheme;
        closePoemModal();
        applyFilters({ scroll: true });
        toast(`已筛选题材：${state.theme}`);
        return;
      }
      const mau = e.target.closest('[data-modal-author]');
      if (mau) {
        state.author = mau.dataset.modalAuthor;
        closePoemModal();
        applyFilters({ scroll: true });
        toast(`已筛选作者：${state.author}`);
        return;
      }
    });

    // 弹窗外动作按钮（直接绑定）
    $('modal-prev').addEventListener('click', () => stepModal(-1));
    $('modal-next').addEventListener('click', () => stepModal(1));
    els.modalFavBtn.addEventListener('click', () => {
      const p = currentModalPoem();
      if (p) toggleFav(p.id);
    });
    if (els.modalLikeBtn) {
      els.modalLikeBtn.addEventListener('click', () => {
        const p = currentModalPoem();
        if (p) toggleLike(p);
      });
    }
    els.modalReadBtn.addEventListener('click', () => {
      const p = currentModalPoem();
      if (!p) return;
      if (speech.activeId !== null && !speech.cardOnly) {
        stopSpeech(false);
      } else {
        startSpeech(p.text, p.id, false);
      }
    });
    $('modal-copy').addEventListener('click', () => {
      const p = currentModalPoem();
      if (!p) return;
      const q = p.qs && p.qs[modal.quoteIdx] ? p.qs[modal.quoteIdx].t : p.quote;
      const txt = `《${p.title}》　〔${p.dynasty}〕${p.author}\n\n${p.text}\n\n【代表名句】「${q}」`;
      copyText(txt).then(ok => toast(ok ? '已复制题名、全诗与代表名句' : '复制未成功，请手动选取'));
    });
    $('modal-poster').addEventListener('click', () => {
      const p = currentModalPoem();
      if (p) downloadPoster(p);
    });
    $('modal-lucky').addEventListener('click', () => randomPoem(true));

    // 卷首画与示例卡互动
    const leaf = $('album-leaf');
    leaf.addEventListener('click', e => {
      if (e.target.closest('#next-inscription')) return;
      openCurrentInscription();
    });
    $('hero-painting-text').addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openCurrentInscription(); }
    });
    $('next-inscription').addEventListener('click', e => {
      e.stopPropagation();
      nextHeroPoem();
    });

    const yesCard = $('hero-yes-card');
    yesCard.addEventListener('click', openHeroExamplePoem);
    yesCard.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openHeroExamplePoem(); }
    });

    const gemCard = $('hero-gem-card');
    if (gemCard) {
      gemCard.addEventListener('click', openHeroGemPoem);
      gemCard.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openHeroGemPoem(); }
      });
    }

    // 回到顶部
    const toTop = () => window.scrollTo({ top: 0, behavior: 'smooth' });
    els.backTopFab.addEventListener('click', toTop);
    $('back-to-top').addEventListener('click', toTop);

    // 滚动：工具栏自动收缩与浮动按钮
    let scrollTicking = false;
    window.addEventListener('scroll', () => {
      if (scrollTicking) return;
      scrollTicking = true;
      requestAnimationFrame(() => {
        const y = window.scrollY;
        els.backTopFab.hidden = y < 850;
        // 进入长卷浏览深处后收起筛选面板，保留搜索框与结果栏
        const catTop = els.catalog.getBoundingClientRect().top + y;
        const pinnedRecently = state.filtersPinnedAt && (Date.now() - state.filtersPinnedAt < 6000);
        if (y > catTop + 380 && !pinnedRecently && !state.filtersCollapsed) {
          state.filtersCollapsed = true;
          els.toolbar.classList.add('filters-collapsed');
        }
        scrollTicking = false;
      });
    }, { passive: true });

    // 全局快捷键
    document.addEventListener('keydown', e => {
      if (!els.methodModal.hidden) {
        if (e.key === 'Escape') { e.preventDefault(); closeMethodModal(); }
        else if (e.key === 'Tab') trapFocus(els.methodModal, e);
        return;
      }
      if (modal.isOpen) {
        if (e.key === 'Escape') { e.preventDefault(); closePoemModal(); return; }
        if (e.key === 'ArrowLeft') { e.preventDefault(); stepModal(-1); return; }
        if (e.key === 'ArrowRight') { e.preventDefault(); stepModal(1); return; }
        if (e.key === 'Tab') trapFocus(els.poemModal, e);
        return;
      }
      if (searchPopoverOpen && e.key === 'Escape') {
        e.preventDefault();
        closeSearchPopover({ scrollToResults: false });
        return;
      }
      // / 聚焦搜索
      const tag = (e.target && e.target.tagName || '').toLowerCase();
      const typing = tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target && e.target.isContentEditable);
      if (e.key === '/' && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        if (isCompactLayout()) { openSearchPopover(); return; }
        els.toolbar.scrollIntoView({ behavior: 'smooth', block: 'start' });
        els.search.focus({ preventScroll: true });
      }
    });

    // 浏览器前进/后退 hash 定位
    window.addEventListener('hashchange', handleHashDeepLink);
  }

  function openCurrentInscription() {
    const id = $('hero-painting-text').dataset.id;
    const p = (id && BY_ID.get(id)) || heroState.items[heroState.idx] || POEMS[0];
    if (p) openPoemModal(p, POEMS, 0, false);
  }

  function trapFocus(container, e) {
    const focusables = Array.from(container.querySelectorAll('button:not([disabled]), a[href], input, select, [tabindex]:not([tabindex="-1"])'))
      .filter(el => !el.hidden && el.offsetParent !== null);
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  function handleHashDeepLink() {
    const m = location.hash.match(/^#p-(\d{1,4})$/);
    if (m) {
      const r = Number(m[1]);
      const p = BY_RANK.get(r);
      if (p && (!modal.isOpen || !currentModalPoem() || currentModalPoem().r !== r)) {
        openPoemModal(p, POEMS, 0, false);
      }
    }
  }

  /* ---------------- 启动 ---------------- */
  syncResponsivePlacement();
  if (compactMedia) {
    if (compactMedia.addEventListener) compactMedia.addEventListener('change', syncResponsivePlacement);
    else if (compactMedia.addListener) compactMedia.addListener(syncResponsivePlacement);
  }
  initOverview();
  initHeroExampleCards();
  bindControls();
  applyFilters({ scroll: false });
  initSocial();
  initHeroPainting();

  // 若浏览器不支持 CSS.escape（极旧环境），补一个简易实现
  if (!window.CSS || !CSS.escape) {
    window.CSS = window.CSS || {};
    CSS.escape = s => String(s).replace(/[^a-zA-Z0-9_-]/g, ch => '\\' + ch.charCodeAt(0).toString(16) + ' ');
  }

  // 初次加载若有 #p-N 深链，延时展卷
  if (/^#p-\d+/.test(location.hash)) {
    setTimeout(handleHashDeepLink, 120);
  }
})();
