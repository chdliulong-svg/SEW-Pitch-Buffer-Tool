'use strict';

// ============================================================
// Tab 切换 / 上方面板折叠
// ============================================================
const elTabBody = $('tabBody');
const elBtnTabToggle = $('btnTabToggle');

/** 上方信息面板当前是否展开 */
function isTabBodyOpen() {
  return elTabBody && !elTabBody.hidden;
}

/**
 * 展开或收起上方信息面板。
 * 默认收起，把空间让给绘图区。
 */
function setTabBodyOpen(open) {
  if (!elTabBody) return;
  elTabBody.hidden = !open;
  const topSp = $('topSplitter');
  if (topSp) topSp.hidden = !open;
  document.body.classList.toggle('tab-open', !!open);
  if (elBtnTabToggle) {
    elBtnTabToggle.textContent = open ? '▾' : '▸';
    elBtnTabToggle.classList.toggle('open', !!open);
  }
  // 面板高度变化后需要重算图表尺寸
  if (open && S.activeTab === 'events' && typeof renderEventTimeline === 'function') {
    requestAnimationFrame(() => renderEventTimeline());
  } else if (!open && typeof hideEventClusterPop === 'function') {
    hideEventClusterPop(true);
  }
  schedulePlotResize();
}

// 上方信息面板与绘图区之间：上下拖拽分隔条
(() => {
  const sp = $('topSplitter');
  if (!sp || !elTabBody) return;
  const KEY = 'pitch_top_h_v1';
  const applyHeight = (px) => {
    const maxH = Math.max(180, Math.round(window.innerHeight * 0.72));
    const h = Math.max(100, Math.min(maxH, Math.round(px)));
    elTabBody.style.height = h + 'px';
    elTabBody.style.maxHeight = 'none';
    elTabBody.style.flex = '0 0 auto';
    return h;
  };
  try {
    const saved = parseInt(localStorage.getItem(KEY) || '', 10);
    if (saved >= 100) applyHeight(saved);
  } catch (e) { /* ignore */ }

  let dragStartY = 0;
  let dragStartH = 0;
  let dragging = false;

  sp.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    dragging = true;
    dragStartY = e.clientY;
    dragStartH = elTabBody.getBoundingClientRect().height;
    sp.classList.add('dragging');
    if (sp.setPointerCapture) sp.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  sp.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    applyHeight(dragStartH + (e.clientY - dragStartY));
    schedulePlotResize();
  });
  const endDrag = () => {
    if (!dragging) return;
    dragging = false;
    sp.classList.remove('dragging');
    try {
      const curH = Math.round(elTabBody.getBoundingClientRect().height);
      if (curH >= 100) localStorage.setItem(KEY, String(curH));
    } catch (e) { /* ignore */ }
    if (S.activeTab === 'events' && typeof renderEventTimeline === 'function') {
      renderEventTimeline();
    }
    schedulePlotResize();
  };
  sp.addEventListener('pointerup', endDrag);
  sp.addEventListener('pointercancel', endDrag);
  sp.addEventListener('dblclick', () => setTabBodyOpen(false));
})();

/** 容器尺寸变化后让 Plotly 重排（responsive:true 已自动处理，这里兜底） */
let _resizeTimer = null;
function schedulePlotResize() {
  clearTimeout(_resizeTimer);
  _resizeTimer = setTimeout(() => {
    if (S.plotEl) {
      try {
        Plotly.Plots.resize(S.plotEl);
        if (S._multiYMax >= 3 && S.plotEl.layout && $('plotHost')) {
          const g = computeMultiYGeometry($('plotHost').clientWidth, S._multiYMax);
          const curDom = (S.plotEl.layout.xaxis && S.plotEl.layout.xaxis.domain) || [0, 1];
          if (Math.abs(curDom[0] - g.xDom[0]) > 0.004 || Math.abs(curDom[1] - g.xDom[1]) > 0.004) {
            const upd = {};
            Object.keys(S.plotEl.layout).forEach((k) => {
              if (/^xaxis\d*$/.test(k)) upd[k + '.domain'] = g.xDom;
              if (/^legend\d*$/.test(k) && S.plotEl.layout[k] && S.plotEl.layout[k].xanchor === 'right') {
                upd[k + '.x'] = g.xDom[1] - 0.005;
              }
            });
            if (S._subTitleAnnIdx) {
              Object.keys(S._subTitleAnnIdx).forEach((subK) => {
                upd[`annotations[${S._subTitleAnnIdx[subK]}].x`] = g.xDom[0] + 0.005;
              });
            }
            S._histLock = true;
            try { Plotly.relayout(S.plotEl, upd); } finally {
              setTimeout(() => { S._histLock = false; }, 0);
            }
          }
        }
      } catch (e) { /* ignore */ }
      syncABOverlayPositions();
    }
  }, 80);
}
window.addEventListener('resize', () => schedulePlotResize());
  if (typeof ResizeObserver !== 'undefined' && $('plotHost')) {
  new ResizeObserver(() => schedulePlotResize()).observe($('plotHost'));
}
if (typeof ResizeObserver !== 'undefined' && $('evTlCanvas')) {
  new ResizeObserver(() => {
    if (isTabBodyOpen() && S.activeTab === 'events' && typeof renderEventTimeline === 'function') {
      renderEventTimeline();
    }
  }).observe($('evTlCanvas'));
}
window.addEventListener('resize', () => {
  if (isTabBodyOpen() && S.activeTab === 'events' && typeof renderEventTimeline === 'function') {
    renderEventTimeline();
  }
});

if (elBtnTabToggle) {
  elBtnTabToggle.addEventListener('click', () => {
    setTabBodyOpen(!isTabBodyOpen());
  });
}

function activateInfoTab(name, openBody, targetBtn) {
  const btn = targetBtn || document.querySelector(`.tab[data-tab="${name}"]`);
  const pane = $('pane-' + name);
  if (!btn || !pane) return;
  document.querySelectorAll('.tab').forEach((b) => b.classList.remove('active'));
  document.querySelectorAll('.tab-pane').forEach((p) => p.classList.remove('active'));
  btn.classList.add('active');
  pane.classList.add('active');
  S.activeTab = name;
  if (openBody) setTabBodyOpen(true);
  if (name === 'events' && isTabBodyOpen() && typeof renderEventTimeline === 'function') {
    requestAnimationFrame(() => renderEventTimeline());
  }
}

document.querySelectorAll('.tab').forEach((btn) => {
  btn.addEventListener('click', () => {
    const wasActive = btn.classList.contains('active');
    if (wasActive && isTabBodyOpen()) {
      setTabBodyOpen(false);
      return;
    }
    activateInfoTab(btn.dataset.tab, true, btn);
  });
});

function ensureStatsTabLast() {
  const bar = document.querySelector('.tab-bar');
  const statsBtn = bar && bar.querySelector('.tab[data-tab="stats"]');
  const spacer = bar && bar.querySelector('.tab-spacer');
  if (bar && statsBtn && spacer) bar.insertBefore(statsBtn, spacer);
  const body = $('tabBody');
  const statsPane = $('pane-stats');
  if (body && statsPane) body.appendChild(statsPane);
}
ensureStatsTabLast();

