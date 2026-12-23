/* test_plotly.js —— 用假 Plotly 捕获参数，验证 drawPlot 的构造逻辑
   不依赖浏览器：注入 DOM 桩 + 假冒 Plotly，检查 newPlot 收到的 traces/layout。
   用法: node src/test_plotly.js
*/
'use strict';
const fs = require('fs');
const path = require('path');

// ---------- DOM 桩 ----------
function makeEl(tagOrId) {
  const el = {
    id: tagOrId, tagName: tagOrId, hidden: false, value: '', textContent: '', className: '',
    innerHTML: '', style: {}, dataset: {}, children: [], attrs: {},
    _listeners: {},
    classList: {
      _s: new Set(),
      add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); },
      toggle(c, on) { if (on === undefined) on = !this._s.has(c); on ? this._s.add(c) : this._s.delete(c); return on; },
      contains(c) { return this._s.has(c); },
    },
    addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); },
    removeEventListener() {},
    appendChild(c) { this.children.push(c); return c; },
    insertBefore(c) { this.children.push(c); return c; },
    removeChild(c) { this.children = this.children.filter((x) => x !== c); },
    replaceChildren() { this.children = []; },
    querySelector(sel) {
      if (sel === 'tbody' || sel === '.cmp-exp-btn' || sel === '.comm-btn-plot' || sel === '.comm-btn-detail') {
        this._q = this._q || {};
        return (this._q[sel] = this._q[sel] || makeEl(sel));
      }
      return makeEl('q');
    },
    querySelectorAll() { return []; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    focus() {}, click() {},
    clientWidth: 1200, clientHeight: 600,
    offsetWidth: 150, offsetHeight: 90,
  };
  return el;
}
const els = {};
const getEl = (id) => (els[id] = els[id] || makeEl(id));
const bodyEl = makeEl('body');

// 特定控件默认值
getEl('selWidth').value = '1.5';
getEl('chkProbe').checked = true;
getEl('chkPoints').checked = false;

global.window = {
  addEventListener() {}, removeEventListener() {},
  location: { search: '' }, setTimeout, clearTimeout,
  innerWidth: 1600, innerHeight: 900,
};
const docEl = makeEl('html');
const _ls = {};
global.localStorage = {
  getItem(k) { return Object.prototype.hasOwnProperty.call(_ls, k) ? _ls[k] : null; },
  setItem(k, v) { _ls[k] = String(v); },
};
global.document = {
  documentElement: docEl,
  getElementById: getEl,
  body: bodyEl,
  querySelectorAll() { return []; },
  querySelector() { return makeEl('q'); },
  createElement(tag) { return makeEl(tag || 'created'); },
  createElementNS(ns, tag) { return makeEl(tag || 'svgEl'); },
  addEventListener() {},
};
global.location = global.window.location;
global.fetch = async () => ({ ok: true, status: 200, json: async () => ({ samples: [] }) });
global.FormData = class { append() {} };
global.AbortController = class { constructor() { this.signal = {}; } abort() {} };
global.prompt = () => null;
global.URLSearchParams = class { constructor() {} get() { return null; } };
try {
  Object.defineProperty(global, 'navigator', {
    value: { userAgent: 'node' }, configurable: true, writable: true,
  });
} catch (e) {}
global.performance = { now: () => Date.now() };
global.requestAnimationFrame = (fn) => setTimeout(fn, 0);

// ---------- 假冒 Plotly：捕获 newPlot 参数 ----------
const CAPTURED = { newPlot: null, relayout: [], downloadImage: [] };
global.Plotly = {
  newPlot(el, traces, layout, config) {
    CAPTURED.newPlot = { traces, layout, config };
    const plotDiv = makeEl('js-plotly-plot');
    plotDiv.on = () => {};
    el.children.push(plotDiv);
    // 让 host.querySelector('.js-plotly-plot') 返回该节点
    el.querySelector = (sel) => (sel === '.js-plotly-plot' ? plotDiv : makeEl('q'));
    return Promise.resolve(plotDiv);
  },
  relayout(el, upd) { CAPTURED.relayout.push(upd); return Promise.resolve(); },
  downloadImage() { CAPTURED.downloadImage.push(1); return Promise.resolve(); },
  purge() {},
  Plots: { resize() {} },
};
global.uPlot = function () { throw new Error('不应再调用 uPlot'); };

// ---------- 加载前端模块 ----------
const ROOT = (() => {
  const cands = [__dirname, process.cwd(), path.join(process.cwd(), 'src')];
  for (const c of cands) {
    if (c && fs.existsSync(path.join(c, '..', 'web', 'static', 'js', 'core.js'))) return path.join(c, '..');
    if (c && fs.existsSync(path.join(c, 'web', 'static', 'js', 'core.js'))) return c;
  }
  return process.cwd();
})();
const JS_PARTS = ['core.js', 'tree.js', 'plot.js', 'tabs.js', 'init.js'].map(
  (fn) => path.join(ROOT, 'web', 'static', 'js', fn)
);
const APP = JS_PARTS[0];
let src = JS_PARTS.map((fp) => fs.readFileSync(fp, 'utf8')).join('\n');

// 暴露内部函数用于测试
src += '\n\nmodule.exports = { drawPlot, redraw, autoRangeY, currentXRange, S, clearPlot,'
src += '\n  historyPushPure, parseRelayoutRange, histPush, histReset, gotoHistory,'
src += '\n  updateHistButtons, onPlotRelayout, setDragMode, zoomStep, removeCurve,'
src += '\n  normalizeAxisKey, getPlottedValues, addSubplotBelow, removeSubplotAt, removeActiveSubplot,'
src += '\n  assignSubYAxes, computeMultiYGeometry, makePage, zoomRangeAround, panStep, zoomToTrigger,'
src += '\n  computeRightDragYUpdates, computeABStats, computeSeriesStatsInWindow,'
src += '\n  setABCursor, clearABCursors, runComparePreset, applyTemplate,'
src += '\n  BUILTIN_TEMPLATES, jumpToFaultWaveform, pxToTimeInPlot, snapTimeToData, maybeSnapTimeToData, setSnapToPoint, nearestTimeIndex, sampleValueAtTime, placeNextABCursor, toggleABMode,'
src += '\n  filterEventList, applyTheme, getStoredTheme, getPlotTheme, createSigItem,';
src += '\n  afterLoad, switchToFile, closeFile, renderFileTabs, getActiveFile,';
src += '\n  clusterTimelineEvents, setEventViewMode, renderEventTimeline, syncEventTimelineWindow,';
src += '\n  groupCompareChecks, renderCompare, renderCommQuality,';
src += '\n  buildHoverProbeModel, renderHoverProbe, hideHoverProbe, resolveAxisSignal };\n';
const Module = require('module');
const m = new Module(APP);
m._compile(src, APP);
const A = m.exports;

// ---------- 断言 ----------
let pass = 0, fail = 0;
function chk(name, cond, detail) {
  if (cond) { pass++; console.log('  [PASS] ' + name + (detail ? '  ' + detail : '')); }
  else { fail++; console.log('  [FAIL] ' + name + (detail ? '  ' + detail : '')); }
}

console.log('=== drawPlot :: traces 构造 ===');

const T = [0, 1, 2, 3, 4];
function mkRes() {
  return {
    t: T,
    timeStrings: T.map((x) => '2026-11-26 13:04:' + x),
    series: [
      { axis: 1, key: 'gPitPosEnc1[0]', label: '编码器位置', unit: '°',
        group: 'analog', ok: true, values: [88.9, 89, 89.1, 89.2, 89.3],
        stats: { mean: 89.1, max: 89.3, min: 88.9, std: 0.1, n: 5 } },
      { axis: 2, key: 'PFU32_2_bit12_L1000', label: 'L1000', unit: '',
        group: 'fault', ok: true, values: [0, 0, 1, 1, 0],
        stats: { mean: 0.4, max: 1, min: 0, std: 0.5, n: 5 } },
      { axis: 3, key: 'guPit_StatWord[2].bit3_EMERGENCY_2', label: 'bit3 紧停2',
        unit: '', group: 'state', ok: true, values: [0, 0, 0, 1, 1],
        stats: { mean: 0.4, max: 1, min: 0, std: 0.5, n: 5 } },
    ],
  };
}
const page = { curves: mkRes().series.map((s) => ({ axis: s.axis, key: s.key, label: s.label, unit: s.unit })) };

