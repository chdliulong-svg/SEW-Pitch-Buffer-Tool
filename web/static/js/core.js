/* ============================================================
   变桨数据分析 · Web 前端
   ============================================================ */
'use strict';

const API_TIMEOUT_LONG = 180000;
const DEFAULT_MAX_POINTS = 30000;

// ---------- 全局状态 ----------
const S = {
  files: [],               // 已打开文件状态池（每文件独立，切换互不覆盖）
  activeFileId: null,      // 当前激活文件 ID
  _fileSeq: 0,
  activeTab: 'events',
  sessionId: null,
  overview: null,
  signalTree: null,        // /api/signals 返回
  events: [],
  modeSegments: {},
  evTimeBounds: null,
  evTlRange: null,
  evViewMode: 'table',
  pages: [],               // [{title, curves:[{axis,key,label,unit}], subplots, activeSub}]
  curPage: 0,
  plotEl: null,            // Plotly 图形节点（.js-plotly-plot）
  plottedKeys: new Set(),  // 已绘制的 "axis|key"
  selectedSignal: null,    // 左侧树当前选中的信号
  filterText: '',
  filterCat: 'all',        // 'all' | 'fired' | 'changed' | 'analog' | 'discrete' | 'plotted'
  evFilterKind: 'all',
  evFilterAxis: 'all',
  evFilterText: '',
  evFilterExclude: '润滑',
  checks: [],
  checkSummary: [],
  commQuality: null,
  lastSeries: null,
  abMode: false,
  cursorA: null,
  cursorB: null,
  statsWindowOnly: false,
  syncX: true,
  sharedXRange: null,
  mappingConfig: null,
  faultVendor: '',
  faultVendors: { 1: '', 2: '', 3: '' },
  eventMarker: null,
  theme: 'light',
  _lastHoverT: null,
};

function currentMappingName() {
  const sel = $('selMapping');
  return (sel && sel.value) ? sel.value : (S.mappingConfig || undefined);
}

function captureSharedXRange() {
  if (!S.syncX) return;
  const xr = currentXRange();
  if (xr && isFinite(xr.min) && isFinite(xr.max)) {
    S.sharedXRange = { min: xr.min, max: xr.max };
  }
}

const COLORS = ['#2f81f7','#e5484d','#30a46c','#f5a524','#a58ad4',
                '#00b8d9','#ff7ab2','#8b98a5','#b8863b','#4cc38a',
                '#7f5af0','#ff9f45','#26a0a0','#d6686b','#8ea8c3'];

// ---------- DOM ----------
const $ = (id) => document.getElementById(id);
const elFile = $('fileInput');
const elTree = $('tree');
const elOverlay = $('overlay');
const elOverlayText = $('overlayText');
const elToast = $('toast');

// ---------- 工具 ----------
function toast(msg, isErr) {
  elToast.textContent = msg;
  elToast.className = 'toast' + (isErr ? ' err' : '');
  elToast.hidden = false;
  clearTimeout(elToast._t);
  elToast._t = setTimeout(() => { elToast.hidden = true; }, isErr ? 5000 : 2600);
}

function showOverlay(text, pct) {
  elOverlayText.textContent = text || '正在解析…';
  const prog = $('overlayProg');
  const bar = $('overlayProgBar');
  if (prog && bar) {
    if (typeof pct === 'number' && isFinite(pct)) {
      const clamped = Math.max(0, Math.min(100, pct));
      prog.hidden = false;
      bar.style.width = clamped.toFixed(1) + '%';
    } else {
      prog.hidden = true;
      bar.style.width = '0%';
    }
  }
  elOverlay.hidden = false;
}
function hideOverlay() {
  elOverlay.hidden = true;
  const prog = $('overlayProg');
  if (prog) prog.hidden = true;
}

function fmt(v, digits) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  if (typeof v !== 'number') return String(v);
  const a = Math.abs(v);
  const d = digits !== undefined ? digits :
            (a >= 1000 ? 1 : a >= 100 ? 2 : a >= 1 ? 3 : 4);
  return v.toFixed(d);
}

if (typeof window !== 'undefined' && typeof window.fetch === 'function') {
  const _origFetch = window.fetch.bind(window);
  window.fetch = async function (input, init) {
    const r = await _origFetch(input, init);
    const u = typeof input === 'string' ? input : (input && input.url) || '';
    if (r.status === 401 && !u.includes('/api/login')) {
      const nxt = encodeURIComponent(window.location.pathname + window.location.search);
      window.location.href = '/login?next=' + nxt;
    }
    return r;
  };
}

async function api(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || msg; } catch (e) {}
    throw new Error(msg);
  }
  return r.json();
}

const axisColor = (a) => a === 1 ? '#2f81f7' : a === 2 ? '#e5484d'
                        : a === 3 ? '#30a46c' : '#8b98a5';
const axisLabel = (a) => a === 0 ? '主控' : '轴' + a;

