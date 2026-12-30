/* host.js against the stand-in Supabase: the claude.use() shape the page relies on. */
const test = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path');
const { start } = require('./fake-supabase.cjs');

function load(url, store = {}) {
  const ls = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
  const g = { localStorage: ls, fetch, URL, Blob, document: { addEventListener() {}, body: null, head: null }, SYNC: { url, key: 'pk' }, setTimeout, clearTimeout, Promise };
  g.window = g;
  new Function('window', 'localStorage', 'document', 'fetch', fs.readFileSync(path.join(__dirname, '../pwa/host.js'), 'utf8'))(g, ls, g.document, fetch);
  return { g, store };
}
async function signIn(g, srv, email = 'a@b.c', pw = 'secret1') {
  // sign up through the REST endpoint, then store the session the way host.js does
  const r = await fetch(srv.url + '/auth/v1/signup', { method: 'POST', body: JSON.stringify({ email, password: pw }) }).then(r => r.json());
  return r;
}

test('signed out: db and user are null, downloads exist, sync not set up stays device-only', async () => {
  const { g } = load('YOUR_SUPABASE_URL');
  assert.equal(await g.claude.use('db'), null);
  assert.equal(await g.claude.use('user'), null);
  assert.ok((await g.claude.use('downloads')).save);
  assert.match(g.PE_HOST.label(), /Offline copies/);
});

test('signed in: set then get round-trips, newer wins, paging past 1000 rows', async () => {
  const srv = await start(); const url = 'http://127.0.0.1:' + srv.address().port; srv.url = url;
  const s = await signIn(null, srv);
  const store = { 'tool-auth': JSON.stringify({ access: s.access_token, refresh: s.refresh_token, exp: Date.now() + 3e6, uid: s.user.id, email: 'a@b.c' }) };
  const { g } = load(url, store);
  const db = await g.claude.use('db'), user = await g.claude.use('user');
  assert.equal(await user.id(), s.user.id);
  const coll = db.collection('data/users/' + s.user.id);
  await coll.doc('settings').set({ k: 'settings', j: '{"theme":"dark"}', t: 10 });
  await coll.doc('settings').set({ k: 'settings', j: '{"theme":"light"}', t: 5 });   // older: ignored
  let snap = await coll.limit(1000).get();
  assert.deepEqual(snap.docs.map(d => d.data()), [{ k: 'settings', j: '{"theme":"dark"}', t: 10 }]);
  for (let i = 0; i < 1203; i++) await coll.doc('x').set({ k: 'history:' + String(i).padStart(4, '0'), j: '1', t: 1 });
  snap = await coll.limit(1000).get();
  assert.equal(snap.docs.length, 1204);
  srv.close();
});

test('expired access token refreshes; a dead refresh token signs out with not_granted', async () => {
  const srv = await start(); const url = 'http://127.0.0.1:' + srv.address().port; srv.url = url;
  const s = await signIn(null, srv);
  const store = { 'tool-auth': JSON.stringify({ access: s.access_token, refresh: s.refresh_token, exp: 0, uid: s.user.id, email: 'a@b.c' }) };
  const { g } = load(url, store);
  const coll = (await g.claude.use('db')).collection('c');
  await coll.doc('k').set({ k: 'k', j: '1', t: 1 });
  assert.ok(srv.calls.includes('POST /auth/v1/token'));
  const { g: g2 } = load(url, { 'tool-auth': JSON.stringify({ access: 'nope', refresh: 'dead', exp: 0, uid: 'u1' }) });
  const c2 = (await g2.claude.use('db')).collection('c');
  await assert.rejects(c2.limit(1000).get(), e => e.code === 'not_granted');
  assert.equal(await g2.claude.use('db'), null);
  srv.close();
});

test('usernames become stand-in addresses; anything with @ stays an email', () => {
  const { g } = load('YOUR_SUPABASE_URL'), H = g.PE_HOST;
  assert.deepEqual({ ...H.toEmail('  Jordan ') }, { email: 'jordan@jengfsrs.invalid', user: true });
  assert.deepEqual({ ...H.toEmail('me@school.edu') }, { email: 'me@school.edu' });
  assert.ok(H.toEmail('ab').bad); assert.ok(H.toEmail('has space').bad); assert.ok(H.toEmail('.dot').bad);
  assert.equal(H.shown('jordan@jengfsrs.invalid'), 'jordan');
  assert.equal(H.shown('me@school.edu'), 'me@school.edu');
});
