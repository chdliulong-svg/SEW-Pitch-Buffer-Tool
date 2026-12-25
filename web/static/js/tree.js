'use strict';

// ============================================================
// 信号树（含星标常用信号收藏）
// ============================================================
const FAV_SIG_STORAGE_KEY = 'spot_fav_sigs_v1';
function loadFavSignals() {
  try {
    const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(FAV_SIG_STORAGE_KEY) : null;
    const arr = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(arr) ? arr.filter((x) => typeof x === 'string') : []);
  } catch (e) {
    return new Set();
  }
}
function saveFavSignals(set) {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(FAV_SIG_STORAGE_KEY, JSON.stringify(Array.from(set)));
    }
  } catch (e) {}
}
S.favSignals = S.favSignals || loadFavSignals();
function toggleFavSignal(key) {
  if (!key) return false;
  const on = !S.favSignals.has(key);
  if (on) S.favSignals.add(key);
  else S.favSignals.delete(key);
  saveFavSignals(S.favSignals);
  if (elTree && elTree.querySelectorAll) {
    elTree.querySelectorAll('.sig-item').forEach((it) => {
      if (it.dataset && it.dataset.key === key) {
        it.dataset.fav = on ? '1' : '0';
        const btn = it.querySelector('.sig-fav');
        if (btn) {
          btn.classList.toggle('is-fav', on);
          btn.textContent = on ? '★' : '☆';
        }
      }
    });
  }
  if (S.filterCat === 'fav') applyFilter();
  return on;
}

function createSigItem(ax, g, sig, isFault, hasChildren) {
  const item = document.createElement('div');
  let cls = 'sig-item';
  let noData = false;
  if (isFault) {
    const isBit = sig.code && sig.level;
    if (isBit) {
      if (sig.triggered) {
        cls += ' fired';
      } else if (sig.observed === false) {
        // 该段(L/H)记录期内无对应帧 → 恒0属「无数据」，非「无故障」
        cls += ' nodata';
        noData = true;
      }
    } else {
      cls += ' aux';
    }
  } else if (sig.source === 'proto') {
    cls += ' proto';
  }
  if (hasChildren) cls += ' has-bits';
  item.className = cls;
  item.dataset.axis = ax.axis;
  item.dataset.key = sig.key;
  item.dataset.group = g.group || '';
  item.dataset.fired = sig.triggered ? '1' : '0';
  item.dataset.changed = sig.changed ? '1' : '0';
  item.dataset.fav = (S.favSignals && S.favSignals.has(sig.key)) ? '1' : '0';
  const axTxt = ax.axis === 0 ? '主控 0' : `轴${ax.axis} ${ax.axis}`;
  item.dataset.searchText = [axTxt, g.label || g.group || '', sig.key || '', sig.label || '', sig.code || ''].join(' ').toLowerCase();
  item.draggable = true;
  item.addEventListener('dragstart', (ev) => {
    if (!ev.dataTransfer) return;
    const payload = JSON.stringify({ axis: ax.axis, key: sig.key, label: sig.label, unit: sig.unit });
    ev.dataTransfer.setData('application/x-spot-signal', payload);
    ev.dataTransfer.setData('text/plain', `${ax.axis}|${sig.key}`);
    ev.dataTransfer.effectAllowed = 'copy';
  });
  if (noData) {
    item.title = `记录期内该段(${sig.segment || '?'})未出现对应故障字帧，恒为0不代表无故障`;
  }

  let caretEl = null;
  if (hasChildren) {
    caretEl = document.createElement('span');
    caretEl.className = 'word-caret';
    caretEl.textContent = '▶';
    caretEl.title = '展开/收起 bit 位';
    item.appendChild(caretEl);
  } else {
    const dot = document.createElement('span');
    dot.className = 'dot';
    item.appendChild(dot);
  }

  if (sig.triggered) {
    const f = document.createElement('span');
    f.className = 'flag';
    f.textContent = '❗';
    item.appendChild(f);
  } else if (noData) {
    const f = document.createElement('span');
    f.className = 'flag nodata-flag';
    f.textContent = '⊘';
    item.appendChild(f);
  }

  if (sig.bit !== null && sig.bit !== undefined) {
    const bt = document.createElement('span');
    bt.className = 'bit-tag';
    bt.textContent = 'bit' + sig.bit;
    item.appendChild(bt);
    const nm = document.createElement('span');
    nm.className = 'sig-name';
    nm.textContent = (sig.label || '').replace(/^bit\d+\s*/i, '');
    item.appendChild(nm);
  } else {
    const nm = document.createElement('span');
    nm.className = 'sig-name';
    nm.textContent = sig.label;
    item.appendChild(nm);
  }

  if (sig.tripMax !== null && sig.tripMax !== undefined) {
    const tc = document.createElement('span');
    tc.className = 'trip-cnt' + (sig.tripMax > 0 ? ' fire' : '');
    tc.textContent = sig.tripMax;
    tc.title = `记录期内最大生效停机级故障数: ${sig.tripMax}`;
    item.appendChild(tc);
  }

  if (sig.unit) {
    const u = document.createElement('span');
    u.className = 'unit';
    u.textContent = '[' + sig.unit + ']';
    item.appendChild(u);
  }

  const acts = document.createElement('span');
  acts.className = 'sig-acts';

  const favOn = !!(S.favSignals && S.favSignals.has(sig.key));
  const favBtn = document.createElement('button');
  favBtn.className = 'sig-act-btn sig-fav' + (favOn ? ' is-fav' : '');
  favBtn.type = 'button';
  favBtn.textContent = favOn ? '★' : '☆';
  favBtn.title = '收藏/取消收藏到「⭐常用」';
  favBtn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    toggleFavSignal(sig.key);
  });
  acts.appendChild(favBtn);

  const addBtn = document.createElement('button');
  addBtn.className = 'sig-add sig-act-btn';
  addBtn.type = 'button';
  addBtn.textContent = '+';
  addBtn.title = '叠画到当前子图';
  addBtn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    selectSignalItem(item, ax.axis, sig);
    addCurve({ axis: ax.axis, key: sig.key, label: sig.label,
               unit: sig.unit }, false);
  });
  acts.appendChild(addBtn);

  if (ax.axis > 0) {
    const cmp3Btn = document.createElement('button');
    cmp3Btn.className = 'sig-act-btn sig-cmp3';
    cmp3Btn.type = 'button';
    cmp3Btn.textContent = '3轴';
    cmp3Btn.title = '一键三轴同绘';
    cmp3Btn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      selectSignalItem(item, ax.axis, sig);
      const curves = findCounterpartCurves(sig.key);
      if (curves.length) appendPageCurves(curves, false);
      else addCurve({ axis: ax.axis, key: sig.key, label: sig.label, unit: sig.unit }, false);
    });
    acts.appendChild(cmp3Btn);
  }
  item.appendChild(acts);

  item.addEventListener('click', () => {
    selectSignalItem(item, ax.axis, sig);
  });

  item.addEventListener('dblclick', (ev) => {
    const newPage = !$('chkAppend').checked || ev.ctrlKey;
    addCurve({ axis: ax.axis, key: sig.key, label: sig.label,
               unit: sig.unit }, newPage);
  });
  return { item, caretEl };
}

