'use strict';

/* ============================================================
   高频文件 (HF .parquet) 获取界面 (hf.js)
   - 工号已固化在后端默认配置（12601305），打开即自动加载风场
   - 原生 <select> + 独立筛选框，选择风场/机组永不锁死，随时可自由切换
   - 选定风场自动联动/查询该风场机组，并展示近期有数据日期快选
   - 合并「链路 + 粒度」为单一选择（默认新链路整小时推荐）
   - 支持可用小时翻周浏览、单日全选、勾选批量下载、文件名导入、本地缓存下载
   ============================================================ */
(function setupHFModal() {
  const modal = $('hfModal');
  const btnOpen = $('btnOnlineHF');
  const btnFullscreen = $('btnHfFullscreen');
  const btnLoadFarms = $('btnHfLoadFarms');
  const farmStatEl = $('hfFarmStat');
  const tabsEl = $('hfTabs');
  const paneManual = $('hfPaneManual');
  const paneFilename = $('hfPaneFilename');
  const paneCache = $('hfPaneCache');
  const inpFarmFilter = $('hfFarmFilter');
  const selFarm = $('hfFarmSelect');
  const inpFarm = $('hfFarmInput');
  const selWt = $('hfWtSelect');
  const inpWt = $('hfWtInput');
  const wtMetaEl = $('hfWtMeta');
  const inpDay = $('hfDay');
  const selHour = $('hfHour');
  const selGran = $('hfGranularity');
  const btnComp = $('btnHfCompleteness');
  const compBox = $('hfCompBox');
  const compTitle = $('hfCompTitle');
  const compGrid = $('hfCompGrid');
  const btnCompPrev = $('btnHfCompPrev');
  const btnCompNext = $('btnHfCompNext');
  const btnCompClose = $('btnHfCompClose');
  const btnQueryHours = $('btnHfQueryHours');
  const btnFetchManual = $('btnHfFetchManual');
  const hoursBox = $('hfHoursBox');
  const hoursTitle = $('hfHoursTitle');
  const hoursList = $('hfHoursList');
  const btnPrevWeek = $('btnHfPrevWeek');
  const btnNextWeek = $('btnHfNextWeek');
  const btnHoursClear = $('btnHfHoursClear');
  const btnFetchBatch = $('btnHfFetchBatch');
  const batchCntEl = $('hfBatchCnt');
  const inpFilename = $('hfFilenameInput');
  const parsePreview = $('hfParsePreview');
  const nameLegacyWrap = $('hfNameLegacyWrap');
  const chkNameLegacy = $('chkHfNameLegacy');
  const btnFetchName = $('btnHfFetchName');
  const cacheStatsEl = $('hfCacheStats');
  const btnCleanExpired = $('btnHfCleanExpired');
  const btnClearCache = $('btnHfClearCache');
  const btnRefreshCache = $('btnHfRefreshCache');
  const cacheTable = $('hfCacheTable');
  const cacheCntEl = $('hfCacheCnt');
  const statusEl = $('hfStatusBar');
  const resultsEl = $('hfResults');
  const emptyGuideEl = $('hfEmptyGuide');
  if (!modal || !btnOpen) return;

  const MANUAL_OPT = '__manual__';
  const farmsMap = new Map(); // farmId -> {farmId, label, turbines:[], latestDay:'', days:[], _compLoaded:bool}
  const selectedHours = new Set(); // "YYYY-MM-DD|HH"
  let farmsOrder = [];
  let isFullscreen = false;
  let busy = false;
  let loadingFarms = false;
  let wtQuerySeq = 0;
  let activeFarmId = '';
  let farmManualMode = false;
  let wtManualMode = false;

  function fmtDate(dt) {
    return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
  }

  function fmtBytes(n) {
    const b = Number(n) || 0;
    if (b >= 1073741824) return (b / 1073741824).toFixed(2) + ' GB';
    if (b >= 1048576) return (b / 1048576).toFixed(2) + ' MB';
    if (b >= 1024) return (b / 1024).toFixed(1) + ' KB';
    return b + ' B';
  }

  function setStatus(msg, cls) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.className = 'ol-status hf-status' + (cls ? ' ' + cls : '');
  }

  // 初始化小时下拉 00~23；默认日期为昨天
  if (selHour) {
    const opts = [];
    for (let h = 0; h < 24; h++) {
      const hs = String(h).padStart(2, '0');
      opts.push(new Option(`${hs}:00`, hs));
    }
    selHour.replaceChildren(...opts);
    selHour.value = '12';
  }
  if (inpDay && !inpDay.value) {
    inpDay.value = fmtDate(new Date(Date.now() - 86400 * 1000));
  }

  function parseGranularity() {
    const v = selGran ? selGran.value : 'new';
    if (v === 'legacy_hour') return { mode: 'legacy', rangeIdx: null };
    if (v && v.startsWith('legacy_')) {
      const idx = parseInt(v.slice(7), 10);
      return { mode: 'legacy', rangeIdx: Number.isNaN(idx) ? null : idx };
    }
    return { mode: 'new', rangeIdx: null };
  }

  function activateTab(tabName) {
    if (tabsEl) {
      tabsEl.querySelectorAll('[data-hftab]').forEach((b) => {
        b.classList.toggle('active', b.dataset.hftab === tabName);
      });
    }
    if (paneManual) paneManual.classList.toggle('active', tabName === 'manual');
    if (paneFilename) paneFilename.classList.toggle('active', tabName === 'filename');
    if (paneCache) paneCache.classList.toggle('active', tabName === 'cache');
    if (tabName === 'cache') refreshCache(true);
  }
  if (tabsEl) {
    tabsEl.addEventListener('click', (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest('[data-hftab]') : null;
      if (btn) activateTab(btn.dataset.hftab);
    });
  }

  if (btnFullscreen) {
    btnFullscreen.addEventListener('click', () => {
      isFullscreen = !isFullscreen;
      modal.classList.toggle('is-fullscreen', isFullscreen);
      btnFullscreen.setAttribute('aria-pressed', String(isFullscreen));
      btnFullscreen.textContent = isFullscreen ? '🗗 还原' : '⛶ 全屏';
    });
  }

  function extractFarmId(text) {
    return String(text || '').trim().split('_', 1)[0].trim().toUpperCase();
  }

  function getSelectedFarmId() {
    if (farmManualMode) return extractFarmId(inpFarm ? inpFarm.value : '');
    return extractFarmId(selFarm ? selFarm.value : '');
  }

  function getSelectedWtId() {
    if (wtManualMode) return (inpWt && inpWt.value || '').trim();
    return (selWt && selWt.value || '').trim();
  }

  function syncEmptyGuide() {
    if (!emptyGuideEl) return;
    const anyShown = (compBox && !compBox.hidden)
      || (hoursBox && !hoursBox.hidden)
      || (resultsEl && !resultsEl.hidden);
    emptyGuideEl.hidden = !!anyShown;
  }

  function clearHoursBox() {
    selectedHours.clear();
    if (hoursBox) hoursBox.hidden = true;
    if (hoursList) hoursList.innerHTML = '';
    updateBatchBtn();
    syncEmptyGuide();
  }

  function clearCompBox() {
    if (compBox) compBox.hidden = true;
    if (compGrid) compGrid.innerHTML = '';
    syncEmptyGuide();
  }

  function enumerateDays(startStr, endStr) {
    const out = [];
    const d0 = new Date(startStr + 'T00:00:00');
    const d1 = new Date(endStr + 'T00:00:00');
    if (isNaN(d0.getTime()) || isNaN(d1.getTime()) || d0 > d1) return out;
    const cur = new Date(d0.getTime());
    let guard = 0;
    while (cur <= d1 && guard < 185) {
      out.push(fmtDate(cur));
      cur.setDate(cur.getDate() + 1);
      guard++;
    }
    return out;
  }

  function renderCompletenessHeatmap(resp) {
    if (!compBox || !compGrid) return;
    const fid = resp.farmId || getSelectedFarmId();
    const startDate = resp.startDate || '';
    const endDate = resp.endDate || '';
    const allDays = enumerateDays(startDate, endDate);
    const byTurbine = resp.byTurbine || {};
    const counts = resp.counts || {};
    const availDaysSet = new Set(Array.isArray(resp.days) ? resp.days : []);
    const wtList = Array.isArray(resp.turbines) ? resp.turbines : [];
    const curWt = getSelectedWtId();
    const curDay = inpDay ? inpDay.value : '';

    compBox.hidden = false;
    syncEmptyGuide();
    if (compTitle) {
      const nWts = wtList.length;
      const nDays = availDaysSet.size;
      compTitle.textContent = `📊 ${fid} 数据完整度（${startDate} ~ ${endDate} · ${nWts} 台有数据 / ${nDays} 天 · 点击绿格查小时）`;
    }

    if (!allDays.length || (!wtList.length && !availDaysSet.size)) {
      compGrid.innerHTML = '<div class="hf-hint" style="padding:8px 2px">该 30 天区间内未查到高频数据，可点右上「◀ 前30天 / 后30天 ▶」切换时间段</div>';
      return;
    }

    // 构造行：优先按机组逐行展示；若接口未细分到机组则展示一行「全风场」
    const rowsData = wtList.length
      ? wtList.map((w) => ({
          wt: w,
          label: `H${w.length === 3 && w.startsWith('0') ? w.slice(1) : w} (${w})`,
          daySet: new Set(Array.isArray(byTurbine[w]) ? byTurbine[w] : []),
          cntMap: counts[w] || {},
        }))
      : [{ wt: '', label: '全风场', daySet: availDaysSet, cntMap: {} }];

    const table = document.createElement('table');
    table.className = 'hf-comp-table';

    // 表头：日期列（每隔 4 天显示 MM-DD，其余显示日号，悬停看完整日期）
    const thead = document.createElement('thead');
    const hr = document.createElement('tr');
    const th0 = document.createElement('th');
    th0.className = 'hf-comp-th-wt';
    th0.textContent = '机组\\日期';
    hr.appendChild(th0);
    allDays.forEach((ds, idx) => {
      const th = document.createElement('th');
      th.className = 'hf-comp-th-day ol-mono';
      th.textContent = (idx === 0 || idx === allDays.length - 1 || ds.endsWith('-01') || idx % 5 === 0)
        ? ds.slice(5)
        : ds.slice(8);
      th.title = `${ds}（点击设为上方日期）`;
      th.addEventListener('click', () => {
        if (inpDay) inpDay.value = ds;
        setStatus(`已将日期设为 ${ds}`);
      });
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead);

    // 表体：机组 × 日期热力矩阵
    const tbody = document.createElement('tbody');
    rowsData.forEach((r) => {
      const tr = document.createElement('tr');
      const tdLbl = document.createElement('td');
      tdLbl.className = 'hf-comp-wt-lbl ol-mono' + (r.wt && r.wt === curWt ? ' is-cur' : '');
      tdLbl.textContent = r.label;
      tdLbl.title = r.wt ? `点击切换至机组 ${r.wt}` : '全风场汇总';
      if (r.wt) {
        tdLbl.addEventListener('click', () => {
          wtManualMode = false;
          if (inpWt) inpWt.hidden = true;
          if (selWt) selWt.value = r.wt;
          setStatus(`已选择机组 ${r.wt}`);
        });
      }
      tr.appendChild(tdLbl);

      allDays.forEach((ds) => {
        const td = document.createElement('td');
        const has = r.daySet.has(ds);
        const btn = document.createElement('button');
        btn.type = 'button';
        const isCur = (!r.wt || r.wt === curWt) && ds === curDay;
        btn.className = 'hf-comp-cell ' + (has ? 'is-on' : 'is-off') + (isCur ? ' is-cur' : '');
        const cVal = r.cntMap[ds];
        if (has) {
          // 若有小时数/完整度数值，按深浅映射透明度（0.45 ~ 1.0）
          if (typeof cVal === 'number' && cVal > 0) {
            const ratio = cVal <= 1 ? cVal : Math.min(1, cVal / 24);
            btn.style.opacity = String((0.42 + 0.58 * ratio).toFixed(2));
          }
          const extra = (typeof cVal === 'number' && cVal > 0)
            ? (cVal <= 1 ? ` · 完整度 ${(cVal * 100).toFixed(0)}%` : ` · ${cVal} 小时`)
            : '';
          btn.title = `${r.wt ? '机组 ' + r.wt + ' · ' : ''}${ds} · ✅ 有高频数据${extra}（点击查看可用小时）`;
          btn.addEventListener('click', () => {
            if (r.wt) {
              wtManualMode = false;
              if (inpWt) inpWt.hidden = true;
              if (selWt && Array.from(selWt.options).some((o) => o.value === r.wt)) {
                selWt.value = r.wt;
              }
            }
            if (inpDay) inpDay.value = ds;
            queryAvailableHours();
          });
        } else {
          btn.disabled = true;
          btn.title = `${r.wt ? '机组 ' + r.wt + ' · ' : ''}${ds} · 无数据`;
        }
        td.appendChild(btn);
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    compGrid.replaceChildren(table);
  }

  async function queryCompletenessVisual(endDayOverride) {
    const fid = getSelectedFarmId();
    if (!fid) {
      setStatus('请先选择风场', 'err');
      return;
    }
    if (busy) return;
    const today = new Date();
    const baseStr = endDayOverride || (inpDay && inpDay.value) || fmtDate(today);
    const dBase = new Date(baseStr + 'T00:00:00');
    const dEnd = (isNaN(dBase.getTime()) || dBase > today) ? today : dBase;
    const dStart = new Date(dEnd.getTime() - 29 * 86400 * 1000);

    setBusy(true);
    setStatus(`正在查询 ${fid}（${fmtDate(dStart)} ~ ${fmtDate(dEnd)}）数据完整度…`);
    try {
      const resp = await apiWithTimeout('/api/hf/completeness', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          farmId: fid,
          startDate: fmtDate(dStart),
          endDate: fmtDate(dEnd),
        }),
      }, 30000);
      const farm = farmsMap.get(fid);
      if (farm && Array.isArray(resp.turbines) && resp.turbines.length && !farm.turbines.length) {
        farm.turbines = resp.turbines;
        renderWtSelect(resp.turbines);
      }
      renderCompletenessHeatmap(resp);
      const nWts = (resp.turbines || []).length;
      const nDays = (resp.days || []).length;
      setStatus(
        nDays
          ? `完整度查询完成：${fid} 近 30 天共 ${nWts} 台机组 / ${nDays} 天有数据（点击绿色格子直接查可用小时）`
          : `${fid} 在 ${fmtDate(dStart)} ~ ${fmtDate(dEnd)} 未查到高频数据，可点「◀ 前30天」继续回溯`,
        nDays ? 'ok' : 'err',
      );
    } catch (err) {
      setStatus('查询数据完整度失败：' + err.message, 'err');
    } finally {
      setBusy(false);
    }
  }

  let compEndDateStr = '';
  if (btnComp) {
    btnComp.addEventListener('click', () => {
      compEndDateStr = (inpDay && inpDay.value) || fmtDate(new Date());
      queryCompletenessVisual(compEndDateStr);
    });
  }
  if (btnCompPrev) {
    btnCompPrev.addEventListener('click', () => {
      const cur = new Date((compEndDateStr || (inpDay && inpDay.value) || fmtDate(new Date())) + 'T00:00:00');
      cur.setDate(cur.getDate() - 30);
      compEndDateStr = fmtDate(cur);
      queryCompletenessVisual(compEndDateStr);
    });
  }
  if (btnCompNext) {
    btnCompNext.addEventListener('click', () => {
      const cur = new Date((compEndDateStr || (inpDay && inpDay.value) || fmtDate(new Date())) + 'T00:00:00');
      cur.setDate(cur.getDate() + 30);
      const today = new Date();
      compEndDateStr = fmtDate(cur > today ? today : cur);
      queryCompletenessVisual(compEndDateStr);
    });
  }
  if (btnCompClose) {
    btnCompClose.addEventListener('click', clearCompBox);
  }

  function showWtMeta(msg, cls, recentDays) {
    if (!wtMetaEl) return;
    const days = Array.isArray(recentDays) ? recentDays : [];
    if (!msg && !days.length) {
      wtMetaEl.hidden = true;
      wtMetaEl.innerHTML = '';
      return;
    }
    wtMetaEl.hidden = false;
    wtMetaEl.className = 'hf-target-meta' + (cls ? ' ' + cls : '');
    wtMetaEl.textContent = '';
    if (msg) wtMetaEl.appendChild(document.createTextNode(msg));
    if (days.length) {
      const pick = days.slice(-5).reverse();
      wtMetaEl.appendChild(document.createTextNode(msg ? ' · 近期有数据：' : '近期有数据：'));
      pick.forEach((ds) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'hf-date-pill ol-mono';
        b.textContent = ds;
        b.title = `填入日期 ${ds} 并查询该日可用小时`;
        b.addEventListener('click', () => {
          if (inpDay) inpDay.value = ds;
          if (getSelectedFarmId() && getSelectedWtId()) {
            queryAvailableHours();
          } else {
            setStatus(`已将日期设为 ${ds}`);
          }
        });
        wtMetaEl.appendChild(b);
      });
    }
  }

  function renderFarmSelect(keepFarmId) {
    if (!selFarm) return;
    const kw = (inpFarmFilter && inpFarmFilter.value || '').trim().toLowerCase();
    const keepId = keepFarmId !== undefined ? keepFarmId : (farmManualMode ? '' : activeFarmId);
    const filtered = kw
      ? farmsOrder.filter((f) => `${f.farmId || ''} ${f.label || ''}`.toLowerCase().includes(kw))
      : farmsOrder.slice();

    const opts = [];
    const ph = farmsOrder.length
      ? (kw ? `-- 匹配 ${filtered.length} / ${farmsOrder.length} 个风场 --` : `-- 请选择风场（共 ${farmsOrder.length} 个） --`)
      : (loadingFarms ? '正在加载风场…' : '-- 暂无风场，可点手动输入 --');
    opts.push(new Option(ph, ''));

    // 保留当前已选风场，避免筛选关键词时意外丢失
    if (keepId && farmsMap.has(keepId) && !filtered.some((f) => f.farmId === keepId)) {
      const kf = farmsMap.get(keepId);
      const cnt = Array.isArray(kf.turbines) && kf.turbines.length ? ` (${kf.turbines.length}台)` : '';
      opts.push(new Option(`${kf.label || kf.farmId}${cnt} [当前]`, kf.farmId));
    }

    filtered.forEach((f) => {
      const cnt = Array.isArray(f.turbines) && f.turbines.length ? ` (${f.turbines.length}台)` : '';
      opts.push(new Option(`${f.label || f.farmId}${cnt}`, f.farmId));
    });
    opts.push(new Option('✎ 手动输入风场编号…', MANUAL_OPT));

    selFarm.replaceChildren(...opts);
    if (farmManualMode) {
      selFarm.value = MANUAL_OPT;
    } else if (keepId && Array.from(selFarm.options).some((o) => o.value === keepId)) {
      selFarm.value = keepId;
    } else {
      selFarm.value = '';
    }
    return filtered;
  }

  function renderWtSelect(turbines, placeholderText, preferredWt) {
    if (!selWt) return;
    const list = Array.isArray(turbines) ? turbines : [];
    const opts = [];
    opts.push(new Option(
      placeholderText || (list.length ? `-- 选择机组（${list.length}台） --` : '-- 暂无机组，可选手动输入 --'),
      '',
    ));
    list.forEach((w) => {
      const hCode = w.length === 3 && w.startsWith('0') ? w.slice(1) : w;
      opts.push(new Option(`${w}  (H${hCode})`, w));
    });
    opts.push(new Option('✎ 手动输入机组编号…', MANUAL_OPT));
    selWt.replaceChildren(...opts);
    if (wtManualMode) {
      selWt.value = MANUAL_OPT;
    } else if (preferredWt && list.includes(preferredWt)) {
      selWt.value = preferredWt;
    } else if (list.length) {
      selWt.value = list[0];
    } else {
      selWt.value = '';
    }
  }

  async function queryTurbinesByCompleteness(fid, forceRefresh) {
    if (!fid) return;
    const seq = ++wtQuerySeq;
    const farm = farmsMap.get(fid);
    if (!forceRefresh && farm && farm._compLoaded && Array.isArray(farm.turbines) && farm.turbines.length) {
      renderWtSelect(farm.turbines);
      showWtMeta(`${fid} 共 ${farm.turbines.length} 台机组`, '', farm.days);
      return;
    }

    const today = new Date();
    const selDayStr = inpDay && inpDay.value ? inpDay.value : fmtDate(today);
    const dSel = new Date(selDayStr + 'T00:00:00');
    const dEnd = isNaN(dSel.getTime()) || dSel > today ? today : dSel;
    const dStart = new Date(dEnd.getTime() - 29 * 86400 * 1000);

    // 仅禁用机组下拉，不禁用风场下拉，保证随时可切换风场
    if (selWt) selWt.disabled = true;
    renderWtSelect([], `正在查询 ${fid} 机组…`);
    showWtMeta(`正在查询 ${fid} 近 30 天有数据的机组…`, 'is-loading');

    try {
      const resp = await apiWithTimeout('/api/hf/completeness', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          farmId: fid,
          startDate: fmtDate(dStart),
          endDate: fmtDate(dEnd),
        }),
      }, 30000);
      if (seq !== wtQuerySeq) return;

      const wts = Array.isArray(resp.turbines) ? resp.turbines : [];
      const days = Array.isArray(resp.days) ? resp.days : [];
      const latestDay = resp.latestDay || '';
      const entry = farm || { farmId: fid, label: fid, turbines: [] };
      const mergedWts = wts.length ? wts : (Array.isArray(entry.turbines) ? entry.turbines : []);
      entry.turbines = mergedWts;
      entry.latestDay = latestDay;
      entry.days = days;
      entry._compLoaded = true;
      if (!farmsMap.has(fid)) farmsMap.set(fid, entry);

      if (mergedWts.length) {
        renderWtSelect(mergedWts);
        if (wts.length) {
          if (latestDay && inpDay && (!inpDay.value || (days.length && !days.includes(inpDay.value)))) {
            inpDay.value = latestDay;
          }
          showWtMeta(`近 30 天有数据 ${wts.length} 台`, '', days);
          setStatus(`风场 ${fid} 已加载 ${wts.length} 台近期有数据机组` + (latestDay ? `（已对齐最新日期 ${latestDay}）` : ''), 'ok');
        } else {
          showWtMeta(`近 30 天（${fmtDate(dStart)}~${fmtDate(dEnd)}）暂无数据，已保留原 ${mergedWts.length} 台清单`, 'is-err');
          setStatus(`风场 ${fid} 近 30 天无高频数据，可调整日期后再查`, 'err');
        }
      } else {
        renderWtSelect([], '近 30 天无机组数据');
        showWtMeta(`近 30 天（${fmtDate(dStart)}~${fmtDate(dEnd)}）未查到机组，可手动输入机组编号`, 'is-err');
        setStatus(`风场 ${fid} 近 30 天未查到可用机组`, 'err');
      }
      renderFarmSelect(fid);
    } catch (err) {
      if (seq !== wtQuerySeq) return;
      const fallbackWts = farm && Array.isArray(farm.turbines) ? farm.turbines : [];
      renderWtSelect(fallbackWts);
      showWtMeta('查询机组失败：' + err.message, 'is-err');
      setStatus('查询风场机组失败：' + err.message, 'err');
    } finally {
      if (seq === wtQuerySeq) {
        if (selWt) selWt.disabled = false;
      }
    }
  }

  function handleFarmSelected(fid, isManual) {
    wtQuerySeq++;
    clearHoursBox();
    clearCompBox();
    farmManualMode = !!isManual;
    if (inpFarm) inpFarm.hidden = !farmManualMode;
    if (selWt) selWt.disabled = false;

    wtManualMode = false;
    if (inpWt) {
      inpWt.hidden = true;
      inpWt.value = '';
    }

    activeFarmId = fid;
    if (!fid) {
      renderWtSelect([], '请先选择风场');
      showWtMeta('');
      return;
    }

    const farm = farmsMap.get(fid);
    const cachedWts = farm && Array.isArray(farm.turbines) ? farm.turbines : [];
    if (cachedWts.length) {
      renderWtSelect(cachedWts);
      showWtMeta(`${fid} 已加载 ${cachedWts.length} 台机组`, '', farm.days);
      const curWt = getSelectedWtId();
      setStatus(`已选 ${fid}` + (curWt ? ` / 机组 ${curWt}` : '') + '，可点「查询可用小时」或直接获取', 'ok');
    } else {
      queryTurbinesByCompleteness(fid, false);
    }
  }

  if (selFarm) {
    selFarm.addEventListener('change', () => {
      const val = selFarm.value;
      if (val === MANUAL_OPT) {
        handleFarmSelected(extractFarmId(inpFarm ? inpFarm.value : ''), true);
        if (inpFarm) inpFarm.focus();
      } else {
        handleFarmSelected(extractFarmId(val), false);
      }
    });
  }

  if (inpFarm) {
    inpFarm.addEventListener('change', () => {
      if (farmManualMode) handleFarmSelected(extractFarmId(inpFarm.value), true);
    });
    inpFarm.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && farmManualMode) {
        e.preventDefault();
        handleFarmSelected(extractFarmId(inpFarm.value), true);
      }
    });
  }

  if (inpFarmFilter) {
    inpFarmFilter.addEventListener('input', () => {
      renderFarmSelect();
    });
    inpFarmFilter.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        const kw = inpFarmFilter.value.trim().toUpperCase();
        const list = renderFarmSelect() || [];
        const exact = list.find((f) => f.farmId === kw);
        const target = exact || (list.length === 1 ? list[0] : null);
        if (target && selFarm) {
          farmManualMode = false;
          selFarm.value = target.farmId;
          handleFarmSelected(target.farmId, false);
        }
      }
    });
  }

  if (selWt) {
    selWt.addEventListener('change', () => {
      clearHoursBox();
      if (selWt.value === MANUAL_OPT) {
        wtManualMode = true;
        if (inpWt) {
          inpWt.hidden = false;
          inpWt.focus();
        }
      } else {
        wtManualMode = false;
        if (inpWt) inpWt.hidden = true;
        const fid = getSelectedFarmId();
        const wid = getSelectedWtId();
        if (fid && wid) setStatus(`已选 ${fid} / 机组 ${wid}`);
      }
    });
  }

  function setBusy(on) {
    busy = !!on;
    [btnComp, btnCompPrev, btnCompNext, btnQueryHours, btnFetchManual, btnFetchBatch, btnFetchName, btnPrevWeek, btnNextWeek].forEach((b) => {
      if (b) b.disabled = busy;
    });
    if (!busy && btnFetchBatch) btnFetchBatch.disabled = selectedHours.size === 0;
  }

  async function loadFarms(silent) {
    if (loadingFarms) return;
    loadingFarms = true;
    if (btnLoadFarms) btnLoadFarms.disabled = true;
    if (farmStatEl) farmStatEl.textContent = '正在加载风场…';
    if (!farmsOrder.length) renderFarmSelect();
    try {
      const resp = await apiWithTimeout('/api/hf/farms', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}',
      }, 20000);
      farmsMap.clear();
      farmsOrder = [];
      const farms = Array.isArray(resp.farms) ? resp.farms : [];
      farms.forEach((f) => {
        if (!f || !f.farmId) return;
        const rec = {
          farmId: f.farmId,
          label: f.label || f.farmId,
          turbines: Array.isArray(f.turbines) ? f.turbines : [],
          latestDay: '',
          days: [],
          _compLoaded: false,
        };
        farmsMap.set(f.farmId, rec);
        farmsOrder.push(rec);
      });
      if (farmStatEl) farmStatEl.textContent = `已加载 ${farmsOrder.length} 个风场`;
      const keepFid = activeFarmId && farmsMap.has(activeFarmId) ? activeFarmId : '';
      renderFarmSelect(keepFid);
      if (!silent) {
        setStatus(`风场列表已更新（共 ${farmsOrder.length} 个）`, 'ok');
      }
      if (keepFid) {
        const f = farmsMap.get(keepFid);
        if (f.turbines.length) renderWtSelect(f.turbines, undefined, getSelectedWtId());
      }
    } catch (err) {
      if (farmStatEl) farmStatEl.textContent = '风场加载失败';
      setStatus('加载风场失败：' + err.message + '（也可在下拉选「手动输入风场编号」）', 'err');
      if (!silent) toast('HF 加载风场失败：' + err.message, true);
    } finally {
      loadingFarms = false;
      if (btnLoadFarms) btnLoadFarms.disabled = false;
      if (!farmsOrder.length) renderFarmSelect();
    }
  }
  if (btnLoadFarms) btnLoadFarms.addEventListener('click', () => loadFarms(false));

  function updateBatchBtn() {
    const n = selectedHours.size;
    if (batchCntEl) batchCntEl.textContent = String(n);
    if (btnFetchBatch) btnFetchBatch.disabled = busy || n === 0;
    if (btnFetchManual) {
      btnFetchManual.textContent = n > 1 ? `⬇ 获取所选 (${n}小时)` : '⬇ 获取高频文件';
    }
  }

  function shiftDayAndQuery(deltaDays) {
    if (!inpDay || !inpDay.value || busy) return;
    const d0 = new Date(inpDay.value + 'T00:00:00');
    if (isNaN(d0.getTime())) return;
    const next = new Date(d0.getTime() + deltaDays * 86400 * 1000);
    const today = new Date();
    const clamped = next > today ? today : next;
    inpDay.value = fmtDate(clamped);
    queryAvailableHours();
  }
  if (btnPrevWeek) btnPrevWeek.addEventListener('click', () => shiftDayAndQuery(-7));
  if (btnNextWeek) btnNextWeek.addEventListener('click', () => shiftDayAndQuery(7));

  async function queryAvailableHours() {
    if (busy) return;
    const farmId = getSelectedFarmId();
    const wtId = getSelectedWtId();
    const dayStr = inpDay ? inpDay.value : '';
    if (!farmId || !wtId || !dayStr) {
      setStatus('请先选择风场、机组和日期', 'err');
      return;
    }
    const d0 = new Date(dayStr + 'T00:00:00');
    const dStart = new Date(d0.getTime() - 3 * 86400 * 1000);
    const dEnd = new Date(d0.getTime() + 3 * 86400 * 1000);
    const today = new Date();
    const endClamped = dEnd > today ? today : dEnd;

    setBusy(true);
    setStatus(`正在查询 ${farmId} / 机组 ${wtId}（${fmtDate(dStart)} ~ ${fmtDate(endClamped)}）可用小时…`);
    try {
      const resp = await apiWithTimeout('/api/hf/hours', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          farmId,
          wtId,
          startDate: fmtDate(dStart),
          endDate: fmtDate(endClamped),
        }),
      }, 30000);
      selectedHours.clear();
      const byDay = resp.byDay || {};
      const days = Object.keys(byDay).sort();
      if (hoursBox) hoursBox.hidden = false;
      syncEmptyGuide();
      if (hoursTitle) {
        hoursTitle.textContent = `${resp.farmId} / ${resp.wtId}（${fmtDate(dStart)} ~ ${fmtDate(endClamped)}，共 ${resp.total || 0} 小时 · 点击选中并同步上方时间）`;
      }
      if (!hoursList) return;
      if (!days.length) {
        hoursList.innerHTML = '<div class="hf-hint">该 7 天窗口内无可用高频小时，可点右上「◀ 前7天 / 后7天 ▶」切换日期范围</div>';
        setStatus(`${fmtDate(dStart)} ~ ${fmtDate(endClamped)} 未查到可用小时`, 'err');
        updateBatchBtn();
        return;
      }

      // 若上方当前日期/小时不在可用小时内，自动对齐到最新一个可用小时，避免直接点「获取」命中空时段
      let alignedNote = '';
      const curDayVal = inpDay ? inpDay.value : '';
      const curHrVal = selHour ? selHour.value : '';
      const curValid = curDayVal && Array.isArray(byDay[curDayVal]) && byDay[curDayVal].includes(curHrVal);
      if (!curValid) {
        const lastDay = days[days.length - 1];
        const lastHrs = byDay[lastDay] || [];
        if (lastHrs.length) {
          const lastHr = lastHrs[lastHrs.length - 1];
          if (inpDay) inpDay.value = lastDay;
          if (selHour) selHour.value = lastHr;
          alignedNote = `，已自动对齐至 ${lastDay} ${lastHr}:00`;
        }
      }
      const frag = document.createDocumentFragment();
      days.forEach((ds) => {
        const hrs = byDay[ds] || [];
        const row = document.createElement('div');
        row.className = 'hf-day-row';

        const side = document.createElement('div');
        side.className = 'hf-day-side';
        const lbl = document.createElement('span');
        lbl.className = 'hf-day-lbl ol-mono';
        lbl.textContent = ds;
        const btnAll = document.createElement('button');
        btnAll.type = 'button';
        btnAll.className = 'hf-day-all';
        btnAll.textContent = '全选';
        btnAll.title = `全选/取消 ${ds} 当日全部小时`;
        side.append(lbl, btnAll);
        row.appendChild(side);

        const chips = document.createElement('div');
        chips.className = 'hf-hr-chips';
        const dayBtns = [];
        hrs.forEach((hh) => {
          const hKey = `${ds}|${hh}`;
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'pill hf-hr-chip';
          btn.textContent = hh + '时';
          btn.title = '单击选中（同步到上方日期/小时，可多选），双击直接填入';
          btn.addEventListener('click', () => {
            if (selectedHours.has(hKey)) {
              selectedHours.delete(hKey);
              btn.classList.remove('active');
            } else {
              selectedHours.add(hKey);
              btn.classList.add('active');
              // 单击勾选时立即同步上方日期与小时，确保点击「获取高频文件」获取的就是所选时段
              if (inpDay) inpDay.value = ds;
              if (selHour) selHour.value = hh;
            }
            updateBatchBtn();
          });
          btn.addEventListener('dblclick', () => {
            if (inpDay) inpDay.value = ds;
            if (selHour) selHour.value = hh;
            setStatus(`已填入 ${ds} ${hh}:00，点击「获取高频文件」即可下载`, 'ok');
          });
          dayBtns.push({ hKey, btn });
          chips.appendChild(btn);
        });

        btnAll.addEventListener('click', () => {
          const allOn = dayBtns.every((x) => selectedHours.has(x.hKey));
          dayBtns.forEach((x) => {
            if (allOn) {
              selectedHours.delete(x.hKey);
              x.btn.classList.remove('active');
            } else {
              selectedHours.add(x.hKey);
              x.btn.classList.add('active');
            }
          });
          updateBatchBtn();
        });

        row.appendChild(chips);
        frag.appendChild(row);
      });
      hoursList.replaceChildren(frag);
      updateBatchBtn();
      setStatus(`查到 ${resp.total || 0} 个可用小时${alignedNote}；点击小时可直接选中并获取`, 'ok');
    } catch (err) {
      setStatus('查询可用小时失败：' + err.message, 'err');
    } finally {
      setBusy(false);
    }
  }
  if (btnQueryHours) btnQueryHours.addEventListener('click', queryAvailableHours);
  if (btnHoursClear) {
    btnHoursClear.addEventListener('click', () => {
      selectedHours.clear();
      if (hoursList) hoursList.querySelectorAll('.hf-hr-chip.active').forEach((b) => b.classList.remove('active'));
      updateBatchBtn();
    });
  }

  function autoPlotLoadedHF() {
    // 加载完 HF 文件后自动绘制默认曲线（优先三轴编码器位置，缺省取前 3 条模拟量）
    if (typeof plotQuickThreeAxis === 'function') {
      const hasPos = [1, 2, 3].some((a) => {
        const ax = S.signalTree && (S.signalTree.axes || []).find((x) => x.axis === a);
        return ax && (ax.groups || []).some((g) => (g.signals || []).some(
          (s) => s.key === `gPitPosEnc1[${a - 1}]` || /编码器位置|桨叶位置/.test(s.label || '')
        ));
      });
      if (hasPos) {
        plotQuickThreeAxis((a) => `gPitPosEnc1[${a - 1}]`, '未找到位置信号', [/编码器位置/, /桨叶位置/]);
        return;
      }
    }
    // 兜底：若该映射未含编码器位置，则自动取前 3 条模拟量曲线绘制
    if (S.signalTree && typeof setPageCurves === 'function') {
      const curves = [];
      (S.signalTree.axes || []).forEach((ax) => {
        (ax.groups || []).forEach((g) => {
          if (g.group !== 'analog' && g.group !== 'setpoint') return;
          (g.signals || []).forEach((s) => {
            if (curves.length < 3) {
              curves.push({ axis: ax.axis, key: s.key, label: s.label || s.key, unit: s.unit || '' });
            }
          });
        });
      });
      if (curves.length) {
        if (typeof appendPageCurves === 'function') appendPageCurves(curves, false);
        else if (typeof setPageCurves === 'function') setPageCurves(curves, false);
      }
    }
  }

  async function openHFFilesInWorkspace(files) {
    const list = (Array.isArray(files) ? files : []).filter((f) => f && f.farmId && f.filename);
    if (!list.length) return false;
    const mp = typeof currentMappingName === 'function' ? (currentMappingName() || null) : null;
    let loadedCnt = 0;
    try {
      for (let i = 0; i < list.length; i++) {
        const f = list[i];
        const isLast = i === list.length - 1;
        const prog = list.length > 1 ? `(${i + 1}/${list.length}) ` : '';
        if (typeof showOverlay === 'function') {
          showOverlay(`正在解码并加载高频数据 ${prog}${f.filename} …`);
        }
        const ov = await apiWithTimeout('/api/hf/open', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ farmId: f.farmId, filename: f.filename, mapping: mp }),
        }, API_TIMEOUT_LONG);
        if (typeof afterLoad === 'function') {
          await afterLoad(ov, { activate: isLast });
        }
        loadedCnt++;
      }
      if (loadedCnt > 0) {
        closeDialogById('hfModal');
        autoPlotLoadedHF();
      }
      return loadedCnt > 0;
    } finally {
      if (typeof hideOverlay === 'function') hideOverlay();
    }
  }

  function renderResults(resp) {
    if (!resultsEl) return;
    const files = Array.isArray(resp.files) ? resp.files : [];
    const errs = Array.isArray(resp.errors) ? resp.errors : [];
    if (!files.length && !errs.length) {
      resultsEl.hidden = true;
      syncEmptyGuide();
      return;
    }
    const items = [];
    files.forEach((f) => {
      const card = document.createElement('div');
      card.className = 'hf-res-item';
      const tags = [f.mode === 'new' ? '新链路' : '旧链路', fmtBytes(f.fileSize)];
      if (f.cached) tags.push('命中缓存');
      if (f.mode === 'new' && f.cleaned) tags.push('已清理临时文件');
      card.innerHTML = `<div class="hf-res-main">`
        + `<div class="hf-res-name ol-mono">${esc(f.filename)}</div>`
        + `<div class="hf-res-meta">${esc(tags.join(' · '))}</div>`
        + `</div>`;
      const acts = document.createElement('div');
      acts.className = 'hf-cache-btn-row';
      const btnPlot = document.createElement('button');
      btnPlot.type = 'button';
      btnPlot.className = 'btn primary tiny';
      btnPlot.textContent = '📊 打开绘图';
      btnPlot.addEventListener('click', async () => {
        btnPlot.disabled = true;
        try {
          await openHFFilesInWorkspace([f]);
        } catch (e) {
          toast('加载高频绘图失败：' + e.message, true);
        } finally {
          btnPlot.disabled = false;
        }
      });
      const dl = document.createElement('a');
      dl.className = 'btn tiny';
      dl.href = f.downloadUrl;
      dl.download = f.filename;
      dl.textContent = '⬇ 保存';
      acts.append(btnPlot, dl);
      card.appendChild(acts);
      items.push(card);
    });
    errs.forEach((em) => {
      const div = document.createElement('div');
      div.className = 'hf-res-err';
      div.textContent = '⚠ ' + em;
      items.push(div);
    });
    resultsEl.replaceChildren(...items);
    resultsEl.hidden = false;
    syncEmptyGuide();
  }

  async function runFetch(payload, labelDesc) {
    if (busy) return;
    setBusy(true);
    setStatus(`正在获取高频文件（${labelDesc}），请稍候…`);
    try {
      const resp = await apiWithTimeout('/api/hf/fetch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }, 240000);
      renderResults(resp);
      const files = Array.isArray(resp.files) ? resp.files : [];
      const cnt = files.length;
      const errCnt = (resp.errors || []).length;
      refreshCache(true);
      if (cnt) {
        setStatus(`已获取 ${cnt} 个高频文件，正在自动加载到绘图区…`, 'ok');
        try {
          await openHFFilesInWorkspace(files);
          if (errCnt) {
            toast(`已加载 ${cnt} 个高频文件（另有 ${errCnt} 个时段获取失败）`, true);
          } else {
            toast(`已获取并自动加载 ${cnt} 个高频文件到绘图`);
          }
        } catch (openErr) {
          setStatus(`文件已获取（${cnt} 个），但自动加载绘图失败：${openErr.message}`, 'err');
          toast('高频文件已下载，但解码绘图失败：' + openErr.message, true);
        }
      } else {
        setStatus(`获取失败（${errCnt} 个错误，详情见下方）`, 'err');
      }
    } catch (err) {
      setStatus('获取失败：' + (err.message || String(err)), 'err');
      toast('HF 获取失败：' + (err.message || String(err)), true);
    } finally {
      setBusy(false);
    }
  }

  if (paneManual) {
    paneManual.addEventListener('submit', (e) => {
      e.preventDefault();
      const farmId = getSelectedFarmId();
      const wtId = getSelectedWtId();
      if (!farmId) { setStatus('请先选择风场', 'err'); return; }
      if (!wtId) { setStatus('请先选择机组', 'err'); return; }

      // 若在可用小时区勾选了多个小时，点击「获取高频文件」同样直接批量获取所选小时
      if (selectedHours.size > 1) {
        const hours = Array.from(selectedHours).sort().map((k) => {
          const [d, h] = k.split('|');
          return { day: d, hour: h };
        });
        runFetch({ mode: 'new', farmId, wtId, hours }, `所选 ${hours.length} 小时`);
        return;
      }

      let day = inpDay ? inpDay.value : '';
      let hour = selHour ? selHour.value : '';
      if (selectedHours.size === 1) {
        const [d, h] = Array.from(selectedHours)[0].split('|');
        day = d;
        hour = h;
        if (inpDay) inpDay.value = d;
        if (selHour) selHour.value = h;
      }
      if (!day) { setStatus('请选择日期', 'err'); return; }
      const { mode, rangeIdx } = parseGranularity();
      runFetch({
        mode,
        farmId,
        wtId,
        day,
        hour,
        rangeIdx,
      }, `${farmId} / ${wtId} / ${day} ${hour}时`);
    });
  }

  if (btnFetchBatch) {
    btnFetchBatch.addEventListener('click', () => {
      if (!selectedHours.size) return;
      const farmId = getSelectedFarmId();
      const wtId = getSelectedWtId();
      if (!farmId || !wtId) { setStatus('请先确认风场与机组', 'err'); return; }
      const hours = Array.from(selectedHours).sort().map((k) => {
        const [day, hour] = k.split('|');
        return { day, hour };
      });
      // 批量按小时统一走新链路（整小时推荐）
      runFetch({ mode: 'new', farmId, wtId, hours }, `批量 ${hours.length} 小时`);
    });
  }

  // 文件名实时解析预览
  function updateFilenamePreview() {
    if (!inpFilename || !parsePreview) return;
    const txt = inpFilename.value.trim();
    if (!txt) {
      if (nameLegacyWrap) nameLegacyWrap.hidden = true;
      parsePreview.innerHTML = '粘贴 10 分钟段（<code>F278H07_202605151230</code>）或整小时（<code>F278H07_20260515_12.parquet</code>）文件名，自动识别参数。';
      return;
    }
    const m10 = txt.match(/(F\d+)(H\d+)_(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})/i);
    if (m10) {
      const farm = m10[1].toUpperCase();
      const wt = m10[2].slice(1).padStart(3, '0');
      const day = `${m10[3]}-${m10[4]}-${m10[5]}`;
      const hh = m10[6];
      const mm = m10[7];
      if (nameLegacyWrap) nameLegacyWrap.hidden = false;
      const useLegacy = chkNameLegacy && chkNameLegacy.checked;
      parsePreview.innerHTML = `✅ 已识别：风场 <b>${esc(farm)}</b> · 机组 <b>${esc(wt)}</b> · <b>${day} ${hh}:${mm}</b>`
        + (useLegacy ? '（旧链路 · 10分钟段）' : '（新链路 · 对应整小时）');
      return;
    }
    const mh = txt.match(/(F\d+)(H\d+)_(\d{4})(\d{2})(\d{2})_(\d{2})/i);
    if (mh) {
      const farm = mh[1].toUpperCase();
      const wt = mh[2].slice(1).padStart(3, '0');
      const day = `${mh[3]}-${mh[4]}-${mh[5]}`;
      const hh = mh[6];
      if (nameLegacyWrap) nameLegacyWrap.hidden = true;
      parsePreview.innerHTML = `✅ 已识别整小时：风场 <b>${esc(farm)}</b> · 机组 <b>${esc(wt)}</b> · <b>${day} ${hh}:00 ~ ${String((parseInt(hh, 10) + 1) % 24).padStart(2, '0')}:00</b>（新链路）`;
      return;
    }
    if (nameLegacyWrap) nameLegacyWrap.hidden = true;
    parsePreview.innerHTML = '⚠ 暂未识别格式，示例：<code>F278H07_202605151230</code> 或 <code>F278H07_20260515_12.parquet</code>';
  }
  if (inpFilename) inpFilename.addEventListener('input', updateFilenamePreview);
  if (chkNameLegacy) chkNameLegacy.addEventListener('change', updateFilenamePreview);

  if (paneFilename) {
    paneFilename.addEventListener('submit', (e) => {
      e.preventDefault();
      const fn = (inpFilename && inpFilename.value || '').trim();
      if (!fn) { setStatus('请输入高频文件名', 'err'); return; }
      const useLegacy = nameLegacyWrap && !nameLegacyWrap.hidden && chkNameLegacy && chkNameLegacy.checked;
      runFetch({ mode: useLegacy ? 'legacy' : 'new', filename: fn }, fn);
    });
  }

  function renderCacheTable(resp) {
    const tb = cacheTable && cacheTable.querySelector('tbody');
    const files = Array.isArray(resp && resp.files) ? resp.files : [];
    const totalSize = Number(resp && resp.totalSize) || 0;
    const pol = (resp && resp.policy) || {};
    if (cacheCntEl) cacheCntEl.textContent = String(files.length);
    if (cacheStatsEl) {
      const polTxt = `自动清理：保留 ${pol.maxAgeHours || 72}h / 上限 ${pol.maxMb || 1024}MB`;
      cacheStatsEl.textContent = `共 ${files.length} 个 · ${fmtBytes(totalSize)} · ${polTxt}`;
    }
    if (btnClearCache) btnClearCache.disabled = files.length === 0;
    if (!tb) return;
    if (!files.length) {
      tb.innerHTML = '<tr><td colspan="5" class="ol-empty-cell">暂无本地缓存的 HF 文件</td></tr>';
      return;
    }
    tb.replaceChildren(...files.map((f) => {
      const tr = document.createElement('tr');
      tr.title = '双击直接解码并加载到绘图区';

      const tdFarm = document.createElement('td');
      tdFarm.className = 'ol-mono';
      tdFarm.textContent = f.farmId;

      const tdName = document.createElement('td');
      tdName.className = 'ol-mono';
      tdName.textContent = f.filename;
      if (f.inUse) {
        const tag = document.createElement('span');
        tag.className = 'hf-inuse-tag';
        tag.textContent = '使用中';
        tdName.appendChild(tag);
      }

      const tdSize = document.createElement('td');
      tdSize.className = 'ol-mono';
      tdSize.textContent = fmtBytes(f.fileSize);

      const tdTime = document.createElement('td');
      tdTime.className = 'ol-mono';
      tdTime.textContent = f.mtime;

      const tdAct = document.createElement('td');
      tdAct.style.textAlign = 'center';
      const wrap = document.createElement('div');
      wrap.className = 'hf-cache-btn-row';

      const btnPlot = document.createElement('button');
      btnPlot.type = 'button';
      btnPlot.className = 'btn tiny primary';
      btnPlot.textContent = '📊 打开';
      btnPlot.title = '解码并加载到绘图区';
      const doOpen = async () => {
        btnPlot.disabled = true;
        try {
          await openHFFilesInWorkspace([f]);
          toast(`已加载高频文件 ${f.filename}`);
        } catch (err) {
          toast('加载高频文件失败：' + err.message, true);
        } finally {
          btnPlot.disabled = false;
        }
      };
      btnPlot.addEventListener('click', (ev) => { ev.stopPropagation(); doOpen(); });
      tr.addEventListener('dblclick', doOpen);

      const dl = document.createElement('a');
      dl.className = 'btn tiny';
      dl.href = f.downloadUrl;
      dl.download = f.filename;
      dl.textContent = '⬇';
      dl.title = '保存原始 .parquet 文件到电脑';

      const btnDel = document.createElement('button');
      btnDel.type = 'button';
      btnDel.className = 'btn tiny hf-btn-danger';
      btnDel.textContent = '🗑';
      btnDel.disabled = !!f.inUse;
      btnDel.title = f.inUse ? '当前绘图工作区正在使用此文件，请先关闭后再删除' : '删除此缓存文件';
      btnDel.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        btnDel.disabled = true;
        try {
          const res = await apiWithTimeout('/api/hf/cache/clear', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ farmId: f.farmId, filename: f.filename }),
          }, 15000);
          if (res && res.stats) renderCacheTable(res.stats);
          else refreshCache(true);
          toast(`已删除缓存 ${f.filename}（释放 ${fmtBytes(res.freedBytes || 0)}）`);
        } catch (err) {
          toast('删除缓存失败：' + err.message, true);
          btnDel.disabled = false;
        }
      });

      wrap.append(btnPlot, dl, btnDel);
      tdAct.appendChild(wrap);
      tr.append(tdFarm, tdName, tdSize, tdTime, tdAct);
      return tr;
    }));
  }

  async function refreshCache(silent) {
    try {
      const resp = await apiWithTimeout('/api/hf/cache', {}, 15000);
      renderCacheTable(resp);
    } catch (err) {
      if (!silent) toast('刷新 HF 缓存失败：' + err.message, true);
    }
  }

  async function runCacheClear(mode) {
    const isAll = mode !== 'expired';
    if (isAll && typeof confirm === 'function' && !confirm('确定清空本地 HF 缓存文件吗？（当前绘图区正在使用的文件会自动保留）')) {
      return;
    }
    if (btnCleanExpired) btnCleanExpired.disabled = true;
    if (btnClearCache) btnClearCache.disabled = true;
    try {
      const res = await apiWithTimeout('/api/hf/cache/clear', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: isAll ? 'all' : 'expired' }),
      }, 20000);
      if (res && res.stats) renderCacheTable(res.stats);
      else await refreshCache(true);
      const skipped = Number(res.skippedProtected) || 0;
      const msg = (isAll ? '清空缓存完成' : '过期缓存清理完成')
        + `：删除 ${res.deletedCount || 0} 个，释放 ${fmtBytes(res.freedBytes || 0)}`
        + (skipped ? `（保留 ${skipped} 个使用中文件）` : '');
      setStatus(msg, 'ok');
      toast(msg);
    } catch (err) {
      setStatus('清理缓存失败：' + err.message, 'err');
      toast('清理 HF 缓存失败：' + err.message, true);
    } finally {
      if (btnCleanExpired) btnCleanExpired.disabled = false;
      if (btnClearCache && cacheCntEl) btnClearCache.disabled = Number(cacheCntEl.textContent) === 0;
    }
  }

  if (btnRefreshCache) btnRefreshCache.addEventListener('click', () => refreshCache(false));
  if (btnCleanExpired) btnCleanExpired.addEventListener('click', () => runCacheClear('expired'));
  if (btnClearCache) btnClearCache.addEventListener('click', () => runCacheClear('all'));

  btnOpen.addEventListener('click', () => {
    if (typeof closeAllPopovers === 'function') closeAllPopovers();
    openDialogById('hfModal');
    refreshCache(true);
    if (!farmsOrder.length) loadFarms(true);
  });
})();
