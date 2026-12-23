'use strict';

/* ============================================================
   SPOT 增强功能模块 (extras.js)
   - 导出菜单（原始宽表 / 当前窗 CSV / 事件清单 / HTML 报告 / 复制 PNG）
   - 偏好持久化（显示设置、触发半宽、窗口归一化）
   - 快捷键速查 / 文件切换 / 上一条与下一条事件跳转 / 统计表复制
   - 精确 X/Y 范围跳转
   - 派生与自定义公式信号（三轴极差 / 电功率估算 / AST 安全公式）
   - 阈值参考线与越限统计
   - FFT 频谱分析
   - 未映射原始通道预览与临时绘制
   - 多文件批量汇总看板
   - 跨文件触发对齐叠加
   ============================================================ */

S.thresholds = [];      // [{id, value, label, color}]
S.crossOverlay = null;  // {fileName, alignTrigger, traces:[{name, x, y, color}]}
S.normalizeWindow = false;
S._evJumpIdx = -1;

// ---------- 通用弹窗关闭 ----------
function openDialogById(id) {
  const dlg = $(id);
  if (!dlg) return;
  if (typeof closeAllPopovers === 'function') closeAllPopovers();
  if (typeof dlg.showModal === 'function') {
    if (!dlg.open) dlg.showModal();
  } else {
    dlg.hidden = false;
  }
}

function closeDialogById(id) {
  const dlg = $(id);
  if (!dlg) return;
  if (typeof dlg.close === 'function') {
    if (dlg.open) dlg.close();
  } else {
    dlg.hidden = true;
  }
}

document.addEventListener('click', (e) => {
  const btn = e.target && e.target.closest ? e.target.closest('[data-close-dialog]') : null;
  if (btn) closeDialogById(btn.dataset.closeDialog);
});

// ---------- 快捷键速查 & 文件切换 ----------
function toggleShortcutModal() {
  const dlg = $('shortcutModal');
  if (!dlg) return;
  if (dlg.open) closeDialogById('shortcutModal');
  else openDialogById('shortcutModal');
}

function cycleOpenFile(delta) {
  if (!Array.isArray(S.files) || S.files.length < 2) return;
  const idx = S.files.findIndex((f) => f.id === S.activeFileId);
  if (idx < 0) return;
  const next = (idx + delta + S.files.length) % S.files.length;
  if (typeof switchToFile === 'function') switchToFile(S.files[next].id);
}

// ---------- 分析工具菜单 ----------
if ($('btnToolsMenu')) {
  $('btnToolsMenu').addEventListener('click', (e) => {
    e.stopPropagation();
    const menu = $('toolsMenu');
    if (!menu) return;
    const show = !!menu.hidden;
    if (typeof closeAllPopovers === 'function') closeAllPopovers(show ? 'toolsMenu' : null);
    menu.hidden = !show;
  });
}

document.addEventListener('click', () => {
  if ($('exportMenu')) $('exportMenu').hidden = true;
  if ($('toolsMenu')) $('toolsMenu').hidden = true;
});

// ---------- 导出菜单 ----------
function _downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

if ($('btnExpSource')) {
  $('btnExpSource').addEventListener('click', () => {
    if (!S.sessionId) return;
    $('exportMenu').hidden = true;
    window.location.href = '/api/export/source/' + S.sessionId;
  });
}

if ($('btnExpRaw')) {
  $('btnExpRaw').addEventListener('click', () => {
    if (!S.sessionId) return;
    $('exportMenu').hidden = true;
    window.location.href = '/api/export/' + S.sessionId;
  });
}

if ($('btnExpWin')) {
  $('btnExpWin').addEventListener('click', async () => {
    $('exportMenu').hidden = true;
    if (!S.sessionId) { toast('请先打开文件', true); return; }
    const page = S.pages[S.curPage];
    const curves = page ? getPageAllCurves(page) : [];
    if (!curves.length) { toast('当前页没有可导出的曲线', true); return; }
    const xr = (typeof currentXRange === 'function') ? currentXRange() : null;
    try {
      const r = await fetch('/api/export/window', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          sessionId: S.sessionId,
          keys: curves.map((c) => ({ axis: c.axis, key: c.key })),
          start: xr ? xr.min : null,
          end: xr ? xr.max : null,
        }),
      });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
      const blob = await r.blob();
      const base = (S.overview && S.overview.fileName ? S.overview.fileName.replace(/\.[^.]+$/, '') : 'spot');
      _downloadBlob(blob, base + '_window.csv');
      toast('已导出当前图 / 时间窗 CSV');
    } catch (e) {
      toast('导出失败：' + e.message, true);
    }
  });
}

if ($('btnExpEvents')) {
  $('btnExpEvents').addEventListener('click', () => {
    if (!S.sessionId) return;
    $('exportMenu').hidden = true;
    window.location.href = '/api/export/events/' + S.sessionId;
  });
}

if ($('btnExpReport')) {
  $('btnExpReport').addEventListener('click', () => {
    if (!S.sessionId) return;
    $('exportMenu').hidden = true;
    window.open('/api/report/' + S.sessionId, '_blank');
  });
}

if ($('btnExpCopyPng')) {
  $('btnExpCopyPng').addEventListener('click', async () => {
    if ($('exportMenu')) $('exportMenu').hidden = true;
    if (!S.plotEl) { toast('当前没有可复制的波形图', true); return; }
    try {
      const dataUrl = await Plotly.toImage(S.plotEl, { format: 'png', width: 1600, height: 900, scale: 2 });
      const res = await fetch(dataUrl);
      const blob = await res.blob();
      if (navigator.clipboard && typeof ClipboardItem !== 'undefined') {
        await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
        toast('波形图已复制到剪贴板，可直接 Ctrl+V 粘贴');
      } else {
        _downloadBlob(blob, 'spot_plot.png');
        toast('当前环境不支持写剪贴板，已转为下载 PNG');
      }
    } catch (e) {
      toast('复制 PNG 失败：' + e.message, true);
    }
  });
}

// ---------- 显示偏好持久化 ----------
const PREF_KEY = 'spot_display_prefs_v1';
(function setupPrefsPersistence() {
  const fields = [
    ['selWidth', 'value'],
    ['trigSpan', 'value'],
    ['chkMultiY', 'checked'],
    ['chkGrid', 'checked'],
    ['chkLegend', 'checked'],
    ['chkTrigger', 'checked'],
    ['chkCrosshair', 'checked'],
    ['chkSyncX', 'checked'],
    ['chkNormWin', 'checked'],
  ];
  try {
    const saved = JSON.parse(localStorage.getItem(PREF_KEY) || '{}');
    fields.forEach(([id, prop]) => {
      const el = $(id);
      if (el && Object.prototype.hasOwnProperty.call(saved, id)) {
        el[prop] = saved[id];
      }
    });
    if (saved.chkNormWin !== undefined) S.normalizeWindow = !!saved.chkNormWin;
    if (saved.chkMultiY !== undefined) S.multiY = !!saved.chkMultiY;
    if (saved.chkGrid !== undefined) S.showGrid = !!saved.chkGrid;
    if (saved.chkLegend !== undefined) S.showLegend = !!saved.chkLegend;
    if (saved.chkTrigger !== undefined) S.showTrigger = !!saved.chkTrigger;
    if (saved.chkCrosshair !== undefined) S.showCrosshair = !!saved.chkCrosshair;
    if (saved.chkSyncX !== undefined) S.syncX = !!saved.chkSyncX;
  } catch (e) {}

  function save() {
    const data = {};
    fields.forEach(([id, prop]) => {
      const el = $(id);
      if (el) data[id] = el[prop];
    });
    try { localStorage.setItem(PREF_KEY, JSON.stringify(data)); } catch (e) {}
  }

  fields.forEach(([id]) => {
    const el = $(id);
    if (el) el.addEventListener('change', () => {
      if (id === 'chkNormWin') {
        S.normalizeWindow = !!el.checked;
        if (S.normalize && typeof redrawLocal === 'function') redrawLocal(true);
      }
      save();
    });
  });
})();

