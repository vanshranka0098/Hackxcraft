const { spawn, exec, execFileSync } = require('child_process');
const path = require('path');
const http = require('http');

const fs = require('fs');

const REPO_ROOT = path.resolve(__dirname, '..');
const BACKEND_DIR = path.join(REPO_ROOT, 'backend');
const DASHBOARD_DIR = path.join(REPO_ROOT, 'frontend', 'dashboard');
const EDGE_DIR = path.join(REPO_ROOT, 'edge-ai');

console.log('====================================================');
console.log('  🚀 MargDarshak Full-Stack Development Launcher');
console.log('====================================================\n');

const isWin = process.platform === 'win32';

// 1. Launch FastAPI Central Backend (port 8000)
console.log('📦 Starting Central Backend API (FastAPI on http://localhost:8000)...');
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

// 3. Launch Edge AI Sensing Unit + Diagnostic Admin Panel (port 8088)
console.log('🧠 Starting Edge AI Unit + Diagnostic Admin HUD on http://localhost:8088...');
const defaultYoloEnvPython = 'C:\\Users\\vansh\\Desktop\\yolo_env\\Scripts\\python.exe';
const edgeCmd =
  process.env.EDGE_AI_PYTHON ||
  (fs.existsSync(defaultYoloEnvPython) ? defaultYoloEnvPython : 'python');
const cameraSource = process.env.EDGE_AI_CAMERA_SOURCE || '2';
const syncUrl = process.env.EDGE_AI_SYNC_URL || 'http://localhost:8000/api/v1/events/batch';

try {
  execFileSync(
    edgeCmd,
    ['-c', 'import torch; assert torch.cuda.is_available(), "CUDA is not available"'],
    { stdio: 'pipe' }
  );
  console.log(`✅ CUDA verified for Edge AI interpreter: ${edgeCmd}`);
} catch (err) {
  console.error(`❌ Edge AI CUDA check failed for '${edgeCmd}': ${err.message}`);
  process.exit(1);
}

const edgeArgs = [
  'main.py',
  '--admin',
  '--admin-port',
  '8088',
  '--camera-source',
  cameraSource,
  '--device',
  'auto',
  '--sync-enabled',
  '--sync-url',
  syncUrl,
];
const trainedModelFlags = [
  ['--pothole-model', path.join(REPO_ROOT, 'projects', 'pothole-computer-vision', 'best.pt')],
  ['--infra-model', path.join(REPO_ROOT, 'models', 'signboard_yolov8n_v2.pt')],
  ['--zebra-model', path.join(REPO_ROOT, 'annotation-studio', 'models', 'zebra_crossing', 'best.pt')],
  ['--footpath-model', path.join(EDGE_DIR, 'models', 'pretrained', 'footpath-yolo11s-seg-v1.0.pt')],
];
for (const [flag, modelPath] of trainedModelFlags) {
  if (!fs.existsSync(modelPath)) {
    console.error(`❌ Required trained model missing for ${flag}: ${modelPath}`);
    process.exit(1);
  }
  edgeArgs.push(flag, modelPath);
}

const edgeProc = spawn(edgeCmd, edgeArgs, {
  cwd: EDGE_DIR,
  env: { ...process.env, PYTHONPATH: EDGE_DIR },
  stdio: 'inherit',
  shell: false,
});

// 4. Poll http://localhost:3000 and auto-open default browser for both portals
let browserOpened = false;
function pollAndOpenBrowser() {
  if (browserOpened) return;
  const req = http.get('http://localhost:3000', (res) => {
    if (res.statusCode >= 200 && res.statusCode < 400) {
      browserOpened = true;
      console.log('\n✨ MargDarshak Full-Stack Suite is READY!');
      console.log('   👉 Municipal Command Dashboard: http://localhost:3000');
      console.log('   👉 Edge AI Diagnostic Admin HUD: http://localhost:8088\n');
      const openCmd = isWin
        ? 'start http://localhost:3000 && timeout /t 1 >nul && start http://localhost:8088'
        : 'open http://localhost:3000 && open http://localhost:8088';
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

// 5. Graceful shutdown of all child processes on Ctrl+C
function cleanup() {
  console.log('\n🛑 Shutting down MargDarshak services...');
  const procs = [backendProc, dashboardProc, edgeProc];
  procs.forEach((p) => {
    if (p && !p.killed) {
      if (isWin) {
        exec(`taskkill /pid ${p.pid} /T /F`);
      } else {
        p.kill();
      }
    }
  });
  process.exit(0);
}

process.on('SIGINT', cleanup);
process.on('SIGTERM', cleanup);