// ============================================================
// 加载文件与多文件工作区管理
// ============================================================
const MAX_CACHED_SERIES_FILES = 4;

function getActiveFile() {
  if (!S.activeFileId || !Array.isArray(S.files)) return null;
  return S.files.find((f) => f.id === S.activeFileId) || null;
}

function seriesCoversPage(res, page) {
  if (!res || !Array.isArray(res.series) || !page) return false;
  const curves = getPageAllCurves(page);
  if (!curves.length) return false;
  const avail = new Set(res.series.filter((s) => s && s.ok).map((s) => `${s.axis}|${s.key}`));
  return curves.every((c) => avail.has(`${c.axis}|${c.key}`));
}

function pruneFileSeriesCache() {
  const withCache = S.files.filter((f) => f.lastSeries && f.id !== S.activeFileId);
  if (withCache.length <= MAX_CACHED_SERIES_FILES - 1) return;
  withCache.sort((a, b) => (b.lastActiveAt || 0) - (a.lastActiveAt || 0));
  for (let i = MAX_CACHED_SERIES_FILES - 1; i < withCache.length; i++) {
    withCache[i].lastSeries = null;
  }
}

function saveActiveFileState() {
  const cur = getActiveFile();
  if (!cur) return;
  cur.sessionId = S.sessionId;
  cur.overview = S.overview;
  cur.signalTree = S.signalTree;
  cur.events = S.events;
  cur.modeSegments = S.modeSegments;
  cur.evTimeBounds = S.evTimeBounds;
  cur.evTlRange = S.evTlRange ? { ...S.evTlRange } : null;
  cur.checks = S.checks;
  cur.checkSummary = S.checkSummary;
  cur.commQuality = S.commQuality;
  cur.pages = S.pages;
  cur.curPage = S.curPage;
  cur.savedXRange = (S.plotEl && typeof currentXRange === 'function') ? currentXRange() : cur.savedXRange;
  cur.savedYRanges = (S.plotEl && typeof currentYRanges === 'function') ? currentYRanges() : cur.savedYRanges;
  cur.sharedXRange = S.sharedXRange;
  cur.history = Array.isArray(S.history) ? S.history.slice() : [];
  cur.histIdx = typeof S.histIdx === 'number' ? S.histIdx : -1;
  cur.abMode = !!S.abMode;
  cur.cursorA = S.cursorA;
  cur.cursorB = S.cursorB;
  cur.eventMarker = S.eventMarker;
  cur.mappingConfig = S.mappingConfig;
  cur.faultVendor = S.faultVendor || '';
  cur.faultVendors = Object.assign({ 1: '', 2: '', 3: '' }, S.faultVendors || {});
  cur.filterText = S.filterText || '';
  cur.filterCat = S.filterCat || 'all';
  cur.evFilterKind = S.evFilterKind || 'all';
  cur.evFilterAxis = S.evFilterAxis || 'all';
  cur.evFilterText = S.evFilterText || '';
  cur.evFilterExclude = S.evFilterExclude !== undefined ? S.evFilterExclude : '润滑';
  cur.treeScrollTop = elTree ? (elTree.scrollTop || 0) : 0;
  cur.activeTab = S.activeTab || 'events';
  cur.lastSeries = S.lastSeries;
  cur.lastActiveAt = Date.now();
  pruneFileSeriesCache();
}

function applyFileStateToS(rec) {
  S.activeFileId = rec.id;
  S.sessionId = rec.sessionId;
  S.overview = rec.overview;
  S.signalTree = rec.signalTree;
  S.events = rec.events || [];
  S.modeSegments = rec.modeSegments || {};
  S.evTimeBounds = rec.evTimeBounds || null;
  S.evTlRange = rec.evTlRange ? { ...rec.evTlRange } : null;
  S._cmpExpanded = new Set();
  S._commDetailAxis = null;
  S.checks = rec.checks || [];
  S.checkSummary = rec.checkSummary || [];
  S.commQuality = rec.commQuality || null;
  S.pages = (Array.isArray(rec.pages) && rec.pages.length) ? rec.pages : [makePage()];
  S.curPage = Math.min(Math.max(rec.curPage || 0, 0), S.pages.length - 1);
  S.sharedXRange = rec.sharedXRange || null;
  S.history = Array.isArray(rec.history) ? rec.history.slice() : [];
  S.histIdx = typeof rec.histIdx === 'number' ? rec.histIdx : -1;
  S.abMode = !!rec.abMode;
  S.cursorA = rec.cursorA !== undefined ? rec.cursorA : null;
  S.cursorB = rec.cursorB !== undefined ? rec.cursorB : null;
  S.eventMarker = rec.eventMarker || null;
  S.mappingConfig = rec.mappingConfig || S.mappingConfig;
  S.faultVendor = rec.faultVendor || '';
  S.faultVendors = Object.assign({ 1: '', 2: '', 3: '' }, rec.faultVendors || {});
  S.filterText = rec.filterText || '';
  S.filterCat = rec.filterCat || 'all';
  S.evFilterKind = rec.evFilterKind || 'all';
  S.evFilterAxis = rec.evFilterAxis || 'all';
  S.evFilterText = rec.evFilterText || '';
  S.evFilterExclude = rec.evFilterExclude !== undefined ? rec.evFilterExclude : '润滑';
  S.activeTab = rec.activeTab || 'events';
  S.lastSeries = rec.lastSeries || null;
  rec.lastActiveAt = Date.now();
}