// ---------- 上一条 / 下一条事件跳转 ----------
function jumpRelativeEvent(delta) {
  if (!Array.isArray(S.events) || !S.events.length) {
    toast('当前文件无事件记录');
    return;
  }
  const list = (typeof filterEventList === 'function')
    ? filterEventList(S.events, S.evFilterKind, S.evFilterAxis, S.evFilterText, S.evFilterExclude)
    : S.events;
  if (!list.length) {
    toast('当前筛选条件下无事件');
    return;
  }
  S._evJumpIdx = (S._evJumpIdx + delta + list.length) % list.length;
  const ev = list[S._evJumpIdx];
  if (typeof focusEventRow === 'function') focusEventRow(ev, null);
  toast(`事件 ${S._evJumpIdx + 1}/${list.length}：${axisLabel(ev.axis)} ${ev.code || ev.kind || ''}`);
}

if ($('btnPrevEv')) $('btnPrevEv').addEventListener('click', () => jumpRelativeEvent(-1));
if ($('btnNextEv')) $('btnNextEv').addEventListener('click', () => jumpRelativeEvent(1));

// ---------- 复制曲线统计表 (TSV) ----------
if ($('btnCopyStats')) {
  $('btnCopyStats').addEventListener('click', async () => {
    const tbl = $('statsTable');
    if (!tbl) return;
    const rows = Array.from(tbl.querySelectorAll('tr')).filter((tr) => tr.querySelectorAll('th,td').length > 1);
    const tsv = rows.map((tr) => {
      const cells = Array.from(tr.querySelectorAll('th,td'));
      return cells.slice(0, -1).map((td) => {
        const sel = td.querySelector('select');
        return (sel ? sel.value : td.textContent).replace(/\s+/g, ' ').trim();
      }).join('\t');
    }).join('\n');
    try {
      await navigator.clipboard.writeText(tsv);
      toast('已复制统计表（可直接粘贴到 Excel）');
    } catch (e) {
      toast('复制失败：' + e.message, true);
    }
  });
}

// ---------- 精确 X/Y 范围跳转 ----------
if ($('winSpan')) {
  $('winSpan').addEventListener('click', () => {
    if (!S.plotEl) return;
    const xr = (typeof currentXRange === 'function') ? currentXRange() : null;
    if (xr) {
      if ($('rjXMin')) $('rjXMin').value = Number(xr.min.toFixed(4));
      if ($('rjXMax')) $('rjXMax').value = Number(xr.max.toFixed(4));
    }
    if ($('rjYMin')) $('rjYMin').value = '';
    if ($('rjYMax')) $('rjYMax').value = '';
    openDialogById('rangeJumpModal');
  });
}
if ($('btnRjFull')) {
  $('btnRjFull').addEventListener('click', () => {
    closeDialogById('rangeJumpModal');
    if (typeof fitView === 'function') fitView();
  });
}
if ($('rangeJumpForm')) {
  $('rangeJumpForm').addEventListener('submit', (e) => {
    e.preventDefault();
    if (!S.plotEl) return;
    const x0 = parseFloat($('rjXMin').value);
    const x1 = parseFloat($('rjXMax').value);
    const y0 = parseFloat($('rjYMin').value);
    const y1 = parseFloat($('rjYMax').value);
    const upd = {};
    if (isFinite(x0) && isFinite(x1) && x1 > x0) {
      upd['xaxis.autorange'] = false;
      upd['xaxis.range'] = [x0, x1];
    }
    if (isFinite(y0) && isFinite(y1) && y1 > y0) {
      upd['yaxis.autorange'] = false;
      upd['yaxis.range'] = [y0, y1];
      if ($('chkAutoY')) $('chkAutoY').checked = false;
    }
    if (Object.keys(upd).length) {
      try { Plotly.relayout(S.plotEl, upd); } catch (err) {}
    }
    closeDialogById('rangeJumpModal');
  });
}

// ---------- 派生信号快捷预设 ----------
function _plotDerivedPreset(key, label, unit, axes) {
  if (!S.sessionId) { toast('请先打开文件', true); return; }
  const menu = $('compareMenu');
  if (menu) menu.hidden = true;
  const curves = axes.map((a) => ({ axis: a, key, label, unit }));
  if (typeof appendPageCurves === 'function') appendPageCurves(curves, false);
  else if (typeof setPageCurves === 'function') setPageCurves(curves, false);
}
if ($('btnPlotSpreadPos')) $('btnPlotSpreadPos').addEventListener('click', () => _plotDerivedPreset('__derived__:spread_pos', '三轴位置极差 (max-min)', '°', [0]));
if ($('btnPlotSpreadSpd')) $('btnPlotSpreadSpd').addEventListener('click', () => _plotDerivedPreset('__derived__:spread_spd', '三轴速度极差 (max-min)', '°/s', [0]));
if ($('btnPlotSpreadCur')) $('btnPlotSpreadCur').addEventListener('click', () => _plotDerivedPreset('__derived__:spread_cur', '三轴电流极差 (max-min)', 'A', [0]));
if ($('btnPlotPowerEst')) $('btnPlotPowerEst').addEventListener('click', () => _plotDerivedPreset('__derived__:power_est', '估算电功率 (Ubus×I)', 'W', [1, 2, 3]));

// ---------- 自定义公式信号弹窗 ----------
function openMathModal() {
  if (!S.sessionId || !S.signalTree) { toast('请先打开文件', true); return; }
  const opts = [];
  (S.signalTree.axes || []).forEach((ax) => {
    (ax.groups || []).forEach((g) => {
      (g.signals || []).forEach((sig) => {
        if (!sig.key) return;
        opts.push({
          val: `${ax.axis}|${sig.key}`,
          text: `${ax.axis === 0 ? '主控' : '轴' + ax.axis} · ${sig.label || sig.key}${sig.unit ? ' [' + sig.unit + ']' : ''}`,
        });
      });
    });
  });
  ['mathVarA', 'mathVarB'].forEach((id, idx) => {
    const sel = $(id);
    if (!sel) return;
    sel.replaceChildren(...opts.map((o) => new Option(o.text, o.val)));
    if (opts.length > idx) sel.selectedIndex = idx;
  });
  openDialogById('mathModal');
}
if ($('btnPlotMath')) $('btnPlotMath').addEventListener('click', openMathModal);
if ($('btnOpenMath')) $('btnOpenMath').addEventListener('click', openMathModal);

if ($('mathForm')) {
  $('mathForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!S.sessionId) return;
    const parseRef = (v) => {
      const i = v.indexOf('|');
      return { axis: parseInt(v.slice(0, i), 10) || 0, key: v.slice(i + 1) };
    };
    try {
      const r = await apiWithTimeout('/api/math_series', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          sessionId: S.sessionId,
          expr: $('mathExpr').value.trim(),
          label: $('mathLabel').value.trim(),
          unit: $('mathUnit').value.trim(),
          vars: {
            a: parseRef($('mathVarA').value),
            b: parseRef($('mathVarB').value),
          },
        }),
      }, 30000);
      closeDialogById('mathModal');
      if (typeof addCurve === 'function') {
        addCurve({ axis: r.axis, key: r.key, label: r.label, unit: r.unit }, false);
      }
      toast('已生成并绘制公式信号：' + r.label);
    } catch (err) {
      toast('公式计算失败：' + err.message, true);
    }
  });
}

// ---------- 阈值参考线与越限统计 ----------
function computeThresholdCrossings(thVal) {
  if (!S.lastSeries || !Array.isArray(S.lastSeries.series) || !S.lastSeries.t.length) return [];
  const t = S.lastSeries.t;
  const xr = (typeof currentXRange === 'function') ? currentXRange() : { min: t[0], max: t[t.length - 1] };
  const stats = [];
  S.lastSeries.series.forEach((s) => {
    if (!s.ok || !Array.isArray(s.values)) return;
    let overCnt = 0;
    let overDur = 0;
    let inOver = false;
    for (let i = 0; i < t.length; i++) {
      if (t[i] < xr.min || t[i] > xr.max) continue;
      const v = s.values[i];
      const over = (v !== null && v !== undefined && isFinite(v) && v > thVal);
      if (over && !inOver) overCnt += 1;
      if (over && i + 1 < t.length && t[i + 1] <= xr.max) {
        overDur += Math.max(0, t[i + 1] - t[i]);
      }
      inOver = over;
    }
    if (overCnt > 0) {
      stats.push(`${axisLabel(s.axis)}${s.label}: 超限${overCnt}次 (${overDur.toFixed(2)}s)`);
    }
  });
  return stats;
}

