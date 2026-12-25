'use strict';

// ============================================================
// 绘图工具栏（Plotly：拖动/框选/多Y轴/子图/历史/准线/归一化/存图）
// ============================================================
const SNAP_POINTS_KEY = 'spot_snap_points_v1';
S.showPoints = false;
S.showLegend = true;
S.showCrosshair = true;
S.snapToPoint = (() => {
  try {
    const v = localStorage.getItem(SNAP_POINTS_KEY);
    if (v === '0' || v === 'false') return false;
    if (v === '1' || v === 'true') return true;
  } catch (e) {}
  return true;
})();
if ($('chkSnapPoints')) $('chkSnapPoints').checked = S.snapToPoint;
S.showGrid = true;
S.showTrigger = true;
S.normalize = false;
S.multiY = false;
S.dragMode = 'pan';

function updateActiveSubplotBadge(page) {
  if (!S.plotEl || !S._subTitleAnnIdx || !page) return;
  const upd = {};
  const activeIdx = page.activeSub || 0;
  Object.keys(S._subTitleAnnIdx).forEach((k) => {
    const subIdx = parseInt(k, 10);
    const annIdx = S._subTitleAnnIdx[k];
    const isAct = subIdx === activeIdx;
    upd[`annotations[${annIdx}].text`] = isAct ? `★ 子图${subIdx + 1}（当前）` : `子图${subIdx + 1}`;
    upd[`annotations[${annIdx}].font.color`] = isAct ? '#7fb3ff' : '#7d8b99';
    upd[`annotations[${annIdx}].bordercolor`] = isAct ? '#2f81f7' : '#2a3540';
  });
  if (Object.keys(upd).length) {
    S._histLock = true;
    try { Plotly.relayout(S.plotEl, upd); } catch (e) {}
    setTimeout(() => { S._histLock = false; }, 0);
  }
}

function currentYRanges() {
  if (!S.plotEl || !S.plotEl.layout) return null;
  const out = {};
  let hasAny = false;
  Object.keys(S.plotEl.layout).forEach((k) => {
    if (!/^yaxis\d*$/.test(k)) return;
    const ax = S.plotEl.layout[k];
    if (ax && Array.isArray(ax.range) && ax.range.length === 2
        && isFinite(ax.range[0]) && isFinite(ax.range[1])) {
      out[k] = [ax.range[0], ax.range[1]];
      hasAny = true;
    }
  });
  return hasAny ? out : null;
}

function redrawLocal(preserveX, opts) {
  const page = S.pages[S.curPage];
  if (!S.lastSeries || !page || !getPageAllCurves(page).length) return;
  const keepY = !(opts && opts.keepY === false);
  const xr = preserveX ? currentXRange() : null;
  const yrMap = (preserveX && keepY) ? currentYRanges() : null;
  if (xr && S.syncX) S.sharedXRange = { min: xr.min, max: xr.max };
  drawPlot(S.lastSeries, page, xr, yrMap, !!preserveX);
  renderStats(S.lastSeries, xr);
  if (xr && S.plotEl) {
    updateWinSpan(xr.min, xr.max);
    if (!yrMap && $('chkAutoY') && $('chkAutoY').checked) autoRangeY();
  }
}

$('selWidth').addEventListener('change', () => redrawLocal(true));
$('chkAutoY').addEventListener('change', () => {
  if ($('chkAutoY').checked) {
    autoRangeY();
  }
});

// Plotly 的 modebar 配置：放大/框选/滚轮/自动缩放/复位/导出 PNG
const PLOTLY_CONFIG = {
  responsive: true,
  displayModeBar: false,
  displaylogo: false,
  scrollZoom: true,
  doubleClick: 'reset',
  doubleClickDelay: 500,
  modeBarButtonsToRemove: [
    'select2d', 'lasso2d', 'autoScale2d',
    'hoverClosestCartesian', 'hoverCompareCartesian',
  ],
  toImageButtonOptions: {
    format: 'png',
    filename: 'pitch_buffer_plot',
    height: 900,
    width: 1600,
    scale: 2,
  },
  locale: 'zh-CN',
};

/** 切换交互模式：框选放大 (zoom) / 平移拖拽 (pan) */
function setDragMode(mode) {
  S.dragMode = mode === 'pan' ? 'pan' : 'zoom';
  const bz = $('btnModeZoom'), bp = $('btnModePan');
  if (bz) bz.classList.toggle('active', S.dragMode === 'zoom');
  if (bp) bp.classList.toggle('active', S.dragMode === 'pan');
  if (S.plotEl) {
    try { Plotly.relayout(S.plotEl, { dragmode: S.dragMode }); } catch (e) {}
  }
}
if ($('btnModeZoom')) $('btnModeZoom').addEventListener('click', () => setDragMode('zoom'));
if ($('btnModePan')) $('btnModePan').addEventListener('click', () => setDragMode('pan'));

/** 按锚点按比例缩放区间（纯函数） */
function zoomRangeAround(min, max, anchor, factor, clampMin, clampMax) {
  let lo = anchor - (anchor - min) * factor;
  let hi = anchor + (max - anchor) * factor;
  if (typeof clampMin === 'number' && typeof clampMax === 'number' && clampMax > clampMin) {
    const fullSpan = clampMax - clampMin;
    if (hi - lo >= fullSpan) return [clampMin, clampMax];
    if (lo < clampMin) { hi += (clampMin - lo); lo = clampMin; }
    if (hi > clampMax) { lo -= (hi - clampMax); hi = clampMax; }
    lo = Math.max(clampMin, lo);
    hi = Math.min(clampMax, hi);
  }
  if (hi - lo < 1e-6) return [min, max];
  return [lo, hi];
}

function updateWinSpan(min, max) {
  const el = $('winSpan');
  if (!el) return;
  if (typeof min !== 'number' || typeof max !== 'number' || !isFinite(min) || !isFinite(max)) {
    const xr = currentXRange();
    if (!xr) { el.textContent = '—'; return; }
    min = xr.min; max = xr.max;
  }
  const span = Math.max(0, max - min);
  el.textContent = span >= 100 ? `窗宽 ${span.toFixed(1)}s`
    : (span >= 10 ? `窗宽 ${span.toFixed(2)}s` : `窗宽 ${span.toFixed(3)}s`);
}

/** 以当前可见 X 范围中心按比例缩放（factor < 1 放大，> 1 缩小） */
function zoomStep(factor) {
  if (!S.plotEl || !S.lastSeries || !S.lastSeries.t.length) return;
  const t = S.lastSeries.t;
  const fullMin = t[0], fullMax = t[t.length - 1];
  const xr = currentXRange() || { min: fullMin, max: fullMax };
  const center = (xr.min + xr.max) / 2;
  const [nMin, nMax] = zoomRangeAround(xr.min, xr.max, center, factor, fullMin, fullMax);
  try {
    Plotly.relayout(S.plotEl, { 'xaxis.range': [nMin, nMax] });
  } catch (e) {}
}

/** 按当前窗宽比例左右平移（ratio < 0 向左，> 0 向右） */
function panStep(ratio) {
  if (!S.plotEl || !S.lastSeries || !S.lastSeries.t.length) return;
  const t = S.lastSeries.t;
  const fullMin = t[0], fullMax = t[t.length - 1];
  const xr = currentXRange() || { min: fullMin, max: fullMax };
  const span = xr.max - xr.min;
  if (span >= fullMax - fullMin - 1e-9) return;
  let nMin = xr.min + span * ratio;
  let nMax = xr.max + span * ratio;
  if (nMin < fullMin) { nMin = fullMin; nMax = Math.min(fullMax, fullMin + span); }
  if (nMax > fullMax) { nMax = fullMax; nMin = Math.max(fullMin, fullMax - span); }
  try {
    Plotly.relayout(S.plotEl, { 'xaxis.range': [nMin, nMax] });
  } catch (e) {}
}

/** 一键缩放到故障触发点附近（默认 ±10s） */
function zoomToTrigger(halfWin) {
  if (!S.plotEl || !S.lastSeries || !S.lastSeries.t.length) return;
  const trigT = S.overview && S.overview.meta && S.overview.meta.triggerTime;
  if (typeof trigT !== 'number' || !isFinite(trigT)) {
    toast('当前文件无触发点信息', true);
    return;
  }
  const t = S.lastSeries.t;
  const hw = halfWin || 10;
  const nMin = Math.max(t[0], trigT - hw);
  const nMax = Math.min(t[t.length - 1], trigT + hw);
  if (nMax - nMin < 1e-6) return;
  try {
    Plotly.relayout(S.plotEl, { 'xaxis.range': [nMin, nMax] });
  } catch (e) {}
}

/**
 * 鼠标滚轮精准缩放（捕获阶段拦截 Plotly 默认 XY 同缩）：
 *   - 默认滚轮      : 仅以光标 X 为中心缩放时间轴（自动Y 开启时自适应 Y）
 *   - Shift + 滚轮  : 仅以光标 Y 为中心缩放 Y 轴
 *   - Ctrl + 滚轮   : XY 以光标为中心同比例缩放
 */
function handlePlotWheel(ev) {
  if (!S.plotEl || !S.lastSeries || !S.lastSeries.t.length) return;
  const fl = S.plotEl._fullLayout;
  if (!fl || !fl.xaxis || !fl._size) return;
  if (typeof S.plotEl.getBoundingClientRect !== 'function') return;

  ev.preventDefault();
  ev.stopPropagation();

  const dy = Math.max(-240, Math.min(240, ev.deltaY || 0));
  if (!dy) return;
  const factor = Math.pow(1.0022, dy);

  const rect = S.plotEl.getBoundingClientRect();
  const px = ev.clientX - rect.left;
  const py = ev.clientY - rect.top;

  const t = S.lastSeries.t;
  const fullMin = t[0], fullMax = t[t.length - 1];
  const now = Date.now();
  const xr = (S._wheelXR && (now - S._wheelXR.ts) < 160)
    ? S._wheelXR
    : (currentXRange() || { min: fullMin, max: fullMax });
  const xOff = (typeof fl.xaxis._offset === 'number') ? fl.xaxis._offset : fl._size.l;
  const xLen = (typeof fl.xaxis._length === 'number' && fl.xaxis._length > 0)
    ? fl.xaxis._length : fl._size.w;
  const xRatio = Math.min(1, Math.max(0, (px - xOff) / Math.max(1, xLen)));
  const anchorX = xr.min + (xr.max - xr.min) * xRatio;

  const upd = {};
  if (!ev.shiftKey || ev.ctrlKey) {
    const [nx0, nx1] = zoomRangeAround(xr.min, xr.max, anchorX, factor, fullMin, fullMax);
    upd['xaxis.range'] = [nx0, nx1];
    S._wheelXR = { min: nx0, max: nx1, ts: now };
  }

  if (ev.shiftKey || ev.ctrlKey) {
    // 查找光标所在的 Y 轴（兼容多子图）
    let targetKey = 'yaxis';
    let targetAx = fl.yaxis;
    Object.keys(fl).forEach((k) => {
      if (!/^yaxis\d*$/.test(k)) return;
      const ax = fl[k];
      if (!ax || ax.overlaying || typeof ax._offset !== 'number' || !ax._length) return;
      if (py >= ax._offset && py <= ax._offset + ax._length) {
        targetKey = k;
        targetAx = ax;
      }
    });
    if (targetAx && Array.isArray(targetAx.range) && targetAx.range.length === 2) {
      const y0 = Math.min(targetAx.range[0], targetAx.range[1]);
      const y1 = Math.max(targetAx.range[0], targetAx.range[1]);
      const yOff = (typeof targetAx._offset === 'number') ? targetAx._offset : fl._size.t;
      const yLen = (typeof targetAx._length === 'number' && targetAx._length > 0)
        ? targetAx._length : fl._size.h;
      const yRatio = Math.min(1, Math.max(0, 1 - (py - yOff) / Math.max(1, yLen)));
      const anchorY = y0 + (y1 - y0) * yRatio;
      const [ny0, ny1] = zoomRangeAround(y0, y1, anchorY, factor);
      upd[targetKey + '.range'] = [ny0, ny1];
      if ($('chkAutoY') && $('chkAutoY').checked) {
        $('chkAutoY').checked = false;
      }
    }
  }

  if (Object.keys(upd).length) {
    if (typeof requestAnimationFrame === 'function') {
      S._pendingWheelUpd = Object.assign(S._pendingWheelUpd || {}, upd);
      if (!S._wheelRaf) {
        S._wheelRaf = requestAnimationFrame(() => {
          S._wheelRaf = 0;
          const batch = S._pendingWheelUpd;
          S._pendingWheelUpd = null;
          if (batch && S.plotEl) {
            try { Plotly.relayout(S.plotEl, batch); } catch (e) {}
          }
        });
      }
    } else {
      try { Plotly.relayout(S.plotEl, upd); } catch (e) {}
    }
  }
}

if ($('btnZoomIn')) $('btnZoomIn').addEventListener('click', () => zoomStep(0.5));
if ($('btnZoomOut')) $('btnZoomOut').addEventListener('click', () => zoomStep(2.0));
function getTrigHalfWin() {
  const sel = $('trigSpan');
  const v = sel ? parseFloat(sel.value) : 10;
  return (isFinite(v) && v > 0) ? v : 10;
}
if ($('btnZoomTrigger')) $('btnZoomTrigger').addEventListener('click', () => zoomToTrigger(getTrigHalfWin()));

// 显示设置弹出层 & 全局关闭
if ($('btnDisplayMenu') && $('displayMenu')) {
  $('btnDisplayMenu').addEventListener('click', (e) => {
    e.stopPropagation();
    const menu = $('displayMenu');
    const show = !!menu.hidden;
    closeAllPopovers(show ? 'displayMenu' : null);
    menu.hidden = !show;
  });
  $('displayMenu').addEventListener('click', (e) => e.stopPropagation());
}
document.addEventListener('click', () => closeAllPopovers());
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeAllPopovers(); });

// ============================================================
// A/B 双游标测量（Δt / Δy）
// ============================================================
function pxToTimeInPlot(px, xOff, xLen, xMin, xMax) {
  const ratio = Math.min(1, Math.max(0, (px - xOff) / Math.max(1, xLen)));
  return xMin + (xMax - xMin) * ratio;
}

/**
 * 将任意时间值吸附到 res.t 中最近的数据采样点。
 * 若提供 visibleRange ({ min, max }) 且该范围内存在采样点，优先在可见点内吸附，
 * 避免拖动或悬停在边界附近时游标跳出当前视口。
 */
function snapTimeToData(tVal, res, visibleRange) {
  if (typeof tVal !== 'number' || !isFinite(tVal)) return tVal;
  const r = res || S.lastSeries;
  if (!r || !Array.isArray(r.t) || !r.t.length) return tVal;
  const xs = r.t;
  if (visibleRange && typeof visibleRange.min === 'number' && typeof visibleRange.max === 'number'
      && isFinite(visibleRange.min) && isFinite(visibleRange.max) && visibleRange.max >= visibleRange.min) {
    let lo = 0;
    let hi = xs.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (xs[mid] < visibleRange.min - 1e-12) lo = mid + 1;
      else hi = mid;
    }
    const loBound = lo;
    lo = 0;
    hi = xs.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (xs[mid] <= visibleRange.max + 1e-12) lo = mid + 1;
      else hi = mid;
    }
    const hiBound = lo - 1;
    if (loBound <= hiBound && loBound >= 0 && hiBound < xs.length) {
      let a = loBound;
      let b = hiBound;
      while (a < b) {
        const m = (a + b) >> 1;
        if (xs[m] < tVal) a = m + 1;
        else b = m;
      }
      let idx = a;
      if (idx > loBound && Math.abs(xs[idx - 1] - tVal) <= Math.abs(xs[idx] - tVal)) {
        idx = idx - 1;
      }
      return xs[idx];
    }
  }
  const idx = nearestTimeIndex(xs, tVal);
  return idx >= 0 ? xs[idx] : tVal;
}