function updateBrandAndFileChip(ov) {
  const elBrandSub = $('brandSub');
  if (elBrandSub) {
    const cov = (ov && ov.pfuCoverage) || {};
    const srcKind = ov && ov.meta && ov.meta.source === 'parquet' ? '高频 HF(.parquet)' : 'Buffer(.sec/.csv)';
    const axVendors = [1, 2, 3]
      .map((a) => ({ a, v: (cov[String(a)] || cov[a] || {}).vendor || '' }))
      .filter((x) => x.v);
    if (!axVendors.length) {
      elBrandSub.textContent = srcKind;
    } else {
      const uniq = Array.from(new Set(axVendors.map((x) => x.v)));
      if (uniq.length === 1) {
        elBrandSub.textContent = srcKind + ' · ' + uniq[0];
      } else {
        elBrandSub.textContent = srcKind + ' · ' + axVendors.map((x) => `轴${x.a}:${x.v}`).join(' / ');
      }
    }
  }
  const btnExpSrc = $('btnExpSource');
  if (btnExpSrc) {
    const fn = String((ov && ov.fileName) || '').toLowerCase();
    if (fn.endsWith('.parquet')) {
      btnExpSrc.textContent = '⚡ 导出原始高频文件 (.parquet)';
    } else if (fn.endsWith('.sec')) {
      btnExpSrc.textContent = '📦 导出原始 Buffer 文件 (.sec)';
    } else if (fn.endsWith('.csv')) {
      btnExpSrc.textContent = '📄 导出原始 Buffer 文件 (.csv)';
    } else {
      btnExpSrc.textContent = '📦 导出原始文件 (.sec / .parquet)';
    }
  }
  const picker = $('filePicker');
  const elFile = $('currentFileName');
  const elText = $('currentFileText');
  const elDot = $('currentFileDot');
  const elCnt = $('currentFileCount');
  if (picker) picker.hidden = !(ov && ov.fileName);
  if (elFile && ov && ov.fileName) {
    const active = getActiveFile();
    const sev = active ? fileTabSeverity(active) : 'ok';
    if (elDot) elDot.className = 'file-tab-dot ' + sev;
    if (elText) elText.textContent = ov.fileName;
    else elFile.textContent = ov.fileName;
    if (elCnt) {
      if (S.files.length > 1) {
        const idx = S.files.findIndex((f) => f.id === S.activeFileId);
        elCnt.textContent = `${idx + 1}/${S.files.length}`;
        elCnt.hidden = false;
      } else {
        elCnt.textContent = '';
        elCnt.hidden = true;
      }
    }
    elFile.title = S.files.length > 1
      ? `当前文件：${ov.fileName}（点击下拉切换或管理已打开的 ${S.files.length} 个文件）`
      : `当前文件：${ov.fileName}（点击管理或打开更多文件）`;
  } else if (elFile) {
    if (elText) elText.textContent = '';
    if (elCnt) elCnt.hidden = true;
  }
}

function syncControlsForFile(rec) {
  if (rec.mappingConfig && $('selMapping')) $('selMapping').value = rec.mappingConfig;
  if ($('selFaultVendor')) $('selFaultVendor').value = rec.faultVendor || '';
  if ($('filter')) $('filter').value = rec.filterText || '';
  if ($('treePills')) {
    const cat = rec.filterCat || 'all';
    $('treePills').querySelectorAll('.pill').forEach((p) => {
      p.classList.toggle('active', p.dataset && p.dataset.cat === cat);
    });
  }
  if ($('evAxisSel')) $('evAxisSel').value = rec.evFilterAxis || 'all';
  if ($('evFilter')) $('evFilter').value = rec.evFilterText || '';
  if ($('evExcludeFilter')) $('evExcludeFilter').value = rec.evFilterExclude !== undefined ? rec.evFilterExclude : '润滑';
  if ($('evKindPills')) {
    const kind = rec.evFilterKind || 'all';
    $('evKindPills').querySelectorAll('.pill').forEach((p) => {
      p.classList.toggle('active', p.dataset && p.dataset.kind === kind);
    });
  }
  if ($('btnExport')) $('btnExport').disabled = !rec.sessionId;
  if ($('btnMeasureAB')) $('btnMeasureAB').classList.toggle('active', !!rec.abMode);
  if (typeof updateABBar === 'function') updateABBar();
  if (typeof updateHistButtons === 'function') updateHistButtons();
  updateBrandAndFileChip(rec.overview);
  if (typeof activateInfoTab === 'function') activateInfoTab(rec.activeTab || 'events', false);
}

