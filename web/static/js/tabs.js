'use strict';

// ============================================================
// 状态总览
// ============================================================
async function renderOverview(ov) {
  if (!S.sessionId) return;
  const reqSid = S.sessionId;
  try {
    const snap = await apiWithTimeout(
      '/api/snapshot/' + reqSid, {}, 30000);
    if (S.sessionId !== reqSid) return;
    drawOverview(snap);
  } catch (e) {
    if (S.sessionId !== reqSid) return;
    const grid = $('faultsCardsGrid');
    if (grid) grid.innerHTML = `<div class="fa-empty">加载失败：${esc(e.message)}</div>`;
  }
}

async function reloadWithVendor(vendorPayload, labelText) {
  if (!S.sessionId) return;
  const targetFileId = S.activeFileId;
  const reqSid = S.sessionId;
  showOverlay('正在按「' + labelText + '」重新解析故障字…');
  try {
    const ov = await apiWithTimeout('/api/reload/' + reqSid, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mapping: currentMappingName(), vendor: vendorPayload }),
    }, API_TIMEOUT_LONG);
    await afterLoad(ov, { replaceFileId: targetFileId, preservePages: true, activate: targetFileId === S.activeFileId });
  } catch (err) {
    toast('切换故障解析协议失败：' + err.message, true);
  } finally {
    hideOverlay();
  }
}

function buildVendorOptionsHtml(autoLabel) {
  const list = Array.isArray(S.vendorSpecs) ? S.vendorSpecs : [];
  const opts = [`<option value="">${esc(autoLabel)}</option>`];
  list.forEach((v, idx) => {
    const label = `${idx} - ${v.name || v.key}${v.pending ? ' (解析待定)' : ''}`;
    opts.push(`<option value="${esc(v.key)}">${esc(label)}</option>`);
  });
  return opts.join('');
}

async function refreshVendorOptions() {
  try {
    const r = await apiWithTimeout('/api/vendor_faults', {}, 5000);
    if (!r || !Array.isArray(r.vendors)) return;
    S.vendorSpecs = r.vendors;
    const selVendor = $('selFaultVendor');
    if (selVendor) {
      const cur = selVendor.value || S.faultVendor || '';
      selVendor.innerHTML = buildVendorOptionsHtml('自动识别供应商');
      if (r.vendors.some((v) => v.key === cur)) selVendor.value = cur;
      else selVendor.value = '';
    }
    if (S.lastSnapshot) drawOverview(S.lastSnapshot);
  } catch (e) {}
}

function drawOverview(snap) {
  const faults = snap.faults || [];
  const cov = (S.overview && S.overview.pfuCoverage) || {};
  const hasAnyFault = faults.some((f) => {
    const eb = f.errorBit || {};
    return eb.seen || (f.active && f.active.length > 0) || (f.seen && f.seen.length > 0);
  });

  // 顶部 tab 红色叹号与红字提醒
  const tabBtn = $('tabBtnFaults');
  if (tabBtn) {
    tabBtn.classList.toggle('has-fault', hasAnyFault);
    const totalFaultCnt = faults.reduce((acc, f) => acc + ((f.seen && f.seen.length) || 0), 0);
    const cntHtml = totalFaultCnt ? `<span class="tab-cnt" id="tabCntFaults">${totalFaultCnt}</span>` : '<span class="tab-cnt" id="tabCntFaults" hidden></span>';
    if (hasAnyFault) {
      tabBtn.innerHTML = `<span class="tab-alert" title="检测到驱动器故障">!</span>驱动器故障${cntHtml}`;
    } else {
      tabBtn.innerHTML = `驱动器故障${cntHtml}`;
    }
  }

  // 总体诊断条
  const badgeEl = $('faultsOverallBadge');
  const textEl = $('faultsOverallText');
  const activeAxes = faults.filter((f) => (f.active && f.active.length) || (f.errorBit && f.errorBit.atTrigger));
  const seenAxes = faults.filter((f) => (f.seen && f.seen.length) || (f.errorBit && f.errorBit.seen));
  if (badgeEl) {
    if (activeAxes.length) {
      badgeEl.textContent = '触发中';
      badgeEl.className = 'comm-badge bad';
    } else if (seenAxes.length) {
      badgeEl.textContent = '曾触发';
      badgeEl.className = 'comm-badge warn';
    } else {
      badgeEl.textContent = '正常';
      badgeEl.className = 'comm-badge good';
    }
  }
  if (textEl) {
    if (!hasAnyFault) {
      textEl.textContent = '三轴驱动器总故障位(STAT_ErrorActiv)与具体故障码(PFU32)均未触发。';
    } else {
      const parts = seenAxes.map((f) => {
        const eb = f.errorBit || {};
        const codes = (f.seen || []).map((x) => x.code || x.label).join('/');
        const bits = [];
        if (eb.seen) bits.push(`总故障位(${eb.edges || 1}次, ${eb.duration ?? 0}s)`);
        if (codes) bits.push(`具体故障: ${codes}`);
        return `轴${f.axis}[${bits.join('；')}]`;
      });
      textEl.textContent = '检测到驱动器故障：' + parts.join(' ，');
    }
  }

  // 三轴卡片
  const grid = $('faultsCardsGrid');
  if (!grid) return;
  grid.replaceChildren();

  faults.forEach((f) => {
    const eb = f.errorBit || {};
    const fired = (f.active && f.active.length > 0) || !!eb.atTrigger;
    const everSeen = fired || (f.seen && f.seen.length > 0) || !!eb.seen;
    const card = document.createElement('div');
    card.className = 'fa-card' + (fired ? ' fire' : (everSeen ? ' seen' : ''));

    const statusBadge = fired
      ? '<span class="comm-badge bad">触发中</span>'
      : (everSeen ? '<span class="comm-badge warn">曾触发</span>' : '<span class="comm-badge good">正常</span>');

    const c = cov[String(f.axis)] || cov[f.axis] || {};
    const vendorTxt = c.vendor || '电力电子2.5代';
    const dot = (ok) => ok ? '<span style="color:#3fb950">●</span>' : '<span style="color:#6e7681">○</span>';
    const covHtml = `<span class="fa-cov">L段${dot(c.hasL)} H段${dot(c.hasH)} Num${dot(c.hasNum)}</span>`;

    // 总故障位状态
    let ebDesc = '<span class="fa-ok">全程 0（未触发）</span>';
    if (!eb.present) {
      ebDesc = '<span style="color:var(--text-dim)">未配置 STAT_ErrorActiv</span>';
    } else if (eb.seen) {
      const tTxt = eb.firstT !== null && eb.firstT !== undefined ? `首次 ${fmt(eb.firstT, 2)}s` : '';
      ebDesc = `<span style="color:${eb.atTrigger ? '#ff6b6b' : '#f5a524'};font-weight:600">`
        + `触发点=${eb.atTrigger ? 1 : 0} · 共${eb.edges || 1}次 (${eb.duration ?? 0}s${tTxt ? ', ' + tTxt : ''})</span>`;
    }

    card.innerHTML = `
      <div class="fa-card-head">
        <span class="fa-ax a${f.axis}">轴${f.axis}</span>
        ${statusBadge}
        <span class="fa-hex">${esc(f.rawHex)} · ${esc(f.frameLabel)}</span>
      </div>
      <div class="fa-sub">
        <div class="fa-sub-head">
          <span>驱动器总故障位 (PitchStatus2.bit2)</span>
          ${eb.present ? '<button type="button" class="btn tiny fa-eb-btn">看总故障位</button>' : ''}
        </div>
        <div class="fa-sub-val">${ebDesc}</div>
      </div>
      <div class="fa-sub">
        <div class="fa-sub-head">
          <span>驱动器具体故障</span>
          <select class="fa-vendor-sel" data-axis="${f.axis}" title="单独切换轴${f.axis}的故障字解析协议">
            ${buildVendorOptionsHtml(`自动(${vendorTxt})`)}
          </select>
          ${covHtml}
        </div>
        <div class="fa-chip-list"></div>
      </div>`;

    const vSel = card.querySelector('.fa-vendor-sel');
    if (vSel) {
      const curOv = (c.overrideVendor !== undefined ? c.overrideVendor : S.faultVendors[f.axis]) || '';
      S.faultVendors[f.axis] = curOv;
      vSel.value = curOv;
      vSel.addEventListener('change', () => {
        S.faultVendors[f.axis] = vSel.value || '';
        const vals = [1, 2, 3].map((ax) => S.faultVendors[ax] || '');
        const allSame = vals.every((v) => v === vals[0]);
        S.faultVendor = allSame ? vals[0] : '';
        if ($('selFaultVendor')) $('selFaultVendor').value = S.faultVendor;
        reloadWithVendor(S.faultVendors, `轴${f.axis}: ${vSel.options[vSel.selectedIndex]?.text || '自动'}`);
      });
    }

    const head = card.querySelector('.fa-card-head');
    if (everSeen && head) {
      const btnWave = document.createElement('button');
      btnWave.type = 'button';
      btnWave.className = 'fault-jump-btn';
      btnWave.textContent = '📈 看波形';
      btnWave.title = '一键新建页面画出该轴故障位及位置/速度/电流，并聚焦到故障时刻';
      btnWave.addEventListener('click', () => jumpToFaultWaveform(f));
      head.appendChild(btnWave);
    }

    const ebBtn = card.querySelector('.fa-eb-btn');
    if (ebBtn && eb.key) {
      ebBtn.addEventListener('click', () => {
        focusEventRow({
          axis: f.axis, code: 'STAT_ErrorActiv', signal: eb.key,
          t: eb.firstT ?? (S.overview?.meta?.triggerTime),
          endT: eb.lastT,
          desc: `轴${f.axis} 驱动器总故障位`,
        }, null);
      });
    }

    const listEl = card.querySelector('.fa-chip-list');
    const items = f.seen || [];
    if (items.length) {
      items.forEach((it) => {
        const chip = document.createElement('button');
        chip.type = 'button';
        const isAlarm = it.level === 'alarm';
        const isBit = it.level === 'bit';
        chip.className = 'fa-chip' + ((isAlarm || isBit) ? ' lvl-alarm' : '');
        const lvlTxt = isBit ? 'BIT' : (isAlarm ? '报警' : '停机');
        const tSpan = (it.startT !== null && it.startT !== undefined)
          ? (it.endT !== null && it.endT !== undefined && it.endT > it.startT
            ? `${fmt(it.startT, 1)}~${fmt(it.endT, 1)}s`
            : `${fmt(it.startT, 1)}s`)
          : `[${it.startIdx}..${it.endIdx}]`;
        chip.innerHTML = `<span class="fa-lvl ${(isAlarm || isBit) ? 'alarm' : 'trip'}">${lvlTxt}</span>`
          + `<span>${esc(it.label)}</span>`
          + `<span class="fa-chip-time">${esc(tSpan)}</span>`;
        chip.title = '点击绘出该具体故障位曲线并标出首次触发时刻';
        chip.addEventListener('click', () => {
          focusEventRow({
            axis: f.axis, code: it.code || it.label, signal: it.key,
            t: it.startT, endT: it.endT, desc: it.label,
          }, null);
        });
        listEl.appendChild(chip);
      });
    } else if (c.pending) {
      const okDiv = document.createElement('div');
      okDiv.className = 'fa-ok';
      okDiv.textContent = `${vendorTxt} 未配置故障名称，记录期内各 bit 位均未置位`;
      listEl.appendChild(okDiv);
    } else {
      const okDiv = document.createElement('div');
      okDiv.className = 'fa-ok';
      okDiv.textContent = '记录期内无具体故障码触发';
      listEl.appendChild(okDiv);
    }

    if (eb.seen && !items.length) {
      const w = document.createElement('div');
      w.className = 'fa-warn-note';
      if (c.pending) {
        w.textContent = `提示：总故障位已置1，${vendorTxt} 具体故障码解析待定`;
      } else {
        const miss = [];
        if (!c.hasL) miss.push('L段');
        if (!c.hasH) miss.push('H段');
        w.textContent = miss.length
          ? `提示：总故障位已置1，但未解析到具体故障（记录期内缺${miss.join('、')}帧）`
          : '提示：总故障位已置1，但 PFU32 有效故障位未置位';
      }
      listEl.appendChild(w);
    }

    grid.appendChild(card);
  });
}

