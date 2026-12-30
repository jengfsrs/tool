"""Hand finished work to the release thread, which is the only thread that pushes to GitHub (Jordan 2026-12-30).

A thread that builds a topic or changes the page works in its own clone, never pushes and never opens a pull
request. When its work passes the checks it packs it:

    python3 tools/handoff.py pack <name> --summary "<one line: what changed>" [--topic <source key> ...]
                             [--guide <key>=<pdf>] [--transcript-pdf <key>=<pdf>] [--big]

That writes /mnt/project-files/outbox/<name>/ with change.patch (everything that differs from origin/main, text
and code; committed or not) and handoff.json (summary, topics, check results), then prints the message to send to
the release thread. Media is not packed: for each --topic the release thread runs tools/import_media.py, which
reads the slides and figures from the project files. pack refuses if tools/check_all.py or the unit tests fail.
--big marks a change to login, sync or saved progress (anything under pwa/ or supabase/ is marked by itself):
those go out as a pull request for Jordan to merge; everything else is published straight to main.

The release thread:

    python3 tools/handoff.py list            # what is waiting
    python3 tools/handoff.py apply <name>    # apply the patch (3-way), import media, run every check, commit
    python3 tools/handoff.py done <name>     # after it is published: move it to outbox/done/
"""
import json, os, shutil, subprocess, sys, tempfile, time
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTBOX = os.environ.get('PE_OUTBOX', '/mnt/project-files/outbox')
MEDIA = ('content/slides', 'content/figures', 'content/guides', 'content/transcripts')

def sh(cmd, env=None, check=True, binary=False):
    r = subprocess.run(cmd, cwd=R, capture_output=True, env=env)
    if check and r.returncode: sys.exit('%s failed:\n%s' % (' '.join(cmd), (r.stdout + r.stderr).decode(errors='replace')[-3000:]))
    return r.stdout if binary else r.stdout.decode(errors='replace')