function fileTabSeverity(rec) {
  const tree = rec.signalTree;
  let hasFault = false;
  if (tree && Array.isArray(tree.axes)) {
    hasFault = tree.axes.some((ax) => (ax.groups || []).some(
      (g) => g.group === 'fault' && (g.signals || []).some((s) => s.triggered)
    ));
  }
  if (hasFault) return 'fault';
  const cq = rec.commQuality;
  const over100 = cq && (cq.axes || []).some(
    (a) => a.maxGap !== null && a.maxGap !== undefined && a.maxGap > 0.10
  );
  if (cq && (cq.hasAlert || over100)) return 'warn';
  if ((rec.checks || []).length > 0) return 'warn';
  return 'ok';
}

function closeAllFiles() {
  if (!S.files.length) return;
  const sids = S.files.map((f) => f.sessionId).filter(Boolean);
  S.files = [];
  sids.forEach((sid) => {
    try {
      fetch('/api/session/' + sid, { method: 'DELETE' }).catch(() => {});
    } catch (e) {}
  });
  if ($('fileMenu')) $('fileMenu').hidden = true;
  resetToEmptyWorkspace();
}

function renderFileTabs() {
  const menu = $('fileMenu');
  updateBrandAndFileChip(S.overview);
  if (!menu) return;
  if (!S.files.length) {
    menu.hidden = true;
    menu.replaceChildren();
    return;
  }
  menu.replaceChildren();

  const head = document.createElement('div');
  head.className = 'file-pop-head';
  const title = document.createElement('span');
  title.textContent = `已打开文件 (${S.files.length})`;
  head.appendChild(title);

  const headActs = document.createElement('div');
  headActs.className = 'file-pop-head-acts';
  const btnAdd = document.createElement('button');
  btnAdd.type = 'button';
  btnAdd.className = 'file-pop-link';
  btnAdd.textContent = '+ 打开';
  btnAdd.title = '添加更多 .sec / .csv 文件';
  btnAdd.addEventListener('click', (ev) => {
    ev.stopPropagation();
    menu.hidden = true;
    if (elFile) elFile.click();
  });
  headActs.appendChild(btnAdd);

  if (S.files.length > 1) {
    const btnClrAll = document.createElement('button');
    btnClrAll.type = 'button';
    btnClrAll.className = 'file-pop-link danger';
    btnClrAll.textContent = '关闭全部';
    btnClrAll.title = '关闭所有已打开文件';
    btnClrAll.addEventListener('click', (ev) => {
      ev.stopPropagation();
      closeAllFiles();
    });
    headActs.appendChild(btnClrAll);
  }
  head.appendChild(headActs);
  menu.appendChild(head);

  const list = document.createElement('div');
  list.className = 'file-pop-list';
  S.files.forEach((rec) => {
    const row = document.createElement('div');
    const isAct = rec.id === S.activeFileId;
    row.className = 'file-pop-item'
      + (isAct ? ' active' : '')
      + (rec.expired ? ' expired' : '');
    row.setAttribute('role', 'option');
    row.setAttribute('aria-selected', isAct ? 'true' : 'false');

    const sev = fileTabSeverity(rec);
    const dot = document.createElement('span');
    dot.className = 'file-tab-dot ' + sev;
    row.appendChild(dot);

    const main = document.createElement('div');
    main.className = 'file-pop-main';
    const nm = document.createElement('div');
    nm.className = 'file-pop-name';
    nm.textContent = (isAct ? '✓ ' : '') + (rec.fileName || '未命名文件');
    main.appendChild(nm);

    const m = (rec.overview && rec.overview.meta) || {};
    const parts = [];
    if (m.source === 'csv') parts.push('宽表 CSV');
    if (typeof m.duration === 'number') parts.push(`${m.duration.toFixed(1)}s`);
    const curveCnt = (rec.pages || []).reduce((acc, p) => acc + getPageAllCurves(p).length, 0);
    if (curveCnt > 0) parts.push(`${curveCnt} 条曲线`);
    if (sev === 'fault') parts.push('有故障');
    else if (sev === 'warn') parts.push('通讯/一致性告警');
    if (rec.expired) parts.push('会话已过期');
    const sub = document.createElement('div');
    sub.className = 'file-pop-sub';
    sub.textContent = parts.join(' · ') || '就绪';
    main.appendChild(sub);
    row.appendChild(main);

    const acts = document.createElement('div');
    acts.className = 'file-pop-acts';

    const infoBtn = document.createElement('button');
    infoBtn.type = 'button';
    infoBtn.className = 'file-pop-act';
    infoBtn.textContent = 'ⓘ';
    infoBtn.title = '查看该文件详细信息';
    infoBtn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      menu.hidden = true;
      if (typeof openFileInfoModal === 'function') openFileInfoModal(rec.id);
    });
    acts.appendChild(infoBtn);

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'file-pop-act del';
    delBtn.textContent = '×';
    delBtn.title = '关闭并移除该文件';
    delBtn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      closeFile(rec.id);
    });
    acts.appendChild(delBtn);

    row.appendChild(acts);
    row.addEventListener('click', (ev) => {
      ev.stopPropagation();
      menu.hidden = true;
      switchToFile(rec.id);
    });
    list.appendChild(row);
  });
  menu.appendChild(list);
}