function renderThresholdList() {
  const box = $('thresholdList');
  if (!box) return;
  box.replaceChildren();
  if (!S.thresholds.length) {
    box.innerHTML = '<div class="dlg-hint">暂无阈值参考线，添加后将在绘图区绘制水平虚线并统计当前窗口越限情况。</div>';
    return;
  }
  S.thresholds.forEach((th) => {
    const row = document.createElement('div');
    row.className = 'th-item';
    const hits = computeThresholdCrossings(th.value);
    const info = hits.length ? hits.join('；') : '当前窗口无越限';
    row.innerHTML = `<span class="th-swatch" style="background:${th.color}"></span>`
      + `<div class="th-meta"><b>${esc(th.label || ('Y=' + th.value))}</b> <span class="th-val">(${th.value})</span>`
      + `<div class="th-hits">${esc(info)}</div></div>`;
    const del = document.createElement('button');
    del.type = 'button';
    del.className = 'btn tiny danger';
    del.textContent = '删除';
    del.addEventListener('click', () => {
      S.thresholds = S.thresholds.filter((x) => x.id !== th.id);
      renderThresholdList();
      if (typeof redrawLocal === 'function') redrawLocal(true);
    });
    row.appendChild(del);
    box.appendChild(row);
  });
}

if ($('btnOpenThresholds')) {
  $('btnOpenThresholds').addEventListener('click', () => {
    renderThresholdList();
    openDialogById('thresholdModal');
  });
}
if ($('thresholdForm')) {
  $('thresholdForm').addEventListener('submit', (e) => {
    e.preventDefault();
    const val = parseFloat($('thVal').value);
    if (!isFinite(val)) return;
    S.thresholds.push({
      id: 'th_' + Date.now(),
      value: val,
      label: $('thLabel').value.trim() || `Y=${val}`,
      color: $('thColor').value || '#ef4444',
    });
    $('thLabel').value = '';
    renderThresholdList();
    if (typeof redrawLocal === 'function') redrawLocal(true);
  });
}

// ---------- FFT 频谱分析 ----------
if ($('btnOpenFft')) {
  $('btnOpenFft').addEventListener('click', async () => {
    if (!S.sessionId || !S.plotEl) { toast('请先绘制至少一条曲线', true); return; }
    const page = S.pages[S.curPage];
    const curves = page ? getPageAllCurves(page).filter((c) => !c.hidden) : [];
    if (!curves.length) { toast('当前页无可见曲线', true); return; }
    const xr = (typeof currentXRange === 'function') ? currentXRange() : null;
    openDialogById('fftModal');
    const sumEl = $('fftSummary');
    if (sumEl) sumEl.textContent = '正在计算 FFT 频谱…';
    try {
      const resp = await apiWithTimeout('/api/fft', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          sessionId: S.sessionId,
          keys: curves.slice(0, 12).map((c) => ({ axis: c.axis, key: c.key })),
          start: xr ? xr.min : null,
          end: xr ? xr.max : null,
        }),
      }, 30000);
      const traces = (resp.spectra || []).map((sp, i) => ({
        x: sp.freqs,
        y: sp.mag,
        type: 'scatter',
        mode: 'lines',
        name: `${axisLabel(sp.axis)} ${sp.label} (主频 ${sp.peakFreq.toFixed(2)}Hz)`,
        line: { width: 1.5, color: COLORS[i % COLORS.length] },
      }));
      const pt = (typeof getPlotTheme === 'function') ? getPlotTheme() : { plotBg: '#fff', fontColor: '#334155', gridColor: '#cbd5e1' };
      Plotly.newPlot('fftPlot', traces, {
        margin: { l: 55, r: 20, t: 24, b: 42 },
        paper_bgcolor: 'rgba(0,0,0,0)',
        plot_bgcolor: pt.plotBg,
        font: { color: pt.fontColor, size: 11 },
        xaxis: { title: '频率 (Hz)', gridcolor: pt.gridColor },
        yaxis: { title: '幅值', gridcolor: pt.gridColor },
        legend: { orientation: 'h', y: 1.12 },
      }, { responsive: true, displaylogo: false });
      if (sumEl) sumEl.textContent = `采样率 ≈ ${resp.fs.toFixed(1)} Hz · 点数 ${resp.nPoints} · 共 ${traces.length} 条频谱`;
    } catch (e) {
      if (sumEl) sumEl.textContent = 'FFT 计算失败：' + e.message;
    }
  });
}

// ---------- 未映射原始通道浏览器（显示全部 / 序号 / 悬浮缩略图与统计 / 多选 / Shift连选 / 排序） ----------
let _unmappedCache = [];
let _unmappedLoadedSid = null;
const _unmSelected = new Set();
const _unmPreviewCache = new Map();
let _unmSortKey = 'changed';
let _unmSortAsc = false;
let _unmLastClickIdx = -1;
let _unmVisibleList = [];
let _unmHoverTimer = null;
let _unmHoverToken = 0;
let _unmHoveredKey = null;

function _fmtUnmNum(v, digits) {
  if (v === null || v === undefined || !isFinite(v)) return '—';
  const a = Math.abs(v);
  if (a > 0 && (a >= 1e6 || a < 1e-3)) return v.toExponential(2);
  return fmt(v, digits);
}

function _hideUnmPreview() {
  if (_unmHoverTimer) {
    clearTimeout(_unmHoverTimer);
    _unmHoverTimer = null;
  }
  _unmHoverToken += 1;
  _unmHoveredKey = null;
  const pop = $('unmPreviewPop');
  if (pop) pop.hidden = true;
}

function _positionUnmPreview(tr, clientX, clientY) {
  const pop = $('unmPreviewPop');
  if (!pop || pop.hidden) return;
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 800;
  const pw = pop.offsetWidth || 380;
  const ph = pop.offsetHeight || 260;
  const rect = tr && tr.getBoundingClientRect ? tr.getBoundingClientRect() : null;
  const anchorX = (typeof clientX === 'number' && clientX > 0) ? clientX : (rect ? rect.left + 260 : 400);
  const rowTop = rect ? rect.top : (clientY || 200);
  const rowBot = rect ? rect.bottom : (rowTop + 28);

  // 优先放在光标右侧；放不下则放左侧
  let left = anchorX + 20;
  if (left + pw > vw - 12) {
    left = Math.max(12, anchorX - pw - 20);
  }
  // 垂直方向优先贴着当前行下方；放不下则翻到上方并夹紧在视口内
  let top = rowBot + 6;
  if (top + ph > vh - 12) {
    top = rowTop - ph - 6;
  }
  if (top < 12) top = Math.max(12, Math.min(vh - ph - 12, (rowTop + rowBot - ph) / 2));

  pop.style.left = Math.round(left) + 'px';
  pop.style.top = Math.round(top) + 'px';
}