// ============================================================
// 左侧信号树：拖拽调整宽度 + 一键关闭 / 展开
// ============================================================
(() => {
  const layout = $('mainLayout');
  const left = $('leftPanel');
  const splitter = $('leftSplitter');
  const btn = $('btnToggleLeft');
  if (!layout || !left || !splitter || !btn) return;

  let savedWidth = 340;

  function isCollapsed() {
    return layout.classList.contains('left-collapsed');
  }

  function setCollapsed(collapsed, nextWidth) {
    if (collapsed) {
      const curW = left.getBoundingClientRect().width;
      if (curW >= 200) savedWidth = Math.round(curW);
      layout.classList.add('left-collapsed');
      btn.textContent = '›';
      btn.title = '展开左侧信号树';
    } else {
      layout.classList.remove('left-collapsed');
      const w = Math.max(200, Math.min(680, Math.round(nextWidth || savedWidth || 340)));
      savedWidth = w;
      left.style.width = w + 'px';
      btn.textContent = '‹';
      btn.title = '关闭左侧信号树';
    }
    schedulePlotResize();
  }

  btn.addEventListener('mousedown', (e) => {
    e.stopPropagation();
  });
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    setCollapsed(!isCollapsed());
  });

  splitter.addEventListener('mousedown', (e) => {
    if (e.button !== 0 || e.target === btn || btn.contains(e.target)) return;
    e.preventDefault();
    const startX = e.clientX;
    const startW = isCollapsed() ? 0 : left.getBoundingClientRect().width;
    splitter.classList.add('dragging');
    const prevCursor = document.body.style.cursor;
    const prevSel = document.body.style.userSelect;
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';

    function onMove(ev) {
      const raw = startW + (ev.clientX - startX);
      if (raw < 90) {
        setCollapsed(true);
      } else {
        setCollapsed(false, raw);
      }
    }

    function onUp() {
      document.removeEventListener('mousemove', onMove);
      document.removeEventListener('mouseup', onUp);
      window.removeEventListener('blur', onUp);
      splitter.classList.remove('dragging');
      document.body.style.cursor = prevCursor;
      document.body.style.userSelect = prevSel;
      schedulePlotResize();
    }

    document.addEventListener('mousemove', onMove);
    document.addEventListener('mouseup', onUp);
    window.addEventListener('blur', onUp);
  });
})();

// 退出登录
if ($('btnLogout')) {
  $('btnLogout').addEventListener('click', async () => {
    try {
      await fetch('/api/logout', { method: 'POST' });
    } catch (e) {}
    window.location.href = '/login';
  });
}

// ============================================================
// 绘图快捷键（未在输入框中时生效）
// ============================================================
document.addEventListener('keydown', (e) => {
  const k = e.key ? e.key.toLowerCase() : '';
  if ((e.ctrlKey || e.metaKey) && !e.altKey && k === 'k') {
    if (typeof openCommandPalette === 'function') {
      e.preventDefault();
      openCommandPalette();
      return;
    }
  }
  const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  if (e.ctrlKey || e.metaKey) return;
  if (e.altKey) {
    if (e.key === 'ArrowLeft') { e.preventDefault(); gotoHistory(S.histIdx - 1); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); gotoHistory(S.histIdx + 1); }
    else if (k === 'p' && typeof jumpRelativeEvent === 'function') { e.preventDefault(); jumpRelativeEvent(-1); }
    else if (k === 'n' && typeof jumpRelativeEvent === 'function') { e.preventDefault(); jumpRelativeEvent(1); }
    return;
  }
  if (e.key === 'Escape') {
    const pg = S.pages[S.curPage];
    if (pg && pg.focusSub !== null && pg.focusSub !== undefined) {
      exitSubplotFocus();
      return;
    }
  }
  if (e.key === 'Shift' && S.dragMode === 'pan' && S.plotEl && !S._shiftZoomActive) {
    S._shiftZoomActive = true;
    try { Plotly.relayout(S.plotEl, { dragmode: 'zoom' }); } catch (err) {}
    return;
  }
  if (e.key === 'ArrowLeft') { e.preventDefault(); panStep(-0.25); }
  else if (e.key === 'ArrowRight') { e.preventDefault(); panStep(0.25); }
  else if (e.key === '/') {
    e.preventDefault();
    const flt = $('filter');
    if (flt) { flt.focus(); if (typeof flt.select === 'function') flt.select(); }
  }
  else if (e.key === '?' && typeof toggleShortcutModal === 'function') { e.preventDefault(); toggleShortcutModal(); }
  else if (e.key === '[' && typeof cycleOpenFile === 'function') { e.preventDefault(); cycleOpenFile(-1); }
  else if (e.key === ']' && typeof cycleOpenFile === 'function') { e.preventDefault(); cycleOpenFile(1); }
  else if (k === 'a' && typeof setABCursor === 'function' && typeof S._lastHoverT === 'number') { setABCursor('A', S._lastHoverT); }
  else if (k === 'b' && typeof setABCursor === 'function' && typeof S._lastHoverT === 'number') { setABCursor('B', S._lastHoverT); }
  else if (['1', '2', '3', '4', '5'].includes(e.key) && typeof activateInfoTab === 'function') {
    const tabs = ['events', 'compare', 'comm', 'faults', 'stats'];
    activateInfoTab(tabs[parseInt(e.key, 10) - 1], true);
  }
  else if (k === 'z') setDragMode('zoom');
  else if (k === 'p') setDragMode('pan');
  else if (k === 'm') toggleABMode();
  else if (k === 't') zoomToTrigger(getTrigHalfWin());
  else if (k === 'r' || e.key === 'Home') fitView();
  else if (e.key === '+' || e.key === '=') zoomStep(0.5);
  else if (e.key === '-') zoomStep(2.0);
});

function _endShiftZoom() {
  if (S._shiftZoomActive) {
    S._shiftZoomActive = false;
    if (S.plotEl && S.dragMode === 'pan') {
      try { Plotly.relayout(S.plotEl, { dragmode: 'pan' }); } catch (err) {}
    }
  }
}
document.addEventListener('keyup', (e) => {
  if (e.key === 'Shift') _endShiftZoom();
});
window.addEventListener('blur', _endShiftZoom);