function renderTree() {
  elTree.replaceChildren();
  if (!S.signalTree) {
    const empty = document.createElement('div');
    empty.className = 'empty';
    empty.textContent = '尚未加载数据';
    elTree.replaceChildren(empty);
    return;
  }

  S.signalTree.axes.forEach((ax) => {
    const node = document.createElement('div');
    node.className = 'axis-node axis-' + ax.axis;

    const head = document.createElement('div');
    head.className = 'axis-head' + (ax.axis === 1 ? ' open' : '');
    head.innerHTML = `<span class="caret">▶</span>
      <span>${ax.axisLabel}</span>
      <span class="cnt">(${ax.signalCount})</span>`;
    node.appendChild(head);

    const groupsWrap = document.createElement('div');
    groupsWrap.className = 'groups';
    groupsWrap.style.display = ax.axis === 1 ? 'block' : 'none';

    ax.groups.forEach((g) => {
      const gnode = document.createElement('div');
      gnode.className = 'group-node';

      const gh = document.createElement('div');
      const isFault = g.group === 'fault';
      const fired = isFault && g.triggered > 0;
      gh.className = 'group-head' + (fired ? ' fire' : '');
      let label = g.groupLabel;
      if (isFault && g.total !== undefined) {
        if (g.noData) {
          label += ` (${g.triggered} 触发 / ${g.total}，其中 ${g.noData} 无数据)`;
        } else {
          label += ` (${g.triggered} 触发 / ${g.total})`;
        }
      } else {
        label += ` (${g.signals.length})`;
      }
      gh.innerHTML = `<span class="caret">▶</span><span>${esc(label)}</span>`;
      if (fired) {
        const b = document.createElement('span');
        b.className = 'badge';
        b.textContent = g.triggered;
        gh.appendChild(b);
      }
      gnode.appendChild(gh);

      const list = document.createElement('div');
      list.className = 'sig-list';

      // 将带有 parent 的 bit 信号归入对应的父字（*_raw）下方
      const bitsByParent = new Map();
      const topSignals = [];
      g.signals.forEach((sig) => {
        if (sig.parent) {
          if (!bitsByParent.has(sig.parent)) bitsByParent.set(sig.parent, []);
          bitsByParent.get(sig.parent).push(sig);
        } else {
          topSignals.push(sig);
        }
      });
      bitsByParent.forEach((arr) => {
        arr.sort((a, b) => (a.bit ?? 999) - (b.bit ?? 999));
      });

      const renderedParents = new Set();
      topSignals.forEach((sig) => {
        const baseKey = sig.key.endsWith('_raw') ? sig.key.slice(0, -4) : sig.key;
        const children = bitsByParent.get(baseKey);
        if (children && children.length) {
          renderedParents.add(baseKey);
          const wnode = document.createElement('div');
          wnode.className = 'word-node';
          const { item, caretEl } = createSigItem(ax, g, sig, isFault, true);
          const cwrap = document.createElement('div');
          cwrap.className = 'bit-children';
          children.forEach((csig) => {
            const { item: citem } = createSigItem(ax, g, csig, isFault, false);
            cwrap.appendChild(citem);
          });
          if (caretEl) {
            caretEl.addEventListener('click', (ev) => {
              ev.stopPropagation();
              caretEl.classList.toggle('open');
              cwrap.classList.toggle('open');
            });
          }
          wnode.appendChild(item);
          wnode.appendChild(cwrap);
          list.appendChild(wnode);
        } else {
          const { item } = createSigItem(ax, g, sig, isFault, false);
          list.appendChild(item);
        }
      });

      // 兜底：若存在无父字节点的 bit 信号，仍直接渲染
      bitsByParent.forEach((children, pkey) => {
        if (renderedParents.has(pkey)) return;
        children.forEach((csig) => {
          const { item } = createSigItem(ax, g, csig, isFault, false);
          list.appendChild(item);
        });
      });

      gh.addEventListener('click', () => {
        gh.classList.toggle('open');
        list.classList.toggle('open');
      });
      // 驱动器故障组默认展开
      if (isFault && fired) { gh.classList.add('open'); list.classList.add('open'); }

      gnode.appendChild(list);
      groupsWrap.appendChild(gnode);
    });

    head.addEventListener('click', () => {
      head.classList.toggle('open');
      const open = head.classList.contains('open');
      groupsWrap.style.display = open ? 'block' : 'none';
    });

    node.appendChild(groupsWrap);
    elTree.appendChild(node);
  });

  applyFilter();
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

// 过滤（空格多词组合 + 分类胶囊 + 清空按钮 + Esc）
const elFilter = $('filter');
const elBtnClearFilter = $('btnClearFilter');
let _filterDebounceTimer = null;
if (elFilter) {
  elFilter.addEventListener('input', (e) => {
    S.filterText = e.target.value.trim().toLowerCase();
    if (elBtnClearFilter) elBtnClearFilter.hidden = !S.filterText;
    if (_filterDebounceTimer) clearTimeout(_filterDebounceTimer);
    if (!S.filterText) {
      applyFilter();
    } else {
      _filterDebounceTimer = setTimeout(() => {
        _filterDebounceTimer = null;
        applyFilter();
      }, 120);
    }
  });
  elFilter.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && elFilter.value) {
      e.preventDefault();
      elFilter.value = '';
      S.filterText = '';
      if (_filterDebounceTimer) { clearTimeout(_filterDebounceTimer); _filterDebounceTimer = null; }
      if (elBtnClearFilter) elBtnClearFilter.hidden = true;
      applyFilter();
    } else if (e.key === 'Enter' && elTree && elTree.querySelectorAll) {
      const items = elTree.querySelectorAll('.sig-item');
      for (let i = 0; i < items.length; i++) {
        const it = items[i];
        if (it.style.display === 'none') continue;
        const ax = parseInt(it.dataset.axis, 10);
        const key = it.dataset.key;
        const sig = findSig(ax, key);
        if (sig) {
          e.preventDefault();
          const newPage = $('chkAppend') ? !$('chkAppend').checked : false;
          selectSignalItem(it, ax, sig);
          addCurve({ axis: ax, key: sig.key, label: sig.label, unit: sig.unit }, newPage);
          break;
        }
      }
    }
  });
}
if (elBtnClearFilter) {
  elBtnClearFilter.addEventListener('click', () => {
    if (elFilter) { elFilter.value = ''; elFilter.focus(); }
    S.filterText = '';
    elBtnClearFilter.hidden = true;
    applyFilter();
  });
}

