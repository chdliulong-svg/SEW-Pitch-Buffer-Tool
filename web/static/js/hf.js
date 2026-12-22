'use strict';

/* ============================================================
   高频文件 (HF .parquet) 获取界面 (hf.js)
   - 支持 8 位工号持久化、打开弹窗自动加载风场
   - 使用原生 <select> + 独立筛选框，选择风场/机组后永不锁死，随时可自由切换
   - 选定风场自动联动/查询该风场机组（优先使用 showFarmNums，缺省自动调 completeness）
   - 支持 旧链路(10分钟/整小时 parseHadoopToLocal) 与 新链路(整小时网关 prepareHighFrequencyFtpFile)
   - 支持 手动选择 / 可用小时气泡批量勾选 / 文件名导入 / 本地缓存下载
   ============================================================ */
(function setupHFModal() {
  const modal = $('hfModal');
  const btnOpen = $('btnOnlineHF');
  const btnFullscreen = $('btnHfFullscreen');
  const inpUid = $('hfUserId');
  const btnLoadFarms = $('btnHfLoadFarms');
  const farmStatEl = $('hfFarmStat');
  const modeSwitch = $('hfModeSwitch');
  const modeHintEl = $('hfModeHint');
  const tabsEl = $('hfTabs');
  const paneManual = $('hfPaneManual');
  const paneFilename = $('hfPaneFilename');
  const paneCache = $('hfPaneCache');
  const inpFarmFilter = $('hfFarmFilter');
  const selFarm = $('hfFarmSelect');
  const inpFarm = $('hfFarmInput');
  const farmHintEl = $('hfFarmHint');
  const selWt = $('hfWtSelect');
  const inpWt = $('hfWtInput');
  const wtHintEl = $('hfWtHint');
  const btnRefreshWts = $('btnHfRefreshWts');
  const inpDay = $('hfDay');
  const selHour = $('hfHour');
  const selRange = $('hfRange');
  const btnQueryHours = $('btnHfQueryHours');
  const btnFetchManual = $('btnHfFetchManual');
  const hoursBox = $('hfHoursBox');
  const hoursTitle = $('hfHoursTitle');
  const hoursList = $('hfHoursList');
  const btnHoursClear = $('btnHfHoursClear');
  const btnFetchBatch = $('btnHfFetchBatch');
  const batchCntEl = $('hfBatchCnt');
  const inpFilename = $('hfFilenameInput');
  const parsePreview = $('hfParsePreview');
  const btnFetchName = $('btnHfFetchName');
  const btnRefreshCache = $('btnHfRefreshCache');
  const cacheTable = $('hfCacheTable');
  const cacheCntEl = $('hfCacheCnt');
  const statusEl = $('hfStatusBar');
  const resultsEl = $('hfResults');
  if (!modal || !btnOpen) return;

  const UID_STORAGE_KEY = 'spot_hf_user_id_v1';
  const MODE_STORAGE_KEY = 'spot_hf_mode_v2';
  const MANUAL_OPT = '__manual__';
  const farmsMap = new Map(); // farmId -> {farmId, label, turbines:[], latestDay:'', days:[], _compLoaded:bool}
  const selectedHours = new Set(); // "YYYY-MM-DD|HH"
  let farmsOrder = []; // [{farmId, label, ...}]
  let hfMode = 'new';
  let isFullscreen = false;
  let busy = false;
  let wtQuerySeq = 0;
  let activeFarmId = '';
  let farmManualMode = false;
  let wtManualMode = false;

  function fmtDate(dt) {
    return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
  }

  // 初始化小时下拉 00~23；默认日期为昨天（HDFS 当天数据通常尚未落盘）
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
    const d = new Date(Date.now() - 86400 * 1000);
    inpDay.value = fmtDate(d);
  }

  // 读取持久化配置
  try {
    const savedUid = localStorage.getItem(UID_STORAGE_KEY);
    if (savedUid && inpUid) inpUid.value = savedUid;
    const savedMode = localStorage.getItem(MODE_STORAGE_KEY);
    if (savedMode === 'new' || savedMode === 'legacy') hfMode = savedMode;
  } catch (e) {}

  function setStatus(msg, cls) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.className = 'ol-status hf-status' + (cls ? ' ' + cls : '');
  }

  function setHint(el, msg, cls) {
    if (!el) return;
    el.textContent = msg || '';
    el.className = 'hf-inline-hint' + (cls ? ' ' + cls : '');
  }

  function fmtBytes(n) {
    const b = Number(n) || 0;
    if (b >= 1073741824) return (b / 1073741824).toFixed(2) + ' GB';
    if (b >= 1048576) return (b / 1048576).toFixed(2) + ' MB';
    if (b >= 1024) return (b / 1024).toFixed(1) + ' KB';
    return b + ' B';
  }

  function applyMode(mode) {
    hfMode = mode === 'new' ? 'new' : 'legacy';
    try { localStorage.setItem(MODE_STORAGE_KEY, hfMode); } catch (e) {}
    if (modeSwitch) {
      modeSwitch.querySelectorAll('[data-hfmode]').forEach((b) => {
        b.classList.toggle('active', b.dataset.hfmode === hfMode);
      });
    }
    if (selRange) {
      if (hfMode === 'new') {
        selRange.dataset.prevVal = selRange.value;
        selRange.value = '';
        selRange.disabled = true;
      } else {
        selRange.disabled = false;
        if (selRange.dataset.prevVal !== undefined) selRange.value = selRange.dataset.prevVal;
      }
    }
    if (modeHintEl) {
      modeHintEl.textContent = hfMode === 'new'
        ? '新链路固定按整小时备文件到独立 FTP 网关（约 20 MB/h），下载后自动清理服务端临时文件'
        : '旧链路支持 10 分钟段（约 4.3 MB）或整小时（约 20 MB），单次请求即返回';
    }
    updateFilenamePreview();
  }
  applyMode(hfMode);

  if (modeSwitch) {
    modeSwitch.addEventListener('click', (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest('[data-hfmode]') : null;
      if (!btn) return;
      applyMode(btn.dataset.hfmode);
    });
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
    if (tabName === 'cache') refreshCache();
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

  function getUid(silent) {
    const uid = (inpUid && inpUid.value || '').trim();
    if (!/^\d{8}$/.test(uid)) {
      if (!silent) {
        setStatus('请输入 8 位纯数字工号（如 12601305）', 'err');
        if (inpUid) inpUid.focus();
      }
      return null;
    }
    try { localStorage.setItem(UID_STORAGE_KEY, uid); } catch (e) {}
    return uid;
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

  function clearHoursBox() {
    selectedHours.clear();
    if (hoursBox) hoursBox.hidden = true;
    if (hoursList) hoursList.innerHTML = '';
    updateBatchBtn();
  }

  function renderFarmSelect(keepFarmId) {
    if (!selFarm) return;
    const kw = (inpFarmFilter && inpFarmFilter.value || '').trim().toLowerCase();
    const keepId = keepFarmId !== undefined ? keepFarmId : (farmManualMode ? '' : activeFarmId);
    const filtered = kw
      ? farmsOrder.filter((f) => {
          const txt = `${f.farmId || ''} ${f.label || ''}`.toLowerCase();
          return txt.includes(kw);
        })
      : farmsOrder.slice();

    const opts = [];
    const phText = farmsOrder.length
      ? (kw ? `-- 匹配到 ${filtered.length} / ${farmsOrder.length} 个风场 --` : `-- 请选择风场（共 ${farmsOrder.length} 个） --`)
      : '-- 请先加载风场或选手动输入 --';
    opts.push(new Option(phText, ''));

    // 如果当前已选风场不在筛选结果里，置顶保留以免筛选时丢失当前选中状态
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
    if (farmHintEl) {
      if (!farmsOrder.length) {
        setHint(farmHintEl, '加载风场后可下拉自由切换，选定后自动查询机组');
      } else if (kw) {
        setHint(farmHintEl, `筛选「${kw}」命中 ${filtered.length} / ${farmsOrder.length} 个风场（清空可看全部）`);
      } else {
        setHint(farmHintEl, `共 ${farmsOrder.length} 个风场，选完机组仍可随时切换`);
      }
    }
  }

  function renderWtSelect(turbines, placeholderText, preferredWt) {
    if (!selWt) return;
    const list = Array.isArray(turbines) ? turbines : [];
    const opts = [];
    opts.push(new Option(placeholderText || (list.length ? `-- 请选择机组（共 ${list.length} 台） --` : '-- 暂无机组，可点右上「↻ 查机组」或手动输入 --'), ''));
    list.forEach((w) => {
      opts.push(new Option(`机组 ${w} (H${w.length === 3 && w.startsWith('0') ? w.slice(1) : w})`, w));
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

  function renderWtHintWithLatest(baseMsg, latestDay) {
    if (!wtHintEl) return;
    wtHintEl.className = 'hf-inline-hint';
    wtHintEl.textContent = '';
    wtHintEl.appendChild(document.createTextNode(baseMsg));
    if (latestDay) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'hf-mini-link hf-jump-day';
      btn.textContent = `最新 ${latestDay}（点此填入）`;
      btn.title = `将日期设为 ${latestDay}`;
      btn.addEventListener('click', () => {
        if (inpDay) inpDay.value = latestDay;
        setStatus(`已将日期设为 ${latestDay}，可点击「🔎 查询可用小时」或直接获取`);
      });
      wtHintEl.appendChild(document.createTextNode(' · '));
      wtHintEl.appendChild(btn);
    }
  }

  async function queryTurbinesByCompleteness(fid, forceRefresh) {
    const uid = getUid(true);
    if (!uid || !fid) {
      renderWtSelect([], '-- 请先输入 8 位工号并加载风场 --');
      setHint(wtHintEl, '未填写有效 8 位工号，可切换「手动输入机组编号」');
      return;
    }
    const seq = ++wtQuerySeq;
    const farm = farmsMap.get(fid);
    if (!forceRefresh && farm && farm._compLoaded && Array.isArray(farm.turbines) && farm.turbines.length) {
      renderWtSelect(farm.turbines);
      renderWtHintWithLatest(`已加载 ${farm.turbines.length} 台机组`, farm.latestDay);
      return;
    }

    // 查询范围：以当前日期为结束（不超过今天）往前 30 天
    const today = new Date();
    const selDayStr = inpDay && inpDay.value ? inpDay.value : fmtDate(today);
    const dSel = new Date(selDayStr + 'T00:00:00');
    const dEnd = isNaN(dSel.getTime()) || dSel > today ? today : dSel;
    const dStart = new Date(dEnd.getTime() - 29 * 86400 * 1000);

    // 注意：仅禁用机组下拉，不禁用风场下拉，确保用户可随时切换其他风场
    if (selWt) selWt.disabled = true;
    if (btnRefreshWts) btnRefreshWts.disabled = true;
    renderWtSelect([], `正在查询 ${fid} 机组…`);
    setHint(wtHintEl, `正在自动查询 ${fid} 近 30 天有数据的机组…`, 'is-loading');

    try {
      const resp = await apiWithTimeout('/api/hf/completeness', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          userId: uid,
          farmId: fid,
          startDate: fmtDate(dStart),
          endDate: fmtDate(dEnd),
        }),
      }, 30000);
      if (seq !== wtQuerySeq) return; // 用户已切换风场，丢弃过期响应

      const wts = Array.isArray(resp.turbines) ? resp.turbines : [];
      const latestDay = resp.latestDay || '';
      const entry = farm || { farmId: fid, label: fid, turbines: [] };
      const mergedWts = wts.length ? wts : (Array.isArray(entry.turbines) ? entry.turbines : []);
      entry.turbines = mergedWts;
      entry.latestDay = latestDay;
      entry.days = Array.isArray(resp.days) ? resp.days : [];
      entry._compLoaded = true;
      if (!farmsMap.has(fid)) {
        farmsMap.set(fid, entry);
      }

      if (mergedWts.length) {
        renderWtSelect(mergedWts);
        if (wts.length) {
          renderWtHintWithLatest(`近 30 天有数据：${wts.length} 台机组`, latestDay);
          setStatus(`风场 ${fid} 自动查询完成：${wts.length} 台可用机组` + (latestDay ? `，最新数据 ${latestDay}` : ''), 'ok');
        } else {
          renderWtHintWithLatest(`近 30 天未发现数据，保留原清单 ${mergedWts.length} 台`, latestDay);
          setStatus(`风场 ${fid} 在 ${fmtDate(dStart)}~${fmtDate(dEnd)} 未查到高频数据，可调整日期后点「↻ 查机组」`, 'err');
        }
      } else {
        renderWtSelect([], '-- 近 30 天无机组数据 --');
        setHint(wtHintEl, `近 30 天（${fmtDate(dStart)}~${fmtDate(dEnd)}）未查到机组，可调整日期点「↻ 查机组」或选手动输入`, 'is-err');
        setStatus(`风场 ${fid} 近 30 天未查到可用机组，请尝试调整日期`, 'err');
      }
      renderFarmSelect(fid);
    } catch (err) {
      if (seq !== wtQuerySeq) return;
      const fallbackWts = farm && Array.isArray(farm.turbines) ? farm.turbines : [];
      renderWtSelect(fallbackWts);
      setHint(wtHintEl, '查询机组失败：' + err.message + '（可手动输入或点 ↻ 重试）', 'is-err');
      setStatus('查询风场机组失败：' + err.message, 'err');
    } finally {
      if (seq === wtQuerySeq) {
        if (selWt) selWt.disabled = false;
        if (btnRefreshWts) btnRefreshWts.disabled = false;
      }
    }
  }

  function handleFarmSelected(fid, isManual) {
    wtQuerySeq++; // 作废上一次未完成的机组查询
    clearHoursBox();
    farmManualMode = !!isManual;
    if (inpFarm) inpFarm.hidden = !farmManualMode;
    if (selWt) selWt.disabled = false;
    if (btnRefreshWts) btnRefreshWts.disabled = false;

    // 切换风场时退出机组手动模式，优先展示该风场机组下拉
    wtManualMode = false;
    if (inpWt) {
      inpWt.hidden = true;
      inpWt.value = '';
    }

    activeFarmId = fid;
    if (!fid) {
      renderWtSelect([], '-- 请先选择风场 --');
      setHint(wtHintEl, '选定风场后自动加载该风场机组列表');
      return;
    }

    const farm = farmsMap.get(fid);
    const cachedWts = farm && Array.isArray(farm.turbines) ? farm.turbines : [];
    if (cachedWts.length) {
      renderWtSelect(cachedWts);
      renderWtHintWithLatest(`已加载 ${cachedWts.length} 台机组（点右上 ↻ 可查近期有数据）`, farm.latestDay || '');
      const curWt = getSelectedWtId();
      setStatus(`已选风场 ${fid}` + (curWt ? ` · 默认机组 ${curWt}` : '') + '，可继续切换风场或点「🔎 查询可用小时」', 'ok');
    } else {
      // showFarmNums 未带回该风场机组列表 → 自动调用 completeness 查询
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
      if (!farmManualMode) return;
      handleFarmSelected(extractFarmId(inpFarm.value), true);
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
        if (fid && wid) {
          setStatus(`已选 ${fid} / 机组 ${wid}（仍可随时切换风场）`);
        }
      }
    });
  }

  if (btnRefreshWts) {
    btnRefreshWts.addEventListener('click', () => {
      const fid = getSelectedFarmId();
      if (!fid) {
        setStatus('请先选择或输入风场编号', 'err');
        return;
      }
      if (!getUid(false)) return;
      wtManualMode = false;
      if (inpWt) inpWt.hidden = true;
      queryTurbinesByCompleteness(fid, true);
    });
  }

  function setBusy(on) {
    busy = !!on;
    [btnLoadFarms, btnQueryHours, btnFetchManual, btnFetchBatch, btnFetchName].forEach((b) => {
      if (b) b.disabled = busy;
    });
    if (!busy && btnFetchBatch) btnFetchBatch.disabled = selectedHours.size === 0;
  }

  async function loadFarms(autoTriggered) {
    const uid = getUid(!!autoTriggered);
    if (!uid || busy) return;
    setBusy(true);
    setStatus('正在校验工号并拉取风场与机组清单…');
    try {
      const resp = await apiWithTimeout('/api/hf/farms', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ userId: uid }),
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
      setStatus(
        farmsOrder.length
          ? `工号 ${uid} 校验成功，共 ${farmsOrder.length} 个可访问风场，请选择风场自动加载机组`
          : `工号 ${uid} 校验成功，但未返回任何可访问风场`,
        farmsOrder.length ? 'ok' : 'err',
      );
      if (keepFid) {
        const f = farmsMap.get(keepFid);
        if (f.turbines.length) renderWtSelect(f.turbines, undefined, getSelectedWtId());
      }
    } catch (err) {
      if (farmStatEl) farmStatEl.textContent = '加载失败';
      setStatus('加载风场失败：' + err.message, 'err');
      if (!autoTriggered) toast('HF 加载风场失败：' + err.message, true);
    } finally {
      setBusy(false);
    }
  }
  if (btnLoadFarms) btnLoadFarms.addEventListener('click', () => loadFarms(false));
  if (inpUid) {
    inpUid.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        loadFarms(false);
      }
    });
  }

  function updateBatchBtn() {
    const n = selectedHours.size;
    if (batchCntEl) batchCntEl.textContent = String(n);
    if (btnFetchBatch) btnFetchBatch.disabled = busy || n === 0;
  }

  async function queryAvailableHours() {
    const uid = getUid();
    if (!uid || busy) return;
    const farmId = getSelectedFarmId();
    const wtId = getSelectedWtId();
    const dayStr = inpDay ? inpDay.value : '';
    if (!farmId || !wtId || !dayStr) {
      setStatus('请先选择风场、机组和日期', 'err');
      return;
    }
    // 默认查询所选日期前后共 7 天（<= 7 天限制）
    const d0 = new Date(dayStr + 'T00:00:00');
    const dStart = new Date(d0.getTime() - 3 * 86400 * 1000);
    const dEnd = new Date(d0.getTime() + 3 * 86400 * 1000);
    const today = new Date();
    const endClamped = dEnd > today ? today : dEnd;

    setBusy(true);
    setStatus(`正在查询 ${farmId} 机组 ${wtId} 在 ${fmtDate(dStart)} ~ ${fmtDate(endClamped)} 的可用小时…`);
    try {
      const resp = await apiWithTimeout('/api/hf/hours', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          userId: uid,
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
      if (hoursTitle) hoursTitle.textContent = `可用小时（${resp.farmId} / 机组 ${resp.wtId}，共 ${resp.total || 0} 小时 · 单击勾选批量下载，双击回填）`;
      if (!hoursList) return;
      if (!days.length) {
        hoursList.innerHTML = '<div class="hf-hint">该时间窗内未查到可用高频数据小时</div>';
        setStatus('未查到可用高频小时数据（可更换日期或点右上「↻ 查机组」查看最新数据日期）', 'err');
        updateBatchBtn();
        return;
      }
      const frag = document.createDocumentFragment();
      days.forEach((ds) => {
        const row = document.createElement('div');
        row.className = 'hf-day-row';
        const lbl = document.createElement('span');
        lbl.className = 'hf-day-lbl ol-mono';
        lbl.textContent = ds;
        row.appendChild(lbl);
        const chips = document.createElement('div');
        chips.className = 'hf-hr-chips';
        (byDay[ds] || []).forEach((hh) => {
          const hKey = `${ds}|${hh}`;
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'pill hf-hr-chip';
          btn.textContent = hh + '时';
          btn.title = '单击勾选批量下载，双击填入上方日期与小时';
          btn.addEventListener('click', () => {
            if (selectedHours.has(hKey)) {
              selectedHours.delete(hKey);
              btn.classList.remove('active');
            } else {
              selectedHours.add(hKey);
              btn.classList.add('active');
            }
            updateBatchBtn();
          });
          btn.addEventListener('dblclick', () => {
            if (inpDay) inpDay.value = ds;
            if (selHour) selHour.value = hh;
          });
          chips.appendChild(btn);
        });
        row.appendChild(chips);
        frag.appendChild(row);
      });
      hoursList.replaceChildren(frag);
      updateBatchBtn();
      setStatus(`查询完成：共找到 ${resp.total || 0} 个可用小时`, 'ok');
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

  function renderResults(resp) {
    if (!resultsEl) return;
    const files = Array.isArray(resp.files) ? resp.files : [];
    const errs = Array.isArray(resp.errors) ? resp.errors : [];
    if (!files.length && !errs.length) {
      resultsEl.hidden = true;
      return;
    }
    const items = [];
    files.forEach((f) => {
      const card = document.createElement('div');
      card.className = 'hf-res-item';
      const tags = [];
      tags.push(f.mode === 'new' ? '新链路' : '旧链路');
      tags.push(fmtBytes(f.fileSize));
      if (f.cached) tags.push('命中本地缓存');
      if (f.mode === 'new') tags.push(f.cleaned ? '已清理网关临时文件' : '网关清理待确认');
      card.innerHTML = `<div class="hf-res-main">`
        + `<div class="hf-res-name ol-mono">${esc(f.filename)}</div>`
        + `<div class="hf-res-meta">${esc(tags.join(' · '))}</div>`
        + `</div>`;
      const dl = document.createElement('a');
      dl.className = 'btn primary tiny';
      dl.href = f.downloadUrl;
      dl.download = f.filename;
      dl.textContent = '⬇ 保存到电脑';
      card.appendChild(dl);
      items.push(card);
    });
    errs.forEach((em) => {
      const div = document.createElement('div');
      div.className = 'hf-res-err';
      div.textContent = '⚠ ' + em;
      items.push(div);
    });
    if (!resp.parquetEngine && files.length) {
      const note = document.createElement('div');
      note.className = 'hf-hint';
      note.textContent = '提示：当前后端环境未安装 pyarrow/pandas，已缓存并可下载 .parquet 文件到电脑使用外部工具解析。';
      items.push(note);
    }
    resultsEl.replaceChildren(...items);
    resultsEl.hidden = false;
  }

  async function runFetch(payload, labelDesc) {
    if (busy) return;
    setBusy(true);
    setStatus(`正在获取高频文件（${labelDesc}），HDFS 备文件可能需要数秒至数十秒…`);
    try {
      const resp = await apiWithTimeout('/api/hf/fetch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }, 240000);
      renderResults(resp);
      const cnt = (resp.files || []).length;
      const errCnt = (resp.errors || []).length;
      setStatus(
        errCnt
          ? `完成：成功 ${cnt} 个，失败 ${errCnt} 个（详情见下方）`
          : `获取成功：共 ${cnt} 个高频文件（可点击「保存到电脑」或前往「本地已缓存」查看）`,
        cnt ? 'ok' : 'err',
      );
      if (cnt) toast(`已获取 ${cnt} 个 HF 文件`);
      refreshCache(true);
    } catch (err) {
      let msg = err.message || String(err);
      if (/HTTP 500|未获取到高频文件/.test(msg) && !/新链路/.test(msg)) {
        msg += '（建议：先点「🔎 查询可用小时」确认有数据，或切换为「新链路 (整时推荐)」重试）';
      }
      setStatus('获取高频文件失败：' + msg, 'err');
      toast('HF 获取失败：' + msg, true);
    } finally {
      setBusy(false);
    }
  }

  if (paneManual) {
    paneManual.addEventListener('submit', (e) => {
      e.preventDefault();
      const uid = getUid();
      if (!uid) return;
      const farmId = getSelectedFarmId();
      const wtId = getSelectedWtId();
      const day = inpDay ? inpDay.value : '';
      const hour = selHour ? selHour.value : '';
      const rangeVal = (selRange && !selRange.disabled) ? selRange.value : '';
      if (!farmId) {
        setStatus('请先选择或输入风场编号', 'err');
        return;
      }
      if (!wtId) {
        setStatus('请先选择或输入机组编号', 'err');
        return;
      }
      if (!day) {
        setStatus('请选择日期', 'err');
        return;
      }
      runFetch({
        userId: uid,
        mode: hfMode,
        farmId,
        wtId,
        day,
        hour,
        rangeIdx: rangeVal === '' ? null : parseInt(rangeVal, 10),
      }, `${farmId} / ${wtId} / ${day} ${hour}时`);
    });
  }

  if (btnFetchBatch) {
    btnFetchBatch.addEventListener('click', () => {
      const uid = getUid();
      if (!uid || !selectedHours.size) return;
      const farmId = getSelectedFarmId();
      const wtId = getSelectedWtId();
      if (!farmId || !wtId) {
        setStatus('请先确认风场与机组编号', 'err');
        return;
      }
      const hours = Array.from(selectedHours).sort().map((k) => {
        const [day, hour] = k.split('|');
        return { day, hour };
      });
      runFetch({ userId: uid, mode: hfMode, farmId, wtId, hours }, `批量 ${hours.length} 个小时`);
    });
  }

  // 文件名实时解析预览
  function updateFilenamePreview() {
    if (!inpFilename || !parsePreview) return;
    const txt = inpFilename.value.trim();
    if (!txt) {
      parsePreview.innerHTML = '支持 10 分钟段 <code>F278H07_202605151230</code> 与整小时 <code>F278H07_20260515_12.parquet</code> 格式，输入后自动解析预览。';
      return;
    }
    const m10 = txt.match(/(F\d+)(H\d+)_(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})/i);
    if (m10) {
      const farm = m10[1].toUpperCase();
      const wt = m10[2].slice(1).padStart(3, '0');
      const day = `${m10[3]}-${m10[4]}-${m10[5]}`;
      const hh = m10[6];
      const mm = m10[7];
      parsePreview.innerHTML = `✅ 已识别 10 分钟段：风场 <b>${esc(farm)}</b> · 机组 <b>${esc(wt)}</b> · 日期 <b>${day}</b> · <b>${hh}:${mm}</b> 起 10 分钟`
        + (hfMode === 'new' ? '（当前为新链路，将自动拉取对应整小时）' : '');
      return;
    }
    const mh = txt.match(/(F\d+)(H\d+)_(\d{4})(\d{2})(\d{2})_(\d{2})/i);
    if (mh) {
      const farm = mh[1].toUpperCase();
      const wt = mh[2].slice(1).padStart(3, '0');
      const day = `${mh[3]}-${mh[4]}-${mh[5]}`;
      const hh = mh[6];
      parsePreview.innerHTML = `✅ 已识别整小时：风场 <b>${esc(farm)}</b> · 机组 <b>${esc(wt)}</b> · 日期 <b>${day}</b> · <b>${hh}:00 ~ ${String((parseInt(hh, 10) + 1) % 24).padStart(2, '0')}:00</b>`;
      return;
    }
    parsePreview.innerHTML = '⚠ 暂未识别格式，示例：<code>F278H07_202605151230</code> 或 <code>F278H07_20260515_12.parquet</code>';
  }
  if (inpFilename) inpFilename.addEventListener('input', updateFilenamePreview);

  if (paneFilename) {
    paneFilename.addEventListener('submit', (e) => {
      e.preventDefault();
      const uid = getUid();
      if (!uid) return;
      const fn = (inpFilename && inpFilename.value || '').trim();
      if (!fn) { setStatus('请输入高频文件名', 'err'); return; }
      runFetch({ userId: uid, mode: hfMode, filename: fn }, fn);
    });
  }

  async function refreshCache(silent) {
    const tb = cacheTable && cacheTable.querySelector('tbody');
    try {
      const resp = await apiWithTimeout('/api/hf/cache', {}, 15000);
      const files = Array.isArray(resp.files) ? resp.files : [];
      if (cacheCntEl) cacheCntEl.textContent = String(files.length);
      if (!tb) return;
      if (!files.length) {
        tb.innerHTML = '<tr><td colspan="5" class="ol-empty-cell">暂无本地缓存的 HF 文件</td></tr>';
        return;
      }
      tb.replaceChildren(...files.map((f) => {
        const tr = document.createElement('tr');
        tr.innerHTML = `<td class="ol-mono">${esc(f.farmId)}</td>`
          + `<td class="ol-mono">${esc(f.filename)}</td>`
          + `<td class="ol-mono">${esc(fmtBytes(f.fileSize))}</td>`
          + `<td class="ol-mono">${esc(f.mtime)}</td>`
          + `<td style="text-align:center"><a class="btn tiny primary" href="${esc(f.downloadUrl)}" download="${esc(f.filename)}">⬇ 下载</a></td>`;
        return tr;
      }));
    } catch (err) {
      if (!silent) toast('刷新 HF 缓存失败：' + err.message, true);
    }
  }
  if (btnRefreshCache) btnRefreshCache.addEventListener('click', () => refreshCache(false));

  btnOpen.addEventListener('click', () => {
    if (typeof closeAllPopovers === 'function') closeAllPopovers();
    openDialogById('hfModal');
    refreshCache(true);
    // 若本地已保存 8 位工号且尚未加载风场，打开弹窗即自动拉取风场列表
    if (!farmsOrder.length && getUid(true)) {
      loadFarms(true);
    }
  });
})();
