// The page in a real browser (2026-12-07): open it, fail on any script error, then click through what every user
// touches first. Run by setup/smoke.py, which starts the app's server on a scratch folder and passes the address.
//   node setup/smoke_page.js <url> <edge.exe> <puppeteer-core folder>
const [url, edge, pptr] = process.argv.slice(2);
const puppeteer = require(pptr);

const steps = [];
const step = (name, ok, detail) => { steps.push({name, ok, detail: detail || ''}); };

(async () => {
  const browser = await puppeteer.launch({executablePath: edge, headless: 'new', args: ['--window-size=1400,900']});
  const page = await browser.newPage();
  await page.setViewport({width: 1400, height: 900});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  // "Failed to load resource" is the console's copy of a failed request: the response handler below names the address
  page.on('console', m => { if (m.type() === 'error' && !/favicon|404|Failed to load resource/.test(m.text())) errors.push(m.text()); });
  page.on('response', r => { if (r.status() >= 400 && !/favicon/.test(r.url())) errors.push(r.status() + ' ' + r.url().replace(/[?&]t=[^&]+/, '')); });

  try {
    await page.goto(url, {waitUntil: 'networkidle0', timeout: 60000});
    await new Promise(r => setTimeout(r, 2500));                        // the first /api/state and its render
    if (process.env.SMOKE_SHOT) { await new Promise(r => setTimeout(r, 2500)); await page.screenshot({path: process.env.SMOKE_SHOT}); }
    step('page loads without a script error', errors.length === 0, errors.slice(0, 4).join(' | '));
    step('the version shows in the top bar', !!(await page.$eval('#ver', e => e.textContent.trim()).catch(() => '')));
    const has = await page.evaluate(() => window.MP_OK === true && typeof settingsDialog === 'function');
    step('app.js ran to the end (its functions exist)', has);
    step('no "could not start" bar', !(await page.$('#mpBroken')));
    await page.click('#bellBtn');
    step('the settings menu opens', await page.$eval('#bellPop', e => !e.hidden).catch(() => false));
    await page.click('#settingsOpen');
    await page.waitForSelector('#setDlg .cstep', {timeout: 10000}).catch(() => null);
    const txt = await page.$eval('#setDlg', e => e.innerText).catch(() => '');
    step('Settings opens with its sections', /Local model/.test(txt) && /API key/.test(txt), txt.slice(0, 120));
    await page.keyboard.press('Escape');
    step('Settings closes with Esc', !(await page.$('#setDlg')));
    await page.click('#bellBtn');
    await page.click('#wnOpen');
    await page.waitForSelector('#wnDlg', {timeout: 10000}).catch(() => null);
    step("What's new opens", !!(await page.$('#wnDlg')));
    step('no script error after the clicks', errors.length === 0, errors.slice(0, 3).join(' | '));
  } catch (e) {
    step('the walk-through ran', false, e.message);
  }
  await browser.close();
  console.log('SMOKE ' + JSON.stringify(steps));
})();