const elTreePills = $('treePills');
if (elTreePills && elTreePills.addEventListener) {
  elTreePills.addEventListener('click', (e) => {
    const btn = e.target && e.target.closest ? e.target.closest('.pill') : null;
    if (!btn || !btn.dataset || !btn.dataset.cat) return;
    S.filterCat = btn.dataset.cat;
    elTreePills.querySelectorAll('.pill').forEach((p) => p.classList.toggle('active', p === btn));
    applyFilter();
  });
}

function matchSigCategory(it, cat) {
  if (!cat || cat === 'all') return true;
  if (cat === 'fav') return it.dataset.fav === '1';
  if (cat === 'fired') return it.dataset.fired === '1';
  if (cat === 'changed') return it.dataset.changed === '1';
  if (cat === 'plotted') return it.classList.contains('plotted');
  const g = it.dataset.group || '';
  if (cat === 'analog') return ['analog', 'setpoint', 'temp', 'imu'].indexOf(g) >= 0;
  if (cat === 'discrete') return ['state', 'fault', 'ctrl'].indexOf(g) >= 0;
  if (cat === 'vortex' || cat === 'typhoon') {
    if (['ctrl', 'state', 'fault'].indexOf(g) < 0) return false;
    const raw = ((it.dataset.key || '') + ' ' + (it.textContent || '')).toLowerCase();
    if (cat === 'vortex') return raw.indexOf('antivortex') >= 0 || raw.indexOf('抗涡') >= 0;
    return raw.indexOf('typhoon') >= 0 || raw.indexOf('台风') >= 0 || raw.indexOf('抗大风') >= 0;
  }
  return true;
}

function applyFilter() {
  const q = S.filterText;
  const tokens = q ? q.split(/\s+/).filter(Boolean) : [];
  const cat = S.filterCat || 'all';
  const activeFilter = !!(tokens.length || cat !== 'all');
  if (activeFilter && !S._filterSavedFold) {
    S._filterSavedFold = {
      axes: Array.from(elTree.querySelectorAll('.axis-node')).map((n) => {
        const h = n.querySelector('.axis-head');
        const gw = n.querySelector('.groups');
        return { n, open: !!(h && h.classList.contains('open')), disp: gw ? gw.style.display : '' };
      }),
      groups: Array.from(elTree.querySelectorAll('.group-node')).map((g) => {
        const h = g.querySelector('.group-head');
        const sl = g.querySelector('.sig-list');
        return { g, open: !!(h && h.classList.contains('open')), slOpen: !!(sl && sl.classList.contains('open')) };
      }),
      words: Array.from(elTree.querySelectorAll('.word-node')).map((wn) => {
        const cwrap = wn.querySelector('.bit-children');
        const caret = wn.querySelector('.word-caret');
        return { wn, open: !!(cwrap && cwrap.classList.contains('open')), caretOpen: !!(caret && caret.classList.contains('open')) };
      }),
    };
  }
  elTree.querySelectorAll('.sig-item').forEach((it) => {
    const hay = ((it.dataset && it.dataset.searchText) || '') + ' ' + (it.textContent || '').toLowerCase();
    const textOk = !tokens.length || tokens.every((tk) => hay.indexOf(tk) >= 0);
    const show = textOk && matchSigCategory(it, cat);
    it.style.display = show ? '' : 'none';
  });
  // 父字节点：若子 bit 有可见项，确保父字与子列表一并显示并展开
  elTree.querySelectorAll('.word-node').forEach((wn) => {
    const cwrap = wn.querySelector('.bit-children');
    const caret = wn.querySelector('.word-caret');
    const parentItem = wn.querySelector(':scope > .sig-item');
    const anyChild = cwrap
      ? Array.from(cwrap.querySelectorAll('.sig-item')).some((it) => it.style.display !== 'none')
      : false;
    const parentShow = parentItem ? parentItem.style.display !== 'none' : false;
    wn.style.display = (anyChild || parentShow) ? '' : 'none';
    if (activeFilter && anyChild) {
      if (parentItem) parentItem.style.display = '';
      if (cwrap) cwrap.classList.add('open');
      if (caret) caret.classList.add('open');
    }
  });
  // 组内无可见项则隐藏组
  elTree.querySelectorAll('.group-node').forEach((g) => {
    const any = Array.from(g.querySelectorAll('.sig-item'))
      .some((it) => it.style.display !== 'none');
    g.style.display = any ? '' : 'none';
    if (activeFilter && any) {
      g.querySelector('.group-head').classList.add('open');
      g.querySelector('.sig-list').classList.add('open');
    }
  });
  // 轴级空隐藏与自动展开
  elTree.querySelectorAll('.axis-node').forEach((axNode) => {
    const anyGroup = Array.from(axNode.querySelectorAll('.group-node'))
      .some((g) => g.style.display !== 'none');
    axNode.style.display = anyGroup ? '' : 'none';
    if (activeFilter && anyGroup) {
      const h = axNode.querySelector('.axis-head');
      const gw = axNode.querySelector('.groups');
      if (h) h.classList.add('open');
      if (gw) gw.style.display = 'block';
    }
  });
  if (!activeFilter && S._filterSavedFold) {
    const snap = S._filterSavedFold;
    S._filterSavedFold = null;
    snap.axes.forEach((a) => {
      const h = a.n.querySelector('.axis-head');
      const gw = a.n.querySelector('.groups');
      if (h) h.classList.toggle('open', a.open);
      if (gw) gw.style.display = a.disp;
    });
    snap.groups.forEach((g) => {
      const h = g.g.querySelector('.group-head');
      const sl = g.g.querySelector('.sig-list');
      if (h) h.classList.toggle('open', g.open);
      if (sl) sl.classList.toggle('open', g.slOpen);
    });
    snap.words.forEach((w) => {
      const cwrap = w.wn.querySelector('.bit-children');
      const caret = w.wn.querySelector('.word-caret');
      if (cwrap) cwrap.classList.toggle('open', w.open);
      if (caret) caret.classList.toggle('open', w.caretOpen);
    });
  }
}