function maybeSnapTimeToData(tVal, res, visibleRange) {
  if (S.snapToPoint === false) return tVal;
  return snapTimeToData(tVal, res, visibleRange);
}

function setSnapToPoint(on) {
  const next = !!on;
  S.snapToPoint = next;
  if ($('chkSnapPoints')) $('chkSnapPoints').checked = next;
  try { localStorage.setItem(SNAP_POINTS_KEY, next ? '1' : '0'); } catch (e) {}
  if (next && S.lastSeries && Array.isArray(S.lastSeries.t) && S.lastSeries.t.length) {
    const xr = currentXRange();
    if (typeof S.cursorA === 'number' && isFinite(S.cursorA)) {
      S.cursorA = snapTimeToData(S.cursorA, S.lastSeries, xr);
      syncABPlotlyShapes('A', S.cursorA);
    }
    if (typeof S.cursorB === 'number' && isFinite(S.cursorB)) {
      S.cursorB = snapTimeToData(S.cursorB, S.lastSeries, xr);
      syncABPlotlyShapes('B', S.cursorB);
    }
  }
  refreshABOverlays();
}

function syncABPlotlyShapes(which, tv) {
  if (!S.plotEl || !S._abMeta || !S._abMeta[which]) return;
  const meta = S._abMeta[which];
  const upd = {};
  const visible = typeof tv === 'number' && isFinite(tv);
  if (meta.shapeIdx >= 0) {
    upd[`shapes[${meta.shapeIdx}].visible`] = visible;
    if (visible) {
      upd[`shapes[${meta.shapeIdx}].x0`] = tv;
      upd[`shapes[${meta.shapeIdx}].x1`] = tv;
    }
  }
  if (meta.annIdx >= 0) {
    upd[`annotations[${meta.annIdx}].visible`] = visible;
    if (visible) upd[`annotations[${meta.annIdx}].x`] = tv;
  }
  if (Object.keys(upd).length) {
    S._histLock = true;
    try { Plotly.relayout(S.plotEl, upd); } catch (err) {}
    setTimeout(() => { S._histLock = false; }, 0);
  }
}

function renderSnapDotsOnLine(lineEl, tv, fl, sz, dotClass, fallbackColor) {
  if (!lineEl || typeof lineEl.querySelector !== 'function' || !fl || !sz) return;
  let dotsWrap = lineEl.querySelector('.snap-dots-layer');
  if (!dotsWrap) {
    dotsWrap = document.createElement('div');
    dotsWrap.className = 'snap-dots-layer';
    lineEl.appendChild(dotsWrap);
  }
  const pData = S.plotEl && (S.plotEl.data || S.plotEl._fullData);
  const idx = (S.lastSeries && Array.isArray(S.lastSeries.t))
    ? nearestTimeIndex(S.lastSeries.t, tv) : -1;
  const dotNodes = [];
  if (Array.isArray(pData) && idx >= 0) {
    pData.forEach((tr) => {
      if (!tr || tr.hoverinfo === 'skip' || tr.visible === 'legendonly' || tr.visible === false) return;
      if (!Array.isArray(tr.y) || idx >= tr.y.length) return;
      const yVal = tr.y[idx];
      if (typeof yVal !== 'number' || !isFinite(yVal)) return;
      const yShort = tr.yaxis || 'y';
      const yLayoutKey = yShort === 'y' ? 'yaxis' : ('yaxis' + yShort.slice(1));
      const yAx = fl[yLayoutKey];
      if (!yAx || typeof yAx.l2p !== 'function') return;
      const yOff = (typeof yAx._offset === 'number') ? yAx._offset : sz.t;
      const yLen = (typeof yAx._length === 'number' && yAx._length > 0) ? yAx._length : sz.h;
      const pyInAx = yAx.l2p(yVal);
      if (!isFinite(pyInAx) || pyInAx < -2 || pyInAx > yLen + 2) return;
      const topPx = (yOff + pyInAx) - sz.t;
      const dot = document.createElement('span');
      dot.className = dotClass;
      dot.style.top = Math.round(topPx) + 'px';
      dot.style.background = (tr.line && tr.line.color) || fallbackColor;
      dotNodes.push(dot);
    });
  }
  dotsWrap.replaceChildren(...dotNodes);
}

function toggleABMode(on) {
  S.abMode = (on !== undefined) ? !!on : !S.abMode;
  const btn = $('btnMeasureAB');
  if (btn) btn.classList.toggle('active', S.abMode);
  if (S.abMode) {
    if (S.cursorA === null && S.cursorB === null && S.plotEl && S.lastSeries && S.lastSeries.t && S.lastSeries.t.length) {
      const t = S.lastSeries.t;
      const xr = currentXRange() || { min: t[0], max: t[t.length - 1] };
      const span = xr.max - xr.min;
      if (span > 0) {
        S.cursorA = maybeSnapTimeToData(xr.min + span * 0.35, S.lastSeries, xr);
        S.cursorB = maybeSnapTimeToData(xr.min + span * 0.65, S.lastSeries, xr);
        if (S.snapToPoint !== false && S.cursorA === S.cursorB) {
          const idxA = nearestTimeIndex(t, S.cursorA);
          if (idxA + 1 < t.length && t[idxA + 1] <= xr.max + 1e-12) {
            S.cursorB = t[idxA + 1];
          } else if (idxA - 1 >= 0 && t[idxA - 1] >= xr.min - 1e-12) {
            S.cursorA = t[idxA - 1];
          }
        }
        syncABPlotlyShapes('A', S.cursorA);
        syncABPlotlyShapes('B', S.cursorB);
        refreshABOverlays();
      }
    }
    toast(S.snapToPoint !== false
      ? '已开启双游标（自动吸附数据点）：可直接拖动 A / B 竖线，或点击画布重新定位'
      : '已开启双游标（自由定位）：可直接拖动 A / B 竖线，或点击画布重新定位');
  }
}

function clearABCursors() {
  S.cursorA = null;
  S.cursorB = null;
  S.abMode = false;
  S._abDrag = null;
  if ($('btnMeasureAB')) $('btnMeasureAB').classList.remove('active');
  syncABPlotlyShapes('A', null);
  syncABPlotlyShapes('B', null);
  refreshABOverlays();
}

function refreshABOverlays() {
  updateABBar();
  syncABOverlayPositions();
  if (S.lastSeries) renderStats(S.lastSeries, currentXRange());
}

function syncABOverlayPositions() {
  const host = $('plotHost');
  if (!host || !S.plotEl || !S.plotEl._fullLayout) return;
  const fl = S.plotEl._fullLayout;
  const sz = fl._size;
  if (!sz || !fl.xaxis) return;
  const xOff = (typeof fl.xaxis._offset === 'number') ? fl.xaxis._offset : sz.l;
  const xLen = (typeof fl.xaxis._length === 'number' && fl.xaxis._length > 0) ? fl.xaxis._length : sz.w;
  const xr = currentXRange();
  const baseL = S.plotEl.offsetLeft || 0;
  const baseT = (S.plotEl.offsetTop || 0) + sz.t;
  [
    ['A', S.cursorA, 'abHandleA'],
    ['B', S.cursorB, 'abHandleB'],
  ].forEach(([which, tv, elId]) => {
    const h = $(elId);
    if (!h) return;
    if (typeof tv !== 'number' || !isFinite(tv)) {
      h.hidden = true;
      return;
    }
    let pxLocal = null;
    if (typeof fl.xaxis.l2p === 'function') {
      pxLocal = xOff + fl.xaxis.l2p(tv);
    } else if (xr && xr.max > xr.min) {
      pxLocal = xOff + ((tv - xr.min) / (xr.max - xr.min)) * xLen;
    }
    if (pxLocal === null || !isFinite(pxLocal) || pxLocal < xOff - 2 || pxLocal > xOff + xLen + 2) {
      h.hidden = true;
      return;
    }
    h.style.left = Math.round(pxLocal + baseL) + 'px';
    h.style.top = Math.round(baseT) + 'px';
    h.style.height = Math.round(sz.h) + 'px';
    h.hidden = false;
    if (S.snapToPoint !== false) {
      renderSnapDotsOnLine(h, tv, fl, sz, 'ab-snap-dot', which === 'A' ? '#f5a524' : '#38bdf8');
    } else {
      const layer = h.querySelector('.snap-dots-layer');
      if (layer) layer.replaceChildren();
    }
  });
}

(function setupABCursorDrag() {
  let pendingRaf = false;
  window.addEventListener('mousemove', (e) => {
    const d = S._abDrag;
    if (!d || !S.plotEl) return;
    if (typeof e.buttons === 'number' && (e.buttons & 1) === 0) {
      S._abDrag = null;
      return;
    }
    const px = e.clientX - d.rect.left;
    const rawT = pxToTimeInPlot(px, d.xOff, d.xLen, d.xMin, d.xMax);
    const tVal = maybeSnapTimeToData(rawT, S.lastSeries, { min: d.xMin, max: d.xMax });
    const prevT = d.which === 'A' ? S.cursorA : S.cursorB;
    if (tVal === prevT) return;
    if (d.which === 'A') S.cursorA = tVal;
    else S.cursorB = tVal;
    syncABOverlayPositions();
    updateABBar();

    if (pendingRaf) return;
    pendingRaf = true;
    requestAnimationFrame(() => {
      pendingRaf = false;
      if (!S._abDrag || !S.plotEl) return;
      const w = S._abDrag.which;
      const tv = w === 'A' ? S.cursorA : S.cursorB;
      syncABPlotlyShapes(w, tv);
    });
  });

  function finishABDrag() {
    if (!S._abDrag) return;
    const d = S._abDrag;
    S._abDrag = null;
    if (S.plotEl) {
      const cur = d.which === 'A' ? S.cursorA : S.cursorB;
      const tv = maybeSnapTimeToData(cur, S.lastSeries, { min: d.xMin, max: d.xMax });
      if (d.which === 'A') S.cursorA = tv;
      else S.cursorB = tv;
      syncABPlotlyShapes(d.which, tv);
      refreshABOverlays();
    }
  }
  window.addEventListener('mouseup', finishABDrag);
  window.addEventListener('blur', finishABDrag);
})();

if ($('btnMeasureAB')) $('btnMeasureAB').addEventListener('click', () => toggleABMode());
if ($('btnClearAB')) $('btnClearAB').addEventListener('click', clearABCursors);

function nearestTimeIndex(xs, targetT) {
  if (!xs || !xs.length || typeof targetT !== 'number' || !isFinite(targetT)) return -1;
  let lo = 0;
  let hi = xs.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] < targetT) lo = mid + 1;
    else hi = mid;
  }
  let idx = lo;
  if (idx > 0 && Math.abs(xs[idx - 1] - targetT) <= Math.abs(xs[idx] - targetT)) {
    idx = idx - 1;
  }
  // 跳过触发点处时间前向填充产生的重复占位时间戳，始终定位到前置真实有效行
  while (idx > 0 && xs[idx - 1] === xs[idx]) {
    idx -= 1;
  }
  return idx;
}

function sampleValueAtTime(xs, ys, targetT) {
  if (!xs || !ys || !xs.length || xs.length !== ys.length) return null;
  const idx = nearestTimeIndex(xs, targetT);
  if (idx < 0) return null;
  const v = ys[idx];
  return (v === null || v === undefined || !isFinite(v)) ? null : v;
}

/**
 * 纯函数：构造「竖线读数」悬浮标签数据模型。
 * 自动过滤隐藏曲线（c.hidden 或图例点击隐藏 legendonly），
 * 并对同子图同单位的可见曲线按顺序计算 (较第1条 ±Δy)。
 */
function buildHoverProbeModel(res, page, targetT, focusSubIdx, plotData) {
  if (!res || !Array.isArray(res.t) || !res.t.length || !page) return null;
  const idx = nearestTimeIndex(res.t, targetT);
  if (idx < 0) return null;
  const tVal = res.t[idx];
  const timeStr = (res.timeStrings && res.timeStrings[idx]) || '';

  const seriesMap = new Map();
  (res.series || []).forEach((s) => {
    if (s && s.ok && Array.isArray(s.values)) seriesMap.set(`${s.axis}|${s.key}`, s);
  });

  const subs = getSubplots(page);
  const allSubs = subs.length ? subs : [{ curves: [] }];
  const focusIdx = (allSubs.length > 1 && typeof page.focusSub === 'number'
    && page.focusSub >= 0 && page.focusSub < allSubs.length) ? page.focusSub : null;
  const effectiveSubs = focusIdx !== null ? [allSubs[focusIdx]] : allSubs;
  const targetSub = (typeof focusSubIdx === 'number' && focusSubIdx >= 0 && focusSubIdx < effectiveSubs.length)
    ? focusSubIdx : null;

  let traceIdx = 0;
  const rawRows = [];
  effectiveSubs.forEach((sp, sIdx) => {
    (sp.curves || []).forEach((c) => {
      const s = seriesMap.get(`${c.axis}|${c.key}`);
      if (!s) return;
      const color = COLORS[traceIdx % COLORS.length];
      const traceVis = (Array.isArray(plotData) && plotData[traceIdx]) ? plotData[traceIdx].visible : true;
      traceIdx += 1;
      if (c.hidden || traceVis === 'legendonly' || traceVis === false) return;
      if (targetSub !== null && sIdx !== targetSub) return;
      const v = s.values[idx];
      const val = (v === null || v === undefined || !isFinite(v)) ? null : v;
      rawRows.push({
        subIdx: sIdx,
        axis: s.axis,
        key: s.key,
        label: s.label,
        unit: s.unit || '',
        color,
        val,
      });
    });
  });

  if (!rawRows.length) return null;

  // 按 (子图, 单位) 分组计算「较第1条 ±Δy」
  const groupCounts = new Map();
  const groupFirst = new Map();
  rawRows.forEach((r) => {
    const gk = `${r.subIdx}|${String(r.unit || '').trim()}`;
    groupCounts.set(gk, (groupCounts.get(gk) || 0) + 1);
    if (!groupFirst.has(gk)) groupFirst.set(gk, r);
  });

  const rows = rawRows.map((r) => {
    const gk = `${r.subIdx}|${String(r.unit || '').trim()}`;
    const first = groupFirst.get(gk);
    const cnt = groupCounts.get(gk) || 0;
    const isPeer = cnt >= 2 && first && first !== r;
    const dyPeer = (isPeer && r.val !== null && first.val !== null) ? (r.val - first.val) : null;
    return {
      ...r,
      dyPeer,
    };
  });

  return {
    idx,
    t: tVal,
    timeStr,
    rows,
  };
}

function hideHoverProbe() {
  const probe = $('probe');
  if (probe) probe.hidden = true;
}

