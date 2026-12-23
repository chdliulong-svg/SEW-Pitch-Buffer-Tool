/* test_frontend.js —— Web 前端拖放逻辑测试（无需浏览器）
   用最小 DOM 桩加载 app.js，验证拖放打开文件的行为：
     - 四个拖放事件均已注册
     - dragenter/dragleave 用计数抵消子元素抖动
     - dragover / drop 正确阻止浏览器默认行为
     - 非文件拖拽（如选中文字）不受干扰
     - 非 .sec 文件被拒绝并提示
   用法: node src/test_frontend.js
*/
'use strict';
const fs = require('fs');
const path = require('path');

// ---------- 最小 DOM 桩 ----------
function makeEl(id) {
  return {
    id, hidden: false, value: '', textContent: '', className: '',
    innerHTML: '', style: {}, dataset: {},
    _listeners: {},
    classList: {
      _s: new Set(),
      add(c) { this._s.add(c); },
      remove(c) { this._s.delete(c); },
      toggle(c, on) { if (on === undefined) on = !this._s.has(c); on ? this._s.add(c) : this._s.delete(c); return on; },
      contains(c) { return this._s.has(c); },
    },
    addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); },
    removeEventListener() {},
    appendChild() {}, remove() {}, querySelectorAll() { return []; },
    querySelector() { return null; }, setAttribute() {}, getAttribute() { return null; },
    offsetParent: null, focus() {}, click() {},
  };
}

const els = {};
const getEl = (id) => (els[id] = els[id] || makeEl(id));

const bodyEl = makeEl('body');

// 页签 / 面板桩（供折叠逻辑测试）
function makeTab(name) {
  const el = makeEl('tab-' + name);
  el.dataset = { tab: name };
  return el;
}
const tabEls = [makeTab('overview'), makeTab('events'), makeTab('info')];
const paneEls = [makeEl('pane-overview'), makeEl('pane-events'), makeEl('pane-info')];
paneEls.forEach((p) => (p.id = p.id));

const winListeners = {};
global.window = {
  addEventListener(t, fn) { (winListeners[t] = winListeners[t] || []).push(fn); },
  removeEventListener() {},
  location: { search: '' },
  setTimeout, clearTimeout,
};
const docEl = makeEl('html');
const _ls = {};
global.localStorage = {
  getItem(k) { return Object.prototype.hasOwnProperty.call(_ls, k) ? _ls[k] : null; },
  setItem(k, v) { _ls[k] = String(v); },
  removeItem(k) { delete _ls[k]; },
};
global.document = {
  documentElement: docEl,
  getElementById: getEl,
  body: bodyEl,
  querySelectorAll(sel) {
    // 让 .tab / .tab-pane 选择器返回真实桩元素，便于测试折叠与页签逻辑
    if (sel === '.tab') return tabEls;
    if (sel === '.tab-pane') return paneEls;
    return [];
  },
  querySelector(sel) {
    if (sel.indexOf('.tab[data-tab="info"]') === 0) return tabEls[2] || makeEl('tabInfo');
    return makeEl('q');
  },
  createElement() { return makeEl('created'); },
  addEventListener() {},
};
global.location = global.window.location;
global.fetch = async () => ({ ok: true, status: 200, json: async () => ({ samples: [] }) });
global.FormData = class { append() {} };
global.AbortController = class { constructor() { this.signal = {}; } abort() {} };
global.prompt = () => null;
global.URLSearchParams = class { constructor() {} get() { return null; } };
// Node 24 中 navigator 是只读 getter，需用 defineProperty 覆盖
try {
  Object.defineProperty(global, 'navigator', {
    value: { userAgent: 'node' }, configurable: true, writable: true,
  });
} catch (e) { /* 已是可写则忽略 */ }
global.performance = { now: () => Date.now() };
global.requestAnimationFrame = (fn) => setTimeout(fn, 0);
global.uPlot = function () { return { destroy() {}, setSize() {}, setData() {}, on() {}, root: makeEl('root') }; };

// ---------- 加载被测代码 ----------
// 某些环境下 __dirname 在含中文路径上会被错误解析，这里用 cwd 兜底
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
for (const fp of JS_PARTS) {
  if (!fs.existsSync(fp)) {
    console.log('找不到前端模块:', fp);
    process.exit(1);
  }
}
const src = JS_PARTS.map((fp) => fs.readFileSync(fp, 'utf8')).join('\n');

// 用 Function 包一层，避免 'use strict' 顶层 const 冲突
try {
  new Function('window', 'document', 'location', 'fetch', 'FormData',
               'AbortController', 'prompt', 'URLSearchParams', 'navigator',
               'performance', 'requestAnimationFrame', 'uPlot', src)(
    global.window, global.document, global.location, global.fetch, global.FormData,
    global.AbortController, global.prompt, global.URLSearchParams, global.navigator,
    global.performance, global.requestAnimationFrame, global.uPlot);
} catch (e) {
  console.log('加载 app.js 失败:', e.message);
  process.exit(1);
}