async function jumpToFaultWaveform(faultEntry) {
  if (!S.signalTree || !faultEntry) return;
  const axNum = faultEntry.axis;
  const items = (faultEntry.active && faultEntry.active.length)
    ? faultEntry.active : (faultEntry.seen || []);
  const faultCurves = [];
  const axNode = S.signalTree.axes.find((x) => x.axis === axNum);
  if (axNode) {
    const allSigs = [];
    axNode.groups.forEach((g) => (g.signals || []).forEach((s) => allSigs.push(s)));
    items.forEach((it) => {
      const hit = allSigs.find((s) =>
        (it.code && (s.code === it.code || s.key.indexOf(it.code) >= 0))
        || s.label === it.label);
      if (hit && !faultCurves.some((c) => c.key === hit.key)) {
        faultCurves.push({ axis: axNum, key: hit.key, label: hit.label, unit: hit.unit });
      }
    });
  }
  const analogCurves = [];
  [
    ['gPitPosEnc1[0]', [/编码器位置|桨叶位置/]],
    ['gPitSpeed[0]', [/变桨实际速度|实际速度/]],
    ['gPitDrvCurrentInv[0]', [/驱动电流|逆变器电流|电机电流/]],
  ].forEach(([tmpl, pats]) => {
    const k = tmpl.replace('[0]', `[${axNum - 1}]`);
    const s = (typeof resolveAxisSignal === 'function')
      ? resolveAxisSignal(axNum, k, pats)
      : findSig(axNum, k);
    if (s) analogCurves.push({ axis: axNum, key: s.key, label: s.label, unit: s.unit });
  });
  const subplots = [];
  if (analogCurves.length) subplots.push({ curves: analogCurves });
  if (faultCurves.length) subplots.push({ curves: faultCurves });
  if (!subplots.length) { toast('未找到该故障关联信号', true); return; }

  const title = `${axisLabel(axNum)} ${items[0] ? (items[0].code || items[0].label) : '故障'}`;
  const pg = {
    title,
    curves: subplots[0].curves,
    subplots,
    activeSub: 0,
  };
  S.pages.push(pg);
  S.curPage = S.pages.length - 1;
  renderPages();
  await redraw();

  // 聚焦到首次发生时刻附近或触发点
  if (S.plotEl && S.lastSeries && S.lastSeries.t && S.lastSeries.t.length) {
    const t = S.lastSeries.t;
    let tCenter = null, half = getTrigHalfWin();
    const evHit = (S.events || []).find((e) =>
      e.axis === axNum && e.kind === 'fault'
      && items.some((x) => x.code && e.code === x.code));
    if (evHit && typeof evHit.t === 'number' && isFinite(evHit.t)) {
      if (evHit.endT && isFinite(evHit.endT) && evHit.endT > evHit.t) {
        tCenter = (evHit.t + evHit.endT) / 2;
        half = Math.max((evHit.endT - evHit.t) * 0.75, 4);
      } else {
        tCenter = evHit.t;
      }
    } else if (S.overview && S.overview.meta && typeof S.overview.meta.triggerTime === 'number') {
      tCenter = S.overview.meta.triggerTime;
    }
    if (tCenter !== null) {
      const nMin = Math.max(t[0], tCenter - half);
      const nMax = Math.min(t[t.length - 1], tCenter + half);
      if (nMax > nMin) {
        try { Plotly.relayout(S.plotEl, { 'xaxis.range': [nMin, nMax] }); } catch (e) {}
      }
    }
  }
}

// ============================================================
// 事件表（含全部状态量与控制字跳变分析）
// ============================================================
function _evHay(e) {
  return `${e.code || ''} ${e.desc || ''} ${e.signal || ''}`.toLowerCase();
}
function isSafetyEvent(e) {
  const h = _evHay(e);
  return h.indexOf('安全链') >= 0 || h.indexOf('openedsl') >= 0 || h.indexOf('safety') >= 0;
}
function isLubEvent(e) {
  const h = _evHay(e);
  return h.indexOf('润滑') >= 0 || h.indexOf('lub') >= 0;
}

function filterEventList(events, kind, axis, text, excludeText) {
  const q = (text || '').trim().toLowerCase();
  const exRaw = (excludeText || '').trim().toLowerCase();
  const exTokens = exRaw ? exRaw.split(/\s+/).filter(Boolean) : [];
  // 当用户显式点击「润滑」分类胶囊时，跳过针对润滑的默认排除词，以免结果被全部清空
  const activeExTokens = (kind === 'lub')
    ? exTokens.filter((tk) => tk !== '润滑' && tk !== 'lub')
    : exTokens;
  const axFilter = (axis === undefined || axis === null) ? 'all' : String(axis);
  return (events || []).filter((e) => {
    if (kind && kind !== 'all') {
      if (kind === 'safety') {
        if (!isSafetyEvent(e)) return false;
      } else if (kind === 'lub') {
        if (!isLubEvent(e)) return false;
      } else if (kind === 'state' || kind === 'ctrl') {
        if (e.kind !== kind || isSafetyEvent(e) || isLubEvent(e)) return false;
      } else if (e.kind !== kind) {
        return false;
      }
    }
    if (axFilter !== 'all' && String(e.axis) !== axFilter) return false;
    if (q || activeExTokens.length) {
      const hay = `${e.code || ''} ${e.desc || ''} ${e.signal || ''} ${axisLabel(e.axis)}`.toLowerCase();
      if (q && hay.indexOf(q) < 0) return false;
      if (activeExTokens.length && activeExTokens.some((tk) => hay.indexOf(tk) >= 0)) return false;
    }
    return true;
  });
}

(function setupEventFilters() {
  const pills = $('evKindPills');
  if (pills && pills.addEventListener) {
    pills.addEventListener('click', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('.pill') : null;
      if (!btn || !btn.dataset || !btn.dataset.kind) return;
      S.evFilterKind = btn.dataset.kind;
      pills.querySelectorAll('.pill').forEach((p) => p.classList.toggle('active', p === btn));
      renderEvents();
    });
  }
  const axSel = $('evAxisSel');
  if (axSel) {
    axSel.addEventListener('change', () => {
      S.evFilterAxis = axSel.value || 'all';
      renderEvents();
    });
  }
  const evInp = $('evFilter');
  if (evInp) {
    evInp.addEventListener('input', () => {
      S.evFilterText = evInp.value || '';
      renderEvents();
    });
  }
  const evExInp = $('evExcludeFilter');
  if (evExInp) {
    S.evFilterExclude = evExInp.value !== undefined ? evExInp.value : '润滑';
    evExInp.addEventListener('input', () => {
      S.evFilterExclude = evExInp.value || '';
      renderEvents();
    });
  }
})();