function _buildSparklineSvg(pv) {
  const W = 352;
  const H = 122;
  const padL = 46;
  const padR = 10;
  const padT = 10;
  const padB = 22;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const st = (pv && pv.stats) || {};
  const ts = (pv && Array.isArray(pv.t)) ? pv.t : [];
  const ys = (pv && Array.isArray(pv.y)) ? pv.y : [];
  const isLight = (S.theme || 'light') === 'light';
  const gridCol = isLight ? 'rgba(100,116,139,0.22)' : 'rgba(148,163,184,0.2)';
  const txtCol = isLight ? '#64748b' : '#94a3b8';
  const strokeCol = isLight ? '#2563eb' : '#58a6ff';
  const fillCol = isLight ? 'rgba(37,99,235,0.12)' : 'rgba(88,166,255,0.16)';
  const trigCol = isLight ? '#d97706' : '#fbbf24';
  const zeroCol = isLight ? 'rgba(15,23,42,0.25)' : 'rgba(226,232,240,0.25)';

  if (!st.nValid || !ts.length || !ys.length) {
    return `<svg viewBox="0 0 ${W} ${H}" class="unm-pv-svg" role="img" aria-label="无有效数据">`
      + `<rect x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" rx="3" fill="none" stroke="${gridCol}"/>`
      + `<text x="${padL + plotW / 2}" y="${padT + plotH / 2 + 4}" text-anchor="middle" font-size="11" fill="${txtCol}">无有效数值（全为空/占位行）</text>`
      + `</svg>`;
  }

  const tMin = (typeof pv.tMin === 'number' && isFinite(pv.tMin)) ? pv.tMin : 0;
  const tMax = (typeof pv.tMax === 'number' && isFinite(pv.tMax) && pv.tMax > tMin) ? pv.tMax : (tMin + 1);
  let yMin = st.min;
  let yMax = st.max;
  if (st.isBit) {
    yMin = -0.1;
    yMax = 1.1;
  } else if (Math.abs(yMax - yMin) < 1e-12) {
    const pad = Math.max(Math.abs(yMin) * 0.1, 0.5);
    yMin -= pad;
    yMax += pad;
  } else {
    const pad = (yMax - yMin) * 0.08;
    yMin -= pad;
    yMax += pad;
  }
  const toX = (t) => padL + ((t - tMin) / Math.max(tMax - tMin, 1e-9)) * plotW;
  const toY = (y) => padT + (1 - (y - yMin) / Math.max(yMax - yMin, 1e-9)) * plotH;

  const isStep = !!st.isBit;
  const segs = [];
  let curSeg = [];
  for (let i = 0; i < ts.length; i++) {
    const tx = ts[i];
    const vy = ys[i];
    if (tx === null || vy === null || !isFinite(tx) || !isFinite(vy)) {
      if (curSeg.length) { segs.push(curSeg); curSeg = []; }
      continue;
    }
    curSeg.push([toX(tx), toY(vy)]);
  }
  if (curSeg.length) segs.push(curSeg);

  const lineParts = [];
  const areaParts = [];
  const baseY = toY(st.isBit ? 0 : (yMin <= 0 && yMax >= 0 ? 0 : yMin));

  segs.forEach((pts) => {
    if (!pts.length) return;
    let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
    for (let i = 1; i < pts.length; i++) {
      if (isStep) {
        d += `H${pts[i][0].toFixed(1)}V${pts[i][1].toFixed(1)}`;
      } else {
        d += `L${pts[i][0].toFixed(1)},${pts[i][1].toFixed(1)}`;
      }
    }
    lineParts.push(d);
    if (pts.length >= 2) {
      areaParts.push(`${d}L${pts[pts.length - 1][0].toFixed(1)},${baseY.toFixed(1)}L${pts[0][0].toFixed(1)},${baseY.toFixed(1)}Z`);
    }
  });

  const midY = (st.isBit ? 0.5 : (yMin + yMax) / 2);
  let trigSvg = '';
  if (typeof pv.trigT === 'number' && isFinite(pv.trigT) && pv.trigT >= tMin && pv.trigT <= tMax) {
    const tx = toX(pv.trigT);
    trigSvg += `<line x1="${tx.toFixed(1)}" y1="${padT}" x2="${tx.toFixed(1)}" y2="${padT + plotH}" stroke="${trigCol}" stroke-width="1.1" stroke-dasharray="3,2"/>`;
    if (typeof st.trigVal === 'number' && isFinite(st.trigVal)) {
      const ty = toY(st.trigVal);
      trigSvg += `<circle cx="${tx.toFixed(1)}" cy="${ty.toFixed(1)}" r="2.8" fill="${trigCol}" stroke="${isLight ? '#fff' : '#0f172a'}" stroke-width="1"/>`;
    }
  }

  let zeroLine = '';
  if (!st.isBit && yMin < 0 && yMax > 0) {
    const zy = toY(0);
    zeroLine = `<line x1="${padL}" y1="${zy.toFixed(1)}" x2="${padL + plotW}" y2="${zy.toFixed(1)}" stroke="${zeroCol}" stroke-width="0.9" stroke-dasharray="2,2"/>`;
  }

  const yTopLbl = st.isBit ? '1' : _fmtUnmNum(st.max, 2);
  const yBotLbl = st.isBit ? '0' : _fmtUnmNum(st.min, 2);
  const tMid = (tMin + tMax) / 2;

  return `<svg viewBox="0 0 ${W} ${H}" class="unm-pv-svg" role="img" aria-label="缩略波形">`
    + `<rect x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" rx="2" fill="none" stroke="${gridCol}"/>`
    + `<line x1="${padL}" y1="${toY(midY).toFixed(1)}" x2="${padL + plotW}" y2="${toY(midY).toFixed(1)}" stroke="${gridCol}" stroke-width="0.6"/>`
    + zeroLine
    + areaParts.map((d) => `<path d="${d}" fill="${fillCol}"/>`).join('')
    + lineParts.map((d) => `<path d="${d}" fill="none" stroke="${strokeCol}" stroke-width="1.35" stroke-linejoin="round" stroke-linecap="round"/>`).join('')
    + trigSvg
    + `<text x="${padL - 5}" y="${toY(st.isBit ? 1 : st.max).toFixed(1)}" dy="3.5" text-anchor="end" font-size="9.5" fill="${txtCol}">${esc(yTopLbl)}</text>`
    + `<text x="${padL - 5}" y="${toY(st.isBit ? 0 : st.min).toFixed(1)}" dy="3" text-anchor="end" font-size="9.5" fill="${txtCol}">${esc(yBotLbl)}</text>`
    + `<text x="${padL}" y="${H - 6}" text-anchor="start" font-size="9.5" fill="${txtCol}">${tMin.toFixed(1)}s</text>`
    + `<text x="${padL + plotW / 2}" y="${H - 6}" text-anchor="middle" font-size="9.5" fill="${txtCol}">${tMid.toFixed(1)}s</text>`
    + `<text x="${padL + plotW}" y="${H - 6}" text-anchor="end" font-size="9.5" fill="${txtCol}">${tMax.toFixed(1)}s</text>`
    + `</svg>`;
}

function _renderUnmPreviewContent(item, pv, errMsg) {
  const pop = $('unmPreviewPop');
  if (!pop) return;
  const st = (pv && pv.stats) || null;
  const isPlotted = (S.plottedKeys || new Set()).has('0|' + item.key);
  const badges = [];
  if (st && st.isBit) badges.push('<span class="unm-pv-badge bit">0/1 位</span>');
  if (st ? st.changed : item.changed) badges.push('<span class="unm-pv-badge chg">有变化</span>');
  else badges.push('<span class="unm-pv-badge flat">恒定</span>');
  if (isPlotted) badges.push('<span class="unm-pv-badge plotted">已绘</span>');
  if (st && st.uniqueCount > 0 && st.uniqueCount <= 16 && !st.isBit) {
    badges.push(`<span class="unm-pv-badge uniq">${st.uniqueCount} 种取值</span>`);
  }

  let bodyHtml = '';
  if (errMsg) {
    bodyHtml = `<div class="unm-pv-loading">预览加载失败：${esc(errMsg)}</div>`;
  } else if (!pv) {
    bodyHtml = `<div class="unm-pv-loading">正在加载缩略波形与统计…</div>`
      + `<div class="unm-pv-stats">`
      + `<div class="unm-pv-stat"><span>最小值</span><b>${_fmtUnmNum(item.min, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>最大值</span><b>${_fmtUnmNum(item.max, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>均值</span><b>${_fmtUnmNum(item.mean, 3)}</b></div>`
      + `</div>`;
  } else {
    bodyHtml = `<div class="unm-pv-chart">${_buildSparklineSvg(pv)}</div>`
      + `<div class="unm-pv-stats">`
      + `<div class="unm-pv-stat"><span>最小值</span><b>${_fmtUnmNum(st.min, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>最大值</span><b>${_fmtUnmNum(st.max, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>峰峰值 Δ</span><b>${_fmtUnmNum(st.ptp, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>均值</span><b>${_fmtUnmNum(st.mean, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>标准差</span><b>${_fmtUnmNum(st.std, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>RMS</span><b>${_fmtUnmNum(st.rms, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>中位数</span><b>${_fmtUnmNum(st.median, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>触发值</span><b>${_fmtUnmNum(st.trigVal, 3)}</b></div>`
      + `<div class="unm-pv-stat"><span>有效点数</span><b>${st.nValid}/${st.nTotal}</b></div>`
      + `</div>`
      + `<div class="unm-pv-foot">首值 ${_fmtUnmNum(st.first, 3)} → 末值 ${_fmtUnmNum(st.last, 3)}${st.isBit ? ` · 置位 ${st.nonzeroCount} 点` : ''}${(typeof pv.trigT === 'number') ? ` · 黄线=触发(${pv.trigT.toFixed(2)}s)` : ''}</div>`;
  }

  pop.innerHTML = `<div class="unm-pv-head">`
    + `<div class="unm-pv-name">${esc(item.name)}</div>`
    + `<div class="unm-pv-badges">${badges.join('')}</div>`
    + `</div>`
    + bodyHtml;
}

