"""Copy the exam content from the Claude project's files into content/, the tree the site serves.

    python3 tools/import_project.py [--src /mnt/project-files]

Port of exam/build_site.py for one site holding every exam. Differences: images are written as plain
files (slides/<key>/NN.jpg, figures/<name>) instead of base64 packs, catalog.assets = "files" tells the page
so, and each exam's Anki deck ships as anki/<exam id>.apkg (catalog unit.anki.url). Study-guide page packs
(guides/<key>.json) stay packs because the page's guide viewer reads them that way.

Images are re-saved at their served size (slides 1280 px JPEG q72, figures 1600 px JPEG q82 unless the
original is smaller), so the repo never holds full-size originals. Unchanged files are left alone so git
only sees real changes. The page itself (exam/practice-exams.html) goes to page/practice-exams.html.
"""
import csv, hashlib, io, json, os, re, shutil, subprocess, sys, tempfile
from PIL import Image

args = sys.argv[1:]
ROOT = args[args.index('--src') + 1] if '--src' in args else '/mnt/project-files'
EXAM = ROOT + '/exam'
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = REPO + '/content'
problems, written = [], set()

def put(rel, data):
    """Write bytes to content/<rel> unless the file already holds exactly them."""
    dst = OUT + '/' + rel
    written.add(rel)
    if os.path.exists(dst) and open(dst, 'rb').read() == data: return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    open(dst, 'wb').write(data)

def copy(src, rel):
    if not os.path.exists(src): problems.append('missing ' + src); return False
    put(rel, open(src, 'rb').read()); return True

CACHE = os.environ.get('PACK_CACHE', '/tmp/pe-shrink-cache')
os.makedirs(CACHE, exist_ok=True)
def shrunk(path, size, quality, keep_smaller):
    raw = open(path, 'rb').read()
    key = CACHE + '/' + hashlib.sha1(raw + b'%d %d' % (size, quality)).hexdigest()
    if os.path.exists(key): return open(key, 'rb').read()
    im = Image.open(io.BytesIO(raw))
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGBA'); bg = Image.new('RGB', im.size, (255, 255, 255)); bg.paste(im, mask=im.split()[3]); im = bg
    else:
        im = im.convert('RGB')
    im.thumbnail((size, size), Image.LANCZOS)
    o = io.BytesIO(); im.save(o, 'JPEG', quality=quality, optimize=True, progressive=True)
    data = o.getvalue()
    if keep_smaller and len(raw) <= len(data): data = raw
    open(key, 'wb').write(data)
    return data

cat = json.load(open(EXAM + '/catalog.json'))
cat.pop('_readme', None)
cat['assets'] = 'files'
ids = set()

# Anki: the whole-exam deck per exam, as a plain .apkg
for c in cat['classes']:
    for u in c['exams']:
        adir = EXAM + '/anki/out/' + u['id']
        if not os.path.exists(adir + '/manifest.json'): continue
        am = json.load(open(adir + '/manifest.json'))
        newest = 0
        for key, e in am['topics'].items():
            t = next((t for t in u.get('topics', []) if t['name'] == e['topic']), None)
            if not t: problems.append('anki deck for unknown topic ' + e['topic']); continue
            st = json.load(open(EXAM + '/anki/state/' + key + '.json'))
            upd = max((r['mod'] for r in st['cards'].values()), default=0)
            newest = max(newest, upd)
            t['anki'] = {'version': e['version'], 'cards': e['cards'], 'date': e['date'], 'updated': upd}
        rel = 'anki/' + u['id'] + '.apkg'
        if copy(adir + '/exam.apkg', rel):
            u['anki'] = {'url': rel, 'version': am['version'], 'cards': am['cards'], 'date': am['date'], 'updated': newest}

# cross-lecture refs: other lectures' slides a question cites ("x" entries)
site_keys = [t['source'] for c in cat['classes'] for u in c['exams'] for t in u.get('topics', []) if t.get('source')]
xused = {}
for k in site_keys:
    rf = EXAM + '/sources/' + k + '-refs.json'
    if not os.path.exists(rf): continue
    for v in json.load(open(rf)).values():
        for x in v.get('x', []): xused.setdefault(x['k'], set()).update(x.get('s', []))

def slides(key, used):
    sdir = EXAM + '/slides/' + key
    if not os.path.isdir(sdir): problems.append('missing ' + sdir); return
    for name in sorted(os.listdir(sdir)):
        if name in used: put('slides/%s/%s' % (key, name), shrunk(sdir + '/' + name, 1280, 72, False))

for c in cat['classes']:
    for u in c['exams']:
        for t in u.get('topics', []):
            for p in t.get('practice', []):
                if p['id'] in ids: problems.append('duplicate id ' + p['id'])
                ids.add(p['id'])
                src = ROOT + '/' + p['file']
                if not copy(src, p['file']): continue
                for row in csv.DictReader(io.open(src, encoding='utf-8')):
                    img = (row.get('image') or '').strip()
                    if not img or img.startswith(('data:', 'https:')) or 'figures/' + img in written: continue
                    fsrc = EXAM + '/figures/' + img
                    if not os.path.exists(fsrc): problems.append('missing figure ' + fsrc); continue
                    put('figures/' + img, shrunk(fsrc, 1600, 82, True))
            key = t.get('source')
            if not key: continue
            for name in (key + '.json', key + '-refs.json'):
                copy(EXAM + '/sources/' + name, 'sources/' + name)
            g = t.get('guide')
            if g and copy(EXAM + '/' + g, g):
                gpack = g[:-4] + '.json'
                if gpack not in written:
                    with tempfile.TemporaryDirectory() as td:
                        subprocess.run(['pdftoppm', '-r', '150', '-jpeg', '-jpegopt', 'quality=85', EXAM + '/' + g, td + '/p'], check=True, stderr=subprocess.DEVNULL)
                        pages = sorted(os.listdir(td), key=lambda n: int(re.findall(r'\d+', n)[-1]))
                        import base64
                        pk = {'%02d' % (i + 1): base64.b64encode(shrunk(td + '/' + n, 1700, 80, True)).decode() for i, n in enumerate(pages)}
                    put(gpack, json.dumps(pk, separators=(',', ':')).encode())
            tp = t.get('transcriptPdf')
            if tp: copy(EXAM + '/' + tp, tp)
            used = set('%02d.jpg' % n for n in xused.get(key, ()))
            rf = EXAM + '/sources/' + key + '-refs.json'
            if os.path.exists(rf):
                for v in json.load(open(rf)).values():
                    used.update('%02d.jpg' % n for n in v.get('s', []))
            slides(key, used)
for key in sorted(set(xused) - set(site_keys)):
    if copy(EXAM + '/sources/' + key + '.json', 'sources/' + key + '.json') and xused[key]:
        slides(key, set('%02d.jpg' % n for n in xused[key]))

put('catalog.json', json.dumps(cat, indent=1, ensure_ascii=False).encode())
if problems: sys.exit('\n'.join(problems))

# files no longer referenced leave the tree
gone = 0
for dp, _, fs in os.walk(OUT):
    for f in fs:
        rel = os.path.relpath(dp + '/' + f, OUT)
        if rel not in written: os.remove(dp + '/' + f); gone += 1
os.makedirs(REPO + '/page', exist_ok=True)
shutil.copy(EXAM + '/practice-exams.html', REPO + '/page/practice-exams.html')
size = sum(os.path.getsize(OUT + '/' + r) for r in written)
print('%d files, %.1f MB, %d removed' % (len(written), size / 1e6, gone))