async function focusEventRow(e, tr) {
  document.querySelectorAll('#evTable tbody tr.ev-active, #compareTable tbody tr.ev-active, #commIncTable tbody tr.ev-active')
    .forEach((r) => r.classList.remove('ev-active'));
  if (tr) tr.classList.add('ev-active');

  const hasT = typeof e.t === 'number' && isFinite(e.t);
  const half = (hasT && e.endT && isFinite(e.endT) && e.endT > e.t)
    ? Math.max((e.endT - e.t) * 0.8, 5) : 10;
  const center = (hasT && e.endT && isFinite(e.endT) && e.endT > e.t)
    ? (e.t + e.endT) / 2 : e.t;
  const xr = hasT ? { min: center - half, max: center + half } : null;
  if (xr && S.syncX) S.sharedXRange = xr;

  const targetList = [];
  if (Array.isArray(e.signals) && e.signals.length) {
    e.signals.forEach((ref) => {
      const found = findSig(ref.axis, ref.key);
      if (found) targetList.push({ axis: ref.axis, sig: found });
    });
  } else {
    let targetKey = e.signal || '';
    let s = targetKey ? findSig(e.axis, targetKey) : null;
    if (!s && targetKey && targetKey.indexOf('.bit') >= 0) {
      const rawFallback = targetKey.split('.bit')[0] + '_raw';
      s = findSig(e.axis, rawFallback);
      if (s) targetKey = s.key;
    }
    if (s) targetList.push({ axis: e.axis, sig: s });
  }

  S.eventMarker = hasT ? {
    t: e.t, endT: e.endT, axis: e.axis,
    signal: targetList.length ? targetList[0].sig.key : (e.signal || ''),
    targets: targetList.map((it) => ({ axis: it.axis, key: it.sig.key })),
    code: e.code, desc: e.desc,
  } : null;

  let page = S.pages[S.curPage];
  if (!page) {
    S.pages = [makePage()];
    S.curPage = 0;
    page = S.pages[0];
    renderPages();
  }

  if (targetList.length) {
    const subs = getSubplots(page);
    let foundSub = -1;
    for (let si = 0; si < subs.length; si++) {
      const cs = subs[si].curves || [];
      if (targetList.every((it) => cs.some((c) => c.axis === it.axis && c.key === it.sig.key))) {
        foundSub = si;
        break;
      }
    }
    if (foundSub < 0) {
      const sub = getActiveSubplot(page);
      let added = false;
      targetList.forEach((it) => {
        if (!sub.curves.some((c) => c.axis === it.axis && c.key === it.sig.key)) {
          sub.curves.push({ axis: it.axis, key: it.sig.key, label: it.sig.label, unit: it.sig.unit });
          added = true;
        }
      });
      if (added) {
        if ((page.activeSub || 0) === 0) page.curves = sub.curves;
        updateCurveCount();
        await redraw(xr);
        return;
      }
    } else if (typeof page.focusSub === 'number' && page.focusSub !== foundSub) {
      page.focusSub = foundSub;
      page.activeSub = foundSub;
      renderSubplotsBar();
    }
  }

  if (S.lastSeries && getPageAllCurves(page).length) {
    drawPlot(S.lastSeries, page, xr);
    renderStats(S.lastSeries, xr);
    if (xr) {
      updateWinSpan(xr.min, xr.max);
      if ($('chkAutoY') && $('chkAutoY').checked) autoRangeY();
    }
  }
}

function formatEventDesc(e) {
  let edgeHtml = '';
  const clsCtrl = e.kind === 'ctrl' ? ' ctrl' : '';
  if (e.kind === 'fault') {
    edgeHtml = '<span class="ev-edge rise">▲ 触发</span>';
  } else if (e.edge === 'rise') {
    edgeHtml = `<span class="ev-edge rise${clsCtrl}">▲ 0→1</span>`;
  } else if (e.edge === 'fall') {
    edgeHtml = `<span class="ev-edge fall${clsCtrl}">▼ 1→0</span>`;
  } else if (e.edge === 'mixed') {
    edgeHtml = '<span class="ev-edge mixed">⇅ 变位</span>';
  }
  let body = esc(e.desc || '');
  body = body.replace(/\s*\((0x[0-9A-Fa-f]+→0x[0-9A-Fa-f]+)\)\s*$/g,
    ' <span class="ev-hex">($1)</span>');
  body = body.replace(/\(((?:自记录起始)?持续\s+[0-9.]+s)\)/g,
    '<span class="ev-dur">($1)</span>');
  return edgeHtml + body;
}

var EV_VIEW_KEY = 'pitch_ev_view_v2';

function _evSvgEl(tag, attrs, text) {
  const ns = 'http://www.w3.org/2000/svg';
  const el = (typeof document !== 'undefined' && document.createElementNS)
    ? document.createElementNS(ns, tag)
    : document.createElement(tag);
  if (attrs) {
    Object.keys(attrs).forEach((k) => {
      if (attrs[k] !== undefined && attrs[k] !== null) {
        el.setAttribute(k, String(attrs[k]));
      }
    });
  }
  if (text !== undefined && text !== null) el.textContent = String(text);
  return el;
}

/**
 * 纯函数：把像素距离过近的点事件合并成簇，避免泳道上节点重叠。
 * events: 已包含有效数值 t 的事件数组
 * toX:    (t) => pixelX
 */
function clusterTimelineEvents(events, toX, minGapPx = 7) {
  const pts = (events || [])
    .filter((e) => e && typeof e.t === 'number' && isFinite(e.t))
    .map((e) => ({ e, x: toX(e.t) }))
    .filter((it) => typeof it.x === 'number' && isFinite(it.x))
    .sort((a, b) => a.x - b.x || a.e.t - b.e.t);

  const clusters = [];
  for (let i = 0; i < pts.length; i++) {
    const it = pts[i];
    const last = clusters[clusters.length - 1];
    if (last && Math.abs(it.x - last.anchorX) <= minGapPx) {
      last.items.push(it.e);
      last.xSum += it.x;
      last.x = last.xSum / last.items.length;
      if (it.e.t < last.tMin) last.tMin = it.e.t;
      if (it.e.t > last.tMax) last.tMax = it.e.t;
      // 代表事件优先级：fault > mode > state > ctrl
      const prio = (ev) => (ev.kind === 'fault' ? 4 : ev.kind === 'mode' ? 3 : ev.kind === 'state' ? 2 : 1);
      if (prio(it.e) > prio(last.rep)) last.rep = it.e;
    } else {
      clusters.push({
        anchorX: it.x,
        x: it.x,
        xSum: it.x,
        tMin: it.e.t,
        tMax: it.e.t,
        rep: it.e,
        items: [it.e],
      });
    }
  }
  return clusters.map((c) => ({
    x: c.x,
    tMin: c.tMin,
    tMax: c.tMax,
    rep: c.rep,
    items: c.items,
  }));
}

function getEventTimelineBounds() {
  let min = Infinity;
  let max = -Infinity;
  const expand = (v) => {
    if (typeof v === 'number' && isFinite(v)) {
      if (v < min) min = v;
      if (v > max) max = v;
    }
  };
  if (S.evTimeBounds) {
    expand(S.evTimeBounds.min);
    expand(S.evTimeBounds.max);
  }
  const tArr = S.lastSeries && S.lastSeries.t;
  if (Array.isArray(tArr) && tArr.length) {
    expand(tArr[0]);
    expand(tArr[tArr.length - 1]);
  }
  const dur = S.overview && S.overview.meta && S.overview.meta.duration;
  if (typeof dur === 'number' && isFinite(dur) && dur > 0) {
    expand(0);
    expand(dur);
  }
  const segsMap = S.modeSegments || {};
  Object.keys(segsMap).forEach((ax) => {
    (segsMap[ax] || []).forEach((seg) => {
      expand(seg.s);
      expand(seg.e);
    });
  });
  (S.events || []).forEach((e) => {
    expand(e.t);
    expand(e.endT);
  });
  if (!isFinite(min) || !isFinite(max)) return { min: 0, max: 1 };
  if (max <= min) return { min, max: min + 1 };
  return { min, max };
}

function _getEvTlViewRange(bounds) {
  const r = S.evTlRange;
  if (!r || typeof r.min !== 'number' || typeof r.max !== 'number' || r.max <= r.min) {
    return { min: bounds.min, max: bounds.max };
  }
  const fullSpan = Math.max(bounds.max - bounds.min, 1e-6);
  const span = Math.max(Math.min(r.max - r.min, fullSpan), Math.min(0.05, fullSpan));
  let lo = Math.max(bounds.min, r.min);
  let hi = lo + span;
  if (hi > bounds.max) {
    hi = bounds.max;
    lo = Math.max(bounds.min, hi - span);
  }
  return { min: lo, max: hi };
}

function _getEventTlColors() {
  const dark = (typeof document !== 'undefined'
    && document.documentElement
    && document.documentElement.dataset
    && document.documentElement.dataset.theme === 'dark');
  return dark ? {
    laneOdd: 'rgba(255,255,255,0.03)',
    laneEven: 'rgba(255,255,255,0.012)',
    laneStroke: 'rgba(148,163,184,0.16)',
    grid: 'rgba(148,163,184,0.16)',
    axisText: '#9aa5b1',
    tickText: '#7f8c9a',
    trig: '#fbbf24',
    winFill: 'rgba(96,165,250,0.14)',
    winStroke: 'rgba(96,165,250,0.72)',
    fault: '#f87171',
    alarm: '#fbbf24',
    modeAuto: 'rgba(96,165,250,0.34)',
    modeIdle: 'rgba(148,163,184,0.20)',
    modeManual: 'rgba(56,189,248,0.32)',
    modeStop: 'rgba(249,115,22,0.36)',
    modeDot: '#60a5fa',
    stateDot: '#34d399',
    ctrlDot: '#a78bfa',
    clusterStroke: '#0f172a',
    clusterText: '#f8fafc',
  } : {
    laneOdd: 'rgba(15,23,42,0.028)',
    laneEven: 'rgba(15,23,42,0.01)',
    laneStroke: 'rgba(100,116,139,0.18)',
    grid: 'rgba(100,116,139,0.16)',
    axisText: '#475569',
    tickText: '#64748b',
    trig: '#d97706',
    winFill: 'rgba(37,99,235,0.11)',
    winStroke: 'rgba(37,99,235,0.62)',
    fault: '#dc2626',
    alarm: '#d97706',
    modeAuto: 'rgba(37,99,235,0.24)',
    modeIdle: 'rgba(100,116,139,0.16)',
    modeManual: 'rgba(14,165,233,0.24)',
    modeStop: 'rgba(234,88,12,0.28)',
    modeDot: '#2563eb',
    stateDot: '#059669',
    ctrlDot: '#7c3aed',
    clusterStroke: '#ffffff',
    clusterText: '#ffffff',
  };
}

function _modeColorForText(modeText, C) {
  const txt = String(modeText || '');
  if (/急停|紧急|故障|保护|顺桨停机/.test(txt)) return C.modeStop;
  if (/手动|点动|试桨/.test(txt)) return C.modeManual;
  if (/待机|停机|停止|禁止/.test(txt)) return C.modeIdle;
  return C.modeAuto;
}

function _niceTimeStep(span, targetTicks = 7) {
  const raw = Math.max(span, 1e-6) / Math.max(targetTicks, 2);
  const pow = Math.pow(10, Math.floor(Math.log10(raw)));
  const norm = raw / pow;
  const mult = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10;
  return mult * pow;
}

function _setTlDetailHtml(html) {
  const box = $('evTlDetail');
  if (box) box.innerHTML = html;
}