// ============================================================
// 初始化
// ============================================================
(async function init() {
  try {
    const h = await apiWithTimeout('/api/health', {}, 10000);
    if (h && h.version && $('appVersion')) {
      $('appVersion').textContent = h.version;
    }
    if ($('appCommit')) {
      // 提交号由服务端渲染进 HTML；这里再兜一次，取不到就留空（CSS :empty 隐藏）
      $('appCommit').textContent = (h && h.commit) || '';
      if (h && h.commit) $('appCommit').title = 'Git 提交 ' + h.commit;
    }
    if (h && h.desktop) {
      if (document.body && document.body.classList) document.body.classList.add('desktop-shell');
      const btnOut = $('btnLogout');
      if (btnOut) { btnOut.hidden = true; btnOut.style.display = 'none'; }
    }
    try {
      const mpResp = await apiWithTimeout('/api/mappings', {}, 10000);
      const selMap = $('selMapping');
      if (selMap && mpResp && Array.isArray(mpResp.mappings)) {
        selMap.replaceChildren();
        mpResp.mappings.forEach((m) => {
          const opt = document.createElement('option');
          opt.value = m;
          opt.textContent = '配置: ' + m;
          selMap.appendChild(opt);
        });
        const defMap = mpResp.default || mpResp.mappings[0] || '';
        if (defMap) selMap.value = defMap;
        S.mappingConfig = selMap.value;
        selMap.addEventListener('change', async () => {
          const nextMap = selMap.value;
          S.mappingConfig = nextMap;
          if (!S.sessionId) { toast('已选择配置 ' + nextMap); return; }
          const targetFileId = S.activeFileId;
          const reqSid = S.sessionId;
          showOverlay('正在按配置 ' + nextMap + ' 重新解析…');
          try {
            const ov = await apiWithTimeout('/api/reload/' + reqSid, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ mapping: nextMap, vendor: S.faultVendors }),
            }, API_TIMEOUT_LONG);
            await afterLoad(ov, { replaceFileId: targetFileId, preservePages: true, activate: targetFileId === S.activeFileId });
          } catch (err) {
            toast('切换配置失败：' + err.message, true);
          } finally {
            hideOverlay();
          }
        });
        const selVendor = $('selFaultVendor');
        if (selVendor) {
          refreshVendorOptions();
          selVendor.addEventListener('change', () => {
            const v = selVendor.value || '';
            S.faultVendor = v;
            S.faultVendors = { 1: v, 2: v, 3: v };
            const vLabel = selVendor.options[selVendor.selectedIndex]?.text || '自动识别';
            reloadWithVendor(S.faultVendors, vLabel);
          });
        }
        window.addEventListener('focus', async () => {
          try {
            const cur = selMap.value;
            const m2 = await apiWithTimeout('/api/mappings', {}, 5000);
            if (!m2 || !Array.isArray(m2.mappings)) return;
            selMap.replaceChildren();
            m2.mappings.forEach((m) => {
              const opt = document.createElement('option');
              opt.value = m;
              opt.textContent = '配置: ' + m;
              selMap.appendChild(opt);
            });
            if (m2.mappings.includes(cur)) selMap.value = cur;
            else if (m2.default) selMap.value = m2.default;
          } catch (e) {}
          refreshVendorOptions();
        });
      }
    } catch (e) {}
    if (typeof setEventViewMode === 'function') {
      setEventViewMode(S.evViewMode || 'table', true);
    }
    toast('就绪 · 请打开或拖入 .sec / .csv 文件开始分析');
  } catch (e) {
    toast('后端连接失败：' + e.message, true);
  }
})();

// ============================================================
// 与 /config 联动：配置保存后自动重解析已加载的文件
// ============================================================
const CFG_SYNC_CHANNEL = 'spot-config';
const CFG_SYNC_KEY = 'spot_cfg_saved_v1';

/* 判断某个文件是否受本次配置变更影响
   msg.mapping / msg.vendor / msg.bit 任一有值即按它过滤，全为空表示全部重解析 */
function fileHitByChange(f, msg) {
  const mapping = msg.mapping || '';
  const vendor = msg.vendor || '';
  if (!mapping && !vendor) return true;
  if (mapping) {
    const own = f.mappingConfig || (f.overview && f.overview.mappingConfig) || '';
    if (own !== mapping) return false;
  }
  if (vendor) {
    const vs = f.faultVendors || {};
    const used = [1, 2, 3].some((ax) => (vs[ax] || '') === vendor);
    if (!used) return false;
  }
  return true;
}

/* 同一次保存可能经 BroadcastChannel 与 storage 两条链路各到一次，
   用「载荷签名 + 时间窗」去重，避免重复重解析。 */
let _lastReparseSig = '';
let _lastReparseAt = 0;
let _reparseBusy = false;

function acceptReparseMsg(d) {
  const sig = [d.mapping || '', d.vendor || '', d.bit || ''].join('|');
  const at = Number(d.at) || 0;
  const now = Date.now();
  if (_reparseBusy) return false;                        // 上一轮还没跑完
  if (sig === _lastReparseSig && Math.abs(at - _lastReparseAt) < 3000) return false;
  _lastReparseSig = sig;
  _lastReparseAt = at || now;
  return true;
}

async function reparseLoadedFiles(msg) {
  const m = (typeof msg === 'string') ? { mapping: msg } : (msg || {});
  if (typeof S === 'undefined' || !Array.isArray(S.files) || !S.files.length) return;
  const targets = S.files.filter((f) => f && f.sessionId && fileHitByChange(f, m));
  if (!targets.length) return;

  _reparseBusy = true;
  showOverlay('配置已更新，正在重新解析 ' + targets.length + ' 个文件…');
  let done = 0;
  try {
    for (const f of targets) {
      const ov = await apiWithTimeout('/api/reload/' + f.sessionId, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mapping: f.mappingConfig || m.mapping || S.mappingConfig || null,
          vendor: f.faultVendors || S.faultVendors,
        }),
      }, API_TIMEOUT_LONG);
      // 保留已打开的图表页，不抢当前激活文件
      await afterLoad(ov, { replaceFileId: f.id, preservePages: true, activate: false });
      done += 1;
    }
    if (done) toast('配置已应用，已重新解析 ' + done + ' 个文件');
  } catch (e) {
    toast('按新配置重新解析失败：' + e.message, true);
  } finally {
    _reparseBusy = false;
    hideOverlay();
  }
}

function onConfigSyncMsg(d) {
  if (!d || d.type !== 'reparse') return;
  if (!acceptReparseMsg(d)) return;
  reparseLoadedFiles(d);
}

(function setupConfigSync() {
  try {
    if (typeof BroadcastChannel !== 'undefined') {
      const ch = new BroadcastChannel(CFG_SYNC_CHANNEL);
      ch.addEventListener('message', (ev) => onConfigSyncMsg(ev.data || {}));
    }
  } catch (e) {}
  // 兜底：BroadcastChannel 不可用时靠 storage 事件（同源跨标签页）
  window.addEventListener('storage', (ev) => {
    if (ev.key !== CFG_SYNC_KEY || !ev.newValue) return;
    try {
      onConfigSyncMsg(JSON.parse(ev.newValue));
    } catch (e) {}
  });
})();

