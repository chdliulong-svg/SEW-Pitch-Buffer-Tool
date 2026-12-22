'use strict';

const $ = (id) => document.getElementById(id);

const CS = {
  area: 'mapping', // 'mapping' | 'vendor' | 'bit'
  mappings: [],
  defaultName: 'X3',
  curName: null,
  cfg: null,
  vendors: [],
  curVendorKey: null,
  vendorSpec: null,
  bitTables: [],
  curBitKey: null,
  bitTable: null,
  manuTable: null,
  meta: { groups: [], bitTables: [], enumTables: [] },
  mode: 'form', // 'form' | 'json'
  dirty: false,
  filter: { axis: '', glob: '', vf: '', bt: '' },
  section: 'groups',   // 左侧树当前显示的分类（groups / axis / glob / faultWords）
};

function toast(msg, isErr) {
  const el = $('toast');
  if (!el) return;
  el.textContent = msg;
  el.className = 'toast' + (isErr ? ' err' : '');
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { el.hidden = true; }, 3200);
}

async function api(url, opts) {
  const r = await fetch(url, opts);
  if (r.status === 401) {
    const nxt = encodeURIComponent(window.location.pathname + window.location.search);
    window.location.href = '/login?next=' + nxt;
    throw new Error('未登录或会话已过期');
  }
  const txt = await r.text();
  let data = null;
  try { data = txt ? JSON.parse(txt) : null; } catch (e) {}
  if (!r.ok) {
    const msg = (data && data.detail) ? data.detail : (txt || ('HTTP ' + r.status));
    throw new Error(msg);
  }
  return data;
}

/* ---------- 保存后通知已打开的分析页重解析 ----------
   分析页与 /config 同源：复用 BroadcastChannel 单例，同时写入 localStorage
   以防标签页未建立 BroadcastChannel 时丢失通知（分析页已按签名去重）。 */
const CFG_SYNC_CHANNEL = 'spot-config';
const CFG_SYNC_KEY = 'spot_cfg_saved_v1';
let _cfgSyncCh = null;

function _getCfgSyncChannel() {
  if (_cfgSyncCh) return _cfgSyncCh;
  if (typeof BroadcastChannel === 'undefined') return null;
  try {
    _cfgSyncCh = new BroadcastChannel(CFG_SYNC_CHANNEL);
  } catch (e) {
    _cfgSyncCh = null;
  }
  return _cfgSyncCh;
}

/* opts 可以是映射配置名字符串，也可以是 { mapping, vendor, bit }
   - mapping 有值：只重解析用该映射解码的文件
   - vendor  有值：只重解析用该供应商故障字解码的文件
   - bit     有值：触发全量重解析
   三者都为空表示全部重解析。 */
function notifyReparse(opts) {
  const o = (typeof opts === 'string') ? { mapping: opts } : (opts || {});
  const payload = {
    type: 'reparse',
    mapping: o.mapping || '',
    vendor: o.vendor || '',
    bit: o.bit || '',
    at: Date.now(),
  };
  try {
    const ch = _getCfgSyncChannel();
    if (ch) ch.postMessage(payload);
  } catch (e) {}
  try {
    localStorage.setItem(CFG_SYNC_KEY, JSON.stringify(payload));
  } catch (e) {}
}

function setDirty(flag) {
  CS.dirty = !!flag;
  if ($('dirtyHint')) $('dirtyHint').hidden = !CS.dirty;
  document.title = (CS.dirty ? '● ' : '') + '映射配置管理 - 变桨数据分析';
}

/* 记录 / 恢复滚动位置，避免增删行后跳回顶部 */
function captureScroll() {
  const snap = [];
  ['wrapGroupsAxis', 'wrapGroupsGlob', 'wrapAxisProto', 'wrapAxisNonProto', 'wrapGlobProto', 'wrapGlobNonProto',
   'wrapVf', 'wrapBt'].forEach((id) => {
    const el = $(id);
    if (el) snap.push([el, el.scrollTop]);
  });
  const pane = document.querySelector('.cfg-pane.active');
  if (pane) snap.push([pane, pane.scrollTop]);
  return snap;
}
function restoreScroll(snap) {
  snap.forEach(([el, top]) => { el.scrollTop = top; });
}

function updateAreaVisibility() {
  const isVendor = CS.area === 'vendor';
  const isBit = CS.area === 'bit';
  const isMapping = !isVendor && !isBit;
  document.querySelectorAll('.cfg-mode-tabs').forEach((el) => { el.hidden = !isMapping; });
  if ($('vfToolbarHead')) $('vfToolbarHead').hidden = !isVendor;
  if ($('btnCheckSample')) $('btnCheckSample').disabled = !isMapping;
  if ($('btnDeleteCfg')) {
    $('btnDeleteCfg').hidden = !isMapping;
    $('btnDeleteCfg').disabled = !isMapping || !CS.curName || CS.curName === CS.defaultName;
  }
  if ($('paneForm')) $('paneForm').classList.toggle('active', isMapping && CS.mode === 'form');
  if ($('paneJson')) $('paneJson').classList.toggle('active', isMapping && CS.mode === 'json');
  if ($('paneVendorFault')) $('paneVendorFault').classList.toggle('active', isVendor);
  if ($('paneBitTable')) $('paneBitTable').classList.toggle('active', isBit);
}

function matchText(needle, parts) {
  if (!needle) return true;
  const n = needle.toLowerCase();
  return parts.some((p) => String(p == null ? '' : p).toLowerCase().includes(n));
}

/* ================= 右键菜单 =================
   三类列表（配置文件 / 故障字解析 / 位表）共用一套菜单渲染：
   items 支持字符串 '-' 作为分隔线，元素为 {label, hint, danger, disabled, fn}。 */
let _ctxEl = null;

function closeCtxMenu() {
  if (_ctxEl) {
    _ctxEl.remove();
    _ctxEl = null;
  }
}

function openCtxMenu(ev, items) {
  if (ev) {
    ev.preventDefault();
    ev.stopPropagation();
  }
  closeCtxMenu();
  const box = document.createElement('div');
  box.className = 'cfg-ctx';
  box.setAttribute('role', 'menu');
  items.forEach((it) => {
    if (it === '-') {
      const s = document.createElement('div');
      s.className = 'cfg-ctx-sep';
      box.appendChild(s);
      return;
    }
    const d = document.createElement('div');
    d.className = 'cfg-ctx-item'
      + (it.danger ? ' danger' : '')
      + (it.disabled ? ' disabled' : '');
    d.setAttribute('role', 'menuitem');
    const sp = document.createElement('span');
    sp.textContent = it.label;
    d.appendChild(sp);
    if (it.hint) {
      const k = document.createElement('span');
      k.className = 'kbd';
      k.textContent = it.hint;
      d.appendChild(k);
    }
    if (!it.disabled) {
      d.addEventListener('click', (e) => {
        e.stopPropagation();
        closeCtxMenu();
        try {
          const r = it.fn();
          if (r && typeof r.catch === 'function') r.catch((err) => toast(err.message || String(err), true));
        } catch (err) {
          toast(err.message || String(err), true);
        }
      });
    }
    box.appendChild(d);
  });
  document.body.appendChild(box);

  // 先量尺寸再夹到视口内，避免贴边时溢出
  const r = box.getBoundingClientRect();
  const cx = ev ? ev.clientX : Math.round(window.innerWidth / 2);
  const cy = ev ? ev.clientY : Math.round(window.innerHeight / 2);
  let x = cx;
  let y = cy;
  if (x + r.width > window.innerWidth - 6) x = Math.max(6, window.innerWidth - r.width - 6);
  if (y + r.height > window.innerHeight - 6) y = Math.max(6, window.innerHeight - r.height - 6);
  box.style.left = x + 'px';
  box.style.top = y + 'px';
  _ctxEl = box;
}

document.addEventListener('mousedown', (e) => {
  if (_ctxEl && !_ctxEl.contains(e.target)) closeCtxMenu();
}, true);
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeCtxMenu();
});
window.addEventListener('resize', closeCtxMenu);
window.addEventListener('blur', closeCtxMenu);

/* ================= 通用单行输入弹窗 =================
   Electron 未实现 window.prompt，故自建。返回 Promise<string|null>。 */
function promptText(opts) {
  return new Promise((resolve) => {
    const m = $('cfgPrompt');
    if (!m) {
      resolve(null);
      return;
    }
    const o = opts || {};
    const inp = $('cfgPromptInput');
    const okBtn = $('btnPromptOk');
    const cancelBtn = $('btnPromptCancel');
    $('cfgPromptTitle').textContent = o.title || '输入';
    $('cfgPromptLabel').textContent = o.label || '名称';
    $('cfgPromptHint').textContent = o.hint || '';
    $('cfgPromptErr').textContent = '';
    inp.value = o.value || '';
    okBtn.textContent = o.okText || '确定';
    m.hidden = false;
    setTimeout(() => {
      inp.focus();
      inp.select();
    }, 30);

    const finish = (v) => {
      m.hidden = true;
      okBtn.removeEventListener('click', onOk);
      cancelBtn.removeEventListener('click', onCancel);
      inp.removeEventListener('keydown', onKey);
      resolve(v);
    };
    const submit = () => {
      const v = (inp.value || '').trim();
      if (!v) {
        $('cfgPromptErr').textContent = '不能为空';
        return;
      }
      if (o.validate) {
        const err = o.validate(v);
        if (err) {
          $('cfgPromptErr').textContent = err;
          return;
        }
      }
      finish(v);
    };
    const onOk = (e) => {
      e.preventDefault();
      submit();
    };
    const onCancel = (e) => {
      e.preventDefault();
      finish(null);
    };
    const onKey = (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        if (e.isComposing || e.keyCode === 229) return;
        submit();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        finish(null);
      }
    };
    okBtn.addEventListener('click', onOk);
    cancelBtn.addEventListener('click', onCancel);
    inp.addEventListener('keydown', onKey);
  });
}

/* 名称合法性 / 去重 */
const CFG_NAME_RE = /^[A-Za-z0-9_-]{1,64}$/;
const VENDOR_KEY_RE = /^[A-Za-z0-9_-]{1,32}$/;

function uniqueName(base, taken) {
  const set = new Set(taken || []);
  if (!set.has(base)) return base;
  for (let i = 2; i < 1000; i += 1) {
    const cand = `${base}${i}`;
    if (!set.has(cand)) return cand;
  }
  return `${base}_${Date.now()}`;
}