A.drawPlot(mkRes(), page);
const cap = CAPTURED.newPlot;
chk('调用了 Plotly.newPlot', !!cap);
chk('trace 数量与有效信号一致', cap.traces.length === 3, 'got ' + cap.traces.length);
chk('全部为 scatter 折线', cap.traces.every((t) => t.type === 'scatter' && /lines/.test(t.mode)));
chk('x 使用时间轴', cap.traces[0].x === T);

// 名称带轴标签与单位
chk('trace 名带轴标签', cap.traces[0].name.indexOf('轴1') === 0, cap.traces[0].name);
chk('trace 名带单位', cap.traces[0].name.indexOf('[°]') !== -1, cap.traces[0].name);
chk('hovertemplate 含信号名称与单位',
    cap.traces[0].hovertemplate.indexOf('轴1 编码器位置') !== -1
    && cap.traces[0].hovertemplate.indexOf('°') !== -1,
    cap.traces[0].hovertemplate);

// 阶梯线：0/1 的 state/fault 用 hv；连续模拟量用 linear
chk('故障位用阶梯线 hv',
    cap.traces[1].line.shape === 'hv', cap.traces[1].line.shape);
chk('状态位用阶梯线 hv',
    cap.traces[2].line.shape === 'hv', cap.traces[2].line.shape);
chk('模拟量用直线 linear',
    cap.traces[0].line.shape === 'linear', cap.traces[0].line.shape);

chk('线宽取自下拉框', cap.traces[0].line.width === 1.5, String(cap.traces[0].line.width));
chk('默认不显示点标记',
    cap.traces[0].mode.indexOf('markers') === -1, cap.traces[0].mode);

console.log('');
console.log('=== drawPlot :: layout ===');
chk('X 轴自动范围', cap.layout.xaxis.autorange === true);
chk('Y 轴自动范围', cap.layout.yaxis.autorange === true);
chk('默认显示图例', cap.layout.showlegend === true);
chk('悬停为 x unified 探针', cap.layout.hovermode === 'x unified',
    String(cap.layout.hovermode));
chk('X 轴标题含时间', /时间/.test(cap.layout.xaxis.title.text));

console.log('');
console.log('=== drawPlot :: config（Plotly 原生工具） ===');
chk('启用滚轮缩放', cap.config.scrollZoom === true);
chk('双击复位', cap.config.doubleClick === 'reset', cap.config.doubleClick);
chk('双击判定阈值放宽至 500ms 避免图例双击隔离失效', cap.config.doubleClickDelay === 500, String(cap.config.doubleClickDelay));
chk('响应式', cap.config.responsive === true);
chk('隐藏 logo', cap.config.displaylogo === false);
chk('导出配置存在', !!cap.config.toImageButtonOptions);
chk('导出格式 PNG', cap.config.toImageButtonOptions.format === 'png');

console.log('');
console.log('=== 选项联动 ===');
// 关闭数值探针 -> hovermode=false
getEl('chkProbe').checked = false;
A.drawPlot(mkRes(), page);
chk('关闭探针后 hovermode=false',
    CAPTURED.newPlot.layout.hovermode === false,
    String(CAPTURED.newPlot.layout.hovermode));
getEl('chkProbe').checked = true;

// 关闭图例
A.S.showLegend = false;
A.drawPlot(mkRes(), page);
chk('关闭图例后 showlegend=false',
    CAPTURED.newPlot.layout.showlegend === false);
A.S.showLegend = true;

// 显示点
A.S.showPoints = true;
A.drawPlot(mkRes(), page);
chk('开启显示点后 mode 含 markers',
    CAPTURED.newPlot.traces[0].mode.indexOf('markers') !== -1,
    CAPTURED.newPlot.traces[0].mode);
A.S.showPoints = false;

console.log('');
console.log('=== autoRangeY / currentXRange ===');
A.S.lastSeries = mkRes();
A.currentXRange = A.currentXRange;
const xr = A.currentXRange();
chk('currentXRange 无图表时回退到全量',
    xr && xr.min === 0 && xr.max === 4, JSON.stringify(xr));
A.autoRangeY();
chk('autoRangeY 调用 relayout 设置 yaxis.range',
    CAPTURED.relayout.some((u) => u['yaxis.range']),
    JSON.stringify(CAPTURED.relayout.slice(-1)));

console.log('');
console.log('=== 缩放历史（Plotly 自建） ===');

// historyPushPure
let h = A.historyPushPure([], -1, 0, 1200, 50);
chk('首次入栈 idx=0', h.idx === 0 && h.hist.length === 1);
h = A.historyPushPure(h.hist, h.idx, 100, 200, 50);
chk('第二次入栈 idx=1', h.idx === 1 && h.hist.length === 2);
h = A.historyPushPure(h.hist, h.idx, 100, 200, 50);
chk('相同范围不重复入栈', h.hist.length === 2, 'len=' + h.hist.length);
h = A.historyPushPure(h.hist, 0, 500, 600, 50);
chk('回退后入栈截断前进分支',
    h.hist.length === 2 && h.idx === 1 && Math.abs(h.hist[1].min - 500) < 1e-9);

let hist = [], hi = -1;
for (let i = 0; i < 60; i++) {
  const r = A.historyPushPure(hist, hi, i * 10, i * 10 + 100, 50);
  hist = r.hist; hi = r.idx;
}
chk('历史上限 50', hist.length === 50, 'len=' + hist.length);

// parseRelayoutRange
chk('解析 xaxis.range[0]/[1]',
    JSON.stringify(A.parseRelayoutRange({ 'xaxis.range[0]': 10, 'xaxis.range[1]': 20 })) === '{"min":10,"max":20}');
chk('解析数组形式 xaxis.range',
    JSON.stringify(A.parseRelayoutRange({ 'xaxis.range': [5, 15] })) === '{"min":5,"max":15}');
chk('乱序 range 也能归一化',
    JSON.stringify(A.parseRelayoutRange({ 'xaxis.range[0]': 30, 'xaxis.range[1]': 10 })) === '{"min":10,"max":30}');
chk('autorange 回退到全量',
    JSON.stringify(A.parseRelayoutRange({ 'xaxis.autorange': true }, 0, 1200)) === '{"min":0,"max":1200}');
chk('无 X 变更返回 null',
    A.parseRelayoutRange({ 'yaxis.range[0]': 1, 'yaxis.range[1]': 2 }) === null);
chk('null 事件返回 null', A.parseRelayoutRange(null) === null);

// onPlotRelayout 集成：基于 S.lastSeries
A.S.lastSeries = mkRes();      // t = [0,1,2,3,4]
A.histReset(0, 4);
chk('histReset 后只有基线一条', A.S.history.length === 1 && A.S.histIdx === 0,
    'len=' + A.S.history.length);
A.onPlotRelayout({ 'xaxis.range[0]': 1, 'xaxis.range[1]': 3 });
chk('缩放事件入栈', A.S.history.length === 2 && A.S.histIdx === 1);
A.onPlotRelayout({ 'yaxis.range[0]': 0, 'yaxis.range[1]': 1 });
chk('非 X 变更不入栈', A.S.history.length === 2, 'len=' + A.S.history.length);
A.onPlotRelayout({ 'xaxis.autorange': true });
chk('复位事件入栈为全量',
    A.S.history.length === 3
    && Math.abs(A.S.history[2].min - 0) < 1e-9
    && Math.abs(A.S.history[2].max - 4) < 1e-9);