// ============================================================
// 快捷作图按钮
// ============================================================
function findSig(axis, key) {
  if (!S.signalTree) return null;
  const ax = S.signalTree.axes.find((x) => x.axis === axis);
  if (!ax) return null;
  for (const g of ax.groups) {
    const s = g.signals.find((x) => x.key === key);
    if (s) return s;
  }
  return null;
}

function resolveAxisSignal(axis, preferredKey, labelPatterns) {
  const exact = preferredKey ? findSig(axis, preferredKey) : null;
  if (exact) return exact;
  if (!S.signalTree || !Array.isArray(S.signalTree.axes) || !Array.isArray(labelPatterns)) return null;
  const ax = S.signalTree.axes.find((x) => x.axis === axis);
  if (!ax) return null;
  const allSigs = [];
  (ax.groups || []).forEach((g) => (g.signals || []).forEach((s) => allSigs.push(s)));
  for (let i = 0; i < labelPatterns.length; i++) {
    const pat = labelPatterns[i];
    const hit = allSigs.find((s) => pat.test(String(s.label || '')));
    if (hit) return hit;
  }
  return null;
}

function plotQuickThreeAxis(keyFn, missingMsg, labelPatterns) {
  if (!S.signalTree) { toast('请先加载数据', true); return; }
  const curves = [];
  for (const a of [1, 2, 3]) {
    const s = resolveAxisSignal(a, keyFn(a), labelPatterns);
    if (s) curves.push({ axis: a, key: s.key, label: s.label, unit: s.unit });
  }
  if (curves.length) appendPageCurves(curves, false);
  else toast(missingMsg, true);
}

$('btnPlotPos').addEventListener('click', () => plotQuickThreeAxis(
  (a) => `gPitPosEnc1[${a - 1}]`, '未找到位置信号', [/编码器位置/, /桨叶位置/]));
$('btnPlotSpd').addEventListener('click', () => plotQuickThreeAxis(
  (a) => `gPitSpeed[${a - 1}]`, '未找到速度信号', [/变桨实际速度/, /实际速度/]));
$('btnPlotCur').addEventListener('click', () => plotQuickThreeAxis(
  (a) => `gPitDrvCurrentInv[${a - 1}]`, '未找到电流信号', [/变桨驱动电流|驱动器电流|驱动电流/]));
$('btnPlotBus').addEventListener('click', () => plotQuickThreeAxis(
  (a) => `gPitch${a}DCBusVoltage`, '未找到母线电压信号', [/母线电压/]));
$('btnPlotVer').addEventListener('click', () => {
  closeAllPopovers();
  plotQuickThreeAxis((a) => (a === 1 ? 'gsPitchVersion' : `gsPitchVersion${a}`), '未找到变桨版本号信号', [/变桨版本/]);
});
$('btnPlotType').addEventListener('click', () => {
  closeAllPopovers();
  plotQuickThreeAxis((a) => `AI_Pitch_Pit${a}TypeCode`, '未找到机型代号信号', [/机型代号/]);
});
if ($('btnPlotFollowErr')) {
  $('btnPlotFollowErr').addEventListener('click', () => {
    closeAllPopovers();
    if (!S.signalTree) { toast('无数据', true); return; }
    const curves = [1, 2, 3].map((a) => ({
      axis: a,
      key: '__derived__:pos_err',
      label: '位置跟随误差(给定-反馈)',
      unit: '°',
    }));
    appendPageCurves(curves, false);
  });
}

function selectSignalItem(el, axis, sig) {
  elTree.querySelectorAll('.sig-item.selected').forEach((n) => n.classList.remove('selected'));
  if (el) el.classList.add('selected');
  S.selectedSignal = sig ? { axis, key: sig.key, label: sig.label, unit: sig.unit } : null;
}

function normalizeAxisKey(key) {
  if (!key) return key;
  return String(key)
    .replace(/\[[0-9]+\]/g, '[]')
    .replace(/(gPitch)[0-9](?=[A-Za-z])/g, '$1#')
    .replace(/(gAxis)[0-9](?=[A-Za-z])/g, '$1#')
    .replace(/(AI_Pitch_Pit)[0-9](?=[A-Za-z])/g, '$1#')
    .replace(/^gsPitchVersion[23]?$/, 'gsPitchVersion#')
    .replace(/(gDriverErrWord)[0-9](?=_)/g, '$1#')
    .replace(/(PFU32_)[0-9](?=_)/g, '$1#');
}

function findCounterpartCurves(key) {
  if (!S.signalTree) return [];
  const target = normalizeAxisKey(key);
  let refLabel = null;
  let refGroup = null;
  for (const ax of S.signalTree.axes) {
    if (ax.axis === 0) continue;
    for (const g of ax.groups) {
      const s = g.signals.find((x) => x.key === key);
      if (s) { refLabel = s.label; refGroup = g.group; break; }
    }
    if (refLabel) break;
  }

  const out = [];
  for (const a of [1, 2, 3]) {
    const ax = S.signalTree.axes.find((x) => x.axis === a);
    if (!ax) continue;
    let hit = findSig(a, key);
    if (!hit) {
      for (const g of ax.groups) {
        hit = g.signals.find((s) => normalizeAxisKey(s.key) === target);
        if (hit) break;
      }
    }
    if (!hit && refLabel) {
      for (const g of ax.groups) {
        if (refGroup && g.group !== refGroup) continue;
        hit = g.signals.find((s) => s.label === refLabel);
        if (hit) break;
      }
    }
    if (hit) out.push({ axis: a, key: hit.key, label: hit.label, unit: hit.unit });
  }
  return out;
}

