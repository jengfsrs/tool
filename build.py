"""Build the site into dist/ for GitHub Pages.

    python3 build.py

content/   the served tree: catalog.json, questions/ and sources/ are written here; slides/, figures/, guides/
           and transcripts/ are copied in by tools/import_media.py
page/      practice-exams.html, the exam page (shared with the claude.ai artifacts)
pwa/       host.js (Supabase sync, downloads, Account dialog), config.js, sw.js, register.js, manifest, icons
vendor/    math.js for the calculator

Writes index.html (the page with the app head and host scripts), offline.json (each exam's media files and
size, for "Save offline"), media.json (hash per media file, so a deploy only re-downloads what changed) and
sw.js (shell file list + a version hash, so every deploy gets a fresh offline cache).
"""
import csv, hashlib, io, json, os, re, shutil, sys

root = os.path.dirname(os.path.abspath(__file__))
C, W = root + '/content/', root + '/pwa/'
out = root + '/dist/'
read = lambda f: open(f, encoding='utf-8').read()
MEDIA = ('slides/', 'figures/', 'guides/', 'transcripts/')

shutil.rmtree(out, ignore_errors=True)
shutil.copytree(C, out)
shutil.copytree(W + 'icons', out + 'icons')
os.makedirs(out + 'vendor')
shutil.copy(root + '/vendor/math.js', out + 'vendor/math.js')
for f in ('manifest.webmanifest', 'host.js', 'config.js'):
    shutil.copy(W + f, out + f)

# index.html: the page plus the app head; host.js must run before the page script
page = read(root + '/page/practice-exams.html')
head = ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        '<meta name="robots" content="noindex, nofollow">'
        '<link rel="manifest" href="manifest.webmanifest"><meta name="theme-color" content="#21314d">'
        '<link rel="apple-touch-icon" href="icons/apple-touch-icon.png"><link rel="icon" href="icons/icon-192.png">'
        '<meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">'
        '<meta name="apple-mobile-web-app-title" content="Jeng FSRS"><meta name="apple-mobile-web-app-status-bar-style" content="default">'
        # iOS home screen apps blur ~105pt under the status bar unless an opaque, fixed, full-width box sits at the
        # top center (WebKit's edge color check, see github.com/rexdotsh/ios-pwa-top-blur). The strip is that box.
        '<style>.top-edge{display:none}@media (display-mode: standalone){.top-edge{display:block;position:fixed;'
        'top:0;left:0;right:0;height:calc(12px + env(safe-area-inset-top, 0px));z-index:45;background-color:var(--bg)}}</style>'
        '<script src="config.js"></script><script src="host.js"></script>\n')
assert page.lstrip().startswith('<title>'), 'page should start with its <title>'
page = re.sub(r'<title>[^<]*</title>', '<title>Jeng FSRS</title>', page, count=1)
i = page.index('</style>') + len('</style>')
page = head + page[:i] + '\n</head><body><div class="top-edge" aria-hidden="true"></div>' + page[i:] + '\n<script>' + read(W + 'register.js').replace('</script', '<\\/script') + '</script>\n</body></html>\n'
open(out + 'index.html', 'w', encoding='utf-8').write(page)
open(out + 'robots.txt', 'w').write('User-agent: *\nDisallow: /\n')
open(out + '.nojekyll', 'w').close()

# every file under dist, relative
allf = sorted(os.path.relpath(os.path.join(dp, f), out) for dp, _, fs in os.walk(out) for f in fs)
media = {f: hashlib.sha256(open(out + f, 'rb').read()).hexdigest()[:12] for f in allf if f.startswith(MEDIA)}
open(out + 'media.json', 'w').write(json.dumps(media, separators=(',', ':')))

# offline.json: per exam, the media files its topics use
cat = json.load(open(out + 'catalog.json'))
refs = {}
def ref(key):
    if key not in refs:
        p = out + 'sources/' + key + '-refs.json'
        refs[key] = json.load(open(p)) if os.path.exists(p) else {}
    return refs[key]
units = []
for c in cat['classes']:
    for u in c['exams']:
        files = set()
        for t in u.get('topics', []):
            for p in t.get('practice', []):
                for row in csv.DictReader(io.open(out + p['file'], encoding='utf-8')):
                    img = (row.get('image') or '').strip()
                    if img and 'figures/' + img in media: files.add('figures/' + img)
            k = t.get('source')
            if k:
                for v in ref(k).values():
                    for n in v.get('s', []): files.add('slides/%s/%02d.jpg' % (k, n))
                    for x in v.get('x', []):
                        for n in x.get('s', []): files.add('slides/%s/%02d.jpg' % (x['k'], n))
            for f in (t.get('guide'), (t.get('guide') or '')[:-4] + '.json' if t.get('guide') else None, t.get('transcriptPdf')):
                if f: files.add(f)
        files = sorted(f for f in files if f in media)
        if files:
            units.append({'id': u['id'], 'title': u.get('title') or (c['name'] + ' ' + u['name']), 'files': files,
                          'bytes': sum(os.path.getsize(out + f) for f in files)})
open(out + 'offline.json', 'w').write(json.dumps({'units': units}, separators=(',', ':')))

# service worker: the shell is everything that isn't media
shell = ['./'] + sorted(set(f for f in allf + ['media.json', 'offline.json'] if not f.startswith(MEDIA) and f not in ('sw.js', '.nojekyll')))
h = hashlib.sha256()
for f in shell[1:]: h.update(f.encode()); h.update(open(out + f, 'rb').read())
ver = h.hexdigest()[:12]
open(out + 'sw.js', 'w').write(read(W + 'sw.js').replace('__VERSION__', ver).replace('__FILES__', json.dumps(shell)))
size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(out) for f in fs)
print('dist/ version %s: %d files, %.0f MB (shell %d files)' % (ver, len(allf) + 4, size / 1e6, len(shell)))
if size > 950e6: sys.exit('dist/ is over 950 MB; GitHub Pages allows 1 GB')