def run(cmd):
    r = subprocess.run(cmd, cwd=R, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()

def checks(topics):
    out, ok = {}, True
    for cmd in ([[sys.executable, 'tools/check_all.py', k] for k in topics] or [[sys.executable, 'tools/check_all.py']]) + [['node', '--test', 'test/host.test.js']]:
        code, text = run(cmd); ok = ok and code == 0
        out[' '.join(cmd[1:])] = {'ok': code == 0, 'tail': text[-1500:]}
    return ok, out

def args_of(argv):
    pos, opt = [], {'--topic': [], '--guide': [], '--transcript-pdf': [], '--summary': [], '--big': False}
    it = iter(argv)
    for a in it:
        if a == '--big': opt['--big'] = True
        elif a in opt: opt[a].append(next(it))
        else: pos.append(a)
    return pos, opt

def pack(argv):
    pos, opt = args_of(argv)
    if len(pos) != 1 or not opt['--summary']: sys.exit(__doc__)
    name = pos[0]
    subprocess.run(['git', 'fetch', '-q', 'origin', 'main'], cwd=R)
    base = sh(['git', 'merge-base', 'HEAD', 'origin/main']).strip()
    with tempfile.TemporaryDirectory() as td:  # a throwaway index, so untracked files are included and nothing is staged
        env = dict(os.environ, GIT_INDEX_FILE=td + '/index')
        sh(['git', 'read-tree', 'HEAD'], env); sh(['git', 'add', '-A'], env)
        ex = [':!' + m for m in MEDIA] + [':!dist']
        patch = sh(['git', 'diff', '--cached', '--binary', base, '--', '.'] + ex, env, binary=True)
        files = sh(['git', 'diff', '--cached', '--name-only', base, '--', '.'] + ex, env).split()
    if not files: sys.exit('nothing differs from origin/main')
    ok, res = checks(opt['--topic'])
    if not ok:
        for k, v in res.items():
            if not v['ok']: print('FAILED: ' + k + '\n' + v['tail'])
        sys.exit('fix the failures above, then pack again')
    pair = lambda xs: dict(x.split('=', 1) for x in xs)
    big = opt['--big'] or any(f.startswith(('pwa/', 'supabase/')) for f in files)
    d = OUTBOX + '/' + name
    os.makedirs(d, exist_ok=True)
    open(d + '/change.patch', 'wb').write(patch)
    json.dump({'name': name, 'summary': opt['--summary'][0], 'base': base, 'files': files, 'topics': opt['--topic'],
               'guide': pair(opt['--guide']), 'transcriptPdf': pair(opt['--transcript-pdf']), 'big': big,
               'checks': res, 'packed': time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())},
              open(d + '/handoff.json', 'w'), indent=1)
    print('packed %s: %d files, %d KB patch%s' % (d, len(files), len(patch) // 1024, ' (big change: goes out as a pull request)' if big else ''))
    print('Now message the release thread: "Handoff %s is ready in the outbox: %s"' % (name, opt['--summary'][0]))

def load(name):
    d = OUTBOX + '/' + name
    if not os.path.exists(d + '/handoff.json'): sys.exit('no handoff ' + d)
    return d, json.load(open(d + '/handoff.json'))

def merge_catalog(d, h):
    """Two handoffs packed from the same main each add a topic to one exam, so their patches collide in
    catalog.json. Merge as data: what this handoff added or changed against its base goes onto the current file.
    New topics are appended to their exam; put them in card order by hand if the order matters."""
    C = 'content/catalog.json'
    base = json.loads(sh(['git', 'show', h['base'] + ':' + C]))
    ours = json.loads(sh(['git', 'show', 'HEAD:' + C]))
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(td + '/content'); open(td + '/' + C, 'w', encoding='utf-8').write(sh(['git', 'show', h['base'] + ':' + C]))
        r = subprocess.run(['git', 'apply', '--include=' + C, d + '/change.patch'], cwd=td, capture_output=True, text=True)
        if r.returncode: sys.exit('could not rebuild the handoff\'s catalog: ' + r.stderr[-1000:])
        theirs = json.load(open(td + '/' + C, encoding='utf-8'))
    exams = lambda cat: {u['id']: u for c in cat['classes'] for u in c['exams']}
    if [c['id'] for c in theirs['classes']] != [c['id'] for c in base['classes']] or set(exams(theirs)) != set(exams(base)):
        sys.exit('the handoff adds or removes a class or an exam; merge content/catalog.json by hand')
    B, O, T = exams(base), exams(ours), exams(theirs)
    for uid, t in T.items():
        b, o = B[uid], O[uid]
        for k, v in t.items():
            if k != 'topics' and b.get(k) != v: o[k] = v
        bt = {x['name']: x for x in b.get('topics', [])}
        for x in t.get('topics', []):
            if bt.get(x['name']) == x: continue
            names = [y['name'] for y in o.setdefault('topics', [])]
            if x['name'] in names: o['topics'][names.index(x['name'])] = x
            else: o['topics'].append(x)
    open(R + '/' + C, 'w', encoding='utf-8').write(json.dumps(ours, indent=1, ensure_ascii=False))

def apply(argv):
    d, h = load(argv[0])
    if sh(['git', 'status', '--porcelain']).strip(): sys.exit('the working tree is not clean; commit or stash first')
    r = subprocess.run(['git', 'apply', '--3way', '--index', d + '/change.patch'], cwd=R, capture_output=True, text=True)
    if r.returncode:
        unmerged = sh(['git', 'diff', '--name-only', '--diff-filter=U']).split()
        if unmerged != ['content/catalog.json']: sys.exit('patch did not apply cleanly (resolve by hand, then commit):\n' + r.stderr[-3000:])
        merge_catalog(d, h); sh(['git', 'add', 'content/catalog.json'])
        print('catalog.json: both sides added topics to the same list; merged them (check the card order)')
    for k in h['topics']:
        cmd = [sys.executable, 'tools/import_media.py', k]
        if k in h['guide']: cmd += ['--guide', h['guide'][k]]
        if k in h['transcriptPdf']: cmd += ['--transcript-pdf', h['transcriptPdf'][k]]
        code, text = run(cmd); print(text.splitlines()[0] if text else '')
        if code: sys.exit('media import failed for %s:\n%s' % (k, text))
    for cmd in ([sys.executable, 'tools/check_all.py'], ['node', '--test', 'test/host.test.js'], [sys.executable, 'build.py']):
        code, text = run(cmd); print((text.splitlines() or [''])[-1])
        if code: sys.exit('%s failed, nothing committed:\n%s' % (' '.join(cmd[1:]), text[-3000:]))
    sh(['git', 'add', '-A'])
    sh(['git', 'commit', '-q', '-m', h['summary'] + '\n\nHandoff: ' + h['name'] + ' (packed ' + h['packed'] + ')'])
    print('committed: %s%s' % (h['summary'], '  [BIG: publish as a pull request]' if h['big'] else ''))

def listing(_):
    names = sorted(n for n in (os.listdir(OUTBOX) if os.path.isdir(OUTBOX) else []) if os.path.exists(OUTBOX + '/' + n + '/handoff.json'))
    for n in names:
        h = json.load(open(OUTBOX + '/' + n + '/handoff.json'))
        print('%s  %s  %s%s  (%d files)' % (h['packed'], n, h['summary'], '  [BIG]' if h['big'] else '', len(h['files'])))
    if not names: print('outbox is empty')

def done(argv):
    d, _ = load(argv[0]); os.makedirs(OUTBOX + '/done', exist_ok=True)
    shutil.move(d, OUTBOX + '/done/' + argv[0] + time.strftime('-%Y%m%d-%H%M', time.gmtime())); print('moved to outbox/done/')

if __name__ == '__main__':
    cmds = {'pack': pack, 'apply': apply, 'list': listing, 'done': done}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds or (sys.argv[1] in ('apply', 'done') and len(sys.argv) != 3): sys.exit(__doc__)
    cmds[sys.argv[1]](sys.argv[2:])
