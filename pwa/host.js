/* GitHub Pages host for the practice exam page.
   The page was written for claude.ai artifacts and asks the host for three things through
   claude.use(name): 'db' + 'user' (account sync) and 'downloads' (saving a file). This file
   provides them here: sync goes to Supabase (username or email + password sign-in, table exam_docs, see
   supabase/schema.sql) and downloads become ordinary browser downloads. It also owns the
   Account dialog (sign-in, offline copies, moving progress over from the artifacts) and the
   "Update ready" button. Loaded before the page script. */
(function () {
'use strict';
var CFG = window.SYNC || {};
var READY = !!(CFG.url && CFG.key && !/YOUR_/.test(CFG.url + CFG.key));
var AKEY = 'tool-auth';
var me = {};
try { me = JSON.parse(localStorage.getItem(AKEY) || '{}') || {}; } catch (e) {}
function saveMe() { try { localStorage.setItem(AKEY, JSON.stringify(me)); } catch (e) {} }

/* ---------- Supabase REST (no SDK) ---------- */
function err(msg, code, status) { var e = new Error(msg); e.code = code; e.status = status; return e; }
function call(path, opt, auth) {
  opt = opt || {};
  var h = { apikey: CFG.key, 'content-type': 'application/json' };
  if (auth) h.authorization = 'Bearer ' + me.access;
  for (var k in (opt.headers || {})) h[k] = opt.headers[k];
  return fetch(CFG.url + path, { method: opt.method || 'GET', headers: h, body: opt.body }).then(function (r) {
    return r.text().then(function (text) {
      var body = null; try { body = text ? JSON.parse(text) : null; } catch (e) { body = text; }
      if (!r.ok) throw err((body && (body.msg || body.message || body.error_description || body.error)) || ('HTTP ' + r.status), r.status === 401 || r.status === 403 ? 'not_granted' : 'unavailable', r.status);
      return body;
    });
  });
}
function keep(b) {
  me.access = b.access_token; me.refresh = b.refresh_token;
  me.exp = Date.now() + ((b.expires_in || 3600) - 60) * 1000;
  if (b.user) { me.uid = b.user.id || me.uid; if (b.user.email) me.email = b.user.email; }
  saveMe();
}
var refreshing = null;
function token() {
  if (me.access && Date.now() < me.exp) return Promise.resolve();
  if (!me.refresh) return Promise.reject(err('Not signed in', 'not_granted'));
  if (!refreshing) refreshing = call('/auth/v1/token?grant_type=refresh_token', { method: 'POST', body: JSON.stringify({ refresh_token: me.refresh }) })
    .then(keep, function (e) {
      if (e.status === 400 || e.status === 401) { signOutLocal(); throw err('Signed out. Sign in again to keep syncing.', 'not_granted'); }
      throw e;
    }).then(function () { refreshing = null; }, function (e) { refreshing = null; throw e; });
  return refreshing;
}
function signOutLocal() { me = {}; saveMe(); }

/* Usernames: Supabase only does email + password, so a username becomes a stand-in address on
   a reserved .invalid domain that never receives mail (sign-up works because "Confirm email" is
   off). Anything with an @ is used as a real email, so older email accounts still sign in. */
var UDOM = '@jengfsrs.invalid';
function toEmail(login) {
  login = String(login || '').trim();
  if (login.indexOf('@') >= 0) return { email: login };
  var u = login.toLowerCase();
  if (!/^[a-z0-9][a-z0-9._-]{2,29}$/.test(u)) return { bad: 'Usernames are 3 to 30 letters or numbers (dots, dashes and underscores are fine too).' };
  return { email: u + UDOM, user: true };
}
function shown(email) {
  email = email || '';
  var i = email.length - UDOM.length;
  return i > 0 && email.slice(i).toLowerCase() === UDOM ? email.slice(0, i) : email;
}
function signedIn() { return READY && !!me.refresh; }

/* a collection shaped like the artifact db the page was written for:
   coll.doc(id).set({k, j, t}) and coll.limit(n).get() -> {docs: [{data()}]} */
function collection() {
  return {
    doc: function () {
      return { set: function (b) {
        return token().then(function () {
          return call('/rest/v1/rpc/push_doc', { method: 'POST', body: JSON.stringify({ p_k: b.k, p_j: b.j, p_t: b.t || 0 }) }, true);
        }).then(function () { lastSync = Date.now(); paint(); });
      } };
    },
    limit: function () {
      return { get: function () {
        var rows = [];
        function page(from) {
          return call('/rest/v1/exam_docs?select=k,j,t&order=k.asc', { headers: { range: from + '-' + (from + 999) } }, true).then(function (b) {
            rows = rows.concat(b || []);
            return b && b.length === 1000 ? page(from + 1000) : null;
          });
        }
        return token().then(function () { return page(0); }).then(function () {
          lastSync = Date.now(); paint();
          return { docs: rows.map(function (r) { return { data: function () { return r; } }; }) };
        });
      } };
    }
  };
}
var lastSync = 0;

/* ---------- the claude.use() the page calls ---------- */
function saveFile(o) {
  var url = URL.createObjectURL(o.data), a = document.createElement('a');
  a.href = url; a.download = o.filename || 'download'; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(function () { URL.revokeObjectURL(url); }, 30000);
  return Promise.resolve();
}
window.claude = { use: function (name) {
  if (name === 'downloads') return Promise.resolve({ save: saveFile });
  if (name === 'db') return Promise.resolve(signedIn() ? { collection: collection } : null);
  if (name === 'user') return Promise.resolve(signedIn() ? { id: function () { return Promise.resolve(me.uid); } } : null);
  return Promise.reject(err('not available', 'not_granted'));
} };

/* ---------- Account dialog ---------- */
var ui = { open: false, tab: 'sync', msg: '', busy: false, offline: null, prog: {} };
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
function mb(n) { return n >= 1e9 ? (n / 1e9).toFixed(1) + ' GB' : Math.max(1, Math.round(n / 1e6)) + ' MB'; }
var box = null;
function ensureBox() {
  if (box) return box;
  var st = document.createElement('style');
  st.textContent =
    '.host-dlg{position:fixed;inset:0;z-index:80;background:rgba(20,28,43,.55);display:flex;align-items:center;justify-content:center;padding:16px}' +
    '.host-card{background:var(--card);color:var(--text);border-radius:var(--radius);width:min(520px,100%);max-height:100%;overflow:auto;box-shadow:0 12px 40px rgba(0,0,0,.25)}' +
    '.host-head{display:flex;align-items:center;justify-content:space-between;padding:16px 20px 0}.host-head b{font-size:17px}' +
    '.host-x{border:0;background:none;font-size:24px;line-height:1;color:var(--text-secondary);cursor:pointer;padding:4px 8px}' +
    '.host-tabs{display:flex;gap:4px;padding:12px 20px 0;border-bottom:1px solid var(--border)}' +
    '.host-tabs button{border:0;border-bottom:2px solid transparent;border-radius:0;background:none;color:var(--text-secondary);padding:8px 10px;font:inherit;cursor:pointer}' +
    '.host-tabs button.on{color:var(--text);border-bottom-color:var(--accent);font-weight:600}' +
    '.host-body{padding:16px 20px 20px}.host-body p{margin:0 0 12px}.host-muted{color:var(--text-secondary);font-size:13px}' +
    '.host-body input[type=text],.host-body input[type=password]{width:100%;padding:9px 10px;border:1px solid var(--border-strong);border-radius:8px;background:var(--surface-2);color:var(--text);font:inherit;margin:0 0 8px}' +
    '.host-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.host-msg{margin-top:10px;font-size:13px;color:var(--text-secondary)}' +
    '.host-list{list-style:none;margin:0;padding:0}.host-list li{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 0;border-top:1px solid var(--border)}' +
    '.host-list li:first-child{border-top:0}.host-list small{display:block;color:var(--text-muted)}' +
    '#upd{position:fixed;right:16px;bottom:16px;z-index:90}';
  document.head.appendChild(st);
  box = document.createElement('div');
  document.body.appendChild(box);
  box.addEventListener('click', onClick);
  box.addEventListener('submit', function (e) { e.preventDefault(); signIn(e.submitter && e.submitter.value === 'up'); });
  box.addEventListener('change', function (e) { if (e.target.id === 'host-file') importFiles(e.target.files); });
  document.addEventListener('keydown', function (e) { if (ui.open && e.key === 'Escape') { e.stopPropagation(); close(); } }, true);
  return box;
}
function open() { ui.open = true; ui.msg = ''; paint(); loadOffline(); }
function close() { ui.open = false; paint(); }
/* repaint only when the Offline tab shows: a repaint swaps the dialog's buttons, and one landing
   mid-click on the Sync tab used to swallow a Sign in press */
function paintOffline() { if (ui.tab === 'offline') paint(); }
function label() { return !READY ? 'Offline copies and importing progress' : signedIn() ? 'Signed in as ' + (shown(me.email) || 'you') : 'Not signed in. Progress stays on this device.'; }

function syncHTML() {
  if (!READY) return '<p>Account sync isn\'t set up on this site yet. Progress is saved on this device.</p>';
  if (signedIn()) return '<p>Signed in as <b>' + esc(shown(me.email)) + '</b>. Progress syncs to every device signed in to this account.</p>' +
    '<p class="host-muted">' + (lastSync ? 'Last synced ' + new Date(lastSync).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }) + '.' : 'Syncing…') + '</p>' +
    '<div class="host-row"><button type="button" class="primaryLight small" data-h="signout">Sign out</button></div>';
  return '<p>Sign in to keep progress in step across your devices. Without an account it stays on this device.</p>' +
    '<form><input type="text" name="login" autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" placeholder="Username (or email)" aria-label="Username or email" required>' +
    '<input type="password" name="password" autocomplete="current-password" placeholder="Password" minlength="6" required>' +
    '<div class="host-row"><button class="primaryDark small" value="in"' + (ui.busy ? ' disabled' : '') + '>Sign in</button>' +
    '<button class="primaryLight small" value="up"' + (ui.busy ? ' disabled' : '') + '>Create account</button></div></form>' +
    '<p class="host-muted" style="margin:10px 0 0">A username account has no reset email, so keep the password in a password manager.</p>';
}
function offlineHTML() {
  var o = ui.offline;
  if (!('caches' in window) || !navigator.serviceWorker) return '<p>This browser can\'t keep offline copies.</p>';
  if (!o) return '<p class="host-muted">Loading…</p>';
  return '<p>Questions work offline everywhere. Save an exam to keep its slides, figures and guides too.</p><ul class="host-list">' +
    o.units.map(function (u) {
      var p = ui.prog[u.id], have = u.have || 0, done = have >= u.files.length;
      var btn = p ? '<span class="host-muted">' + Math.round(100 * p.n / p.of) + '%</span>' :
        done ? '<button type="button" class="primaryLight small" data-h="drop" data-u="' + esc(u.id) + '">Remove</button>' :
        '<button type="button" class="primaryDark small" data-h="save" data-u="' + esc(u.id) + '">' + (have ? 'Finish saving' : 'Save offline') + '</button>';
      return '<li><span>' + esc(u.title) + '<small>' + mb(u.bytes) + (done ? ' · saved' : have ? ' · ' + have + ' of ' + u.files.length + ' files saved' : '') + '</small></span>' + btn + '</li>';
    }).join('') + '</ul>' + (o.usage ? '<p class="host-muted" style="margin-top:10px">Using ' + mb(o.usage) + ' on this device.</p>' : '');
}
function moveHTML() {
  return '<p>Bring over progress from the claude.ai exam pages: on each one, open the Appearance menu (sun icon) and press <b>Export progress</b>, then pick the saved files here. Importing the same file twice is safe; newer progress wins.</p>' +
    '<div class="host-row"><label class="btn-link primaryDark small" style="cursor:pointer">Import progress files<input id="host-file" type="file" accept=".json,application/json" multiple hidden></label>' +
    '<button type="button" class="primaryLight small" data-h="export">Export from this site</button></div>';
}
function paint() {
  if (!document.body) return;
  ensureBox();
  if (!ui.open) { box.innerHTML = ''; return; }
  var tabs = [['sync', 'Sync'], ['offline', 'Offline'], ['move', 'Move progress']];
  var body = ui.tab === 'offline' ? offlineHTML() : ui.tab === 'move' ? moveHTML() : syncHTML();
  var keep = box.querySelector('input[name=login]'), em = keep && keep.value, pw = box.querySelector('input[type=password]'), pv = pw && pw.value;
  box.innerHTML = '<div class="host-dlg" data-h="close-bg"><div class="host-card" role="dialog" aria-modal="true" aria-label="Account and sync">' +
    '<div class="host-head"><b>Account and sync</b><button type="button" class="host-x" data-h="close" aria-label="Close">&times;</button></div>' +
    '<div class="host-tabs" role="tablist">' + tabs.map(function (t) { return '<button type="button" role="tab" aria-selected="' + (ui.tab === t[0]) + '" class="' + (ui.tab === t[0] ? 'on' : '') + '" data-h="tab" data-t="' + t[0] + '">' + t[1] + '</button>'; }).join('') + '</div>' +
    '<div class="host-body">' + body + (ui.msg ? '<div class="host-msg" role="status">' + esc(ui.msg) + '</div>' : '') + '</div></div></div>';
  var e2 = box.querySelector('input[name=login]'), p2 = box.querySelector('input[type=password]');
  if (em && e2) e2.value = em;
  if (pv && p2) p2.value = pv;
}
function onClick(e) {
  var t = e.target.closest('[data-h]'); if (!t) return;
  var h = t.getAttribute('data-h');
  if (h === 'close-bg' && e.target !== t) return;
  if (h === 'close' || h === 'close-bg') return close();
  if (h === 'tab') { ui.tab = t.getAttribute('data-t'); ui.msg = ''; return paint(); }
  if (h === 'signout') return signOut();
  if (h === 'save') return saveUnit(t.getAttribute('data-u'));
  if (h === 'drop') return dropUnit(t.getAttribute('data-u'));
  if (h === 'export') {
    var data = JSON.stringify({ app: 'practice-exams', v: 1, exported: new Date().toISOString(), site: 'pages', docs: window.PE_PAGE ? PE_PAGE.exportDocs() : [] });
    return saveFile({ filename: 'practice-exams-progress.json', data: new Blob([data], { type: 'application/json' }) });
  }
}

