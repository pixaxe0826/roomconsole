/* Actual Chromium + standalone production demos. No server, ASR or paid API. */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const root = path.resolve(__dirname, '..');

(async () => {
  const browser = await chromium.launch({headless: true,
    ...(process.env.CHROMIUM_PATH ? {executablePath: process.env.CHROMIUM_PATH} : {})});
  const checks = [], errors = [];
  const check = (name, condition) => { assert.ok(condition, name); checks.push(name); };
  try {
    let page = await browser.newPage({viewport: {width: 1194, height: 834}, hasTouch: true});
    page.on('pageerror', error => errors.push(error.message));
    await page.setContent(fs.readFileSync(path.join(root, 'previews/client_preview.html'), 'utf8'));
    await page.locator('#grid .widget').first().waitFor();
    check('Client renders four placed widgets', await page.locator('#grid .widget').count() === 4);
    check('Display has no general editor', await page.locator('input,textarea,select,[contenteditable=true]').count() === 0);
    await page.locator('[data-widget-id=clock]').tap();
    await page.locator('#focus:not(.hidden)').waitFor();
    check('Touch expands clock', await page.locator('#focus [data-clock-main]').count() === 1);
    await page.locator('#backButton').tap();
    await page.locator('#focus').waitFor({state:'hidden'});
    for (const [width,height] of [[1194,834],[834,1194]]) {
      await page.setViewportSize({width,height});
      check(`Client fits ${width}x${height}`, !await page.evaluate(() =>
        document.documentElement.scrollWidth > innerWidth || document.documentElement.scrollHeight > innerHeight));
    }
    await page.close();
    page = await browser.newPage({viewport:{width:1440,height:1000}});
    page.on('pageerror', error => errors.push(error.message));
    await page.setContent(fs.readFileSync(path.join(root,'previews/manager_preview.html'),'utf8'));
    await page.locator('.kpis').waitFor();
    check('Manager dashboard renders', await page.locator('.kpi').count() === 4);
    await page.evaluate(() => RoomManager.navigate('tasks'));
    await page.locator('#taskForm').waitFor();
    await page.locator('#taskForm [name=title]').fill('합성 화면 등록');
    await page.locator('#taskForm [name=date]').fill('2026-09-17');
    const count = await page.evaluate(() => RoomManager.getState().tasks.length);
    await page.locator('#taskForm button[type=submit]').click();
    await page.waitForFunction(n => RoomManager.getState().tasks.length === n + 1, count);
    check('Demo submit updates visible task state', await page.locator('body').innerText().then(s => s.includes('합성 화면 등록')));
    await page.evaluate(() => RoomManager.navigate('llm'));
    await page.locator('#agentRunDetail').waitFor();
    check('Agent status and result region renders', await page.locator('#agentRunDetail').isVisible());
    assert.deepEqual(errors, [], 'JavaScript page errors');
    check('No JavaScript page errors', true);
    const result = {passed:checks.length, checks,
      scope:'Actual Chromium rendering of standalone synthetic demos; no HTTP/SQLite/physical iPad/audio/model execution'};
    const out = path.join(root,'artifacts/test-results');
    fs.mkdirSync(out,{recursive:true});
    fs.writeFileSync(path.join(out,'p0-browser.json'),JSON.stringify(result,null,2));
    console.log(JSON.stringify(result));
  } finally { await browser.close(); }
})().catch(error => {console.error(error);process.exitCode=1;});