(function setupFilePickerMenu() {
  const btn = $('currentFileName');
  const menu = $('fileMenu');
  const btnClose = $('btnCloseCurrentFile');
  if (btn && menu) {
    btn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      if (!S.files.length) return;
      const show = !!menu.hidden;
      if (typeof closeAllPopovers === 'function') closeAllPopovers(show ? 'fileMenu' : null);
      if (show) renderFileTabs();
      menu.hidden = !show;
    });
    menu.addEventListener('click', (ev) => ev.stopPropagation());
  }
  if (btnClose) {
    btnClose.addEventListener('click', (ev) => {
      ev.stopPropagation();
      if (typeof closeAllPopovers === 'function') closeAllPopovers();
      if (S.activeFileId) closeFile(S.activeFileId);
    });
  }
})();

function renderActiveWorkspaceViews(target) {
  renderTree();
  if (elTree && target && typeof target.treeScrollTop === 'number') {
    elTree.scrollTop = target.treeScrollTop;
  }
  renderOverview(target ? target.overview : S.overview);
  renderEvents();
  renderCompare();
  renderCommQuality();
  renderInfo(target ? target.overview : S.overview);
  renderPages();
  renderFileTabs();
  updateStatus();
}

function switchToFile(fileId) {
  if (!fileId || fileId === S.activeFileId) return;
  const target = S.files.find((f) => f.id === fileId);
  if (!target) return;

  saveActiveFileState();
  applyFileStateToS(target);
  syncControlsForFile(target);
  renderActiveWorkspaceViews(target);

  const page = S.pages[S.curPage];
  if (!page || !getPageAllCurves(page).length) {
    clearPlot();
    return;
  }
  if (seriesCoversPage(target.lastSeries, page)) {
    drawPlot(target.lastSeries, page, target.savedXRange || null, target.savedYRanges || null, true);
    renderStats(target.lastSeries, target.savedXRange || null);
    markPlotted();
    if (target.savedXRange && typeof updateWinSpan === 'function') {
      updateWinSpan(target.savedXRange.min, target.savedXRange.max);
    }
  } else {
    redraw(target.savedXRange || null);
  }
}

function resetToEmptyWorkspace() {
  S.activeFileId = null;
  S.sessionId = null;
  S.overview = null;
  S.signalTree = null;
  S.events = [];
  S.modeSegments = {};
  S.evTimeBounds = null;
  S.evTlRange = null;
  S._commDetailAxis = null;
  S.checks = [];
  S.checkSummary = [];
  S.commQuality = null;
  S.pages = [];
  S.curPage = 0;
  S.lastSeries = null;
  S.plottedKeys.clear();
  S.selectedSignal = null;
  S.history = [];
  S.histIdx = -1;
  S.abMode = false;
  S.cursorA = null;
  S.cursorB = null;
  S.sharedXRange = null;
  S.eventMarker = null;
  S.faultVendor = '';
  S.faultVendors = { 1: '', 2: '', 3: '' };

  if ($('btnExport')) $('btnExport').disabled = true;
  if ($('btnMeasureAB')) $('btnMeasureAB').classList.remove('active');
  if ($('selFaultVendor')) $('selFaultVendor').value = '';
  updateBrandAndFileChip(null);
  if (elTree) elTree.innerHTML = '<div class="empty">尚未加载数据</div>';
  const bar = $('pageBar');
  if (bar) bar.querySelectorAll('.page-btn').forEach((b) => b.remove());
  if ($('subTabs')) $('subTabs').replaceChildren();
  if ($('btnExitSubFocus')) $('btnExitSubFocus').hidden = true;
  if ($('curveCount')) $('curveCount').textContent = '0 条曲线';

  if (typeof drawOverview === 'function') drawOverview({ faults: [] });
  if (typeof renderEvents === 'function') renderEvents();
  if (typeof renderCompare === 'function') renderCompare();
  if (typeof renderCommQuality === 'function') renderCommQuality();
  if (typeof renderInfo === 'function') renderInfo(null);
  if (typeof updateABBar === 'function') updateABBar();
  if (typeof updateHistButtons === 'function') updateHistButtons();
  clearPlot();
  renderFileTabs();
  updateStatus();
}