function downloadJson(filename, obj) {
  const blob = new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    URL.revokeObjectURL(a.href);
    a.remove();
  }, 0);
}

/* ================= 右键菜单：三类配置各自的操作 ================= */

function guardDirtySwitch() {
  return !CS.dirty || confirm('当前有未保存修改，确定切换？');
}

/* ---- 配置文件（mappings，支持重命名 / 复制 / 删除） ---- */
function mappingMenuItems(name) {
  const isDefault = name === CS.defaultName;
  const isCur = CS.area === 'mapping' && name === CS.curName;
  return [
    {
      label: '打开',
      disabled: isCur,
      fn: () => {
        if (!guardDirtySwitch()) return null;
        return loadConfig(name);
      },
    },
    '-',
    {
      label: '重命名…',
      disabled: isDefault,
      hint: isDefault ? '默认' : '',
      fn: () => renameMapping(name),
    },
    { label: '创建副本…', fn: () => duplicateMapping(name) },
    { label: '导出 JSON…', fn: () => exportMapping(name) },
    '-',
    {
      label: '删除',
      danger: true,
      disabled: isDefault,
      hint: isDefault ? '默认' : '',
      fn: () => deleteMapping(name),
    },
  ];
}

async function renameMapping(oldName) {
  if (oldName === CS.defaultName) {
    toast('默认配置不允许重命名', true);
    return;
  }
  const nn = await promptText({
    title: '重命名配置',
    label: '新名称',
    value: oldName,
    hint: '仅允许字母、数字、下划线、短横线（1~64 字符）。'
      + '重命名 = 以新名称另存后删除旧文件。',
    validate: (v) => {
      if (!CFG_NAME_RE.test(v)) return '名称不合法：仅允许字母、数字、下划线、短横线';
      if (v === oldName) return '与原名称相同';
      if (CS.mappings.includes(v)) return `配置 ${v} 已存在`;
      return '';
    },
  });
  if (!nn) return;

  const cfg = await api('/api/mappings/' + encodeURIComponent(oldName));
  cfg.name = nn;
  await api('/api/mappings/' + encodeURIComponent(nn), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ config: cfg }),
  });
  const del = await api('/api/mappings/' + encodeURIComponent(oldName), { method: 'DELETE' });
  CS.mappings = del.mappings || CS.mappings.map((n) => (n === oldName ? nn : n));

  if (CS.curName === oldName) {
    setDirty(false);
    await loadConfig(nn);
  } else {
    renderSidebar();
  }
  toast(`已重命名为 ${nn}`);
}

async function duplicateMapping(srcName) {
  const nn = await promptText({
    title: '创建配置副本',
    label: '新配置名称',
    value: uniqueName(srcName + '_copy', CS.mappings),
    hint: '复制该配置的全部内容，生成一份独立的新配置。',
    validate: (v) => {
      if (!CFG_NAME_RE.test(v)) return '名称不合法：仅允许字母、数字、下划线、短横线';
      if (CS.mappings.includes(v)) return `配置 ${v} 已存在`;
      return '';
    },
  });
  if (!nn) return;

  const cfg = await api('/api/mappings/' + encodeURIComponent(srcName));
  cfg.name = nn;
  const res = await api('/api/mappings/' + encodeURIComponent(nn), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ config: cfg }),
  });
  CS.mappings = res.mappings || CS.mappings.concat([nn]);

  if (!guardDirtySwitch()) {
    renderSidebar();
    toast(`已创建副本 ${nn}（未切换）`);
    return;
  }
  await loadConfig(nn);
  toast('已创建副本 ' + nn);
}

async function exportMapping(name) {
  const cfg = await api('/api/mappings/' + encodeURIComponent(name));
  downloadJson(`mapping_${name}.json`, cfg);
  toast('已导出 ' + `mapping_${name}.json`);
}

async function deleteMapping(name) {
  if (name === CS.defaultName) {
    toast('默认配置不允许删除', true);
    return;
  }
  if (!confirm(`确定删除配置 ${name}？\n删除后不可恢复。`)) return;

  const res = await api('/api/mappings/' + encodeURIComponent(name), { method: 'DELETE' });
  CS.mappings = res.mappings || CS.mappings.filter((n) => n !== name);

  if (CS.curName === name) {
    setDirty(false);
    const next = CS.mappings[0];
    if (next) {
      await loadConfig(next);
    } else {
      CS.cfg = null;
      CS.curName = '';
      renderSidebar();
      renderForm();
    }
  } else {
    renderSidebar();
  }
  toast('已删除 ' + name);
}

/* ---- 驱动器故障字解析（vendor，代号是协议标识，支持复制为新代号 / 恢复默认） ---- */
function vendorMenuItems(v) {
  const isCur = CS.area === 'vendor' && v.key === CS.curVendorKey;
  const items = [
    {
      label: '打开',
      disabled: isCur,
      fn: () => {
        if (!guardDirtySwitch()) return null;
        return loadVendorFault(v.key);
      },
    },
    '-',
    { label: '创建副本…', fn: () => duplicateVendor(v) },
    { label: '导出 JSON…', fn: () => exportVendor(v.key) },
    '-',
  ];
  if (v.is_builtin) {
    items.push({
      label: '恢复默认',
      danger: true,
      disabled: !v.is_customized,
      hint: v.is_customized ? '' : '未修改',
      fn: () => resetVendor(v.key),
    });
  } else {
    items.push({
      label: '删除自定义配置',
      danger: true,
      fn: () => resetVendor(v.key),
    });
  }
  return items;
}

async function duplicateVendor(v) {
  const taken = (CS.vendors || []).map((x) => x.key);
  const nk = await promptText({
    title: '创建故障字配置副本',
    label: '新供应商代号',
    value: uniqueName(v.key + '_copy', taken),
    hint: '代号用于配置引用，仅允许字母、数字、下划线、短横线（1~32 字符）。',
    validate: (x) => {
      if (!VENDOR_KEY_RE.test(x)) return '代号不合法：仅允许字母、数字、下划线、短横线';
      if (taken.includes(x)) return `代号 ${x} 已存在`;
      return '';
    },
  });
  if (!nk) return;

  const spec = await api('/api/vendor_faults/' + encodeURIComponent(v.key));
  const res = await api('/api/vendor_faults/' + encodeURIComponent(nk), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: `${spec.name || v.key} 副本`,
      frame_mode: spec.frame_mode || 'l30',
      bits: spec.bits || [],
    }),
  });
  CS.vendors = res.vendors || CS.vendors;

  if (!guardDirtySwitch()) {
    renderSidebar();
    toast(`已创建副本 ${nk}（未切换）`);
    return;
  }
  await loadVendorFault(nk);
  toast('已创建副本 ' + nk);
}

async function exportVendor(key) {
  const spec = await api('/api/vendor_faults/' + encodeURIComponent(key));
  downloadJson(`vendor_${key}.json`, spec);
  toast('已导出 ' + `vendor_${key}.json`);
}

async function resetVendor(key) {
  const v = (CS.vendors || []).find((x) => x.key === key);
  const isBuiltin = v ? v.is_builtin : true;
  const msg = isBuiltin
    ? `恢复 ${key} 的内置默认解析表？\n当前自定义修改将丢失。`
    : `删除自定义配置 ${key}？\n删除后不可恢复。`;
  if (!confirm(msg)) return;

  const res = await api('/api/vendor_faults/' + encodeURIComponent(key), { method: 'DELETE' });
  CS.vendors = res.vendors || CS.vendors;

  if (!(CS.vendors || []).some((x) => x.key === key)) {
    // 自定义代号被删除：回退到列表第一项
    const first = (CS.vendors || [])[0];
    CS.curVendorKey = '';
    CS.vendorSpec = null;
    if (first) {
      await loadVendorFault(first.key);
    } else {
      renderSidebar();
      renderVendorForm();
    }
    toast('已删除 ' + key);
    return;
  }
  if (CS.curVendorKey === key) {
    await loadVendorFault(key);
  } else {
    renderSidebar();
  }
  toast('已恢复默认 ' + key);
  notifyReparse({ vendor: key });
}

/* ---- 位表（bit，内置表不可增删，支持复制为自定义？不支持 → 仅导出 / 恢复默认） ---- */
function bitMenuItems(t) {
  const isCur = CS.area === 'bit' && t.name === CS.curBitKey;
  return [
    {
      label: '打开',
      disabled: isCur,
      fn: () => {
        if (!guardDirtySwitch()) return null;
        return loadBitTable(t.name);
      },
    },
    '-',
    { label: '导出 JSON…', fn: () => exportBitTable(t.name) },
    '-',
    {
      label: '恢复默认',
      danger: true,
      disabled: !t.customized,
      hint: t.customized ? '' : '未修改',
      fn: () => resetBitTable(t.name),
    },
  ];
}

async function exportBitTable(name) {
  const t = await api('/api/bit_tables/' + encodeURIComponent(name));
  downloadJson(`bittable_${name}.json`, t);
  toast('已导出 ' + `bittable_${name}.json`);
}

async function resetBitTable(name) {
  if (!confirm(`恢复位表 ${name} 的默认内容？\n当前自定义修改将丢失。`)) return;
  const res = await api('/api/bit_tables/' + encodeURIComponent(name), { method: 'DELETE' });
  CS.bitTables = res.tables || CS.bitTables;
  if (CS.curBitKey === name) {
    await loadBitTable(name);
  } else {
    renderSidebar();
  }
  toast('已恢复默认 ' + name);
  notifyReparse({});
}

/* ---------- 左侧配置树：配置项下挂四个大分类 ---------- */
const CFG_TREE_KEY = 'spot_cfg_tree_expanded_v1';
const CFG_SECTIONS = [
  { sec: 'groups',     label: '分组定义' },
  { sec: 'axis',       label: '分轴信号' },
  { sec: 'glob',       label: '主控信号' },
  { sec: 'faultWords', label: '驱动器故障字通道' },
];

function loadTreeExpanded() {
  try {
    const raw = JSON.parse(localStorage.getItem(CFG_TREE_KEY) || '{}');
    return (raw && typeof raw === 'object') ? raw : {};
  } catch (e) {
    return {};
  }
}

function saveTreeExpanded(st) {
  try { localStorage.setItem(CFG_TREE_KEY, JSON.stringify(st)); } catch (e) {}
}