function runComparePreset(preset) {
  if (!S.signalTree) { toast('无数据', true); return []; }
  const specsByPreset = {
    pos: [['gPitPosEnc1[0]', [/编码器位置/, /桨叶位置/]]],
    speed: [['gPitSpeed[0]', [/变桨实际速度/, /实际速度/]]],
    cur: [['gPitDrvCurrentInv[0]', [/变桨驱动电流|驱动电流/]]],
    all: [
      ['gPitPosEnc1[0]', [/编码器位置/, /桨叶位置/]],
      ['gPitSpeed[0]', [/变桨实际速度/, /实际速度/]],
      ['gPitDrvCurrentInv[0]', [/变桨驱动电流|驱动电流/]],
    ],
  };
  const tmpls = specsByPreset[preset] || specsByPreset.all;
  const curves = [];
  for (const a of [1, 2, 3]) {
    for (const [tmpl, pats] of tmpls) {
      const k = tmpl.replace('[0]', `[${a - 1}]`);
      const s = resolveAxisSignal(a, k, pats);
      if (s) curves.push({ axis: a, key: s.key, label: s.label, unit: s.unit });
    }
  }
  if (curves.length) appendPageCurves(curves, false);
  else toast('未找到可对比的三轴信号', true);
  return curves;
}

function closeAllPopovers(exceptId) {
  ['displayMenu', 'compareMenu', 'tplMenu', 'fileMenu', 'exportMenu', 'toolsMenu'].forEach((id) => {
    if (id === exceptId) return;
    const el = $(id);
    if (el) el.hidden = true;
  });
}

$('btnCompare').addEventListener('click', (e) => {
  e.stopPropagation();
  if (!S.signalTree) { toast('无数据', true); return; }
  const menu = $('compareMenu');
  if (menu) {
    const show = !!menu.hidden;
    closeAllPopovers(show ? 'compareMenu' : null);
    menu.hidden = !show;
  } else {
    runComparePreset('all');
  }
});

if ($('compareMenu') && $('compareMenu').addEventListener) {
  $('compareMenu').addEventListener('click', (e) => {
    e.stopPropagation();
    const btn = e.target && e.target.closest ? e.target.closest('[data-cmp]') : null;
    if (!btn) return;
    $('compareMenu').hidden = true;
    runComparePreset(btn.dataset.cmp);
  });
}

// ============================================================
// 页面与子绘图管理
// ============================================================
function updateCurveCount() {
  const el = $('curveCount');
  const page = S.pages[S.curPage];
  const n = getPageAllCurves(page).length;
  if (el) el.textContent = `${n} 条曲线`;
  if (typeof renderFileTabs === 'function' && S.files && S.files.length) {
    renderFileTabs();
  }
}

function renderSubplotsBar() {
  const wrap = $('subTabs');
  const btnExit = $('btnExitSubFocus');
  const page = S.pages[S.curPage];
  const subs = getSubplots(page);
  if (page && subs.length <= 1) page.focusSub = null;
  const isFocused = !!(page && subs.length > 1 && typeof page.focusSub === 'number'
    && page.focusSub >= 0 && page.focusSub < subs.length);
  if (wrap) {
    wrap.replaceChildren();
    if (subs.length > 1) {
      subs.forEach((sp, idx) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'sub-btn' + (idx === (page.activeSub || 0) ? ' active' : '');
        b.title = isFocused
          ? `切换到子图${idx + 1}全屏`
          : `激活子图${idx + 1}（双击画布可全屏显示该子图）`;

        const lbl = document.createElement('span');
        lbl.textContent = `子图${idx + 1}`;
        b.appendChild(lbl);

        const xBtn = document.createElement('span');
        xBtn.className = 'sub-x';
        xBtn.textContent = '×';
        xBtn.title = `删除子图${idx + 1}`;
        xBtn.addEventListener('click', (ev) => {
          ev.stopPropagation();
          removeSubplotAt(idx);
        });
        b.appendChild(xBtn);

        b.addEventListener('click', () => {
          if (page.activeSub === idx && !isFocused) return;
          page.activeSub = idx;
          if (isFocused) {
            page.focusSub = idx;
            renderSubplotsBar();
            redrawLocal(true);
          } else {
            renderSubplotsBar();
            updateActiveSubplotBadge(page);
          }
        });
        wrap.appendChild(b);
      });
    }
  }
  if (btnExit) {
    btnExit.hidden = !isFocused;
    if (isFocused) btnExit.textContent = `⤢ 退出全屏 (子图${page.focusSub + 1})`;
  }
}

function closePageAt(idx) {
  if (S.pages.length <= 1) {
    S.pages[0] = makePage();
    S.curPage = 0;
  } else {
    S.pages.splice(idx, 1);
    if (S.curPage >= S.pages.length) S.curPage = S.pages.length - 1;
    else if (idx < S.curPage) S.curPage = Math.max(0, S.curPage - 1);
  }
  renderPages();
  redraw();
}

function renderPages() {
  const bar = $('pageBar');
  bar.querySelectorAll('.page-btn').forEach((b) => b.remove());
  const addBtn = $('btnNewPage');
  S.pages.forEach((p, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'page-btn' + (i === S.curPage ? ' active' : '');
    const allC = getPageAllCurves(p);
    b.title = allC.length
      ? (`双击重命名 · 包含: ` + allC.slice(0, 6).map((c) => axisLabel(c.axis) + c.label).join(', '))
      : '双击重命名页签';

    const titleSpan = document.createElement('span');
    titleSpan.className = 'page-title';
    titleSpan.textContent = p.title || ('Page' + (i + 1));
    b.appendChild(titleSpan);

    const xBtn = document.createElement('span');
    xBtn.className = 'page-x';
    xBtn.textContent = '×';
    xBtn.title = '关闭此页';
    xBtn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      closePageAt(i);
    });
    b.appendChild(xBtn);

    b.addEventListener('click', () => {
      captureSharedXRange();
      S.curPage = i;
      renderPages();
      redraw();
    });
    b.addEventListener('dblclick', (ev) => {
      ev.stopPropagation();
      const inp = document.createElement('input');
      inp.type = 'text';
      inp.className = 'page-rename';
      inp.value = p.title || ('Page' + (i + 1));
      b.replaceChildren(inp);
      inp.focus();
      if (typeof inp.select === 'function') inp.select();
      const commit = (save) => {
        if (save) {
          const val = inp.value.trim();
          p.title = val || undefined;
        }
        renderPages();
      };
      inp.addEventListener('keydown', (ke) => {
        if (ke.key === 'Enter') {
          ke.preventDefault();
          if (ke.isComposing || ke.keyCode === 229) return;
          commit(true);
        } else if (ke.key === 'Escape') {
          ke.preventDefault();
          commit(false);
        }
      });
      inp.addEventListener('blur', () => commit(true));
    });
    bar.insertBefore(b, addBtn);
  });
  renderSubplotsBar();
  updateCurveCount();
}

