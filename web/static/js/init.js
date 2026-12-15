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
  const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  if (e.ctrlKey || e.metaKey) return;
  if (e.altKey) {
    if (e.key === 'ArrowLeft') { e.preventDefault(); gotoHistory(S.histIdx - 1); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); gotoHistory(S.histIdx + 1); }
    return;
  }
  const k = e.key ? e.key.toLowerCase() : '';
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
      setEventViewMode(S.evViewMode || 'timeline', true);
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
  const bit = msg.bit || '';
  if (!mapping && !vendor && !bit) return true;
  if (mapping) {
    const own = f.mappingConfig || (f.overview && f.overview.mappingConfig) || '';
    if (own !== mapping) return false;
  }
  if (vendor) {
    const vs = f.faultVendors || {};
    const used = [1, 2, 3].some((ax) => (vs[ax] || '') === vendor);
    if (!used) return false;
  }
  if (bit) {
    const bs = f.bitTables || {};
    const used = Object.keys(bs).some((k) => (bs[k] || '') === bit);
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