function _renderClusterChips(cluster, trLookup) {
  const box = $('evTlDetail');
  if (!box) return;
  box.replaceChildren();
  const head = document.createElement('span');
  head.textContent = `${fmt(cluster.tMin, 3)}s~${fmt(cluster.tMax, 3)}s (${cluster.items.length}条): `;
  box.appendChild(head);
  const maxShow = 6;
  cluster.items.slice(0, maxShow).forEach((ev) => {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'ev-tl-detail-chip';
    chip.textContent = `${axisLabel(ev.axis)} ${ev.code || ev.kind} @${fmt(ev.t, 2)}s`;
    chip.title = `${ev.desc || ''}`;
    chip.addEventListener('click', (me) => {
      me.stopPropagation();
      const tr = trLookup ? trLookup.get(ev) : null;
      focusEventRow(ev, tr);
    });
    box.appendChild(chip);
  });
  if (cluster.items.length > maxShow) {
    const more = document.createElement('span');
    more.textContent = ` …+${cluster.items.length - maxShow}`;
    box.appendChild(more);
  }
}

let _evTlPopTimer = null;

function hideEventClusterPop(immediate) {
  if (_evTlPopTimer) {
    clearTimeout(_evTlPopTimer);
    _evTlPopTimer = null;
  }
  const pop = $('evTlPop');
  if (!pop) return;
  if (immediate) {
    pop.hidden = true;
    return;
  }
  _evTlPopTimer = setTimeout(() => {
    pop.hidden = true;
    _evTlPopTimer = null;
  }, 140);
}

function showClusterPopover(ax, clusterOrItems, mouseEv, trLookup, fallbackX) {
  if (_evTlPopTimer) {
    clearTimeout(_evTlPopTimer);
    _evTlPopTimer = null;
  }
  const pop = $('evTlPop');
  if (!pop) return;
  if (typeof pop.replaceChildren === 'function') pop.replaceChildren();
  else pop.innerHTML = '';

  const isCluster = !Array.isArray(clusterOrItems) && clusterOrItems && Array.isArray(clusterOrItems.items);
  const items = isCluster ? clusterOrItems.items : (Array.isArray(clusterOrItems) ? clusterOrItems : [clusterOrItems]);
  if (!items.length) return;
  const anchorX = isCluster ? clusterOrItems.x : (typeof fallbackX === 'number' ? fallbackX : 200);

  const head = document.createElement('div');
  head.className = 'ev-tl-pop-head';
  if (items.length > 1) {
    const tMin = isCluster ? clusterOrItems.tMin : items[0].t;
    const tMax = isCluster ? clusterOrItems.tMax : items[items.length - 1].t;
    head.textContent = `${axisLabel(ax)} 密集事件 (${items.length} 条 · ${fmt(tMin, 3)}s~${fmt(tMax, 3)}s)`;
  } else {
    const ev0 = items[0];
    const hasEnd = typeof ev0.endT === 'number' && isFinite(ev0.endT) && ev0.endT > ev0.t;
    head.textContent = `${axisLabel(ax)} 事件详情 (${fmt(ev0.t, 3)}s${hasEnd ? '~' + fmt(ev0.endT, 3) + 's' : ''})`;
  }
  pop.appendChild(head);

  const listEl = document.createElement('div');
  listEl.className = 'ev-tl-pop-list';
  const kindLabel = { fault: '故障', mode: '模式', state: '状态', ctrl: '控制' };
  items.forEach((ev) => {
    const row = document.createElement('button');
    row.type = 'button';
    row.className = 'ev-tl-pop-row';
    const kCls = kindLabel[ev.kind] ? ev.kind : 'mode';
    const hasEnd = typeof ev.endT === 'number' && isFinite(ev.endT) && ev.endT > ev.t;
    const tLabel = `${fmt(ev.t, 3)}s${hasEnd ? '~' + fmt(ev.endT, 3) + 's' : ''}`;
    row.innerHTML = `<span class="ev-tl-pop-t">${esc(tLabel)}</span>`
      + `<span class="ev-tl-pop-k ${kCls}">${kindLabel[ev.kind] || '事件'}</span>`
      + (ev.code ? `<span class="ev-tl-pop-c">${esc(ev.code)}</span>` : '')
      + `<span class="ev-tl-pop-d">${esc(ev.desc || '')}</span>`;
    row.addEventListener('click', (me) => {
      me.stopPropagation();
      hideEventClusterPop(true);
      focusEventRow(ev, trLookup ? trLookup.get(ev) : null);
    });
    listEl.appendChild(row);
  });
  pop.appendChild(listEl);
  pop.hidden = false;

  if (pop.style) {
    const winW = (typeof window !== 'undefined' && window.innerWidth) ? window.innerWidth : 1280;
    const winH = (typeof window !== 'undefined' && window.innerHeight) ? window.innerHeight : 800;
    let cx = (mouseEv && typeof mouseEv.clientX === 'number') ? mouseEv.clientX : 200;
    let cy = (mouseEv && typeof mouseEv.clientY === 'number') ? mouseEv.clientY : 160;
    if (!mouseEv || typeof mouseEv.clientX !== 'number') {
      const canvas = $('evTlCanvas');
      if (canvas && canvas.getBoundingClientRect) {
        const rect = canvas.getBoundingClientRect();
        cx = rect.left + anchorX;
        cy = rect.top + 36;
      }
    }
    const estW = Math.min(440, Math.max(280, pop.offsetWidth || 360));
    const estH = Math.min(260, pop.offsetHeight || (40 + items.length * 24));
    const left = Math.max(8, Math.min(winW - estW - 12, cx - Math.round(estW * 0.3)));
    const top = (cy + 14 + estH > winH - 10) ? Math.max(8, cy - estH - 12) : (cy + 14);
    pop.style.left = left + 'px';
    pop.style.top = top + 'px';
  }
}

function setEventViewMode(mode, skipSave) {
  const m = (mode === 'timeline' || mode === 'split' || mode === 'table') ? mode : 'table';
  S.evViewMode = m;
  hideEventClusterPop(true);
  if (!skipSave) {
    try { localStorage.setItem(EV_VIEW_KEY, m); } catch (e) {}
  }
  const sw = $('evViewSwitch');
  if (sw && sw.querySelectorAll) {
    sw.querySelectorAll('[data-evview]').forEach((b) => {
      b.classList.toggle('active', b.dataset && b.dataset.evview === m);
    });
  }
  const pane = $('pane-events');
  if (pane && pane.classList) {
    pane.classList.toggle('view-timeline', m === 'timeline');
    pane.classList.toggle('view-split', m === 'split');
    pane.classList.toggle('view-table', m === 'table');
  }
  const tlBox = $('evTimelineBox');
  const tblWrap = $('evTableWrap');
  if (tlBox) tlBox.hidden = (m === 'table');
  if (tblWrap) tblWrap.hidden = (m === 'timeline');
  if (m !== 'table') renderEventTimeline();
}

function syncEventTimelineWindow() {
  const meta = S._evTlMeta;
  const svg = $('evTlSvg');
  if (!meta || !svg || S.evViewMode === 'table') return;
  const winEl = meta.winEl;
  if (!winEl) return;
  const xr = ((typeof currentXRange === 'function') && currentXRange()) || S.sharedXRange;
  if (!xr || typeof xr.min !== 'number' || typeof xr.max !== 'number' || xr.max <= xr.min) {
    winEl.setAttribute('x', '0');
    winEl.setAttribute('width', '0');
    winEl.setAttribute('opacity', '0');
    return;
  }
  const x1 = Math.max(meta.padL, Math.min(meta.padL + meta.plotW, meta.toX(xr.min)));
  const x2 = Math.max(meta.padL, Math.min(meta.padL + meta.plotW, meta.toX(xr.max)));
  const w = Math.max(2, x2 - x1);
  winEl.setAttribute('x', x1.toFixed(1));
  winEl.setAttribute('width', w.toFixed(1));
  winEl.setAttribute('opacity', '1');
}