function _scheduleUnmPreview(tr, item, clientX, clientY) {
  if (!item || !S.sessionId) return;
  const pop = $('unmPreviewPop');
  if (!pop) return;
  const cacheKey = S.sessionId + '|' + item.name;
  if (_unmHoveredKey === cacheKey) {
    if (!pop.hidden) _positionUnmPreview(tr, clientX, clientY);
    return;
  }
  if (_unmHoverTimer) {
    clearTimeout(_unmHoverTimer);
    _unmHoverTimer = null;
  }
  const token = ++_unmHoverToken;
  _unmHoveredKey = cacheKey;

  const delay = _unmPreviewCache.has(cacheKey) ? 30 : 90;
  _unmHoverTimer = setTimeout(async () => {
    _unmHoverTimer = null;
    if (token !== _unmHoverToken) return;
    const cached = _unmPreviewCache.get(cacheKey);
    _renderUnmPreviewContent(item, cached || null, null);
    pop.hidden = false;
    _positionUnmPreview(tr, clientX, clientY);
    if (cached) return;

    try {
      const url = `/api/unmapped/${encodeURIComponent(S.sessionId)}/preview?name=${encodeURIComponent(item.name)}&points=200`;
      const pv = await apiWithTimeout(url, {}, 15000);
      _unmPreviewCache.set(cacheKey, pv);
      if (token !== _unmHoverToken) return;
      _renderUnmPreviewContent(item, pv, null);
      _positionUnmPreview(tr, clientX, clientY);
    } catch (err) {
      if (token !== _unmHoverToken) return;
      _renderUnmPreviewContent(item, null, err.message || '请求失败');
      _positionUnmPreview(tr, clientX, clientY);
    }
  }, delay);
}

function _unmFilteredSorted() {
  const kw = ($('unmFilter') && $('unmFilter').value || '').trim().toLowerCase();
  const tokens = kw ? kw.split(/\s+/).filter(Boolean) : [];
  const chgOnly = $('unmChangedOnly') && $('unmChangedOnly').checked;
  const selOnly = $('unmSelectedOnly') && $('unmSelectedOnly').checked;
  const list = _unmappedCache.filter((c) => {
    if (selOnly && !_unmSelected.has(c.key)) return false;
    if (chgOnly && !c.changed) return false;
    if (tokens.length) {
      const low = c.name.toLowerCase();
      if (!tokens.every((t) => low.includes(t))) return false;
    }
    return true;
  });
  list.sort((a, b) => {
    let cmp = 0;
    if (_unmSortKey === 'name') {
      cmp = a.name.localeCompare(b.name);
    } else if (_unmSortKey === 'min' || _unmSortKey === 'max') {
      const av = (typeof a[_unmSortKey] === 'number' && isFinite(a[_unmSortKey])) ? a[_unmSortKey] : -Infinity;
      const bv = (typeof b[_unmSortKey] === 'number' && isFinite(b[_unmSortKey])) ? b[_unmSortKey] : -Infinity;
      cmp = av === bv ? 0 : (av < bv ? -1 : 1);
    } else {
      cmp = (a.changed === b.changed) ? a.name.localeCompare(b.name) : (a.changed ? -1 : 1);
    }
    return _unmSortAsc ? cmp : -cmp;
  });
  return list;
}

function _updateUnmSelFooter(visibleSlice) {
  const n = _unmSelected.size;
  if ($('unmSelInfo')) $('unmSelInfo').innerHTML = `已选 <b>${n}</b> 个通道`;
  if ($('btnUnmClearSel')) $('btnUnmClearSel').disabled = n === 0;
  if ($('btnUnmCopyNames')) $('btnUnmCopyNames').disabled = n === 0;
  if ($('btnUnmPlotAppend')) $('btnUnmPlotAppend').disabled = n === 0;
  if ($('btnUnmPlotNewPage')) $('btnUnmPlotNewPage').disabled = n === 0;
  const selAll = $('unmSelectAll');
  if (selAll) {
    const vis = visibleSlice || _unmVisibleList;
    const hitCnt = vis.filter((c) => _unmSelected.has(c.key)).length;
    selAll.checked = vis.length > 0 && hitCnt === vis.length;
    selAll.indeterminate = hitCnt > 0 && hitCnt < vis.length;
  }
}

function _plotUnmappedCurves(items, newPage) {
  if (!items || !items.length) return;
  _hideUnmPreview();
  if (items.length > 64) {
    toast(`单次最多绘制 64 条曲线，已截取前 64 条（当前选了 ${items.length} 条）`, true);
    items = items.slice(0, 64);
  }
  const curves = items.map((c) => ({
    axis: 0,
    key: c.key,
    label: c.name + ' (原始)',
    unit: '',
  }));
  if (newPage) {
    if (typeof setPageCurves === 'function') setPageCurves(curves, true);
  } else {
    const page = S.pages[S.curPage];
    const sub = (typeof getActiveSubplot === 'function') ? getActiveSubplot(page) : null;
    if (sub) {
      let added = 0;
      curves.forEach((cv) => {
        if (!sub.curves.some((x) => x.axis === cv.axis && x.key === cv.key)) {
          sub.curves.push(cv);
          added += 1;
        }
      });
      if (typeof updateCurveCount === 'function') updateCurveCount();
      if (typeof redraw === 'function') redraw();
      if (!added) toast('所选通道均已在当前子图中');
    } else if (typeof addCurve === 'function') {
      curves.forEach((cv) => addCurve(cv, false));
    }
  }
  if ($('unmCloseOnPlot') && $('unmCloseOnPlot').checked) {
    closeDialogById('unmappedModal');
  }
  toast(`已${newPage ? '新建页绘制' : '叠画'} ${curves.length} 个原始通道`);
}