/* current 为当前实际展开状态（未记录时默认跟随是否当前配置） */
function toggleTree(name, current) {
  const st = loadTreeExpanded();
  st[name] = !current;
  saveTreeExpanded(st);
  renderSidebar();
}

/* 各分类的条数（仅当前配置有值） */
function sectionCounts(cfg) {
  if (!cfg) return {};
  return {
    groups: Array.isArray(cfg.groups) ? cfg.groups.length : 0,
    axis: Array.isArray(cfg.axis_signals) ? cfg.axis_signals.length : 0,
    glob: Array.isArray(cfg.global_signals) ? cfg.global_signals.length : 0,
    faultWords: Object.keys(cfg.fault_word_channels || {}).length,
  };
}

/* 每个分类对应右侧一张卡片：只显示当前选中的那张 */
const SECTION_CARDS = {
  groups: 'cardGroups',
  axis: 'cardAxis',
  glob: 'cardGlob',
  faultWords: 'cardFaultWords',
};

function applySectionView() {
  const cur = SECTION_CARDS[CS.section] ? CS.section : 'groups';
  Object.keys(SECTION_CARDS).forEach((sec) => {
    const el = $(SECTION_CARDS[sec]);
    if (el) el.hidden = (sec !== cur);
  });
}

function markTreeActive() {
  document.querySelectorAll('#cfgList .cfg-tree-node-wrap').forEach((wrap) => {
    const node = wrap.querySelector('.cfg-tree-node');
    const on = !!node && node.classList.contains('active');
    wrap.querySelectorAll('.cfg-tree-leaf').forEach((el) => {
      el.classList.toggle('active', on && el.dataset.sec === CS.section);
    });
  });
}

/* 滚动到右侧对应卡片并短暂高亮 */
function gotoSection(sec) {
  CS.section = sec;
  markTreeActive();
  applySectionView();
  const id = SECTION_CARDS[sec];
  const go = () => {
    const card = $(id);
    if (!card) return;
    const pane = document.querySelector('.cfg-pane.active');
    if (pane) pane.scrollTop = 0;   // 单分类视图，回到卡片顶部
    card.classList.remove('flash');
    void card.offsetWidth;   // 强制重排，保证连续点击也能重播高亮
    card.classList.add('flash');
    clearTimeout(gotoSection._t);
    gotoSection._t = setTimeout(() => card.classList.remove('flash'), 1400);
  };
  if (CS.mode !== 'form') {
    const tab = document.querySelector('.cfg-tab[data-mode="form"]');
    if (tab) { tab.click(); setTimeout(go, 40); return; }
  }
  go();
}

function renderSidebar() {
  const box = $('cfgList');
  box.replaceChildren();
  const shown = CS.mappings;
  if ($('cfgCount')) $('cfgCount').textContent = String(CS.mappings.length);

  const treeExp = loadTreeExpanded();
  shown.forEach((name) => {
    const isCur = CS.area === 'mapping' && name === CS.curName;
    const wrap = document.createElement('div');
    wrap.className = 'cfg-tree-node-wrap';

    const d = document.createElement('div');
    d.className = 'cfg-item cfg-tree-node' + (isCur ? ' active' : '');
    d.title = name;

    const caret = document.createElement('span');
    caret.className = 'cfg-tree-caret';
    caret.textContent = '▸';
    caret.title = '展开 / 收起分类';
    d.appendChild(caret);

    const sp = document.createElement('span');
    sp.className = 'cfg-item-name';
    sp.textContent = name;
    d.appendChild(sp);
    if (name === CS.defaultName) {
      const tag = document.createElement('span');
      tag.className = 'tag';
      tag.textContent = '默认';
      d.appendChild(tag);
    }

    const expanded = (treeExp[name] === undefined) ? isCur : !!treeExp[name];
    if (expanded) wrap.classList.add('open');

    d.addEventListener('click', () => {
      if (isCur) return;
      if (CS.dirty && !confirm('当前有未保存修改，确定切换？')) return;
      const st = loadTreeExpanded();
      st[name] = true;   // 切换后默认展开，便于直接点分类
      saveTreeExpanded(st);
      loadConfig(name).catch((e) => toast(e.message, true));
    });
    d.addEventListener('contextmenu', (ev) => openCtxMenu(ev, mappingMenuItems(name)));
    caret.addEventListener('click', (ev) => {
      ev.stopPropagation();
      toggleTree(name, expanded);
    });
    wrap.appendChild(d);

    if (expanded) {
      const kids = document.createElement('div');
      kids.className = 'cfg-tree-children';
      const counts = isCur ? sectionCounts(CS.cfg) : {};
      CFG_SECTIONS.forEach((s) => {
        const leaf = document.createElement('div');
        leaf.className = 'cfg-item cfg-tree-leaf' + (isCur && CS.section === s.sec ? ' active' : '');
        leaf.dataset.sec = s.sec;
        leaf.title = s.label;
        const nm = document.createElement('span');
        nm.className = 'cfg-tree-leaf-name';
        nm.textContent = s.label;
        leaf.appendChild(nm);
        if (counts[s.sec] !== undefined) {
          const c = document.createElement('span');
          c.className = 'cfg-tree-count';
          c.textContent = String(counts[s.sec]);
          leaf.appendChild(c);
        }
        leaf.addEventListener('click', (ev) => {
          ev.stopPropagation();
          if (isCur) {
            gotoSection(s.sec);
            return;
          }
          if (CS.dirty && !confirm('当前有未保存修改，确定切换？')) return;
          loadConfig(name).then(() => gotoSection(s.sec)).catch((e) => toast(e.message, true));
        });
        kids.appendChild(leaf);
      });
      wrap.appendChild(kids);
    }
    box.appendChild(wrap);
  });

  const vBox = $('vendorList');
  if (vBox) {
    vBox.replaceChildren();
    if ($('vendorCount')) $('vendorCount').textContent = String((CS.vendors || []).length);
    (CS.vendors || []).forEach((v) => {
      const d = document.createElement('div');
      d.className = 'cfg-item' + (CS.area === 'vendor' && v.key === CS.curVendorKey ? ' active' : '');
      d.title = `${v.name || v.key} (${v.key})`;
      const sp = document.createElement('span');
      sp.className = 'cfg-item-name';
      sp.textContent = v.name || v.key;
      d.appendChild(sp);
      const tag = document.createElement('span');
      tag.className = 'tag';
      if (v.pending) {
        tag.textContent = '待定';
        tag.style.background = 'rgba(245,166,35,.16)';
        tag.style.color = '#f5a623';
      } else if (v.is_customized) {
        tag.textContent = '已改';
      } else {
        tag.textContent = v.key;
        tag.style.background = 'rgba(139,148,158,.15)';
        tag.style.color = '#9eaab8';
      }
      d.appendChild(tag);
      d.addEventListener('click', () => {
        if (CS.area === 'vendor' && v.key === CS.curVendorKey) return;
        if (CS.dirty && !confirm('当前有未保存修改，确定切换？')) return;
        loadVendorFault(v.key).catch((e) => toast(e.message, true));
      });
      d.addEventListener('contextmenu', (ev) => openCtxMenu(ev, vendorMenuItems(v)));
      vBox.appendChild(d);
    });
  }

  const bBox = $('bitTableList');
  if (bBox) {
    bBox.replaceChildren();
    const visibleBits = (CS.bitTables || []).filter((t) => t.name !== 'STATUS3_MANUFACTURE');
    if ($('bitTableCount')) $('bitTableCount').textContent = String(visibleBits.length);
    visibleBits.forEach((t) => {
      const d = document.createElement('div');
      d.className = 'cfg-item' + (CS.area === 'bit' && t.name === CS.curBitKey ? ' active' : '');
      d.title = `${t.title} (${t.name})${t.usage && t.usage.length ? '\n引用: ' + t.usage.join(', ') : ''}`;
      const sp = document.createElement('span');
      sp.className = 'cfg-item-name';
      sp.textContent = t.title || t.name;
      d.appendChild(sp);
      const tag = document.createElement('span');
      tag.className = 'tag';
      if (t.customized) {
        tag.textContent = '已改';
      } else {
        tag.textContent = t.kind === 'enum' ? `${t.count}项` : `${t.count}位`;
        tag.style.background = 'rgba(139,148,158,.15)';
        tag.style.color = '#9eaab8';
      }
      d.appendChild(tag);
      d.addEventListener('click', () => {
        if (CS.area === 'bit' && t.name === CS.curBitKey) return;
        if (CS.dirty && !confirm('当前有未保存修改，确定切换？')) return;
        loadBitTable(t.name).catch((e) => toast(e.message, true));
      });
      d.addEventListener('contextmenu', (ev) => openCtxMenu(ev, bitMenuItems(t)));
      bBox.appendChild(d);
    });
    if (!(CS.bitTables || []).length) {
      const d = document.createElement('div');
      d.className = 'cfg-list-empty';
      d.textContent = '暂无位表';
      bBox.appendChild(d);
    }
    // 重建 DOM 后保持当前选中项可见（列表可能需滚动）
    const act = bBox.querySelector('.cfg-item.active');
    if (act && act.scrollIntoView) act.scrollIntoView({ block: 'nearest' });
  }
  updateAreaVisibility();
}

function makeSelect(options, value, allowEmpty) {
  const sel = document.createElement('select');
  if (allowEmpty) {
    const o = document.createElement('option');
    o.value = '';
    o.textContent = '—';
    sel.appendChild(o);
  }
  options.forEach((opt) => {
    const o = document.createElement('option');
    if (typeof opt === 'string') {
      o.value = opt;
      o.textContent = opt;
    } else {
      o.value = opt.id;
      o.textContent = opt.short ? opt.label : `${opt.label} (${opt.id})`;
    }
    sel.appendChild(o);
  });
  sel.value = value || '';
  return sel;
}

function bitTableTitle(id) {
  const t = (CS.meta && CS.meta.bitTables || []).find((x) => x.id === id);
  return t ? t.label : id;
}

/* ---------- 分组定义（分轴 / 主控 两张表，可增删改名与排序） ----------
   每个分组带 scope：axis=只给分轴信号用；global=只给主控信号用；
   both=两边都能选（会在两张表里各出现一次，改任一处都同时生效）。 */
const GROUP_TABLES = [
  { scope: 'axis',   tbl: 'tblGroupsAxis', count: 'grpAxisCount', empty: 'grpAxisEmpty', add: 'btnAddGroupAxis' },
  { scope: 'global', tbl: 'tblGroupsGlob', count: 'grpGlobCount', empty: 'grpGlobEmpty', add: 'btnAddGroupGlob' },
];