function renderEventTimeline(filteredList, trLookup) {
  const svg = $('evTlSvg');
  if (!svg || S.evViewMode === 'table') return;
  const list = Array.isArray(filteredList)
    ? filteredList
    : filterEventList(S.events, S.evFilterKind, S.evFilterAxis, S.evFilterText, S.evFilterExclude);

  const canvas = $('evTlCanvas');
  const cw = (canvas && canvas.clientWidth > 60) ? canvas.clientWidth : 960;
  const lanes = [1, 2, 3];
  if (list.some((e) => e.axis === 0) || S.evFilterAxis === '0') lanes.unshift(0);

  const padL = 54;
  const padR = 14;
  const padT = 8;
  const padB = 20;
  const laneH = lanes.length > 3 ? 25 : 28;
  const totalH = padT + lanes.length * laneH + padB;
  const plotW = Math.max(120, cw - padL - padR);

  svg.setAttribute('viewBox', `0 0 ${cw} ${totalH}`);
  svg.setAttribute('width', String(cw));
  svg.setAttribute('height', String(totalH));
  svg.style.height = totalH + 'px';
  if (typeof svg.replaceChildren === 'function') svg.replaceChildren();
  else svg.innerHTML = '';

  const bounds = getEventTimelineBounds();
  const vr = _getEvTlViewRange(bounds);
  const span = Math.max(vr.max - vr.min, 1e-6);
  const toX = (t) => padL + ((t - vr.min) / span) * plotW;
  const C = _getEventTlColors();

  // 波形可见窗口高亮底框
  const winRect = _evSvgEl('rect', {
    class: 'ev-tl-win',
    x: padL, y: padT, width: 0, height: lanes.length * laneH,
    fill: C.winFill, stroke: C.winStroke, 'stroke-width': 1, 'stroke-dasharray': '3,2',
    opacity: 0, 'pointer-events': 'none',
  });

  // 泳道底板 + 模式色带
  const laneIndex = new Map();
  lanes.forEach((ax, idx) => {
    laneIndex.set(ax, idx);
    const y0 = padT + idx * laneH;
    svg.appendChild(_evSvgEl('rect', {
      x: padL, y: y0, width: plotW, height: laneH,
      fill: idx % 2 === 0 ? C.laneOdd : C.laneEven,
      stroke: C.laneStroke, 'stroke-width': 0.8,
    }));
    svg.appendChild(_evSvgEl('text', {
      x: padL - 8, y: y0 + laneH / 2 + 4,
      'text-anchor': 'end', 'font-size': 11, fill: C.axisText,
      'font-weight': 600,
    }, ax === 0 ? '主控' : `轴${ax}`));

    // 模式底带（Pitch_StatWord）
    const segs = (S.modeSegments && (S.modeSegments[ax] || S.modeSegments[String(ax)])) || [];
    segs.forEach((seg) => {
      if (seg.e <= vr.min || seg.s >= vr.max) return;
      const sx1 = Math.max(padL, toX(seg.s));
      const sx2 = Math.min(padL + plotW, toX(seg.e));
      if (sx2 - sx1 < 0.8) return;
      const bar = _evSvgEl('rect', {
        x: sx1.toFixed(1), y: (y0 + laneH - 9).toFixed(1),
        width: Math.max(1, sx2 - sx1).toFixed(1), height: 6, rx: 1.5,
        fill: _modeColorForText(seg.mode, C),
        style: 'cursor:pointer',
      });
      const modeEv = {
        t: seg.s, endT: seg.e, axis: ax, kind: 'mode',
        signal: seg.signal || '', code: '模式', desc: seg.mode || '',
      };
      const tip = `${axisLabel(ax)} 模式「${seg.mode}」: ${fmt(seg.s, 2)}s ~ ${fmt(seg.e, 2)}s`;
      bar.addEventListener('mouseenter', (me) => {
        _setTlDetailHtml(esc(tip));
        showClusterPopover(ax, [modeEv], me, null, (sx1 + sx2) / 2);
      });
      bar.addEventListener('mouseleave', () => hideEventClusterPop(false));
      bar.addEventListener('click', (me) => {
        me.stopPropagation();
        _setTlDetailHtml(esc(tip));
        hideEventClusterPop(true);
        focusEventRow(modeEv, null);
      });
      svg.appendChild(bar);
    });
  });

  // 时间刻度网格线
  const step = _niceTimeStep(span, 7);
  const firstTick = Math.ceil(vr.min / step) * step;
  for (let tk = firstTick; tk <= vr.max + step * 1e-6; tk += step) {
    const x = toX(tk);
    if (x < padL - 1 || x > padL + plotW + 1) continue;
    svg.appendChild(_evSvgEl('line', {
      x1: x.toFixed(1), y1: padT, x2: x.toFixed(1), y2: padT + lanes.length * laneH,
      stroke: C.grid, 'stroke-width': 0.8,
    }));
    const decimals = step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
    svg.appendChild(_evSvgEl('text', {
      x: x.toFixed(1), y: padT + lanes.length * laneH + 14,
      'text-anchor': 'middle', 'font-size': 10, fill: C.tickText,
    }, tk.toFixed(decimals) + 's'));
  }

  // 把波形窗口高亮插在事件图形下面、网格上面
  svg.appendChild(winRect);

  // 触发时刻参考线
  const trigT = S.overview && S.overview.meta && S.overview.meta.triggerTime;
  if (typeof trigT === 'number' && isFinite(trigT) && trigT >= vr.min && trigT <= vr.max) {
    const tx = toX(trigT);
    svg.appendChild(_evSvgEl('line', {
      x1: tx.toFixed(1), y1: padT, x2: tx.toFixed(1), y2: padT + lanes.length * laneH,
      stroke: C.trig, 'stroke-width': 1.4, 'stroke-dasharray': '4,3',
    }));
  }

  if (!S.sessionId || (!list.length && !(S.modeSegments && Object.keys(S.modeSegments).length))) {
    const msg = !S.sessionId
      ? '打开 .sec / .csv 文件后显示三轴图形时间线'
      : '当前筛选条件下无匹配事件';
    svg.appendChild(_evSvgEl('text', {
      x: (padL + plotW / 2).toFixed(1),
      y: (padT + (lanes.length * laneH) / 2 + 4).toFixed(1),
      'text-anchor': 'middle', 'font-size': 12, fill: C.tickText,
    }, msg));
    S._evTlMeta = { padL, plotW, vr, bounds, toX, winEl: winRect, canvasW: cw };
    syncEventTimelineWindow();
    return;
  }

  // 1) 故障区间柱（先画故障条，确保清晰可见且可点击）
  const pointEventsByLane = new Map();
  lanes.forEach((ax) => pointEventsByLane.set(ax, []));
  list.forEach((e) => {
    const idx = laneIndex.get(e.axis);
    if (idx === undefined || typeof e.t !== 'number' || !isFinite(e.t)) return;
    if (e.kind === 'fault') {
      const eEnd = (typeof e.endT === 'number' && isFinite(e.endT) && e.endT > e.t) ? e.endT : e.t;
      if (eEnd < vr.min || e.t > vr.max) return;
      const y0 = padT + idx * laneH;
      const fx1 = Math.max(padL, toX(e.t));
      const fx2 = Math.min(padL + plotW, toX(eEnd));
      const fw = Math.max(6, fx2 - fx1);
      const fillCol = e.level === 'alarm' ? C.alarm : C.fault;
      const bar = _evSvgEl('rect', {
        class: 'ev-tl-fault',
        x: Math.min(fx1, padL + plotW - fw).toFixed(1),
        y: (y0 + 4).toFixed(1),
        width: fw.toFixed(1),
        height: 11,
        rx: 2.5,
        fill: fillCol,
        opacity: 0.9,
        style: 'cursor:pointer',
      });
      const tip = `${axisLabel(e.axis)} 故障 ${e.code || ''} (${fmt(e.t, 3)}s${eEnd > e.t ? '~' + fmt(eEnd, 3) + 's' : ''}): ${e.desc || ''}`;
      bar.addEventListener('mouseenter', (me) => {
        _setTlDetailHtml(esc(tip));
        showClusterPopover(e.axis, [e], me, trLookup, (fx1 + fx2) / 2);
      });
      bar.addEventListener('mouseleave', () => hideEventClusterPop(false));
      bar.addEventListener('click', (me) => {
        me.stopPropagation();
        _setTlDetailHtml(esc(tip));
        hideEventClusterPop(true);
        focusEventRow(e, trLookup ? trLookup.get(e) : null);
      });
      svg.appendChild(bar);
    } else if (e.t >= vr.min && e.t <= vr.max) {
      pointEventsByLane.get(e.axis).push(e);
    }
  });

  // 2) 点事件按泳道像素密度聚簇绘制
  lanes.forEach((ax, idx) => {
    const yCenter = padT + idx * laneH + (laneH - 6) / 2;
    const clusters = clusterTimelineEvents(pointEventsByLane.get(ax), toX, 8);
    clusters.forEach((cl) => {
      const rep = cl.rep;
      const col = rep.kind === 'mode' ? C.modeDot : rep.kind === 'state' ? C.stateDot : C.ctrlDot;
      if (cl.items.length === 1) {
        const dot = _evSvgEl('circle', {
          class: 'ev-tl-dot',
          cx: cl.x.toFixed(1), cy: yCenter.toFixed(1), r: rep.kind === 'mode' ? 4 : 3.2,
          fill: col, stroke: C.clusterStroke, 'stroke-width': 1,
          style: 'cursor:pointer',
        });
        const tip = `${axisLabel(rep.axis)} [${fmt(rep.t, 3)}s] ${rep.code || ''}: ${rep.desc || ''}`;
        dot.addEventListener('mouseenter', (me) => {
          _setTlDetailHtml(esc(tip));
          showClusterPopover(ax, [rep], me, trLookup, cl.x);
        });
        dot.addEventListener('mouseleave', () => hideEventClusterPop(false));
        dot.addEventListener('click', (me) => {
          me.stopPropagation();
          _setTlDetailHtml(esc(tip));
          hideEventClusterPop(true);
          focusEventRow(rep, trLookup ? trLookup.get(rep) : null);
        });
        svg.appendChild(dot);
      } else {
        const g = _evSvgEl('g', { class: 'ev-tl-cluster', style: 'cursor:pointer' });
        g.appendChild(_evSvgEl('circle', {
          cx: cl.x.toFixed(1), cy: yCenter.toFixed(1), r: 6.5,
          fill: col, stroke: C.clusterStroke, 'stroke-width': 1.2,
        }));
        g.appendChild(_evSvgEl('text', {
          x: cl.x.toFixed(1), y: (yCenter + 3.2).toFixed(1),
          'text-anchor': 'middle', 'font-size': 9, 'font-weight': 700,
          fill: C.clusterText, 'pointer-events': 'none',
        }, cl.items.length > 99 ? '99+' : String(cl.items.length)));
        g.addEventListener('mouseenter', (me) => {
          _renderClusterChips(cl, trLookup);
          showClusterPopover(ax, cl, me, trLookup);
        });
        g.addEventListener('mouseleave', () => hideEventClusterPop(false));
        g.addEventListener('click', (me) => {
          me.stopPropagation();
          _renderClusterChips(cl, trLookup);
          showClusterPopover(ax, cl, me, trLookup);
          focusEventRow(rep, trLookup ? trLookup.get(rep) : null);
        });
        svg.appendChild(g);
      }
    });
  });

  S._evTlMeta = { padL, plotW, vr, bounds, toX, winEl: winRect, canvasW: cw };
  syncEventTimelineWindow();
}

function _zoomEventTimeline(factor, anchorRatio = 0.5) {
  if (!S.sessionId) return;
  const bounds = getEventTimelineBounds();
  const cur = _getEvTlViewRange(bounds);
  const fullSpan = Math.max(bounds.max - bounds.min, 1e-6);
  const curSpan = Math.max(cur.max - cur.min, 1e-6);
  const minSpan = Math.min(0.2, fullSpan);
  const nextSpan = Math.max(minSpan, Math.min(fullSpan, curSpan * factor));
  const anchorT = cur.min + anchorRatio * curSpan;
  let lo = anchorT - anchorRatio * nextSpan;
  let hi = lo + nextSpan;
  if (lo < bounds.min) { lo = bounds.min; hi = Math.min(bounds.max, lo + nextSpan); }
  if (hi > bounds.max) { hi = bounds.max; lo = Math.max(bounds.min, hi - nextSpan); }
  if (nextSpan >= fullSpan - 1e-6) S.evTlRange = null;
  else S.evTlRange = { min: lo, max: hi };
  renderEventTimeline();
}