// ---------- 测试 ----------
let pass = 0, fail = 0;
function chk(name, cond, detail) {
  if (cond) { pass++; console.log('  [PASS] ' + name + (detail ? '  ' + detail : '')); }
  else { fail++; console.log('  [FAIL] ' + name + (detail ? '  ' + detail : '')); }
}

function fire(type, ev) {
  const l = winListeners[type] || [];
  let prevented = false;
  const e = Object.assign({
    preventDefault() { prevented = true; },
    stopPropagation() {},
  }, ev);
  l.forEach((fn) => fn(e));
  return prevented;
}

function fileEvent(files, types) {
  const dt = {
    types: types || ['Files'],
    items: files.map((f) => ({ kind: 'file', type: f.type || '' })),
    files,
    dropEffect: '',
  };
  return { dataTransfer: dt };
}

const secFile = { name: 'F374.sec', size: 1234, type: '' };
const txtFile = { name: 'notes.txt', size: 10, type: 'text/plain' };

console.log('=== 拖放功能测试 ===');

// 1) 注册了四个拖放事件
chk('注册 dragenter', (winListeners['dragenter'] || []).length >= 1);
chk('注册 dragover', (winListeners['dragover'] || []).length >= 1);
chk('注册 dragleave', (winListeners['dragleave'] || []).length >= 1);
chk('注册 drop', (winListeners['drop'] || []).length >= 1);

// 2) 拖入文件 -> 显示提示层
fire('dragenter', fileEvent([secFile]));
chk('dragenter 显示拖放层', bodyEl.classList.contains('dragging-file'));

// 3) dragover 必须阻止默认（否则浏览器直接打开文件）
const preventedOver = fire('dragover', fileEvent([secFile]));
chk('dragover 阻止默认行为', preventedOver === true);

// 4) 嵌套子元素导致的多次 enter/leave 用计数抵消：enter x2 + leave x1 仍应显示
fire('dragenter', fileEvent([secFile]));
fire('dragleave', fileEvent([secFile]));
chk('嵌套 enter/leave 计数正确（仍显示）', bodyEl.classList.contains('dragging-file'));

// 5) 完全离开 -> 隐藏
fire('dragleave', fileEvent([secFile]));
chk('完全离开后隐藏拖放层', !bodyEl.classList.contains('dragging-file'));

// 6) drop 阻止默认
const preventedDrop = fire('drop', fileEvent([secFile]));
chk('drop 阻止默认行为', preventedDrop === true);
chk('drop 后隐藏拖放层', !bodyEl.classList.contains('dragging-file'));

// 7) 非文件拖入（如选中文字）不应激活提示层
fire('dragleave', fileEvent([secFile]));
bodyEl.classList.remove('dragging-file');
const preventedNoFiles = fire('dragover', { dataTransfer: { types: ['text/plain'], items: [], files: [] } });
chk('非文件 drag 不激活提示层', !bodyEl.classList.contains('dragging-file'));
chk('非文件 drag 不阻止默认', preventedNoFiles === false);

// 8) 非 .sec 文件被拒绝
let toastMsg = '';
(() => {
  fire('drop', fileEvent([txtFile]));
})();
// toast 内容在 elToast.textContent
const t = getEl('toast');
chk('非 .sec 文件被拒绝并提示', /仅支持/.test(t.textContent), JSON.stringify(t.textContent));

// ============================================================
// 布局折叠：上方信息面板默认隐藏，故障字面板可折叠
// ============================================================
console.log('');
console.log('=== 布局折叠测试 ===');

const tabBody = getEl('tabBody');
const btnToggle = getEl('btnTabToggle');
const faultsWrap = getEl('faultsWrap');
const faultsHead = getEl('faultsHead');
const faultsCaret = getEl('faultsCaret');

// 1) 默认收起：真实 HTML 中 <div id="tabBody" hidden>，
//    桩元素默认 hidden=false，这里按 HTML 声明对齐
const htmlSrc = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const htmlSaysHidden = /id="tabBody"[^>]*\shidden/.test(htmlSrc);
tabBody.hidden = htmlSaysHidden;
chk('HTML 声明 tabBody 默认隐藏', htmlSaysHidden);
chk('上方信息面板默认隐藏', tabBody.hidden === true);

// 2) 点折叠按钮 -> 展开
const clickToggle = () => {
  (btnToggle._listeners['click'] || []).forEach((fn) => fn({ preventDefault() {} }));
};
tabBody.hidden = true;
clickToggle();
chk('点折叠按钮展开面板', tabBody.hidden === false);
chk('展开时 body 加 tab-open 类', bodyEl.classList.contains('tab-open'));
chk('展开时箭头为 ▾', btnToggle.textContent === '▾', JSON.stringify(btnToggle.textContent));