function closeFile(fileId) {
  const idx = S.files.findIndex((f) => f.id === fileId);
  if (idx < 0) return;
  const [removed] = S.files.splice(idx, 1);
  if (removed && removed.sessionId) {
    try {
      fetch('/api/session/' + removed.sessionId, { method: 'DELETE' }).catch(() => {});
    } catch (e) {}
  }
  if (fileId !== S.activeFileId) {
    renderFileTabs();
    return;
  }
  if (!S.files.length) {
    resetToEmptyWorkspace();
    return;
  }
  const next = S.files[Math.min(idx, S.files.length - 1)];
  applyFileStateToS(next);
  syncControlsForFile(next);
  renderActiveWorkspaceViews(next);
  const page = S.pages[S.curPage];
  if (!page || !getPageAllCurves(page).length) {
    clearPlot();
  } else if (seriesCoversPage(next.lastSeries, page)) {
    drawPlot(next.lastSeries, page, next.savedXRange || null, next.savedYRanges || null, true);
    renderStats(next.lastSeries, next.savedXRange || null);
    markPlotted();
  } else {
    redraw(next.savedXRange || null);
  }
}

/**
 * 上传并解析单个或批量 File 对象（供文件选择框与拖放共用）。
 */
function uploadFormWithProgress(url, formData, timeoutMs, onProgress, onUploadDone) {
  if (typeof XMLHttpRequest === 'undefined') {
    return apiWithTimeout(url, { method: 'POST', body: formData }, timeoutMs);
  }
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url, true);
    xhr.timeout = timeoutMs || API_TIMEOUT_LONG;
    if (xhr.upload) {
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && ev.total > 0 && typeof onProgress === 'function') {
          onProgress(ev.loaded, ev.total);
        }
      };
      xhr.upload.onload = () => {
        if (typeof onUploadDone === 'function') onUploadDone();
      };
    }
    xhr.onload = () => {
      if (xhr.status === 401) {
        const next = encodeURIComponent(window.location.pathname + window.location.search);
        window.location.replace('/login?next=' + next);
        reject(new Error('登录已过期，请重新验证'));
        return;
      }
      let data = null;
      try { data = JSON.parse(xhr.responseText || '{}'); } catch (e) { /* ignore */ }
      if (xhr.status >= 200 && xhr.status < 300 && data) {
        resolve(data);
      } else {
        const detail = (data && (data.detail || data.message)) || xhr.statusText || ('HTTP ' + xhr.status);
        reject(new Error(detail));
      }
    };
    xhr.onerror = () => reject(new Error('网络连接失败，请检查服务是否运行'));
    xhr.ontimeout = () => reject(new Error(`请求超时（>${Math.round((timeoutMs || API_TIMEOUT_LONG) / 1000)}s），文件可能过大`));
    xhr.send(formData);
  });
}

async function uploadFiles(fileList) {
  const ALLOWED = /\.(sec|csv|parquet)$/i;
  const all = Array.from(fileList || []);
  if (!all.length) return;
  const valid = all.filter((f) => ALLOWED.test(f.name));
  const invalid = all.filter((f) => !ALLOWED.test(f.name));
  if (!valid.length) {
    toast('仅支持 .sec / .csv / .parquet 文件（拖入的是 ' + invalid[0].name + '）', true);
    return;
  }
  if (invalid.length) {
    toast('已跳过非 .sec / .csv / .parquet 文件：' + invalid.map((f) => f.name).join(', '), true);
  }

  const mp = currentMappingName();
  const loadedIds = [];
  try {
    for (let i = 0; i < valid.length; i++) {
      const f = valid[i];
      const prog = valid.length > 1 ? `(${i + 1}/${valid.length}) ` : '';
      const totalMB = f.size ? (f.size / 1048576).toFixed(1) : '';
      showOverlay(`正在上传 ${prog}${f.name} 0%${totalMB ? ` (0.0 / ${totalMB} MB)` : ''} …`, 0);
      const fd = new FormData();
      fd.append('file', f);
      if (mp) fd.append('mapping', mp);
      try {
        const ov = await uploadFormWithProgress(
          '/api/upload',
          fd,
          API_TIMEOUT_LONG,
          (loaded, total) => {
            const pct = Math.min(99, Math.round((loaded / total) * 100));
            const lMB = (loaded / 1048576).toFixed(1);
            const tMB = (total / 1048576).toFixed(1);
            showOverlay(`正在上传 ${prog}${f.name} ${pct}% (${lMB} / ${tMB} MB) …`, pct);
          },
          () => {
            showOverlay(`上传完成，正在解码与诊断 ${prog}${f.name} …`, 100);
          }
        );
        const isLast = i === valid.length - 1;
        showOverlay(`正在加载信号与事件 ${prog}${f.name} …`, 100);
        const rec = await afterLoad(ov, { activate: isLast });
        if (rec) loadedIds.push(rec.id);
      } catch (err) {
        toast(`解析失败（${f.name}）：${err.message}`, true);
      }
    }
    if (loadedIds.length) {
      const lastId = loadedIds[loadedIds.length - 1];
      if (S.activeFileId !== lastId) {
        switchToFile(lastId);
      }
      if (loadedIds.length > 1) {
        toast(`已加载 ${loadedIds.length} 个文件，可在上方标签栏切换`);
      }
    }
  } finally {
    hideOverlay();
  }
}