// gotoHistory 会调用 relayout 且不回环入栈
CAPTURED.relayout = [];
A.gotoHistory(0);
chk('gotoHistory 调用 relayout 设置范围',
    CAPTURED.relayout.some((u) => u['xaxis.range']),
    JSON.stringify(CAPTURED.relayout.slice(-1)));

console.log('');
console.log('=== 常用绘图工具栏扩展功能 ===');

// 交互模式默认支持拖动（pan），可切换框选（zoom）
chk('默认交互模式为拖动 pan', A.S.dragMode === 'pan' && CAPTURED.newPlot.layout.dragmode === 'pan');
CAPTURED.relayout = [];
A.setDragMode('zoom');
chk('切换框选模式 S.dragMode=zoom', A.S.dragMode === 'zoom');
chk('切换框选模式调用 relayout', CAPTURED.relayout.some((u) => u.dragmode === 'zoom'));
A.setDragMode('pan');
chk('切回拖动模式 S.dragMode=pan', A.S.dragMode === 'pan');

// 竖线（默认开启，禁用粗大的 Plotly spikelines） / 网格 / 触发线 / 归一化
chk('默认开启竖线读数并禁用粗大 spikelines',
    A.S.showCrosshair === true
    && CAPTURED.newPlot.layout.xaxis.showspikes === false
    && CAPTURED.newPlot.layout.yaxis.showspikes === false);
A.S.overview = { meta: { triggerTime: 2.0 } };
A.S.showCrosshair = true;
A.S.showGrid = true;
A.S.showTrigger = true;
A.S.normalize = false;
A.drawPlot(mkRes(), page);
chk('启用 x unified 数据标签', CAPTURED.newPlot.layout.hovermode === 'x unified');
chk('网格启用 showgrid', CAPTURED.newPlot.layout.xaxis.showgrid === true
    && CAPTURED.newPlot.layout.yaxis.showgrid === true);
chk('触发点竖线已绘制', CAPTURED.newPlot.layout.shapes.length === 1
    && CAPTURED.newPlot.layout.shapes[0].x0 === 2.0);

A.S.showCrosshair = false;
A.S.showGrid = false;
A.S.showTrigger = false;
A.S.normalize = true;
A.drawPlot(mkRes(), page);
chk('关闭竖线后仍无水平或粗大 spikeline',
    CAPTURED.newPlot.layout.xaxis.showspikes === false
    && CAPTURED.newPlot.layout.yaxis.showspikes === false);
chk('关闭网格后 showgrid=false',
    CAPTURED.newPlot.layout.xaxis.showgrid === false
    && CAPTURED.newPlot.layout.xaxis.minor.showgrid === false
    && CAPTURED.newPlot.layout.yaxis.showgrid === false
    && CAPTURED.newPlot.layout.yaxis.minor.showgrid === false);
A.S.showGrid = true;
A.drawPlot(mkRes(), page);
chk('X 轴与 Y 轴均提高主刻度密度并开启细密次网格',
    CAPTURED.newPlot.layout.xaxis.nticks === 14
    && !!CAPTURED.newPlot.layout.xaxis.minor
    && CAPTURED.newPlot.layout.xaxis.minor.nticks === 5
    && CAPTURED.newPlot.layout.xaxis.minor.showgrid === true
    && CAPTURED.newPlot.layout.yaxis.nticks === 10
    && !!CAPTURED.newPlot.layout.yaxis.minor
    && CAPTURED.newPlot.layout.yaxis.minor.nticks === 4
    && CAPTURED.newPlot.layout.yaxis.minor.showgrid === true);
chk('关闭触发线后 shapes 为空', CAPTURED.newPlot.layout.shapes.length === 0);
chk('归一化模式下 Y 范围映射为 0..100',
    Math.min(...CAPTURED.newPlot.traces[0].y) === 0
    && Math.max(...CAPTURED.newPlot.traces[0].y) === 100);
chk('归一化模式保留原始值于 customdata',
    Array.isArray(CAPTURED.newPlot.traces[0].customdata)
    && CAPTURED.newPlot.traces[0].customdata[0] === 88.9);
A.S.showCrosshair = false;
A.S.showGrid = true;
A.S.showTrigger = true;
A.S.normalize = false;

// zoomStep
A.S.lastSeries = mkRes();
CAPTURED.relayout = [];
A.zoomStep(0.5);
chk('zoomStep(0.5) 缩小 X 范围',
    CAPTURED.relayout.some((u) => Array.isArray(u['xaxis.range'])
      && u['xaxis.range'][0] === 1 && u['xaxis.range'][1] === 3),
    JSON.stringify(CAPTURED.relayout.slice(-1)));

// removeCurve
A.S.pages = [{ curves: [
  { axis: 1, key: 'gPitPosEnc1[0]', label: '编码器位置', unit: '°' },
  { axis: 2, key: 'PFU32_2_bit12_L1000', label: 'L1000', unit: '' },
] }];
A.S.curPage = 0;
A.S.lastSeries = mkRes();
A.removeCurve(2, 'PFU32_2_bit12_L1000');
chk('removeCurve 移除指定曲线',
    A.S.pages[0].curves.length === 1 && A.S.pages[0].curves[0].axis === 1);

// normalizeAxisKey
chk('normalizeAxisKey 归一化方括号索引',
    A.normalizeAxisKey('gPitPosEnc1[0]') === A.normalizeAxisKey('gPitPosEnc1[2]'));
chk('normalizeAxisKey 归一化 gPitch 轴号',
    A.normalizeAxisKey('gPitch1DCBusVoltage') === A.normalizeAxisKey('gPitch3DCBusVoltage'));
chk('normalizeAxisKey 归一化故障字轴号',
    A.normalizeAxisKey('PFU32_1_bit12_L1000') === A.normalizeAxisKey('PFU32_2_bit12_L1000'));

console.log('');
console.log('=== 多Y轴与下方子绘图 ===');

// 多Y轴按单位分配
A.S.multiY = true;
const multiPage = A.makePage([
  { axis: 1, key: 'gPitPosEnc1[0]', label: '编码器位置', unit: '°' },
  { axis: 2, key: 'PFU32_2_bit12_L1000', label: 'L1000', unit: '' },
  { axis: 3, key: 'guPit_StatWord[2].bit3_EMERGENCY_2', label: 'bit3 紧停2', unit: '' },
]);
A.drawPlot(mkRes(), multiPage);
chk('多Y轴开启后生成 yaxis2', !!CAPTURED.newPlot.layout.yaxis2
    && CAPTURED.newPlot.layout.yaxis2.overlaying === 'y'
    && CAPTURED.newPlot.layout.yaxis2.side === 'right');
chk('多Y轴下第2条曲线绑定 y2', CAPTURED.newPlot.traces[1].yaxis === 'y2');
chk('多Y轴下相同类型第3条共用 y2', CAPTURED.newPlot.traces[2].yaxis === 'y2');
{
  const y1 = CAPTURED.newPlot.layout.yaxis;
  const y2 = CAPTURED.newPlot.layout.yaxis2;
  const span1 = (y1.range[1] - y1.range[0]) / y1.dtick;
  const span2 = (y2.range[1] - y2.range[0]) / y2.dtick;
  chk('多Y轴下各轴采用相同等分数且线型刻度严格对齐主网格',
      y1.tickmode === 'linear' && y2.tickmode === 'linear'
      && y1.showgrid === true && y2.showgrid === false
      && Math.abs(span1 - 5) < 1e-9 && Math.abs(span2 - 5) < 1e-9,
      `y1=[${y1.range}] dt=${y1.dtick}, y2=[${y2.range}] dt=${y2.dtick}`);
}
A.S.multiY = false;

