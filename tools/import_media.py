"""Copy one topic's pictures and PDFs from the Claude project's files into content/, at their served size.

    python3 tools/import_media.py <source key> [--guide <pdf>] [--transcript-pdf <pdf>] [--src /mnt/project-files]
    python3 tools/import_media.py <source key> --force     # after re-cropping a figure or re-rendering slides
    python3 tools/import_media.py --all [--prune]
    python3 tools/import_media.py <slugged topic name>  # a topic with no source key: its figures only

The repo is the home of the text: content/catalog.json, content/questions/*.csv and content/sources/*.json are
written and edited here, and this script never touches them. It only brings in what is too big to author in git:

  slides    the slides the topic's refs cite (content/sources/<key>-refs.json, "s" and "x"), from
            <src>/exam/slides/<key>/NN.jpg, re-saved at 1280 px WebP q70
  figures   the figures the topic's CSVs name in their image column, from <src>/exam/figures/, re-saved at
            1600 px WebP q78 unless the original is smaller
  guide     the topic's catalog "guide" (guides/<key>.pdf), from --guide or <src>/exam/guides/<key>.pdf, with its
            pictures brought down to 200 ppi, plus its page pack guides/<key>.json (WebP pages) for the viewer

File names stay as the page and the CSVs know them (NN.jpg, name.png) while the bytes are WebP: browsers read an
image by its content, not its name, and keeping the names means no question, ref or saved progress changes.
  transcript PDF   the topic's "transcriptPdf", from --transcript-pdf or <src>/exam/transcripts/<key>.pdf

Needs Pillow, pdftoppm (poppler) and, for guides, pymupdf (pip install pymupdf).
One topic takes seconds. Files that already hold the same bytes are left alone, so git only sees real changes.
A file already in content/ whose source is missing is kept (the repo copy is then the only copy).
--all does every topic (minutes, it reads everything over the network drive); --prune with --all also removes
media no topic uses any more.
"""
import base64, csv, hashlib, io, json, os, re, subprocess, sys, tempfile
from PIL import Image

args = sys.argv[1:]
def opt(name):
    return args[args.index(name) + 1] if name in args else None
ROOT = opt('--src') or '/mnt/project-files'
EXAM = ROOT + '/exam'
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = REPO + '/content'
ALL = '--all' in args
FORCE = '--force' in args
REPACK = '--repack' in args  # rebuild every guide's page pack (after changing how pages are saved)
keys = [a for i, a in enumerate(args) if not a.startswith('--') and (i == 0 or args[i - 1] not in ('--src', '--guide', '--transcript-pdf'))]
if not ALL and len(keys) != 1: sys.exit(__doc__)
problems, used, changed = [], set(), []

def put(rel, data):
    used.add(rel)
    dst = OUT + '/' + rel
    if os.path.exists(dst) and open(dst, 'rb').read() == data: return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    open(dst, 'wb').write(data); changed.append(rel)

def have(rel):
    used.add(rel); return os.path.exists(OUT + '/' + rel)

def shrunk(path, size, quality, keep_smaller):
    raw = open(path, 'rb').read()
    im = Image.open(io.BytesIO(raw))
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGBA'); bg = Image.new('RGB', im.size, (255, 255, 255)); bg.paste(im, mask=im.split()[3]); im = bg
    else:
        im = im.convert('RGB')
    im.thumbnail((size, size), Image.LANCZOS)
    o = io.BytesIO(); im.save(o, 'WEBP', quality=quality, method=6)
    data = o.getvalue()
    return raw if keep_smaller and len(raw) <= len(data) else data

def media(rel, src, make):
    """content/<rel> from src. With one topic, a file already in content/ is kept as it is (fast, and a fresh
    clone has no usable file dates); --force or --all re-reads the source and rewrites it if the bytes differ."""
    if not os.path.exists(src):
        if not have(rel): problems.append('missing %s (and no content/%s)' % (src, rel))
        return
    if not ALL and not FORCE and have(rel): return
    put(rel, make(src))

def slides(key, nums):
    for n in sorted(nums):
        name = '%02d.jpg' % n
        media('slides/%s/%s' % (key, name), '%s/slides/%s/%s' % (EXAM, key, name), lambda s: shrunk(s, 1280, 70, False))