function renderHoverProbe(targetT, clientX, clientY, focusSubIdx) {
  const probe = $('probe');
  const host = $('plotHost');
  const probeOn = !($('chkProbe') && !$('chkProbe').checked);
  if (!probe || !host || !probeOn || !S.lastSeries || !S.pages[S.curPage]) {
    if (probe) probe.hidden = true;
    return;
  }
  const plotData = (S.plotEl && (S.plotEl.data || S.plotEl._fullData)) || null;
  const m = buildHoverProbeModel(S.lastSeries, S.pages[S.curPage], targetT, focusSubIdx, plotData);
  if (!m) {
    probe.hidden = true;
    return;
  }
  const timeHtml = m.timeStr ? `${esc(m.timeStr)} (${m.t.toFixed(3)}s)` : `${m.t.toFixed(3)}s`;
  const rowsHtml = m.rows.map((r) => {
    const valStr = r.val !== null ? fmt(r.val, 4) : '—';
    const unitStr = r.unit ? esc(r.unit) : '';
    const diffInner = r.dyPeer !== null
      ? `(较第1条 <b>${r.dyPeer >= 0 ? '+' : ''}${fmt(r.dyPeer, 4)}</b>)`
      : '';
    return `<div class="probe-row">`
      + `<span class="probe-dot" style="background:${r.color}"></span>`
      + `<span class="probe-name">${esc(axisLabel(r.axis) + ' ' + r.label)}</span>`
      + `<span class="probe-val">${valStr}</span>`
      + `<span class="probe-unit">${unitStr}</span>`
      + `<span class="probe-diff">${diffInner}</span>`
      + `</div>`;
  }).join('');

  probe.innerHTML = `<div class="probe-time">${timeHtml}</div><div class="probe-grid">${rowsHtml}</div>`;
  probe.hidden = false;

  if (typeof host.getBoundingClientRect === 'function' && typeof clientX === 'number' && typeof clientY === 'number') {
    const hRect = host.getBoundingClientRect();
    const xRel = clientX - hRect.left;
    const yRel = clientY - hRect.top;
    const pW = probe.offsetWidth || 240;
    const pH = probe.offsetHeight || (28 + m.rows.length * 20);
    const maxW = host.clientWidth || hRect.width || 800;
    const maxH = host.clientHeight || hRect.height || 500;
    const left = (xRel + 16 + pW > maxW - 8)
      ? Math.max(6, xRel - pW - 14)
      : Math.max(6, xRel + 16);
    const top = Math.max(6, Math.min(maxH - pH - 8, yRel - Math.round(pH * 0.4)));
    probe.style.left = Math.round(left) + 'px';
    probe.style.top = Math.round(top) + 'px';
  }
}

function computeABStats(res, page, tA, tB) {
  if (!res || !res.t || !res.t.length) return null;
  const hasA = typeof tA === 'number' && isFinite(tA);
  const hasB = typeof tB === 'number' && isFinite(tB);
  if (!hasA && !hasB) return null;
  const dt = (hasA && hasB) ? (tB - tA) : null;
  const seriesMap = new Map();
  (res.series || []).forEach((s) => {
    if (s.ok && s.values) seriesMap.set(`${s.axis}|${s.key}`, s);
  });
  const curves = [];
  getPageAllCurves(page).forEach((c) => {
    if (c.hidden) return;
    const s = seriesMap.get(`${c.axis}|${c.key}`);
    if (!s) return;
    const va = hasA ? sampleValueAtTime(res.t, s.values, tA) : null;
    const vb = hasB ? sampleValueAtTime(res.t, s.values, tB) : null;
    const dy = (va !== null && vb !== null) ? (vb - va) : null;
    curves.push({
      axis: c.axis, key: c.key, label: s.label, unit: s.unit || '',
      va, vb, dy,
    });
  });
  return { tA: hasA ? tA : null, tB: hasB ? tB : null, dt, dtMs: dt !== null ? dt * 1000 : null, curves };
}

function setABCursor(which, tVal) {
  if (typeof tVal !== 'number' || !isFinite(tVal)) return;
  const snapped = maybeSnapTimeToData(tVal, S.lastSeries, currentXRange());
  if (which === 'A') S.cursorA = snapped;
  else S.cursorB = snapped;
  syncABPlotlyShapes(which, snapped);
  refreshABOverlays();
}

function placeNextABCursor(tVal) {
  if (typeof tVal !== 'number' || !isFinite(tVal)) return;
  const snapped = maybeSnapTimeToData(tVal, S.lastSeries, currentXRange());
  if (S.cursorA === null || (S.cursorA !== null && S.cursorB !== null)) {
    S.cursorA = snapped;
    S.cursorB = null;
    syncABPlotlyShapes('A', snapped);
    syncABPlotlyShapes('B', null);
  } else {
    S.cursorB = snapped;
    syncABPlotlyShapes('B', snapped);
  }
  refreshABOverlays();
}

function updateABBar() {
  const bar = $('abBar');
  const clrBtn = $('btnClearAB');
  const hasAny = (typeof S.cursorA === 'number' && isFinite(S.cursorA))
    || (typeof S.cursorB === 'number' && isFinite(S.cursorB));
  if (clrBtn) clrBtn.hidden = !hasAny;
  if (!bar) return;
  if (!hasAny || !S.lastSeries) {
    bar.hidden = true;
    bar.replaceChildren();
    return;
  }
  const st = computeABStats(S.lastSeries, S.pages[S.curPage], S.cursorA, S.cursorB);
  if (!st) { bar.hidden = true; return; }
  const parts = [];
  if (st.tA !== null) parts.push(`<span class="ab-tag a">A: ${st.tA.toFixed(4)}s</span>`);
  if (st.tB !== null) parts.push(`<span class="ab-tag b">B: ${st.tB.toFixed(4)}s</span>`);
  if (st.dt !== null) {
    parts.push(`<span class="ab-tag dt">Δt = ${st.dt.toFixed(4)}s (${st.dtMs.toFixed(1)} ms)</span>`);
  }
  st.curves.slice(0, 5).forEach((c) => {
    const valStr = c.dy !== null
      ? `Δy=${c.dy >= 0 ? '+' : ''}${fmt(c.dy, 3)}${c.unit ? ' ' + esc(c.unit) : ''}`
      : (c.va !== null ? `A=${fmt(c.va, 3)}` : `B=${fmt(c.vb, 3)}`);
    parts.push(`<span class="ab-dy">${esc(axisLabel(c.axis) + c.label)}: <b>${valStr}</b></span>`);
  });
  bar.innerHTML = parts.join('');
  bar.hidden = false;
  if (S.lastSeries) renderStats(S.lastSeries);
}

/** 复位视图：恢复 Plotly 所有 X/Y 轴的全量自动范围 */
function fitView() {
  if (!S.plotEl) return;
  S.sharedXRange = null;
  const upd = { 'xaxis.autorange': true, 'yaxis.autorange': true };
  if (S.plotEl.layout) {
    Object.keys(S.plotEl.layout).forEach((k) => {
      if (/^(xaxis|yaxis)\d*$/.test(k)) {
        upd[k + '.autorange'] = true;
      }
    });
  }
  try {
    Plotly.relayout(S.plotEl, upd);
  } catch (e) {
    toast('复位失败：' + e.message, true);
  }
}
$('btnFit').addEventListener('click', fitView);

// 缩放历史前进/后退（基于 plotly_relayout 自建）
const elZoomBack = $('btnZoomBack');
const elZoomFwd = $('btnZoomFwd');
if (elZoomBack) elZoomBack.addEventListener('click', () => gotoHistory(S.histIdx - 1));
if (elZoomFwd) elZoomFwd.addEventListener('click', () => gotoHistory(S.histIdx + 1));

// 显示选项（全部即时在客户端重绘，无需重新请求后端）
[
  ['chkPoints', 'showPoints'],
  ['chkLegend', 'showLegend'],
  ['chkCrosshair', 'showCrosshair'],
  ['chkGrid', 'showGrid'],
  ['chkTrigger', 'showTrigger'],
  ['chkNorm', 'normalize'],
  ['chkMultiY', 'multiY'],
].forEach(([id, key]) => {
  const el = $(id);
  if (!el) return;
  el.addEventListener('change', () => {
    S[key] = el.checked;
    if (key === 'multiY' && el.checked && S.normalize) {
      S.normalize = false;
      if ($('chkNorm')) $('chkNorm').checked = false;
    } else if (key === 'normalize' && el.checked && S.multiY) {
      S.multiY = false;
      if ($('chkMultiY')) $('chkMultiY').checked = false;
    }
    const keepY = !(key === 'multiY' || key === 'normalize');
    redrawLocal(true, { keepY });
  });
});
const elProbe2 = $('chkProbe');
if (elProbe2) {
  elProbe2.addEventListener('change', () => redrawLocal(true));
}
const elSnapPts = $('chkSnapPoints');
if (elSnapPts) {
  elSnapPts.addEventListener('change', () => setSnapToPoint(elSnapPts.checked));
}

// 导出当前图为 PNG（走 Plotly 官方 toImage）
function exportPng() {
  if (!S.plotEl) { toast('当前没有可导出的图形', true); return; }
  const name = (S.overview && S.overview.fileName
    ? S.overview.fileName.replace(/\.[^.]+$/, '') : 'pitch')
    + '_page' + (S.curPage + 1);
  Plotly.downloadImage(S.plotEl, {
    format: 'png', filename: name, height: 900, width: 1600, scale: 2,
  }).then(() => toast('已导出 ' + name + '.png'))
    .catch((e) => toast('导出失败：' + e.message, true));
}
$('btnPng').addEventListener('click', exportPng);

// ============================================================
// 绘图区右键菜单
// ============================================================
(function setupContextMenu() {
  const menu = $('ctxMenu');
  const host = $('plotHost');
  if (!menu || !host) return;

  function hideMenu() { menu.hidden = true; }

  function buildItems() {
    const hasPlot = !!S.plotEl;
    const page = S.pages[S.curPage] || { curves: [] };
    const items = [
      { label: S.dragMode === 'zoom' ? '✓ 框选放大 (Z)' : '框选放大 (Z)',
        act: () => setDragMode('zoom') },
      { label: S.dragMode === 'pan' ? '✓ 平移拖拽 (P)' : '平移拖拽 (P)',
        act: () => setDragMode('pan') },
      { label: '复位视图 (R)', act: fitView, disabled: !hasPlot },
      { label: '自适应 Y 轴', act: autoRangeY, disabled: !hasPlot },
      { sep: true },
      { label: S.abMode ? '✓ 双游标测差 (M)' : '双游标测差 (M)',
        act: () => toggleABMode(), disabled: !hasPlot },
      { label: '设为光标 A',
        act: () => setABCursor('A', S._lastHoverT),
        disabled: !hasPlot || typeof S._lastHoverT !== 'number' },
      { label: '设为光标 B',
        act: () => setABCursor('B', S._lastHoverT),
        disabled: !hasPlot || typeof S._lastHoverT !== 'number' },
      { label: '清除 A/B 游标', act: clearABCursors,
        disabled: !(typeof S.cursorA === 'number' || typeof S.cursorB === 'number') },
      { sep: true },
      { label: '导出 PNG', act: exportPng, disabled: !hasPlot },
      { label: '清空当前页曲线', act: () => $('btnClear').click(), disabled: !getPageAllCurves(page).length },
    ];
    return items;
  }

  function setTreeExpandAll(expand) {
    if (!elTree) return;
    elTree.querySelectorAll('.axis-node').forEach((axNode) => {
      const h = axNode.querySelector('.axis-head');
      const gw = axNode.querySelector('.groups');
      if (h) h.classList.toggle('open', expand);
      if (gw) gw.style.display = expand ? 'block' : 'none';
    });
    elTree.querySelectorAll('.group-head').forEach((gh) => gh.classList.toggle('open', expand));
    elTree.querySelectorAll('.sig-list').forEach((sl) => sl.classList.toggle('open', expand));
    elTree.querySelectorAll('.word-caret').forEach((wc) => wc.classList.toggle('open', expand));
    elTree.querySelectorAll('.bit-children').forEach((bc) => bc.classList.toggle('open', expand));
  }

  function buildTreeItems(sigEl) {
    const hasTree = !!(S.signalTree && elTree && elTree.querySelector('.axis-node'));
    const items = [];
    if (sigEl && sigEl.dataset && sigEl.dataset.key) {
      const axNum = parseInt(sigEl.dataset.axis, 10);
      const axis = Number.isFinite(axNum) ? axNum : 0;
      const key = sigEl.dataset.key;
      const varName = key.endsWith('_raw') ? key.slice(0, -4) : key;
      const nmEl = sigEl.querySelector('.sig-name');
      const displayLabel = nmEl ? nmEl.textContent.trim() : '';
      const sigObj = (typeof findSig === 'function' ? findSig(axis, key) : null) || {
        axis, key, label: displayLabel || varName, unit: '',
      };
      items.push({
        label: '叠画到当前子图',
        act: () => addCurve({ axis, key, label: sigObj.label, unit: sigObj.unit }, false),
      });
      items.push({
        label: '新建页绘制',
        act: () => addCurve({ axis, key, label: sigObj.label, unit: sigObj.unit }, true),
      });
      if (axis > 0 && typeof findCounterpartCurves === 'function') {
        items.push({
          label: '一键三轴同绘',
          act: () => {
            const cs = findCounterpartCurves(key);
            if (cs.length) appendPageCurves(cs, false);
            else addCurve({ axis, key, label: sigObj.label, unit: sigObj.unit }, false);
          },
        });
      }
      items.push({ sep: true });
      items.push({
        label: '🔢 按位解析绘图…',
        disabled: typeof openBitParseModal !== 'function',
        act: () => openBitParseModal({
          axis,
          key,
          varName,
          displayLabel,
          fromUnmapped: false,
        }),
      });
      items.push({
        label: '复制变量名',
        act: async () => {
          try {
            await navigator.clipboard.writeText(varName);
            toast(`已复制：${varName}`);
          } catch (err) {
            toast('复制失败：' + err.message, true);
          }
        },
      });
      items.push({ sep: true });
    }
    items.push({ label: '展开全部', act: () => setTreeExpandAll(true), disabled: !hasTree });
    items.push({ label: '折叠全部', act: () => setTreeExpandAll(false), disabled: !hasTree });
    return items;
  }

  function showMenu(x, y, customItems) {
    menu.replaceChildren();
    (customItems || buildItems()).forEach((it) => {
      if (it.sep) {
        const d = document.createElement('div');
        d.className = 'ctx-sep';
        menu.appendChild(d);
        return;
      }
      const d = document.createElement('div');
      d.className = 'ctx-item' + (it.disabled ? ' disabled' : '');
      d.textContent = it.label;
      if (!it.disabled) {
        d.addEventListener('click', () => { hideMenu(); it.act(); });
      }
      menu.appendChild(d);
    });
    menu.hidden = false;
    // 先显示再量尺寸，避免超出视口
    const mw = menu.offsetWidth, mh = menu.offsetHeight;
    const left = Math.min(x, window.innerWidth - mw - 6);
    const top = Math.min(y, window.innerHeight - mh - 6);
    menu.style.left = Math.max(4, left) + 'px';
    menu.style.top = Math.max(4, top) + 'px';
  }

  host.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    S._rdrag = null;
    if (S._suppressCtx) { S._suppressCtx = false; return; }
    showMenu(e.clientX, e.clientY);
  });

  if (elTree) {
    elTree.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      const sigEl = e.target && e.target.closest ? e.target.closest('.sig-item') : null;
      showMenu(e.clientX, e.clientY, buildTreeItems(sigEl));
    });
  }

  // 点击别处 / Esc / 滚动 都关闭菜单
  document.addEventListener('click', (e) => {
    if (!menu.hidden && !menu.contains(e.target)) hideMenu();
  });
  document.addEventListener('contextmenu', (e) => {
    if (!menu.hidden && !host.contains(e.target) && !(elTree && elTree.contains(e.target))) hideMenu();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') hideMenu();
  });
  window.addEventListener('scroll', hideMenu, true);
  window.addEventListener('resize', hideMenu);
})();