/* 分组列表：优先用当前配置的 groups，未定义时回落到内置默认（CS.meta.groups） */
function groupListOf(cfg) {
  const c = cfg || CS.cfg;
  const defaults = ((CS.meta && CS.meta.groups) || []).map((g) => ({
    id: g.id, label: g.label, scope: g.scope || 'axis',
  }));
  if (!c) return defaults;
  if (!Array.isArray(c.groups) || !c.groups.length) c.groups = defaults;
  return c.groups;
}

function groupScopeOf(g) {
  const v = g && g.scope;
  return (v === 'global' || v === 'both') ? v : 'axis';
}

function groupInScope(g, scope) {
  const s = groupScopeOf(g);
  return s === scope || s === 'both';
}

/* 分组下拉：只显示中文标签；scope 过滤出该作用域可用的分组 */
function groupOptions(scope) {
  const sc = scope || 'axis';
  return groupListOf()
    .filter((g) => groupInScope(g, sc))
    .map((g) => ({ id: g.id, label: g.label || g.id, short: true }));
}

/* 行上的分组可能已被删除（未定义），补一个选项以免 select 静默回退到第一项 */
function groupOptionsFor(row, scope) {
  const opts = groupOptions(scope);
  const g = (row && row.group) ? String(row.group) : '';
  if (g && !opts.some((o) => o.id === g)) {
    opts.push({ id: g, label: g + '（未定义）', short: true });
  }
  return opts;
}

/* 统计有多少配置项在用某个分组 */
function countGroupUsage(cfg, gid) {
  let n = 0;
  ['axis_signals', 'global_signals'].forEach((k) => {
    (cfg[k] || []).forEach((r) => { if (r && r.group === gid) n += 1; });
  });
  return n;
}

/* 删除分组后，受影响的信号改挂到哪个分组（同作用域内优先 other） */
function fallbackGroupId(list, gid, scope) {
  const rest = list.filter((g) => g.id !== gid && groupInScope(g, scope));
  const other = rest.find((g) => g.id === 'other');
  return other ? 'other' : (rest[0] ? rest[0].id : 'other');
}

/* 在同一个作用域视图内上移 / 下移（交换数组位置，另一类不受影响） */
function moveGroupInScope(list, g, dir, scope) {
  const cls = list.filter((x) => groupInScope(x, scope));
  const i = cls.indexOf(g);
  const j = i + dir;
  if (i < 0 || j < 0 || j >= cls.length) return false;
  const a = list.indexOf(g);
  const b = list.indexOf(cls[j]);
  if (a < 0 || b < 0) return false;
  list[a] = cls[j];
  list[b] = g;
  return true;
}

function renderGroupTable(cfg, def) {
  const list = groupListOf(cfg);
  const tbl = $(def.tbl);
  if (!tbl) return { shown: 0, total: 0 };
  const tb = tbl.querySelector('tbody');
  tb.replaceChildren();
  const rows = list.filter((g) => groupInScope(g, def.scope));

  rows.forEach((g, idx) => {
    const tr = document.createElement('tr');

    const tdIdx = document.createElement('td');
    tdIdx.textContent = idx + 1;
    tr.appendChild(tdIdx);

    /* 分组 ID */
    const tdId = document.createElement('td');
    const inpId = document.createElement('input');
    inpId.value = g.id || '';
    inpId.placeholder = '如 analog';
    inpId.title = '分组 ID，对应信号配置里的 group 字段；改名会同步改写引用它的信号';
    inpId.addEventListener('change', () => {
      const v = inpId.value.trim();
      if (!/^[A-Za-z0-9_-]{1,32}$/.test(v)) {
        toast('分组 ID 仅允许字母、数字、下划线、短横线（1~32 位）', true);
        inpId.value = g.id || '';
        return;
      }
      if (v === g.id) return;
      if (list.some((x) => x !== g && x.id === v)) {
        toast('分组 ID ' + v + ' 已存在', true);
        inpId.value = g.id || '';
        return;
      }
      const old = g.id;
      ['axis_signals', 'global_signals'].forEach((k) => {
        (cfg[k] || []).forEach((r) => { if (r && r.group === old) r.group = v; });
      });
      g.id = v;
      setDirty(true);
      renderForm();
    });
    tdId.appendChild(inpId);
    tr.appendChild(tdId);

    /* 显示名称 */
    const tdLabel = document.createElement('td');
    const inpLabel = document.createElement('input');
    inpLabel.value = g.label || '';
    inpLabel.placeholder = '显示名称，如 模拟量';
    inpLabel.addEventListener('change', () => {
      g.label = inpLabel.value.trim() || g.id;
      inpLabel.value = g.label;
      setDirty(true);
      renderForm();
    });
    tdLabel.appendChild(inpLabel);
    tr.appendChild(tdLabel);

    /* 操作 */
    const tdOps = document.createElement('td');
    tdOps.className = 'ops';
    const mkOp = (txt, title, cls, fn, disabled) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'cfg-op-btn' + (cls ? ' ' + cls : '');
      b.textContent = txt;
      b.title = title;
      b.disabled = !!disabled;
      b.addEventListener('click', fn);
      tdOps.appendChild(b);
    };
    mkOp('↑', '上移（决定信号树中的分组顺序）', '', () => {
      if (moveGroupInScope(list, g, -1, def.scope)) { setDirty(true); renderForm(); }
    }, idx === 0);
    mkOp('↓', '下移（决定信号树中的分组顺序）', '', () => {
      if (moveGroupInScope(list, g, 1, def.scope)) { setDirty(true); renderForm(); }
    }, idx === rows.length - 1);
    mkOp('✕', '删除分组', 'del', () => {
      const n = countGroupUsage(cfg, g.id);
      const fb = fallbackGroupId(list, g.id, def.scope);
      if (n > 0 && !confirm(`分组「${g.label || g.id}」下有 ${n} 个配置项，删除后这些项的分组将改为「${fb}」。确定删除？`)) {
        return;
      }
      list.splice(list.indexOf(g), 1);
      ['axis_signals', 'global_signals'].forEach((k) => {
        (cfg[k] || []).forEach((r) => { if (r && r.group === g.id) r.group = fb; });
      });
      setDirty(true);
      renderForm();
    });
    tr.appendChild(tdOps);

    tb.appendChild(tr);
  });

  const cntEl = $(def.count);
  if (cntEl) cntEl.textContent = rows.length + ' 行';
  const emEl = $(def.empty);
  if (emEl) emEl.hidden = rows.length > 0;
  return { shown: rows.length, total: rows.length };
}

function renderGroups(cfg) {
  const list = groupListOf(cfg);
  GROUP_TABLES.forEach((def) => renderGroupTable(cfg, def));
  if ($('grpCount')) $('grpCount').textContent = list.length + ' 行';
  return list;
}

/* 位表下拉：单元格只显示 id（如 STATUS2_BITS），完整中文说明放在 title 里，
   避免长标签把 150px 的列撑爆或截断 */
function makeBitTableSelect(value) {
  const sel = document.createElement('select');
  const o0 = document.createElement('option');
  o0.value = '';
  o0.textContent = '—';
  sel.appendChild(o0);
  ((CS.meta && CS.meta.bitTables) || []).forEach((t) => {
    const o = document.createElement('option');
    o.value = t.id;
    o.textContent = t.id;
    o.title = t.label;
    sel.appendChild(o);
  });
  sel.value = value || '';
  return sel;
}

function syncFormToConfig() {
  if (!CS.cfg) return;
  // 基本信息栏已移除：protocol / description 原样保留在 CS.cfg 中，保存时不会丢失
}

/* ================= 信号表（分轴 / 主控 × 协议 / 非协议） =================
   数据模型（新版配置）：
     axis_signals   —— 分轴信号，key_template 支持 {axis} / {ai} / {axis_suffix}
     global_signals —— 主控信号，key 为单通道名（axis = 0）
   两张列表都用 in_protocol 区分协议 / 非协议：缺省视为协议，显式 false 为非协议。
   旧配置里的「其他」数组在载入时由 migrateLegacyOther() 并入上述两张列表。 */
function isProto(row) {
  return !!row && row.in_protocol !== false;
}

function signalKeyField(kind) {
  return kind === 'global' ? 'key' : 'key_template';
}

function hfKeyField(kind) {
  return kind === 'global' ? 'hf_key' : 'hf_key_template';
}

function signalKeyOf(row, kind) {
  const f = signalKeyField(kind);
  return (row && row[f] != null) ? String(row[f]) : '';
}

function hfKeyOf(row, kind) {
  const f = hfKeyField(kind);
  return (row && row[f] != null) ? String(row[f]) : '';
}

/* 在同一个「协议 / 非协议」类内上移下移：交换数组里的两个位置，
   这样另一类的行位置不受影响，视觉上也只在本子表内移动。 */
function moveSignalInClass(list, row, dir, proto) {
  const cls = list.filter((r) => isProto(r) === proto);
  const i = cls.indexOf(row);
  const j = i + dir;
  if (i < 0 || j < 0 || j >= cls.length) return false;
  const a = list.indexOf(row);
  const b = list.indexOf(cls[j]);
  if (a < 0 || b < 0) return false;
  list[a] = cls[j];
  list[b] = row;
  return true;
}