// 下方子绘图
A.S.pages = [A.makePage([{ axis: 1, key: 'gPitPosEnc1[0]', label: '编码器位置', unit: '°' }])];
A.S.curPage = 0;
A.S.lastSeries = mkRes();
A.addSubplotBelow();
chk('addSubplotBelow 增加第2个子图并激活',
    A.S.pages[0].subplots.length === 2 && A.S.pages[0].activeSub === 1);
A.S.pages[0].subplots[1].curves.push({ axis: 2, key: 'PFU32_2_bit12_L1000', label: 'L1000', unit: '' });
A.drawPlot(mkRes(), A.S.pages[0]);
chk('双子图配置共享 X 轴 matches:x',
    !!CAPTURED.newPlot.layout.xaxis2 && CAPTURED.newPlot.layout.xaxis2.matches === 'x');
chk('双子图分配上下独立 domain',
    Array.isArray(CAPTURED.newPlot.layout.yaxis.domain)
    && Array.isArray(CAPTURED.newPlot.layout.yaxis2.domain)
    && CAPTURED.newPlot.layout.yaxis.domain[0] > CAPTURED.newPlot.layout.yaxis2.domain[1]);
chk('双子图第2条trace绑定 x2/y2',
    CAPTURED.newPlot.traces[1].xaxis === 'x2' && CAPTURED.newPlot.traces[1].yaxis === 'y2');
chk('parseRelayoutRange 解析子图 xaxis2 缩放',
    JSON.stringify(A.parseRelayoutRange({ 'xaxis2.range[0]': 1, 'xaxis2.range[1]': 3 })) === '{"min":1,"max":3}');

A.removeActiveSubplot();
chk('removeActiveSubplot 移除子图后恢复单图',
    A.S.pages[0].subplots.length === 1 && A.S.pages[0].activeSub === 0);

getEl('subTabs').children = [];
A.addSubplotBelow();
chk('子图标签内含关闭按钮 .sub-x 且 removeSubplotAt(0) 可删除指定子图',
    getEl('subTabs').children.length === 2
    && getEl('subTabs').children.every((b) => b.children.some((c) => c.className === 'sub-x'))
    && (A.removeSubplotAt(0), A.S.pages[0].subplots.length === 1));

// 真实浏览器行为：Plotly.newPlot 直接把 .on 挂载在传入的容器上（不产生嵌套 .js-plotly-plot）
const origNewPlot = global.Plotly.newPlot;
let directHoverBound = false;
global.Plotly.newPlot = function (el, traces, layout, config) {
  CAPTURED.newPlot = { traces, layout, config };
  el.on = (evName) => { if (evName === 'plotly_hover') directHoverBound = true; };
  return Promise.resolve(el);
};
A.drawPlot(mkRes(), A.makePage([{ axis: 1, key: 'gPitPosEnc1[0]', label: '位置', unit: '°' }]));
chk('真实 Plotly 直接挂在 plotDiv 上时 S.plotEl 非空且绑定事件',
    !!A.S.plotEl && directHoverBound);
global.Plotly.newPlot = origNewPlot;

// 精准锚点缩放 / 平移步进 / 触发点聚焦
const zr = A.zoomRangeAround(0, 100, 20, 0.5, 0, 100);
chk('zoomRangeAround 以光标锚点 20 缩小一倍保持 20 不动',
    zr[0] === 10 && zr[1] === 60, JSON.stringify(zr));
const zrClamp = A.zoomRangeAround(0, 100, 50, 2.0, 0, 100);
chk('zoomRangeAround 缩出边界时自动夹紧全量范围',
    zrClamp[0] === 0 && zrClamp[1] === 100, JSON.stringify(zrClamp));

A.S.overview = { meta: { triggerTime: 2.5 } };
A.S.lastSeries = { t: [0, 1, 2, 3, 4, 20], series: [] };
CAPTURED.relayout = [];
A.zoomToTrigger(1.5);
chk('zoomToTrigger 聚焦到触发点 ±1.5s',
    CAPTURED.relayout.some((u) => Array.isArray(u['xaxis.range'])
      && u['xaxis.range'][0] === 1 && u['xaxis.range'][1] === 4),
    JSON.stringify(CAPTURED.relayout.slice(-1)));

CAPTURED.relayout = [];
A.S.plotEl.layout = { xaxis: { range: [2, 6] } };
A.panStep(0.5);
chk('panStep(0.5) 向右平移 50% 窗宽',
    CAPTURED.relayout.some((u) => Array.isArray(u['xaxis.range'])
      && u['xaxis.range'][0] === 4 && u['xaxis.range'][1] === 8),
    JSON.stringify(CAPTURED.relayout.slice(-1)));

// 右键上下拖动缩放 Y 轴计算
const rUp = A.computeRightDragYUpdates([{ key: 'yaxis', y0: 0, y1: 100, anchor: 50 }], -100);
chk('右键向上拖动缩小 Y 轴跨度（放大波形）',
    rUp['yaxis.range'][0] > 0 && rUp['yaxis.range'][1] < 100,
    JSON.stringify(rUp));
const rDown = A.computeRightDragYUpdates([{ key: 'yaxis', y0: 0, y1: 100, anchor: 50 }], 100);
chk('右键向下拖动扩大 Y 轴跨度（缩小波形）',
    rDown['yaxis.range'][0] < 0 && rDown['yaxis.range'][1] > 100,
    JSON.stringify(rDown));

console.log('');
console.log('=== 界面体验优化（双游标 / 窗口统计 / 模板 / 三轴对比 / 故障联动） ===');
const resAB = mkRes();
const pageAB = A.makePage([{ axis: 1, key: 'gPitPosEnc1[0]', label: '编码器位置', unit: '°' }]);
const ab = A.computeABStats(resAB, pageAB, 1.0, 3.0);
chk('computeABStats 正确计算 Δt(ms) 与 Δy',
    ab && Math.abs(ab.dt - 2.0) < 1e-9 && Math.abs(ab.dtMs - 2000) < 1e-6
    && ab.curves.length === 1 && Math.abs(ab.curves[0].dy - 0.2) < 1e-6,
    JSON.stringify(ab));

const winSt = A.computeSeriesStatsInWindow([10, 20, 30, 40, 50], [0, 1, 2, 3, 4], 1.0, 3.0);
chk('computeSeriesStatsInWindow 仅统计可见时间窗 [1,3]',
    winSt && winSt.n === 3 && Math.abs(winSt.mean - 30) < 1e-9
    && winSt.min === 20 && winSt.max === 40,
    JSON.stringify(winSt));

A.S.signalTree = {
  axes: [1, 2, 3].map((a) => ({
    axis: a,
    groups: [
      { group: 'analog', signals: [
        { key: `gPitPosEnc1[${a - 1}]`, label: '编码器位置', unit: '°' },
        { key: `gPitSpeed[${a - 1}]`, label: '实际速度', unit: '°/s' },
        { key: `gPitDrvCurrentInv[${a - 1}]`, label: '驱动电流', unit: 'A' },
      ] },
      { group: 'fault', signals: [
        { key: `PFU32_${a}_bit12_L1000`, code: 'L1000', label: 'L1000 96度限位', unit: '' },
      ] },
    ],
  })),
};
A.S.pages = [A.makePage()];
A.S.curPage = 0;
const cmpPos = A.runComparePreset('pos');
chk('三轴对比预设 pos 只选中3轴编码器位置且在当前页追加不新建页',
    cmpPos.length === 3
    && cmpPos.every((c) => c.key.indexOf('gPitPosEnc1') === 0)
    && A.S.pages.length === 1 && A.S.curPage === 0);

const okTpl = A.applyTemplate(A.BUILTIN_TEMPLATES[0]);
const tplPage = A.S.pages[A.S.curPage];
chk('套用内置双子图模板生成2个子图共6条曲线',
    okTpl && tplPage.subplots.length === 2
    && tplPage.subplots[0].curves.length === 3
    && tplPage.subplots[1].curves.length === 3);