function renderUnmappedTable() {
  const tb = $('unmappedTable') && $('unmappedTable').querySelector('tbody');
  if (!tb) return;
  _hideUnmPreview();
  const list = _unmFilteredSorted();
  _unmVisibleList = list;
  if ($('unmCount')) {
    $('unmCount').textContent = list.length === _unmappedCache.length
      ? `共 ${_unmappedCache.length} 条`
      : `匹配 ${list.length} / 共 ${_unmappedCache.length} 条`;
  }
  const plotted = S.plottedKeys || new Set();
  if (!_unmVisibleList.length) {
    tb.innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--text-dim);padding:18px">当前筛选条件下无匹配通道</td></tr>';
    _updateUnmSelFooter([]);
    return;
  }
  const frag = document.createDocumentFragment();
  for (let idx = 0; idx < _unmVisibleList.length; idx++) {
    const c = _unmVisibleList[idx];
    const tr = document.createElement('tr');
    const isSel = _unmSelected.has(c.key);
    const isPlotted = plotted.has('0|' + c.key);
    tr.className = 'unm-row' + (isSel ? ' selected' : '');
    tr.dataset.unmIdx = String(idx);
    tr.innerHTML = `<td class="unm-chk-col"><input type="checkbox" class="unm-row-chk"${isSel ? ' checked' : ''}></td>`
      + `<td class="unm-idx-col">${idx + 1}</td>`
      + `<td class="ol-mono">${esc(c.name)}${isPlotted ? ' <span class="unm-plotted-tag">已绘</span>' : ''}</td>`
      + `<td class="ol-mono">${c.min !== null ? fmt(c.min, 3) : '—'}</td>`
      + `<td class="ol-mono">${c.max !== null ? fmt(c.max, 3) : '—'}</td>`
      + `<td><span class="unm-chg ${c.changed ? 'yes' : 'no'}">${c.changed ? '有变化' : '恒定'}</span></td>`
      + `<td style="text-align:center"><button type="button" class="btn tiny primary unm-single-btn" title="立即叠画此通道">绘图</button></td>`;
    frag.appendChild(tr);
  }
  tb.replaceChildren(frag);
  _updateUnmSelFooter(_unmVisibleList);
}

(function bindUnmappedTableDelegation() {
  const tb = $('unmappedTable') && $('unmappedTable').querySelector('tbody');
  if (!tb) return;

  const toggleAt = (idx, checked, isShift, tr) => {
    const c = _unmVisibleList[idx];
    if (!c) return;
    if (isShift && _unmLastClickIdx >= 0 && _unmLastClickIdx !== idx) {
      const lo = Math.min(_unmLastClickIdx, idx);
      const hi = Math.max(_unmLastClickIdx, idx);
      for (let i = lo; i <= hi; i++) {
        const item = _unmVisibleList[i];
        if (!item) continue;
        if (checked) _unmSelected.add(item.key);
        else _unmSelected.delete(item.key);
        const rowEl = tb.children[i];
        if (rowEl) {
          rowEl.classList.toggle('selected', checked);
          const rc = rowEl.querySelector('.unm-row-chk');
          if (rc) rc.checked = checked;
        }
      }
      _updateUnmSelFooter();
    } else {
      if (checked) _unmSelected.add(c.key);
      else _unmSelected.delete(c.key);
      const rowEl = tr || tb.children[idx];
      if (rowEl) {
        rowEl.classList.toggle('selected', checked);
        const rc = rowEl.querySelector('.unm-row-chk');
        if (rc) rc.checked = checked;
      }
      _updateUnmSelFooter();
    }
    _unmLastClickIdx = idx;
  };

  tb.addEventListener('click', (ev) => {
    const tr = ev.target && ev.target.closest ? ev.target.closest('tr[data-unm-idx]') : null;
    if (!tr) return;
    const idx = parseInt(tr.dataset.unmIdx, 10);
    const c = _unmVisibleList[idx];
    if (!c) return;
    if (ev.target.closest('.unm-single-btn')) {
      ev.stopPropagation();
      _plotUnmappedCurves([c], false);
      return;
    }
    const chk = ev.target.closest('.unm-row-chk');
    if (chk) {
      ev.stopPropagation();
      toggleAt(idx, chk.checked, ev.shiftKey, tr);
      return;
    }
    toggleAt(idx, !_unmSelected.has(c.key), ev.shiftKey, tr);
  });

  tb.addEventListener('dblclick', (ev) => {
    if (ev.target && ev.target.closest && ev.target.closest('input')) return;
    const tr = ev.target && ev.target.closest ? ev.target.closest('tr[data-unm-idx]') : null;
    if (!tr) return;
    const idx = parseInt(tr.dataset.unmIdx, 10);
    const c = _unmVisibleList[idx];
    if (c) _plotUnmappedCurves([c], false);
  });

  tb.addEventListener('mouseover', (ev) => {
    const tr = ev.target && ev.target.closest ? ev.target.closest('tr[data-unm-idx]') : null;
    if (!tr) return;
    const idx = parseInt(tr.dataset.unmIdx, 10);
    const c = _unmVisibleList[idx];
    if (c) _scheduleUnmPreview(tr, c, ev.clientX, ev.clientY);
  });

  tb.addEventListener('mousemove', (ev) => {
    const pop = $('unmPreviewPop');
    if (!pop || pop.hidden) return;
    const tr = ev.target && ev.target.closest ? ev.target.closest('tr[data-unm-idx]') : null;
    if (tr) _positionUnmPreview(tr, ev.clientX, ev.clientY);
  });

  tb.addEventListener('mouseleave', _hideUnmPreview);

  const unmMenu = $('unmCtxMenu');
  function _hideUnmCtxMenu() {
    if (unmMenu) unmMenu.hidden = true;
  }
  function _showUnmCtxMenu(x, y, c) {
    if (!unmMenu || !c) return;
    const items = [
      {
        label: '🔢 按位解析绘图…',
        act: () => openBitParseModal({
          axis: 0,
          key: c.key,
          varName: c.name,
          min: c.min,
          max: c.max,
          fromUnmapped: true,
        }),
      },
      { sep: true },
      { label: '📈 叠画到当前页', act: () => _plotUnmappedCurves([c], false) },
      { label: '＋ 新建页绘制', act: () => _plotUnmappedCurves([c], true) },
      {
        label: '📋 复制通道名',
        act: async () => {
          try {
            await navigator.clipboard.writeText(c.name);
            toast(`已复制：${c.name}`);
          } catch (err) {
            toast('复制失败：' + err.message, true);
          }
        },
      },
    ];
    unmMenu.replaceChildren();
    items.forEach((it) => {
      if (it.sep) {
        const sep = document.createElement('div');
        sep.className = 'ctx-sep';
        unmMenu.appendChild(sep);
        return;
      }
      const d = document.createElement('div');
      d.className = 'ctx-item';
      d.textContent = it.label;
      d.addEventListener('click', (me) => {
        me.stopPropagation();
        _hideUnmCtxMenu();
        it.act();
      });
      unmMenu.appendChild(d);
    });
    unmMenu.hidden = false;
    const mw = unmMenu.offsetWidth || 168;
    const mh = unmMenu.offsetHeight || 140;
    const left = Math.min(x, (window.innerWidth || 1280) - mw - 6);
    const top = Math.min(y, (window.innerHeight || 800) - mh - 6);
    unmMenu.style.left = Math.max(4, left) + 'px';
    unmMenu.style.top = Math.max(4, top) + 'px';
  }

  tb.addEventListener('contextmenu', (ev) => {
    const tr = ev.target && ev.target.closest ? ev.target.closest('tr[data-unm-idx]') : null;
    if (!tr) return;
    ev.preventDefault();
    ev.stopPropagation();
    _hideUnmPreview();
    const idx = parseInt(tr.dataset.unmIdx, 10);
    const c = _unmVisibleList[idx];
    if (c) _showUnmCtxMenu(ev.clientX, ev.clientY, c);
  });

  document.addEventListener('click', (ev) => {
    if (unmMenu && !unmMenu.hidden && !unmMenu.contains(ev.target)) _hideUnmCtxMenu();
  });
  document.addEventListener('contextmenu', (ev) => {
    if (unmMenu && !unmMenu.hidden && !tb.contains(ev.target)) _hideUnmCtxMenu();
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && unmMenu && !unmMenu.hidden) {
      ev.preventDefault();
      ev.stopPropagation();
      _hideUnmCtxMenu();
    }
  }, true);
  window.addEventListener('resize', _hideUnmCtxMenu);

  const wrap = $('unmTableWrap');
  if (wrap) {
    wrap.addEventListener('scroll', () => {
      _hideUnmPreview();
      _hideUnmCtxMenu();
    }, { passive: true });
  }
  const dlg = $('unmappedModal');
  if (dlg) {
    dlg.addEventListener('close', () => {
      _hideUnmPreview();
      _hideUnmCtxMenu();
    });
  }
})();