async function uploadAndLoad(f) {
  return uploadFiles(f ? [f] : []);
}

elFile.addEventListener('change', async (e) => {
  const files = e.target.files;
  if (!files || !files.length) return;
  try {
    await uploadFiles(files);
  } finally {
    elFile.value = '';
  }
});

// ---------- 拖放打开文件 ----------
(function setupDragDrop() {
  const ALLOWED = /\.(sec|csv|parquet)$/i;
  let depth = 0;            // dragenter/dragleave 会因子元素反复触发，用计数抵消
  let dragging = false;

  const hasFiles = (e) => {
    const dt = e.dataTransfer;
    if (!dt) return false;
    if (dt.types && Array.prototype.indexOf.call(dt.types, 'Files') !== -1) return true;
    // 某些浏览器拖入文件时 types 只含 "Files"，此处兜底
    return !!(dt.items && Array.prototype.some.call(
      dt.items, (it) => it.kind === 'file'));
  };

  function showDropZone(on) {
    if (on === dragging) return;
    dragging = on;
    document.body.classList.toggle('dragging-file', on);
  }

  window.addEventListener('dragenter', (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth += 1;
    showDropZone(true);
  });

  window.addEventListener('dragover', (e) => {
    if (!hasFiles(e)) return;
    // 必须阻止默认行为，否则浏览器会直接打开文件而不会触发 drop
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  });

  window.addEventListener('dragleave', (e) => {
    if (!hasFiles(e)) return;
    depth = Math.max(0, depth - 1);
    if (depth === 0) showDropZone(false);
  });

  window.addEventListener('drop', async (e) => {
    if (!hasFiles(e)) return;
    // 阻止浏览器默认的"打开文件"行为
    e.preventDefault();
    depth = 0;
    showDropZone(false);

    const files = Array.from(e.dataTransfer.files || []);
    if (!files.length) return;
    await uploadFiles(files);
  });
})();

$('btnExport').addEventListener('click', (e) => {
  if (!S.sessionId) return;
  const menu = $('exportMenu');
  if (!menu) {
    window.location.href = '/api/export/' + S.sessionId;
    return;
  }
  e.stopPropagation();
  const show = !!menu.hidden;
  if (typeof closeAllPopovers === 'function') closeAllPopovers(show ? 'exportMenu' : null);
  menu.hidden = !show;
});

// ============================================================
// 加载完成后的初始化
// ============================================================
function makePage(curves) {
  const c = curves ? curves.slice() : [];
  return { curves: c, subplots: [{ curves: c }], activeSub: 0, focusSub: null };
}

function getSubplots(page) {
  if (!page) return [];
  if (Array.isArray(page.subplots) && page.subplots.length) return page.subplots;
  return [{ curves: page.curves || [] }];
}

function getPageAllCurves(page) {
  const out = [];
  getSubplots(page).forEach((sp) => {
    (sp.curves || []).forEach((c) => out.push(c));
  });
  return out;
}

function getActiveSubplot(page) {
  if (!page) return null;
  if (!Array.isArray(page.subplots) || !page.subplots.length) {
    page.subplots = [{ curves: page.curves || [] }];
    page.activeSub = 0;
  }
  const idx = Math.min(Math.max(page.activeSub || 0, 0), page.subplots.length - 1);
  page.activeSub = idx;
  return page.subplots[idx];
}