// ============================================================
// 右键上下拖动缩放 Y 轴（短按右键仍弹出菜单）
// ============================================================
const ALIGNED_GRID_DIVS = 5;

function _cleanAxisFloat(v) {
  if (!isFinite(v) || Math.abs(v) < 1e-12) return 0;
  return Number(v.toPrecision(12));
}

function computeAlignedYAxis(lo, hi, nDiv = ALIGNED_GRID_DIVS) {
  if (!isFinite(lo) || !isFinite(hi)) return { min: 0, max: nDiv, tick0: 0, dtick: 1 };
  if (lo > hi) [lo, hi] = [hi, lo];
  if (hi - lo < 1e-12) {
    const pad = Math.max(Math.abs(lo) * 0.1, 0.5);
    lo -= pad;
    hi += pad;
  }
  const rawSpan = hi - lo;
  const rLo = lo - rawSpan * 0.04;
  const rHi = hi + rawSpan * 0.04;
  const rough = (rHi - rLo) / nDiv;
  const exp = Math.floor(Math.log10(Math.max(rough, 1e-12)));
  const mag = Math.pow(10, exp);
  const mults = [1, 2, 2.5, 5, 10, 20, 25, 50, 100];
  let bestStep = rough;
  let bestBase = rLo;
  let bestTop = rLo + nDiv * rough;
  for (let i = 0; i < mults.length; i++) {
    const step = mults[i] * mag;
    const base = Math.floor(rLo / step + 1e-9) * step;
    const top = base + nDiv * step;
    if (top >= rHi - 1e-9 * Math.max(1, Math.abs(step))) {
      bestStep = step;
      bestBase = base;
      bestTop = top;
      break;
    }
  }
  return {
    min: _cleanAxisFloat(bestBase),
    max: _cleanAxisFloat(bestTop),
    tick0: _cleanAxisFloat(bestBase),
    dtick: _cleanAxisFloat(bestStep),
  };
}

function computeRightDragYUpdates(axes, dy) {
  const factor = Math.exp(dy * 0.008);
  const upd = {};
  const isMulti = Array.isArray(axes) && axes.length > 1;
  (axes || []).forEach((ax) => {
    const [ny0, ny1] = zoomRangeAround(ax.y0, ax.y1, ax.anchor, factor);
    upd[ax.key + '.autorange'] = false;
    upd[ax.key + '.range'] = [ny0, ny1];
    if (isMulti && ny1 - ny0 > 1e-12) {
      upd[ax.key + '.tickmode'] = 'linear';
      upd[ax.key + '.tick0'] = _cleanAxisFloat(ny0);
      upd[ax.key + '.dtick'] = _cleanAxisFloat((ny1 - ny0) / ALIGNED_GRID_DIVS);
    }
  });
  return upd;
}

(function setupRightDragYZoom() {
  const host = $('plotHost');
  if (!host) return;
  let pendingRaf = false;
  let lastDy = 0;

  host.addEventListener('mousedown', (e) => {
    if (e.button !== 2 || !S.plotEl || !S.plotEl._fullLayout) return;
    if (typeof e.buttons === 'number' && (e.buttons & 2) === 0) return;
    const fl = S.plotEl._fullLayout;
    if (!fl._size || typeof S.plotEl.getBoundingClientRect !== 'function') return;
    const rect = S.plotEl.getBoundingClientRect();
    const py = e.clientY - rect.top;

    let baseKey = 'yaxis';
    let baseAx = fl.yaxis;
    Object.keys(fl).forEach((k) => {
      if (!/^yaxis\d*$/.test(k)) return;
      const ax = fl[k];
      if (!ax || ax.overlaying || typeof ax._offset !== 'number' || !ax._length) return;
      if (py >= ax._offset && py <= ax._offset + ax._length) {
        baseKey = k;
        baseAx = ax;
      }
    });
    if (!baseAx) return;
    const baseShort = baseKey === 'yaxis' ? 'y' : ('y' + baseKey.slice(5));
    const yOff = (typeof baseAx._offset === 'number') ? baseAx._offset : fl._size.t;
    const yLen = (typeof baseAx._length === 'number' && baseAx._length > 0)
      ? baseAx._length : fl._size.h;
    const yRatio = Math.min(1, Math.max(0, 1 - (py - yOff) / Math.max(1, yLen)));

    const axes = [];
    Object.keys(fl).forEach((k) => {
      if (!/^yaxis\d*$/.test(k)) return;
      const ax = fl[k];
      if (!ax || !Array.isArray(ax.range) || ax.range.length !== 2) return;
      if (k !== baseKey && ax.overlaying !== baseShort) return;
      const y0 = Math.min(ax.range[0], ax.range[1]);
      const y1 = Math.max(ax.range[0], ax.range[1]);
      if (!isFinite(y0) || !isFinite(y1)) return;
      axes.push({ key: k, y0, y1, anchor: y0 + (y1 - y0) * yRatio });
    });
    if (!axes.length) return;

    S._rdrag = { startX: e.clientX, startY: e.clientY, moved: false, axes };
    lastDy = 0;
    e.stopPropagation();
  });

  window.addEventListener('mousemove', (e) => {
    if (!S._rdrag || !S.plotEl) return;
    // 若右键已松开（例如鼠标在窗口外松开或菜单打断 mouseup），立刻结束拖拽防止失控自缩放
    if (typeof e.buttons === 'number' && (e.buttons & 2) === 0) {
      S._rdrag = null;
      return;
    }
    const dx = e.clientX - S._rdrag.startX;
    const dy = e.clientY - S._rdrag.startY;
    if (!S._rdrag.moved && Math.hypot(dx, dy) < 6) return;
    S._rdrag.moved = true;
    lastDy = dy;
    if ($('chkAutoY') && $('chkAutoY').checked) {
      $('chkAutoY').checked = false;
    }
    if (pendingRaf) return;
    pendingRaf = true;
    requestAnimationFrame(() => {
      pendingRaf = false;
      if (!S._rdrag || !S.plotEl) return;
      const upd = computeRightDragYUpdates(S._rdrag.axes, lastDy);
      try { Plotly.relayout(S.plotEl, upd); } catch (err) {}
    });
  });

  function cancelRightDrag() {
    S._rdrag = null;
  }

  window.addEventListener('mouseup', (e) => {
    if (!S._rdrag) return;
    if (e.button !== 2 && typeof e.buttons === 'number' && (e.buttons & 2) !== 0) return;
    const wasMoved = S._rdrag.moved;
    const axesSnap = S._rdrag.axes;
    S._rdrag = null;
    if (wasMoved) {
      if (S.plotEl && axesSnap) {
        try { Plotly.relayout(S.plotEl, computeRightDragYUpdates(axesSnap, lastDy)); } catch (err) {}
      }
      S._suppressCtx = true;
      setTimeout(() => { S._suppressCtx = false; }, 150);
    }
  });
  window.addEventListener('blur', cancelRightDrag);
  document.addEventListener('visibilitychange', cancelRightDrag);
})();

/** 计算某条曲线用于绘图的 Y 值（归一化模式下映射到 0~100，支持仅按当前窗口归一化） */
function getPlottedValues(s) {
  const vals = s.values || [];
  if (!S.normalize) return vals;
  const ts = S.lastSeries && Array.isArray(S.lastSeries.t) ? S.lastSeries.t : null;
  const xr = (S.normalizeWindow && ts && typeof currentXRange === 'function') ? currentXRange() : null;
  let mn = Infinity, mx = -Infinity;
  for (let i = 0; i < vals.length; i++) {
    if (xr && ts && (ts[i] < xr.min || ts[i] > xr.max)) continue;
    const v = vals[i];
    if (v === null || v === undefined || !isFinite(v)) continue;
    if (v < mn) mn = v;
    if (v > mx) mx = v;
  }
  if (!isFinite(mn) || !isFinite(mx)) return vals;
  const span = mx - mn;
  if (span < 1e-12) {
    return vals.map((v) => (v === null || v === undefined || !isFinite(v) ? null : 50));
  }
  return vals.map((v) => (v === null || v === undefined || !isFinite(v) ? null : ((v - mn) / span) * 100));
}

/**
 * 计算多 Y 轴布局的左右边距与 X 轴 domain，避免外侧空白过大或轴标题重叠。
 * 最外侧轴直接贴合 paper 边界（position 0 / 1），外侧轴刻度与单位落在 margin 内；
 * 内侧轴通过按画布像素换算的 domain 留出固定槽宽，不随画布变宽拉大空白。
 */
function computeMultiYGeometry(hostW, maxLocalY, hasYTitle) {
  const w = Math.max(360, hostW || 1200);
  const ml = (maxLocalY > 1 || hasYTitle) ? 48 : 36;
  const mr = maxLocalY >= 2 ? 58 : 16;
  const paperW = Math.max(240, w - ml - mr);
  const leftGapPx = 56;
  const rightGapPx = 60;
  const x0 = maxLocalY >= 4 ? Math.min(0.16, leftGapPx / paperW) : 0;
  const x1 = maxLocalY >= 3 ? (1 - Math.min(0.16, rightGapPx / paperW)) : 1;
  return {
    ml,
    mr,
    xDom: [Number(x0.toFixed(4)), Number(x1.toFixed(4))],
  };
}

function isBitValueArray(vals) {
  return Array.isArray(vals) && vals.length > 0
    && vals.every((v) => v === null || v === 0 || v === 1);
}

/**
 * 判断信号是否应以阶梯线 (hv) 绘制：
 * 包括状态/故障/控制字分组的 0/1 量、所有带 bit 序号/命名特征的位信号，以及各类心跳信号。
 */
function isStepBitSignal(s) {
  if (!s || !isBitValueArray(s.values)) return false;
  if (s.group === 'state' || s.group === 'fault' || s.group === 'ctrl') return true;
  if (typeof s.bit === 'number' && isFinite(s.bit)) return true;
  const key = s.key || '';
  const lbl = s.label || '';
  return /\.bit\d+(?:_|$)|_bit\d+(?:_|$)|Heartbeat/i.test(key)
    || /^bit\d+\b/i.test(lbl)
    || /心跳/.test(lbl);
}

/**
 * 为某个子图内各曲线分配局部 Y 轴编号（1, 2, 3, ...）。
 * 支持显式指定 c.yAxis，以及按信号单位/类型自动分组。
 */
function assignSubYAxes(curvesMeta, seriesByKey, multiY) {
  const assignments = [];
  const axisLabels = {};
  const groupToAxis = new Map();
  let nextAuto = 1;

  curvesMeta.forEach((c) => {
    const s = seriesByKey.get(`${c.axis}|${c.key}`);
    if (c.yAxis && c.yAxis >= 1) {
      const idx = Math.min(4, Math.max(1, Math.floor(c.yAxis)));
      assignments.push(idx);
      if (!axisLabels[idx]) {
        axisLabels[idx] = (s && s.unit) || c.unit || '';
      }
      if (idx >= nextAuto) nextAuto = idx + 1;
      return;
    }
    if (!multiY) {
      assignments.push(1);
      return;
    }
    const isBit = isStepBitSignal(s);
    const unit = (s && s.unit) || c.unit || '';
    const gKey = unit || (isBit ? '__bit__' : '__num__');
    if (!groupToAxis.has(gKey)) {
      const idx = Math.min(4, groupToAxis.size + 1);
      groupToAxis.set(gKey, idx);
      axisLabels[idx] = unit || (isBit ? '状态/故障' : '数值');
    }
    assignments.push(groupToAxis.get(gKey));
  });

  const maxAxis = assignments.length ? Math.max(...assignments) : 1;
  return { assignments, axisLabels, maxAxis };
}

/**
 * 仅按当前 X 轴可见范围重算所有 Y 轴范围（兼容多Y轴与多子图）。
 */
function autoRangeY() {
  if (!S.plotEl || !S.lastSeries) return;
  const t = S.lastSeries.t;
  if (!t || !t.length) return;
  const xr = (S.plotEl.layout && S.plotEl.layout.xaxis && S.plotEl.layout.xaxis.range) || null;
  const xMin = xr ? Math.min(xr[0], xr[1]) : t[0];
  const xMax = xr ? Math.max(xr[0], xr[1]) : t[t.length - 1];

  const updates = {};
  const data = Array.isArray(S.plotEl.data) ? S.plotEl.data : null;

  if (data && data.length) {
    const bounds = {};
    data.forEach((tr) => {
      if (tr.opacity === 0 || !Array.isArray(tr.y)) return;
      const yId = tr.yaxis || 'y';
      const layoutKey = yId === 'y' ? 'yaxis' : ('yaxis' + yId.slice(1));
      const xs = Array.isArray(tr.x) ? tr.x : t;
      const ys = tr.y;
      if (!bounds[layoutKey]) bounds[layoutKey] = { lo: Infinity, hi: -Infinity };
      const b = bounds[layoutKey];
      for (let i = 0; i < ys.length; i++) {
        const xv = xs[i];
        if (xv < xMin || xv > xMax) continue;
        const yv = ys[i];
        if (yv === null || yv === undefined || !isFinite(yv)) continue;
        if (yv < b.lo) b.lo = yv;
        if (yv > b.hi) b.hi = yv;
      }
    });
    const keys = Object.keys(bounds);
    const isMultiAxes = keys.length > 1;
    keys.forEach((k) => {
      let { lo, hi } = bounds[k];
      if (!isFinite(lo) || !isFinite(hi)) return;
      if (isMultiAxes) {
        const al = computeAlignedYAxis(lo, hi, ALIGNED_GRID_DIVS);
        updates[k + '.autorange'] = false;
        updates[k + '.range'] = [al.min, al.max];
        updates[k + '.tickmode'] = 'linear';
        updates[k + '.tick0'] = al.tick0;
        updates[k + '.dtick'] = al.dtick;
      } else {
        if (hi - lo < 1e-9) { lo -= 0.5; hi += 0.5; }
        const pad = (hi - lo) * 0.05;
        updates[k + '.range'] = [lo - pad, hi + pad];
      }
    });
  } else {
    let lo = Infinity, hi = -Infinity;
    S.lastSeries.series.forEach((s) => {
      if (!s.ok || !s.values) return;
      const ys = getPlottedValues(s);
      for (let i = 0; i < ys.length; i++) {
        const xv = t[i];
        if (xv < xMin || xv > xMax) continue;
        const yv = ys[i];
        if (yv === null || yv === undefined || !isFinite(yv)) continue;
        if (yv < lo) lo = yv;
        if (yv > hi) hi = yv;
      }
    });
    if (isFinite(lo) && isFinite(hi)) {
      if (hi - lo < 1e-9) { lo -= 0.5; hi += 0.5; }
      const pad = (hi - lo) * 0.05;
      updates['yaxis.range'] = [lo - pad, hi + pad];
    }
  }

  if (!Object.keys(updates).length) return;
  try {
    Plotly.relayout(S.plotEl, updates);
  } catch (e) { /* ignore */ }
}

// ============================================================
// 曲线管理
// ============================================================
function addCurve(curve, newPage) {
  if (newPage) {
    captureSharedXRange();
    S.pages.push(makePage([curve]));
    S.curPage = S.pages.length - 1;
    renderPages();
  } else {
    const page = S.pages[S.curPage];
    const sub = getActiveSubplot(page);
    const dup = sub.curves.some((c) => c.axis === curve.axis && c.key === curve.key);
    if (dup) { toast('该曲线已在当前子图中'); return; }
    sub.curves.push(curve);
    updateCurveCount();
  }
  redraw();
}