function addSubplotBelow() {
  const page = S.pages[S.curPage];
  if (!page) return;
  getActiveSubplot(page);
  page.subplots.push({ curves: [] });
  page.activeSub = page.subplots.length - 1;
  page.focusSub = null;
  renderSubplotsBar();
  if (getPageAllCurves(page).length) {
    redrawLocal(true);
  }
  toast(`已添加子图${page.subplots.length}，双击信号可绘制到该子图`);
}

function removeSubplotAt(idx) {
  const page = S.pages[S.curPage];
  if (!page) return;
  const subs = getSubplots(page);
  if (subs.length <= 1 || idx < 0 || idx >= subs.length) return;
  page.subplots.splice(idx, 1);
  if (typeof page.focusSub === 'number') {
    if (page.focusSub === idx) page.focusSub = null;
    else if (idx < page.focusSub) page.focusSub -= 1;
  }
  const curAct = page.activeSub || 0;
  if (curAct >= page.subplots.length) page.activeSub = page.subplots.length - 1;
  else if (idx < curAct) page.activeSub = Math.max(0, curAct - 1);
  page.curves = page.subplots[0].curves;
  renderSubplotsBar();
  updateCurveCount();
  redraw();
}

function removeActiveSubplot() {
  const page = S.pages[S.curPage];
  if (!page) return;
  removeSubplotAt(page.activeSub || 0);
}

function exitSubplotFocus() {
  const page = S.pages[S.curPage];
  if (!page || page.focusSub === null || page.focusSub === undefined) return;
  page.focusSub = null;
  renderSubplotsBar();
  redrawLocal(true);
}

if ($('btnAddSubplot')) $('btnAddSubplot').addEventListener('click', addSubplotBelow);
if ($('btnExitSubFocus')) $('btnExitSubFocus').addEventListener('click', exitSubplotFocus);

// Plotly 在 .nsewdrag 上 mousedown 时会把 .dragcover 挂到 body 并随后移除，导致浏览器完全不合成原生 dblclick；
// 因此在 document 捕获阶段通过两次左键 mousedown（<=380ms、位移<=8px）识别双击并命中对应子图。
(function setupSubplotDoubleClick() {
  let lastDown = null;
  document.addEventListener('mousedown', (e) => {
    if (e.button !== 0 || S.abMode || !S.plotEl || !S.plotEl._fullLayout) {
      lastDown = null;
      return;
    }
    if (e.target && e.target.closest
        && e.target.closest('button, input, select, a, .ctx-menu, .ab-cursor-handle, .legend, .modebar')) {
      lastDown = null;
      return;
    }
    const page = S.pages[S.curPage];
    const allSubs = getSubplots(page);
    if (!page || allSubs.length <= 1) { lastDown = null; return; }
    const rect = S.plotEl.getBoundingClientRect();
    if (e.clientX < rect.left || e.clientX > rect.right
        || e.clientY < rect.top || e.clientY > rect.bottom) {
      lastDown = null;
      return;
    }
    const now = Date.now();
    const isDbl = lastDown
      && (now - lastDown.t) <= 380
      && Math.hypot(e.clientX - lastDown.x, e.clientY - lastDown.y) <= 8;
    if (!isDbl) {
      lastDown = { t: now, x: e.clientX, y: e.clientY };
      return;
    }
    lastDown = null;
    e.preventDefault();
    e.stopPropagation();

    const isFocused = typeof page.focusSub === 'number'
      && page.focusSub >= 0 && page.focusSub < allSubs.length;
    if (isFocused) {
      exitSubplotFocus();
      return;
    }
    let hitSub = page.activeSub || 0;
    const fl = S.plotEl._fullLayout;
    const py = e.clientY - rect.top;
    const yKeys = Object.keys(fl).filter((k) => /^yaxis\d*$/.test(k) && !fl[k].overlaying);
    yKeys.sort((a, b) => (fl[a]._offset || 0) - (fl[b]._offset || 0));
    for (let si = 0; si < yKeys.length; si++) {
      const ax = fl[yKeys[si]];
      if (py >= ax._offset && py <= ax._offset + ax._length) {
        hitSub = si;
        break;
      }
    }
    page.activeSub = hitSub;
    page.focusSub = hitSub;
    renderSubplotsBar();
    redrawLocal(true);
  }, true);
})();

$('btnNewPage').addEventListener('click', () => {
  captureSharedXRange();
  S.pages.push(makePage());
  S.curPage = S.pages.length - 1;
  renderPages();
  redraw();
});

if ($('chkSyncX')) {
  S.syncX = $('chkSyncX').checked;
  $('chkSyncX').addEventListener('change', () => {
    S.syncX = $('chkSyncX').checked;
    if (S.syncX) captureSharedXRange();
    else S.sharedXRange = null;
  });
}

