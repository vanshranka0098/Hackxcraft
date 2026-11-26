const { spawn, exec } = require('child_process');
const path = require('path');
const http = require('http');

const REPO_ROOT = path.resolve(__dirname, '..');
const BACKEND_DIR = path.join(REPO_ROOT, 'backend');
const DASHBOARD_DIR = path.join(REPO_ROOT, 'frontend', 'dashboard');

console.log('====================================================');
console.log('  🚀 MargDarshak Full-Stack Development Launcher');
console.log('====================================================\n');

// 1. Launch FastAPI Central Backend (port 8000)
console.log('📦 Starting Central Backend API (FastAPI on http://localhost:8000)...');
const isWin = process.platform === 'win32';
const backendCmd = 'python';
const backendArgs = ['-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', '8000'];

const backendProc = spawn(backendCmd, backendArgs, {
  cwd: BACKEND_DIR,
  stdio: 'inherit',
  shell: isWin,
});

// 2. Launch Next.js Municipal Dashboard (port 3000)
console.log('🎨 Starting Next.js Municipal Dashboard on http://localhost:3000...');
const pnpmCmd = isWin ? 'pnpm.cmd' : 'pnpm';
const dashboardProc = spawn(pnpmCmd, ['dev'], {
  cwd: DASHBOARD_DIR,
  stdio: 'inherit',
  shell: isWin,
});

// 3. Poll http://localhost:3000 and auto-open default browser
let browserOpened = false;
function pollAndOpenBrowser() {
  if (browserOpened) return;
  const req = http.get('http://localhost:3000', (res) => {
    if (res.statusCode >= 200 && res.statusCode < 400) {
      browserOpened = true;
      console.log('\n✨ Next.js Dashboard is READY! Opening http://localhost:3000 in browser...\n');
      const openCmd = isWin ? 'start http://localhost:3000' : 'open http://localhost:3000';
      exec(openCmd);
    } else {
      setTimeout(pollAndOpenBrowser, 1000);
    }
  });
  req.on('error', () => {
    setTimeout(pollAndOpenBrowser, 1000);
  });
}

// Start polling after 2 seconds
setTimeout(pollAndOpenBrowser, 2000);

// 4. Graceful shutdown of both child processes on Ctrl+C
function cleanup() {
  console.log('\n🛑 Shutting down MargDarshak services...');
  if (backendProc && !backendProc.killed) {
    if (isWin) {
      exec(`taskkill /pid ${backendProc.pid} /T /F`);
    } else {
      backendProc.kill();
    }
  }
  if (dashboardProc && !dashboardProc.killed) {
    if (isWin) {
      exec(`taskkill /pid ${dashboardProc.pid} /T /F`);
    } else {
      dashboardProc.kill();
    }
  }
  process.exit(0);
}

process.on('SIGINT', cleanup);
process.on('SIGTERM', cleanup);