function removeCurve(axis, key, subIdx) {
  const page = S.pages[S.curPage];
  if (!page) return;
  const subs = getSubplots(page);
  if (typeof subIdx === 'number' && subs[subIdx]) {
    subs[subIdx].curves = subs[subIdx].curves.filter(
      (c) => !(c.axis === axis && c.key === key));
  } else {
    subs.forEach((sp) => {
      sp.curves = sp.curves.filter((c) => !(c.axis === axis && c.key === key));
    });
  }
  if (subs.length) page.curves = subs[0].curves;
  updateCurveCount();
  const remaining = getPageAllCurves(page);
  if (!remaining.length) {
    clearPlot();
    return;
  }
  const stillUsed = new Set(remaining.map((c) => `${c.axis}|${c.key}`));
  if (S.lastSeries && Array.isArray(S.lastSeries.series)) {
    S.lastSeries = Object.assign({}, S.lastSeries, {
      series: S.lastSeries.series.filter((s) => stillUsed.has(`${s.axis}|${s.key}`)),
    });
    redrawLocal(true);
    markPlotted();
  } else {
    redraw();
  }
}

function appendPageCurves(curves, newPage) {
  const list = Array.isArray(curves) ? curves : [];
  if (!list.length) return;
  if (newPage) {
    setPageCurves(list, true);
    return;
  }
  if (!S.pages.length) {
    S.pages = [makePage()];
    S.curPage = 0;
    renderPages();
  }
  const page = S.pages[S.curPage];
  const sub = getActiveSubplot(page);
  list.forEach((c) => {
    if (!sub.curves.some((x) => x.axis === c.axis && x.key === c.key)) {
      sub.curves.push(c);
    }
  });
  if ((page.activeSub || 0) === 0) page.curves = sub.curves;
  updateCurveCount();
  redraw();
}

function setPageCurves(curves, newPage) {
  if (newPage) {
    captureSharedXRange();
    S.pages.push(makePage(curves));
    S.curPage = S.pages.length - 1;
    renderPages();
  } else {
    const page = S.pages[S.curPage];
    const sub = getActiveSubplot(page);
    sub.curves = curves;
    if ((page.activeSub || 0) === 0) page.curves = sub.curves;
    updateCurveCount();
  }
  redraw();
}

// ============================================================
// 绘图（Plotly）
// ============================================================
function clearPlot() {
  const host = $('plotHost');
  const probe = $('probe');
  const hasFile = !!S.sessionId;
  host.innerHTML = `<div class="empty" id="emptyGuide">
    <div class="empty-card">
      <div class="empty-icon">📈</div>
      <div class="empty-title">${hasFile ? '当前页暂无曲线' : '暂无波形数据'}</div>
      <div class="empty-desc">${hasFile
        ? '双击左侧信号作图（Ctrl+双击=新页面），或点击左下角快捷按钮 / 右上角「模板」。'
        : '拖入 <code>.sec</code> Buffer 或 <code>.csv</code> 解密宽表到此处，或点击下方按钮打开文件；已有数据时双击左侧信号即可作图。'}</div>
      ${hasFile ? '' : `<div class="empty-actions">
        <label class="btn primary" for="fileInput" id="btnEmptyOpen">📂 选择 .sec / .csv 文件</label>
      </div>`}
    </div>
  </div>`;
  if (probe) host.appendChild(probe);
  if (S.plotEl) { try { Plotly.purge(S.plotEl); } catch (e) {} S.plotEl = null; }
  $('statsTable').querySelector('tbody').replaceChildren();
  const cntStats = $('tabCntStats');
  if (cntStats) { cntStats.textContent = ''; cntStats.hidden = true; }
  const sh = $('statsHint');
  if (sh) sh.textContent = '';
  S.cursorA = null;
  S.cursorB = null;
  hideHoverProbe();
  updateABBar();
  updateCurveCount();
  updateWinSpan();
  markPlotted();
  if (typeof syncEventTimelineWindow === 'function') syncEventTimelineWindow();
}

function markPlotted() {
  S.plottedKeys.clear();
  S.pages.forEach((p) => getPageAllCurves(p).forEach((c) => {
    S.plottedKeys.add(c.axis + '|' + c.key);
  }));
  elTree.querySelectorAll('.sig-item').forEach((it) => {
    const k = it.dataset.axis + '|' + it.dataset.key;
    it.classList.toggle('plotted', S.plottedKeys.has(k));
  });
  if (S.filterCat === 'plotted') applyFilter();
}

// 取数请求序号：防止并发请求让遮罩状态错乱
let _redrawSeq = 0;

async function redraw(explicitXR) {
  const page = S.pages[S.curPage];
  const allCurves = getPageAllCurves(page);
  if (!page || !allCurves.length) { clearPlot(); return; }
  if (!S.sessionId) return;

  const uniqKeys = [];
  const seen = new Set();
  allCurves.forEach((c) => {
    const id = `${c.axis}|${c.key}`;
    if (!seen.has(id)) {
      seen.add(id);
      uniqKeys.push({ axis: c.axis, key: c.key });
    }
  });

  const reqFileId = S.activeFileId;
  const reqSid = S.sessionId;
  const seq = ++_redrawSeq;
  if (S._redrawAbortCtrl) {
    try { S._redrawAbortCtrl.abort(); } catch (e) {}
    S._redrawAbortCtrl = null;
  }
  const reqCtrl = (typeof AbortController === 'function') ? new AbortController() : null;
  S._redrawAbortCtrl = reqCtrl;
  showOverlay('正在取数…');

  // 安全性：无论发生什么，最多 45 秒后强制关闭遮罩
  const watchdog = setTimeout(() => {
    if (seq === _redrawSeq) {
      hideOverlay();
      toast('取数超时，请检查后端服务是否仍在运行', true);
    }
  }, 45000);

  try {
    const body = {
      sessionId: reqSid,
      keys: uniqKeys,
      maxPoints: DEFAULT_MAX_POINTS,
    };
    if (explicitXR && isFinite(explicitXR.min) && isFinite(explicitXR.max) && explicitXR.max > explicitXR.min) {
      body.tMin = explicitXR.min;
      body.tMax = explicitXR.max;
    }
    const res = await apiWithTimeout('/api/series', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: reqCtrl ? reqCtrl.signal : undefined,
    }, 40000);

    const rec = reqFileId && S.files ? S.files.find((f) => f.id === reqFileId) : null;
    if (rec && !(body.tMin !== undefined && body.tMax !== undefined)) rec.lastSeries = res;

    // 若期间用户又发起了新的 redraw 或已切换到其他文件，不覆盖当前画布
    if (seq !== _redrawSeq || reqFileId !== S.activeFileId) return;

    S._lastFetchedXR = (body.tMin !== undefined && body.tMax !== undefined)
      ? { min: body.tMin, max: body.tMax } : null;
    S.lastSeries = res;
    drawPlot(res, page, explicitXR);
    renderStats(res, explicitXR);
    markPlotted();
  } catch (err) {
    if (err && err.name === 'CancelledError') return;
    if (err && /会话不存在|已过期/.test(err.message || '') && reqFileId && S.files) {
      const rec = S.files.find((f) => f.id === reqFileId);
      if (rec) {
        rec.expired = true;
        if (typeof renderFileTabs === 'function') renderFileTabs();
      }
    }
    if (seq === _redrawSeq && reqFileId === S.activeFileId) {
      toast('取数失败：' + err.message, true);
    }
  } finally {
    clearTimeout(watchdog);
    if (S._redrawAbortCtrl === reqCtrl) S._redrawAbortCtrl = null;
    if (seq === _redrawSeq) hideOverlay();
  }
}

/**
 * 带超时的 fetch：后端卡死或无响应时不会永久挂起；支持外部 AbortSignal 主动取消
 */
async function apiWithTimeout(url, opts, timeoutMs) {
  const ctrl = new AbortController();
  let timedOut = false;
  let extCancelled = false;
  const extSig = opts && opts.signal;
  const onExtAbort = () => { extCancelled = true; ctrl.abort(); };
  if (extSig) {
    if (extSig.aborted) {
      const ce = new Error('请求已取消');
      ce.name = 'CancelledError';
      throw ce;
    }
    if (typeof extSig.addEventListener === 'function') {
      extSig.addEventListener('abort', onExtAbort, { once: true });
    }
  }
  const timer = setTimeout(() => { timedOut = true; ctrl.abort(); }, timeoutMs || 30000);
  try {
    const r = await fetch(url, Object.assign({}, opts, { signal: ctrl.signal }));
    if (!r.ok) {
      let msg = r.statusText || ('HTTP ' + r.status);
      try {
        const j = await r.json();
        if (j && j.detail) msg = j.detail;
      } catch (e) { /* ignore */ }
      throw new Error(msg);
    }
    return await r.json();
  } catch (e) {
    if (extCancelled) {
      const ce = new Error('请求已取消');
      ce.name = 'CancelledError';
      throw ce;
    }
    if (e.name === 'AbortError' || timedOut) {
      throw new Error('请求超时（后端无响应）');
    }
    if (e instanceof TypeError) {
      throw new Error('无法连接后端服务，请确认 web.bat 仍在运行');
    }
    throw e;
  } finally {
    clearTimeout(timer);
    if (extSig && typeof extSig.removeEventListener === 'function') {
      extSig.removeEventListener('abort', onExtAbort);
    }
  }
}

/** 当前 X 轴可见范围（供右键"按 X 自适应 Y"等使用） */
function currentXRange() {
  if (!S.plotEl) return null;
  const ax = S.plotEl.layout && S.plotEl.layout.xaxis;
  const rg = ax && ax.range;
  if (rg && rg.length === 2) {
    return { min: Math.min(rg[0], rg[1]), max: Math.max(rg[0], rg[1]) };
  }
  const t = S.lastSeries && S.lastSeries.t;
  if (!t || !t.length) return null;
  return { min: t[0], max: t[t.length - 1] };
}

function getPlotTheme() {
  const docTheme = (typeof document !== 'undefined' && document.documentElement && document.documentElement.dataset)
    ? document.documentElement.dataset.theme : '';
  const isLight = (S.theme || docTheme || 'light') === 'light';
  if (isLight) {
    return {
      plotBg: '#ffffff',
      fontColor: '#475569',
      gridColor: '#cbd5e1',
      minorGridColor: '#e2e8f0',
      lineColor: '#94a3b8',
      legendColor: '#1e293b',
      legendBg: 'rgba(255,255,255,0.88)',
      legendBorder: '#cbd5e1',
      hoverBg: '#ffffff',
      hoverBorder: '#cbd5e1',
      hoverColor: '#0f172a',
      annBg: 'rgba(255,255,255,0.88)',
      annAct: '#2563eb',
      annDim: '#64748b',
      annBorderAct: '#2563eb',
      annBorderDim: '#cbd5e1',
      trigBg: 'rgba(255,251,235,0.92)',
      faultBg: 'rgba(254,242,242,0.94)',
      faultText: '#b91c1c',
      abBg: 'rgba(255,255,255,0.92)',
      markerLine: '#0f172a',
    };
  }
  return {
    plotBg: 'rgba(0,0,0,0)',
    fontColor: '#8b98a5',
    gridColor: '#2c3744',
    minorGridColor: '#1f2732',
    lineColor: '#3a4654',
    legendColor: '#c9d1d9',
    legendBg: 'rgba(15,20,25,0.72)',
    legendBorder: '#2a3540',
    hoverBg: '#1b232b',
    hoverBorder: '#2a3540',
    hoverColor: '#e6edf3',
    annBg: 'rgba(15,20,25,0.78)',
    annAct: '#7fb3ff',
    annDim: '#7d8b99',
    annBorderAct: '#2f81f7',
    annBorderDim: '#2a3540',
    trigBg: 'rgba(15,20,25,0.75)',
    faultBg: 'rgba(26,18,22,0.88)',
    faultText: '#ffd6d6',
    abBg: 'rgba(15,20,25,0.85)',
    markerLine: '#ffffff',
  };
}