// 3) 再点一次 -> 收起
clickToggle();
chk('再点折叠按钮收起面板', tabBody.hidden === true);
chk('收起时移除 tab-open 类', !bodyEl.classList.contains('tab-open'));
chk('收起时箭头为 ▸', btnToggle.textContent === '▸', JSON.stringify(btnToggle.textContent));

// 4) 点击具体页签 -> 自动展开
tabBody.hidden = true;
(tabEls[1]._listeners['click'] || []).forEach((fn) => fn({ preventDefault() {} }));
chk('点击页签自动展开面板', tabBody.hidden === false);
chk('页签切换 active 正确', tabEls[1].classList.contains('active')
    && !tabEls[0].classList.contains('active'));

// 5) 曲线统计与故障分析页签存在
chk('存在曲线统计页签 #pane-stats', htmlSrc.indexOf('id="pane-stats"') !== -1);
chk('存在驱动器故障页签 #pane-faults', htmlSrc.indexOf('id="pane-faults"') !== -1 && />驱动器故障(<span[^>]*><\/span>)?<\/button>/.test(htmlSrc));

// ============================================================
// 绘图工具栏 / 右键菜单
// ============================================================
console.log('');
console.log('=== 绘图库：Plotly ===');

// 库文件已本地化（不依赖外网 CDN）
const vendorDir = path.join(ROOT, 'web', 'static', 'vendor');
chk('plotly.min.js 已本地化',
    fs.existsSync(path.join(vendorDir, 'plotly.min.js')));
const plotlySize = fs.existsSync(path.join(vendorDir, 'plotly.min.js'))
  ? fs.statSync(path.join(vendorDir, 'plotly.min.js')).size : 0;
chk('plotly 体积合理（>1MB）', plotlySize > 1024 * 1024,
    (plotlySize / 1048576).toFixed(2) + ' MB');

chk('index.html 引用 plotly.min.js',
    /vendor\/plotly\.min\.js/.test(htmlSrc));
chk('index.html 不再引用 uPlot',
    htmlSrc.indexOf('uPlot') === -1);