// ============================================================
// 常用视图模板（内置 + localStorage 自定义）
// ============================================================
const BUILTIN_TEMPLATES = [
  {
    id: '__pos_speed__',
    name: '三轴位置 + 实际速度（双子图）',
    builtin: true,
    multiY: false,
    subplots: [
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: `gPitPosEnc1[${a - 1}]` })) },
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: `gPitSpeed[${a - 1}]` })) },
    ],
  },
  {
    id: '__cur_bus__',
    name: '三轴驱动电流 + 母线电压（双子图）',
    builtin: true,
    multiY: false,
    subplots: [
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: `gPitDrvCurrentInv[${a - 1}]` })) },
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: `gPitch${a}DCBusVoltage` })) },
    ],
  },
  {
    id: '__pos_set__',
    name: '三轴编码器位置 vs 给定对比',
    builtin: true,
    multiY: false,
    subplots: [
      { curves: [
        ...[1, 2, 3].map((a) => ({ axis: a, key: `gPitPosEnc1[${a - 1}]` })),
        ...[1, 2, 3].map((a) => ({ axis: a, key: `PitBladePosSetVal[${a - 1}]` })),
      ] },
    ],
  },
  {
    id: '__pos_err_dual__',
    name: '三轴位置 + 跟随误差（双子图）',
    builtin: true,
    multiY: false,
    subplots: [
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: `gPitPosEnc1[${a - 1}]` })) },
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: '__derived__:pos_err' })) },
    ],
  },
  {
    id: '__temp_batt__',
    name: '三轴电机温度 + 备电电压（双子图）',
    builtin: true,
    multiY: false,
    subplots: [
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: `gPitMotorTemp[${a - 1}]` })) },
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: `gPitAxisBattVolt[${a - 1}]` })) },
    ],
  },
  {
    id: '__batt_hum__',
    name: '三轴备电容量 + 轴柜湿度（双子图）',
    builtin: true,
    multiY: false,
    subplots: [
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: `gAxis${a}BattCap` })) },
      { curves: [1, 2, 3].map((a) => ({ axis: a, key: `gAxis${a}Humidity` })) },
    ],
  },
];

function loadSavedTemplates() {
  try {
    if (typeof localStorage === 'undefined') return [];
    const raw = localStorage.getItem('pitch_analyzer_templates_v1');
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr : [];
  } catch (e) { return []; }
}

function saveUserTemplates(list) {
  try {
    if (typeof localStorage === 'undefined') return;
    localStorage.setItem('pitch_analyzer_templates_v1', JSON.stringify(list));
  } catch (e) {}
}

function applyTemplate(tpl) {
  if (!S.signalTree) { toast('请先加载数据文件', true); return false; }
  const subs = [];
  (tpl.subplots || []).forEach((sp) => {
    const cs = [];
    (sp.curves || []).forEach((c) => {
      if (c.key && c.key.startsWith('__derived__:')) {
        cs.push({ axis: c.axis, key: c.key, label: c.label || c.key, unit: c.unit || '', yAxis: c.yAxis });
        return;
      }
      const s = findSig(c.axis, c.key);
      if (s) cs.push({ axis: c.axis, key: s.key, label: s.label, unit: s.unit, yAxis: c.yAxis });
    });
    if (cs.length) subs.push({ curves: cs });
  });
  if (!subs.length) {
    toast('当前文件中未匹配到该模板的信号通道', true);
    return false;
  }
  const pg = {
    title: tpl.name,
    curves: subs[0].curves,
    subplots: subs,
    activeSub: 0,
  };
  S.pages.push(pg);
  S.curPage = S.pages.length - 1;
  if (typeof tpl.multiY === 'boolean' && $('chkMultiY')) {
    S.multiY = tpl.multiY;
    $('chkMultiY').checked = tpl.multiY;
  }
  renderPages();
  redraw();
  toast('已套用模板：' + tpl.name);
  return true;
}

function saveCurrentAsTemplate() {
  const page = S.pages[S.curPage];
  const all = getPageAllCurves(page);
  if (!all.length) { toast('当前页没有曲线，无法保存模板', true); return; }
  const defName = (page.title && page.title !== 'Page1') ? page.title : ('视图模板' + (loadSavedTemplates().length + 1));
  const name = typeof prompt === 'function' ? prompt('请输入模板名称：', defName) : defName;
  if (!name || !name.trim()) return;
  const tpl = {
    id: 'u_' + Date.now(),
    name: name.trim(),
    multiY: !!S.multiY,
    subplots: getSubplots(page).map((sp) => ({
      curves: (sp.curves || []).map((c) => ({ axis: c.axis, key: c.key, yAxis: c.yAxis })),
    })),
  };
  const list = loadSavedTemplates();
  list.push(tpl);
  saveUserTemplates(list);
  toast('已保存模板「' + tpl.name + '」');
}