// ============================================================
// 在线 Buffer 获取（D2X 索引查询 + FTP 自动下载打开）
// ============================================================
(function setupOnlineBufferModal() {
  const modal = $('onlineBufferModal');
  const btnOpen = $('btnOnlineBuffer');
  const btnEmptyOpen = $('btnEmptyOnline');
  const btnFullscreen = $('btnOnlineFullscreen');
  const btnClose = $('btnCloseOnlineBuf');
  const form = $('onlineBufForm');
  const selPlat = $('olPlatform');
  const inpStart = $('olStartDate');
  const inpEnd = $('olEndDate');
  const quickDates = $('olQuickDates');
  const selFaultMode = $('olFaultMode');
  const inpFault = $('olFaultKw');
  const inpExclude = $('olExcludeKw');
  const btnQuery = $('btnOlQuery');
  const statusEl = $('olStatusBar');
  const tableEl = $('olTable');
  const colGroup = $('olColGroup');
  const tbody = tableEl ? tableEl.querySelector('tbody') : null;
  const colTime = $('olColTime');
  const colPlat = $('olColPlat');
  const colFault = $('olColFault');
  const colFaultTxt = $('olColFaultTxt');
  const colFarm = $('olColFarm');
  const colFarmTxt = $('olColFarmTxt');
  const colTurbine = $('olColTurbine');
  const colFilename = $('olColFilename');
  const btnResetCols = $('btnOlResetFilters');
  const btnClearCache = $('btnOlClearCache');
  if (!modal || !form || !tbody) return;

  let allItems = [];
  let platformsLoaded = false;
  let hasQueried = false;
  let isFullscreen = false;
  let sortKey = 'occurTime';
  let sortAsc = false;
  let suppressSortUntil = 0;

  const COL_WIDTH_STORAGE_KEY = 'spot_ol_col_widths_v1';
  const DEFAULT_COL_WIDTHS = [132, 84, 260, 348, 82, 270, 86];

  function applyColWidthRatios(widths) {
    if (!colGroup || !tableEl || !Array.isArray(widths) || !widths.length) return;
    const cols = Array.from(colGroup.children);
    const total = widths.reduce((a, b) => a + Math.max(1, Number(b) || 0), 0) || 1;
    cols.forEach((c, idx) => {
      const pct = (Math.max(1, Number(widths[idx]) || DEFAULT_COL_WIDTHS[idx] || 100) / total) * 100;
      c.style.width = `${pct.toFixed(4)}%`;
    });
    tableEl.style.minWidth = '0';
    tableEl.style.width = '100%';
  }

  function loadSavedColWidths() {
    if (!colGroup || !tableEl) return;
    try {
      const raw = localStorage.getItem(COL_WIDTH_STORAGE_KEY);
      if (!raw) return;
      const arr = JSON.parse(raw);
      const cols = Array.from(colGroup.children);
      if (!Array.isArray(arr) || arr.length !== cols.length) return;
      const cleaned = arr.map((w, idx) => Math.max(56, Number(w) || DEFAULT_COL_WIDTHS[idx] || 100));
      applyColWidthRatios(cleaned);
    } catch (e) { /* 忽略无效持久化列宽 */ }
  }

  function saveColWidths(widths) {
    try {
      localStorage.setItem(COL_WIDTH_STORAGE_KEY, JSON.stringify(widths));
    } catch (e) { /* 忽略存储异常 */ }
  }

  function resetColWidths() {
    if (!colGroup || !tableEl) return;
    const cols = Array.from(colGroup.children);
    DEFAULT_COL_WIDTHS.forEach((w, idx) => {
      if (cols[idx]) cols[idx].style.width = `${w}px`;
    });
    tableEl.style.minWidth = '';
    tableEl.style.width = '100%';
    try { localStorage.removeItem(COL_WIDTH_STORAGE_KEY); } catch (e) { /* noop */ }
  }

  function setupColumnResizers() {
    if (!tableEl || !colGroup) return;
    loadSavedColWidths();
    const cols = Array.from(colGroup.children);
    const ths = Array.from(tableEl.querySelectorAll('thead tr.ol-hdr-titles th'));
    const minWidthFor = (idx) => (idx === 1 ? 64 : (idx === ths.length - 1 ? 68 : 80));

    ths.forEach((th, colIdx) => {
      if (colIdx >= ths.length - 1 || !cols[colIdx]) return;
      const resizer = document.createElement('span');
      resizer.className = 'ol-col-resizer';
      resizer.title = '左右拖动调整列宽（自动保持占满总宽），双击恢复默认列宽';
      resizer.addEventListener('click', (ev) => ev.stopPropagation());
      resizer.addEventListener('dblclick', (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        resetColWidths();
      });
      resizer.addEventListener('pointerdown', (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        const startX = ev.clientX;
        const snapWidths = ths.map((h, j) => Math.max(minWidthFor(j), h.getBoundingClientRect().width || DEFAULT_COL_WIDTHS[j] || 100));
        const rightIdx = colIdx + 1;
        const startLeft = snapWidths[colIdx];
        const startRight = snapWidths[rightIdx];
        const pairTotal = startLeft + startRight;
        const minLeft = minWidthFor(colIdx);
        const minRight = minWidthFor(rightIdx);

        applyColWidthRatios(snapWidths);
        let moved = false;
        resizer.classList.add('dragging');
        document.body.style.cursor = 'col-resize';

        const onMove = (me) => {
          const dx = me.clientX - startX;
          if (Math.abs(dx) > 2) moved = true;
          const clampedLeft = Math.max(minLeft, Math.min(pairTotal - minRight, startLeft + dx));
          snapWidths[colIdx] = clampedLeft;
          snapWidths[rightIdx] = pairTotal - clampedLeft;
          applyColWidthRatios(snapWidths);
        };
        const onUp = () => {
          window.removeEventListener('pointermove', onMove);
          window.removeEventListener('pointerup', onUp);
          window.removeEventListener('pointercancel', onUp);
          resizer.classList.remove('dragging');
          document.body.style.cursor = '';
          if (moved) {
            suppressSortUntil = Date.now() + 200;
            saveColWidths(snapWidths.map((w) => Math.round(w)));
          }
        };
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', onUp);
        window.addEventListener('pointercancel', onUp);
      });
      th.appendChild(resizer);
    });
  }
  setupColumnResizers();

  function setFullscreen(on) {
    isFullscreen = !!on;
    modal.classList.toggle('is-fullscreen', isFullscreen);
    if (btnFullscreen) {
      btnFullscreen.setAttribute('aria-pressed', String(isFullscreen));
      btnFullscreen.textContent = isFullscreen ? '🗗 还原' : '⛶ 全屏';
      btnFullscreen.title = isFullscreen ? '退出全屏，恢复默认窗口大小' : '切换全屏显示';
    }
  }
  if (btnFullscreen) {
    btnFullscreen.addEventListener('click', () => setFullscreen(!isFullscreen));
  }

  const fmtDate = (d) => {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  };

  function applyQuickRange(days) {
    if (!inpStart || !inpEnd) return;
    const now = new Date();
    const past = new Date(now.getTime() - days * 86400 * 1000);
    inpEnd.value = fmtDate(now);
    inpStart.value = fmtDate(past);
    if (quickDates) {
      quickDates.querySelectorAll('.pill').forEach((b) => {
        b.classList.toggle('active', Number(b.dataset.days) === days);
      });
    }
  }

  function applyNamedRange(kind) {
    if (!inpStart || !inpEnd) return;
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    let start;
    let end;
    if (kind === 'last_week') {
      // 周一为每周第一天：上周一 ~ 上周日
      const offsetToMon = (today.getDay() + 6) % 7;
      start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - offsetToMon - 7);
      end = new Date(start.getFullYear(), start.getMonth(), start.getDate() + 6);
    } else if (kind === 'last_month') {
      start = new Date(today.getFullYear(), today.getMonth() - 1, 1);
      end = new Date(today.getFullYear(), today.getMonth(), 0);
    } else {
      return;
    }
    inpStart.value = fmtDate(start);
    inpEnd.value = fmtDate(end);
    if (quickDates) {
      quickDates.querySelectorAll('.pill').forEach((b) => {
        b.classList.toggle('active', b.dataset.range === kind);
      });
    }
  }

  if (inpStart && inpEnd && !inpStart.value && !inpEnd.value) {
    applyQuickRange(30);
  }
  if (quickDates) {
    quickDates.addEventListener('click', (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest('.pill[data-days], .pill[data-range]') : null;
      if (!btn) return;
      if (btn.dataset.range) {
        applyNamedRange(btn.dataset.range);
        runQuery();
        return;
      }
      const days = parseInt(btn.dataset.days, 10);
      if (days > 0) {
        applyQuickRange(days);
        runQuery();
      }
    });
  }

  function setStatus(msg, cls) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.className = 'ol-status' + (cls ? ' ' + cls : '');
  }

  function populatePlatforms(plats) {
    if (!selPlat || !Array.isArray(plats)) return;
    const prev = selPlat.value;
    const opts = [new Option('全部机型', '')];
    plats.forEach((p) => {
      if (p) opts.push(new Option(p, p));
    });
    selPlat.replaceChildren(...opts);
    if (prev && plats.includes(prev)) selPlat.value = prev;
  }

  async function ensurePlatforms() {
    if (platformsLoaded) return;
    platformsLoaded = true;
    try {
      const resp = await apiWithTimeout('/api/online/platforms', {}, 6000);
      if (resp && Array.isArray(resp.platforms)) {
        populatePlatforms(resp.platforms);
      }
    } catch (e) { /* 静默回退默认列表 */ }
  }

  function fmtCacheBytes(n) {
    const b = Number(n) || 0;
    if (b >= 1073741824) return (b / 1073741824).toFixed(2) + ' GB';
    if (b >= 1048576) return (b / 1048576).toFixed(1) + ' MB';
    if (b >= 1024) return (b / 1024).toFixed(1) + ' KB';
    return b + ' B';
  }

  async function refreshOnlineCacheBtn() {
    if (!btnClearCache) return;
    try {
      const st = await apiWithTimeout('/api/online/cache', {}, 6000);
      const cnt = Number(st && st.totalCount) || 0;
      const sz = Number(st && st.totalSize) || 0;
      const pol = (st && st.policy) || {};
      btnClearCache.textContent = cnt ? `🧹 清缓存 (${cnt} · ${fmtCacheBytes(sz)})` : '🧹 清缓存 (空)';
      btnClearCache.title = `手动清理在线 Buffer 缓存（自动清理策略：保留 ${pol.maxAgeHours || 72}h / 上限 ${pol.maxMb || 512}MB）`;
    } catch (e) { /* 静默忽略 */ }
  }

  if (btnClearCache) {
    btnClearCache.addEventListener('click', async () => {
      if (typeof confirm === 'function' && !confirm('确定清空在线 Buffer 本地缓存吗？（当前已打开的会话文件会自动保留）')) return;
      btnClearCache.disabled = true;
      try {
        const res = await apiWithTimeout('/api/online/cache/clear', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ mode: 'all' }),
        }, 15000);
        const skipped = Number(res.skippedProtected) || 0;
        const msg = `已清理 ${res.deletedCount || 0} 个在线 Buffer 缓存（释放 ${fmtCacheBytes(res.freedBytes || 0)}）`
          + (skipped ? `，保留 ${skipped} 个使用中文件` : '');
        setStatus(msg, 'ok');
        toast(msg);
        refreshOnlineCacheBtn();
      } catch (err) {
        toast('清理在线缓存失败：' + err.message, true);
      } finally {
        btnClearCache.disabled = false;
      }
    });
  }

  function showModal() {
    if (typeof closeAllPopovers === 'function') closeAllPopovers();
    ensurePlatforms();
    refreshOnlineCacheBtn();
    if (typeof modal.showModal === 'function') {
      if (!modal.open) modal.showModal();
    } else {
      modal.hidden = false;
    }
  }

  function closeModal() {
    if (typeof modal.close === 'function') {
      if (modal.open) modal.close();
    } else {
      modal.hidden = true;
    }
  }

  if (btnOpen) btnOpen.addEventListener('click', showModal);
  if (btnEmptyOpen) btnEmptyOpen.addEventListener('click', showModal);
  if (btnClose) btnClose.addEventListener('click', closeModal);
  if (typeof HTMLDialogElement !== 'undefined' && !('closedBy' in HTMLDialogElement.prototype)) {
    const outside = (e) => {
      const r = modal.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    modal.addEventListener('pointerdown', (e) => { pressedOutside = outside(e); });
    modal.addEventListener('pointerup', (e) => { if (pressedOutside && outside(e)) closeModal(); });
  }

  function getColFilters() {
    return {
      time: (colTime && colTime.value ? colTime.value : '').trim().toLowerCase(),
      plat: colPlat ? colPlat.value : '',
      fault: colFault ? colFault.value : '',
      faultTxt: (colFaultTxt && colFaultTxt.value ? colFaultTxt.value : '').trim().toLowerCase(),
      farm: colFarm ? colFarm.value : '',
      farmTxt: (colFarmTxt && colFarmTxt.value ? colFarmTxt.value : '').trim().toLowerCase(),
      turbine: (colTurbine && colTurbine.value ? colTurbine.value : '').trim().toLowerCase(),
      filename: (colFilename && colFilename.value ? colFilename.value : '').trim().toLowerCase(),
    };
  }

  function itemTimeText(it) {
    return it.occurTime || `批次 ${it.month}`;
  }
  function itemFaultText(it) {
    return it.faultName || it.timesFault || '';
  }
  function itemTurbineText(it) {
    if (it && it.turbineNo) return String(it.turbineNo);
    const raw = String((it && it.turbine) || '').trim();
    if (raw) {
      const m = raw.match(/^F\d+[-_]?([A-Za-z]+\d+[A-Za-z0-9-]*)$/i);
      if (m) return m[1];
    }
    const fn = String((it && it.filename) || '').trim();
    const mFn = fn.match(/(?:^|_)F\d+[-_]?([A-Za-z]+\d+[A-Za-z0-9-]*)(?:_|\.|$)/i);
    if (mFn) return mFn[1];
    return raw;
  }

  function matchFilters(it, flt, skipKey) {
    if (skipKey !== 'time' && flt.time) {
      if (!itemTimeText(it).toLowerCase().includes(flt.time)) return false;
    }
    if (skipKey !== 'plat' && flt.plat) {
      if ((it.platform || '') !== flt.plat) return false;
    }
    if (skipKey !== 'fault' && flt.fault) {
      if (itemFaultText(it) !== flt.fault) return false;
    }
    if (skipKey !== 'faultTxt' && flt.faultTxt) {
      const tokens = flt.faultTxt.split(/\s+/).filter(Boolean);
      const hay = itemFaultText(it).toLowerCase();
      if (!tokens.every((t) => hay.includes(t))) return false;
    }
    if (skipKey !== 'farm' && flt.farm) {
      if ((it.farm || '') !== flt.farm) return false;
    }
    if (skipKey !== 'farmTxt' && flt.farmTxt) {
      const tokens = flt.farmTxt.split(/\s+/).filter(Boolean);
      const hay = (it.farm || '').toLowerCase();
      if (!tokens.every((t) => hay.includes(t))) return false;
    }
    if (skipKey !== 'turbine' && flt.turbine) {
      const tokens = flt.turbine.split(/\s+/).filter(Boolean);
      const hay = itemTurbineText(it).toLowerCase();
      if (!tokens.every((t) => hay.includes(t))) return false;
    }
    if (skipKey !== 'filename' && flt.filename) {
      const tokens = flt.filename.split(/\s+/).filter(Boolean);
      const hay = (it.filename || '').toLowerCase();
      if (!tokens.every((t) => hay.includes(t))) return false;
    }
    return true;
  }

  function syncCascadeSelect(selEl, allLabel, itemsForAxis, getter, curVal) {
    if (!selEl) return;
    const counts = new Map();
    itemsForAxis.forEach((it) => {
      const v = getter(it);
      if (!v) return;
      counts.set(v, (counts.get(v) || 0) + 1);
    });
    if (curVal && !counts.has(curVal)) counts.set(curVal, 0);
    const keys = Array.from(counts.keys()).sort((a, b) => a.localeCompare(b, 'zh-Hans-CN'));
    const opts = [new Option(`${allLabel} (${itemsForAxis.length})`, '')];
    keys.forEach((k) => {
      opts.push(new Option(`${k} (${counts.get(k)})`, k));
    });
    selEl.replaceChildren(...opts);
    selEl.value = curVal || '';
    selEl.classList.toggle('active-flt', !!curVal);
  }

  function syncAllColumnControls(flt) {
    syncCascadeSelect(colPlat, '全部', allItems.filter((it) => matchFilters(it, flt, 'plat')), (it) => it.platform || '', flt.plat);
    syncCascadeSelect(colFault, '全部故障', allItems.filter((it) => matchFilters(it, flt, 'fault')), itemFaultText, flt.fault);
    syncCascadeSelect(colFarm, '全部风场', allItems.filter((it) => matchFilters(it, flt, 'farm')), (it) => it.farm || '', flt.farm);
    if (colTime) colTime.classList.toggle('active-flt', !!flt.time);
    if (colFaultTxt) colFaultTxt.classList.toggle('active-flt', !!flt.faultTxt);
    if (colFarmTxt) colFarmTxt.classList.toggle('active-flt', !!flt.farmTxt);
    if (colTurbine) colTurbine.classList.toggle('active-flt', !!flt.turbine);
    if (colFilename) colFilename.classList.toggle('active-flt', !!flt.filename);
    const hasAny = !!(flt.time || flt.plat || flt.fault || flt.faultTxt || flt.farm || flt.farmTxt || flt.turbine || flt.filename);
    if (btnResetCols) btnResetCols.disabled = !hasAny;
    return hasAny;
  }

  function resetColumnFilters() {
    if (colTime) colTime.value = '';
    if (colPlat) colPlat.value = '';
    if (colFault) colFault.value = '';
    if (colFaultTxt) colFaultTxt.value = '';
    if (colFarm) colFarm.value = '';
    if (colFarmTxt) colFarmTxt.value = '';
    if (colTurbine) colTurbine.value = '';
    if (colFilename) colFilename.value = '';
    renderOnlineTable();
  }
  if (btnResetCols) btnResetCols.addEventListener('click', resetColumnFilters);

  if (tableEl) {
    tableEl.querySelectorAll('th.ol-sort[data-sort]').forEach((th) => {
      th.addEventListener('click', () => {
        if (Date.now() < suppressSortUntil) return;
        const key = th.dataset.sort;
        if (!key) return;
        if (sortKey === key) sortAsc = !sortAsc;
        else { sortKey = key; sortAsc = key !== 'occurTime'; }
        tableEl.querySelectorAll('th.ol-sort .ol-sort-ind').forEach((sp) => { sp.textContent = ''; });
        const ind = th.querySelector('.ol-sort-ind');
        if (ind) ind.textContent = sortAsc ? '▲' : '▼';
        renderOnlineTable();
      });
    });
  }

  async function openOnlineItem(it, triggerBtn) {
    if (!it.supported) {
      toast(`暂不支持直接解析 ${it.ext || '该'} 格式，请下载 .sec 或 .csv`, true);
      return;
    }
    if (triggerBtn) triggerBtn.disabled = true;
    showOverlay(`正在从 FTP 下载并解码 ${it.filename} …`);
    try {
      const ov = await apiWithTimeout('/api/online/open', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          month: it.month,
          platform: it.platform,
          timesFault: it.timesFault,
          farm: it.farm,
          filename: it.filename,
          mapping: currentMappingName() || null,
        }),
      }, API_TIMEOUT_LONG);
      closeModal();
      await afterLoad(ov, { activate: true });
    } catch (err) {
      toast('在线打开失败：' + err.message, true);
      setStatus('下载或打开失败：' + err.message, 'err');
    } finally {
      hideOverlay();
      if (triggerBtn) triggerBtn.disabled = false;
    }
  }

  function describeQueryFilters() {
    const pos = inpFault ? inpFault.value.trim() : '';
    const neg = inpExclude ? inpExclude.value.trim() : '';
    const mode = selFaultMode && selFaultMode.value === 'and' ? 'and' : 'or';
    const posTokens = pos ? pos.split(/\s+/).filter(Boolean) : [];
    const posModeTag = posTokens.length > 1 ? (mode === 'and' ? ' [全部词]' : ' [任一词]') : '';
    return `正向「${pos || '全部'}」${posModeTag} · 反向排除「${neg || '无'}」`;
  }

  function renderOnlineTable() {
    const flt = getColFilters();
    const hasAnyFilter = syncAllColumnControls(flt);
    const list = allItems.filter((it) => matchFilters(it, flt, null));

    const getSortVal = (it) => {
      if (sortKey === 'occurTime') return it.occurTime || it.month || '';
      if (sortKey === 'faultName') return itemFaultText(it);
      if (sortKey === 'turbineNo') return itemTurbineText(it);
      return it[sortKey] || '';
    };
    list.sort((a, b) => {
      const cmp = String(getSortVal(a)).localeCompare(String(getSortVal(b)), 'zh-Hans-CN', { numeric: true });
      return sortAsc ? cmp : -cmp;
    });

    const filterDesc = describeQueryFilters();
    if (allItems.length) {
      const info = hasAnyFilter
        ? `共查到 ${allItems.length} 条（${filterDesc}）· 列筛选命中 ${list.length} 条（双击行或点击“打开”）`
        : `共查到 ${allItems.length} 条（${filterDesc}）（点击“打开”或双击行自动下载解析）`;
      setStatus(info, 'ok');
    }

    if (!list.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 7;
      td.className = 'ol-empty-cell';
      td.textContent = allItems.length ? '当前列筛选条件下无匹配记录' : `未查到符合条件（${filterDesc}）的 Buffer 记录`;
      tr.appendChild(td);
      tbody.replaceChildren(tr);
      return;
    }

    const actualFaultCounts = new Map();
    list.forEach((it) => {
      const fn = itemFaultText(it);
      if (fn) actualFaultCounts.set(fn, (actualFaultCounts.get(fn) || 0) + 1);
    });

    const rows = list.map((it) => {
      const tr = document.createElement('tr');
      tr.title = `${it.filename}\n双击或点击「打开」自动下载并解析`;

      const tdTime = document.createElement('td');
      tdTime.className = 'ol-mono';
      tdTime.textContent = itemTimeText(it);
      tr.appendChild(tdTime);

      const tdPlat = document.createElement('td');
      tdPlat.className = 'ol-mono';
      tdPlat.textContent = it.platform || '—';
      tr.appendChild(tdPlat);

      const tdFault = document.createElement('td');
      const fWrap = document.createElement('div');
      fWrap.className = 'ol-fault-wrap';
      const fName = itemFaultText(it);
      const fSpan = document.createElement('span');
      fSpan.className = 'ol-fault-name';
      fSpan.textContent = fName || '—';
      fSpan.title = fName;
      fWrap.appendChild(fSpan);
      const actualCnt = actualFaultCounts.get(fName);
      if (typeof actualCnt === 'number') {
        const cSpan = document.createElement('span');
        cSpan.className = 'ol-fault-cnt';
        cSpan.textContent = `${actualCnt}次`;
        cSpan.title = (typeof it.faultCount === 'number' && it.faultCount !== actualCnt)
          ? `当前列表实际 ${actualCnt} 条（D2X 目录索引标注 ${it.faultCount} 次）`
          : `当前列表共 ${actualCnt} 条`;
        fWrap.appendChild(cSpan);
      }
      tdFault.appendChild(fWrap);
      tr.appendChild(tdFault);

      const tdFarm = document.createElement('td');
      tdFarm.className = 'ol-ellipsis';
      tdFarm.textContent = it.farm || '—';
      tdFarm.title = it.farm || '';
      tr.appendChild(tdFarm);

      const tdTurbine = document.createElement('td');
      tdTurbine.className = 'ol-mono';
      tdTurbine.style.textAlign = 'center';
      const tbTxt = itemTurbineText(it);
      tdTurbine.textContent = tbTxt || '—';
      tdTurbine.title = tbTxt || it.filename || '';
      tr.appendChild(tdTurbine);

      const tdFile = document.createElement('td');
      tdFile.className = 'ol-ellipsis';
      tdFile.textContent = it.filename || '—';
      tdFile.title = it.filename || '';
      tr.appendChild(tdFile);

      const tdAct = document.createElement('td');
      const acts = document.createElement('span');
      acts.className = 'ol-acts';

      const btnGo = document.createElement('button');
      btnGo.type = 'button';
      btnGo.className = it.supported ? 'btn primary tiny' : 'btn tiny';
      btnGo.textContent = it.supported ? '打开' : (it.ext || '不支持');
      btnGo.disabled = !it.supported;
      btnGo.title = it.supported ? '从 FTP 自动下载并打开此 Buffer 文件' : 'SPOT 仅支持直接解析 .sec / .csv';
      btnGo.addEventListener('click', (ev) => {
        ev.stopPropagation();
        openOnlineItem(it, btnGo);
      });
      acts.appendChild(btnGo);
      tdAct.appendChild(acts);
      tr.appendChild(tdAct);

      if (it.supported) {
        tr.addEventListener('dblclick', () => openOnlineItem(it, btnGo));
      }

      return tr;
    });
    tbody.replaceChildren(...rows);
  }

  async function runQuery(ev) {
    if (ev) ev.preventDefault();
    const startDate = inpStart ? inpStart.value : '';
    const endDate = inpEnd ? inpEnd.value : '';
    const platform = selPlat ? selPlat.value : '';
    const fault = inpFault ? inpFault.value.trim() : '';
    const excludeFault = inpExclude ? inpExclude.value.trim() : '';
    const faultMode = selFaultMode && selFaultMode.value === 'and' ? 'and' : 'or';
    if (!startDate || !endDate) {
      setStatus('请选择开始与结束日期', 'err');
      return;
    }
    hasQueried = true;
    if (btnQuery) btnQuery.disabled = true;
    setStatus(`正在向 D2X 查询（${describeQueryFilters()}），请稍候…`);
    try {
      const resp = await apiWithTimeout('/api/online/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          startDate,
          endDate,
          platform,
          fault,
          excludeFault,
          faultMode,
          farm: '',
        }),
      }, 30000);
      allItems = Array.isArray(resp.items) ? resp.items : [];
      if (Array.isArray(resp.platforms) && resp.platforms.length) {
        populatePlatforms(resp.platforms);
      }
      resetColumnFilters();
      if (resp.warning) {
        setStatus(resp.warning, 'err');
      } else if (!allItems.length) {
        setStatus(`未查到符合条件（${describeQueryFilters()}）的 Buffer 记录`, 'ok');
      }
    } catch (err) {
      allItems = [];
      renderOnlineTable();
      setStatus('查询失败：' + err.message, 'err');
      toast('在线查询失败：' + err.message, true);
    } finally {
      if (btnQuery) btnQuery.disabled = false;
    }
  }

  form.addEventListener('submit', runQuery);
  if (selFaultMode) {
    selFaultMode.addEventListener('change', () => { if (hasQueried) runQuery(); });
  }
  [colTime, colFaultTxt, colFarmTxt, colTurbine, colFilename].forEach((el) => {
    if (el) el.addEventListener('input', renderOnlineTable);
  });
  [colPlat, colFault, colFarm].forEach((el) => {
    if (el) el.addEventListener('change', renderOnlineTable);
  });
})();