/* 渲染一张信号子表，返回 { shown, total } */
function renderSignalTable(cfg, kind, proto, kw) {
  const listKey = kind === 'global' ? 'global_signals' : 'axis_signals';
  const list = Array.isArray(cfg[listKey]) ? cfg[listKey] : (cfg[listKey] = []);
  const tag = kind === 'global' ? 'Glob' : 'Axis';
  const pre = kind === 'global' ? 'glob' : 'axis';
  const suf = proto ? 'Proto' : 'NonProto';
  const tbl = $('tbl' + tag + suf);
  const tb = tbl ? tbl.querySelector('tbody') : null;
  if (!tb) return { shown: 0, total: 0 };
  tb.replaceChildren();

  const keyField = signalKeyField(kind);
  const hfField = hfKeyField(kind);
  let shown = 0;
  let n = 0;

  list.forEach((row, idx) => {
    if (isProto(row) !== proto) return;
    if (!matchText(kw, [signalKeyOf(row, kind), hfKeyOf(row, kind), row.label, row.unit])) return;
    n += 1;
    shown += 1;

    const tr = document.createElement('tr');

    const tdIdx = document.createElement('td');
    tdIdx.textContent = n;
    tr.appendChild(tdIdx);

    const addInput = (key, ph, isNum) => {
      const td = document.createElement('td');
      const inp = document.createElement('input');
      inp.value = row[key] != null ? String(row[key]) : '';
      if (ph) inp.placeholder = ph;
      inp.addEventListener('input', () => {
        if (isNum) {
          const v = parseFloat(inp.value);
          if (inp.value.trim() === '' || Number.isNaN(v)) delete row[key];
          else row[key] = v;
        } else {
          row[key] = inp.value;
        }
        setDirty(true);
      });
      td.appendChild(inp);
      tr.appendChild(td);
    };

    addInput(keyField, kind === 'global' ? '如 In_WindSpeed' : '如 gPitPosEnc1[{ai}]');
    addInput(hfField, kind === 'global' ? '如 In_WindSpeed' : '如 AI_Pitch_Axis{axis}MotorEncPos');
    addInput('label', '中文名');
    addInput('unit', '如 ° / A');

    const tdGrp = document.createElement('td');
    const scope = (kind === 'global') ? 'global' : 'axis';
    const selGrp = makeSelect(groupOptionsFor(row, scope), row.group || (proto ? 'analog' : 'other'), false);
    selGrp.addEventListener('change', () => { row.group = selGrp.value; setDirty(true); });
    tdGrp.appendChild(selGrp);
    tr.appendChild(tdGrp);

    addInput('scale', '1', true);

    const tdBt = document.createElement('td');
    const selBt = makeBitTableSelect(row.bit_table || '');
    selBt.title = row.bit_table ? bitTableTitle(row.bit_table) : '不使用位表';
    selBt.addEventListener('change', () => {
      if (selBt.value) row.bit_table = selBt.value;
      else delete row.bit_table;
      selBt.title = row.bit_table ? bitTableTitle(row.bit_table) : '不使用位表';
      setDirty(true);
    });
    tdBt.appendChild(selBt);
    tr.appendChild(tdBt);

    const tdOps = document.createElement('td');
    tdOps.className = 'ops';
    const mkOp = (txt, title, cls, fn, disabled) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'cfg-op-btn' + (cls ? ' ' + cls : '');
      b.textContent = txt;
      b.title = title;
      b.disabled = !!disabled;
      b.addEventListener('click', fn);
      tdOps.appendChild(b);
    };
    const cls = list.filter((r) => isProto(r) === proto);
    const ci = cls.indexOf(row);
    mkOp('↑', '上移', '', () => {
      if (moveSignalInClass(list, row, -1, proto)) { setDirty(true); renderForm(); }
    }, ci === 0);
    mkOp('↓', '下移', '', () => {
      if (moveSignalInClass(list, row, 1, proto)) { setDirty(true); renderForm(); }
    }, ci === cls.length - 1);
    mkOp('✕', '删除', 'del', () => {
      list.splice(idx, 1);
      setDirty(true);
      renderForm();
    });
    tr.appendChild(tdOps);

    tb.appendChild(tr);
  });

  const total = list.filter((r) => isProto(r) === proto).length;
  const cntEl = $(pre + suf + 'Count');
  if (cntEl) cntEl.textContent = kw ? `${shown} / ${total} 行` : `${total} 行`;
  const emEl = $(pre + suf + 'Empty');
  if (emEl) {
    if (total === 0) {
      emEl.textContent = '暂无信号，点「＋ 添加」新增';
      emEl.hidden = false;
    } else if (kw && shown === 0) {
      emEl.textContent = '没有匹配的信号';
      emEl.hidden = false;
    } else {
      emEl.hidden = true;
    }
  }
  return { shown, total };
}

/* 旧格式兼容：把「其他」里的分轴项并入 axis_signals、主控项并入 global_signals */
function migrateLegacyOther(cfg) {
  const legacyKey = Array.isArray(cfg['其他']) ? '其他' : (Array.isArray(cfg.other) ? 'other' : null);
  if (!legacyKey) return false;
  const keep = ['scale', 'hf_scale', 'hf_key', 'hf_key_template', 'bit_table', 'enum', 'note'];
  (cfg[legacyKey] || []).forEach((r) => {
    if (!r || typeof r !== 'object') return;
    const base = {
      label: r.label || '',
      unit: r.unit || '',
      group: r.group || 'other',
      source: r.source || 'parsed',
      in_protocol: false,
    };
    keep.forEach((k) => { if (r[k] != null && r[k] !== '') base[k] = r[k]; });
    if (r.axis === 'per_axis') {
      cfg.axis_signals.push(Object.assign({ key_template: r.key_template || '' }, base));
    } else {
      cfg.global_signals.push(Object.assign({ axis: 0, key: r.key || '' }, base));
    }
  });
  delete cfg[legacyKey];
  if (legacyKey === '其他') delete cfg.other;
  return true;
}

function normalizeCfg(cfg) {
  if (!cfg || typeof cfg !== 'object') return cfg;
  if (!Array.isArray(cfg.axis_signals)) cfg.axis_signals = [];
  if (!Array.isArray(cfg.global_signals)) cfg.global_signals = [];
  migrateLegacyOther(cfg);
  groupListOf(cfg);   // 保证 groups 存在（缺省时填内置默认）
  return cfg;
}

function renderForm() {
  const cfg = CS.cfg;
  if (!cfg) return;
  const snap = captureScroll();
  if ($('cfgBadge')) $('cfgBadge').textContent = CS.curName || '—';

  // 0. 分组定义（先渲染，后面的分组下拉依赖它）
  renderGroups(cfg);

  // 1. 分轴信号：协议 / 非协议
  const axProto = renderSignalTable(cfg, 'axis', true, CS.filter.axis);
  const axNon = renderSignalTable(cfg, 'axis', false, CS.filter.axis);
  if ($('axisCount')) {
    const tot = axProto.total + axNon.total;
    const sh = axProto.shown + axNon.shown;
    $('axisCount').textContent = CS.filter.axis ? `${sh} / ${tot} 行` : `${tot} 行`;
  }

  // 2. 主控信号：协议 / 非协议
  const glProto = renderSignalTable(cfg, 'global', true, CS.filter.glob);
  const glNon = renderSignalTable(cfg, 'global', false, CS.filter.glob);
  if ($('globCount')) {
    const tot = glProto.total + glNon.total;
    const sh = glProto.shown + glNon.shown;
    $('globCount').textContent = CS.filter.glob ? `${sh} / ${tot} 行` : `${tot} 行`;
  }

  // 3. 故障字通道
  const tbFw = $('tblFaultWords').querySelector('tbody');
  tbFw.replaceChildren();
  const fwc = cfg.fault_word_channels || (cfg.fault_word_channels = {});
  ['1', '2', '3'].forEach((ax) => {
    const obj = fwc[ax] || (fwc[ax] = { l: '', h: '', w32: '' });
    const tr = document.createElement('tr');
    const tdA = document.createElement('td');
    tdA.textContent = '轴 ' + ax;
    tdA.style.textAlign = 'left';
    tdA.style.fontFamily = 'var(--mono)';
    tr.appendChild(tdA);
    ['l', 'h', 'w32'].forEach((k) => {
      const td = document.createElement('td');
      const inp = document.createElement('input');
      inp.value = obj[k] || '';
      inp.addEventListener('input', () => { obj[k] = inp.value; setDirty(true); });
      td.appendChild(inp);
      tr.appendChild(td);
    });
    tbFw.appendChild(tr);
  });

  restoreScroll(snap);
  applySectionView();
}

function renderJsonEditor() {
  if (!CS.cfg) return;
  $('jsonEditor').value = JSON.stringify(CS.cfg, null, 2);
  $('jsonStatus').textContent = 'JSON 语法正常';
  $('jsonStatus').className = 'cfg-json-status';
}

function tryApplyJsonEditor() {
  try {
    const parsed = JSON.parse($('jsonEditor').value);
    CS.cfg = parsed;
    $('jsonStatus').textContent = 'JSON 语法正常';
    $('jsonStatus').className = 'cfg-json-status';
    return true;
  } catch (e) {
    $('jsonStatus').textContent = 'JSON 错误: ' + e.message;
    $('jsonStatus').className = 'cfg-json-status err';
    return false;
  }
}

async function loadConfig(name) {
  const data = await api('/api/mappings/' + encodeURIComponent(name));
  CS.area = 'mapping';
  CS.curName = name;
  CS.cfg = normalizeCfg(data);
  setDirty(false);
  renderSidebar();
  renderForm();
  if (CS.mode === 'json') renderJsonEditor();
}

/* 段是主控记录格式（低16位=_L通道 / 高16位=_H通道），与供应商无关 */
function calcBitSegment(bit) {
  const b = parseInt(bit, 10);
  if (Number.isNaN(b)) return 'L';
  return b >= 16 ? 'H' : 'L';
}

/* 等级列已移除，按名称推导：预留/空 → reserved（原本「仅Bit位」的保持 bit），其余沿用已有报警等级 */
function deriveLevel(row) {
  const d = (row.desc || '').trim();
  if (!d || d === '预留' || d.indexOf('帧标识') === 0) {
    return row.level === 'bit' ? 'bit' : 'reserved';
  }
  if (row.level === 'alarm') return 'alarm';
  return 'trip';
}

function ensureVendorFrames(sp) {
  if (!sp.frames) sp.frames = {};
  const bitsByNum = new Map((sp.bits || []).map((r) => [Number(r.bit), r]));
  const hByNum = new Map((sp.h_bits || []).map((r) => [Number(r.bit), r]));
  ['00', '01', '10', '11'].forEach((fk) => {
    const existing = new Map((sp.frames[fk] || []).map((r) => [Number(r.bit), r]));
    const list = [];
    for (let b = 0; b <= 29; b++) {
      let cell = existing.get(b);
      if (!cell) {
        if (fk === '01' && bitsByNum.has(b)) {
          const src = bitsByNum.get(b);
          cell = { bit: b, code: src.code ?? '', desc: src.desc ?? '', level: src.level || 'reserved' };
        } else if (fk === '10' && hByNum.has(b)) {
          const src = hByNum.get(b);
          cell = { bit: b, code: src.code ?? '', desc: src.desc ?? '', level: src.level || 'trip' };
        } else {
          cell = { bit: b, code: '', desc: '', level: 'reserved' };
        }
      }
      list.push(cell);
    }
    sp.frames[fk] = list;
  });
  return sp.frames;
}