// drawPlot 支持 hidden 曲线与 A/B 竖线标注
A.S.cursorA = 1.0;
A.S.cursorB = 3.0;
A.S.overview = { meta: { triggerTime: 2.0 } };
const pgVis = A.makePage([
  { axis: 1, key: 'gPitPosEnc1[0]', label: '位置', unit: '°', hidden: true },
]);
A.drawPlot(resAB, pgVis);
chk('hidden 曲线设置 visible=legendonly 且绘制 A/B 双游标线',
    CAPTURED.newPlot.traces[0].visible === 'legendonly'
    && CAPTURED.newPlot.layout.shapes.length === 3);
chk('pxToTimeInPlot 线性夹紧计算拖动手柄时刻',
    A.pxToTimeInPlot(150, 100, 200, 10, 50) === 20
    && A.pxToTimeInPlot(50, 100, 200, 10, 50) === 10);
A.S.cursorA = null;
A.S.cursorB = null;
A.S.lastSeries = resAB;
A.S.plotEl.layout = { xaxis: { range: [0, 4] } };
A.toggleABMode(true);
chk('开启双游标自动投放 A/B 竖线并吸附到最近数据点',
    typeof A.S.cursorA === 'number' && typeof A.S.cursorB === 'number'
    && A.S.cursorA === 1 && A.S.cursorB === 3);

chk('snapTimeToData 将任意浮点时间吸附至最近样本点并在可见范围内收敛',
    A.snapTimeToData(1.4, resAB) === 1
    && A.snapTimeToData(2.6, resAB) === 3
    && A.snapTimeToData(0.2, resAB, { min: 0.5, max: 3.5 }) === 1
    && A.snapTimeToData(1.4, resAB, { min: 1.2, max: 1.8 }) === 1);

A.setABCursor('A', 1.42);
A.setABCursor('B', 2.71);
chk('setABCursor 自动吸附光标 A/B 至最近数据点',
    A.S.cursorA === 1 && A.S.cursorB === 3);

A.setSnapToPoint(false);
A.setABCursor('A', 1.42);
A.setABCursor('B', 2.71);
chk('关闭「捕捉到最近数据点」后游标可停留在任意浮点时刻，重新开启后自动吸附对齐',
    (() => {
      const freeOk = Math.abs(A.S.cursorA - 1.42) < 1e-9 && Math.abs(A.S.cursorB - 2.71) < 1e-9
        && A.maybeSnapTimeToData(1.42, resAB) === 1.42;
      A.setSnapToPoint(true);
      return freeOk && A.S.cursorA === 1 && A.S.cursorB === 3
        && A.maybeSnapTimeToData(1.42, resAB) === 1;
    })());

const dupT = [0, 1.0, 1.0, 2.0];
const dupY = [10, 25, null, 40];
chk('nearestTimeIndex 与 sampleValueAtTime 跳过触发点重复时间戳的空占位行',
    A.nearestTimeIndex(dupT, 1.05) === 1
    && A.sampleValueAtTime(dupT, dupY, 1.05) === 25);

A.S.cursorA = null;
A.S.cursorB = null;
A.S.abMode = false;

const evSample = [
  { axis: 2, kind: 'fault', code: 'L1000', desc: '96度限位禁止运行' },
  { axis: 1, kind: 'mode', code: 'Pitch_StatWord', desc: '紧停2 → 待机' },
  { axis: 2, kind: 'state', code: 'PitchStatus2', desc: '驱动器抱闸故障 0→1' },
  { axis: 2, kind: 'state', code: 'PitchStatus3', desc: '轴承润滑泵1柱塞信号 0→1' },
  { axis: 0, kind: 'ctrl', code: 'PitchCtrlWord1', desc: '复位信号 0→1' },
];
chk('filterEventList 按状态量类型筛选正确',
    A.filterEventList(evSample, 'state', 'all', '').length === 1
    && A.filterEventList(evSample, 'state', 'all', '')[0].code === 'PitchStatus2');
chk('filterEventList 按控制字+关键词筛选正确',
    A.filterEventList(evSample, 'ctrl', '0', '复位').length === 1);
chk('filterEventList 反向过滤默认排除润滑且显式点润滑分类时仍可见',
    A.filterEventList(evSample, 'all', 'all', '', '润滑').length === 4
    && A.filterEventList(evSample, 'all', 'all', '', '润滑 复位').length === 3
    && A.filterEventList(evSample, 'lub', 'all', '', '润滑').length === 1);

A.applyTheme('light', true);
A.drawPlot(resAB, pgVis);
const lightLayout = CAPTURED.newPlot.layout;
chk('浅色模式下 Plotly 画布使用高对比浅色字体与网格/悬停配色',
    A.S.theme === 'light'
    && lightLayout.paper_bgcolor === 'rgba(0,0,0,0)'
    && lightLayout.plot_bgcolor === '#ffffff'
    && lightLayout.font.color === '#475569'
    && lightLayout.xaxis.gridcolor === '#cbd5e1'
    && lightLayout.xaxis.minor.gridcolor === '#e2e8f0'
    && lightLayout.xaxis.linecolor === '#94a3b8'
    && lightLayout.hoverlabel.bgcolor === '#ffffff'
    && lightLayout.hoverlabel.font.color === '#0f172a');
A.applyTheme('dark', true);
A.drawPlot(resAB, pgVis);
chk('切回深色模式恢复暗色 Plotly 画布配色',
    A.S.theme === 'dark'
    && CAPTURED.newPlot.layout.font.color === '#8b98a5'
    && CAPTURED.newPlot.layout.xaxis.gridcolor === '#2c3744'
    && CAPTURED.newPlot.layout.hoverlabel.bgcolor === '#1b232b');

// 3/4 Y轴紧凑边距与位置
{
  const g3 = A.computeMultiYGeometry(1024, 3);
  const g4 = A.computeMultiYGeometry(1024, 4);
  chk('computeMultiYGeometry 3轴与4轴不重复叠加左右 margin',
      g3.mr === 58 && g3.ml === 48 && g3.xDom[0] === 0 && g3.xDom[1] > 0.92 && g3.xDom[1] < 0.96
      && g4.mr === 58 && g4.ml === 48 && g4.xDom[0] > 0.04 && g4.xDom[0] < 0.09);

  A.S.multiY = true;
  const res3 = {
    t: T,
    timeStrings: T.map((x) => '2026-11-26 13:04:' + x),
    series: [
      { axis: 1, key: 'pos', label: '位置', unit: '°', group: 'analog', ok: true, values: [10, 20, 30, 40, 50] },
      { axis: 1, key: 'spd', label: '速度', unit: '°/s', group: 'analog', ok: true, values: [-2, 0, 2, 4, 8] },
      { axis: 1, key: 'cur', label: '电流', unit: 'A', group: 'analog', ok: true, values: [-30, -10, 0, 10, 20] },
      { axis: 1, key: 'vol', label: '电压', unit: 'V', group: 'analog', ok: true, values: [500, 520, 540, 560, 580] },
    ],
  };
  const pg3 = A.makePage([
    { axis: 1, key: 'pos', label: '位置', unit: '°' },
    { axis: 1, key: 'spd', label: '速度', unit: '°/s' },
    { axis: 1, key: 'cur', label: '电流', unit: 'A' },
  ]);
  A.drawPlot(res3, pg3);
  const l3 = CAPTURED.newPlot.layout;
  chk('3Y轴时第3轴贴合纸面右边界 position=1 且右侧 margin=58 不留大片空白',
      l3.margin.r === 58 && l3.yaxis3.position === 1 && Array.isArray(l3.xaxis.domain) && l3.xaxis.domain[1] > 0.93);

  const pg4 = A.makePage([
    { axis: 1, key: 'pos', label: '位置', unit: '°' },
    { axis: 1, key: 'spd', label: '速度', unit: '°/s' },
    { axis: 1, key: 'cur', label: '电流', unit: 'A' },
    { axis: 1, key: 'vol', label: '电压', unit: 'V' },
  ]);
  A.drawPlot(res3, pg4);
  const l4 = CAPTURED.newPlot.layout;
  chk('4Y轴时第4轴贴合纸面左边界 position=0 且左侧紧凑 margin=48',
      l4.margin.l === 48 && l4.margin.r === 58 && l4.yaxis4.position === 0 && l4.xaxis.domain[0] > 0.04);
  A.S.multiY = false;
}