def guide_pack(pdf):
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-r', '150', '-jpeg', '-jpegopt', 'quality=85', pdf, td + '/p'], check=True, stderr=subprocess.DEVNULL)
        pages = sorted(os.listdir(td), key=lambda n: int(re.findall(r'\d+', n)[-1]))
        pk = {'%02d' % (i + 1): base64.b64encode(shrunk(td + '/' + n, 1700, 78, True)).decode() for i, n in enumerate(pages)}
    return json.dumps(pk, separators=(',', ':')).encode()

def guide_pdf(src):
    """The guide PDF with its pictures brought down to 200 ppi (the originals embed them at about 350 ppi, five to
    ten times the bytes). A PDF this script already shrank is marked in its keywords and returned as it is."""
    import pymupdf
    raw = open(src, 'rb').read()
    d = pymupdf.open(stream=raw, filetype='pdf')
    if 'pe-shrunk' in (d.metadata.get('keywords') or ''): return raw
    d.rewrite_images(dpi_threshold=230, dpi_target=200, quality=80)
    md = dict(d.metadata); md['keywords'] = ((md.get('keywords') or '') + ' pe-shrunk').strip(); d.set_metadata(md)
    data = d.tobytes(garbage=4, deflate=True)
    return data if len(data) < len(raw) else raw

def topic(t):
    key = t.get('source')
    for p in t.get('practice', []):
        f = OUT + '/' + p['file']
        if not os.path.exists(f): problems.append('catalog names %s but the file is not in content/' % p['file']); continue
        for row in csv.DictReader(io.open(f, encoding='utf-8')):
            img = (row.get('image') or '').strip()
            if img and not img.startswith(('data:', 'https:')):
                media('figures/' + img, EXAM + '/figures/' + img, lambda s: shrunk(s, 1600, 78, True))
    if not key: return  # a past-exam import: figures only
    rf = OUT + '/sources/%s-refs.json' % key
    cited, xcited = set(), {}
    if os.path.exists(rf):
        for v in json.load(open(rf, encoding='utf-8')).values():
            cited.update(v.get('s', []))
            for x in v.get('x', []): xcited.setdefault(x['k'], set()).update(x.get('s', []))
    else: problems.append('no content/sources/%s-refs.json' % key)
    if not os.path.exists(OUT + '/sources/%s.json' % key): problems.append('no content/sources/%s.json' % key)
    slides(key, cited)
    for k, nums in xcited.items():
        if not os.path.exists(OUT + '/sources/%s.json' % k): problems.append('x refs cite %s but content/sources/%s.json is missing' % (k, k))
        slides(k, nums)
    g = t.get('guide')
    if g:
        src = (opt('--guide') if not ALL else None) or EXAM + '/' + g
        if not os.path.exists(src) and os.path.exists(OUT + '/' + g): src = OUT + '/' + g  # the repo copy is the only copy
        before = len(changed)
        media(g, src, guide_pdf)
        if os.path.exists(OUT + '/' + g):
            pack = g[:-4] + '.json'
            if len(changed) > before or FORCE or REPACK or not have(pack): put(pack, guide_pack(OUT + '/' + g))
            else: used.add(pack)
    tp = t.get('transcriptPdf')
    if tp: media(tp, (opt('--transcript-pdf') if not ALL else None) or EXAM + '/' + tp, lambda s: open(s, 'rb').read())

cat = json.load(open(OUT + '/catalog.json', encoding='utf-8'))
topics = [t for c in cat['classes'] for u in c['exams'] for t in u.get('topics', [])]
def slug(name): return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
# a topic with no source key (lecturer question sets only) is named by its slugged name: "Case Studies and Review Questions" -> case-studies-and-review-questions
todo = topics if ALL else [t for t in topics if t.get('source') == keys[0] or (not t.get('source') and slug(t['name']) == keys[0])]
if not todo: sys.exit('no topic in content/catalog.json has "source": "%s" (or, with no source, that slugged name)' % keys[0])
for t in todo: topic(t)
if problems: print('\n'.join(problems))
gone = 0
if ALL and '--prune' in args and not problems:
    for d in ('slides', 'figures', 'guides', 'transcripts'):
        for dp, _, fs in os.walk(OUT + '/' + d):
            for f in fs:
                rel = os.path.relpath(dp + '/' + f, OUT)
                if rel not in used: os.remove(dp + '/' + f); gone += 1
print('%d topic(s), %d media files in use, %d written, %d removed' % (len(todo), len(used), len(changed), gone))
for rel in changed[:40]: print('  ' + rel)
sys.exit(1 if problems else 0)