function renderVendorForm() {
  const sp = CS.vendorSpec;
  if (!sp) return;
  const snap = captureScroll();
  if ($('cfgBadge')) $('cfgBadge').textContent = sp.name || sp.key;
  const badge = $('vfStatusBadge');
  if (badge) {
    if (sp.pending) {
      badge.className = 'cfg-badge-pill pending';
      badge.textContent = '解析待定（当前仅按 Bit 位显示）';
    } else if (sp.is_customized) {
      badge.className = 'cfg-badge-pill custom';
      badge.textContent = `已自定义（${(sp.bits || []).length} 个位定义）`;
    } else {
      badge.className = 'cfg-badge-pill';
      badge.textContent = `内置默认（${(sp.bits || []).length} 个位定义）`;
    }
  }
  if ($('btnVfReset')) $('btnVfReset').disabled = !sp.is_customized;

  const tb = $('tblVendorBits').querySelector('tbody');
  tb.replaceChildren();
  const bits = sp.bits || (sp.bits = []);
  const bitsByNum = new Map(bits.map((r) => [Number(r.bit), r]));
  const frames = ensureVendorFrames(sp);
  const frameKeys = ['00', '01', '10', '11'];
  const frameMaps = Object.fromEntries(
    frameKeys.map((fk) => [fk, new Map(frames[fk].map((r) => [Number(r.bit), r]))])
  );
  const kw = CS.filter.vf;
  const matchedBits = [];
  for (let b = 0; b <= 29; b++) {
    const parts = [b, `Bit${b}`];
    frameKeys.forEach((fk) => {
      const c = frameMaps[fk].get(b);
      if (c) parts.push(c.code, c.desc);
    });
    if (matchText(kw, parts)) matchedBits.push(b);
  }
  const shown = matchedBits.length;

  matchedBits.forEach((bNum, idx) => {
    const tr = document.createElement('tr');

    if (idx === 0) {
      const tdGrp = document.createElement('td');
      tdGrp.className = 'vf-rowgrp';
      tdGrp.rowSpan = shown;
      tdGrp.textContent = '故障位';
      tr.appendChild(tdGrp);
    }

    const tdBit = document.createElement('td');
    tdBit.className = 'vf-bitcell';
    tdBit.textContent = `Bit${bNum}`;
    const seg = document.createElement('span');
    seg.className = 'vf-seg-tag';
    seg.textContent = calcBitSegment(bNum);
    tdBit.appendChild(seg);
    tr.appendChild(tdBit);

    frameKeys.forEach((fk) => {
      const cell = frameMaps[fk].get(bNum);
      const tdCode = document.createElement('td');
      const inpCode = document.createElement('input');
      inpCode.value = cell.code ?? '';
      inpCode.placeholder = '故障码';
      inpCode.addEventListener('input', () => {
        cell.code = inpCode.value;
        if (fk === '01' && bitsByNum.has(bNum)) bitsByNum.get(bNum).code = inpCode.value;
        setDirty(true);
      });
      tdCode.appendChild(inpCode);
      tr.appendChild(tdCode);

      const tdDesc = document.createElement('td');
      const inpDesc = document.createElement('input');
      inpDesc.value = cell.desc ?? '';
      inpDesc.placeholder = '故障描述';
      inpDesc.addEventListener('input', () => {
        cell.desc = inpDesc.value;
        if (fk === '01' && bitsByNum.has(bNum)) bitsByNum.get(bNum).desc = inpDesc.value;
        setDirty(true);
      });
      tdDesc.appendChild(inpDesc);
      tr.appendChild(tdDesc);
    });

    tb.appendChild(tr);
  });

  if ($('vfCount')) {
    $('vfCount').textContent = kw ? `${shown} / 30 行` : '30 位 + B30/B31';
  }
  if ($('vfEmpty')) $('vfEmpty').hidden = !(kw && shown === 0);

  const hNote = $('vfHNote');
  if (hNote) {
    hNote.textContent = '';
    hNote.hidden = true;
  }

  restoreScroll(snap);
}

async function loadVendorFault(key) {
  const spec = await api('/api/vendor_faults/' + encodeURIComponent(key));
  CS.area = 'vendor';
  CS.curVendorKey = key;
  CS.vendorSpec = spec;
  setDirty(false);
  renderSidebar();
  renderVendorForm();
}

async function saveCurrentVendorFault() {
  if (!CS.curVendorKey || !CS.vendorSpec) return;
  CS.vendorSpec.name = CS.vendorSpec.name || CS.curVendorKey;
  (CS.vendorSpec.bits || []).forEach((row) => { row.level = deriveLevel(row); });
  const frames = ensureVendorFrames(CS.vendorSpec);
  Object.keys(frames).forEach((fk) => {
    frames[fk].forEach((row) => { row.level = deriveLevel(row); });
  });
  const res = await api('/api/vendor_faults/' + encodeURIComponent(CS.curVendorKey), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: CS.vendorSpec.name,
      frame_mode: CS.vendorSpec.frame_mode || 'l30',
      bits: CS.vendorSpec.bits || [],
      frames: frames,
    }),
  });
  CS.vendors = res.vendors || CS.vendors;
  CS.vendorSpec = res.spec || CS.vendorSpec;
  setDirty(false);
  renderSidebar();
  renderVendorForm();
  toast('已保存供应商故障字配置: ' + CS.vendorSpec.name);
  notifyReparse({ vendor: CS.curVendorKey });   // 用到该供应商的文件需重解析
}

/* ---------- 状态字 / 控制字位表 ---------- */
function renderBitTable() {
  const bt = CS.bitTable;
  if (!bt) return;
  const snap = captureScroll();
  const isEnum = bt.kind === 'enum';

  if ($('cfgBadge')) $('cfgBadge').textContent = bt.title || bt.name;
  if ($('btTitle')) $('btTitle').textContent = bt.title || bt.name;
  if ($('btSub')) $('btSub').textContent = bt.sub ? `${bt.name} · ${bt.sub}` : bt.name;

  const badge = $('btBadge');
  if (badge) {
    badge.className = 'cfg-badge-pill' + (bt.customized ? ' custom' : '');
    badge.textContent = bt.customized ? '已自定义' : '内置默认';
  }
  if ($('btnBtReset')) $('btnBtReset').disabled = !bt.customized;
  if ($('btnBtAddRow')) $('btnBtAddRow').hidden = !isEnum;

  if ($('btThKey')) $('btThKey').textContent = isEnum ? '取值' : 'Bit 位';
  if ($('btThDesc')) $('btThDesc').textContent = isEnum ? '含义' : '含义 / 描述';
  document.querySelectorAll('#tblBitTable .bt-col-sym').forEach((el) => {
    el.classList.toggle('bt-hide', isEnum);
  });

  const tb = $('tblBitTable').querySelector('tbody');
  tb.replaceChildren();
  const rows = bt.rows || (bt.rows = []);
  const kw = CS.filter.bt;
  let shown = 0;

  rows.forEach((row) => {
    const isDefined = () => !!(String(row.sym || '').trim() || String(row.desc || '').trim());
    if (!matchText(kw, [row.bit, row.sym, row.desc])) return;
    shown += 1;

    const tr = document.createElement('tr');
    if (!isDefined()) tr.className = 'bt-undef';

    const tdKey = document.createElement('td');
    if (isEnum) {
      tdKey.className = 'bt-valcell';
      const inpVal = document.createElement('input');
      inpVal.type = 'number';
      inpVal.min = '0';
      inpVal.step = '1';
      inpVal.value = String(row.bit ?? 0);
      inpVal.addEventListener('input', () => {
        const n = parseInt(inpVal.value, 10);
        row.bit = Number.isNaN(n) ? '' : n;
        setDirty(true);
      });
      tdKey.appendChild(inpVal);
    } else {
      tdKey.textContent = String(row.bit).padStart(2, '0');
    }
    tr.appendChild(tdKey);

    if (!isEnum) {
      const tdSym = document.createElement('td');
      const inpSym = document.createElement('input');
      inpSym.value = row.sym || '';
      inpSym.placeholder = '未定义';
      inpSym.addEventListener('input', () => {
        row.sym = inpSym.value;
        setDirty(true);
        tr.classList.toggle('bt-undef', !isDefined());
      });
      tdSym.appendChild(inpSym);
      tr.appendChild(tdSym);
    }

    const tdDesc = document.createElement('td');
    const inpDesc = document.createElement('input');
    inpDesc.value = row.desc || '';
    inpDesc.placeholder = isEnum ? '该取值的含义' : '位含义 / 故障描述';
    inpDesc.addEventListener('input', () => {
      row.desc = inpDesc.value;
      setDirty(true);
      if (!isEnum) tr.classList.toggle('bt-undef', !isDefined());
    });
    tdDesc.appendChild(inpDesc);
    tr.appendChild(tdDesc);

    tb.appendChild(tr);
  });

  if (bt.name === 'STATUS3_BITS' && CS.manuTable) {
    const mRows = CS.manuTable.rows || [];
    const mMatched = mRows.filter((mr) => matchText(kw, [mr.bit, 'Manufacture', mr.desc]));
    if (!kw || mMatched.length > 0) {
      const titleTr = document.createElement('tr');
      titleTr.className = 'bt-subhdr-title';
      const titleTd = document.createElement('td');
      titleTd.colSpan = 3;
      titleTd.textContent = 'Manufacture 制造商编码 (bit13~15)';
      titleTr.appendChild(titleTd);
      tb.appendChild(titleTr);

      const sepTr = document.createElement('tr');
      sepTr.className = 'bt-subhdr';
      const thCode = document.createElement('td');
      thCode.className = 'bt-subhdr-c';
      thCode.textContent = '编码值';
      const thBits = document.createElement('td');
      thBits.className = 'bt-manu-gridcell';
      thBits.innerHTML = '<span class="bt-manu-grid bt-manu-hdr"><span>bit15</span><span>bit14</span><span>bit13</span></span>';
      const thName = document.createElement('td');
      thName.textContent = '制造商名称';
      sepTr.appendChild(thCode);
      sepTr.appendChild(thBits);
      sepTr.appendChild(thName);
      tb.appendChild(sepTr);

      const renderManuBits = (wrap, rawVal) => {
        const n = parseInt(rawVal, 10);
        const valid = !Number.isNaN(n) && n >= 0 && n <= 7;
        wrap.replaceChildren();
        [15, 14, 13].forEach((bIdx, i) => {
          const bitVal = valid ? ((n >> (2 - i)) & 1) : '?';
          const cell = document.createElement('span');
          cell.className = 'bt-manu-cell' + (bitVal === 1 ? ' on' : '');
          cell.textContent = String(bitVal);
          cell.title = `bit${bIdx} (Manufacture_${2 - i}) = ${bitVal}`;
          wrap.appendChild(cell);
        });
      };

      mMatched.forEach((mrow) => {
        const mtr = document.createElement('tr');
        if (!(mrow.desc || '').trim()) mtr.className = 'bt-undef';

        const tdVal = document.createElement('td');
        tdVal.className = 'bt-valcell';
        const inpVal = document.createElement('input');
        inpVal.type = 'number';
        inpVal.min = '0';
        inpVal.max = '7';
        inpVal.step = '1';
        inpVal.value = String(mrow.bit ?? 0);
        tdVal.appendChild(inpVal);
        mtr.appendChild(tdVal);

        const tdTag = document.createElement('td');
        tdTag.className = 'bt-manu-gridcell';
        const bitsWrap = document.createElement('span');
        bitsWrap.className = 'bt-manu-grid';
        renderManuBits(bitsWrap, mrow.bit ?? 0);
        tdTag.appendChild(bitsWrap);
        mtr.appendChild(tdTag);

        inpVal.addEventListener('input', () => {
          const n = parseInt(inpVal.value, 10);
          mrow.bit = Number.isNaN(n) ? '' : n;
          renderManuBits(bitsWrap, mrow.bit);
          setDirty(true);
        });

        const tdName = document.createElement('td');
        const inpName = document.createElement('input');
        inpName.value = mrow.desc || '';
        inpName.placeholder = '新增制造商名称…';
        inpName.addEventListener('input', () => {
          mrow.desc = inpName.value;
          mtr.classList.toggle('bt-undef', !(mrow.desc || '').trim());
          setDirty(true);
        });
        tdName.appendChild(inpName);
        mtr.appendChild(tdName);

        tb.appendChild(mtr);
        shown += 1;
      });
    }
  }

  if ($('btCount')) {
    const total = isEnum ? `${rows.length} 项` : `${rows.length} 位`;
    $('btCount').textContent = kw ? `${shown} / ${total}` : total;
  }
  if ($('btEmpty')) $('btEmpty').hidden = !(kw && shown === 0);

  const note = $('btNote');
  if (note) {
    note.textContent = '';
    if (isEnum) {
      note.appendChild(document.createTextNode(
        '清空「含义」即删除该取值；末尾空行用于新增，保存后自动整理。'));
    } else {
      const b1 = document.createElement('b');
      b1.textContent = '符号写 Reserved';
      note.appendChild(b1);
      note.appendChild(document.createTextNode(
        ' 表示占位但不展开；留空表示该位未定义（同样不展开，解码结果与现在一致）。'));
    }
    if (bt.usage && bt.usage.length) {
      const b2 = document.createElement('b');
      b2.textContent = ' 引用配置：';
      note.appendChild(b2);
      note.appendChild(document.createTextNode(bt.usage.join('、')));
    }
  }

  restoreScroll(snap);
}