if ($('unmFilter')) {
  $('unmFilter').addEventListener('input', () => { _unmLastClickIdx = -1; renderUnmappedTable(); });
  $('unmFilter').addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && $('unmFilter').value) {
      e.preventDefault();
      e.stopPropagation();
      $('unmFilter').value = '';
      renderUnmappedTable();
    }
  });
}
if ($('unmChangedOnly')) $('unmChangedOnly').addEventListener('change', () => { _unmLastClickIdx = -1; renderUnmappedTable(); });
if ($('unmSelectedOnly')) $('unmSelectedOnly').addEventListener('change', () => { _unmLastClickIdx = -1; renderUnmappedTable(); });

if ($('unmSelectAll')) {
  $('unmSelectAll').addEventListener('change', () => {
    const on = $('unmSelectAll').checked;
    _unmVisibleList.forEach((c) => {
      if (on) _unmSelected.add(c.key);
      else _unmSelected.delete(c.key);
    });
    renderUnmappedTable();
  });
}
if ($('btnUnmClearSel')) {
  $('btnUnmClearSel').addEventListener('click', () => {
    _unmSelected.clear();
    _unmLastClickIdx = -1;
    renderUnmappedTable();
  });
}
if ($('btnUnmCopyNames')) {
  $('btnUnmCopyNames').addEventListener('click', async () => {
    const names = _unmappedCache.filter((c) => _unmSelected.has(c.key)).map((c) => c.name);
    if (!names.length) return;
    try {
      await navigator.clipboard.writeText(names.join('\n'));
      toast(`已复制 ${names.length} 个通道名`);
    } catch (e) {
      toast('复制失败：' + e.message, true);
    }
  });
}
if ($('btnUnmPlotAppend')) {
  $('btnUnmPlotAppend').addEventListener('click', () => {
    const items = _unmappedCache.filter((c) => _unmSelected.has(c.key));
    _plotUnmappedCurves(items, false);
  });
}
if ($('btnUnmPlotNewPage')) {
  $('btnUnmPlotNewPage').addEventListener('click', () => {
    const items = _unmappedCache.filter((c) => _unmSelected.has(c.key));
    _plotUnmappedCurves(items, true);
  });
}

(function bindUnmappedSort() {
  const tbl = $('unmappedTable');
  if (!tbl) return;
  tbl.querySelectorAll('th.unm-sort[data-unmsort]').forEach((th) => {
    th.addEventListener('click', () => {
      const k = th.dataset.unmsort;
      if (_unmSortKey === k) _unmSortAsc = !_unmSortAsc;
      else { _unmSortKey = k; _unmSortAsc = k === 'name'; }
      tbl.querySelectorAll('th.unm-sort .ol-sort-ind').forEach((sp) => { sp.textContent = ''; });
      const ind = th.querySelector('.ol-sort-ind');
      if (ind) ind.textContent = _unmSortAsc ? '▲' : '▼';
      renderUnmappedTable();
    });
  });
})();

if ($('btnOpenUnmapped')) {
  $('btnOpenUnmapped').addEventListener('click', async () => {
    if (!S.sessionId) { toast('请先打开文件', true); return; }
    openDialogById('unmappedModal');
    if (_unmappedLoadedSid !== S.sessionId) {
      _unmSelected.clear();
      _unmPreviewCache.clear();
      _unmLastClickIdx = -1;
      const tb = $('unmappedTable') && $('unmappedTable').querySelector('tbody');
      if (tb) tb.innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--text-dim);padding:18px">正在扫描全部未映射原始通道…</td></tr>';
      try {
        const r = await apiWithTimeout('/api/unmapped/' + S.sessionId, {}, 30000);
        _unmappedCache = r.channels || [];
        _unmappedLoadedSid = S.sessionId;
      } catch (e) {
        toast('读取未映射通道失败：' + e.message, true);
        return;
      }
    }
    renderUnmappedTable();
    if ($('unmFilter')) setTimeout(() => $('unmFilter').focus(), 40);
  });
}

// ---------- 多文件批量汇总看板 ----------
if ($('btnOpenBatch')) {
  $('btnOpenBatch').addEventListener('click', () => {
    const tb = $('batchTable') && $('batchTable').querySelector('tbody');
    if (!tb) return;
    if (!S.files.length) {
      tb.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--text-dim)">尚未打开任何文件</td></tr>';
    } else {
      tb.replaceChildren(...S.files.map((rec) => {
        const m = (rec.overview && rec.overview.meta) || {};
        const fired = [];
        ((rec.signalTree && rec.signalTree.axes) || []).forEach((ax) => {
          (ax.groups || []).forEach((g) => {
            if (g.group === 'fault') {
              (g.signals || []).forEach((sg) => {
                if (sg.triggered && sg.code) fired.push(`轴${ax.axis}:${sg.code}`);
              });
            }
          });
        });
        const cq = rec.commQuality || {};
        const commTxt = cq.hasAlert ? '有中断告警' : '正常';
        const tr = document.createElement('tr');
        tr.innerHTML = `<td class="ol-mono">${esc(rec.fileName)}</td>`
          + `<td>${esc((m.source || 'sec').toUpperCase())}</td>`
          + `<td>${typeof m.duration === 'number' ? m.duration.toFixed(1) : '—'}</td>`
          + `<td>${typeof m.triggerTime === 'number' ? m.triggerTime.toFixed(2) + 's' : '—'}</td>`
          + `<td>${esc(fired.slice(0, 6).join(', ') || '无')}</td>`
          + `<td>${(rec.checks || []).length}</td>`
          + `<td>${commTxt}</td>`
          + `<td><button type="button" class="btn tiny${rec.id === S.activeFileId ? '' : ' primary'}">${rec.id === S.activeFileId ? '当前' : '切换'}</button></td>`;
        tr.querySelector('button').addEventListener('click', () => {
          closeDialogById('batchSummaryModal');
          if (rec.id !== S.activeFileId && typeof switchToFile === 'function') switchToFile(rec.id);
        });
        return tr;
      }));
    }
    openDialogById('batchSummaryModal');
  });
}

// ---------- 跨文件触发对齐叠加 ----------
if ($('btnOpenCrossCmp')) {
  $('btnOpenCrossCmp').addEventListener('click', () => {
    const others = (S.files || []).filter((f) => f.id !== S.activeFileId && f.sessionId);
    const sel = $('ccFileSel');
    if (sel) {
      sel.replaceChildren(...(others.length
        ? others.map((f) => new Option(f.fileName, f.id))
        : [new Option('（请先打开至少 2 个文件）', '')]));
    }
    openDialogById('crossCompareModal');
  });
}
if ($('btnCcClear')) {
  $('btnCcClear').addEventListener('click', () => {
    S.crossOverlay = null;
    closeDialogById('crossCompareModal');
    if (typeof redrawLocal === 'function') redrawLocal(true);
    toast('已清除跨文件叠加曲线');
  });
}
if ($('btnCcApply')) {
  $('btnCcApply').addEventListener('click', async () => {
    const fid = $('ccFileSel') && $('ccFileSel').value;
    const other = (S.files || []).find((f) => f.id === fid);
    if (!other || !other.sessionId) { toast('请先选择另一个已打开文件', true); return; }
    const page = S.pages[S.curPage];
    const curves = page ? getPageAllCurves(page).filter((c) => !c.hidden) : [];
    if (!curves.length) { toast('请先在当前页绘制曲线', true); return; }
    const align = $('ccAlignTrigger') ? $('ccAlignTrigger').checked : true;
    try {
      const resp = await apiWithTimeout('/api/series', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          sessionId: other.sessionId,
          keys: curves.map((c) => ({ axis: c.axis, key: c.key })),
          maxPoints: DEFAULT_MAX_POINTS,
        }),
      }, 40000);
      const curTrig = (S.overview && S.overview.meta && S.overview.meta.triggerTime) || 0;
      const othTrig = (other.overview && other.overview.meta && other.overview.meta.triggerTime) || 0;
      const shift = align ? (curTrig - othTrig) : 0;
      const xShifted = (resp.t || []).map((x) => x + shift);
      S.crossOverlay = {
        fileName: other.fileName,
        alignTrigger: align,
        traces: (resp.series || []).filter((s) => s.ok).map((s, i) => ({
          name: `[${other.fileName.slice(0, 14)}] ${axisLabel(s.axis)}${s.label}`,
          x: xShifted,
          y: s.values,
          color: COLORS[(i + 5) % COLORS.length],
        })),
      };
      closeDialogById('crossCompareModal');
      if (typeof redrawLocal === 'function') redrawLocal(true);
      toast(`已叠加 ${S.crossOverlay.traces.length} 条来自 ${other.fileName} 的对比曲线`);
    } catch (e) {
      toast('跨文件叠加失败：' + e.message, true);
    }
  });
}

