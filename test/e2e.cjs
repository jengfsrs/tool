/* End to end in Chrome, after `python3 build.py`: two devices syncing through the stand-in Supabase, a third
   importing an exported progress file, and offline use after "Save offline".
   node test/e2e.cjs   (needs playwright-core; PW=<path to playwright-core>, CHROME=<chrome binary>) */
const fs = require('fs'), path = require('path'), os = require('os'), assert = require('assert');
const { chromium } = require(process.env.PW || 'playwright-core');
const { serve } = require('./serve.cjs');
const { start } = require('./fake-supabase.cjs');
const dist = path.join(__dirname, '../dist');
(async () => {
  const sb = await start(); const sbUrl = 'http://127.0.0.1:' + sb.address().port;
  // a copy of dist/ pointed at the stand-in server (symlinks keep it cheap)
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'pe-e2e-'));
  for (const f of fs.readdirSync(dist)) fs.symlinkSync(path.join(dist, f), path.join(tmp, f));
  fs.unlinkSync(path.join(tmp, 'config.js'));
  fs.writeFileSync(path.join(tmp, 'config.js'), 'window.SYNC={url:' + JSON.stringify(sbUrl) + ',key:"pk"};');
  const web = await serve(tmp, 0, { base: '/tool/' }); const url = 'http://127.0.0.1:' + web.address().port + '/tool/';
  const browser = await chromium.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
  const errors = [];
  async function device(name) {
    const ctx = await browser.newContext({ viewport: { width: 1200, height: 900 }, acceptDownloads: true });
    const p = await ctx.newPage();
    p.on('pageerror', e => errors.push(name + ': ' + e.message));
    p.on('response', r => { if (r.status() >= 400 && !r.url().includes('favicon')) errors.push(name + ': ' + r.status() + ' ' + r.url()); });
    await p.goto(url); await p.waitForSelector('[data-act=open-unit]');
    return { ctx, p };
  }
  const keys = p => p.evaluate(() => Object.keys(localStorage).filter(k => k.startsWith('tcdm-practice:') && !/:(place|sync-)/.test(k)).sort());
  async function account(p, tab) {
    await p.click('[data-act=set-toggle]'); await p.click('[data-act=host-account]');
    if (tab) await p.click('.host-tabs [data-t=' + tab + ']');
  }
  async function signIn(p, up, login = 'Jordan') {
    await account(p);
    await p.fill('.host-body input[name=login]', login); await p.fill('.host-body input[type=password]', 'secret123');
    await p.click('.host-body button[value=' + (up ? 'up' : 'in') + ']');
    await p.waitForSelector('text=Signed in as').catch(async e => { console.log('MSG', await p.evaluate(() => (document.querySelector('.host-msg') || {}).textContent), await p.evaluate(() => !!document.querySelector('.host-body form'))); throw e; });
    await p.click('.host-x');
  }
  async function answerSome(p) {
    await p.click('[data-act=open-unit][data-unit="physiology-exam-4"]');
    await p.click('[data-act=open-subject][data-group="Growth Hormone and Prolactin"]');
    await p.click('[data-act=take][data-exam=phys_gp_d1]');
    await p.waitForSelector('[data-act=next]');
    for (let i = 0; i < 3; i++) { await p.keyboard.press('1'); await p.click('[data-act=next]'); }
  }

  // device A: create an account, answer three questions
  const A = await device('A');
  await signIn(A.p, true);
  await answerSome(A.p);
  await A.p.waitForTimeout(2500);  // the page saves 1.5 s after the last change
  const aKeys = await keys(A.p);
  assert.ok(aKeys.length > 0, 'device A saved progress');
  const rows = Object.values(sb.rows).map(r => r.k).sort();
  for (const k of aKeys) assert.ok(rows.includes(k.slice('tcdm-practice:'.length)), 'synced ' + k);
  console.log('A synced', rows.length, 'keys');

  // device B: sign in, gets A's progress
  const B = await device('B');
  await signIn(B.p, false, 'jordan');  // usernames ignore case
  assert.equal(await B.p.evaluate(() => JSON.parse(localStorage.getItem('tool-auth')).email), 'jordan@jengfsrs.invalid');
  assert.match(await B.p.evaluate(() => PE_HOST.label()), /Signed in as jordan$/);
  await B.p.waitForTimeout(1500);
  const bKeys = await keys(B.p);
  for (const k of aKeys) assert.ok(bKeys.includes(k), 'device B has ' + k);
  const attemptA = await A.p.evaluate(k => localStorage.getItem(k), aKeys.find(k => /attempt/.test(k)) || aKeys[0]);
  const attemptB = await B.p.evaluate(k => localStorage.getItem(k), aKeys.find(k => /attempt/.test(k)) || aKeys[0]);
  assert.equal(attemptB, attemptA, 'same saved attempt on both devices');
  console.log('B pulled', bKeys.length, 'keys');

  // device C, signed out: imports a progress file exported on A
  const exp = await A.p.evaluate(() => JSON.stringify({ app: 'practice-exams', v: 1, docs: PE_PAGE.exportDocs() }));
  const C = await device('C');
  await account(C.p, 'move');
  await C.p.setInputFiles('#host-file', { name: 'progress.json', mimeType: 'application/json', buffer: Buffer.from(exp) });
  await C.p.waitForSelector('text=Imported 1 file');
  const cKeys = await keys(C.p);
  for (const k of aKeys) assert.ok(cKeys.includes(k), 'device C imported ' + k);
  console.log('C imported', cKeys.length, 'keys');
  await C.p.click('.host-x');

  // offline: the service worker takes over, "Save offline" for Physiology Exam 2, then no network
  // settings menu: gear, review settings only on an exam page, no review card on topic pages, no Anki
  await C.p.click('[data-act=home]').catch(() => {});
  await C.p.click('[data-act=set-toggle]');
  assert.ok(!(await C.p.$('[data-act=fsrs-settings]')), 'no review settings on home');
  await C.p.click('[data-act=set-toggle]');
  await C.p.click('[data-act=open-unit][data-unit="physiology-exam-4"]');
  assert.ok(!(await C.p.$('[data-act=anki-download]')), 'no Anki button');
  await C.p.click('[data-act=set-toggle]'); await C.p.click('[data-act=fsrs-settings]');
  await C.p.waitForSelector('.fs-modal'); await C.p.click('[data-act=fsrs-settings-close] >> nth=-1');
  await C.p.click('[data-act=open-subject] >> nth=0');
  assert.ok(!(await C.p.$('.review-card')), 'no review card on a topic page');
  await C.p.click('[data-act=to-unit]');
  assert.ok(await C.p.$('.review-card'), 'review card on the exam page');
  await C.p.reload(); await C.p.waitForFunction(() => navigator.serviceWorker && navigator.serviceWorker.controller, null, { timeout: 30000 });
  await account(C.p, 'offline');
  await C.p.click('[data-h=save][data-u="physiology-exam-2"]');
  await C.p.waitForSelector('text=Physiology Exam 2 is saved', { timeout: 120000 });
  await C.p.click('.host-x');
  const off = JSON.parse(fs.readFileSync(path.join(dist, 'offline.json'))).units.find(u => u.id === 'physiology-exam-2');
  await C.ctx.setOffline(true);
  await C.p.reload(); await C.p.waitForSelector('[data-act=open-unit], [data-act=home]');
  if (await C.p.$('[data-act=home]')) await C.p.click('[data-act=home]');
  await C.p.click('[data-act=open-unit][data-unit="physiology-exam-2"]');
  await C.p.waitForSelector('[data-act=open-subject]');
  const ok = await C.p.evaluate(fs => Promise.all(fs.map(f => fetch(f).then(r => r.ok, () => false))), [off.files[0], off.files[off.files.length - 1]]);
  assert.deepEqual(ok, [true, true], 'saved media opens offline');
  const q = await C.p.evaluate(() => fetch('questions/' + 'x.csv').then(r => r.status, () => 'failed'));
  console.log('offline: home + exam render, saved media served; unknown file ->', q);
  await C.ctx.setOffline(false);

  // an account made with an email before usernames existed still signs in, and shows the email
  const D = await device('D');
  await signIn(D.p, true, 'old@school.edu');
  assert.match(await D.p.evaluate(() => PE_HOST.label()), /Signed in as old@school\.edu$/);
  await account(D.p); await D.p.click('[data-h=signout]'); await D.p.click('.host-x');
  await signIn(D.p, false, 'old@school.edu');
  // a taken username gets a plain message
  await account(D.p); await D.p.click('[data-h=signout]');
  await D.p.fill('.host-body input[name=login]', 'JORDAN'); await D.p.fill('.host-body input[type=password]', 'whatever1');
  await D.p.click('.host-body button[value=up]'); await D.p.waitForSelector('text=That username is taken');
  console.log('email account still signs in; taken username explained');

  await browser.close(); web.close(); sb.close();
  const real = errors.filter(e => !/questions\/x\.csv|ERR_INTERNET_DISCONNECTED|^D: 400 .*\/auth\/v1\/signup$/.test(e));
  if (real.length) { console.log('ERRORS\n' + real.join('\n')); process.exit(1); }
  console.log('e2e passed');
})().catch(e => { console.error(e); process.exit(1); });