(function setupEventTimelineUI() {
  try {
    const saved = localStorage.getItem(EV_VIEW_KEY);
    if (saved === 'timeline' || saved === 'split' || saved === 'table') {
      S.evViewMode = saved;
    }
  } catch (e) {}

  const sw = $('evViewSwitch');
  if (sw && sw.addEventListener) {
    sw.addEventListener('click', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('[data-evview]') : null;
      if (!btn || !btn.dataset || !btn.dataset.evview) return;
      setEventViewMode(btn.dataset.evview);
    });
  }
  const btnIn = $('btnEvTlZoomIn');
  const btnOut = $('btnEvTlZoomOut');
  const btnSync = $('btnEvTlSync');
  const btnReset = $('btnEvTlReset');
  if (btnIn) btnIn.addEventListener('click', () => _zoomEventTimeline(0.5, 0.5));
  if (btnOut) btnOut.addEventListener('click', () => _zoomEventTimeline(2.0, 0.5));
  if (btnSync) {
    btnSync.addEventListener('click', () => {
      const xr = (typeof currentXRange === 'function') ? currentXRange() : S.sharedXRange;
      if (!xr || typeof xr.min !== 'number' || typeof xr.max !== 'number' || xr.max <= xr.min) {
        toast('下方暂无有效波形可见窗口', true);
        return;
      }
      S.evTlRange = { min: xr.min, max: xr.max };
      renderEventTimeline();
    });
  }
  if (btnReset) {
    btnReset.addEventListener('click', () => {
      S.evTlRange = null;
      renderEventTimeline();
    });
  }

  const canvas = $('evTlCanvas');
  const pop = $('evTlPop');
  if (pop && pop.addEventListener) {
    pop.addEventListener('mouseenter', () => {
      if (_evTlPopTimer) { clearTimeout(_evTlPopTimer); _evTlPopTimer = null; }
    });
    pop.addEventListener('mouseleave', () => hideEventClusterPop(false));
  }
  if (canvas && canvas.addEventListener) {
    canvas.addEventListener('wheel', (e) => {
      if (!S.sessionId) return;
      hideEventClusterPop(true);
      e.preventDefault();
      const meta = S._evTlMeta;
      let ratio = 0.5;
      if (meta && canvas.getBoundingClientRect) {
        const rect = canvas.getBoundingClientRect();
        const px = e.clientX - rect.left;
        ratio = Math.max(0, Math.min(1, (px - meta.padL) / Math.max(meta.plotW, 1)));
      }
      _zoomEventTimeline(e.deltaY < 0 ? 0.72 : 1.38, ratio);
    }, { passive: false });

    let dragState = null;
    canvas.addEventListener('mousedown', (e) => {
      if (e.button !== 0 || !S.sessionId || !S._evTlMeta) return;
      hideEventClusterPop(true);
      const meta = S._evTlMeta;
      dragState = {
        startX: e.clientX,
        startVr: { ...meta.vr },
        bounds: meta.bounds,
        plotW: Math.max(meta.plotW, 1),
        moved: false,
      };
      canvas.classList.add('dragging');
    });
    document.addEventListener('mousemove', (e) => {
      if (!dragState) return;
      const dx = e.clientX - dragState.startX;
      if (Math.abs(dx) > 3) dragState.moved = true;
      if (!dragState.moved) return;
      const span = dragState.startVr.max - dragState.startVr.min;
      const dt = -(dx / dragState.plotW) * span;
      let lo = dragState.startVr.min + dt;
      let hi = dragState.startVr.max + dt;
      if (lo < dragState.bounds.min) { lo = dragState.bounds.min; hi = lo + span; }
      if (hi > dragState.bounds.max) { hi = dragState.bounds.max; lo = Math.max(dragState.bounds.min, hi - span); }
      S.evTlRange = { min: lo, max: hi };
      renderEventTimeline();
    });
    document.addEventListener('mouseup', () => {
      if (!dragState) return;
      dragState = null;
      canvas.classList.remove('dragging');
    });
  }
  document.addEventListener('click', (ev) => {
    const p = $('evTlPop');
    if (p && !p.hidden && !(p.contains && p.contains(ev.target))) {
      hideEventClusterPop(true);
    }
  });
})();

function renderEvents() {
  const tb = $('evTable').querySelector('tbody');
  tb.replaceChildren();
  const list = filterEventList(S.events, S.evFilterKind, S.evFilterAxis, S.evFilterText, S.evFilterExclude);
  const cntEl = $('evCount');
  if (cntEl) {
    cntEl.textContent = list.length === S.events.length
      ? `${S.events.length} 条`
      : `${list.length} / ${S.events.length} 条`;
  }
  const tabCntEv = $('tabCntEvents');
  if (tabCntEv) {
    tabCntEv.textContent = S.events.length ? String(S.events.length) : '';
    tabCntEv.hidden = !S.events.length;
  }
  const trLookup = new Map();
  if (!list.length) {
    const emptyMsg = !S.sessionId
      ? '尚未加载数据，打开 .sec / .csv 文件后显示全部状态量与控制字变化'
      : (!S.events.length ? '该文件未检测到状态量、控制字或故障跳变事件' : '无匹配事件（请检查筛选条件）');
    tb.innerHTML = `<tr><td colspan="6" style="text-align:center;color:#55606b">${emptyMsg}</td></tr>`;
    renderEventTimeline(list, trLookup);
    return;
  }
  const kindLabelMap = { mode: '模式', state: '状态量', ctrl: '控制字' };
  list.forEach((e) => {
    const tr = document.createElement('tr');
    const isFault = e.kind === 'fault';
    tr.className = isFault ? 'fault' : (kindLabelMap[e.kind] ? e.kind : 'mode');
    const kindTxt = isFault
      ? (e.level === 'trip' ? '故障·停机' : e.level === 'alarm' ? '故障·报警' : '故障')
      : (kindLabelMap[e.kind] || '模式');
    const tStart = typeof e.t === 'number' && isFinite(e.t)
      ? (e.text ? `${fmt(e.t, 3)}s (${e.text})` : `${fmt(e.t, 3)}s`)
      : (e.text || '');
    const tEnd = (isFault && e.endT !== null && e.endT !== undefined)
      ? fmt(e.endT, 3) + 's' : '';
    tr.title = '点击绘出对应曲线并标记发生时刻' + (e.signal ? `（关联信号: ${e.signal}）` : '');
    tr.innerHTML = `
      <td>${esc(tStart)}</td>
      <td>${esc(tEnd)}</td>
      <td class="axis-cell a${e.axis}">${axisLabel(e.axis)}</td>
      <td>${kindTxt}</td>
      <td>${esc(e.code || '')}</td>
      <td>${formatEventDesc(e)}</td>`;
    tr.addEventListener('click', () => {
      focusEventRow(e, tr);
      if (typeof e.t === 'number' && isFinite(e.t)) {
        _setTlDetailHtml(esc(`${axisLabel(e.axis)} [${fmt(e.t, 3)}s] ${e.code || ''}: ${e.desc || ''}`));
      }
    });
    trLookup.set(e, tr);
    tb.appendChild(tr);
  });
  renderEventTimeline(list, trLookup);
}

function _formatAxisRangeSummary(vals) {
  let lo = Infinity;
  let hi = -Infinity;
  vals.forEach((v) => {
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  });
  return lo === hi ? String(lo) : `${lo}~${hi}`;
}

/**
 * 纯函数：把三轴一致性检验中相同检查项的多条相似不一致记录聚合成组，
 * 避免数十条同类抖动记录刷屏。
 */
function groupCompareChecks(checks) {
  const groups = [];
  const byCode = new Map();
  (checks || []).forEach((c) => {
    const code = (c && c.code) || '未知项';
    let g = byCode.get(code);
    if (!g) {
      g = { code, items: [] };
      byCode.set(code, g);
      groups.push(g);
    }
    g.items.push(c);
  });

  return groups.map((g) => {
    const items = g.items;
    const rep = items[0];
    let firstT = Infinity;
    let lastEndT = -Infinity;
    let totalDuration = 0;
    const distinctDescs = [];
    const descSet = new Set();
    const ax1 = [];
    const ax2 = [];
    const ax3 = [];
    let allAxesParsed = true;

    items.forEach((c) => {
      const hasT = typeof c.t === 'number' && isFinite(c.t);
      const hasEnd = typeof c.endT === 'number' && isFinite(c.endT);
      if (hasT && c.t < firstT) firstT = c.t;
      const endVal = hasEnd ? c.endT : (hasT ? c.t : -Infinity);
      if (isFinite(endVal) && endVal > lastEndT) lastEndT = endVal;
      if (hasT && hasEnd && c.endT > c.t) totalDuration += (c.endT - c.t);

      const d = (c.desc || '').trim();
      if (d && !descSet.has(d)) {
        descSet.add(d);
        distinctDescs.push(d);
      }
      const m = /轴1=(-?\d+(?:\.\d+)?)\s*,\s*轴2=(-?\d+(?:\.\d+)?)\s*,\s*轴3=(-?\d+(?:\.\d+)?)/.exec(d);
      if (m) {
        ax1.push(Number(m[1]));
        ax2.push(Number(m[2]));
        ax3.push(Number(m[3]));
      } else {
        allAxesParsed = false;
      }
    });

    let summaryDesc = '';
    if (items.length === 1) {
      summaryDesc = rep.desc || '';
    } else if (distinctDescs.length === 1) {
      summaryDesc = `${distinctDescs[0]}（共 ${items.length} 段，累计 ${fmt(totalDuration, 2)}s）`;
    } else if (allAxesParsed && ax1.length === items.length) {
      summaryDesc = `三轴不一致（共 ${items.length} 段，累计 ${fmt(totalDuration, 2)}s）：`
        + `轴1=${_formatAxisRangeSummary(ax1)}, 轴2=${_formatAxisRangeSummary(ax2)}, 轴3=${_formatAxisRangeSummary(ax3)}`;
    } else {
      const headDesc = distinctDescs[0] || '三轴不一致';
      summaryDesc = `${headDesc} 等 ${distinctDescs.length || items.length} 类偏差（共 ${items.length} 段，累计 ${fmt(totalDuration, 2)}s）`;
    }

    return {
      code: g.code,
      items,
      count: items.length,
      firstT: isFinite(firstT) ? firstT : null,
      lastEndT: isFinite(lastEndT) ? lastEndT : null,
      totalDuration,
      summaryDesc,
      signals: rep.signals || null,
      rep,
    };
  });
}