// 控制字心跳及各类 bit 位信号均使用阶梯线 hv，纯模拟量保持 linear
{
  const resStep = {
    t: T,
    timeStrings: T.map((x) => '2026-11-26 13:04:' + x),
    series: [
      { axis: 1, key: 'guPit_StatWord[0].bit7_Heartbeat', label: 'bit7 心跳信号', unit: '', group: 'state', bit: 7, ok: true, values: [1, 0, 1, 0, 1] },
      { axis: 1, key: 'gPitchPitCtrlWord1[0].bit4_Heartbeat1', label: 'bit4 变桨1心跳信号', unit: '', group: 'ctrl', bit: 4, ok: true, values: [0, 1, 1, 0, 1] },
      { axis: 1, key: 'customFlag', label: 'bit7 自定义位', unit: '', group: 'other', bit: 7, ok: true, values: [0, 0, 1, 1, 0] },
      { axis: 1, key: 'grPitAccelerationX_MPU[0]', label: 'IMU X轴加速度', unit: '', group: 'imu', ok: true, values: [0, 0, 0, 0, 0] },
    ],
  };
  const pgStep = A.makePage(resStep.series.map((s) => ({ axis: s.axis, key: s.key, label: s.label, unit: s.unit })));
  A.drawPlot(resStep, pgStep);
  const trs = CAPTURED.newPlot.traces;
  chk('状态字 bit7 心跳使用阶梯线 hv', trs[0].line.shape === 'hv', trs[0].line.shape);
  chk('控制字心跳（ctrl 分组）使用阶梯线 hv', trs[1].line.shape === 'hv', trs[1].line.shape);
  chk('带 bit 标记的信号（任意分组）使用阶梯线 hv', trs[2].line.shape === 'hv', trs[2].line.shape);
  chk('普通模拟量即使全 0 仍保持直线 linear', trs[3].line.shape === 'linear', trs[3].line.shape);
}

// 驱动器故障位在信号树中也显示 bit 标签
{
  const faultEl = A.createSigItem(
    { axis: 1 },
    { group: 'fault' },
    { key: 'PFU32_1_bit00_L0001', label: 'L0001 过载报警', unit: '', group: 'fault', bit: 0, code: 'L0001', level: 'alarm' },
    true,
    false
  );
  const bt = faultEl.item.children.find((c) => c.className === 'bit-tag');
  const nm = faultEl.item.children.find((c) => c.className === 'sig-name');
  chk('驱动器故障树节点在名称前显示 bit 标签',
      !!bt && bt.textContent === 'bit0' && !!nm && nm.textContent === 'L0001 过载报警');
}

