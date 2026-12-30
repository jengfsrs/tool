"""Check a lecture's source links for the View source pop-up.

    python3 tools/check_sources.py <key> <questions csv> [<csv> ...]

Checks content/sources/<key>-refs.json against the CSVs, content/sources/<key>.json and the slide images
(content/slides/<key>/, or SLIDE_SRC/<key>/ for slides not imported yet, default the project files):
every question id has an entry with at least one slide or paragraph, slide images exist,
paragraph numbers are in range, and every quote in "q" is an exact piece of one of the entry's
paragraphs that doesn't start or end inside a **bold** span. Prints OK or the problems.

Cross-lecture refs (Jordan 2026-12-01): an entry's "x" list, [{"k": other source key, "n": lecture name,
"s", "p", "q"}], gets the same checks against that lecture's files. A reach-back item must carry one: a row
whose explanation names another lecture of the exam in parentheses, e.g. "(Gas Exchange I and II)", or whose
"c" cites "<Lecture name> lecture", fails without an "x" entry for that lecture.
"""
import csv, json, os, sys
EXAM = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'content')
SLIDE_SRC = os.environ.get('SLIDE_SRC', '/mnt/project-files/exam/slides')
key, csvs = sys.argv[1], sys.argv[2:]
refs = json.load(open(f'{EXAM}/sources/{key}-refs.json', encoding='utf-8'))
paras = json.load(open(f'{EXAM}/sources/{key}.json', encoding='utf-8'))['paras']
probs, ids, expl = [], [], {}
for f in csvs:
    for row in csv.DictReader(open(f, encoding='utf-8-sig')):
        ids.append(row['id']); expl[row['id']] = row.get('explanation') or ''
# lecture names of the other source keys (catalog topic name, else the transcript's lecture), and the
# keys of this lecture's own exam
cat = json.load(open(f'{EXAM}/catalog.json', encoding='utf-8'))
names, same_exam = {}, set()
for c in cat['classes']:
    for u in c['exams']:
        ks = [t['source'] for t in u.get('topics', []) if t.get('source')]
        for t in u.get('topics', []):
            if t.get('source'): names.setdefault(t['source'], t['name'])
        if key in ks: same_exam.update(ks)
def lecture_name(k):
    if k in names: return names[k]
    try: return json.load(open(f'{EXAM}/sources/{k}.json', encoding='utf-8'))['lecture']
    except Exception: return k
def check_links(qid, k, s, p, q, paras, label):
    for n in s:
        if not any(os.path.exists(f'{d}/{k}/{n:02d}.{e}') for d in (EXAM + '/slides', SLIDE_SRC) for e in ('jpg', 'webp')): probs.append(f'{qid}: {label}slide {n} has no image')
    for n in p:
        if not 0 <= n < len(paras): probs.append(f'{qid}: {label}paragraph {n} out of range')
    for quote in q:
        ok = False
        for n in p:
            if 0 <= n < len(paras) and not paras[n].get('tbl') and not paras[n].get('tex'):
                t = paras[n]['t']; i = t.find(quote)
                if i >= 0 and t[:i].count('**') % 2 == 0 and quote.count('**') % 2 == 0: ok = True; break
        if not ok: probs.append(f'{qid}: {label}quote not found as a clean piece of its paragraphs: {quote[:60]!r}')
xparas = {}
for qid in ids:
    r = refs.get(qid)
    if not r: probs.append(f'{qid}: no entry'); continue
    s, p, q = r.get('s', []), r.get('p', []), r.get('q', [])
    if not s and not p: probs.append(f'{qid}: no slides and no paragraphs')
    check_links(qid, key, s, p, q, paras, '')
    xkeys = set()
    for x in r.get('x', []):
        k = x.get('k')
        if not k or k == key or not os.path.exists(f'{EXAM}/sources/{k}.json'):
            probs.append(f'{qid}: x entry has no other lecture with a transcript: {k!r}'); continue
        xkeys.add(k)
        if not x.get('n'): probs.append(f'{qid}: x entry for {k} has no lecture name "n"')
        if not x.get('s') and not x.get('p'): probs.append(f'{qid}: x entry for {k} has no slides and no paragraphs')
        if k not in xparas: xparas[k] = json.load(open(f'{EXAM}/sources/{k}.json', encoding='utf-8'))['paras']
        check_links(qid, k, x.get('s', []), x.get('p', []), x.get('q', []), xparas[k], f'{k} ')
    # reach-back items must carry the earlier lecture's refs
    for k in same_exam | set(names):
        if k == key or k in xkeys: continue
        nm = lecture_name(k)
        if k in same_exam and '(' + nm + ')' in expl.get(qid, ''):
            probs.append(f'{qid}: explanation names "{nm}" but the entry has no x refs for {k}')
        elif any(c.startswith(nm + ' lecture') for c in r.get('c', [])):
            probs.append(f'{qid}: cites the {nm} lecture in "c" but has no x refs for {k}')
extra = sorted(set(refs) - set(ids))
if extra: probs.append('entries for ids not in the CSVs: ' + ', '.join(extra[:10]))
print('\n'.join(probs) if probs else f'OK: {len(ids)} questions, {sum(1 for i in ids if refs[i].get("q"))} with quotes')
sys.exit(1 if probs else 0)