function drawPlot(res, page, explicitXR, explicitYR, keepHist) {
  const host = $('plotHost');
  const probe = $('probe');
  // 保留探针节点，清掉旧图
  if (S.plotEl) { try { Plotly.purge(S.plotEl); } catch (e) {} S.plotEl = null; }
  Array.prototype.slice.call(host.children).forEach((ch) => {
    if (ch !== probe) host.removeChild(ch);
  });

  const plotDiv = document.createElement('div');
  plotDiv.className = 'plot-canvas';
  host.appendChild(plotDiv);

  const t = res.t;
  const showPoints = !!S.showPoints;
  const showVLine = S.showCrosshair !== false;
  const showGrid = S.showGrid !== false;
  const showTrigger = S.showTrigger !== false;
  const normalize = !!S.normalize;
  const multiY = !!S.multiY;
  const width = parseFloat($('selWidth').value) || 1.5;

  const seriesMap = new Map();
  res.series.forEach((s) => {
    if (s.ok && s.values) seriesMap.set(`${s.axis}|${s.key}`, s);
  });

  const subs = getSubplots(page);
  const allSubs = subs.length ? subs : [{ curves: [] }];
  const focusIdx = (allSubs.length > 1 && typeof page.focusSub === 'number'
    && page.focusSub >= 0 && page.focusSub < allSubs.length) ? page.focusSub : null;
  const effectiveSubs = focusIdx !== null ? [allSubs[focusIdx]] : allSubs;
  const nSub = effectiveSubs.length;

  const pt = getPlotTheme();
  const traces = [];
  const shapes = [];
  const annotations = [];
  const evTargets = [];
  S._subTitleAnnIdx = {};
  let colorIdx = 0;
  let globalYIdx = 1;
  let globalMaxLocalY = 1;

  const showLeg = S.showLegend !== false;
  const layout = {
    margin: { l: 36, r: 16, t: nSub > 1 ? 12 : (showLeg ? 6 : 10), b: 38 },
    paper_bgcolor: 'rgba(0,0,0,0)',
    plot_bgcolor: pt.plotBg,
    font: { color: pt.fontColor, size: 11, family: 'ui-monospace, Consolas, monospace' },
    shapes: shapes,
    annotations: annotations,
    showlegend: showLeg,
    hovermode: 'x unified',
    hoverlabel: { bgcolor: pt.hoverBg, bordercolor: pt.hoverBorder,
                  font: { size: 11, color: pt.hoverColor } },
    dragmode: S.dragMode || 'pan',
  };
  if (nSub === 1) {
    layout.legend = {
      orientation: 'h', x: 0, y: 1.0, xanchor: 'left', yanchor: 'bottom',
      font: { size: 10.5 }, bgcolor: 'rgba(0,0,0,0)',
    };
  }

  if (nSub >= 3) {
    layout.height = Math.max(host.clientHeight || 500, nSub * 230);
  }

  const gap = nSub > 1 ? Math.min(0.055, 0.25 / nSub) : 0;
  const subH = nSub > 1 ? (1 - gap * (nSub - 1)) / nSub : 1;

  function makeYAxisSpec(extra) {
    return Object.assign({
      showgrid: showGrid,
      gridcolor: pt.gridColor,
      nticks: 10,
      minor: {
        nticks: 4,
        showgrid: showGrid,
        gridcolor: pt.minorGridColor,
      },
      zerolinecolor: pt.lineColor,
      linecolor: pt.lineColor,
      tickfont: { size: 10 },
      autorange: true,
      showspikes: false,
    }, extra || {});
  }

  const subAxesInfo = effectiveSubs.map((sp, subIdx) => {
    const curvesMeta = (sp.curves && sp.curves.length)
      ? sp.curves
      : (subIdx === 0 && nSub === 1 && focusIdx === null ? res.series.filter((s) => s.ok).map((s) => ({
          axis: s.axis, key: s.key, label: s.label, unit: s.unit,
        })) : []);
    const info = assignSubYAxes(curvesMeta, seriesMap, multiY);
    if (info.maxAxis > globalMaxLocalY) globalMaxLocalY = info.maxAxis;
    return { sp, subIdx, curvesMeta, info };
  });

  const yGeom = computeMultiYGeometry(host && host.clientWidth, globalMaxLocalY, normalize);
  layout.margin.l = yGeom.ml;
  layout.margin.r = yGeom.mr;
  const globalXDom = yGeom.xDom;
  S._multiYMax = globalMaxLocalY;

  subAxesInfo.forEach(({ sp, subIdx, curvesMeta, info }) => {
    const { assignments, axisLabels, maxAxis } = info;
    const yTop = nSub > 1 ? 1 - subIdx * (subH + gap) : 1;
    const yBot = nSub > 1 ? Math.max(0, yTop - subH) : 0;
    const legendKey = subIdx === 0 ? 'legend' : ('legend' + (subIdx + 1));
    if (nSub > 1) {
      layout[legendKey] = {
        orientation: 'h',
        x: globalXDom[1] - 0.005, y: Math.max(yBot, yTop - 0.004),
        xanchor: 'right', yanchor: 'top',
        font: { size: 10, color: pt.legendColor },
        bgcolor: pt.legendBg,
        bordercolor: pt.legendBorder,
        borderwidth: 1,
        tracegroupgap: 4,
      };
    }

    const xPlotlyId = subIdx === 0 ? 'x' : ('x' + (subIdx + 1));
    const xLayoutKey = subIdx === 0 ? 'xaxis' : ('xaxis' + (subIdx + 1));
    const xDom = globalXDom;

    const xSpec = {
      showgrid: showGrid,
      gridcolor: pt.gridColor,
      nticks: 14,
      minor: {
        nticks: 5,
        showgrid: showGrid,
        gridcolor: pt.minorGridColor,
      },
      zerolinecolor: pt.lineColor,
      linecolor: pt.lineColor,
      tickfont: { size: 10 },
      autorange: true,
      showspikes: false,
    };
    const initXR = explicitXR || (S.syncX && S.sharedXRange ? S.sharedXRange : null);
    if (subIdx === 0 && initXR && isFinite(initXR.min) && isFinite(initXR.max)) {
      xSpec.autorange = false;
      xSpec.range = [initXR.min, initXR.max];
    }
    if (xDom[0] !== 0 || xDom[1] !== 1) xSpec.domain = xDom;
    if (subIdx > 0) xSpec.matches = 'x';
    if (subIdx === nSub - 1) {
      xSpec.title = { text: '相对时间 (s)', font: { size: 11 } };
      xSpec.showticklabels = true;
    } else {
      xSpec.showticklabels = false;
    }

    const baseYNum = globalYIdx++;
    const baseYId = baseYNum === 1 ? 'y' : ('y' + baseYNum);
    const baseYKey = baseYNum === 1 ? 'yaxis' : ('yaxis' + baseYNum);

    if (nSub > 1) {
      xSpec.anchor = baseYId;
    }
    layout[xLayoutKey] = xSpec;

    // 分配本子图各局部 Y 轴对应的全局 Plotly Y 轴
    const localToGlobalY = { 1: { id: baseYId, key: baseYKey } };
    const localColors = {};

    curvesMeta.forEach((c, idx) => {
      const ly = assignments[idx] || 1;
      if (!localColors[ly]) {
        localColors[ly] = COLORS[(colorIdx + idx) % COLORS.length];
      }
    });

    const y1Extra = {
      title: normalize
        ? { text: '归一化 (%)', standoff: 6, font: { size: 11 } }
        : (maxAxis > 1 && axisLabels[1]
            ? { text: axisLabels[1], standoff: 6, font: { size: 10.5, color: localColors[1] || pt.fontColor } }
            : undefined),
    };
    if (maxAxis > 1 && localColors[1]) {
      y1Extra.tickfont = { size: 10, color: localColors[1] };
    }
    if (nSub > 1) {
      y1Extra.domain = [yBot, yTop];
      y1Extra.anchor = xPlotlyId;
    }
    layout[baseYKey] = makeYAxisSpec(y1Extra);
    if (explicitYR && explicitYR[baseYKey]) {
      layout[baseYKey].autorange = false;
      layout[baseYKey].range = explicitYR[baseYKey].slice();
    }

    for (let ly = 2; ly <= maxAxis; ly++) {
      const gyNum = globalYIdx++;
      const gyId = 'y' + gyNum;
      const gyKey = 'yaxis' + gyNum;
      localToGlobalY[ly] = { id: gyId, key: gyKey };
      const col = localColors[ly] || pt.fontColor;
      const axSpec = {
        overlaying: baseYId,
        side: ly % 2 === 0 ? 'right' : 'left',
        showgrid: false,
        zeroline: false,
        tickfont: { size: 10, color: col },
        title: axisLabels[ly] ? { text: axisLabels[ly], standoff: 6, font: { size: 10.5, color: col } } : undefined,
      };
      if (ly === 2) {
        axSpec.anchor = xPlotlyId;
      } else if (ly === 3) {
        axSpec.anchor = 'free';
        axSpec.position = 1;
      } else {
        axSpec.anchor = 'free';
        axSpec.position = 0;
      }
      layout[gyKey] = makeYAxisSpec(axSpec);
      if (explicitYR && explicitYR[gyKey]) {
        layout[gyKey].autorange = false;
        layout[gyKey].range = explicitYR[gyKey].slice();
      }
    }

    let subHasTrace = false;
    const axisBounds = {};
    curvesMeta.forEach((c, idx) => {
      const s = seriesMap.get(`${c.axis}|${c.key}`);
      if (!s) return;
      subHasTrace = true;
      const color = COLORS[colorIdx % COLORS.length];
      colorIdx += 1;
      const step = isStepBitSignal(s);
      const yVals = getPlottedValues(s);
      const ly = assignments[idx] || 1;
      const gy = localToGlobalY[ly] || localToGlobalY[1];
      if (maxAxis > 1 && !normalize && !c.hidden) {
        if (!axisBounds[gy.key]) axisBounds[gy.key] = { lo: Infinity, hi: -Infinity };
        const ab = axisBounds[gy.key];
        const rxMin = (initXR && isFinite(initXR.min)) ? Math.min(initXR.min, initXR.max) : -Infinity;
        const rxMax = (initXR && isFinite(initXR.max)) ? Math.max(initXR.min, initXR.max) : Infinity;
        for (let i = 0; i < yVals.length; i++) {
          const xv = t[i];
          if (xv < rxMin || xv > rxMax) continue;
          const yv = yVals[i];
          if (yv === null || yv === undefined || !isFinite(yv)) continue;
          if (yv < ab.lo) ab.lo = yv;
          if (yv > ab.hi) ab.hi = yv;
        }
      }

      const useWebGL = (typeof window !== 'undefined' && typeof document !== 'undefined')
        && (((res.series && res.series.length) || 1) * t.length > 12000);
      const trace = {
        x: t,
        y: yVals,
        type: useWebGL ? 'scattergl' : 'scatter',
        mode: showPoints ? 'lines+markers' : 'lines',
        visible: c.hidden ? 'legendonly' : true,
        name: `${axisLabel(s.axis)} ${s.label}` + (s.unit ? ` [${s.unit}]` : ''),
        line: {
          color: color,
          width: width,
          shape: step ? 'hv' : 'linear',
        },
        marker: { size: 5, color: color, symbol: step ? 'square' : 'circle' },
        connectgaps: true,
      };
      if (nSub > 1) {
        trace.xaxis = xPlotlyId;
        trace.yaxis = gy.id;
        trace.legend = legendKey;
      } else if (gy.id !== 'y') {
        trace.yaxis = gy.id;
      }
      const sigTitle = (nSub > 1 ? `[图${subIdx + 1}] ` : '')
        + `${axisLabel(s.axis)} ${s.label}`;
      if (normalize) {
        trace.customdata = s.values;
        trace.hovertemplate = `${sigTitle}：%{customdata:.4g}${s.unit ? ' ' + s.unit : ''} (%{y:.1f}%)<extra></extra>`;
      } else {
        trace.hovertemplate = `${sigTitle}：%{y}${s.unit ? ' ' + s.unit : ''}<extra></extra>`;
      }
      if (S.eventMarker && (
        (S.eventMarker.targets && S.eventMarker.targets.some((mt) => mt.axis === s.axis && mt.key === s.key))
        || (S.eventMarker.axis === s.axis && S.eventMarker.signal === s.key)
      )) {
        evTargets.push({ xPlotlyId, yId: gy.id, yVals, legendKey });
      }
      traces.push(trace);
    });

    if (maxAxis > 1 && !normalize) {
      Object.keys(axisBounds).forEach((gyKey) => {
        if (explicitYR && explicitYR[gyKey]) return;
        const ab = axisBounds[gyKey];
        if (!isFinite(ab.lo) || !isFinite(ab.hi) || !layout[gyKey]) return;
        const al = computeAlignedYAxis(ab.lo, ab.hi, ALIGNED_GRID_DIVS);
        layout[gyKey].autorange = false;
        layout[gyKey].range = [al.min, al.max];
        layout[gyKey].tickmode = 'linear';
        layout[gyKey].tick0 = al.tick0;
        layout[gyKey].dtick = al.dtick;
      });
    }

    if (!subHasTrace && t && t.length) {
      traces.push({
        x: [t[0], t[t.length - 1]],
        y: [0, 0],
        type: 'scatter',
        mode: 'lines',
        opacity: 0,
        hoverinfo: 'skip',
        showlegend: false,
        xaxis: xPlotlyId,
        yaxis: baseYId,
      });
    }

    if (nSub > 1) {
      const isAct = subIdx === (page.activeSub || 0);
      S._subTitleAnnIdx[subIdx] = annotations.length;
      annotations.push({
        x: globalXDom[0] + 0.005, y: yTop, xref: 'paper', yref: 'paper',
        text: isAct ? `★ 子图${subIdx + 1}（当前）` : `子图${subIdx + 1}`,
        showarrow: false, xanchor: 'left', yanchor: 'top',
        font: { size: 10.5, color: isAct ? pt.annAct : pt.annDim },
        bgcolor: pt.annBg,
        bordercolor: isAct ? pt.annBorderAct : pt.annBorderDim,
        borderwidth: 1, borderpad: 2,
      });
    }
  });

  const trigT = S.overview && S.overview.meta && S.overview.meta.triggerTime;
  if (showTrigger && typeof trigT === 'number' && isFinite(trigT)) {
    shapes.push({
      type: 'line',
      xref: 'x', yref: 'paper',
      x0: trigT, x1: trigT, y0: 0, y1: 1,
      line: { color: '#f5a524', width: 1.5, dash: 'dash' },
    });
    annotations.push({
      x: trigT, y: 1, xref: 'x', yref: 'paper',
      text: '触发点', showarrow: false,
      xanchor: 'left', yanchor: 'top', xshift: 4, yshift: -2,
      font: { size: 10, color: '#f5a524' },
      bgcolor: pt.trigBg,
    });
  }

  // 事件发生时刻标记（竖线 + 曲线上的高亮标记点）
  if (S.eventMarker && typeof S.eventMarker.t === 'number' && isFinite(S.eventMarker.t)) {
    const evT = S.eventMarker.t;
    const evTxt = `${S.eventMarker.code || '事件'} @ ${evT.toFixed(3)}s`;
    shapes.push({
      type: 'line',
      xref: 'x', yref: 'paper',
      x0: evT, x1: evT, y0: 0, y1: 1,
      line: { color: '#ff6b6b', width: 1.5, dash: 'dot' },
    });
    if (evTargets.length) {
      evTargets.forEach((tg) => {
        const yAtEv = sampleValueAtTime(t, tg.yVals, evT);
        if (yAtEv === null) return;
        const mTrace = {
          x: [evT],
          y: [yAtEv],
          type: 'scatter',
          mode: 'markers',
          marker: {
            symbol: 'diamond', size: 11, color: '#ff6b6b',
            line: { color: pt.markerLine, width: 1.5 },
          },
          showlegend: false,
          hoverinfo: 'skip',
        };
        if (nSub > 1) {
          mTrace.xaxis = tg.xPlotlyId;
          mTrace.yaxis = tg.yId;
        } else if (tg.yId !== 'y') {
          mTrace.yaxis = tg.yId;
        }
        traces.push(mTrace);
        annotations.push({
          x: evT,
          y: yAtEv,
          xref: nSub > 1 ? tg.xPlotlyId : 'x',
          yref: tg.yId,
          text: `📍 ${evTxt}`,
          showarrow: true,
          arrowhead: 2,
          arrowsize: 1,
          arrowwidth: 1.5,
          arrowcolor: '#ff6b6b',
          ax: 18,
          ay: -28,
          font: { size: 10.5, color: pt.faultText },
          bgcolor: pt.faultBg,
          bordercolor: '#ff6b6b',
          borderwidth: 1,
          borderpad: 3,
        });
      });
    } else {
      annotations.push({
        x: evT, y: 0.92, xref: 'x', yref: 'paper',
        text: `📍 ${evTxt}`, showarrow: false,
        xanchor: 'left', yanchor: 'top', xshift: 4,
        font: { size: 10.5, color: pt.faultText },
        bgcolor: pt.faultBg,
        bordercolor: '#ff6b6b', borderwidth: 1, borderpad: 3,
      });
    }
  }

  // A/B 双游标竖线
  S._abMeta = {};
  [
    ['A', S.cursorA, '#f5a524'],
    ['B', S.cursorB, '#38bdf8'],
  ].forEach(([lbl, tv, col]) => {
    if (typeof tv !== 'number' || !isFinite(tv)) return;
    const shapeIdx = shapes.length;
    shapes.push({
      type: 'line', xref: 'x', yref: 'paper',
      x0: tv, x1: tv, y0: 0, y1: 1,
      line: { color: col, width: 1.5, dash: 'dot' },
    });
    const annIdx = annotations.length;
    annotations.push({
      x: tv, y: 0.98, xref: 'x', yref: 'paper',
      text: lbl, showarrow: false,
      xanchor: 'center', yanchor: 'top',
      font: { size: 10.5, color: col },
      bgcolor: pt.abBg,
      bordercolor: col, borderwidth: 1, borderpad: 2,
    });
    S._abMeta[lbl] = { shapeIdx, annIdx };
  });

  // 数值探针：保留 Plotly hovermode:'x unified' 驱动拾取，同时隐藏其原生 .hoverlayer
  // 改由 #probe 统一呈现精确数值、较基准 Δy 与多曲线偏差
  const probeOn = !($('chkProbe') && !$('chkProbe').checked);
  if (host && host.classList) host.classList.toggle('custom-probe', probeOn);
  if (probeOn) {
    layout.hovermode = 'x unified';
  } else {
    layout.hovermode = false;
  }
  if (probe) probe.hidden = true;

  if (typeof applyPlotExtras === 'function') {
    applyPlotExtras(traces, shapes, annotations, layout, pt, nSub);
  }

  const plotCfg = allSubs.length > 1
    ? Object.assign({}, PLOTLY_CONFIG, { doubleClick: false })
    : PLOTLY_CONFIG;
  Plotly.newPlot(plotDiv, traces, layout, plotCfg);

  if (focusIdx !== null) {
    const floatExit = document.createElement('button');
    floatExit.type = 'button';
    floatExit.className = 'sub-focus-float';
    floatExit.id = 'btnExitSubFocusFloat';
    floatExit.textContent = `⤢ 退出全屏 (子图${focusIdx + 1})`;
    floatExit.title = '恢复显示全部子图 (双击画布或按 Esc 也可退出)';
    floatExit.addEventListener('click', (ev) => {
      ev.stopPropagation();
      exitSubplotFocus();
    });
    host.appendChild(floatExit);
  }

  const vGuide = document.createElement('div');
  vGuide.className = 'vline-guide';
  vGuide.hidden = true;
  host.appendChild(vGuide);

  ['A', 'B'].forEach((w) => {
    const h = document.createElement('div');
    h.id = 'abHandle' + w;
    h.className = 'ab-cursor-handle ' + w.toLowerCase();
    h.hidden = true;
    h.title = `左右拖动移动光标 ${w}`;
    h.innerHTML = `<div class="ab-cursor-line"></div><div class="ab-cursor-pill">${w}</div>`;
    h.addEventListener('mousedown', (e) => {
      if (e.button !== 0 || !S.plotEl || !S.plotEl._fullLayout) return;
      e.preventDefault();
      e.stopPropagation();
      const fl = S.plotEl._fullLayout;
      const sz = fl._size || { l: 0, w: 1 };
      const xOff = (typeof fl.xaxis._offset === 'number') ? fl.xaxis._offset : sz.l;
      const xLen = (typeof fl.xaxis._length === 'number' && fl.xaxis._length > 0) ? fl.xaxis._length : sz.w;
      const xr = currentXRange() || { min: t[0], max: t[t.length - 1] };
      const rect = typeof S.plotEl.getBoundingClientRect === 'function'
        ? S.plotEl.getBoundingClientRect() : { left: 0 };
      vGuide.hidden = true;
      S._abDrag = {
        which: w, rect, xOff, xLen, xMin: xr.min, xMax: xr.max,
      };
    });
    host.appendChild(h);
  });

  S.plotEl = (typeof plotDiv.on === 'function')
    ? plotDiv
    : (plotDiv.querySelector('.js-plotly-plot') || host.querySelector('.js-plotly-plot'));

  // 光标时间显示 + 1px 细竖线 + 自定义差值标签 + 缩放历史 + 多子图点击激活
  if (S.plotEl) {
    let lastClientX = null;
    let lastClientY = null;
    let lastHoverSnappedT = null;
    let lastPlotlyClickTs = 0;
    let abClickOrigin = null;
    const pickSubIdxAtY = (yRel) => {
      if (nSub <= 1 || !S.plotEl || !S.plotEl._fullLayout || !S.plotEl._fullLayout._size) return 0;
      const fl = S.plotEl._fullLayout;
      const sz = fl._size;
      const yPaper = 1 - ((yRel - sz.t) / Math.max(1, sz.h));
      for (let si = 0; si < nSub; si++) {
        const yName = si === 0 ? 'yaxis' : ('yaxis' + (si + 1));
        const dom = fl[yName] && fl[yName].domain;
        if (dom && yPaper >= dom[0] - 0.02 && yPaper <= dom[1] + 0.02) return si;
      }
      return 0;
    };

    const positionHoverGuide = (guideT, fl) => {
      if (!showVLine) { vGuide.hidden = true; return; }
      if (!fl || !fl._size || !fl.xaxis) { vGuide.hidden = true; return; }
      const sz = fl._size;
      const xOff = (typeof fl.xaxis._offset === 'number') ? fl.xaxis._offset : sz.l;
      const xLen = (typeof fl.xaxis._length === 'number' && fl.xaxis._length > 0) ? fl.xaxis._length : sz.w;
      let pxLocal = null;
      if (typeof fl.xaxis.l2p === 'function') {
        pxLocal = xOff + fl.xaxis.l2p(guideT);
      } else {
        const xr = currentXRange();
        if (xr && xr.max > xr.min) pxLocal = xOff + ((guideT - xr.min) / (xr.max - xr.min)) * xLen;
      }
      if (pxLocal === null || !isFinite(pxLocal) || pxLocal < xOff - 2 || pxLocal > xOff + xLen + 2) {
        vGuide.hidden = true;
        return;
      }
      vGuide.style.left = Math.round(pxLocal + (S.plotEl.offsetLeft || 0)) + 'px';
      vGuide.style.top = (sz.t + (S.plotEl.offsetTop || 0)) + 'px';
      vGuide.style.height = sz.h + 'px';
      vGuide.hidden = false;
      if (S.snapToPoint !== false) {
        if (guideT !== lastHoverSnappedT) {
          lastHoverSnappedT = guideT;
          renderSnapDotsOnLine(vGuide, guideT, fl, sz, 'vline-snap-dot', '#2f81f7');
        }
      } else {
        lastHoverSnappedT = null;
        const layer = vGuide.querySelector('.snap-dots-layer');
        if (layer) layer.replaceChildren();
      }
    };

    S.plotEl.on('plotly_hover', (ev) => {
      if (S._abDrag) return;
      const pt = ev.points && ev.points[0];
      if (!pt) return;
      if (S.snapToPoint === false && lastClientX !== null && S.plotEl._fullLayout) {
        // 关闭吸附时以 mousemove 的自由光标坐标为准，避免被 pt.x 拉回数据点
        return;
      }
      let targetT = pt.x;
      if (typeof pt.x === 'number' && isFinite(pt.x)) {
        targetT = maybeSnapTimeToData(pt.x, S.lastSeries, currentXRange());
        S._lastHoverT = targetT;
        updateStatsLiveValues(targetT);
      }
      if (S.plotEl._fullLayout) {
        positionHoverGuide(targetT, S.plotEl._fullLayout);
      } else if (showVLine && pt.xaxis && typeof pt.xaxis.l2p === 'function'
          && typeof pt.xaxis._offset === 'number') {
        const px = pt.xaxis._offset + pt.xaxis.l2p(targetT) + (S.plotEl.offsetLeft || 0);
        vGuide.style.left = Math.round(px) + 'px';
        vGuide.hidden = false;
      }
      let hSub = null;
      if (nSub > 1 && pt.data && pt.data.xaxis) {
        const ax = pt.data.xaxis;
        hSub = ax === 'x' ? 0 : (parseInt(ax.slice(1), 10) - 1);
      }
      const cx = (ev.event && typeof ev.event.clientX === 'number') ? ev.event.clientX : lastClientX;
      const cy = (ev.event && typeof ev.event.clientY === 'number') ? ev.event.clientY : lastClientY;
      renderHoverProbe(targetT, cx, cy, hSub);
    });

    if (typeof S.plotEl.addEventListener === 'function') {
      S.plotEl.addEventListener('mousedown', (ev) => {
        if (ev.button === 0 && S.abMode) abClickOrigin = { x: ev.clientX, y: ev.clientY };
        else abClickOrigin = null;
      });
      S.plotEl.addEventListener('click', (ev) => {
        if (!S.abMode || !abClickOrigin) return;
        const origin = abClickOrigin;
        abClickOrigin = null;
        if (Date.now() - lastPlotlyClickTs <= 60) return;
        if (Math.hypot(ev.clientX - origin.x, ev.clientY - origin.y) > 4) return;
        const fl = S.plotEl._fullLayout;
        if (!fl || !fl._size || !fl.xaxis || typeof S.plotEl.getBoundingClientRect !== 'function') return;
        const rect = S.plotEl.getBoundingClientRect();
        const xOff = (typeof fl.xaxis._offset === 'number') ? fl.xaxis._offset : fl._size.l;
        const xLen = (typeof fl.xaxis._length === 'number' && fl.xaxis._length > 0) ? fl.xaxis._length : fl._size.w;
        const xRel = ev.clientX - rect.left;
        if (xRel < xOff || xRel > xOff + xLen) return;
        const xr = currentXRange() || { min: t[0], max: t[t.length - 1] };
        const rawT = (typeof fl.xaxis.p2d === 'function')
          ? fl.xaxis.p2d(xRel - xOff)
          : pxToTimeInPlot(xRel, xOff, xLen, xr.min, xr.max);
        if (typeof rawT === 'number' && isFinite(rawT)) {
          placeNextABCursor(rawT);
        }
      });
      S.plotEl.addEventListener('mousemove', (ev) => {
        if (S._abDrag) { vGuide.hidden = true; return; }
        lastClientX = ev.clientX;
        lastClientY = ev.clientY;
        const fl = S.plotEl._fullLayout;
        if (!fl || !fl._size || typeof S.plotEl.getBoundingClientRect !== 'function') {
          if (!showVLine) vGuide.hidden = true;
          return;
        }
        const rect = S.plotEl.getBoundingClientRect();
        const xRel = ev.clientX - rect.left;
        const yRel = ev.clientY - rect.top;
        const xOff = (fl.xaxis && typeof fl.xaxis._offset === 'number') ? fl.xaxis._offset : fl._size.l;
        const xLen = (fl.xaxis && typeof fl.xaxis._length === 'number' && fl.xaxis._length > 0)
          ? fl.xaxis._length : fl._size.w;
        if (xRel >= xOff && xRel <= xOff + xLen) {
          let rawT = null;
          if (fl.xaxis && typeof fl.xaxis.p2d === 'function') {
            rawT = fl.xaxis.p2d(xRel - xOff);
          } else {
            const xr = currentXRange();
            if (xr) rawT = pxToTimeInPlot(xRel, xOff, xLen, xr.min, xr.max);
          }
          if (typeof rawT === 'number' && isFinite(rawT)) {
            const targetT = maybeSnapTimeToData(rawT, S.lastSeries, currentXRange());
            S._lastHoverT = targetT;
            updateStatsLiveValues(targetT);
            renderHoverProbe(targetT, ev.clientX, ev.clientY, pickSubIdxAtY(yRel));
            positionHoverGuide(targetT, fl);
          }
        } else {
          vGuide.hidden = true;
          hideHoverProbe();
        }
      });
      S.plotEl.addEventListener('mouseleave', () => {
        lastClientX = null;
        lastClientY = null;
        lastHoverSnappedT = null;
        vGuide.hidden = true;
        hideHoverProbe();
      });
      S.plotEl.addEventListener('wheel', handlePlotWheel, { passive: false, capture: true });
    }

    // 仅在单子图且多Y轴时由 fitView 补齐全部轴复位（单图交由 Plotly doubleClick:'reset'）
    S.plotEl.on('plotly_doubleclick', () => {
      if (allSubs.length === 1 && globalMaxLocalY > 1) {
        setTimeout(fitView, 0);
      }
    });

    // 缩放历史：Plotly 每次缩放/复位都会触发 plotly_relayout
    S.plotEl.on('plotly_relayout', (ev) => {
      onPlotRelayout(ev);
      syncABOverlayPositions();
    });
    S.plotEl.on('plotly_afterplot', () => {
      syncABOverlayPositions();
      if (typeof syncEventTimelineWindow === 'function') syncEventTimelineWindow();
    });
    S.plotEl.on('plotly_restyle', () => {
      lastHoverSnappedT = null;
      syncABOverlayPositions();
      if (lastClientX !== null && typeof S._lastHoverT === 'number' && isFinite(S._lastHoverT)) {
        renderHoverProbe(S._lastHoverT, lastClientX, lastClientY, null);
      }
    });

    S.plotEl.on('plotly_click', (ev) => {
      const pt = ev.points && ev.points[0];
      if (!pt) return;
      if (S.abMode && typeof pt.x === 'number' && isFinite(pt.x)) {
        lastPlotlyClickTs = Date.now();
        let clickT = pt.x;
        if (S.snapToPoint === false && ev.event && typeof ev.event.clientX === 'number'
            && S.plotEl._fullLayout && S.plotEl._fullLayout.xaxis
            && typeof S.plotEl.getBoundingClientRect === 'function') {
          const fl = S.plotEl._fullLayout;
          const xOff = (typeof fl.xaxis._offset === 'number') ? fl.xaxis._offset : (fl._size ? fl._size.l : 0);
          const xRel = ev.event.clientX - S.plotEl.getBoundingClientRect().left;
          if (typeof fl.xaxis.p2d === 'function') {
            const freeT = fl.xaxis.p2d(xRel - xOff);
            if (typeof freeT === 'number' && isFinite(freeT)) clickT = freeT;
          }
        }
        placeNextABCursor(clickT);
        return;
      }
      if (nSub > 1 && pt.data) {
        const ax = pt.data.xaxis || 'x';
        const subIdx = ax === 'x' ? 0 : (parseInt(ax.slice(1), 10) - 1);
        if (subIdx >= 0 && subIdx < nSub && page.activeSub !== subIdx) {
          page.activeSub = subIdx;
          renderSubplotsBar();
          updateActiveSubplotBadge(page);
        }
      }
    });

    // 初始化历史基线（仅非局部刷新时重置，保留缩放前进/后退栈）
    if (!keepHist) histReset(t[0], t[t.length - 1]);
    schedulePlotResize();
    const curXR = explicitXR || (S.syncX && S.sharedXRange && isFinite(S.sharedXRange.min) && isFinite(S.sharedXRange.max) ? S.sharedXRange : null);
    if (curXR) {
      updateWinSpan(curXR.min, curXR.max);
      if (!explicitYR && $('chkAutoY') && $('chkAutoY').checked) autoRangeY();
    } else {
      updateWinSpan(t[0], t[t.length - 1]);
    }
    updateABBar();
    syncABOverlayPositions();
    setTimeout(syncABOverlayPositions, 0);
  }
}