// 空白引导页「高频文件获取」快捷按钮
if ($('btnEmptyHF')) {
  $('btnEmptyHF').addEventListener('click', () => {
    const hfBtn = $('btnOnlineHF');
    if (hfBtn && typeof hfBtn.click === 'function') hfBtn.click();
  });
}

// ============================================================
// Ctrl+K 快速命令面板（搜索信号 / 快捷预设 / 切换文件 / 打开工具）
// ============================================================
(function initCommandPalette() {
  const dlg = $('cmdPaletteModal');
  const inp = $('cmdPaletteInput');
  const listEl = $('cmdPaletteList');
  if (!dlg || !inp || !listEl) return;

  let curItems = [];
  let activeIdx = 0;

  function buildItems(query) {
    const tokens = (query || '').trim().toLowerCase().split(/\s+/).filter(Boolean);
    const matches = (text) => !tokens.length || tokens.every((tk) => text.indexOf(tk) >= 0);
    const out = [];

    const actions = [
      { kind: '操作', title: '打开本地文件 (.sec / .csv / .parquet)', hint: 'File', kw: 'open file 本地 文件', run: () => { const fi = $('fileInput'); if (fi) fi.click(); } },
      { kind: '操作', title: '在线 Buffer 获取', hint: 'Online', kw: 'online buffer 在线 故障', run: () => { const b = $('btnOnlineBuffer'); if (b) b.click(); } },
      { kind: '操作', title: '高频文件获取 (HF Parquet)', hint: 'HF', kw: 'hf parquet 高频 下载', run: () => { const b = $('btnOnlineHF'); if (b) b.click(); } },
      { kind: '预设', title: '三轴编码器位置', hint: '3-Axis', kw: 'pos position 位置 角度', run: () => { const b = $('btnPlotPos'); if (b) b.click(); } },
      { kind: '预设', title: '三轴实际速度', hint: '3-Axis', kw: 'spd speed 速度 转速', run: () => { const b = $('btnPlotSpd'); if (b) b.click(); } },
      { kind: '预设', title: '三轴驱动电流', hint: '3-Axis', kw: 'cur current 电流 扭矩', run: () => { const b = $('btnPlotCur'); if (b) b.click(); } },
      { kind: '预设', title: '三轴母线电压', hint: '3-Axis', kw: 'bus voltage 母线 电压', run: () => { const b = $('btnPlotBus'); if (b) b.click(); } },
      { kind: '预设', title: '三轴跟随误差 (给定-反馈)', hint: 'Derived', kw: 'follow error 跟随 误差', run: () => { const b = $('btnPlotFollowErr'); if (b) b.click(); } },
      { kind: '视图', title: '全量视图复位 (R)', hint: 'R', kw: 'reset fit 全量 复位', run: () => { if (typeof fitView === 'function') fitView(); } },
      { kind: '视图', title: '定位到故障触发点 (T)', hint: 'T', kw: 'trigger 触发点 定位', run: () => { if (typeof zoomToTrigger === 'function') zoomToTrigger(typeof getTrigHalfWin === 'function' ? getTrigHalfWin() : 10); } },
      { kind: '工具', title: '切换 A/B 双游标测量 (M)', hint: 'M', kw: 'ab cursor 游标 测量', run: () => { if (typeof toggleABMode === 'function') toggleABMode(); } },
      { kind: '工具', title: 'FFT 频谱分析', hint: 'FFT', kw: 'fft spectrum 频谱', run: () => { const b = $('btnFft'); if (b) b.click(); } },
      { kind: '工具', title: '多文件批量汇总看板', hint: 'Batch', kw: 'batch summary 批量 汇总', run: () => { const b = $('btnBatchSummary'); if (b) b.click(); } },
      { kind: '设置', title: '协议映射配置编辑器', hint: '/config', kw: 'config mapping 协议 映射', run: () => { window.open('/config', '_blank'); } },
    ];
    actions.forEach((a) => {
      if (matches((a.title + ' ' + a.kw + ' ' + a.kind).toLowerCase())) out.push(a);
    });

    if (Array.isArray(S.files) && S.files.length > 1) {
      S.files.forEach((f) => {
        if (f.id === S.activeFileId) return;
        const hay = ('file 切换文件 ' + (f.name || '')).toLowerCase();
        if (matches(hay)) {
          out.push({
            kind: '文件',
            title: '切换到 ' + (f.name || f.id),
            hint: f.format || '',
            run: () => { if (typeof activateFile === 'function') activateFile(f.id); },
          });
        }
      });
    }

    if (S.signalTree && Array.isArray(S.signalTree.axes) && (tokens.length || out.length < 24)) {
      let sigAdded = 0;
      for (let i = 0; i < S.signalTree.axes.length && sigAdded < 30; i++) {
        const ax = S.signalTree.axes[i];
        const axTxt = ax.axis === 0 ? '主控' : ('轴' + ax.axis);
        for (let j = 0; j < (ax.groups || []).length && sigAdded < 30; j++) {
          const g = ax.groups[j];
          for (let m = 0; m < (g.signals || []).length && sigAdded < 30; m++) {
            const sig = g.signals[m];
            const hay = (axTxt + ' ' + (sig.label || '') + ' ' + (sig.key || '') + ' ' + (sig.code || '')).toLowerCase();
            if (!matches(hay)) continue;
            out.push({
              kind: axTxt,
              title: sig.label || sig.key,
              hint: sig.unit ? '[' + sig.unit + ']' : (sig.key || ''),
              run: () => {
                if (typeof addCurve === 'function') {
                  addCurve({ axis: ax.axis, key: sig.key, label: sig.label, unit: sig.unit }, false);
                }
              },
            });
            sigAdded += 1;
          }
        }
      }
    }
    return out.slice(0, 40);
  }

  function render() {
    listEl.replaceChildren();
    if (!curItems.length) {
      const em = document.createElement('div');
      em.className = 'cmd-pal-empty';
      em.textContent = '未找到匹配的命令或信号';
      listEl.appendChild(em);
      return;
    }
    if (activeIdx >= curItems.length) activeIdx = 0;
    if (activeIdx < 0) activeIdx = curItems.length - 1;
    curItems.forEach((it, idx) => {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'cmd-pal-item' + (idx === activeIdx ? ' active' : '');
      const tag = document.createElement('span');
      tag.className = 'cmd-pal-kind';
      tag.textContent = it.kind;
      const ttl = document.createElement('span');
      ttl.className = 'cmd-pal-title';
      ttl.textContent = it.title;
      const hnt = document.createElement('span');
      hnt.className = 'cmd-pal-hint';
      hnt.textContent = it.hint || '';
      row.appendChild(tag);
      row.appendChild(ttl);
      row.appendChild(hnt);
      row.addEventListener('click', () => runItem(idx));
      listEl.appendChild(row);
    });
  }

  function runItem(idx) {
    const it = curItems[idx];
    if (!it) return;
    if (typeof dlg.close === 'function') dlg.close();
    try { it.run(); } catch (e) {}
  }

  window.openCommandPalette = function openCommandPalette() {
    inp.value = '';
    activeIdx = 0;
    curItems = buildItems('');
    render();
    if (typeof dlg.showModal === 'function') {
      if (!dlg.open) dlg.showModal();
    } else {
      dlg.open = true;
    }
    setTimeout(() => { inp.focus(); }, 0);
  };

  inp.addEventListener('input', () => {
    activeIdx = 0;
    curItems = buildItems(inp.value);
    render();
  });
  inp.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (curItems.length) { activeIdx = (activeIdx + 1) % curItems.length; render(); }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (curItems.length) { activeIdx = (activeIdx - 1 + curItems.length) % curItems.length; render(); }
    } else if (e.key === 'Enter') {
      e.preventDefault();
      runItem(activeIdx);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      if (typeof dlg.close === 'function') dlg.close();
    }
  });
})();
