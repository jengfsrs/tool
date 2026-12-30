"""Run every question check on the generated exams in content/. CI runs this on each push.

    python3 tools/check_all.py            # fails on any problem that is not in tools/check_baseline.txt
    python3 tools/check_all.py <key>      # only the topic with this source key (what a build thread runs)
    python3 tools/check_all.py --rebase   # rewrite the baseline from what fails now (only after looking)

For each topic that has a source key: validate_csv.py on each of its CSVs, check_depth.py on depth sets, and
check_sources.py on the topic's refs. Past-exam imports (topics with no source key) are verbatim and skipped.
Sets written before a rule existed fail it today; those known failures are listed in tools/check_baseline.txt
so that only new problems stop a deploy. A new topic must pass everything: never add it to the baseline.
"""
import contextlib, io, json, os, subprocess, sys
T = os.path.dirname(os.path.abspath(__file__)); R = os.path.dirname(T); C = R + '/content/'
sys.path.insert(0, T)
import validate_csv
args = [a for a in sys.argv[1:] if not a.startswith('--')]
only = args[0] if args else None
BASE = T + '/check_baseline.txt'
baseline = set(open(BASE).read().split()) if os.path.exists(BASE) else set()
fails, ran = {}, 0

def note(name, out):
    lines = [l for l in out.strip().splitlines() if l and not l.startswith(('==', 'warning:'))]
    if not any(l.startswith('OK') for l in lines): fails[name] = [l for l in lines if 'slots,' not in l][:8]

cat = json.load(open(C + 'catalog.json', encoding='utf-8'))
for c in cat['classes']:
    for u in c['exams']:
        for t in u.get('topics', []):
            key = t.get('source')
            if not key or (only and key != only): continue
            files = [p['file'] for p in t.get('practice', [])]
            for p in t.get('practice', []):
                ran += 1
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    try: validate_csv.validate(C + p['file'])
                    except Exception as e: print('validator crashed: %r' % e)
                note('validate:' + p['file'], buf.getvalue())
                if p.get('depth'):
                    cmd = [sys.executable, T + '/check_depth.py', '--depth', str(p['depth']), C + p['file']]
                    if t['name'].endswith('(Lab)'): cmd.append('--lab')
                    r = subprocess.run(cmd, capture_output=True, text=True)
                    note('depth:' + p['file'], r.stdout + r.stderr)
            r = subprocess.run([sys.executable, T + '/check_sources.py', key] + [C + f for f in files], capture_output=True, text=True)
            note('sources:' + key, r.stdout + r.stderr)

if '--rebase' in sys.argv:
    open(BASE, 'w').write(''.join(k + '\n' for k in sorted(fails)))
    print('baseline rewritten: %d known failures' % len(fails)); sys.exit(0)
new = {k: v for k, v in fails.items() if k not in baseline}
fixed = sorted(k for k in baseline if k not in fails and (not only or k.split(':', 1)[1] == only))
for k, v in new.items(): print('FAIL ' + k + '\n  ' + '\n  '.join(v))
if fixed and not only: print('now passing, remove from the baseline: ' + ', '.join(fixed))
print('%d sets checked, %d known old failures, %d new' % (ran, len(fails) - len(new), len(new)))
sys.exit(1 if new else 0)