// ============================================================
// 缩放历史（Plotly 版）
// ============================================================
// Plotly 没有内置历史栈，这里基于 plotly_relayout 事件自行维护。
// 算法全部抽成纯函数，便于在无浏览器环境下断言。

S.history = [];
S.histIdx = -1;
S._histLock = false;

/**
 * 历史栈推进（纯函数）。
 * 返回 {hist, idx}；相同范围不重复入栈，超出 limit 丢弃最旧记录。
 */
function historyPushPure(hist, idx, min, max, limit) {
  const cur = hist[idx];
  if (cur && Math.abs(cur.min - min) < 1e-9 && Math.abs(cur.max - max) < 1e-9) {
    return { hist: hist, idx: idx };
  }
  let nh = hist.slice(0, idx + 1);   // 截断"前进"分支
  nh.push({ min: min, max: max });
  if (limit && nh.length > limit) nh = nh.slice(nh.length - limit);
  return { hist: nh, idx: nh.length - 1 };
}

/**
 * 从 plotly_relayout 的变更对象中解析出 X 轴范围（纯函数）。
 * Plotly 会给出 xaxis.range[0] / xaxis.range[1]，
 * 复位时给出 xaxis.autorange:true —— 此时用 fullRange 兜底。
 * 返回 {min,max} 或 null（该事件与 X 范围无关）。
 */