function renderCompare() {
  const btn = $('tabBtnCompare');
  const checks = S.checks || [];
  const summary = S.checkSummary || [];
  if (btn) {
    const cntHtml = checks.length ? `<span class="tab-cnt" id="tabCntCompare">${checks.length}</span>` : '<span class="tab-cnt" id="tabCntCompare" hidden></span>';
    if (checks.length) {
      btn.innerHTML = `<span class="tab-alert" title="检测到 ${checks.length} 条三轴不一致记录">!</span>三轴一致性${cntHtml}`;
    } else {
      btn.innerHTML = `三轴一致性${cntHtml}`;
    }
  }
  const badgeEl = $('compareOverallBadge');
  const textEl = $('compareOverallText');
  if (badgeEl && textEl) {
    if (!S.sessionId) {
      badgeEl.textContent = '—';
      badgeEl.className = 'comm-badge';
      textEl.textContent = '尚未加载数据，打开 .sec / .csv 文件后自动检查三轴变桨版本号、机型代号一致性';
    } else if (!checks.length) {
      badgeEl.textContent = '一致';
      badgeEl.className = 'comm-badge good';
      const okParts = summary.map((it) => `${it.code}=${it.valueText || '一致'}`);
      textEl.textContent = okParts.length
        ? `三轴全程一致：${okParts.join('，')}。`
        : '三轴变桨版本号、机型代号全程一致，未检测到不一致。';
    } else {
      const parts = summary.length
        ? summary.map((it) => it.consistent
          ? `${it.code}全程一致 (${it.valueText || '一致'})`
          : `${it.code}不一致 ${it.incCount} 处`)
        : [
          (() => {
            const verCnt = checks.filter((c) => c.code === '变桨版本号').length;
            const typeCnt = checks.filter((c) => c.code === '机型代号').length;
            return `${verCnt ? `变桨版本号不一致 ${verCnt} 处` : '变桨版本号全程一致'}，${typeCnt ? `机型代号不一致 ${typeCnt} 处` : '机型代号全程一致'}`;
          })(),
        ];
      badgeEl.textContent = '不一致';
      badgeEl.className = 'comm-badge warn';
      textEl.textContent = `检测到三轴不一致共 ${checks.length} 处：${parts.join('，')}。`;
    }
  }
  const tb = $('compareTable') && $('compareTable').querySelector('tbody');
  if (!tb) return;
  if (typeof tb.replaceChildren === 'function') tb.replaceChildren();
  else tb.innerHTML = '';
  const okItems = summary.filter((it) => it.consistent);
  if (!checks.length && !okItems.length) {
    const msg = !S.sessionId
      ? '尚未加载数据，打开 .sec / .csv 文件后自动检查三轴变桨版本号、机型代号一致性'
      : '三轴变桨版本号、机型代号全程一致，未检测到不一致';
    tb.innerHTML = `<tr><td colspan="4" style="text-align:center;color:#55606b">${msg}</td></tr>`;
    return;
  }
  okItems.forEach((it) => {
    const tr = document.createElement('tr');
    tr.className = 'cmp-ok-row';
    tr.title = '点击绘出三轴对比曲线';
    tr.innerHTML = `
      <td>全程</td>
      <td>—</td>
      <td>${esc(it.code || '')}</td>
      <td>${esc(it.detail || '三轴全程一致')}</td>`;
    tr.addEventListener('click', () => {
      if (it.signals && it.signals.length) {
        focusEventRow({
          axis: -1, code: it.code, signals: it.signals,
          t: undefined, desc: it.detail,
        }, tr);
      }
    });
    tb.appendChild(tr);
  });

  if (!(S._cmpExpanded instanceof Set)) S._cmpExpanded = new Set();
  const groups = groupCompareChecks(checks);
  groups.forEach((g) => {
    if (g.count <= 1) {
      const c = g.rep;
      const tr = document.createElement('tr');
      tr.className = 'cmp-row';
      const tStart = typeof c.t === 'number' && isFinite(c.t)
        ? (c.text ? `${fmt(c.t, 3)}s (${c.text})` : `${fmt(c.t, 3)}s`)
        : (c.text || '');
      const tEnd = (c.endT !== null && c.endT !== undefined) ? fmt(c.endT, 3) + 's' : '';
      tr.title = '点击绘出三轴对比曲线并标记不一致发生时刻';
      tr.innerHTML = `
        <td>${esc(tStart)}</td>
        <td>${esc(tEnd)}</td>
        <td>${esc(c.code || '')}</td>
        <td>${esc(c.desc || '')}</td>`;
      tr.addEventListener('click', () => focusEventRow(c, tr));
      tb.appendChild(tr);
      return;
    }

    const isExpanded = S._cmpExpanded.has(g.code);
    const grpTr = document.createElement('tr');
    grpTr.className = 'cmp-group-row';
    const tFirst = g.firstT !== null ? `${fmt(g.firstT, 3)}s` : '';
    const tLast = g.lastEndT !== null ? `${fmt(g.lastEndT, 3)}s` : '';
    grpTr.title = '点击绘出三轴对比曲线，或点「展开明细」查看各时间段';
    grpTr.innerHTML = `
      <td>${esc(tFirst)}</td>
      <td>${esc(tLast)}</td>
      <td><span class="cmp-agg-bar">${esc(g.code)} <span class="cmp-count-badge">${g.count}段</span></span></td>
      <td><span class="cmp-agg-bar"><span>${esc(g.summaryDesc)}</span><button type="button" class="cmp-exp-btn">${isExpanded ? '▾ 收起明细' : `▸ 展开 (${g.count})`}</button></span></td>`;

    const subRows = [];
    const expBtn = grpTr.querySelector('.cmp-exp-btn');
    if (expBtn && expBtn.addEventListener) {
      expBtn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        const openNow = !S._cmpExpanded.has(g.code);
        if (openNow) S._cmpExpanded.add(g.code);
        else S._cmpExpanded.delete(g.code);
        expBtn.textContent = openNow ? '▾ 收起明细' : `▸ 展开 (${g.count})`;
        subRows.forEach((r) => { r.hidden = !openNow; });
      });
    }
    grpTr.addEventListener('click', () => {
      focusEventRow({
        axis: -1,
        code: g.code,
        signal: g.rep.signal,
        signals: g.signals || g.rep.signals,
        t: g.rep.t,
        endT: g.rep.endT,
        desc: g.summaryDesc,
      }, grpTr);
    });
    tb.appendChild(grpTr);

    g.items.forEach((c, idx) => {
      const subTr = document.createElement('tr');
      subTr.className = 'cmp-sub-row';
      subTr.hidden = !isExpanded;
      const tStart = typeof c.t === 'number' && isFinite(c.t)
        ? (c.text ? `${fmt(c.t, 3)}s (${c.text})` : `${fmt(c.t, 3)}s`)
        : (c.text || '');
      const tEnd = (c.endT !== null && c.endT !== undefined) ? fmt(c.endT, 3) + 's' : '';
      subTr.title = '点击绘出三轴对比曲线并定位到该时间段';
      subTr.innerHTML = `
        <td>${esc(tStart)}</td>
        <td>${esc(tEnd)}</td>
        <td>#${idx + 1} ${esc(c.code || '')}</td>
        <td>${esc(c.desc || '')}</td>`;
      subTr.addEventListener('click', () => focusEventRow(c, subTr));
      subRows.push(subTr);
      tb.appendChild(subTr);
    });
  });
}