// 源码层面：彻底迁移到 Plotly
chk('源码使用 Plotly.newPlot', /Plotly\.newPlot\(/.test(src));
chk('源码无 uPlot 实例化', src.indexOf('new uPlot') === -1);
chk('源码无 uPlot 残留 API（setScale/setSelect/posToVal）',
    !/setScale\(|setSelect\(|posToVal\(/.test(src));
chk('源码无 updateProbe（改用 Plotly 原生 hover）',
    src.indexOf('updateProbe') === -1);

console.log('');
console.log('=== 绘图工具栏（Plotly 版） ===');
['plotTools', 'btnModeZoom', 'btnModePan', 'btnZoomIn', 'btnZoomOut',
 'btnZoomTrigger', 'trigSpan', 'winSpan',
 'chkCrosshair', 'chkSnapPoints', 'chkGrid', 'chkTrigger', 'chkNorm', 'chkMultiY',
 'btnAddSubplot', 'subTabs',
 'chkPoints', 'chkLegend', 'chkProbe', 'chkAutoY', 'selWidth',
 'btnFit', 'btnPng', 'curveCount', 'ctxMenu',
 'treePills', 'compareMenu', 'btnMeasureAB', 'abBar', 'btnDisplayMenu', 'displayMenu',
 'btnTpl', 'tplMenu', 'pane-stats', 'statsTable', 'chkStatsWindow', 'emptyGuide',
 'evKindPills', 'evAxisSel', 'evFilter', 'evCount', 'appVersion', 'appCommit'].forEach((id) => {
  chk('HTML 存在 #' + id, htmlSrc.indexOf('id="' + id + '"') !== -1);
});
['chkAutoY', 'selWidth'].forEach((id) => {
  const m = htmlSrc.match(new RegExp('id="' + id + '"', 'g')) || [];
  chk('HTML 无重复 #' + id, m.length === 1, 'count=' + m.length);
});
chk('HTML 已移除独立关闭页按钮 #btnClosePage', htmlSrc.indexOf('id="btnClosePage"') === -1);
chk('HTML 已移除独立删子图按钮 #btnDelSubplot', htmlSrc.indexOf('id="btnDelSubplot"') === -1);
chk('触发点聚焦半宽含 ±0.5s 与 ±1s',
    htmlSrc.indexOf('value="0.5">±0.5s<') !== -1 && htmlSrc.indexOf('value="1">±1s<') !== -1);
chk('HTML 在首行文件名处提供多文件下拉切换 #filePicker / #fileMenu 与信息/关闭按钮（不另占行）',
    htmlSrc.indexOf('id="filePicker"') !== -1
    && htmlSrc.indexOf('id="fileMenu"') !== -1
    && htmlSrc.indexOf('id="btnCurrentFileInfo"') !== -1
    && htmlSrc.indexOf('id="btnCloseCurrentFile"') !== -1
    && htmlSrc.indexOf('id="fileBar"') === -1
    && /id="fileInput"[^>]*\smultiple/.test(htmlSrc));
chk('HTML 网页名称固定为 SPOT 全称', /<title>SPOT — SEW Pitch-buffer Observation Tool<\/title>/.test(htmlSrc));
chk('JS 保持 document.title 固定为 SPOT 全称', /document\.title = 'SPOT — SEW Pitch-buffer Observation Tool'/.test(src));
const cssSrc = fs.readFileSync(path.join(ROOT, 'web', 'static', 'app.css'), 'utf8');
chk('版本号后跟 Git 提交号徽标（同款 ver-badge，空则隐藏）',
    /class="ver-badge ver-commit" id="appCommit"/.test(htmlSrc)
    && /\.ver-badge:empty\{display:none;\}/.test(cssSrc)
    && /h\.commit/.test(src));
chk('左下角按钮栏采用两栏网格布局', /\.panel-foot\{[\s\S]*grid-template-columns:\s*1fr\s+1fr/.test(cssSrc));
chk('左下角含三轴版本号 / 三轴机型代号快捷按钮',
  /id="btnPlotVer"/.test(htmlSrc) && /id="btnPlotType"/.test(htmlSrc));
chk('三轴版本号按钮绑定 gsPitchVersion 系列通道',
  /\$\('btnPlotVer'\)\.addEventListener/.test(src) && /'gsPitchVersion'/.test(src)
  && /gsPitchVersion\$\{a\}/.test(src));
chk('三轴机型代号按钮绑定 AI_Pitch_Pit{n}TypeCode',
  /\$\('btnPlotType'\)\.addEventListener/.test(src) && /AI_Pitch_Pit\$\{a\}TypeCode/.test(src));

chk('启用 Plotly 滚轮缩放', /scrollZoom:\s*true/.test(src));
chk('双击复位由 Plotly 提供', /doubleClick:\s*'reset'/.test(src));
chk('双击判定阈值放宽至 500ms', /doubleClickDelay:\s*500/.test(src));
chk('多子图双击不拦截图例 .legend 与工具条 .modebar', /\.ab-cursor-handle,\s*\.legend,\s*\.modebar/.test(src));
chk('隐藏 logo', /displaylogo:\s*false/.test(src));
chk('响应式尺寸', /responsive:\s*true/.test(src));
chk('modebar 导出 PNG 配置', /toImageButtonOptions/.test(src));
chk('导出走 Plotly.downloadImage', /Plotly\.downloadImage\(/.test(src));
chk('复位走 Plotly.relayout autorange',
    /autorange:\s*true/.test(src));

console.log('');
console.log('=== 阶梯线与联动 ===');
chk('离散信号用阶梯线（shape:hv）', /shape:\s*step \? 'hv' : 'linear'/.test(src));
chk('state/fault 组识别为阶梯',
    /s\.group === 'state' \|\| s\.group === 'fault'/.test(src));
chk('x unified 悬停探针', /hovermode/.test(src));
chk('hover 联动光标时间', /plotly_hover/.test(src));
chk('自动Y按可见X范围重算', /yaxis\.range/.test(src));
chk('右键菜单仍可用', /setupContextMenu/.test(src));
chk('右键菜单含数值探针开关', /数值探针/.test(src));

console.log('');
console.log('=== 缩放/框选算法已移除（交给 Plotly 原生） ===');
chk('wheelZoomRange 已移除（Plotly scrollZoom 承担）',
    src.indexOf('function wheelZoomRange') === -1);
chk('selectBoxToRanges 已移除（Plotly 框选承担）',
    src.indexOf('function selectBoxToRanges') === -1);

console.log('');
console.log('=== 缩放历史（Plotly 无内置，故自建） ===');
chk('HTML 含历史按钮', /id="btnZoomBack"/.test(htmlSrc) && /id="btnZoomFwd"/.test(htmlSrc));
chk('历史栈纯函数存在', /function historyPushPure/.test(src));
chk('relayout 范围解析纯函数存在', /function parseRelayoutRange/.test(src));
chk('监听 plotly_relayout 记录历史', /plotly_relayout/.test(src));
chk('历史按钮已绑定 gotoHistory',
    /btnZoomBack[\s\S]{0,120}gotoHistory/.test(src));
chk('回放时锁定避免回环入栈', /_histLock = true/.test(src));
chk('新建图形时重置历史基线', /histReset\(t\[0\]/.test(src));

console.log('');
console.log('=== 统计表联动 ===');
chk('drawPlot 后调用 renderStats', /renderStats\(res,/.test(src));
chk('统计表填充函数存在', /function renderStats/.test(src));
chk('统计表头含均值/最大/最小/标准差/RMS/点数（在 index.html）',
    /均值/.test(htmlSrc) && /标准差/.test(htmlSrc) && /RMS/.test(htmlSrc) && /点数/.test(htmlSrc));
chk('曲线统计位于最后一个 tab',
    /data-tab="stats"[\s\S]{0,120}tab-spacer/.test(htmlSrc));

console.log('');
console.log('=== 深色/浅色主题切换（类 Antigravity 胶囊开关） ===');
chk('HTML 含深色/浅色主题切换控件 #themeSwitch',
    /id="themeSwitch"/.test(htmlSrc)
    && /id="btnThemeDark"/.test(htmlSrc)
    && /id="btnThemeLight"/.test(htmlSrc));
chk('CSS 含浅色主题变量覆写',
    /:root\[data-theme="light"\]/.test(cssSrc)
    && /\.theme-switch/.test(cssSrc));
const cfgHtmlSrc = fs.readFileSync(path.join(ROOT, 'web', 'config.html'), 'utf8');
const loginHtmlSrc = fs.readFileSync(path.join(ROOT, 'web', 'login.html'), 'utf8');
chk('config.html 与 login.html 均含主题切换按钮',
    /id="themeSwitch"/.test(cfgHtmlSrc) && /id="btnLoginTheme"/.test(loginHtmlSrc));
chk('Web 默认主题为浅色 light',
    window.S.theme === 'light'
    && docEl.dataset.theme === 'light'
    && getEl('btnThemeLight').classList.contains('active')
    && !getEl('btnThemeDark').classList.contains('active'));
window.applyTheme('light', true);
chk('applyTheme(light) 同步 DOM、状态与持久化存储',
    window.S.theme === 'light'
    && docEl.dataset.theme === 'light'
    && bodyEl.classList.contains('theme-light')
    && getEl('btnThemeLight').classList.contains('active')
    && !getEl('btnThemeDark').classList.contains('active')
    && global.localStorage.getItem('pitch_theme_v1') === 'light');
window.applyTheme('dark', true);
chk('applyTheme(dark) 恢复深色主题状态',
    window.S.theme === 'dark'
    && docEl.dataset.theme === 'dark'
    && !bodyEl.classList.contains('theme-light')
    && getEl('btnThemeDark').classList.contains('active')
    && !getEl('btnThemeLight').classList.contains('active')
    && global.localStorage.getItem('pitch_theme_v1') === 'dark');

chk('HTML 含事件时间线视图切换（默认表格列表）、反向过滤框（默认润滑）与 SVG 画布',
    htmlSrc.indexOf('id="evViewSwitch"') !== -1
    && htmlSrc.indexOf('id="evTimelineBox" hidden') !== -1
    && /data-evview="table"[^>]*>列表</.test(htmlSrc)
    && htmlSrc.indexOf('class="pill active" data-evview="table"') !== -1
    && htmlSrc.indexOf('id="evTlSvg"') !== -1
    && htmlSrc.indexOf('id="evTlPop"') !== -1
    && htmlSrc.indexOf('id="evTableWrap"') !== -1
    && htmlSrc.indexOf('id="evTableWrap" hidden') === -1
    && /id="evExcludeFilter"[^>]*value="润滑"/.test(htmlSrc)
    && /id="commIncTable"[^>]*\shidden/.test(htmlSrc)
    && htmlSrc.indexOf('id="btnSingleCursor"') === -1
    && /\.plot-host\.custom-probe\s+\.hoverlayer/.test(cssSrc));

/* ---------- 配置管理页 ---------- */
console.log('\n=== 配置管理页（折叠 / 右键菜单 / 列宽） ===');
const cfgJsSrc = fs.readFileSync(path.join(ROOT, 'web', 'static', 'config.js'), 'utf8');
const cfgCssSrc = fs.readFileSync(path.join(ROOT, 'web', 'static', 'config.css'), 'utf8');

chk('左侧三个分区均可折叠（data-sec + caret + aria）',
    (cfgHtmlSrc.match(/data-sec="(?:map|vendor|bit)"/g) || []).length === 3
    && (cfgHtmlSrc.match(/class="cfg-side-caret"/g) || []).length === 3
    && (cfgHtmlSrc.match(/role="button" tabindex="0" aria-expanded="true"/g) || []).length === 3);
chk('折叠状态持久化并可键盘操作',
    cfgJsSrc.indexOf('spot_cfg_side_collapsed_v1') !== -1
    && /classList\.toggle\('collapsed'/.test(cfgJsSrc)
    && /e\.key === 'Enter' \|\| e\.key === ' '/.test(cfgJsSrc)
    && /\.cfg-side-section\.collapsed \.cfg-side-caret\{transform:rotate\(0deg\)/.test(cfgCssSrc));

chk('三类列表均绑定右键菜单',
    /function openCtxMenu/.test(cfgJsSrc)
    && /function mappingMenuItems/.test(cfgJsSrc)
    && /function vendorMenuItems/.test(cfgJsSrc)
    && /function bitMenuItems/.test(cfgJsSrc)
    && (cfgJsSrc.match(/addEventListener\('contextmenu'/g) || []).length === 3);
chk('右键菜单含重命名 / 创建副本 / 删除',
    /label: '重命名…'/.test(cfgJsSrc) && /async function renameMapping/.test(cfgJsSrc)
    && /label: '创建副本…'/.test(cfgJsSrc) && /async function duplicateMapping/.test(cfgJsSrc)
    && /label: '删除'/.test(cfgJsSrc) && /async function deleteMapping/.test(cfgJsSrc));
chk('默认配置禁止重命名与删除',
    /if \(oldName === CS\.defaultName\)/.test(cfgJsSrc)
    && /if \(name === CS\.defaultName\)/.test(cfgJsSrc));
chk('菜单支持 Esc 关闭与点击外部关闭',
    /e\.key === 'Escape'/.test(cfgJsSrc)
    && /if \(_ctxEl && !_ctxEl\.contains\(e\.target\)\) closeCtxMenu\(\)/.test(cfgJsSrc));
chk('重命名 / 复制走自建输入弹窗（不依赖 window.prompt）',
    /function promptText/.test(cfgJsSrc)
    && !/window\.prompt\s*\(/.test(cfgJsSrc)
    && /id="cfgPrompt"/.test(cfgHtmlSrc));

chk('备注列已从配置表移除（数据字段保留、不再渲染）',
    cfgHtmlSrc.indexOf('<th>备注</th>') === -1
    && !/addInput\(row\.note|addOtherIn\('note'/.test(cfgJsSrc));
chk('搜索配置名功能已移除',
    cfgHtmlSrc.indexOf('cfgSearch') === -1
    && cfgJsSrc.indexOf('filter.cfg') === -1
    && cfgCssSrc.indexOf('.cfg-search') === -1);

function colVsHead(src, tableId) {
  const start = src.indexOf('id="' + tableId + '"');
  if (start < 0) return { cols: -1, heads: -1 };
  const block = src.slice(start, src.indexOf('</thead>', start));
  return {
    cols: (block.match(/<col\s/g) || []).length,
    heads: (block.match(/<th[\s>]/g) || []).length,
  };
}
const sigTables = ['tblAxisProto', 'tblAxisNonProto', 'tblGlobProto', 'tblGlobNonProto'];
const sigCols = sigTables.map((t) => colVsHead(cfgHtmlSrc, t));
chk('四张信号子表 colgroup 宽度数与表头数一致（均为 9 列：含 Buffer 与 高频配置）',
    sigCols.every((c) => c.cols === 9 && c.heads === 9),
    sigCols.map((c, i) => `${sigTables[i]} ${c.cols}/${c.heads}`).join(', '));
chk('分轴信号 / 主控信号两张卡片，各含协议与非协议子表',
    /分轴信号 <span class="cfg-sub">axis_signals<\/span>/.test(cfgHtmlSrc)
    && /主控信号 <span class="cfg-sub">global_signals<\/span>/.test(cfgHtmlSrc)
    && (cfgHtmlSrc.match(/cfg-subsec-head/g) || []).length >= 4
    && (cfgHtmlSrc.match(/>协议信号<\/span>/g) || []).length === 2
    && (cfgHtmlSrc.match(/>非协议信号<\/span>/g) || []).length === 2);
chk('「其他」非协议变量卡片已移除',
    cfgHtmlSrc.indexOf('tblOtherSigs') === -1
    && cfgHtmlSrc.indexOf('「其他」非协议变量') === -1
    && cfgJsSrc.indexOf("CS.cfg['其他']") === -1);
chk('信号表已去掉「类型」列（子表本身即区分协议 / 非协议）',
    !/<th>类型<\/th>/.test(cfgHtmlSrc)
    && !/selType/.test(cfgJsSrc));
chk('旧配置「其他」载入时自动迁移到分轴 / 主控列表',
    /function migrateLegacyOther/.test(cfgJsSrc)
    && /function normalizeCfg/.test(cfgJsSrc)
    && /CS\.cfg = normalizeCfg\(data\)/.test(cfgJsSrc));
chk('左侧配置项形成树：配置节点下挂四个大分类',
    /CFG_SECTIONS/.test(cfgJsSrc)
    && /sec: 'groups'/.test(cfgJsSrc) && /sec: 'axis'/.test(cfgJsSrc)
    && /sec: 'glob'/.test(cfgJsSrc) && /sec: 'faultWords'/.test(cfgJsSrc)
    && /cfg-tree-caret/.test(cfgJsSrc) && /cfg-tree-children/.test(cfgJsSrc)
    && ['cardGroups', 'cardAxis', 'cardGlob', 'cardFaultWords']
      .every((id) => cfgHtmlSrc.indexOf('id="' + id + '"') !== -1));
chk('分类节点切换为单分类视图（右侧只显示该分类）',
    /SECTION_CARDS/.test(cfgJsSrc)
    && /function applySectionView/.test(cfgJsSrc)
    && /section: 'groups'/.test(cfgJsSrc));
chk('映射配置页表格不设高度上限（无内部滚动条）',
    /#paneForm \.cfg-table-wrap\{max-height:none;\}/.test(cfgCssSrc));
chk('点击分类节点跳转并高亮对应卡片',
    /function gotoSection/.test(cfgJsSrc)
    && /scrollIntoView/.test(cfgJsSrc)
    && /classList\.add\('flash'\)/.test(cfgJsSrc));
chk('树展开状态持久化到 localStorage',
    /spot_cfg_tree_expanded_v1/.test(cfgJsSrc)
    && /function toggleTree/.test(cfgJsSrc));
chk('分组定义可编辑（新增 / 改名 / 排序 / 删除）',
    cfgHtmlSrc.indexOf('id="btnAddGroupAxis"') !== -1
    && cfgHtmlSrc.indexOf('id="btnAddGroupGlob"') !== -1
    && /function renderGroups/.test(cfgJsSrc)
    && /function groupListOf/.test(cfgJsSrc)
    && /function countGroupUsage/.test(cfgJsSrc)
    && /function fallbackGroupId/.test(cfgJsSrc)
    && /分组 ID 仅允许字母、数字、下划线、短横线/.test(cfgJsSrc));
chk('分组下拉取自配置（不再固定枚举）',
    /function groupOptions\(scope\)/.test(cfgJsSrc)
    && /groupListOf\(\)\s*\.filter/.test(cfgJsSrc)
    && /groupOptionsFor\(row, scope\)/.test(cfgJsSrc));
chk('分组定义分为「分轴分组定义 / 主控分组定义」两张表',
    cfgHtmlSrc.indexOf('id="tblGroupsAxis"') !== -1
    && cfgHtmlSrc.indexOf('id="tblGroupsGlob"') !== -1
    && /分轴分组定义/.test(cfgHtmlSrc) && /主控分组定义/.test(cfgHtmlSrc)
    && /function groupInScope/.test(cfgJsSrc)
    && /function renderGroupTable/.test(cfgJsSrc));
chk('分轴 / 主控信号的分组下拉按作用域过滤',
    /groupOptionsFor\(row, scope\)/.test(cfgJsSrc)
    && /const scope = \(kind === 'global'\) \? 'global' : 'axis'/.test(cfgJsSrc));
chk('X3 配置内置 groups 且覆盖所有信号用到的分组', (() => {
  let cfg;
  try { cfg = JSON.parse(fs.readFileSync(path.join(ROOT, 'resources', 'mappings', 'X3.json'), 'utf8')); }
  catch (e) { return false; }
  if (!Array.isArray(cfg.groups) || !cfg.groups.length) return false;
  const ids = new Set(cfg.groups.map((g) => g.id));
  const used = new Set();
  (cfg.axis_signals || []).concat(cfg.global_signals || [])
    .forEach((r) => { if (r && r.group) used.add(r.group); });
  if (!Array.from(used).every((g) => ids.has(g))) return false;
  // 每个分组的 scope 必须能覆盖用到它的信号类型
  const scopeOf = {};
  cfg.groups.forEach((g) => { scopeOf[g.id] = g.scope || 'axis'; });
  const okScope = (rows, want) => (rows || []).every((r) => {
    const s = scopeOf[r.group];
    return s === want || s === 'both';
  });
  return okScope(cfg.axis_signals, 'axis') && okScope(cfg.global_signals, 'global');
})());

chk('四张子表各有独立添加按钮',
    ['btnAddAxisProto', 'btnAddAxisNonProto', 'btnAddGlobProto', 'btnAddGlobNonProto']
      .every((id) => cfgHtmlSrc.indexOf('id="' + id + '"') !== -1 && cfgJsSrc.indexOf("bindAddSignal('" + id + "'") !== -1));

/* ---------- /config 保存后通知分析页重解析 ---------- */
const initJsSrc = fs.readFileSync(path.join(ROOT, 'web', 'static', 'js', 'init.js'), 'utf8');
chk('/config 保存配置后广播重解析事件',
    /function notifyReparse/.test(cfgJsSrc)
    && /new BroadcastChannel\(CFG_SYNC_CHANNEL\)/.test(cfgJsSrc)
    && /notifyReparse\(CS\.curName\)/.test(cfgJsSrc));
chk('位表 / 供应商故障字保存后同样广播重解析',
    /notifyReparse\(\{ vendor: CS\.curVendorKey \}\)/.test(cfgJsSrc)
    && /notifyReparse\(\{ vendor: key \}\)/.test(cfgJsSrc)
    && (cfgJsSrc.match(/notifyReparse\(\{\}\)/g) || []).length >= 3);
chk('分析页监听广播并按映射 / 供应商过滤重解析',
    /function reparseLoadedFiles/.test(initJsSrc)
    && /function fileHitByChange/.test(initJsSrc)
    && /new BroadcastChannel\(CFG_SYNC_CHANNEL\)/.test(initJsSrc)
    && /'\/api\/reload\/' \+ f\.sessionId/.test(initJsSrc)
    && /preservePages: true, activate: false/.test(initJsSrc));
chk('广播通道不可用时回退到 storage 事件',
    /addEventListener\('storage'/.test(initJsSrc)
    && /CFG_SYNC_KEY/.test(cfgJsSrc) && /CFG_SYNC_KEY/.test(initJsSrc));
chk('安全与残留清理：config.js 对 missingKeys 转义、init.js 无无效 bitTables、plot.js 无废弃 setupStatsBar',
    /missingKeys[\s\S]*?esc\(/.test(cfgJsSrc)
    && initJsSrc.indexOf('f.bitTables') === -1
    && src.indexOf('setupStatsBar') === -1);

/* ---------- Electron 主进程窗口标题（版本号 + 提交号） ---------- */
const elecSrc = fs.readFileSync(path.join(ROOT, 'electron', 'main.js'), 'utf8');
const titleCoreLine = (elecSrc.match(/const APP_TITLE_CORE = '[^']+';/) || [])[0] || '';
const composeSrc = (elecSrc.match(/function composeTitle\(info\) \{[\s\S]*?\n\}/) || [])[0] || '';
chk('Electron 标题不再写死版本号', titleCoreLine !== '' && !/v\d+\.\d+/.test(titleCoreLine));
chk('Electron 标题从 /api/health 取版本号与提交号',
    /function fetchHealthJson/.test(elecSrc)
    && /path: '\/api\/health'/.test(elecSrc)
    && /composeTitle\(health\)/.test(elecSrc)
    && /createWindow\(port, title\)/.test(elecSrc));
chk('Electron 阻止网页 <title> 覆盖窗口标题',
    /'page-title-updated'/.test(elecSrc) && /event\.preventDefault\(\)/.test(elecSrc));
chk('Electron 标题拼接：v2.5.0 (d85ea40) 形式，缺项时降级', (() => {
  if (!titleCoreLine || !composeSrc) return false;
  let compose;
  try {
    compose = new Function(titleCoreLine + '\n' + composeSrc + '\nreturn composeTitle;')();
  } catch (e) { return false; }
  const core = titleCoreLine.replace(/^[^']*'/, '').replace(/';$/, '');
  return compose({ version: 'v2.5.0', commit: 'd85ea40' }) === core + ' v2.5.0 (d85ea40) — Electron 版'
    && compose({ version: 'v2.5.0' }) === core + ' v2.5.0 — Electron 版'
    && compose({ commit: 'd85ea40' }) === core + ' d85ea40 — Electron 版'
    && compose(null) === core + ' — Electron 版';
})());

/* ---------- 在线 Buffer 获取弹窗 ---------- */
chk('主界面提供在线 Buffer 获取按钮与原生 <dialog> 列表弹窗',
    htmlSrc.indexOf('id="btnOnlineBuffer"') !== -1
    && /<dialog[^>]*id="onlineBufferModal"[^>]*closedby="any"/.test(htmlSrc)
    && ['onlineBufForm', 'olPlatform', 'olStartDate', 'olEndDate', 'olFaultKw', 'olExcludeKw', 'olFaultMode',
        'btnOnlineFullscreen', 'olTable', 'olColGroup', 'olColTime', 'olColPlat', 'olColFault', 'olColFarm', 'olColFilename', 'btnOlResetFilters']
      .every((id) => htmlSrc.indexOf('id="' + id + '"') !== -1)
    && /id="olFaultKw"[^>]*value="变桨"/.test(htmlSrc)
    && /id="olExcludeKw"[^>]*value="润滑"/.test(htmlSrc)
    && htmlSrc.indexOf('>Buffer 路径<') === -1
    && htmlSrc.indexOf('data-sort="turbine"') === -1
    && htmlSrc.indexOf('data-sort="filename"') !== -1
    && htmlSrc.indexOf('Buffer 名称') !== -1
    && /function setupOnlineBufferModal|setupOnlineBufferModal\(\)/.test(initJsSrc)
    && /setupColumnResizers/.test(initJsSrc)
    && /actualFaultCounts/.test(initJsSrc)
    && /is-fullscreen/.test(initJsSrc)
    && /\/api\/online\/query/.test(initJsSrc)
    && /\/api\/online\/open/.test(initJsSrc));

console.log('');
console.log('结果: ' + pass + ' 通过, ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
