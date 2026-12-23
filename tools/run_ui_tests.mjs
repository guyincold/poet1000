import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { launchBrowser, sleep } from './cdp_lib.mjs';

const ROOT = path.resolve(process.cwd());
const BASE_URL = process.env.POET_URL || ('file:///' + path.join(ROOT, 'index.html').replace(/\\/g, '/'));
const SHOT_DIR = path.join(os.tmpdir(), 'poet_screenshots');
fs.mkdirSync(SHOT_DIR, { recursive: true });

const results = [];
function check(name, cond, detail = '') {
  results.push({ name, ok: !!cond, detail });
  console.log(`${cond ? 'PASS' : 'FAIL'}  ${name}${detail ? ' — ' + String(detail).slice(0, 180) : ''}`);
}

const browser = await launchBrowser();
try {
  await browser.setViewport(1440, 1000, false, 1);
  await browser.goto(BASE_URL);

  // 1. Load & initial render
  const initInfo = await browser.evalJs(`(() => {
    const cards = document.querySelectorAll('#poem-list .poem-card');
    const vols = document.querySelectorAll('#poem-list .volume-divider');
    return {
      totalData: window.POEMS_DATA.poems.length,
      cards: cards.length,
      vols: vols.length,
      firstQuote: document.querySelector('.poem-card .card-quote')?.textContent || '',
      marksInFirst10: Array.from(document.querySelectorAll('.poem-card')).slice(0, 10).reduce((s, c) => s + c.querySelectorAll('mark.hl').length, 0),
      horizontalOverflow: document.documentElement.scrollWidth - window.innerWidth,
    };
  })()`);
  check('data has 1000 poems', initInfo.totalData === 1000, initInfo.totalData);
  const uniqIds = await browser.evalJs(`new Set(window.POEMS_DATA.poems.map(p => String(p.id))).size`);
  check('all 1000 poem IDs unique for modal lookup', uniqIds === 1000, uniqIds);
  // Variant quote search (曲径通幽处 should find 题破山寺后禅院 via alt variant strings)
  await browser.evalJs(`(() => { const inp = document.getElementById('search-input'); inp.value = '曲径通幽处'; inp.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  await sleep(450);
  const qujingFound = await browser.evalJs(`[...document.querySelectorAll('#poem-list .poem-card')].some(c => c.textContent.includes('题破山寺后禅院'))`);
  check('variant quote search 曲径通幽处 finds 题破山寺后禅院', qujingFound === true);
  await browser.evalJs(`document.getElementById('reset-filters').click()`);
  await sleep(250);
  check('all 1000 cards rendered initially', initInfo.cards === 1000, initInfo.cards);
  check('10 volume dividers rendered', initInfo.vols === 10, initInfo.vols);
  check('highlights present in top 10 cards', initInfo.marksInFirst10 >= 10, initInfo.marksInFirst10);
  check('no horizontal overflow on desktop', initInfo.horizontalOverflow <= 1, initInfo.horizontalOverflow);

  const heroNewBlocks = await browser.evalJs(`(() => ({
    ratio: document.getElementById('stat-genre-ratio')?.textContent || '',
    gemMeta: document.getElementById('hero-gem-meta-text')?.textContent || '',
    hasOldNoCard: !!document.querySelector('.example-no')
  }))()`);
  check('replaced stat cell shows 诗/词 ratio without 零强调', heroNewBlocks.ratio.includes('/') && heroNewBlocks.ratio !== '0', JSON.stringify(heroNewBlocks));
  check('hero second card is positive 句红篇隐 example', heroNewBlocks.gemMeta.includes('苏麟') && !heroNewBlocks.hasOldNoCard);

  await browser.screenshot(path.join(SHOT_DIR, '01-desktop-hero.png'));
  await browser.evalJs(`document.getElementById('hero-gem-card').click()`);
  await sleep(250);
  const gemModal = await browser.evalJs(`({ open: !document.getElementById('poem-modal').hidden, title: document.getElementById('modal-title').textContent })`);
  check('clicking hero 句红篇隐 card opens 断句 modal', gemModal.open && gemModal.title.includes('断句'), JSON.stringify(gemModal));
  await browser.evalJs(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
  await sleep(150);
  await browser.evalJs(`document.getElementById('catalog').scrollIntoView({behavior:'instant'})`);
  await sleep(400);
  await browser.screenshot(path.join(SHOT_DIR, '02-desktop-cards.png'));

  // Verify spans alignment for all 1000 via JS slice
  const spanAudit = await browser.evalJs(`(() => {
    let bad = 0, crossNl = 0, dangling = 0;
    for (const p of window.POEMS_DATA.poems) {
      const T = p.text;
      for (const [s,e] of p.spans) {
        if (!(s >= 0 && s < e && e <= T.length)) bad++;
        if (T.slice(s,e).includes('\\n')) crossNl++;
      }
      if (/[，、；：]$/.test(p.quote)) dangling++;
    }
    return { bad, crossNl, dangling };
  })()`);
  check('all spans valid JS slices', spanAudit.bad === 0, spanAudit.bad);
  check('no span crosses newline', spanAudit.crossNl === 0, spanAudit.crossNl);
  check('no dangling comma quote endings', spanAudit.dangling === 0, spanAudit.dangling);

  // 2. Search
  await browser.evalJs(`(() => {
    const inp = document.getElementById('search-input');
    inp.value = '柳暗花明';
    inp.dispatchEvent(new Event('input', { bubbles: true }));
  })()`);
  await sleep(450);
  const searchRes = await browser.evalJs(`({
    count: document.querySelectorAll('#poem-list .poem-card').length,
    firstText: document.querySelector('#poem-list .poem-card')?.textContent || '',
    label: document.getElementById('result-count-text').textContent
  })`);
  check('search 柳暗花明 narrows results and finds 游山西村', searchRes.count > 0 && searchRes.count < 50 && searchRes.firstText.includes('柳暗花明'), JSON.stringify(searchRes));

  // Multi-token search
  await browser.evalJs(`(() => {
    const inp = document.getElementById('search-input');
    inp.value = '苏轼 明月';
    inp.dispatchEvent(new Event('input', { bubbles: true }));
  })()`);
  await sleep(450);
  const mtRes = await browser.evalJs(`document.querySelectorAll('#poem-list .poem-card').length`);
  check('multi-token search works', mtRes > 0 && mtRes < 30, mtRes);

  await browser.evalJs(`document.getElementById('reset-filters').click()`);
  await sleep(300);
  check('reset filters restores 1000', await browser.evalJs(`document.querySelectorAll('#poem-list .poem-card').length`) === 1000);

  // 3. Special filter gem
  await browser.evalJs(`document.querySelector('#special-chips [data-special="gem"]').click()`);
  await sleep(300);
  const gemRes = await browser.evalJs(`({
    dom: document.querySelectorAll('#poem-list .poem-card').length,
    expected: window.POEMS_DATA.poems.filter(p => p.gem).length,
  })`);
  check('句红篇隐 filter count matches data', gemRes.dom === gemRes.expected && gemRes.dom > 50, JSON.stringify(gemRes));
  await browser.evalJs(`document.getElementById('reset-filters').click()`);
  await sleep(250);

  // 4. Author click filter
  await browser.evalJs(`(() => {
    const btn = document.querySelector('#poem-list .poem-card [data-act="author"]');
    btn.click();
  })()`);
  await sleep(350);
  const authorRes = await browser.evalJs(`({
    hasTag: !!document.querySelector('[data-clear="author"]'),
    cards: document.querySelectorAll('#poem-list .poem-card').length
  })`);
  check('clicking author filters poems and shows removable tag', authorRes.hasTag && authorRes.cards > 0 && authorRes.cards < 100, JSON.stringify(authorRes));
  await browser.evalJs(`document.querySelector('[data-clear="author"]').click()`);
  await sleep(250);

  // 5. Favorites
  await browser.evalJs(`localStorage.removeItem('poet1000.favs')`);
  await browser.evalJs(`document.querySelector('#poem-list .poem-card [data-act="fav"]').click()`);
  await sleep(150);
  check('fav count becomes 1', await browser.evalJs(`document.getElementById('fav-count').textContent`) === '1');
  await browser.evalJs(`document.getElementById('bar-fav').click()`);
  await sleep(350);
  check('fav view shows only bookmarked poem', await browser.evalJs(`document.querySelectorAll('#poem-list .poem-card').length`) === 1);
  await browser.evalJs(`document.getElementById('reset-filters').click()`);
  await sleep(250);
  await browser.evalJs(`document.querySelector('#poem-list .poem-card [data-act="fav"]').click()`); // un-fav cleanup

  // 6. Expand long poem card
  const expandCheck = await browser.evalJs(`(() => {
    const btn = document.querySelector('#poem-list .poem-card [data-act="expand"]');
    if (!btn) return { found: false };
    const card = btn.closest('.poem-card');
    const verse = card.querySelector('.card-verse');
    const beforeClamped = verse.classList.contains('is-clamped');
    btn.click();
    const afterClamped = verse.classList.contains('is-clamped');
    btn.click();
    return { found: true, beforeClamped, afterClamped };
  })()`);
  check('long poem inline expand/collapse works', expandCheck.found && expandCheck.beforeClamped && !expandCheck.afterClamped, JSON.stringify(expandCheck));

  // 7. Modal open, highlight, more quotes, vertical mode, keyboard nav
  await browser.evalJs(`(() => {
    const card = document.querySelector('#poem-list .poem-card[data-rank="10"]') || document.querySelector('#poem-list .poem-card');
    card.querySelector('.card-quote-wrap').click();
  })()`);
  await sleep(350);
  const m1 = await browser.evalJs(`({
    open: !document.getElementById('poem-modal').hidden,
    title: document.getElementById('modal-title').textContent,
    quote: document.getElementById('modal-quote-text').textContent,
    marks: document.querySelectorAll('#modal-text mark.hl').length,
    counter: document.getElementById('modal-counter').textContent,
    hash: location.hash
  })`);
  check('modal opens with quote & highlight', m1.open && m1.quote.length > 2 && m1.marks >= 1, JSON.stringify(m1));
  await browser.screenshot(path.join(SHOT_DIR, '03-modal-horizontal.png'));

  // Vertical mode screenshot
  await browser.evalJs(`document.querySelector('[data-mview="vertical"]').click()`);
  await sleep(250);
  const vMode = await browser.evalJs(`(() => {
    const vl = document.querySelector('#modal-text .v-line');
    const cols = document.querySelectorAll('#modal-text .v-line');
    return {
      cls: document.getElementById('modal-text').classList.contains('vertical-mode'),
      wm: vl ? getComputedStyle(vl).writingMode : '',
      cols: cols.length,
      expectedLines: (window.POEMS_DATA.poems.find(p => String(p.id) === document.querySelector('.poem-card.flash-card')?.dataset.id)?.text || '').split('\\n').length
    };
  })()`);
  check('vertical writing mode activates per poem line (no clipped lines)', vMode.cls && vMode.wm === 'vertical-rl' && vMode.cols >= 4, JSON.stringify(vMode));
  await browser.screenshot(path.join(SHOT_DIR, '04-modal-vertical.png'));

  // Switch back to horizontal and keyboard navigation
  await browser.evalJs(`document.querySelector('[data-mview="horizontal"]').click()`);
  await sleep(100);
  await browser.evalJs(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))`);
  await sleep(250);
  const afterNext = await browser.evalJs(`({ counter: document.getElementById('modal-counter').textContent, title: document.getElementById('modal-title').textContent })`);
  check('ArrowRight moves to next poem in modal', afterNext.title !== m1.title, JSON.stringify(afterNext));
  await browser.evalJs(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }))`);
  await sleep(150);

  // Poster PNG download from modal
  const dlBefore = fs.readdirSync(browser.downloadDir).length;
  await browser.evalJs(`document.getElementById('modal-poster').click()`);
  for (let i = 0; i < 30; i++) {
    await sleep(150);
    const files = fs.readdirSync(browser.downloadDir).filter(f => f.endsWith('.png') && !f.endsWith('.crdownload'));
    if (files.length > dlBefore) break;
  }
  await sleep(300);
  const pngFiles = fs.readdirSync(browser.downloadDir).filter(f => f.endsWith('.png') && !f.endsWith('.crdownload'));
  check('poster PNG generated and downloaded', pngFiles.length >= 1, pngFiles.join(', '));
  if (pngFiles.length) {
    const fp = path.join(browser.downloadDir, pngFiles[0]);
    const buf = fs.readFileSync(fp);
    const isPng = buf.length > 4 && buf[0] === 0x89 && buf[1] === 0x50;
    check('poster file is valid non-empty PNG (>30KB)', isPng && buf.length > 30000, `bytes=${buf.length}`);
    fs.copyFileSync(fp, path.join(SHOT_DIR, 'poster-sample.png'));
  }

  await browser.evalJs(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
  await sleep(150);
  check('Esc closes poem modal', await browser.evalJs(`document.getElementById('poem-modal').hidden`) === true);

  // 8. Method modal
  await browser.evalJs(`document.querySelector('.top-nav [data-open-method]').click()`);
  await sleep(200);
  const methOpen = await browser.evalJs(`({
    open: !document.getElementById('method-modal').hidden,
    hasRule: document.getElementById('method-modal').textContent.includes('只列「诗」与「词」') || document.getElementById('method-modal').textContent.includes('只列')
  })`);
  check('编选凡例 opens with genre rules', methOpen.open && methOpen.hasRule, JSON.stringify(methOpen));
  await browser.screenshot(path.join(SHOT_DIR, '05-method-modal.png'));
  await browser.evalJs(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
  await sleep(150);

  // 9. Night theme
  await browser.evalJs(`window.scrollTo(0,0)`);
  await browser.evalJs(`document.getElementById('theme-toggle').click()`);
  await sleep(250);
  check('night theme toggles', await browser.evalJs(`document.documentElement.dataset.theme`) === 'night');
  await browser.screenshot(path.join(SHOT_DIR, '06-night-hero.png'));
  await browser.evalJs(`document.getElementById('catalog').scrollIntoView({behavior:'instant'})`);
  await sleep(250);
  await browser.screenshot(path.join(SHOT_DIR, '07-night-cards.png'));
  await browser.evalJs(`document.getElementById('theme-toggle').click()`);

  // 10. Deep link #p-123
  await browser.goto(BASE_URL.split('#')[0] + '#p-123');
  await sleep(600);
  const deep = await browser.evalJs(`({
    open: !document.getElementById('poem-modal').hidden,
    label: document.getElementById('modal-rank-label').textContent
  })`);
  check('deep link #p-123 opens rank 123 modal', deep.open && deep.label.includes('一百二十三'), JSON.stringify(deep));
  await browser.evalJs(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);

  // 10b. Era, genre, theme dropdown, quote-only view, rank jump, more-quotes switching, random button, persistence
  await browser.evalJs(`window.scrollTo(0,0)`);
  await browser.evalJs(`document.querySelector('#era-chips [data-era="宋"]').click()`);
  await sleep(300);
  const eraRes = await browser.evalJs(`(() => {
    const cards = [...document.querySelectorAll('#poem-list .poem-card')];
    const dataOk = window.POEMS_DATA.poems.filter(p => p.era === '宋').length;
    return { dom: cards.length, expected: dataOk };
  })()`);
  check('era 宋 filter matches data', eraRes.dom === eraRes.expected, JSON.stringify(eraRes));
  await browser.evalJs(`document.getElementById('reset-filters').click()`);
  await sleep(200);

  await browser.evalJs(`document.querySelector('#genre-chips [data-genre="词"]').click()`);
  await sleep(250);
  const ciCount = await browser.evalJs(`document.querySelectorAll('#poem-list .poem-card').length`);
  const ciExpected = await browser.evalJs(`window.POEMS_DATA.poems.filter(p => p.genre === '词').length`);
  check('genre 词 filter shows only 词', ciCount === ciExpected && ciCount > 100, `${ciCount} vs ${ciExpected}`);
  await browser.evalJs(`document.getElementById('reset-filters').click()`);
  await sleep(200);

  // Theme dropdown
  const themeOk = await browser.evalJs(`(() => {
    const sel = document.getElementById('theme-select');
    const opt = Array.from(sel.options).find(o => o.value && o.value !== '');
    sel.value = opt.value;
    sel.dispatchEvent(new Event('change', { bubbles: true }));
    return opt.value;
  })()`);
  await sleep(250);
  const themeCount = await browser.evalJs(`document.querySelectorAll('#poem-list .poem-card').length`);
  check('theme dropdown filters results', themeCount > 0 && themeCount < 1000, `${themeOk}: ${themeCount}`);
  await browser.evalJs(`document.getElementById('reset-filters').click()`);
  await sleep(200);

  // Quote-only view toggle
  await browser.evalJs(`document.querySelector('.view-switch [data-view="quote"]').click()`);
  await sleep(250);
  const qmode = await browser.evalJs(`({
    cls: document.getElementById('poem-list').classList.contains('quote-mode'),
    bodies: document.querySelectorAll('#poem-list .card-verse').length
  })`);
  check('只览名句 view hides full text bodies', qmode.cls && qmode.bodies === 0, JSON.stringify(qmode));
  await browser.evalJs(`document.querySelector('.view-switch [data-view="full"]').click()`);
  await sleep(250);

  // Rank jump
  await browser.evalJs(`(() => {
    const inp = document.getElementById('rank-jump');
    inp.value = '512';
    document.getElementById('rank-jump-btn').click();
  })()`);
  await sleep(500);
  const jumpOk = await browser.evalJs(`(() => {
    const c = document.querySelector('#poem-list .poem-card[data-rank="512"]');
    return !!c && c.classList.contains('flash-card');
  })()`);
  check('rank jump to 512 finds and flashes target card', jumpOk === true);

  // Modal: switch among 同篇佳句 updates marks & quote banner
  await browser.evalJs(`document.querySelector('#poem-list .poem-card[data-rank="10"] .card-quote-wrap').click()`);
  await sleep(250);
  const mqSwitch = await browser.evalJs(`(() => {
    const chips = document.querySelectorAll('#more-quotes-chips [data-mq]');
    if (chips.length < 2) return { hasMore: false };
    const firstQ = document.getElementById('modal-quote-text').textContent;
    chips[1].click();
    const secondQ = document.getElementById('modal-quote-text').textContent;
    const activeIdx = document.querySelector('#more-quotes-chips .mq-chip.active')?.dataset.mq;
    return { hasMore: true, changed: firstQ !== secondQ, activeIdx };
  })()`);
  check('modal 同篇佳句 chip switches displayed quote & active state', mqSwitch.hasMore && mqSwitch.changed && mqSwitch.activeIdx === '1', JSON.stringify(mqSwitch));
  await browser.evalJs(`document.getElementById('modal-copy').click()`);
  await sleep(150);
  await browser.evalJs(`document.getElementById('modal-read').click()`);
  await sleep(300);
  await browser.evalJs(`document.getElementById('modal-read').click()`); // stop speech gracefully
  await sleep(150);
  await browser.evalJs(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
  await sleep(150);

  // Random button opens modal
  await browser.evalJs(`document.getElementById('hero-random').click()`);
  await sleep(250);
  check('随机抽签 button opens poem modal', await browser.evalJs(`!document.getElementById('poem-modal').hidden`));
  await browser.evalJs(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
  await sleep(150);

  // Persistence across file:// reload (start from clean unfiltered state)
  await browser.evalJs(`document.getElementById('reset-filters').click()`);
  await sleep(250);
  await browser.evalJs(`(() => {
    localStorage.removeItem('poet1000.favs');
    document.querySelector('#poem-list .poem-card [data-act="fav"]').click();
  })()`);
  await sleep(150);
  await browser.goto(BASE_URL.split('#')[0]);
  await sleep(350);
  const persisted = await browser.evalJs(`document.getElementById('fav-count').textContent`);
  check('favorites persist across page reload', persisted === '1', persisted);
  await browser.evalJs(`localStorage.removeItem('poet1000.favs')`);

  // 11. Mobile layout (390x844)
  await browser.setViewport(390, 844, true, 2);
  await browser.goto(BASE_URL.split('#')[0]);
  await sleep(400);
  const mob = await browser.evalJs(`({
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    cards: document.querySelectorAll('.poem-card').length
  })`);
  check('mobile has no horizontal overflow and renders cards', mob.overflow <= 1 && mob.cards === 1000, JSON.stringify(mob));
  await browser.screenshot(path.join(SHOT_DIR, '08-mobile-hero.png'));
  await browser.evalJs(`document.getElementById('catalog').scrollIntoView({behavior:'instant'})`);
  await sleep(250);
  await browser.screenshot(path.join(SHOT_DIR, '09-mobile-cards.png'));
  await browser.evalJs(`document.querySelector('.poem-card .card-quote-wrap').click()`);
  await sleep(250);
  await browser.screenshot(path.join(SHOT_DIR, '10-mobile-modal.png'));
  await browser.evalJs(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
  await sleep(150);

  // 11b. Mobile magnifier popover & non-sticky slim toolbar
  await browser.evalJs(`document.getElementById('catalog').scrollIntoView({behavior:'instant'})`);
  await sleep(250);
  const mobInit = await browser.evalJs(`(() => {
    const btn = document.getElementById('bar-search-btn');
    const pop = document.getElementById('search-popover');
    const tb = document.getElementById('toolbar');
    const inp = document.getElementById('search-input');
    return {
      btnVisible: btn.offsetParent !== null,
      popHidden: pop.hidden,
      inputHiddenInToolbar: inp.offsetParent === null,
      inputInPopover: !!inp.closest('#search-popover'),
      toolbarPos: getComputedStyle(tb).position,
      dupFilterBtnHidden: document.getElementById('filter-expand').offsetParent === null && getComputedStyle(document.getElementById('filter-expand').closest('.filter-toggle-row')).display === 'none',
      overflow: document.documentElement.scrollWidth - window.innerWidth,
      filtersCollapsed: tb.classList.contains('filters-collapsed')
    };
  })()`);
  check('mobile magnifier shown & search input not resident', mobInit.btnVisible && mobInit.popHidden && mobInit.inputHiddenInToolbar && mobInit.inputInPopover, JSON.stringify(mobInit));
  check('mobile toolbar non-sticky, slim & no duplicate filter toggle', mobInit.toolbarPos === 'static' && mobInit.dupFilterBtnHidden && mobInit.filtersCollapsed && mobInit.overflow <= 1, JSON.stringify(mobInit));

  await browser.evalJs(`document.getElementById('bar-search-btn').click()`);
  await sleep(150);
  const popOpen = await browser.evalJs(`(() => ({
    open: !document.getElementById('search-popover').hidden,
    expanded: document.getElementById('bar-search-btn').getAttribute('aria-expanded'),
    focused: document.activeElement && document.activeElement.id === 'search-input',
    inputRectH: document.getElementById('search-input').getBoundingClientRect().height
  }))()`);
  check('tapping magnifier opens floating search and focuses input', popOpen.open && popOpen.expanded === 'true' && popOpen.focused && popOpen.inputRectH > 30, JSON.stringify(popOpen));

  await browser.evalJs(`(() => {
    const inp = document.getElementById('search-input');
    inp.value = '柳暗花明';
    inp.dispatchEvent(new Event('input', { bubbles: true }));
  })()`);
  await sleep(350);
  await browser.screenshot(path.join(SHOT_DIR, '11-mobile-search-popover.png'));
  await browser.evalJs(`document.getElementById('search-popover-done').click()`);
  await sleep(450);
  const afterDone = await browser.evalJs(`(() => ({
    closed: document.getElementById('search-popover').hidden,
    cards: document.querySelectorAll('#poem-list .poem-card').length,
    dotShown: !document.getElementById('bar-search-dot').hidden,
    searchTag: document.querySelector('[data-clear="q"]')?.textContent || ''
  }))()`);
  check('popover Done closes box, filters list & shows dot + clear tag', afterDone.closed && afterDone.cards > 0 && afterDone.cards < 50 && afterDone.dotShown && afterDone.searchTag.includes('柳暗花明'), JSON.stringify(afterDone));

  await browser.evalJs(`document.querySelector('[data-clear="q"]').click()`);
  await sleep(200);
  const afterClearTag = await browser.evalJs(`({
    cards: document.querySelectorAll('#poem-list .poem-card').length,
    dotHidden: document.getElementById('bar-search-dot').hidden,
    val: document.getElementById('search-input').value
  })`);
  check('clearing search tag restores 1000 and hides dot', afterClearTag.cards === 1000 && afterClearTag.dotHidden && afterClearTag.val === '', JSON.stringify(afterClearTag));

  // Mobile expand filters shows view-switch & rank jump inside panel
  await browser.evalJs(`document.getElementById('toolbar-filter-toggle').click()`);
  await sleep(150);
  const mobFilterOpen = await browser.evalJs(`(() => ({
    expanded: document.getElementById('filters-panel').offsetParent !== null,
    viewInPanel: !!document.querySelector('#filters-panel .view-switch'),
    jumpInPanel: !!document.querySelector('#filters-panel .jump-box')
  }))()`);
  check('mobile filter panel expands with view-switch and rank jump inside', mobFilterOpen.expanded && mobFilterOpen.viewInPanel && mobFilterOpen.jumpInPanel, JSON.stringify(mobFilterOpen));
  await browser.evalJs(`document.getElementById('toolbar-filter-toggle').click()`);

  // Scroll deep into list: toolbar must scroll away (not sticky over poems)
  await browser.evalJs(`window.scrollTo({ top: document.getElementById('toolbar').getBoundingClientRect().top + window.scrollY + 1200, behavior: 'instant' })`);
  await sleep(300);
  const mobDeep = await browser.evalJs(`(() => ({
    toolbarBottom: document.getElementById('toolbar').getBoundingClientRect().bottom,
    barBtnVisible: document.getElementById('bar-search-btn').offsetParent !== null
  }))()`);
  check('scrolling deep on mobile leaves zero sticky toolbar covering poems', mobDeep.toolbarBottom < 60 && mobDeep.barBtnVisible, JSON.stringify(mobDeep));
  await browser.screenshot(path.join(SHOT_DIR, '12-mobile-scrolled-clean.png'));

  // Resize back to desktop restores inline toolbar search
  await browser.setViewport(1440, 1000, false, 1);
  await sleep(250);
  const deskRestored = await browser.evalJs(`(() => ({
    inToolbar: !!document.querySelector('#toolbar-row-main, .toolbar-row-main') && !!document.querySelector('.toolbar-row-main > .search-wrap #search-input'),
    btnHidden: document.getElementById('bar-search-btn').offsetParent === null,
    popHidden: document.getElementById('search-popover').hidden
  }))()`);
  check('resizing back to desktop restores inline search bar', deskRestored.inToolbar && deskRestored.btnHidden && deskRestored.popHidden, JSON.stringify(deskRestored));
  check('no uncaught page JS exceptions', browser.pageErrors.length === 0, browser.pageErrors.slice(0, 3).join(' | '));
  check('no console.error logs', browser.consoleErrors.length === 0, browser.consoleErrors.slice(0, 3).join(' | '));

  const failed = results.filter(r => !r.ok);
  console.log(`\nSUMMARY: ${results.length - failed.length}/${results.length} passed. Screenshots in ${SHOT_DIR}`);
  fs.writeFileSync(path.join(SHOT_DIR, 'test-results.json'), JSON.stringify(results, null, 2));
  process.exitCode = failed.length ? 1 : 0;
} catch (e) {
  console.error('TEST HARNESS ERROR:', e);
  process.exitCode = 2;
} finally {
  await browser.close();
}