/* ---------- sign-in ---------- */
function signIn(up) {
  var f = box.querySelector('form'); if (!f || ui.busy) return;
  var id = toEmail(f.login.value), email = id.email, password = f.password.value;
  if (id.bad) { ui.msg = id.bad; return paint(); }
  var what = id.user ? 'username' : 'email';
  ui.busy = true; ui.msg = ''; paint();
  call(up ? '/auth/v1/signup' : '/auth/v1/token?grant_type=password', { method: 'POST', body: JSON.stringify({ email: email, password: password }) })
    .then(function (b) {
      if (!b || !b.access_token) { ui.msg = 'Account made. Click the confirmation link in your email, then sign in here.'; return; }
      keep(b); me.email = email; saveMe(); ui.msg = '';
      if (window.PE_PAGE) PE_PAGE.reconnect();
    }, function (e) {
      var m = e.message || '';
      ui.msg = /fetch|load failed|network/i.test(m) ? 'You\'re offline.' : /invalid login/i.test(m) ? 'Wrong ' + what + ' or password. New here? Use Create account.' :
        /not confirmed/i.test(m) ? 'This account still needs its email confirmed.' : /already registered/i.test(m) ? (id.user ? 'That username is taken. If it\'s yours, use Sign in.' : 'That email already has an account. Use Sign in.') :
        /password/i.test(m) && /6 char/i.test(m) ? 'Passwords need at least 6 characters.' : m || 'Sign-in failed.';
    })
    .then(function () { ui.busy = false; paint(); if (window.PE_PAGE) PE_PAGE.render(); });
}
function signOut() {
  var a = me.access;
  signOutLocal(); lastSync = 0; paint(); if (window.PE_PAGE) { PE_PAGE.reconnect(); PE_PAGE.render(); }
  if (a) fetch(CFG.url + '/auth/v1/logout', { method: 'POST', headers: { apikey: CFG.key, authorization: 'Bearer ' + a } }).catch(function () {});
}