async function loadBitTable(name) {
  if (name === 'STATUS3_BITS') {
    const [t, m] = await Promise.all([
      api('/api/bit_tables/' + encodeURIComponent(name)),
      api('/api/bit_tables/STATUS3_MANUFACTURE'),
    ]);
    CS.area = 'bit';
    CS.curBitKey = name;
    CS.bitTable = t;
    CS.manuTable = m;
  } else {
    const t = await api('/api/bit_tables/' + encodeURIComponent(name));
    CS.area = 'bit';
    CS.curBitKey = name;
    CS.bitTable = t;
    CS.manuTable = null;
  }
  setDirty(false);
  renderSidebar();
  renderBitTable();
}

async function saveCurrentBitTable() {
  if (!CS.curBitKey || !CS.bitTable) return;
  const rows = (CS.bitTable.rows || [])
    .map((r) => ({
      bit: parseInt(r.bit, 10),
      sym: r.sym || '',
      desc: r.desc || '',
    }))
    .filter((r) => !Number.isNaN(r.bit));
  const res = await api('/api/bit_tables/' + encodeURIComponent(CS.curBitKey), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ rows }),
  });
  CS.bitTables = res.tables || CS.bitTables;
  CS.bitTable = res.table || CS.bitTable;
  if (CS.curBitKey === 'STATUS3_BITS' && CS.manuTable) {
    const mRows = (CS.manuTable.rows || [])
      .map((r) => ({
        bit: parseInt(r.bit, 10),
        sym: '',
        desc: r.desc || '',
      }))
      .filter((r) => !Number.isNaN(r.bit));
    const mres = await api('/api/bit_tables/STATUS3_MANUFACTURE', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rows: mRows }),
    });
    CS.bitTables = mres.tables || CS.bitTables;
    CS.manuTable = mres.table || CS.manuTable;
  }
  setDirty(false);
  renderSidebar();
  renderBitTable();
  toast('已保存位表: ' + (CS.bitTable.title || CS.curBitKey));
  notifyReparse({});   // 位表影响解码出的状态字/控制字位，全部重解析
}

async function saveCurrentConfig() {
  if (!CS.curName || !CS.cfg) return;
  if (CS.mode === 'json') {
    if (!tryApplyJsonEditor()) {
      toast('JSON 语法有误，请修正后再保存', true);
      return;
    }
  } else {
    syncFormToConfig();
  }
  const res = await api('/api/mappings/' + encodeURIComponent(CS.curName), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ config: CS.cfg }),
  });
  CS.mappings = res.mappings || CS.mappings;
  setDirty(false);
  renderSidebar();
  toast('已保存配置 ' + CS.curName);
  notifyReparse(CS.curName);   // 让已加载的数据按新配置重解析
}

function doSave() {
  if (CS.area === 'vendor') {
    saveCurrentVendorFault().catch((e) => toast('保存失败: ' + e.message, true));
  } else if (CS.area === 'bit') {
    saveCurrentBitTable().catch((e) => toast('保存失败: ' + e.message, true));
  } else {
    saveCurrentConfig().catch((e) => toast('保存失败: ' + e.message, true));
  }
}

/* ---------- 新建配置弹窗 ---------- */
function openNewCfgModal() {
  const m = $('newCfgModal');
  if (!m) return;
  $('newCfgName').value = '';
  $('newCfgErr').textContent = '';
  if ($('newCfgCopy')) $('newCfgCopy').checked = !!CS.cfg;
  m.hidden = false;
  setTimeout(() => $('newCfgName').focus(), 30);
}
function closeNewCfgModal() {
  const m = $('newCfgModal');
  if (m) m.hidden = true;
}

async function createNewConfig() {
  const errEl = $('newCfgErr');
  const clean = ($('newCfgName').value || '').trim();
  errEl.textContent = '';
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(clean)) {
    errEl.textContent = '名称不合法：仅允许字母、数字、下划线、短横线';
    return;
  }
  if (CS.mappings.includes(clean)) {
    errEl.textContent = `配置 ${clean} 已存在`;
    return;
  }
  const copy = $('newCfgCopy') ? $('newCfgCopy').checked : true;
  const baseCfg = (copy && CS.cfg) ? structuredClone(CS.cfg) : {
    name: clean, description: '', protocol: '', axis_signals: [],
    groups: ((CS.meta && CS.meta.groups) || []).map((g) => ({ id: g.id, label: g.label })),
    fault_word_channels: {}, global_signals: [],
  };
  baseCfg.name = clean;
  const okBtn = $('btnNewCfgOk');
  if (okBtn) okBtn.disabled = true;
  try {
    const res = await api('/api/mappings/' + encodeURIComponent(clean), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config: baseCfg }),
    });
    CS.mappings = res.mappings || CS.mappings;
    closeNewCfgModal();
    await loadConfig(clean);
    toast('已新建配置 ' + clean);
  } catch (e) {
    errEl.textContent = '新建失败: ' + e.message;
  } finally {
    if (okBtn) okBtn.disabled = false;
  }
}

// ---------- 事件绑定 ----------
/* 四张子表各一个「添加」按钮：kind 决定进哪张列表，proto 决定 in_protocol */
function bindAddSignal(btnId, kind, proto) {
  const btn = $(btnId);
  if (!btn) return;
  btn.addEventListener('click', () => {
    if (!CS.cfg) return;
    const listKey = kind === 'global' ? 'global_signals' : 'axis_signals';
    if (!Array.isArray(CS.cfg[listKey])) CS.cfg[listKey] = [];
    const row = {
      label: '',
      unit: '',
      group: proto ? (kind === 'global' ? 'other' : 'analog') : 'other',
      source: 'parsed',
    };
    if (kind === 'global') row.axis = 0;
    if (!proto) row.in_protocol = false;
    if (kind === 'global') { row.key = ''; row.hf_key = ''; }
    else { row.key_template = ''; row.hf_key_template = ''; }
    CS.cfg[listKey].push(row);
    setDirty(true);
    renderForm();
  });
}

/* 新增分组：按所在子表决定作用域，自动生成不冲突的 id */
function bindAddGroup(btnId, scope) {
  const btn = $(btnId);
  if (!btn) return;
  btn.addEventListener('click', () => {
    if (!CS.cfg) return;
    const list = groupListOf(CS.cfg);
    let i = 1;
    while (list.some((g) => g.id === 'group' + i)) i += 1;
    list.push({ id: 'group' + i, label: '新分组' + i, scope });
    setDirty(true);
    renderForm();
  });
}

bindAddGroup('btnAddGroupAxis', 'axis');
bindAddGroup('btnAddGroupGlob', 'global');

bindAddSignal('btnAddAxisProto', 'axis', true);
bindAddSignal('btnAddAxisNonProto', 'axis', false);
bindAddSignal('btnAddGlobProto', 'global', true);
bindAddSignal('btnAddGlobNonProto', 'global', false);

/* 筛选输入 */
const filterBind = [
  ['filterAxis', 'axis', renderForm],
  ['filterGlob', 'glob', renderForm],
  ['filterVfBits', 'vf', renderVendorForm],
  ['filterBtBits', 'bt', renderBitTable],
];
filterBind.forEach(([id, key, rerender]) => {
  const el = $(id);
  if (!el) return;
  el.addEventListener('input', () => {
    CS.filter[key] = el.value.trim();
    rerender();
  });
});