// 多文件独立工作区与切换
async function runMultiFileTests() {
  console.log('');
  console.log('=== 多文件切换与独立绘图区 ===');
  A.S.files = [];
  A.S.activeFileId = null;
  A.S._fileSeq = 0;
  let seriesFetchCount = 0;
  const deletedSids = [];
  const origFetch = global.fetch;

  const mkOv = (sid, fileName, pitchCount) => ({
    sessionId: sid,
    fileName,
    mappingConfig: 'X3',
    pitchSignalCount: pitchCount,
    pfuCoverage: { 1: { vendor: '电力电子2.5代' } },
    meta: { nChannels: 10, duration: 100, triggerTime: 50, nSamples: 5 },
  });
  const mkTree = (labelPrefix) => ({
    axes: [{
      axis: 1,
      groups: [{
        group: 'analog', label: '模拟量',
        signals: [{ key: 'gPitPosEnc1[0]', label: labelPrefix + '位置', unit: '°', group: 'analog', source: 'parsed' }],
      }, {
        group: 'fault', label: '驱动器故障',
        signals: [{ key: 'PFU32_1_bit00_L0001', label: labelPrefix + 'L0001', unit: '', group: 'fault', bit: 0, code: 'L0001', level: 'trip' }],
      }],
    }],
  });

  global.fetch = async (url, init) => {
    const method = (init && init.method) || 'GET';
    if (method === 'DELETE' && url.startsWith('/api/session/')) {
      deletedSids.push(url.split('/').pop());
      return { ok: true, status: 200, json: async () => ({ ok: true, closed: true }) };
    }
    if (url.startsWith('/api/signals/')) {
      const sid = url.split('/').pop();
      return { ok: true, status: 200, json: async () => mkTree(sid + '_') };
    }
    if (url.startsWith('/api/events/')) {
      return { ok: true, status: 200, json: async () => ({ events: [], checks: [], checkSummary: [], commQuality: null }) };
    }
    if (url.startsWith('/api/snapshot/')) {
      return { ok: true, status: 200, json: async () => ({ faults: [] }) };
    }
    if (url === '/api/series') {
      seriesFetchCount += 1;
      const body = JSON.parse((init && init.body) || '{}');
      const sid = body.sessionId;
      return {
        ok: true, status: 200,
        json: async () => ({
          t: T,
          timeStrings: T.map((x) => '2026-11-26 13:04:' + x),
          series: (body.keys || []).map((k) => ({
            axis: k.axis, key: k.key, label: sid + '_' + k.key, unit: k.key.includes('Pos') ? '°' : '',
            group: k.key.includes('Pos') ? 'analog' : 'fault',
            ok: true, values: k.key.includes('Pos') ? [10, 20, 30, 40, 50] : [0, 0, 1, 0, 0],
          })),
        }),
      };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };

  try {
    const recA = await A.afterLoad(mkOv('sidA', 'WTG01.sec', 20));
    A.S.pages = [A.makePage([{ axis: 1, key: 'gPitPosEnc1[0]', label: '位置', unit: '°' }])];
    A.S.curPage = 0;
    A.S.cursorA = 1.5;
    await A.redraw();
    A.S.plotEl.layout = { xaxis: { range: [1, 3] }, yaxis: { range: [15, 45] } };

    const recB = await A.afterLoad(mkOv('sidB', 'WTG02.sec', 22));
    chk('加载第2个文件后共保留2个文件会话且新文件绘图区默认独立为空',
        A.S.files.length === 2 && A.S.sessionId === 'sidB' && A.S.pages[0].curves.length === 0);

    A.S.pages = [A.makePage([{ axis: 1, key: 'PFU32_1_bit00_L0001', label: 'L0001', unit: '' }])];
    await A.redraw();
    const fetchCountBeforeSwitch = seriesFetchCount;

    A.switchToFile(recA.id);
    chk('切回文件A恢复文件A的会话、独立曲线、游标与缩放缓存（零重复请求）',
        A.S.sessionId === 'sidA'
        && A.S.pages[0].curves[0].key === 'gPitPosEnc1[0]'
        && A.S.cursorA === 1.5
        && seriesFetchCount === fetchCountBeforeSwitch
        && CAPTURED.newPlot.traces[0].name.indexOf('sidA_gPitPosEnc1[0]') !== -1);

    A.switchToFile(recB.id);
    chk('再切回文件B恢复文件B的独立曲线',
        A.S.sessionId === 'sidB'
        && A.S.pages[0].curves[0].key === 'PFU32_1_bit00_L0001'
        && CAPTURED.newPlot.traces[0].name.indexOf('sidB_PFU32_1_bit00_L0001') !== -1);

    await A.afterLoad(mkOv('sidB2', 'WTG02.sec', 22), { replaceFileId: recB.id, preservePages: true, activate: true });
    chk('重载文件B配置时原地更新不新增重复标签且保留曲线',
        A.S.files.length === 2 && A.S.sessionId === 'sidB2' && A.S.pages[0].curves[0].key === 'PFU32_1_bit00_L0001');

    A.closeFile(recB.id);
    chk('关闭文件B释放后端会话并自动切回文件A',
        deletedSids.includes('sidB2') && A.S.files.length === 1 && A.S.sessionId === 'sidA');

    A.closeFile(recA.id);
    chk('关闭最后一个文件后工作区复位并隐藏首行文件选择器',
        deletedSids.includes('sidA') && A.S.files.length === 0 && A.S.sessionId === null && getEl('filePicker').hidden === true);

    chk('事件时间线默认视图为表格列表 table', A.S.evViewMode === 'table');

    A.S.sessionId = 'sid_tl';
    A.S.overview = { meta: { duration: 100, triggerTime: 50 } };
    A.S.evTimeBounds = { min: 0, max: 100 };
    A.S.modeSegments = {
      1: [{ s: 0, e: 45, mode: '自动运行' }, { s: 45, e: 100, mode: '紧急顺桨' }],
      2: [{ s: 0, e: 100, mode: '自动运行' }],
      3: [{ s: 0, e: 100, mode: '自动运行' }],
    };
    A.S.events = [
      { t: 10.0, axis: 1, kind: 'mode', code: '模式', desc: '自动' },
      { t: 10.1, axis: 1, kind: 'state', code: 'bit0', desc: '允许' },
      { t: 60.0, axis: 1, kind: 'ctrl', code: 'bit1', desc: '指令' },
      { t: 50.0, endT: 58.0, axis: 1, kind: 'fault', level: 'trip', code: 'L0001', desc: '过载' },
    ];
    A.S.evTlRange = null;
    A.S.sharedXRange = { min: 20, max: 70 };
    const cl = A.clusterTimelineEvents(
      A.S.events.filter((e) => e.kind !== 'fault'),
      (t) => t * 10,
      8
    );
    chk('clusterTimelineEvents 合并紧密点事件并保留独立点事件',
        cl.length === 2 && cl[0].items.length === 2 && cl[1].items.length === 1,
        'clusters=' + cl.length);

    A.setEventViewMode('timeline');
    chk('setEventViewMode(timeline) 隐藏表格并显示图形区且持久化',
        getEl('evTimelineBox').hidden === false
        && getEl('evTableWrap').hidden === true
        && global.localStorage.getItem('pitch_ev_view_v2') === 'timeline');

    A.setEventViewMode('table');
    chk('setEventViewMode(table) 隐藏图形区并显示表格',
        getEl('evTimelineBox').hidden === true && getEl('evTableWrap').hidden === false);

    A.setEventViewMode('split');
    const svg = getEl('evTlSvg');
    const faultRects = svg.children.filter((c) => c.attrs && c.attrs.class === 'ev-tl-fault');
    const clusterNodes = svg.children.filter((c) => c.attrs && c.attrs.class === 'ev-tl-cluster');
    const dots = svg.children.filter((c) => c.attrs && c.attrs.class === 'ev-tl-dot');
    const winRect = svg.children.find((c) => c.attrs && c.attrs.class === 'ev-tl-win');
    chk('renderEventTimeline 在 split 模式渲染故障区间、聚簇节点与波形可见窗',
        getEl('evTimelineBox').hidden === false
        && getEl('evTableWrap').hidden === false
        && faultRects.length === 1
        && clusterNodes.length === 1
        && dots.length === 1
        && winRect && Number(winRect.attrs.width) > 0 && winRect.attrs.opacity === '1',
        `fault=${faultRects.length},cl=${clusterNodes.length},dot=${dots.length},winW=${winRect && winRect.attrs.width}`);

    const clNode = clusterNodes[0];
    const hasNativeTitle = clNode.children.some((c) => c.tagName === 'title');
    if (clNode._listeners && clNode._listeners.mouseenter) {
      clNode._listeners.mouseenter.forEach((fn) => fn({ clientX: 240, clientY: 160 }));
    }
    const pop = getEl('evTlPop');
    const popList = pop.children[1];
    const popTxt = popList ? popList.children.map((r) => r.innerHTML).join('\n') : '';
    chk('悬停带数字聚簇节点时只弹出定制详情浮窗（无重复原生 title 提示）',
        !hasNativeTitle
        && pop.hidden === false
        && pop.children.length === 2
        && popList && popList.children.length === 2
        && popTxt.indexOf('自动') !== -1 && popTxt.indexOf('允许') !== -1
        && getEl('evTlDetail').children.some((c) => c.className === 'ev-tl-detail-chip'));

    const dotNode = dots[0];
    const dotHasTitle = dotNode.children.some((c) => c.tagName === 'title');
    if (dotNode._listeners && dotNode._listeners.mouseenter) {
      dotNode._listeners.mouseenter.forEach((fn) => fn({ clientX: 300, clientY: 160 }));
    }
    const dotPopList = pop.children[1];
    const dotPopTxt = dotPopList ? dotPopList.children.map((r) => r.innerHTML).join('\n') : '';
    chk('悬停单事件圆点与故障条统一使用 #evTlPop 详情浮窗（无原生 title）',
        !dotHasTitle
        && !faultRects[0].children.some((c) => c.tagName === 'title')
        && pop.hidden === false
        && dotPopList && dotPopList.children.length === 1
        && dotPopTxt.indexOf('指令') !== -1);

    const cmpSample = [
      { t: 0, endT: 92, axis: -1, code: '机型代号', desc: '三轴不一致: 轴1=255, 轴2=252, 轴3=254', signals: [{ axis: 1, key: 'k1' }] },
      { t: 96, endT: 96, axis: -1, code: '机型代号', desc: '三轴不一致: 轴1=255, 轴2=254, 轴3=255', signals: [{ axis: 1, key: 'k1' }] },
      { t: 105, endT: 140, axis: -1, code: '机型代号', desc: '三轴不一致: 轴1=255, 轴2=254, 轴3=253', signals: [{ axis: 1, key: 'k1' }] },
      { t: 120, endT: 122, axis: -1, code: '变桨版本号', desc: '三轴不一致: 轴1=2020, 轴2=2021, 轴3=2020', signals: [{ axis: 1, key: 'v1' }] },
    ];
    const cmpGroups = A.groupCompareChecks(cmpSample);
    chk('groupCompareChecks 按检查项聚合同类不一致并汇总三轴数值区间与累计时长',
        cmpGroups.length === 2
        && cmpGroups[0].count === 3
        && Math.abs(cmpGroups[0].totalDuration - 127) < 1e-6
        && cmpGroups[0].summaryDesc.indexOf('共 3 段') !== -1
        && cmpGroups[0].summaryDesc.indexOf('轴1=255') !== -1
        && cmpGroups[0].summaryDesc.indexOf('轴2=252~254') !== -1
        && cmpGroups[0].summaryDesc.indexOf('轴3=253~255') !== -1
        && cmpGroups[1].count === 1);

    A.S.checks = cmpSample;
    A.S.checkSummary = [];
    A.S._cmpExpanded = new Set();
    A.renderCompare();
    const cmpRows = getEl('compareTable').querySelector('tbody').children;
    const grpRow = cmpRows.find((r) => r.className === 'cmp-group-row');
    const subRows = cmpRows.filter((r) => r.className === 'cmp-sub-row');
    const singleRow = cmpRows.filter((r) => r.className === 'cmp-row');
    const expBtn = grpRow && grpRow.querySelector('.cmp-exp-btn');
    const collapsedOk = !!grpRow && subRows.length === 3 && subRows.every((r) => r.hidden === true) && singleRow.length === 1;
    if (expBtn && expBtn._listeners && expBtn._listeners.click) {
      expBtn._listeners.click.forEach((fn) => fn({ stopPropagation() {} }));
    }
    const expandedOk = subRows.every((r) => r.hidden === false) && expBtn.textContent.indexOf('收起') !== -1;
    if (expBtn && expBtn._listeners && expBtn._listeners.click) {
      expBtn._listeners.click.forEach((fn) => fn({ stopPropagation() {} }));
    }
    const reCollapsedOk = subRows.every((r) => r.hidden === true) && expBtn.textContent.indexOf('展开') !== -1;
    chk('renderCompare 默认折叠多条同类不一致，点击展开/收起按钮可切换明细行显示',
        collapsedOk && expandedOk && reCollapsedOk);

    A.S.commQuality = {
      overallGrade: '一般',
      overallText: '轴2检测到中断',
      hasAlert: true,
      axes: [
        { axis: 1, grade: '优秀', onlinePct: 100, flips: 100, ctrlStatus: '正常', medianPeriod: 0.04, maxGap: 0.06, dropCount: 0, dropDuration: 0, canDropCount: 0, canDropDuration: 0 },
        { axis: 2, grade: '较差', onlinePct: 90, flips: 80, ctrlStatus: '异常', medianPeriod: 0.04, maxGap: 0.5, dropCount: 1, dropDuration: 0.5, canDropCount: 0, canDropDuration: 0 },
      ],
      incidents: [
        { axis: 2, severity: 'bad', kindLabel: '心跳中断', t: 12.0, endT: 12.5, duration: 0.5, desc: '轴2心跳停止 0.50s' },
      ],
    };
    A.renderCommQuality();
    const commIncTbl = getEl('commIncTable');
    const commAxRows = getEl('commAxesTable').querySelector('tbody').children;
    const commIncRows = commIncTbl.querySelector('tbody').children;
    const ax1HasDetail = commAxRows[0].innerHTML.indexOf('comm-btn-detail') !== -1;
    const ax2HasDetail = commAxRows[1].innerHTML.indexOf('comm-btn-detail') !== -1;
    const defaultHiddenOk = commIncTbl.hidden === true && !ax1HasDetail && ax2HasDetail && commIncRows[0].hidden === true;
    const detailBtn = commAxRows[1].querySelector('.comm-btn-detail');
    if (detailBtn && detailBtn._listeners && detailBtn._listeners.click) {
      detailBtn._listeners.click.forEach((fn) => fn({ stopPropagation() {} }));
    }
    const openOk = commIncTbl.hidden === false && commIncRows[0].hidden === false && detailBtn.textContent === '收起详细';
    if (detailBtn && detailBtn._listeners && detailBtn._listeners.click) {
      detailBtn._listeners.click.forEach((fn) => fn({ stopPropagation() {} }));
    }
    const closeOk = commIncTbl.hidden === true && detailBtn.textContent === '显示详细';
    chk('renderCommQuality 默认隐藏下方明细表，仅中断轴显示详细按钮且可切换展开/收起',
        defaultHiddenOk && openOk && closeOk);

    // #probe 悬浮标签：过滤隐藏曲线（c.hidden + 图例 legendonly）并计算 (较第1条 ±Δy)
    const probeSeries = {
      t: [0, 1, 2, 3],
      timeStrings: ['00:00.000', '00:01.000', '00:02.000', '00:03.000'],
      series: [
        { axis: 1, key: 'pos1', label: '位置', unit: '°', ok: true, values: [10, 12, 15, 18] },
        { axis: 2, key: 'pos2', label: '位置', unit: '°', ok: true, values: [10, 12.5, 16, 18] },
        { axis: 3, key: 'pos3', label: '位置', unit: '°', ok: true, values: [10, 11.5, 14, 18] },
        { axis: 1, key: 'vbus', label: '母线电压', unit: 'V', ok: true, values: [600, 610, 620, 630] },
      ],
    };
    const probePage = A.makePage([
      { axis: 1, key: 'pos1', label: '位置', unit: '°' },
      { axis: 2, key: 'pos2', label: '位置', unit: '°' },
      { axis: 3, key: 'pos3', label: '位置', unit: '°' },
      { axis: 1, key: 'vbus', label: '母线电压', unit: 'V' },
    ]);
    const pmAll = A.buildHoverProbeModel(probeSeries, probePage, 2.0, null, null);
    chk('buildHoverProbeModel 多条同单位曲线从第2条起计算 (较第1条 ±Δy)',
        !!pmAll && pmAll.rows.length === 4
        && pmAll.rows[0].dyPeer === null
        && Math.abs(pmAll.rows[1].dyPeer - 1.0) < 1e-6
        && Math.abs(pmAll.rows[2].dyPeer - (-1.0)) < 1e-6
        && pmAll.rows[3].dyPeer === null);

    // 隐藏第1条（图例 legendonly）且第2条通过 c.hidden 隐藏 -> 第3条变为新的第1条，仅展示可见两条
    probePage.subplots[0].curves[1].hidden = true;
    const mockPlotData = [
      { visible: 'legendonly' },
      { visible: 'legendonly' },
      { visible: true },
      { visible: true },
    ];
    const pmVis = A.buildHoverProbeModel(probeSeries, probePage, 2.0, null, mockPlotData);
    chk('buildHoverProbeModel 自动过滤 c.hidden 与图例 legendonly 隐藏曲线且不显示在标签中',
        !!pmVis && pmVis.rows.length === 2
        && pmVis.rows[0].axis === 3 && pmVis.rows[0].dyPeer === null
        && pmVis.rows[1].key === 'vbus' && pmVis.rows[1].dyPeer === null);

    probePage.subplots[0].curves[1].hidden = false;
    A.S.lastSeries = probeSeries;
    A.S.pages = [probePage];
    A.S.curPage = 0;
    A.S.plotEl = {
      data: [{ visible: 'legendonly' }, { visible: true }, { visible: true }, { visible: true }],
      _fullLayout: { _size: { l: 0, t: 0, w: 800, h: 400 }, xaxis: { _offset: 0, _length: 800 } },
      layout: { xaxis: { range: [0, 3] } },
    };
    getEl('chkProbe').checked = true;
    A.renderHoverProbe(2.0, 300, 200, null);
    const probeEl = getEl('probe');
    chk('renderHoverProbe 仅渲染可见曲线（隐藏轴1后以轴2为第1条算出轴3较第1条 -2.0000）并对齐数值单位列',
        probeEl.hidden === false
        && probeEl.innerHTML.indexOf('class="probe-grid"') !== -1
        && probeEl.innerHTML.indexOf('class="probe-unit"') !== -1
        && probeEl.innerHTML.indexOf('轴1 位置') === -1
        && probeEl.innerHTML.indexOf('轴2 位置') !== -1
        && probeEl.innerHTML.indexOf('-2.0000') !== -1);

    A.S.signalTree = {
      axes: [
        { axis: 1, groups: [{ name: '模拟量', signals: [{ key: 'CustomPos_Axis1', label: '编码器位置', unit: '°' }] }] },
      ],
    };
    const resolvedPos = A.resolveAxisSignal(1, 'gPitPosEnc1[0]', [/编码器位置/, /桨叶位置/]);
    chk('resolveAxisSignal 在非 X3 键名映射下可按中文信号名称兜底匹配',
        !!resolvedPos && resolvedPos.key === 'CustomPos_Axis1');
  } finally {
    global.fetch = origFetch;
  }

  console.log('');
  console.log('结果: ' + pass + ' 通过, ' + fail + ' 失败');
  process.exit(fail ? 1 : 0);
}

runMultiFileTests().catch((err) => {
  console.error(err);
  process.exit(1);
});