if ($('btnOpenShortcuts')) {
  $('btnOpenShortcuts').addEventListener('click', toggleShortcutModal);
}

// ---------- 按位解析绘图弹窗（支持已加载信号与未映射原始通道） ----------
let _bpTarget = null;

function _parseBitListInput(raw) {
  const txt = String(raw || '').trim();
  if (!txt) return { ok: false, error: '请输入 bit 位编号（从 0 开始，0~63）' };
  const parts = txt.split(/[\s,，;；]+/).filter(Boolean);
  if (!parts.length) return { ok: false, error: '请输入 bit 位编号（从 0 开始，0~63）' };
  const bits = [];
  const seen = new Set();
  for (let i = 0; i < parts.length; i++) {
    const part = parts[i];
    const mRange = part.match(/^(\d+)\s*[-~～]\s*(\d+)$/);
    if (mRange) {
      let a = parseInt(mRange[1], 10);
      let b = parseInt(mRange[2], 10);
      if (a > b) [a, b] = [b, a];
      if (a < 0 || b > 63) return { ok: false, error: `bit 位范围需在 0~63 之间：${part}` };
      for (let k = a; k <= b; k++) {
        if (!seen.has(k)) { seen.add(k); bits.push(k); }
      }
      continue;
    }
    if (!/^\d+$/.test(part)) {
      return { ok: false, error: `无效的 bit 位格式：${part}（示例：7 或 0,2,7 或 0-3）` };
    }
    const v = parseInt(part, 10);
    if (v < 0 || v > 63) return { ok: false, error: `bit 位需在 0~63 之间：${v}` };
    if (!seen.has(v)) { seen.add(v); bits.push(v); }
  }
  if (bits.length > 32) return { ok: false, error: '单次最多解析 32 个 bit 位' };
  return { ok: true, bits };
}

function _updateBitParsePreview() {
  const inp = $('bpBitInput');
  const pvEl = $('bpNamePreview');
  const errEl = $('bpError');
  if (!_bpTarget || !inp || !pvEl || !errEl) return;
  const parsed = _parseBitListInput(inp.value);
  if (!parsed.ok) {
    errEl.textContent = parsed.error;
    errEl.hidden = false;
    pvEl.textContent = '绘图名称：—';
    return;
  }
  errEl.hidden = true;
  const names = parsed.bits.map((b) => `${_bpTarget.varName}.bit${b}`);
  pvEl.textContent = '绘图名称：' + (names.length > 6 ? names.slice(0, 6).join('、') + ` 等 ${names.length} 项` : names.join('、'));
}

function openBitParseModal(target) {
  if (!target || !target.key || !S.sessionId) return;
  _bpTarget = target;
  if ($('bpVarName')) $('bpVarName').textContent = target.varName || target.key;
  if ($('bpVarMeta')) {
    const parts = [];
    if (target.fromUnmapped) parts.push('未映射原始通道');
    else parts.push(axisLabel(target.axis));
    if (target.displayLabel && target.displayLabel !== target.varName) parts.push(target.displayLabel);
    if (typeof target.min === 'number' && typeof target.max === 'number' && isFinite(target.min) && isFinite(target.max)) {
      parts.push(`范围 ${_fmtUnmNum(target.min, 3)} ~ ${_fmtUnmNum(target.max, 3)}`);
    }
    $('bpVarMeta').textContent = parts.join(' · ');
  }
  const inp = $('bpBitInput');
  if (inp) {
    inp.value = '0';
  }
  _updateBitParsePreview();
  openDialogById('bitParseModal');
  if (inp) {
    setTimeout(() => {
      inp.focus();
      if (typeof inp.select === 'function') inp.select();
    }, 30);
  }
}

function _submitBitParse(newPage) {
  if (!_bpTarget || !S.sessionId) return;
  const inp = $('bpBitInput');
  const errEl = $('bpError');
  const parsed = _parseBitListInput(inp ? inp.value : '');
  if (!parsed.ok) {
    if (errEl) { errEl.textContent = parsed.error; errEl.hidden = false; }
    if (inp) inp.focus();
    return;
  }
  const t = _bpTarget;
  const curves = parsed.bits.map((b) => ({
    axis: t.axis,
    key: `__bit__:${t.key}:${b}`,
    label: `${t.varName}.bit${b}`,
    unit: '',
  }));
  closeDialogById('bitParseModal');
  if (newPage) {
    if (typeof setPageCurves === 'function') setPageCurves(curves, true);
  } else {
    const page = S.pages[S.curPage];
    const sub = (typeof getActiveSubplot === 'function') ? getActiveSubplot(page) : null;
    if (sub) {
      let added = 0;
      curves.forEach((cv) => {
        if (!sub.curves.some((x) => x.axis === cv.axis && x.key === cv.key)) {
          sub.curves.push(cv);
          added += 1;
        }
      });
      if (typeof updateCurveCount === 'function') updateCurveCount();
      if (typeof redraw === 'function') redraw();
      if (!added) toast('所选 bit 曲线已在当前子图中');
    } else if (typeof addCurve === 'function') {
      curves.forEach((cv) => addCurve(cv, false));
    }
  }
  if (t.fromUnmapped && $('unmCloseOnPlot') && $('unmCloseOnPlot').checked) {
    closeDialogById('unmappedModal');
  }
  toast(`已按位解析并绘制：${curves.map((c) => c.label).slice(0, 4).join('、')}${curves.length > 4 ? ` 等${curves.length}项` : ''}`);
}

if ($('bpBitInput')) {
  $('bpBitInput').addEventListener('input', _updateBitParsePreview);
}
if ($('bitParseForm')) {
  $('bitParseForm').addEventListener('submit', (e) => {
    e.preventDefault();
    _submitBitParse(false);
  });
}
if ($('btnBpNewPage')) {
  $('btnBpNewPage').addEventListener('click', () => _submitBitParse(true));
}

// ---------- Plotly 绘图钩子：注入阈值线与跨文件叠加曲线 ----------
function applyPlotExtras(traces, shapes, annotations) {
  if (Array.isArray(S.thresholds) && S.thresholds.length) {
    S.thresholds.forEach((th) => {
      shapes.push({
        type: 'line',
        xref: 'paper',
        x0: 0,
        x1: 1,
        yref: 'y',
        y0: th.value,
        y1: th.value,
        line: { color: th.color || '#ef4444', width: 1.2, dash: 'dash' },
      });
      annotations.push({
        xref: 'paper',
        x: 0.995,
        xanchor: 'right',
        yref: 'y',
        y: th.value,
        yanchor: 'bottom',
        text: th.label || String(th.value),
        showarrow: false,
        font: { size: 10, color: th.color || '#ef4444' },
        bgcolor: 'rgba(0,0,0,0)',
      });
    });
  }
  if (S.crossOverlay && Array.isArray(S.crossOverlay.traces)) {
    S.crossOverlay.traces.forEach((ov) => {
      traces.push({
        x: ov.x,
        y: ov.y,
        name: ov.name,
        type: 'scattergl',
        mode: 'lines',
        line: { width: 1.4, dash: 'dash', color: ov.color },
        hoverinfo: 'x+y+name',
      });
    });
  }
}
