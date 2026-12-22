'use strict';

/* ============================================================
   高频文件 (HF .parquet) 获取界面 (hf.js)
   - 支持 8 位工号持久化与 showFarmNums 风场/机组联动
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
  const inpFarm = $('hfFarmInput');
  const dlFarms = $('hfFarmList');
  const inpWt = $('hfWtInput');
  const dlWts = $('hfWtList');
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
  const MODE_STORAGE_KEY = 'spot_hf_mode_v1';
  const farmsMap = new Map(); // farmId -> {farmId, label, turbines}
  const selectedHours = new Set(); // "YYYY-MM-DD|HH"
  let hfMode = 'legacy';
  let isFullscreen = false;
  let busy = false;
  let lastParsedName = null;

  // 初始化小时下拉 00~23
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
    const d = new Date();
    inpDay.value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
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

  function getUid() {
    const uid = (inpUid && inpUid.value || '').trim();
    if (!/^\d{8}$/.test(uid)) {
      setStatus('请输入 8 位纯数字工号（如 12601305）', 'err');
      if (inpUid) inpUid.focus();
      return null;
    }
    try { localStorage.setItem(UID_STORAGE_KEY, uid); } catch (e) {}
    return uid;
  }

  function extractFarmId(text) {
    return String(text || '').trim().split('_', 1)[0].trim().toUpperCase();
  }

  function syncTurbineDatalist() {
    if (!dlWts) return;
    const fid = extractFarmId(inpFarm ? inpFarm.value : '');
    const farm = farmsMap.get(fid);
    const wts = farm && Array.isArray(farm.turbines) ? farm.turbines : [];
    dlWts.replaceChildren(...wts.map((w) => new Option(w, w)));
    if (wts.length && inpWt && !inpWt.value.trim()) inpWt.value = wts[0];
  }
  if (inpFarm) {
    inpFarm.addEventListener('input', syncTurbineDatalist);
    inpFarm.addEventListener('change', syncTurbineDatalist);
  }

  function setBusy(on) {
    busy = !!on;
    [btnLoadFarms, btnQueryHours, btnFetchManual, btnFetchBatch, btnFetchName].forEach((b) => {
      if (b) b.disabled = busy;
    });
    if (!busy && btnFetchBatch) btnFetchBatch.disabled = selectedHours.size === 0;
  }

  async function loadFarms() {
    const uid = getUid();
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
      const farms = Array.isArray(resp.farms) ? resp.farms : [];
      const opts = [];
      farms.forEach((f) => {
        if (!f || !f.farmId) return;
        farmsMap.set(f.farmId, f);
        opts.push(new Option(f.label || f.farmId, f.label || f.farmId));
      });
      if (dlFarms) dlFarms.replaceChildren(...opts);
      if (farmStatEl) farmStatEl.textContent = `已加载 ${farms.length} 个风场`;
      setStatus(`工号 ${uid} 校验成功，共 ${farms.length} 个可访问风场`, 'ok');
      syncTurbineDatalist();
    } catch (err) {
      if (farmStatEl) farmStatEl.textContent = '加载失败';
      setStatus('加载风场失败：' + err.message, 'err');
      toast('HF 加载风场失败：' + err.message, true);
    } finally {
      setBusy(false);
    }
  }
  if (btnLoadFarms) btnLoadFarms.addEventListener('click', loadFarms);

  function updateBatchBtn() {
    const n = selectedHours.size;
    if (batchCntEl) batchCntEl.textContent = String(n);
    if (btnFetchBatch) btnFetchBatch.disabled = busy || n === 0;
  }

  async function queryAvailableHours() {
    const uid = getUid();
    if (!uid || busy) return;
    const farmId = extractFarmId(inpFarm ? inpFarm.value : '');
    const wtId = (inpWt && inpWt.value || '').trim();
    const dayStr = inpDay ? inpDay.value : '';
    if (!farmId || !wtId || !dayStr) {
      setStatus('请先填写风场、机组编号和日期', 'err');
      return;
    }
    // 默认查询所选日期前后共 7 天（<= 7 天限制）
    const d0 = new Date(dayStr + 'T00:00:00');
    const fmtD = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
    const dStart = new Date(d0.getTime() - 3 * 86400 * 1000);
    const dEnd = new Date(d0.getTime() + 3 * 86400 * 1000);
    const today = new Date();
    const endClamped = dEnd > today ? today : dEnd;

    setBusy(true);
    setStatus(`正在查询 ${farmId} 机组 ${wtId} 在 ${fmtD(dStart)} ~ ${fmtD(endClamped)} 的可用小时…`);
    try {
      const resp = await apiWithTimeout('/api/hf/hours', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          userId: uid,
          farmId,
          wtId,
          startDate: fmtD(dStart),
          endDate: fmtD(endClamped),
        }),
      }, 30000);
      selectedHours.clear();
      const byDay = resp.byDay || {};
      const days = Object.keys(byDay).sort();
      if (hoursBox) hoursBox.hidden = false;
      if (hoursTitle) hoursTitle.textContent = `可用小时（${resp.farmId} / 机组 ${resp.wtId}，共 ${resp.total || 0} 小时 · 点击勾选批量下载，双击回填）`;
      if (!hoursList) return;
      if (!days.length) {
        hoursList.innerHTML = '<div class="hf-hint">该时间窗内未查到可用高频数据小时</div>';
        setStatus('未查到可用高频小时数据', 'err');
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
      setStatus('获取高频文件失败：' + err.message, 'err');
      toast('HF 获取失败：' + err.message, true);
    } finally {
      setBusy(false);
    }
  }

  if (paneManual) {
    paneManual.addEventListener('submit', (e) => {
      e.preventDefault();
      const uid = getUid();
      if (!uid) return;
      const farmId = extractFarmId(inpFarm ? inpFarm.value : '');
      const wtId = (inpWt && inpWt.value || '').trim();
      const day = inpDay ? inpDay.value : '';
      const hour = selHour ? selHour.value : '';
      const rangeVal = (selRange && !selRange.disabled) ? selRange.value : '';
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
      const farmId = extractFarmId(inpFarm ? inpFarm.value : '');
      const wtId = (inpWt && inpWt.value || '').trim();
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
    lastParsedName = null;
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
      lastParsedName = { farm, wt, day, hh, mm, kind: '10m' };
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
      lastParsedName = { farm, wt, day, hh, kind: '1h' };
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
  });
})();
