const { app, BrowserWindow, dialog, Menu } = require('electron');

// 仅在远程桌面（RDP）或显式指定 SPOT_DISABLE_GPU=1 时禁用 GPU，本地物理桌面保留硬件加速以支持 Plotly WebGL
app.commandLine.appendSwitch('no-sandbox');
if (process.env.SPOT_DISABLE_GPU === '1' || /^RDP-/i.test(process.env.SESSIONNAME || '')) {
  app.commandLine.appendSwitch('disable-gpu');
}

const { spawn, execFileSync } = require('child_process');
const net = require('net');
const http = require('http');
const path = require('path');
const fs = require('fs');

let sidecar = null;
let mainWindow = null;
let sidecarLog = '';
let startupTimer = null;

// 标题里的版本号 / 提交号不写死，启动时从 sidecar 的 /api/health 取，
// 保证与网页徽标、PySide6 桌面版同源（都来自 src/paths.py）；离线兜底读取 package.json。
const APP_TITLE_CORE = 'SPOT — SEW Pitch-buffer Observation Tool';
const PKG_VERSION = (() => {
  try {
    const v = require('./package.json').version;
    return v ? ' v' + String(v).replace(/^[vV]/, '') : '';
  } catch (_err) {
    return '';
  }
})();
const APP_TITLE_FALLBACK = APP_TITLE_CORE + PKG_VERSION + ' — Electron 版';
const LOG_FILE = process.env.PITCH_ELECTRON_LOG ||
  path.join(app.getPath('userData'), 'launch.log');

function composeTitle(info) {
  const ver = (info && info.version) ? String(info.version).trim() : '';
  const commit = (info && info.commit) ? String(info.commit).trim() : '';
  let tail = '';
  if (ver && commit) tail = ' ' + ver + ' (' + commit + ')';
  else if (ver) tail = ' ' + ver;
  else if (commit) tail = ' ' + commit;
  return APP_TITLE_CORE + tail + ' — Electron 版';
}

function logLine(message) {
  const line = '[' + new Date().toISOString() + '] ' + message + '\n';
  try {
    fs.appendFileSync(LOG_FILE, line);
  } catch (_error) {
    /* ignore logging failures */
  }
}

try {
  fs.writeFileSync(LOG_FILE, '');
} catch (_error) {
  /* ignore */
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function healthCheck(port) {
  return new Promise((resolve) => {
    const request = http.get({
      host: '127.0.0.1',
      port: port,
      path: '/api/health',
      timeout: 1000,
    }, (response) => {
      response.resume();
      logLine('health response status=' + response.statusCode);
      resolve(response.statusCode === 200);
    });
    request.on('timeout', () => {
      logLine('health request timeout');
      request.destroy();
      resolve(false);
    });
    request.on('error', (error) => {
      logLine('health request error: ' + (error.code || '') + ' ' + error.message);
      resolve(false);
    });
  });
}

// 取 /api/health 的 JSON（版本号 / 提交号），失败时返回 null 不影响启动
function fetchHealthJson(port) {
  return new Promise((resolve) => {
    const request = http.get({
      host: '127.0.0.1',
      port: port,
      path: '/api/health',
      timeout: 2000,
    }, (response) => {
      if (response.statusCode !== 200) {
        response.resume();
        resolve(null);
        return;
      }
      let raw = '';
      response.setEncoding('utf8');
      response.on('data', (chunk) => { raw += chunk; });
      response.on('end', () => {
        try {
          resolve(JSON.parse(raw));
        } catch (_error) {
          resolve(null);
        }
      });
    });
    request.on('timeout', () => {
      request.destroy();
      resolve(null);
    });
    request.on('error', () => resolve(null));
  });
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const address = server.address();
      const port = address && address.port;
      server.close(() => resolve(port));
    });
  });
}

function sidecarPath() {
  if (process.env.PITCH_ELECTRON_SIDECAR) {
    return process.env.PITCH_ELECTRON_SIDECAR;
  }
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'sidecar', 'spot-sidecar.exe');
  }
  const onedirExe = path.join(__dirname, '..', 'build', 'spot-sidecar-dist', 'spot-sidecar', 'spot-sidecar.exe');
  if (fs.existsSync(onedirExe)) {
    return onedirExe;
  }
  const legacyExe = path.join(__dirname, '..', 'dist', 'spot-sidecar', 'spot-sidecar.exe');
  if (fs.existsSync(legacyExe)) {
    return legacyExe;
  }
  return path.join(__dirname, '..', 'dist', 'spot-sidecar.exe');
}

// 窗口图标：开发模式取仓库 resources/icons，安装版取 sidecar 内随包资源
function appIconPath() {
  const dev = path.join(__dirname, '..', 'resources', 'icons', 'SPOT.ico');
  if (fs.existsSync(dev)) {
    return dev;
  }
  const packed = path.join(process.resourcesPath || '', 'sidecar', '_internal',
    'resources', 'icons', 'SPOT.ico');
  return fs.existsSync(packed) ? packed : undefined;
}

const SIDECAR_LOG_MAX_CHARS = 65536;
function appendSidecarLog(text) {
  if (!text) return;
  sidecarLog += text;
  if (sidecarLog.length > SIDECAR_LOG_MAX_CHARS) {
    sidecarLog = sidecarLog.slice(-SIDECAR_LOG_MAX_CHARS);
  }
}

