"""Helpers for writing a question set as Python: row() builds a CSV row, Set collects rows with their source
refs (quotes are looked up in content/sources/<key>.json) and write() saves the CSV. Refs go to
content/sources/<key>-refs.json. Use this instead of writing a new helper for each topic.

    import sys; sys.path.insert(0, "tools"); from qlib import *
"""
import csv, json, os, re, sys
CONTENT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "content")
COLS = ["id","topic","styles","stem","option_count","option_a","option_b","option_c","option_d","option_e","option_f","option_g","correct","pinned","shuffle","explanation","image","vars"]
ALL = "All of the above are correct."
NONE = "None of the above are correct."
MISSING = []
class Src:
    def __init__(self, key):
        self.key = key
        self.paras = [p['t'] for p in json.load(open(f'{CONTENT}/sources/{key}.json', encoding='utf-8'))['paras']]
    def find(self, phrase):
        for i, t in enumerate(self.paras):
            plain, mp = [], []
            j = 0
            while j < len(t):
                if t.startswith('**', j): j += 2; continue
                plain.append(t[j]); mp.append(j); j += 1
            plain = ''.join(plain)
            k = plain.find(phrase)
            if k < 0: continue
            s = mp[k]; e = mp[k + len(phrase) - 1] + 1
            if t[:s].count('**') % 2: s = t.rfind('**', 0, s)
            if t[:e].count('**') % 2: e = t.find('**', e) + 2
            return i, t[s:e]
        MISSING.append(phrase); return None, None
def row(id, topic, styles, stem, opts, correct, expl, pinned='', shuffle=None, image='', vars=''):
    n = len(opts)
    if shuffle is None or (shuffle == 'none' and not ({'ar','combo'} & set(styles.split(';'))) and not pinned):
        shuffle = 'pin' if pinned else 'all'
    if shuffle == 'fixed': shuffle = 'none'
    r = dict(zip(COLS, [""]*18))
    r.update(id=id, topic=topic, styles=styles, stem=stem, option_count=str(n), correct=correct, pinned=pinned,
             shuffle=shuffle, explanation=expl, image=image, vars=vars)
    for L, o in zip("abcdefg", opts): r['option_' + L] = o
    return r
def V(*vs):
    # vs: ('T'|'F', text, why)
    return ' || '.join(f'[{t}] {x} :: {w}' for t, x, w in vs)
class Set:
    def __init__(self, src, path):
        self.src = src; self.path = path; self.rows = []; self.refs = {}
    def add(self, r, s, quotes, x=None):
        p, q = [], []
        for ph in quotes:
            i, qq = self.src.find(ph)
            if i is None: continue
            if i not in p: p.append(i)
            if qq not in q: q.append(qq)
        ref = {"s": s, "p": p[:4], "q": q[:4]}
        if x: ref["x"] = x
        self.rows.append(r); self.refs[r['id']] = ref
    def write(self):
        import random, hashlib
        for r in self.rows:
            if r['shuffle'] != 'all' or r['correct'] not in 'ABCDEFG' or 'vary' in r['styles']: continue
            k = int(r['option_count']); opts = [r['option_' + L] for L in 'abcdefg'[:k]]
            key = opts['ABCDEFG'.index(r['correct'])]
            rnd = random.Random(hashlib.md5(r['id'].encode()).hexdigest()); rnd.shuffle(opts)
            for L, o in zip('abcdefg', opts): r['option_' + L] = o
            r['correct'] = 'ABCDEFG'[opts.index(key)]
        with open(self.path, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, COLS, quoting=csv.QUOTE_ALL); w.writeheader(); w.writerows(self.rows)
        return self.refs
def finish(key, sets):
    refs = {}
    for s in sets: refs.update(s.write())
    path = f'{CONTENT}/sources/{key}-refs.json'
    try: old = json.load(open(path))
    except Exception: old = {}
    old.update(refs)
    json.dump(old, open(path, 'w'), ensure_ascii=False, indent=0)
    if MISSING: print('MISSING QUOTES:', *MISSING, sep='\n  ')
    print('rows', sum(len(s.rows) for s in sets))
