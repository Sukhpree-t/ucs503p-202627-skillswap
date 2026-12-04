const puppeteer = require('puppeteer-core');
const fs = require('fs');
const path = require('path');
const http = require('http');

const SCREENSHOT_DIR = path.resolve(__dirname, '../docs/sprints/screenshots/sprint-4');
const ARTIFACT_DIR = path.resolve('/home/sukhpreet/.gemini/antigravity-cli/brain/8464f033-e597-4b28-91e7-d8c5a1834244/screenshots/sprint-4');

for (const dir of [SCREENSHOT_DIR, ARTIFACT_DIR]) {
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
}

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
      res.on('end', () => {
        try {
          resolve(JSON.parse(body));
        } catch (e) {
          reject(e);
        }
      });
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
  console.log('Logged in as Alex Vance:', user.id);

  const browser = await puppeteer.launch({
    executablePath: '/usr/bin/google-chrome',
    headless: true,
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage'],
  });

  const page = await browser.newPage();
  await page.setViewport({ width: 1280, height: 960 });

  // Navigate to root to set localStorage
  await page.goto('http://localhost:3000', { waitUntil: 'networkidle2' });
  await page.evaluate((tok, usr) => {
    localStorage.setItem('skillswap_token', tok);
    localStorage.setItem('skillswap_user', JSON.stringify(usr));
  }, token, user);

  // Navigate to session
  const bookingId = '6d99504c-a252-4be6-ae7e-b459d99e10b6';
  await page.goto(`http://localhost:3000/sessions/${bookingId}`, { waitUntil: 'networkidle2' });
  await new Promise(r => setTimeout(r, 2000));

  const shotPathDocs = path.join(SCREENSHOT_DIR, '08_shared_workspace_us24.png');
  const shotPathArtifact = path.join(ARTIFACT_DIR, '08_shared_workspace_us24.png');

  await page.screenshot({ path: shotPathDocs, fullPage: true });
  fs.copyFileSync(shotPathDocs, shotPathArtifact);
  console.log('Saved screenshot to:', shotPathDocs, 'and', shotPathArtifact);

  await browser.close();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
