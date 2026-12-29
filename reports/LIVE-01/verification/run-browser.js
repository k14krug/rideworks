// Runs reports/LIVE-01/verification/settings-browser.js against a fresh,
// disposable RideWorks Settings server and the bundled Playwright Chromium.
//
// This machine's `playwright-cli` resolves a Chrome channel that is not
// installed, so this script drives the bundled Chromium directly. The server is
// started with a brand-new temporary data directory each run.
const { spawn } = require('child_process');
const fs = require('fs');
const http = require('http');
const path = require('path');

const CAC = '/home/kkrug/.nvm/versions/node/v20.19.3/lib/node_modules/@playwright/cli/node_modules';
const { chromium } = require(path.join(CAC, 'playwright'));
const EXECUTABLE = '/home/kkrug/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome';
const REPO = path.resolve(__dirname, '..', '..', '..');
const PORT = 18776;

const waitForServer = (attempts = 40) => new Promise((resolve, reject) => {
  const ping = remaining => {
    http.get(`http://127.0.0.1:${PORT}/settings`, response => {
      response.resume();
      resolve();
    }).on('error', () => remaining <= 0 ? reject(new Error('settings server did not start')) : setTimeout(() => ping(remaining - 1), 250));
  };
  ping(attempts);
});

(async () => {
  const server = spawn('.venv/bin/python', ['reports/LIVE-01/verification/settings-dev.py'],
    { cwd: REPO, env: { ...process.env, DEBUG: '' }, stdio: 'inherit' });
  try {
    await waitForServer();
    const source = fs.readFileSync(path.join(__dirname, 'settings-browser.js'), 'utf8').trim().replace(/;\s*$/, '');
    const run = eval('(' + source + ')');
    const browser = await chromium.launch({ executablePath: EXECUTABLE, headless: true, args: ['--no-sandbox'] });
    const context = await browser.newContext({ acceptDownloads: true });
    const page = await context.newPage();
    try {
      const result = await run(page);
      console.log('RESULT:\n' + result);
    } finally {
      await browser.close();
    }
  } finally {
    server.kill('SIGTERM');
  }
})().catch(error => { console.error('BROWSER CHECK FAILED:', error.message); process.exit(1); });
