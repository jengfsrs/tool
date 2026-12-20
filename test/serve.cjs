/* Static server for dist/ with charset=utf-8 (python's http.server leaves it off, which breaks typed answers
   with a minus sign). node test/serve.cjs [dir] [port] */
const http = require('http'), fs = require('fs'), path = require('path');
const T = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.json': 'application/json; charset=utf-8', '.csv': 'text/csv; charset=utf-8',
  '.webmanifest': 'application/manifest+json', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.svg': 'image/svg+xml', '.pdf': 'application/pdf', '.apkg': 'application/octet-stream', '.txt': 'text/plain; charset=utf-8' };
function serve(dir, port = 0, opts = {}) {
  const srv = http.createServer((req, res) => {
    let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    if (opts.base) { if (!p.startsWith(opts.base)) { res.writeHead(404); return res.end(); } p = '/' + p.slice(opts.base.length); }
    if (p.endsWith('/')) p += 'index.html';
    const f = path.join(dir, p);
    if (!f.startsWith(path.resolve(dir)) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end('not found'); }
    res.writeHead(200, { 'content-type': T[path.extname(f)] || 'application/octet-stream' });
    fs.createReadStream(f).pipe(res);
  });
  return new Promise(r => srv.listen(port, '127.0.0.1', () => r(srv)));
}
module.exports = { serve };
if (require.main === module) serve(process.argv[2] || 'dist', +(process.argv[3] || 8766)).then(s => console.log('http://127.0.0.1:' + s.address().port));