function renderCommQuality() {
  const cq = S.commQuality;
  const btn = $('tabBtnComm');
  if (btn) {
    const over100 = cq && (cq.axes || []).some((a) => a.maxGap !== null && a.maxGap !== undefined && a.maxGap > 0.10);
    if (cq && (cq.hasAlert || over100)) {
      btn.innerHTML = '<span class="tab-alert" title="检测到20ms段中断(&gt;100ms)或通讯异常">!</span>三轴通讯质量';
    } else {
      btn.textContent = '三轴通讯质量';
    }
  }
  const badgeEl = $('commOverallBadge');
  const textEl = $('commOverallText');
  const axTb = $('commAxesTable') && $('commAxesTable').querySelector('tbody');
  const incTable = $('commIncTable');
  const incTb = incTable && incTable.querySelector('tbody');
  if (!axTb || !incTb) return;

  if (typeof axTb.replaceChildren === 'function') axTb.replaceChildren();
  else axTb.innerHTML = '';
  if (typeof incTb.replaceChildren === 'function') incTb.replaceChildren();
  else incTb.innerHTML = '';
  S._commDetailAxis = null;
  if (incTable) incTable.hidden = true;

  if (!cq || !S.sessionId) {
    if (badgeEl) { badgeEl.textContent = '—'; badgeEl.className = 'comm-badge'; }
    if (textEl) textEl.textContent = '尚未加载数据，打开 .sec / .csv 文件后自动分析三轴心跳与通讯质量';
    return;
  }

  const gradeCls = (g) => (g === '优秀' || g === '良好') ? 'good' : (g === '一般' ? 'warn' : (g === '较差' ? 'bad' : ''));
  if (badgeEl) {
    badgeEl.textContent = cq.overallGrade || '—';
    badgeEl.className = 'comm-badge ' + gradeCls(cq.overallGrade);
  }
  if (textEl) textEl.textContent = cq.overallText || '';

  const incs = cq.incidents || [];
  const incRowsByAxis = new Map();
  incs.forEach((it) => {
    const tr = document.createElement('tr');
    tr.className = it.severity === 'bad' ? 'comm-bad' : 'comm-warn';
    const tStart = typeof it.t === 'number' && isFinite(it.t)
      ? (it.text ? `${fmt(it.t, 3)}s (${it.text})` : `${fmt(it.t, 3)}s`)
      : (it.text || '');
    const tEnd = (it.endT !== null && it.endT !== undefined) ? fmt(it.endT, 3) + 's' : '';
    tr.title = '点击绘出对应轴心跳波形并标出中断时刻';
    tr.innerHTML = `
      <td>${esc(tStart)}</td>
      <td>${esc(tEnd)}</td>
      <td class="axis-cell a${it.axis}">轴${it.axis}</td>
      <td>${esc(it.kindLabel || '')}</td>
      <td>${(it.duration ?? 0).toFixed(2)}s</td>
      <td>${esc(it.desc || '')}</td>`;
    tr.addEventListener('click', () => focusEventRow(it, tr));
    tr.hidden = true;
    incTb.appendChild(tr);
    if (!incRowsByAxis.has(it.axis)) incRowsByAxis.set(it.axis, []);
    incRowsByAxis.get(it.axis).push(tr);
  });

  const detailBtns = [];
  (cq.axes || []).forEach((a) => {
    const tr = document.createElement('tr');
    const cls = gradeCls(a.grade);
    const pctTxt = (a.onlinePct !== null && a.onlinePct !== undefined) ? a.onlinePct.toFixed(2) + '%' : '—';
    const medTxt = (a.medianPeriod !== null && a.medianPeriod !== undefined) ? a.medianPeriod.toFixed(3) + 's' : '—';
    const maxTxt = (a.maxGap !== null && a.maxGap !== undefined) ? a.maxGap.toFixed(3) + 's' : '—';
    const axIncList = incRowsByAxis.get(a.axis) || [];
    const hasDrop = axIncList.length > 0 || (a.dropCount ?? 0) > 0 || (a.canDropCount ?? 0) > 0;
    tr.innerHTML = `
      <td class="axis-cell a${a.axis}">轴${a.axis}</td>
      <td><span class="comm-badge ${cls}">${esc(a.grade || '—')}</span></td>
      <td>${pctTxt}</td>
      <td>${a.flips ?? 0}</td>
      <td>${esc(a.ctrlStatus || '—')}</td>
      <td>${medTxt}</td>
      <td>${maxTxt}</td>
      <td>${a.dropCount ?? 0}</td>
      <td>${(a.dropDuration ?? 0).toFixed(2)}s</td>
      <td>${a.canDropCount ? `${a.canDropCount}次 (${(a.canDropDuration ?? 0).toFixed(2)}s)` : '正常'}</td>
      <td><span class="comm-acts"><button type="button" class="btn tiny comm-btn-plot">看心跳</button>${hasDrop ? `<button type="button" class="btn tiny comm-btn-detail" title="查看轴${a.axis}中断/异常详细列表 (${axIncList.length}条)">显示详细</button>` : ''}</span></td>`;
    const btnPlot = tr.querySelector('.comm-btn-plot');
    if (btnPlot && btnPlot.addEventListener) {
      btnPlot.addEventListener('click', (ev) => {
        ev.stopPropagation();
        if (a.signals && a.signals.length) {
          focusEventRow({
            axis: a.axis, code: 'Heartbeat', signals: a.signals,
            t: undefined, desc: `轴${a.axis}心跳波形`,
          }, null);
        }
      });
    }
    if (hasDrop) {
      const btnDetail = tr.querySelector('.comm-btn-detail');
      if (btnDetail && btnDetail.addEventListener) {
        detailBtns.push({ axis: a.axis, btn: btnDetail });
        btnDetail.addEventListener('click', (ev) => {
          ev.stopPropagation();
          const sameOpen = incTable && !incTable.hidden && S._commDetailAxis === a.axis;
          if (sameOpen) {
            S._commDetailAxis = null;
            if (incTable) incTable.hidden = true;
            btnDetail.textContent = '显示详细';
            return;
          }
          S._commDetailAxis = a.axis;
          incRowsByAxis.forEach((rows, axKey) => {
            rows.forEach((r) => { r.hidden = (axKey !== a.axis); });
          });
          if (incTable) incTable.hidden = false;
          detailBtns.forEach((it) => {
            it.btn.textContent = (it.axis === a.axis) ? '收起详细' : '显示详细';
          });
        });
      }
    }
    axTb.appendChild(tr);
  });
}

// ============================================================
// 文件信息
// ============================================================
function renderInfo(ov) {
  const body = $('fileInfoBody');
  if (!body) return;
  if (!ov) { body.replaceChildren(); return; }
  const m = ov.meta || {};
  const ver = ($('appVersion') && $('appVersion').textContent) || 'v2.5.0';
  const durS = typeof m.duration === 'number' ? fmt(m.duration, 3) + ' s' : '—';
  const durMin = typeof m.duration === 'number' ? ` (${(m.duration / 60).toFixed(1)} min)` : '';
  const trigT = (typeof m.triggerTime === 'number' && isFinite(m.triggerTime))
    ? `${fmt(m.triggerTime, 3)} s` : '—';
  const phCnt = Array.isArray(m.placeholderRows) ? m.placeholderRows.length : 0;
  const cq = S.commQuality;
  const cov = ov.pfuCoverage || {};
  const covHtml = [1, 2, 3].map((ax) => {
    const c = cov[String(ax)] || cov[ax] || {};
    const tag = (ok) => ok ? '<span style="color:#3fb950">●</span>' : '<span style="color:#6e7681">○</span>';
    return `<span class="info-cov-item"><b class="axis-cell a${ax}">轴${ax}</b> `
      + `L段${tag(c.hasL)} H段${tag(c.hasH)} Num帧${tag(c.hasNum)}</span>`;
  }).join('');

  body.innerHTML = `
    <div class="info-sec">
      <div class="info-sec-title"><span>基本信息</span><span>软件 ${esc(ver)} · 配置 ${esc(ov.mappingConfig || 'X3')}</span></div>
      <div class="info-grid">
        <div class="info-kv"><span class="info-k">文件名</span><span class="info-v wrap" title="${esc(ov.fileName)}">${esc(ov.fileName)}</span></div>
        <div class="info-kv"><span class="info-k">数据来源</span><span class="info-v">${m.source === 'csv' ? '解密宽表 CSV' : 'Buffer 快照 (.sec)'}</span></div>
        <div class="info-kv"><span class="info-k">记录时长</span><span class="info-v">${esc(durS + durMin)}</span></div>
        <div class="info-kv"><span class="info-k">采样行数</span><span class="info-v">${m.nRows ?? '—'} 行${phCnt ? `（含 ${phCnt} 占位行）` : ''}</span></div>
        <div class="info-kv"><span class="info-k">通道 / 行宽</span><span class="info-v">${m.nChannels ?? '—'} 通道 · ${m.source === 'csv' ? '文本宽表' : `${m.rowBytes ?? '—'} bytes`}</span></div>
        <div class="info-kv"><span class="info-k">触发信息</span><span class="info-v wrap">${esc(m.trigger || '—')}</span></div>
        <div class="info-kv"><span class="info-k">触发点 / 时刻</span><span class="info-v">第 ${m.errorPoint ?? '—'} 行 · ${esc(trigT)}</span></div>
      </div>
      ${m.header ? `<div class="info-kv" style="margin-top:6px;"><span class="info-k">文件头</span><span class="info-v wrap">${esc(m.header)}</span></div>` : ''}
    </div>

    <div class="info-sec">
      <div class="info-sec-title"><span>解码与诊断概览</span></div>
      <div class="info-grid">
        <div class="info-kv"><span class="info-k">变桨信号总数</span><span class="info-v">${ov.pitchSignalCount ?? '—'} 项</span></div>
        <div class="info-kv"><span class="info-k">三轴信号分布</span><span class="info-v">轴1 ${ov.signalCounts?.['1'] ?? 0} / 轴2 ${ov.signalCounts?.['2'] ?? 0} / 轴3 ${ov.signalCounts?.['3'] ?? 0}</span></div>
        <div class="info-kv"><span class="info-k">事件时间线</span><span class="info-v">${ov.eventCount ?? 0} 条</span></div>
        <div class="info-kv"><span class="info-k">三轴一致性</span><span class="info-v">${(S.checks || []).length ? `${S.checks.length} 处不一致` : '全程一致'}</span></div>
        <div class="info-kv"><span class="info-k">三轴通讯质量</span><span class="info-v">${cq ? `${esc(cq.overallGrade || '—')}` : '—'}</span></div>
      </div>
    </div>

    <div class="info-sec">
      <div class="info-sec-title"><span>2.5代驱动器故障字帧覆盖（● 有数据 / ○ 无数据）</span></div>
      <div class="info-cov-row">${covHtml}</div>
    </div>

    <div class="info-sec">
      <div class="info-sec-title"><span>解码规则摘要</span></div>
      <div class="info-rules">
        <div>① 主控已解析物理量 → 直接取值</div>
        <div>② 状态字/控制字 → 按协议 bit 位拆位</div>
        <div>③ 故障字 _L/_H → 32位(L/H/Num帧)循环解码</div>
        <div>④ 给定值未换算 → ÷100 还原物理单位</div>
      </div>
    </div>`;
}

function openFileInfoModal(fileId) {
  if (fileId && fileId !== S.activeFileId && typeof switchToFile === 'function') {
    switchToFile(fileId);
  }
  const modal = $('fileInfoModal');
  if (!modal || !S.sessionId) return;
  if (typeof modal.showModal === 'function') {
    if (!modal.open) modal.showModal();
  } else {
    modal.hidden = false;
  }
}

(function setupFileInfoModal() {
  const modal = $('fileInfoModal');
  const btnOpen = $('btnCurrentFileInfo');
  const btnClose = $('btnCloseFileInfo');
  if (!modal) return;
  const close = () => {
    if (typeof modal.close === 'function') {
      if (modal.open) modal.close();
    } else {
      modal.hidden = true;
    }
  };
  if (btnOpen) btnOpen.addEventListener('click', (ev) => {
    ev.stopPropagation();
    if (typeof closeAllPopovers === 'function') closeAllPopovers();
    openFileInfoModal();
  });
  if (btnClose) btnClose.addEventListener('click', close);
  // closedby="any" 渐进增强兜底（兼容未支持 closedBy 的浏览器）
  if (typeof HTMLDialogElement !== 'undefined' && !('closedBy' in HTMLDialogElement.prototype)) {
    const outside = (e) => {
      const r = modal.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    modal.addEventListener('pointerdown', (e) => { pressedOutside = outside(e); });
    modal.addEventListener('pointerup', (e) => { if (pressedOutside && outside(e)) close(); });
  }
})();

