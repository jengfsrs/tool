/* A stand-in for the Supabase endpoints host.js uses: password sign-in, sign-up, token refresh,
   rpc/push_doc (newer-wins) and select on exam_docs with a Range header. In memory, one table. */
const http = require('http');
function start(port = 0) {
  const users = {}, rows = {}, tokens = {};
  let n = 0;
  const issue = uid => { const a = 'a' + (++n), r = 'r' + n; tokens[a] = uid; tokens[r] = uid; return { access_token: a, refresh_token: r, expires_in: 3600, user: { id: uid, email: users[uid].email } }; };
  const srv = http.createServer((req, res) => {
    const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*', 'access-control-expose-headers': '*' };
    if (req.method === 'OPTIONS') { res.writeHead(204, cors); return res.end(); }
    let body = ''; req.on('data', c => body += c); req.on('end', () => {
      const send = (code, obj) => { res.writeHead(code, { ...cors, 'content-type': 'application/json' }); res.end(obj === undefined ? '' : JSON.stringify(obj)); };
      const b = body ? JSON.parse(body) : {}, u = new URL(req.url, 'http://x');
      const auth = (req.headers.authorization || '').replace('Bearer ', ''), uid = tokens[auth];
      srv.calls.push(req.method + ' ' + u.pathname);
      if (u.pathname === '/auth/v1/signup') {
        if (Object.values(users).some(x => x.email === b.email)) return send(400, { msg: 'User already registered' });
        const id = 'u' + (Object.keys(users).length + 1); users[id] = { email: b.email, password: b.password }; return send(200, issue(id));
      }
      if (u.pathname === '/auth/v1/token') {
        if (u.searchParams.get('grant_type') === 'password') {
          const id = Object.keys(users).find(k => users[k].email === b.email && users[k].password === b.password);
          return id ? send(200, issue(id)) : send(400, { error_description: 'Invalid login credentials' });
        }
        const id = tokens[b.refresh_token]; return id ? send(200, issue(id)) : send(400, { error_description: 'Invalid Refresh Token' });
      }
      if (u.pathname === '/auth/v1/logout') return send(204);
      if (!uid || srv.expired.has(auth)) return send(401, { message: 'JWT expired' });
      if (u.pathname === '/rest/v1/rpc/push_doc') {
        const key = uid + '|' + b.p_k, old = rows[key];
        if (!old || old.t <= b.p_t) rows[key] = { uid, k: b.p_k, j: b.p_j, t: b.p_t };
        return send(204);
      }
      if (u.pathname === '/rest/v1/exam_docs') {
        const [from, to] = (req.headers.range || '0-999').split('-').map(Number);
        const mine = Object.values(rows).filter(r => r.uid === uid).sort((x, y) => x.k < y.k ? -1 : 1).map(({ k, j, t }) => ({ k, j, t }));
        return send(200, mine.slice(from, to + 1));
      }
      send(404, { message: 'no route' });
    });
  });
  srv.calls = []; srv.rows = rows; srv.expired = new Set();
  return new Promise(r => srv.listen(port, '127.0.0.1', () => r(srv)));
}
module.exports = { start };