function parseRelayoutRange(ev, fullMin, fullMax) {
  if (!ev) return null;
  const keys = Object.keys(ev);
  for (let i = 0; i < keys.length; i++) {
    const k = keys[i];
    const mAuto = k.match(/^xaxis(\d*)\.autorange$/);
    if (mAuto && ev[k] === true) {
      return { min: fullMin, max: fullMax };
    }
    const mArr = k.match(/^xaxis(\d*)\.range$/);
    if (mArr && Array.isArray(ev[k]) && ev[k].length === 2
        && typeof ev[k][0] === 'number' && typeof ev[k][1] === 'number') {
      return { min: Math.min(ev[k][0], ev[k][1]), max: Math.max(ev[k][0], ev[k][1]) };
    }
    const mR0 = k.match(/^xaxis(\d*)\.range\[0\]$/);
    if (mR0) {
      const pfx = 'xaxis' + mR0[1];
      const a = ev[pfx + '.range[0]'];
      const b = ev[pfx + '.range[1]'];
      if (typeof a === 'number' && typeof b === 'number') {
        return { min: Math.min(a, b), max: Math.max(a, b) };
      }
    }
  }
  return null;
}

/** 用全量范围重置历史（每次新建图形时调用） */
function histReset(min, max) {
  S.history = [];
  S.histIdx = -1;
  S._histLock = false;
  histPush(min, max);
}

function histPush(min, max) {
  if (S._histLock) return;
  const r = historyPushPure(S.history, S.histIdx, min, max, 50);
  S.history = r.hist;
  S.histIdx = r.idx;
  updateHistButtons();
  updateWinSpan(min, max);
}

function updateHistButtons() {
  const b = $('btnZoomBack');
  const f = $('btnZoomFwd');
  if (b) b.disabled = S.histIdx <= 0;
  if (f) f.disabled = S.histIdx < 0 || S.histIdx >= S.history.length - 1;
}

function gotoHistory(i) {
  if (!S.plotEl || i < 0 || i >= S.history.length) return;
  S.histIdx = i;
  const h = S.history[i];
  if (S.syncX) S.sharedXRange = { min: h.min, max: h.max };
  S._histLock = true;      // 避免回放时又触发入栈
  try {
    Plotly.relayout(S.plotEl, { 'xaxis.range': [h.min, h.max] });
  } finally {
    // relayout 是异步的，但事件同步触发；这里直接解锁更稳妥
    setTimeout(() => { S._histLock = false; }, 0);
  }
  updateHistButtons();
  updateWinSpan(h.min, h.max);
}

/** plotly_relayout 回调：把新的 X 范围记入历史，并在开启「自动Y」时自适应 Y 轴 */
function onPlotRelayout(ev) {
  const t = S.lastSeries && S.lastSeries.t;
  if (!t || !t.length) return;
  const r = parseRelayoutRange(ev, t[0], t[t.length - 1]);
  if (!r) return;                    // 非 X 范围变更（如仅改 y）忽略
  if (S.syncX) {
    S.sharedXRange = (ev && ev['xaxis.autorange']) ? null : { min: r.min, max: r.max };
  }
  histPush(r.min, r.max);
  updateWinSpan(r.min, r.max);
  if ($('chkAutoY') && $('chkAutoY').checked && !(ev && ev['yaxis.autorange'])) {
    autoRangeY();
  }
  if (S.statsWindowOnly && S.lastSeries) {
    renderStats(S.lastSeries, r);
  }
  if (typeof syncEventTimelineWindow === 'function') syncEventTimelineWindow();
  scheduleZoomHighResRefetch(r, ev);
}

/** 大文件降采样状态下，缩放到局部时间窗时防抖重拉该区间高分辨率数据 */
function scheduleZoomHighResRefetch(r, ev) {
  if (typeof fetch !== 'function' || !S.sessionId || !S.lastSeries) return;
  const nTotal = S.lastSeries.nTotal || 0;
  const nPoints = S.lastSeries.nPoints || 0;
  const isReset = !!(ev && ev['xaxis.autorange']);
  if (nTotal <= nPoints && !S._lastFetchedXR) return;
  if (S._zoomRefetchTimer) {
    clearTimeout(S._zoomRefetchTimer);
    S._zoomRefetchTimer = null;
  }
  const fullMin = (S.overview && S.overview.meta && typeof S.overview.meta.tMin === 'number')
    ? S.overview.meta.tMin : S.lastSeries.t[0];
  const fullMax = (S.overview && S.overview.meta && typeof S.overview.meta.tMax === 'number')
    ? S.overview.meta.tMax : S.lastSeries.t[S.lastSeries.t.length - 1];
  const fullSpan = Math.max(1e-6, fullMax - fullMin);
  const reqSpan = Math.max(0, r.max - r.min);
  const targetXR = (isReset || reqSpan >= fullSpan * 0.92) ? null : { min: r.min, max: r.max };
  if (!targetXR && !S._lastFetchedXR) return;
  if (targetXR && S._lastFetchedXR
      && Math.abs(targetXR.min - S._lastFetchedXR.min) < fullSpan * 0.005
      && Math.abs(targetXR.max - S._lastFetchedXR.max) < fullSpan * 0.005) {
    return;
  }
  S._zoomRefetchTimer = setTimeout(async () => {
    S._zoomRefetchTimer = null;
    const page = S.pages[S.curPage];
    const allCurves = getPageAllCurves(page);
    if (!page || !allCurves.length || !S.sessionId) return;
    const uniqKeys = [];
    const seen = new Set();
    allCurves.forEach((c) => {
      const id = `${c.axis}|${c.key}`;
      if (!seen.has(id)) {
        seen.add(id);
        uniqKeys.push({ axis: c.axis, key: c.key });
      }
    });
    const reqSid = S.sessionId;
    const reqFileId = S.activeFileId;
    const body = { sessionId: reqSid, keys: uniqKeys, maxPoints: DEFAULT_MAX_POINTS };
    if (targetXR) {
      body.tMin = targetXR.min;
      body.tMax = targetXR.max;
    }
    try {
      const res = await apiWithTimeout('/api/series', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }, 25000);
      if (reqSid !== S.sessionId || reqFileId !== S.activeFileId) return;
      S._lastFetchedXR = targetXR;
      S.lastSeries = res;
      drawPlot(res, page, targetXR, null, true);
      if (S.statsWindowOnly) renderStats(res, targetXR);
    } catch (_e) { /* 静默忽略局部重采样失败，保留现有视图 */ }
  }, 260);
}

/** 计算指定时间窗 [xMin, xMax] 内的曲线统计指标（纯函数） */
function computeSeriesStatsInWindow(values, ts, xMin, xMax) {
  if (!values || !ts || values.length !== ts.length) return null;
  let n = 0, sum = 0, sumSq = 0, mn = Infinity, mx = -Infinity;
  for (let i = 0; i < values.length; i++) {
    const tv = ts[i];
    if (tv < xMin || tv > xMax) continue;
    const v = values[i];
    if (v === null || v === undefined || !isFinite(v)) continue;
    n += 1;
    sum += v;
    sumSq += v * v;
    if (v < mn) mn = v;
    if (v > mx) mx = v;
  }
  if (!n) return { mean: NaN, max: NaN, min: NaN, std: NaN, rms: NaN, n: 0 };
  const mean = sum / n;
  const meanSq = sumSq / n;
  const variance = Math.max(0, meanSq - mean * mean);
  return { mean, max: mx, min: mn, std: Math.sqrt(variance), rms: Math.sqrt(meanSq), n };
}

function moveCurveToSub(axis, key, fromSubIdx, toSubIdx) {
  const page = S.pages[S.curPage];
  if (!page) return;
  const subs = getSubplots(page);
  if (!subs[fromSubIdx] || !subs[toSubIdx] || fromSubIdx === toSubIdx) return;
  const idx = (subs[fromSubIdx].curves || []).findIndex(
    (c) => c.axis === axis && c.key === key);
  if (idx < 0) return;
  const [item] = subs[fromSubIdx].curves.splice(idx, 1);
  if (!subs[toSubIdx].curves) subs[toSubIdx].curves = [];
  if (!subs[toSubIdx].curves.some((c) => c.axis === axis && c.key === key)) {
    subs[toSubIdx].curves.push(item);
  }
  page.curves = subs[0].curves;
  redrawLocal(true);
}

(function setupStatsWindowToggle() {
  const chkWin = $('chkStatsWindow');
  if (chkWin) {
    chkWin.addEventListener('change', () => {
      S.statsWindowOnly = !!chkWin.checked;
      if (S.lastSeries) renderStats(S.lastSeries);
    });
  }
})();

function updateStatsLiveValues(tVal) {
  const res = S.lastSeries;
  const tb = $('statsTable') && $('statsTable').querySelector('tbody');
  if (!res || !res.t || !res.t.length || !tb) return;
  const seriesMap = new Map();
  (res.series || []).forEach((s) => {
    if (s.ok && s.values) seriesMap.set(`${s.axis}|${s.key}`, s);
  });
  tb.querySelectorAll('tr').forEach((tr) => {
    const td = tr.querySelector('td[data-col="live"]');
    if (!td) return;
    const s = seriesMap.get(`${tr.dataset.axis}|${tr.dataset.key}`);
    if (!s) { td.textContent = '—'; return; }
    const v = sampleValueAtTime(res.t, s.values, tVal);
    td.textContent = (v !== null) ? fmt(v, 4) : '—';
  });
}

function renderStats(res, explicitRange) {
  const tb = $('statsTable').querySelector('tbody');
  tb.replaceChildren();
  const page = S.pages[S.curPage];
  const subs = getSubplots(page);
  const allCnt = getPageAllCurves(page).length;
  const cntStats = $('tabCntStats');
  if (cntStats) {
    cntStats.textContent = allCnt ? String(allCnt) : '';
    cntStats.hidden = !allCnt;
  }
  const seriesMap = new Map();
  res.series.forEach((s) => {
    if (s.ok) seriesMap.set(`${s.axis}|${s.key}`, s);
  });

  const xr = (S.statsWindowOnly && res.t && res.t.length)
    ? (explicitRange || currentXRange() || { min: res.t[0], max: res.t[res.t.length - 1] })
    : null;
  const hasHover = typeof S._lastHoverT === 'number' && isFinite(S._lastHoverT);
  const hasA = typeof S.cursorA === 'number' && isFinite(S.cursorA);
  const hasB = typeof S.cursorB === 'number' && isFinite(S.cursorB);
  const dX = (hasA && hasB) ? (S.cursorB - S.cursorA) : null;

  const rows = [];
  if (subs.length && subs.some((sp) => sp.curves && sp.curves.length)) {
    subs.forEach((sp, subIdx) => {
      const { assignments } = assignSubYAxes(sp.curves || [], seriesMap, !!S.multiY);
      (sp.curves || []).forEach((c, idx) => {
        const s = seriesMap.get(`${c.axis}|${c.key}`);
        if (s) rows.push({ s, c, subIdx, yAx: assignments[idx] || 1 });
      });
    });
  } else {
    const { assignments } = assignSubYAxes(
      res.series.filter((s) => s.ok).map((s) => ({ axis: s.axis, key: s.key, unit: s.unit })),
      seriesMap, !!S.multiY);
    res.series.forEach((s, idx) => {
      if (s.ok) rows.push({ s, c: null, subIdx: 0, yAx: assignments[idx] || 1 });
    });
  }

  let colorIdx = 0;
  rows.forEach(({ s, c, subIdx, yAx }) => {
    const color = COLORS[colorIdx % COLORS.length];
    colorIdx += 1;
    const st = xr
      ? (computeSeriesStatsInWindow(s.values, res.t, xr.min, xr.max) || s.stats)
      : s.stats;
    if (!st) return;

    const vLive = (hasHover && res.t && res.t.length)
      ? sampleValueAtTime(res.t, s.values, S._lastHoverT) : null;
    const vA = (hasA && res.t && res.t.length)
      ? sampleValueAtTime(res.t, s.values, S.cursorA) : null;
    const vB = (hasB && res.t && res.t.length)
      ? sampleValueAtTime(res.t, s.values, S.cursorB) : null;
    const dY = (vA !== null && vB !== null) ? (vB - vA) : null;
    const dYdX = (dY !== null && dX !== null && Math.abs(dX) > 1e-12)
      ? (dY / dX) : null;

    const tr = document.createElement('tr');
    tr.dataset.axis = s.axis;
    tr.dataset.key = s.key;
    if (c && c.hidden) tr.classList.add('curve-hidden');
    const subTag = subs.length > 1
      ? `<span class="stat-sub" title="点击切换到下一个子图">图${subIdx + 1}</span>` : '';
    const isHid = !!(c && c.hidden);
    tr.innerHTML = `
      <td><span class="stat-dot" style="background:${color}"></span>${subTag}${esc(axisLabel(s.axis) + ' ' + s.label)}</td>
      <td>${esc(s.unit || '')}</td>
      <td><select class="stat-y-sel" title="指定该曲线使用的Y轴">
        <option value="1"${yAx === 1 ? ' selected' : ''}>Y1</option>
        <option value="2"${yAx === 2 ? ' selected' : ''}>Y2</option>
        <option value="3"${yAx === 3 ? ' selected' : ''}>Y3</option>
        <option value="4"${yAx === 4 ? ' selected' : ''}>Y4</option>
      </select></td>
      <td data-col="live">${vLive !== null ? fmt(vLive, 4) : '—'}</td>
      <td>${vA !== null ? fmt(vA, 4) : '—'}</td>
      <td>${vB !== null ? fmt(vB, 4) : '—'}</td>
      <td>${dX !== null ? fmt(dX, 4) : '—'}</td>
      <td>${dY !== null ? ((dY >= 0 ? '+' : '') + fmt(dY, 4)) : '—'}</td>
      <td>${dYdX !== null ? fmt(dYdX, 4) : '—'}</td>
      <td>${fmt(st.mean, 4)}</td>
      <td>${fmt(st.max, 4)}</td>
      <td>${fmt(st.min, 4)}</td>
      <td>${fmt(st.std, 4)}</td>
      <td>${fmt(st.rms, 4)}</td>
      <td>${st.n}</td>
      <td><button type="button" class="stat-solo" title="独显此曲线（点击再次恢复全部显示）">◎</button><button type="button" class="stat-eye${isHid ? ' off' : ''}" title="${isHid ? '显示该曲线' : '临时隐藏该曲线'}">${isHid ? '🙈' : '👁'}</button><button type="button" class="stat-del" title="从当前子图移除该曲线">✕</button></td>`;
    const soloBtn = tr.querySelector('.stat-solo');
    if (soloBtn && c) {
      soloBtn.addEventListener('click', () => {
        const allCs = getPageAllCurves(page);
        const othersHidden = allCs.every((x) => (x.axis === c.axis && x.key === c.key) || !!x.hidden);
        if (othersHidden && !c.hidden) {
          allCs.forEach((x) => { x.hidden = false; });
        } else {
          allCs.forEach((x) => { x.hidden = !(x.axis === c.axis && x.key === c.key); });
        }
        redrawLocal(true);
      });
    }
    const subBadge = tr.querySelector('.stat-sub');
    if (subBadge && subs.length > 1) {
      subBadge.addEventListener('click', () => {
        moveCurveToSub(s.axis, s.key, subIdx, (subIdx + 1) % subs.length);
      });
    }
    const ySel = tr.querySelector('.stat-y-sel');
    if (ySel) {
      ySel.addEventListener('change', () => {
        if (c) {
          c.yAxis = parseInt(ySel.value, 10) || 1;
          redrawLocal(true, { keepY: false });
        }
      });
    }
    const eyeBtn = tr.querySelector('.stat-eye');
    if (eyeBtn && c) {
      eyeBtn.addEventListener('click', () => {
        c.hidden = !c.hidden;
        redrawLocal(true);
      });
    }
    const delBtn = tr.querySelector('.stat-del');
    if (delBtn) {
      delBtn.addEventListener('click', () => removeCurve(s.axis, s.key, subIdx));
    }
    tb.appendChild(tr);
  });
}

