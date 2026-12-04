const puppeteer = require('puppeteer-core');
const fs = require('fs');
const path = require('path');
const http = require('http');

const SCREENSHOT_DIR = path.resolve(__dirname, '../docs/sprints/screenshots/sprint-4');
const ARTIFACT_DIR = path.resolve('/home/sukhpreet/.gemini/antigravity-cli/brain/8464f033-e597-4b28-91e7-d8c5a1834244/screenshots/sprint-4');

async function ssoLogin(email) {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify({ email });
    const req = http.request({
      hostname: '127.0.0.1',
      port: 8001,
      path: '/auth/campus-sso',
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Content-Length': Buffer.byteLength(data),
      },
    }, (res) => {
      let body = '';
      res.on('data', chunk => body += chunk);
      res.on('end', () => resolve(JSON.parse(body)));
    });
    req.on('error', reject);
    req.write(data);
    req.end();
  });
}

async function main() {
  const loginRes = await ssoLogin('alex.vance@campus.edu');
  const token = loginRes.token;
  const user = loginRes.user;

  const browser = await puppeteer.launch({
    executablePath: '/usr/bin/google-chrome',
    headless: true,
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage'],
  });

  const page = await browser.newPage();
  await page.setViewport({ width: 1280, height: 960 });

  // Set auth
  await page.goto('http://localhost:3000', { waitUntil: 'networkidle2' });
  await page.evaluate((tok, usr) => {
    localStorage.setItem('skillswap_token', tok);
    localStorage.setItem('skillswap_user', JSON.stringify(usr));
  }, token, user);

  // 1. Dashboard with Collaboration Tools
  await page.goto('http://localhost:3000/dashboard', { waitUntil: 'networkidle2' });
  await new Promise(r => setTimeout(r, 1500));
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '09_dashboard_collab_tools.png'), fullPage: true });
  fs.copyFileSync(path.join(SCREENSHOT_DIR, '09_dashboard_collab_tools.png'), path.join(ARTIFACT_DIR, '09_dashboard_collab_tools.png'));

  // 2. Open avatar dropdown menu
  const avatarButton = await page.$('button[aria-label="User profile menu"]');
  if (avatarButton) {
    await avatarButton.click();
    await new Promise(r => setTimeout(r, 600));
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '10_navbar_collab_menu.png') });
    fs.copyFileSync(path.join(SCREENSHOT_DIR, '10_navbar_collab_menu.png'), path.join(ARTIFACT_DIR, '10_navbar_collab_menu.png'));
  }

  // 3. Session Room with Compact ToolsLauncher and Added Link
  const bookingId = '6d99504c-a252-4be6-ae7e-b459d99e10b6';
  await page.goto(`http://localhost:3000/sessions/${bookingId}`, { waitUntil: 'networkidle2' });
  await new Promise(r => setTimeout(r, 1500));
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '11_session_shared_workspace_launcher.png'), fullPage: true });
  fs.copyFileSync(path.join(SCREENSHOT_DIR, '11_session_shared_workspace_launcher.png'), path.join(ARTIFACT_DIR, '11_session_shared_workspace_launcher.png'));

  console.log('Screenshots captured successfully!');
  await browser.close();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
