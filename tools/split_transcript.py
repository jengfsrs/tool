"""Split a cleaned lecture transcript (.md) into numbered paragraphs for the source pop-up.

    python3 tools/split_transcript.py <transcript.md> content/sources/<key>.json "<Lecture name>" [mathjax node_modules dir]

Output: {"lecture": name, "paras": [{"h": "Section › Subsection", "t": markdown, ...}]}
  li: true      a list item
  tbl: [[...]]  a markdown table (header row first, separator row dropped)
  tex: true     a ```latex block; "svg" holds it pre-rendered when a mathjax-full node_modules
                dir is given (see tools/tex2svg.cjs), otherwise the page shows the raw LaTeX
Paragraph numbers (list index) are what the refs files point at, so re-splitting an edited
transcript can shift them; re-check the refs file afterwards (tools/check_sources.py).
"""
import json, os, re, subprocess, sys
src, out, name = sys.argv[1], sys.argv[2], sys.argv[3]
mj = sys.argv[4] if len(sys.argv) > 4 else None
h2 = h3 = ''
paras, buf = [], []
started = False
fence = None
UNESC = re.compile(r'\\([\[\]*_`#()\\.+!{}<>|-])')
def head(): return h2 + (' › ' + h3 if h3 else '')
def flush():
    global buf
    if buf:
        text = ' '.join(x.strip() for x in buf).strip()
        if text:
            para = {'h': head(), 't': UNESC.sub(r'\1', text)}
            # markdown table: keep the rows as cells (separator row dropped) so the page can draw it
            if all(x.strip().startswith('|') for x in buf):
                para['tbl'] = [[UNESC.sub(r'\1', c.strip()) for c in x.strip().strip('|').split('|')] for x in buf
                               if not re.match(r'^\s*\|[\s|:-]+\|\s*$', x)]
            paras.append(para)
    buf = []
for line in open(src, encoding='utf-8'):
    line = line.rstrip('\n')
    if fence is not None:
        if line.strip().startswith('```'):
            paras.append({'h': head(), 't': '\n'.join(fence).strip(), 'tex': True}); fence = None
        else: fence.append(line)
        continue
    if line.strip().startswith('```') and started:
        flush(); fence = []; continue
    if line.startswith('## '):
        flush(); h2, h3, started = line[3:].strip(), '', True; continue
    if line.startswith('### '):
        flush(); h3 = line[4:].strip(); continue
    if not started or line.startswith('# '): continue
    if not line.strip(): flush(); continue
    m = re.match(r'\s*(?:[-*]|\d+\.)\s+(.*)', line)
    if m:
        flush(); buf = [m.group(1)]; flush(); paras[-1]['li'] = True; continue
    buf.append(line)
flush()
tex = [p for p in paras if p.get('tex')]
if tex and mj:
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools', 'tex2svg.cjs')
    res = subprocess.run(['node', tool], input=json.dumps([p['t'] for p in tex]), capture_output=True, text=True,
                         env=dict(os.environ, NODE_PATH=mj), check=True)
    for p, svg in zip(tex, json.loads(res.stdout)): p['svg'] = svg
elif tex:
    print('warning: %d equations left as raw LaTeX (pass a mathjax-full node_modules dir)' % len(tex), file=sys.stderr)
json.dump({'lecture': name, 'paras': paras}, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print(len(paras), 'paragraphs,', len(tex), 'equations')