function startSidecar() {
  const exe = sidecarPath();
  if (!fs.existsSync(exe)) {
    return Promise.reject(new Error('找不到 Python sidecar:\n' + exe + '\n请先运行 sidecar 打包。'));
  }

  sidecarLog = '';
  logLine('spawning sidecar: ' + exe + ' --port 0');
  sidecar = spawn(exe, ['--port', '0'], {
    cwd: path.dirname(exe),
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  return new Promise((resolve, reject) => {
    let resolved = false;
    let stdoutBuf = '';
    const portTimer = setTimeout(() => {
      if (!resolved) {
        resolved = true;
        reject(new Error('等待 Python sidecar 分配端口超时。\n\n' + sidecarLog.slice(-4000)));
      }
    }, 20000);

    sidecar.stdout.on('data', (chunk) => {
      const text = chunk.toString();
      appendSidecarLog(text);
      logLine('sidecar stdout: ' + text.trim());
      if (!resolved) {
        stdoutBuf += text;
        const m = stdoutBuf.match(/SIDECAR_PORT=(\d+)/);
        if (m) {
          const p = parseInt(m[1], 10);
          if (p > 0 && p < 65536) {
            resolved = true;
            clearTimeout(portTimer);
            resolve(p);
          }
        }
      }
    });
    sidecar.stderr.on('data', (chunk) => {
      const text = chunk.toString();
      appendSidecarLog(text);
      logLine('sidecar stderr: ' + text.trim());
    });
    sidecar.on('error', (error) => {
      logLine('sidecar error: ' + error.message);
      if (!resolved) {
        resolved = true;
        clearTimeout(portTimer);
        reject(error);
      }
    });
    sidecar.on('exit', (code, signal) => {
      logLine('sidecar exited: code=' + code + ' signal=' + signal);
      sidecar = null;
      if (!resolved) {
        resolved = true;
        clearTimeout(portTimer);
        reject(new Error('Python sidecar 提前退出 (code=' + code + ', signal=' + signal + ')。\n\n' + sidecarLog.slice(-4000)));
      } else if (!app.isQuitting) {
        dialog.showErrorBox(
          'Python 后端已退出',
          '退出码: ' + code + ' / 信号: ' + signal + '\n\n' + sidecarLog.slice(-4000)
        );
      }
    });
  });
}

async function waitHealth(port, timeoutMs = 30000) {
  const started = Date.now();
  let lastError = null;
  let attempt = 0;
  while (Date.now() - started < timeoutMs) {
    if (!sidecar) {
      throw new Error('Python sidecar 提前退出。\n\n' + sidecarLog.slice(-4000));
    }
    try {
      if (attempt % 5 === 0) {
        logLine('health attempt ' + attempt + ' for port ' + port);
      }
      const ok = await healthCheck(port);
      if (ok) {
        logLine('health ok after ' + attempt + ' attempts');
        return;
      }
      logLine('health attempt ' + attempt + ' failed');
    } catch (error) {
      lastError = error;
      if (attempt % 5 === 0) {
        logLine('health error: ' + error.message);
      }
    }
    attempt += 1;
    await delay(200);
  }
  throw new Error(
    '等待 Python 后端超时。' +
    (lastError ? '\n' + lastError.message : '') +
    '\n\n' + sidecarLog.slice(-4000)
  );
}

function createWindow(port, title) {
  logLine('createWindow start, port=' + port + ' title=' + title);
  mainWindow = new BrowserWindow({
    title: title || APP_TITLE_FALLBACK,
    icon: appIconPath(),
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 680,
    backgroundColor: '#e9eef5',
    show: true,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      spellcheck: false,
    },
  });

  mainWindow.setMenu(null);
  mainWindow.loadURL('http://127.0.0.1:' + port + '/');

  // 网页会把 document.title 设成固定的产品名，不拦的话窗口标题里的
  // 版本号 / 提交号会在页面加载后被覆盖掉。/config 是另开的新窗口，不受影响。
  mainWindow.on('page-title-updated', (event) => {
    event.preventDefault();
  });

  mainWindow.webContents.on('did-fail-load', (_event, code, description) => {
    dialog.showErrorBox('页面加载失败', code + ': ' + description);
  });

  // 记录页面加载后的真实窗口标题，便于确认没被网页 <title> 顶掉
  mainWindow.webContents.on('did-finish-load', () => {
    logLine('page loaded, window title now: ' + mainWindow.getTitle());
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

function stopSidecar() {
  if (startupTimer) {
    clearTimeout(startupTimer);
    startupTimer = null;
  }
  if (sidecar && !sidecar.killed) {
    if (process.platform === 'win32' && sidecar.pid) {
      try {
        execFileSync('taskkill', ['/PID', String(sidecar.pid), '/T', '/F'], {
          windowsHide: true,
          stdio: 'ignore',
        });
      } catch (_error) {
        try { sidecar.kill(); } catch (_err2) {}
      }
    } else {
      sidecar.kill();
    }
  }
  sidecar = null;
}

async function bootstrap() {
  try {
    logLine('bootstrap start');
    Menu.setApplicationMenu(null);
    const port = await startSidecar();
    logLine('sidecar bound port: ' + port);
    await waitHealth(port);
    const health = await fetchHealthJson(port);
    logLine('health info: version=' + (health && health.version) +
      ' commit=' + (health && health.commit));
    const title = composeTitle(health);
    logLine('window title: ' + title);
    createWindow(port, title);
  } catch (error) {
    const message = error && error.message ? error.message : String(error);
    logLine('bootstrap error: ' + message);
    dialog.showErrorBox('启动失败', message);
    app.quit();
  }
}

app.on('before-quit', () => {
  app.isQuitting = true;
  stopSidecar();
});

app.on('window-all-closed', () => {
  app.quit();
});

logLine('module loaded, isReady=' + app.isReady());
if (app.isReady()) {
  bootstrap();
} else {
  app.on('ready', bootstrap);
}