document.querySelectorAll('.cfg-tab').forEach((btn) => {
  btn.addEventListener('click', () => {
    const nextMode = btn.dataset.mode;
    if (nextMode === CS.mode) return;
    if (CS.mode === 'json' && !tryApplyJsonEditor()) {
      toast('请先修正 JSON 语法错误再切回表格视图', true);
      return;
    }
    if (CS.mode === 'form') syncFormToConfig();
    CS.mode = nextMode;
    document.querySelectorAll('.cfg-tab').forEach((b) => b.classList.toggle('active', b === btn));
    $('paneForm').classList.toggle('active', nextMode === 'form');
    $('paneJson').classList.toggle('active', nextMode === 'json');
    if (nextMode === 'json') renderJsonEditor();
    else renderForm();
  });
});

$('jsonEditor').addEventListener('input', () => {
  setDirty(true);
  tryApplyJsonEditor();
});

$('btnFormatJson').addEventListener('click', () => {
  if (tryApplyJsonEditor()) renderJsonEditor();
});

$('btnSaveCfg').addEventListener('click', doSave);

$('btnReloadCfg').addEventListener('click', () => {
  if (CS.area === 'vendor') {
    if (!CS.curVendorKey) return;
    if (CS.dirty && !confirm('确定丢弃未保存的修改并重新读取？')) return;
    loadVendorFault(CS.curVendorKey).then(() => toast('已重新读取供应商配置')).catch((e) => toast(e.message, true));
    return;
  }
  if (CS.area === 'bit') {
    if (!CS.curBitKey) return;
    if (CS.dirty && !confirm('确定丢弃未保存的修改并重新读取？')) return;
    loadBitTable(CS.curBitKey).then(() => toast('已重新读取位表')).catch((e) => toast(e.message, true));
    return;
  }
  if (!CS.curName) return;
  if (CS.dirty && !confirm('确定丢弃未保存的修改并重新读取文件？')) return;
  loadConfig(CS.curName).then(() => toast('已重新读取 ' + CS.curName)).catch((e) => toast(e.message, true));
});

if ($('btnBtAddRow')) {
  $('btnBtAddRow').addEventListener('click', () => {
    if (!CS.bitTable) return;
    const rows = CS.bitTable.rows || (CS.bitTable.rows = []);
    const used = rows.map((r) => parseInt(r.bit, 10)).filter((n) => !Number.isNaN(n));
    const next = used.length ? Math.max(...used) + 1 : 0;
    rows.push({ bit: next, sym: '', desc: '', defined: false });
    setDirty(true);
    renderBitTable();
  });
}

if ($('btnBtReset')) {
  $('btnBtReset').addEventListener('click', async () => {
    if (!CS.curBitKey) return;
    if (!confirm(`确定将「${CS.bitTable?.title || CS.curBitKey}」恢复为内置默认位表？`)) return;
    try {
      const res = await api('/api/bit_tables/' + encodeURIComponent(CS.curBitKey), {
        method: 'DELETE',
      });
      CS.bitTables = res.tables || CS.bitTables;
      CS.bitTable = res.table || CS.bitTable;
      if (CS.curBitKey === 'STATUS3_BITS') {
        const mres = await api('/api/bit_tables/STATUS3_MANUFACTURE', { method: 'DELETE' });
        CS.bitTables = mres.tables || CS.bitTables;
        CS.manuTable = mres.table || CS.manuTable;
      }
      setDirty(false);
      renderSidebar();
      renderBitTable();
      toast('已恢复内置默认位表');
      notifyReparse({});
    } catch (e) {
      toast('恢复失败: ' + e.message, true);
    }
  });
}

if ($('btnVfReset')) {
  $('btnVfReset').addEventListener('click', async () => {
    if (!CS.curVendorKey) return;
    if (!confirm(`确定将「${CS.vendorSpec?.name || CS.curVendorKey}」恢复为内置默认故障字表？`)) return;
    try {
      const res = await api('/api/vendor_faults/' + encodeURIComponent(CS.curVendorKey), {
        method: 'DELETE',
      });
      CS.vendors = res.vendors || CS.vendors;
      CS.vendorSpec = res.spec || CS.vendorSpec;
      setDirty(false);
      renderSidebar();
      renderVendorForm();
      toast('已恢复内置默认故障字表');
      notifyReparse({ vendor: CS.curVendorKey });
    } catch (e) {
      toast('恢复失败: ' + e.message, true);
    }
  });
}

$('btnNewCfg').addEventListener('click', openNewCfgModal);
if ($('btnNewCfgCancel')) $('btnNewCfgCancel').addEventListener('click', closeNewCfgModal);
if ($('btnNewCfgOk')) $('btnNewCfgOk').addEventListener('click', () => { createNewConfig(); });
if ($('newCfgModal')) {
  $('newCfgModal').addEventListener('click', (e) => {
    if (e.target === $('newCfgModal')) closeNewCfgModal();
  });
}
if ($('newCfgName')) {
  $('newCfgName').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      if (e.isComposing || e.keyCode === 229) return;
      createNewConfig();
    }
  });
}

$('btnDeleteCfg').addEventListener('click', async () => {
  if (!CS.curName || CS.curName === CS.defaultName) return;
  if (!confirm(`确定删除配置「${CS.curName}」？此操作不可恢复。`)) return;
  try {
    const res = await api('/api/mappings/' + encodeURIComponent(CS.curName), { method: 'DELETE' });
    CS.mappings = res.mappings || [];
    await loadConfig(CS.defaultName);
    toast('已删除配置');
  } catch (e) {
    toast('删除失败: ' + e.message, true);
  }
});

$('btnCheckSample').addEventListener('click', async () => {
  if (!CS.cfg) return;
  if (CS.mode === 'json' && !tryApplyJsonEditor()) {
    toast('请先修正 JSON 语法错误', true);
    return;
  }
  if (CS.mode === 'form') syncFormToConfig();
  try {
    const res = await api('/api/mappings/check_sample', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config: CS.cfg }),
    });
    $('checkTitle').textContent = `样本匹配检查：${res.sampleName}（共 ${res.totalChannels} 个通道）`;
    const missList = Array.isArray(res.missingKeys) ? res.missingKeys : [];
    const missHtml = missList.length
      ? `<div>缺失通道（${missList.length}）：<span class="chk-miss">${missList.map((k) => esc(k)).join(', ')}</span></div>`
      : '<div class="chk-ok">全部配置变量均在样本中存在！</div>';
    const matchedLen = Array.isArray(res.matchedKeys) ? res.matchedKeys.length : 0;
    $('checkBody').innerHTML = `<div class="chk-ok">已成功匹配生成 ${Number(res.catalogCount) || 0} 项信号目录（涵盖 ${matchedLen} 个通道）</div>${missHtml}`;
    $('checkPanel').hidden = false;
  } catch (e) {
    toast('校验失败: ' + e.message, true);
  }
});

$('btnCloseCheck').addEventListener('click', () => { $('checkPanel').hidden = true; });
if ($('btnLogout')) {
  $('btnLogout').addEventListener('click', async () => {
    try { await fetch('/api/logout', { method: 'POST' }); } catch (e) {}
    window.location.href = '/login';
  });
}

/* 快捷键：Ctrl/Cmd+S 保存；Esc 关闭弹窗 */
document.addEventListener('keydown', (e) => {
  const mod = e.ctrlKey || e.metaKey;
  if (mod && (e.key === 's' || e.key === 'S')) {
    e.preventDefault();
    doSave();
    return;
  }
  if (e.key === 'Escape' && $('newCfgModal') && !$('newCfgModal').hidden) {
    closeNewCfgModal();
  }
});

/* 未保存修改离开提醒 */
window.addEventListener('beforeunload', (e) => {
  if (!CS.dirty) return;
  e.preventDefault();
  e.returnValue = '';
  return '';
});

/* 侧栏分区折叠：三个 section 的标题可点，状态记在 localStorage */
const SIDE_COLLAPSE_KEY = 'spot_cfg_side_collapsed_v1';

function loadSideCollapse() {
  try {
    const raw = localStorage.getItem(SIDE_COLLAPSE_KEY);
    const o = raw ? JSON.parse(raw) : null;
    return (o && typeof o === 'object') ? o : {};
  } catch (e) {
    return {};
  }
}

function saveSideCollapse(state) {
  try { localStorage.setItem(SIDE_COLLAPSE_KEY, JSON.stringify(state)); } catch (e) {}
}

function applySideCollapse(sec, collapsed) {
  sec.classList.toggle('collapsed', !!collapsed);
  const head = sec.querySelector('.cfg-side-head');
  if (head) head.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
}

(function setupSideCollapse() {
  const state = loadSideCollapse();
  document.querySelectorAll('.cfg-side-section[data-sec]').forEach((sec) => {
    const key = sec.getAttribute('data-sec');
    applySideCollapse(sec, state[key]);
    const head = sec.querySelector('.cfg-side-head');
    if (!head) return;
    const toggle = () => {
      const next = !sec.classList.contains('collapsed');
      applySideCollapse(sec, next);
      state[key] = next;
      saveSideCollapse(state);
    };
    head.addEventListener('click', toggle);
    head.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); }
    });
  });
})();

(async function init() {
  try {
    const [mp, meta, vf, bt] = await Promise.all([
      api('/api/mappings'),
      api('/api/mappings/meta'),
      api('/api/vendor_faults'),
      api('/api/bit_tables'),
    ]);
    CS.mappings = mp.mappings || [];
    CS.defaultName = mp.default || 'X3';
    CS.meta = meta;
    CS.vendors = vf.vendors || [];
    CS.bitTables = bt.tables || [];
    const qs = new URLSearchParams(location.search);
    const vendorTarget = qs.get('vendor');
    const bitTarget = qs.get('bit');
    if (vendorTarget && CS.vendors.some((v) => v.key === vendorTarget)) {
      await loadVendorFault(vendorTarget);
    } else if (bitTarget && CS.bitTables.some((t) => t.name === bitTarget)) {
      await loadBitTable(bitTarget);
    } else {
      const target = qs.get('name') || CS.defaultName;
      await loadConfig(CS.mappings.includes(target) ? target : CS.defaultName);
    }
  } catch (e) {
    toast('初始化失败: ' + e.message, true);
  }
})();