/* ---------- moving progress over ---------- */
function importFiles(list) {
  var files = Array.prototype.slice.call(list || []);
  if (!files.length || !window.PE_PAGE) return;
  Promise.all(files.map(function (f) { return f.text().then(JSON.parse).catch(function () { return null; }); })).then(function (all) {
    var n = 0, bad = 0, keys = 0;
    all.forEach(function (d) {
      if (!d || d.app !== 'practice-exams' || !Array.isArray(d.docs)) { bad++; return; }
      keys += PE_PAGE.importDocs(d.docs.filter(function (x) { return x && typeof x.k === 'string' && typeof x.j === 'string'; })); n++;
    });
    ui.msg = (n ? 'Imported ' + n + ' file' + (n > 1 ? 's' : '') + ' (' + keys + ' saved items).' : '') + (bad ? ' ' + bad + ' file' + (bad > 1 ? 's weren\'t' : ' wasn\'t') + ' a progress export.' : '');
    paint(); PE_PAGE.render();
  });
}

/* ---------- offline copies of an exam's media (offline.json, written by build.py) ---------- */
var MEDIA = 'pe-media';
function loadOffline() {
  if (!('caches' in window)) return;
  Promise.all([fetch('offline.json').then(function (r) { return r.json(); }), caches.open(MEDIA)]).then(function (r) {
    var o = r[0], c = r[1];
    return c.keys().then(function (ks) {
      var have = {}; ks.forEach(function (q) { have[new URL(q.url).pathname.replace(/^.*?\/(?=(slides|figures|guides|transcripts)\/)/, '')] = 1; });
      o.units.forEach(function (u) { u.have = u.files.filter(function (f) { return have[f]; }).length; });
      ui.offline = o;
      return navigator.storage && navigator.storage.estimate ? navigator.storage.estimate().then(function (e) { o.usage = e.usage; }) : null;
    });
  }).then(paintOffline, function () { ui.offline = { units: [] }; paintOffline(); });
}
function unitOf(id) { return ui.offline && ui.offline.units.filter(function (u) { return u.id === id; })[0]; }
function saveUnit(id) {
  var u = unitOf(id); if (!u || ui.prog[id]) return;
  if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(function () {});
  var p = ui.prog[id] = { n: 0, of: u.files.length }; paint();
  caches.open(MEDIA).then(function (c) {
    var queue = u.files.slice(), fails = 0;
    function worker() {
      var f = queue.shift(); if (!f) return Promise.resolve();
      return c.match(f).then(function (hit) { return hit || fetch(f).then(function (r) { if (!r.ok) throw 0; return c.put(f, r); }); })
        .catch(function () { fails++; }).then(function () { p.n++; if (p.n % 5 === 0) paintOffline(); return worker(); });
    }
    return Promise.all([worker(), worker(), worker(), worker()]).then(function () {
      delete ui.prog[id]; ui.msg = fails ? fails + ' files didn\'t download. Try again when the connection is better.' : u.title + ' is saved for offline use.';
      loadOffline();
    });
  });
}
function dropUnit(id) {
  var u = unitOf(id); if (!u) return;
  var keepSet = {};
  ui.offline.units.forEach(function (o) { if (o.id !== id && o.have >= o.files.length) o.files.forEach(function (f) { keepSet[f] = 1; }); });
  caches.open(MEDIA).then(function (c) {
    return Promise.all(u.files.filter(function (f) { return !keepSet[f]; }).map(function (f) { return c.delete(f); }));
  }).then(function () { ui.msg = u.title + ' removed from this device.'; loadOffline(); });
}

window.PE_HOST = { toEmail: toEmail, shown: shown, open: open, label: label, mathjs: 'vendor/math.js' };
document.addEventListener('DOMContentLoaded', paint);
})();