function exportTemplatesJson() {
  const list = loadSavedTemplates();
  if (!list.length) { toast('暂无自定义模板可导出', true); return; }
  const blob = new Blob([JSON.stringify(list, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'spot_templates.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  toast(`已导出 ${list.length} 个模板`);
}

function importTemplatesJson() {
  const inp = document.createElement('input');
  inp.type = 'file';
  inp.accept = '.json,application/json';
  inp.addEventListener('change', async () => {
    const f = inp.files && inp.files[0];
    if (!f) return;
    try {
      const txt = await f.text();
      const arr = JSON.parse(txt);
      if (!Array.isArray(arr)) throw new Error('JSON 必须是模板数组');
      const cur = loadSavedTemplates();
      let added = 0;
      arr.forEach((tpl) => {
        if (tpl && tpl.name && Array.isArray(tpl.subplots)) {
          cur.push(Object.assign({}, tpl, { id: 'u_' + Date.now() + '_' + added, builtin: false }));
          added += 1;
        }
      });
      saveUserTemplates(cur);
      toast(`已导入 ${added} 个模板`);
    } catch (e) {
      toast('导入模板失败：' + e.message, true);
    }
  });
  inp.click();
}

function renderTemplateMenu() {
  const menu = $('tplMenu');
  if (!menu) return;
  menu.replaceChildren();
  const saveBtn = document.createElement('button');
  saveBtn.type = 'button';
  saveBtn.className = 'pop-item';
  saveBtn.textContent = '＋ 保存当前页为常用模板';
  saveBtn.addEventListener('click', () => { menu.hidden = true; saveCurrentAsTemplate(); });
  menu.appendChild(saveBtn);

  const ioRow = document.createElement('div');
  ioRow.className = 'tpl-io-row';
  const btnImp = document.createElement('button');
  btnImp.type = 'button';
  btnImp.className = 'btn tiny';
  btnImp.textContent = '导入 JSON';
  btnImp.addEventListener('click', (ev) => { ev.stopPropagation(); menu.hidden = true; importTemplatesJson(); });
  const btnExp = document.createElement('button');
  btnExp.type = 'button';
  btnExp.className = 'btn tiny';
  btnExp.textContent = '导出 JSON';
  btnExp.addEventListener('click', (ev) => { ev.stopPropagation(); menu.hidden = true; exportTemplatesJson(); });
  ioRow.appendChild(btnImp);
  ioRow.appendChild(btnExp);
  menu.appendChild(ioRow);

  const sep = document.createElement('div');
  sep.className = 'pop-sep';
  menu.appendChild(sep);

  const hdr = document.createElement('div');
  hdr.className = 'pop-title';
  hdr.textContent = '套用视图模板（新建页）：';
  menu.appendChild(hdr);

  const all = BUILTIN_TEMPLATES.concat(loadSavedTemplates());
  all.forEach((tpl) => {
    const item = document.createElement('div');
    item.className = 'pop-item';
    const lbl = document.createElement('span');
    lbl.textContent = (tpl.builtin ? '📌 ' : '★ ') + tpl.name;
    lbl.style.flex = '1';
    item.appendChild(lbl);
    if (!tpl.builtin) {
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'pop-del';
      del.textContent = '✕';
      del.title = '删除模板';
      del.addEventListener('click', (ev) => {
        ev.stopPropagation();
        const rest = loadSavedTemplates().filter((x) => x.id !== tpl.id);
        saveUserTemplates(rest);
        renderTemplateMenu();
      });
      item.appendChild(del);
    }
    item.addEventListener('click', () => { menu.hidden = true; applyTemplate(tpl); });
    menu.appendChild(item);
  });
}

if ($('btnTpl')) {
  $('btnTpl').addEventListener('click', (e) => {
    e.stopPropagation();
    const menu = $('tplMenu');
    if (!menu) return;
    const show = !!menu.hidden;
    closeAllPopovers(show ? 'tplMenu' : null);
    if (show) renderTemplateMenu();
    menu.hidden = !show;
  });
}

$('btnClear').addEventListener('click', () => {
  const page = S.pages[S.curPage];
  if (page) {
    page.curves = [];
    page.subplots = [{ curves: page.curves }];
    page.activeSub = 0;
  }
  S.eventMarker = null;
  renderSubplotsBar();
  updateCurveCount();
  redraw();
});

// ============================================================
// 拖拽左侧信号树条目直接投放到指定子图（底部边缘自动新建子图）
// ============================================================
(function setupSignalDropTarget() {
  const host = $('plotHost');
  if (!host || typeof host.addEventListener !== 'function') return;

  let hintEl = null;
  function ensureHint() {
    if (!hintEl || !host.contains(hintEl)) {
      hintEl = document.createElement('div');
      hintEl.className = 'plot-drop-hint';
      hintEl.hidden = true;
      host.appendChild(hintEl);
    }
    return hintEl;
  }
  function hideHint() {
    host.classList.remove('sig-drop-over');
    if (hintEl) hintEl.hidden = true;
  }
  function isSignalDrag(ev) {
    const types = ev.dataTransfer && ev.dataTransfer.types;
    if (!types) return false;
    return Array.from(types).includes('application/x-spot-signal');
  }
  function resolveDropTarget(clientY) {
    const rect = host.getBoundingClientRect();
    const yRel = clientY - rect.top;
    const h = Math.max(1, rect.height);
    const page = S.pages[S.curPage];
    const subs = page ? getSubplots(page) : [];
    const hasCurves = page ? getPageAllCurves(page).length > 0 : false;
    if (hasCurves && yRel >= h * 0.84) {
      return { newSub: true, subIdx: subs.length, top: Math.round(h * 0.84), height: Math.max(36, Math.round(h * 0.16) - 6) };
    }
    if (subs.length > 1 && S.plotEl && S.plotEl._fullLayout) {
      const fl = S.plotEl._fullLayout;
      const yKeys = Object.keys(fl).filter((k) => /^yaxis\d*$/.test(k) && !fl[k].overlaying);
      yKeys.sort((a, b) => (fl[a]._offset || 0) - (fl[b]._offset || 0));
      for (let i = 0; i < yKeys.length; i++) {
        const ax = fl[yKeys[i]];
        if (yRel >= ax._offset - 12 && yRel <= ax._offset + ax._length + 12) {
          return { newSub: false, subIdx: i, top: Math.max(4, Math.round(ax._offset)), height: Math.max(40, Math.round(ax._length)) };
        }
      }
      const idx = Math.min(subs.length - 1, Math.max(0, Math.floor((yRel / h) * subs.length)));
      return { newSub: false, subIdx: idx, top: Math.round((idx / subs.length) * h) + 4, height: Math.round(h / subs.length) - 8 };
    }
    return { newSub: false, subIdx: 0, top: 8, height: Math.max(40, Math.round(h) - 16) };
  }

  host.addEventListener('dragover', (ev) => {
    if (!isSignalDrag(ev)) return;
    ev.preventDefault();
    ev.stopPropagation();
    if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'copy';
    host.classList.add('sig-drop-over');
    const tgt = resolveDropTarget(ev.clientY);
    const el = ensureHint();
    el.style.top = tgt.top + 'px';
    el.style.height = tgt.height + 'px';
    el.textContent = tgt.newSub
      ? '＋ 释放以在下方新建子图并绘制'
      : `释放以添加到 子图 ${tgt.subIdx + 1}`;
    el.hidden = false;
  });

  host.addEventListener('dragleave', (ev) => {
    if (!isSignalDrag(ev)) return;
    if (!host.contains(ev.relatedTarget)) hideHint();
  });

  host.addEventListener('drop', (ev) => {
    if (!isSignalDrag(ev)) return;
    ev.preventDefault();
    ev.stopPropagation();
    const raw = ev.dataTransfer.getData('application/x-spot-signal');
    const tgt = resolveDropTarget(ev.clientY);
    hideHint();
    if (!raw) return;
    let sig = null;
    try { sig = JSON.parse(raw); } catch (e) { return; }
    if (!sig || !sig.key) return;
    if (!S.pages.length) {
      S.pages.push(makePage());
      S.curPage = 0;
    }
    const page = S.pages[S.curPage];
    if (tgt.newSub) {
      addSubplotBelow();
    } else {
      const subs = getSubplots(page);
      page.activeSub = Math.min(subs.length - 1, Math.max(0, tgt.subIdx));
      renderSubplotsBar();
    }
    addCurve(sig, false);
  });
})();