async function afterLoad(ov, opts) {
  const o = opts || {};
  const activate = o.activate !== false;
  const replaceId = o.replaceFileId || null;

  // 并行拉取信号树与事件
  const [tree, ev] = await Promise.all([
    api('/api/signals/' + ov.sessionId),
    api('/api/events/' + ov.sessionId),
  ]);

  let rec = replaceId ? S.files.find((f) => f.id === replaceId) : null;
  const isNew = !rec;
  if (isNew) {
    if (activate && S.activeFileId) {
      saveActiveFileState();
    }
    rec = {
      id: 'file_' + (++S._fileSeq),
      sessionId: ov.sessionId,
      fileName: ov.fileName,
      overview: ov,
      signalTree: tree,
      events: ev.events || [],
      modeSegments: ev.modeSegments || {},
      evTimeBounds: (typeof ev.tMin === 'number' && typeof ev.tMax === 'number') ? { min: ev.tMin, max: ev.tMax } : null,
      evTlRange: null,
      checks: ev.checks || [],
      checkSummary: ev.checkSummary || [],
      commQuality: ev.commQuality || null,
      pages: [makePage()],
      curPage: 0,
      savedXRange: null,
      savedYRanges: null,
      sharedXRange: null,
      history: [],
      histIdx: -1,
      abMode: false,
      cursorA: null,
      cursorB: null,
      eventMarker: null,
      mappingConfig: ov.mappingConfig || S.mappingConfig || '',
      faultVendor: '',
      faultVendors: { 1: '', 2: '', 3: '' },
      filterText: '',
      filterCat: 'all',
      evFilterKind: 'all',
      evFilterAxis: 'all',
      evFilterText: '',
      evFilterExclude: '润滑',
      treeScrollTop: 0,
      activeTab: 'events',
      lastSeries: null,
      expired: false,
      lastActiveAt: Date.now(),
    };
    S.files.push(rec);
  } else {
    rec.sessionId = ov.sessionId;
    rec.fileName = ov.fileName;
    rec.overview = ov;
    rec.signalTree = tree;
    rec.events = ev.events || [];
    rec.modeSegments = ev.modeSegments || {};
    rec.evTimeBounds = (typeof ev.tMin === 'number' && typeof ev.tMax === 'number') ? { min: ev.tMin, max: ev.tMax } : null;
    rec.evTlRange = null;
    rec.checks = ev.checks || [];
    rec.checkSummary = ev.checkSummary || [];
    rec.commQuality = ev.commQuality || null;
    rec.mappingConfig = ov.mappingConfig || rec.mappingConfig;
    rec.lastSeries = null;
    rec.expired = false;
    if (!o.preservePages) {
      rec.pages = [makePage()];
      rec.curPage = 0;
      rec.savedXRange = null;
      rec.savedYRanges = null;
      rec.sharedXRange = null;
      rec.eventMarker = null;
    }
    rec.lastActiveAt = Date.now();
  }

  if (activate || rec.id === S.activeFileId) {
    applyFileStateToS(rec);
    syncControlsForFile(rec);
    renderActiveWorkspaceViews(rec);
    const page = S.pages[S.curPage];
    if (o.preservePages && page && getPageAllCurves(page).length) {
      redraw(rec.savedXRange || null);
    } else {
      clearPlot();
    }
    toast(`已加载 ${ov.fileName} · ${ov.meta.nChannels} 通道 · ${ov.pitchSignalCount} 变桨信号`);
  } else {
    renderFileTabs();
  }
  return rec;
}

function updateStatus() {
  document.title = 'SPOT — SEW Pitch-buffer Observation Tool';
}

// ---------- 深色 / 浅色主题切换（与 Antigravity 一致并持久化） ----------
const THEME_STORAGE_KEY = 'pitch_theme_v1';

function getStoredTheme() {
  try {
    if (typeof localStorage !== 'undefined') {
      const t = localStorage.getItem(THEME_STORAGE_KEY);
      if (t === 'light' || t === 'dark') return t;
    }
  } catch (e) {}
  return 'light';
}

function applyTheme(theme, skipPlot) {
  const t = theme === 'light' ? 'light' : 'dark';
  S.theme = t;
  if (typeof document !== 'undefined') {
    const rootEl = document.documentElement;
    if (rootEl && rootEl.dataset) rootEl.dataset.theme = t;
    const mc = document.querySelector && document.querySelector('meta[name="color-scheme"]');
    if (mc) mc.content = t;
    if (document.body && document.body.classList) {
      document.body.classList.toggle('theme-light', t === 'light');
    }
  }
  const btnDark = $('btnThemeDark');
  const btnLight = $('btnThemeLight');
  if (btnDark && btnDark.classList) btnDark.classList.toggle('active', t === 'dark');
  if (btnLight && btnLight.classList) btnLight.classList.toggle('active', t === 'light');
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(THEME_STORAGE_KEY, t);
    }
  } catch (e) {}
  if (!skipPlot && S.plotEl && S.lastSeries && S.pages[S.curPage]
      && typeof drawPlot === 'function') {
    drawPlot(S.lastSeries, S.pages[S.curPage], currentXRange(), undefined, true);
  }
  if (!skipPlot && typeof renderEventTimeline === 'function') renderEventTimeline();
}
if (typeof window !== 'undefined') {
  window.S = S;
  window.applyTheme = applyTheme;
  window.getStoredTheme = getStoredTheme;
}

(function bindThemeSwitch() {
  applyTheme(getStoredTheme(), true);
  const btnDark = $('btnThemeDark');
  const btnLight = $('btnThemeLight');
  if (btnDark) btnDark.addEventListener('click', () => applyTheme('dark'));
  if (btnLight) btnLight.addEventListener('click', () => applyTheme('light'));
  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('storage', (ev) => {
      if (ev.key === THEME_STORAGE_KEY && (ev.newValue === 'light' || ev.newValue === 'dark') && ev.newValue !== S.theme) {
        applyTheme(ev.newValue);
      }
    });
  }
})();

