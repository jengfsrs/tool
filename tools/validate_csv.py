import csv, re, os

COLS = ["id","topic","styles","stem","option_count",
        "option_a","option_b","option_c","option_d","option_e","option_f","option_g",
        "correct","pinned","shuffle","explanation","image","vars"]
LETTERS = "ABCDEFG"
STYLES = {"std","combo","neg","trap","predict","calc","ident","ar","fig","vary","mc","rotate"}
# figures: the repo's content/figures, plus FIG_SRC (new figures not imported yet, default the project files)
FIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "content", "figures")
FIG_SRC = os.environ.get("FIG_SRC", "/mnt/project-files/exam/figures")

import ast, math, random

# Number templates: the same mini-language the exam page runs (section 3, Changing numbers)
FUNCS = {
    "pick": lambda lo, hi, step=1: round(lo + step * random.randint(0, int((hi - lo) / step + 1e-9)), 6),
    "choose": lambda *a: random.choice(a),
    "round": lambda x, d=0: math.floor(x * 10 ** d + 0.5 + 1e-9) / 10 ** d,
    "floor": lambda x: float(int(x // 1)), "abs": abs, "min": min, "max": max,
}
OK_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Compare, ast.Call, ast.Name, ast.Load, ast.Constant,
            ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.USub, ast.UAdd,
            ast.Lt, ast.Gt, ast.LtE, ast.GtE, ast.Eq, ast.NotEq)

def eval_expr(src, env):
    tree = ast.parse(src.strip(), mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, OK_NODES): raise ValueError(f"not allowed in template: {src}")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in FUNCS):
            raise ValueError(f"unknown function in {src}")
    v = eval(compile(tree, "<tpl>", "eval"), {"__builtins__": {}, **FUNCS}, dict(env))
    return float(v)

def run_vars(spec):
    env = {}
    for stmt in [x.strip() for x in spec.split(";") if x.strip()]:
        m = re.match(r"^check\s+(.+)$", stmt)
        if m:
            if not eval_expr(m.group(1), env): return None
            continue
        m = re.match(r"^([A-Za-z_]\w*)\s*=\s*(.+)$", stmt)
        if not m: raise ValueError(f"bad vars statement: {stmt}")
        env[m.group(1)] = eval_expr(m.group(2), env)
    return env

def fmt_num(v, flags=""):
    d = re.search(r"\d", flags or "")
    s = f"{abs(v):.{int(d.group())}f}" if d else f"{abs(v):.2f}".rstrip("0").rstrip(".")
    if v < 0 and float(s) != 0: return "−" + s
    return ("+" if "+" in (flags or "") and float(s) != 0 else "") + s

def fill(text, env):
    return re.sub(r"\{([^{}|]+)(?:\|([^{}]*))?\}", lambda m: fmt_num(eval_expr(m.group(1), env), m.group(2)), text)

def render(r, tries=300):
    """Fill a row's templates with one random set of numbers. Returns (row, distinct_renders) or (None, 0)."""
    fields = ["stem", "explanation"] + ["option_" + L.lower() for L in LETTERS]
    first, seen = None, set()
    for _ in range(tries):
        env = run_vars(r["vars"])
        if env is None: continue
        out = dict(r)
        for c in fields:
            if r[c]: out[c] = fill(r[c], env)
        opts = [out["option_" + L.lower()] for L in LETTERS if out["option_" + L.lower()]]
        if len(set(opts)) != len(opts): continue
        first = first or out
        seen.add(out["stem"] + "|".join(opts))
    return first, len(seen)

def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS, quoting=csv.QUOTE_ALL)
        w.writeheader()
        for r in rows:
            w.writerow({c: str(r.get(c, "")).strip() for c in COLS})


# Statement variants (style "vary"): the same draw rules as the exam page
ROMAN = ["I", "II", "III", "IV", "V", "VI"]
ALL_TXT, NONE_TXT, NI_TXT = "All of the above are correct.", "None of the above are correct.", "None of the above is incorrect."

def parse_slot(cell):
    out = []
    for v in cell.split("||"):
        m = re.fullmatch(r"\s*\[(T|F)\]\s*(.*?)\s*(?:::\s*(.*?))?\s*", v, re.S)
        if not m or not m.group(2): raise ValueError(f"bad version {v.strip()!r}")
        if not m.group(3): raise ValueError(f"version {m.group(2)!r} has no :: explanation")
        out.append((m.group(1) == "T", m.group(2), m.group(3)))
    return out

def parse_vary(r):
    cells = [r["option_" + L.lower()] for L in LETTERS if r["option_" + L.lower()]]
    if "[[" in r["stem"]:
        parts = re.split(r"\[\[(.*?)\]\]", r["stem"], flags=re.S)
        slots = [parse_slot(p) for p in parts[1::2]]
        if not 3 <= len(slots) <= 6: raise ValueError("a combo needs 3 to 6 statements")
        if cells: raise ValueError("combo option cells must be empty; the page builds them")
        V = dict(kind="combo", slots=slots, parts=parts)
    else:
        slots, fixed = [], []
        for c in cells:
            (slots.append(parse_slot(c)) if re.match(r"\s*\[(T|F)\]", c) else fixed.append(c))
        fixed.sort(key=lambda a: a.lower().startswith("none"))
        kind = "bare" if ALL_TXT in fixed else "except"
        if kind == "bare" and NONE_TXT not in fixed: raise ValueError("varied All/None item needs both All and None options")
        if kind == "except" and "neg" not in r["styles"].split(";"): raise ValueError("varied item without All/None must be an EXCEPT (neg) item")
        if len(slots) < 3: raise ValueError("needs at least 3 statement slots")
        V = dict(kind=kind, slots=slots, fixed=fixed)
    for i, s in enumerate(V["slots"], 1):
        if not any(t for t, _, _ in s) or not any(not t for t, _, _ in s):
            raise ValueError(f"statement {i} needs at least one [T] and one [F] version")
    if r["correct"] != "auto": raise ValueError("correct must be auto")
    return V

def combo_label(m, n):
    b = [ROMAN[i] for i in range(n) if m >> i & 1]
    if len(b) == 1: return b[0] + " only"
    if len(b) == 2: return f"{b[0]} and {b[1]} only"
    return ", ".join(b[:-1]) + " and " + b[-1]

def draw_vary(r, V):
    """One random draw -> an ordinary row the normal checks can read, plus the outcome name."""
    n, x = len(V["slots"]), random.random()
    if V["kind"] == "bare":
        one = random.randrange(n) if x < 0.6 else -1
        truth = [x >= 0.6 and x < 0.8 or i == one for i in range(n)]
    elif V["kind"] == "except":
        bad = -1 if (NI_TXT in V["fixed"] and x < 0.2) else random.randrange(n)
        truth = [i != bad for i in range(n)]
    else:
        full = (1 << n) - 1
        mask = full
        if x >= 0.15:
            while mask == full: mask = random.randint(1, full)
        truth = [bool(mask >> i & 1) for i in range(n)]
    pick = [random.choice([v for v in s if v[0] == t]) for s, t in zip(V["slots"], truth)]
    out = dict(r)
    if V["kind"] == "combo":
        out["stem"] = "".join(p if k % 2 == 0 else pick[k // 2][1] for k, p in enumerate(V["parts"]))
        cands = [m for m in range(1, full) if m != mask]
        random.shuffle(cands)
        cands.sort(key=lambda m: bin(m ^ mask).count("1"))
        combos = cands[:4 if mask == full else 3] + ([] if mask == full else [mask])
        combos.sort(key=lambda m: (bin(m).count("1"), [i for i in range(n) if m >> i & 1]))
        opts = [combo_label(m, n) for m in combos] + ["All of the above"]
        key = len(combos) if mask == full else combos.index(mask)
        out["shuffle"], out["pinned"] = "none", LETTERS[len(combos)]
        outcome = "all" if mask == full else "combo"
    else:
        opts = [p[1] for p in pick] + V["fixed"]
        nt = sum(truth)
        if V["kind"] == "bare":
            key = n + V["fixed"].index(ALL_TXT) if nt == n else n + V["fixed"].index(NONE_TXT) if nt == 0 else truth.index(True)
            outcome = "all" if nt == n else "none" if nt == 0 else "one"
        else:
            key = n + V["fixed"].index(NI_TXT) if nt == n else truth.index(False)
            outcome = "none" if nt == n else "one"
        out["shuffle"] = "pin" if V["fixed"] else "all"
        out["pinned"] = ";".join(LETTERS[n + k] for k in range(len(V["fixed"])))
    out["option_count"] = str(len(opts))
    for k, L in enumerate(LETTERS): out["option_" + L.lower()] = opts[k] if k < len(opts) else ""
    out["correct"] = LETTERS[key]
    return out, outcome

def render_vary(r, tries=300):
    V = parse_vary(r)
    seen, sample = set(), None
    for _ in range(tries):
        row, outcome = draw_vary(r, V)
        opts = [row["option_" + L.lower()] for L in LETTERS[:int(row["option_count"])]]
        if len(set(o.lower() for o in opts)) != len(opts): raise ValueError(f"a draw gives duplicate options: {opts}")
        seen.add(outcome); sample = sample or row
    return sample, seen

# Typed answers (calc rows without "mc"): the same number rules as the exam page
def tpl_dec(tpl):
    """Decimals a templated number was rounded to: {x|1} -> 1, {round(x, 2)} -> 2, {round(x)} -> 0, else 2."""
    m = re.match(r"\s*[+\-−]?\{([^{}|]+)(?:\|(\d))?[^{}]*\}", tpl or "")
    if not m: return None
    if m.group(2): return int(m.group(2))
    r = re.fullmatch(r"\s*round\((.*?)(?:,\s*(\d))?\)\s*", m.group(1))
    return int(r.group(2) or 0) if r else 2

def parse_num_opt(text, dec=None):
    m = re.fullmatch(r"\s*([+\-−]?)\s*(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(.*?)\s*", text or "")
    if not m or re.match(r"[\d.,]", m.group(3)): return None
    num = m.group(2).replace(",", "")
    if dec is None: dec = len(num.split(".")[1]) if "." in num else 0
    v = float(num) * (-1 if m.group(1) in ("-", "−") else 1)
    return v, max(abs(v) * 0.01, 0.5 * 10 ** -dec) + 1e-9, m.group(3).rstrip(".")

# Unit input (Jordan 2026-11-10): students type the number and its unit; the page converts the typed unit to the
# key's unit. Same table as the page's UNIT_WORDS. Dimensions: V volume (L), T time (s), P pressure (mmHg),
# M mass (g), X length (m), F force (dyne), N amount (mmol), E equivalents (mEq), O osmoles (mOsm), Q points.
UNIT_WORDS = {}
def _u(names, s, d):
    for n in names.split(): UNIT_WORDS[n] = (s, d)
_u("l liter liters litre litres", 1, {"V": 1}); _u("ml milliliter milliliters millilitre millilitres cc", 1e-3, {"V": 1})
_u("dl deciliter deciliters", 0.1, {"V": 1}); _u("ul microliter microliters", 1e-6, {"V": 1}); _u("nl nanoliter nanoliters", 1e-9, {"V": 1})
_u("ms msec millisecond milliseconds", 1e-3, {"T": 1}); _u("s sec secs second seconds", 1, {"T": 1}); _u("min mins minute minutes", 60, {"T": 1})
_u("h hr hrs hour hours", 3600, {"T": 1}); _u("d day days", 86400, {"T": 1}); _u("wk week weeks", 604800, {"T": 1}); _u("y yr yrs year years", 31557600, {"T": 1})
_u("mmhg torr", 1, {"P": 1}); _u("cmh2o", 1 / 1.35951, {"P": 1}); _u("kpa", 7.50062, {"P": 1}); _u("pa", 0.00750062, {"P": 1}); _u("atm", 760, {"P": 1})
_u("ug mcg microgram micrograms", 1e-6, {"M": 1}); _u("mg milligram milligrams", 1e-3, {"M": 1}); _u("g gm gram grams", 1, {"M": 1}); _u("kg kilo kilos kilogram kilograms", 1000, {"M": 1})
_u("nm nanometer nanometers", 1e-9, {"X": 1}); _u("um micron microns micrometer micrometers", 1e-6, {"X": 1}); _u("mm millimeter millimeters", 1e-3, {"X": 1})
_u("cm centimeter centimeters", 1e-2, {"X": 1}); _u("m meter meters metre metres", 1, {"X": 1}); _u("dyn dyne dynes", 1, {"F": 1}); _u("n newton newtons", 1e5, {"F": 1})
_u("umol", 1e-3, {"N": 1}); _u("mmol", 1, {"N": 1}); _u("mol mole moles", 1000, {"N": 1}); _u("mmolar", 1, {"N": 1, "V": -1})
_u("meq", 1, {"E": 1}); _u("eq", 1000, {"E": 1}); _u("mosm", 1, {"O": 1}); _u("osm", 1000, {"O": 1})
_u("% percent pct", 0.01, {}); _u("vol%", 0.01, {}); _u("pp percentagepoints points point", 1, {"Q": 1})
_u("beat beats breath breaths time times cycle cycles x fold", 1, {}); _u("bpm", 1 / 60, {"T": -1}); _u("wood woodunits", 60, {"P": 1, "V": -1, "T": 1})
_SUP = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")); _SUB = dict(zip("₀₁₂₃₄₅₆₇₈₉", "0123456789"))

def unit_tokens(text):
    u = (text or "").strip()
    u = re.sub("[₀-₉]", lambda m: _SUB[m.group()], u)
    u = re.sub("[⁻⁰¹²³⁴-⁹]+", lambda m: "^" + "".join(_SUP[c] for c in m.group()), u)
    u = re.sub("[µμ]", "u", u); u = re.sub("[·⋅×∙]", "*", u).replace("−", "-")
    u = re.sub(r"\bmM\b", " mmolar ", u).lower()
    u = re.sub(r"mm\s*hg", "mmhg", u); u = re.sub(r"cm\s*(?:of\s*)?h\s*2\s*o", "cmh2o", u)
    u = re.sub(r"percentage\s*points?", "percentagepoints", u); u = re.sub(r"wood\s*units?", "woodunits", u)
    u = re.sub(r"vol(?:ume)?s?\s*%", "vol%", u); u = re.sub(r"\bper\b", "/", u)
    u = re.sub(r"\b(?:o2|co2|h2o|blood|plasma|urine|filtrate|of|old)\b", " ", u)
    u = re.sub(r"([a-z])(\d)\b", r"\1^\2", u)
    u = re.sub(r"([a-z%)])\s*\.\s*(?=[a-z(])", r"\1*", u)
    u = re.sub(r"^-(?=[a-z])", "", u); u = re.sub(r"[.\s]+$", "", u)
    out, pos, tok = [], 0, re.compile(r"\s*(\(|\)|/|\*|\^-?\d+|\d+(?:\.\d+)?|[a-z%_][a-z%_0-9]*)")
    while pos < len(u):
        m = tok.match(u, pos)
        if not m:
            if not u[pos:].strip(): break
            return None
        out.append(m.group(1)); pos = m.end()
    return out

def _mul(a, b, sign):
    d = dict(a[1])
    for k, v in b[1].items():
        d[k] = d.get(k, 0) + sign * v
        if not d[k]: del d[k]
    return (a[0] * b[0] if sign > 0 else a[0] / b[0], d)

def parse_unit(text):
    """unit text -> candidate readings [(scale, dims)], [(1, {}, blank)] for no unit, None when a word isn't a unit."""
    toks = unit_tokens(text)
    if toks is None: return None
    if not toks: return [(1, {}, True)]
    if toks[0] == "/": toks.insert(0, "1")
    st = {"i": 0, "bad": False}
    def atom():
        t = toks[st["i"]] if st["i"] < len(toks) else None; st["i"] += 1
        if t == "(":
            v = seq(False)
            if st["i"] >= len(toks) or toks[st["i"]] != ")": st["bad"] = True
            st["i"] += 1
        elif t and t[0].isdigit(): v = (float(t), {})
        elif t in UNIT_WORDS: v = UNIT_WORDS[t]
        else: st["bad"] = True; return (1, {})
        if st["i"] < len(toks) and toks[st["i"]][0] == "^":
            n = int(toks[st["i"]][1:]); st["i"] += 1; v = (v[0] ** n, {k: e * n for k, e in v[1].items()})
        return v
    def seq(alt):
        v, slashes = atom(), 0
        while not st["bad"] and st["i"] < len(toks) and toks[st["i"]] != ")":
            op = toks[st["i"]]
            if op in "/*": st["i"] += 1
            w = atom()
            if op == "/":
                while not st["bad"] and st["i"] < len(toks) and toks[st["i"]] not in ("/", "*", ")"): w = _mul(w, atom(), 1)
                slashes += 1; v = _mul(v, w, 1 if alt and slashes > 1 else -1)
            else: v = _mul(v, w, 1)
        return v
    a = seq(False)
    if st["bad"] or st["i"] < len(toks): return None
    st["i"] = 0; b = seq(True)
    return [a, b]

def unit_factor(tu, ku):
    """factor f with typed value * f = value in the key's unit, or None when the units don't convert."""
    for a in tu:
        for b in ku:
            if {k: v for k, v in a[1].items() if v} == {k: v for k, v in b[1].items() if v}: return a[0] / b[0]
            if b[1] == {"Q": 1} and len(a) == 2 and a[0] == 0.01 and not a[1]: return 1
    return None

def typed_check(r, tries=300):
    """Every draw: the key reads as number + unit, every unit is one the page knows, and no wrong option
    sits inside the key's tolerance once converted to the key's unit."""
    errs = set()
    for _ in range(tries if r["vars"] else 1):
        row = r
        if r["vars"]:
            env = run_vars(r["vars"])
            if env is None: continue
            row = {c: fill(v, env) if c.startswith("option_") else v for c, v in r.items()}
        n = int(row["option_count"])
        texts = [row["option_" + L.lower()] for L in LETTERS[:n]]
        if len(set(texts)) != n: continue  # the page throws such draws away
        opts = [parse_num_opt(t, tpl_dec(r["option_" + L.lower()]) if r["vars"] else None) for t, L in zip(texts, LETTERS)]
        k = opts[LETTERS.index(row["correct"])]
        if k is None: errs.add("typed key is not a number and unit (add ;mc to keep choices)"); continue
        ku = parse_unit(k[2])
        if ku is None: errs.add(f"the page can't read the key's unit \"{k[2]}\" (use a unit from the unit table, or ;mc)"); continue
        for i, o in enumerate(opts):
            if i == LETTERS.index(row["correct"]) or not o: continue
            ou = parse_unit(o[2])
            if ou is None: errs.add(f"the page can't read the unit \"{o[2]}\" of option {LETTERS[i]}"); continue
            f = unit_factor(ou, ku)
            if f is not None and abs(o[0] * f - k[0]) <= k[1]:
                errs.add(f"a draw puts a wrong option ({row['option_' + LETTERS[i].lower()]}) within the typed tolerance of the key ({row['option_' + row['correct'].lower()]})")
    return sorted(errs)

# Answer-length balance (Jordan 2026-11-04): the key must not stand out by being longer or by carrying an
# explanatory clause the distractors lack. Same rule for the T and F wording of each vary slot.
CLAUSE = re.compile(r"\(|\bbecause\b|\bso that\b|, which\b|, where\b|;|\bwhereas\b|\bthereby\b|\bwhich\b|, so\b|, as\b|\bsince\b")
AGG_OPT = re.compile(r"^(all|none|both|neither) of the (above|following)|^(all|none) of these", re.I)

def length_issues(r):
    errs, warns = [], []
    q = r["id"]
    st = r["styles"].split(";")
    if "calc" in st: return errs, warns  # formulas and numbers, not prose
    clean = lambda t: t.replace("~", "").strip()
    n = int(r["option_count"] or 0)
    opts = [r["option_" + L.lower()] for L in LETTERS][:n]
    if "vary" in st:
        cells = re.findall(r"\[\[(.*?)\]\]", r["stem"]) if "combo" in st else opts
        for i, cell in enumerate(cells, 1):
            if not cell.lstrip().startswith("["): continue
            vs = [v.strip() for v in cell.split("||")]
            T = [clean(v[3:].split("::")[0]) for v in vs if v.startswith("[T]")]
            F = [clean(v[3:].split("::")[0]) for v in vs if v.startswith("[F]")]
            for t in T:
                for f in F:
                    a, b = len(t), len(f)
                    if abs(a - b) > max(12, 0.25 * min(a, b)):
                        (errs if a > b else warns).append(f"{q}: slot {i} {'true' if a > b else 'false'} wording is much longer ({a} vs {b} chars)")
                    if bool(CLAUSE.search(t)) != bool(CLAUSE.search(f)):
                        errs.append(f"{q}: slot {i} only the {'true' if CLAUSE.search(t) else 'false'} wording has an explanatory clause")
        return errs, warns
    if len(r["correct"]) != 1 or r["correct"] not in LETTERS[:n]: return errs, warns
    k = LETTERS.index(r["correct"])
    key = clean(opts[k])
    ds = [clean(o) for j, o in enumerate(opts) if j != k and not AGG_OPT.match(clean(o))]
    if not ds or max(len(key), *map(len, ds)) <= 14: return errs, warns
    mx = max(map(len, ds)); med = sorted(map(len, ds))[len(ds) // 2] if len(ds) % 2 else sum(sorted(map(len, ds))[len(ds)//2 - 1:len(ds)//2 + 1]) / 2
    if len(key) - mx > max(4, 0.10 * mx):
        errs.append(f"{q}: key is longer than every distractor ({len(key)} vs {mx} chars); trim it or lengthen distractors")
    if CLAUSE.search(key) and not any(CLAUSE.search(d) for d in ds):
        errs.append(f"{q}: only the key carries an explanatory clause; move the reason to the explanation")
    if len(key) >= 25 and len(key) > 1.3 * med:
        warns.append(f"{q}: key is {len(key) / med:.1f}x the median distractor length")
    return errs, warns

TABLE = re.compile(r"\[table\](.*?)\[/table\]", re.S)

def split_cells(row):
    # cells split on |, except a | inside a {template} such as {x|1}
    cells, depth, cur = [], 0, ""
    for ch in row:
        if ch == "{": depth += 1
        elif ch == "}": depth = max(0, depth - 1)
        if ch == "|" and depth == 0: cells.append(cur.strip()); cur = ""
        else: cur += ch
    cells.append(cur.strip())
    return cells

def table_issues(r):
    # [table] Header | Header // label | value // ... [/table], only in the stem or explanation
    errs = []
    for c in COLS:
        v = r.get(c, "")
        if "[table]" not in v and "[/table]" not in v: continue
        if c not in ("stem", "explanation"):
            errs.append(f"tables go only in the stem or explanation, not {c}"); continue
        rest = TABLE.sub("", v)
        if "[table]" in rest or "[/table]" in rest: errs.append(f"unmatched [table] or [/table] in {c}")
        for body in TABLE.findall(v):
            rows = [split_cells(x) for x in body.split("//")]
            if len(rows) < 3: errs.append(f"{c} table needs a header row and at least 2 data rows")
            if len(rows[0]) < 2: errs.append(f"{c} table needs at least 2 columns")
            if len({len(x) for x in rows}) > 1: errs.append(f"{c} table rows have different numbers of cells")
            if any(x == "" for i, row in enumerate(rows) for j, x in enumerate(row) if (i, j) != (0, 0)):
                errs.append(f"{c} table has an empty cell (use a dash for no value)")
    return errs

def validate(path, expected_n=None):
    errs = []
    with open(path, encoding="utf-8", newline="") as f:
        if f.read(1) == "﻿":
            errs.append("file starts with a BOM")
        f.seek(0)
        rows = list(csv.reader(f))
    if rows[0] != COLS:
        errs.append(f"header mismatch: {rows[0]}")
    seen = set()
    len_warns = []
    for i, row in enumerate(rows[1:], start=2):
        if len(row) != len(COLS):
            errs.append(f"line {i}: {len(row)} fields, expected {len(COLS)}"); continue
        r = dict(zip(COLS, row))
        q = r["id"] or f"line {i}"
        try:
            le, lw = length_issues(r)
            errs += le; len_warns += lw
        except Exception as e:
            errs.append(f"{q}: length check failed: {e}")
        # the question goes in the lead-in, before (I); text after the last statement runs onto its line (Jordan 2026-12-01)
        _sm = list(re.finditer(r"\((?:I|II|III|IV|V|VI|VII|VIII|IX|X)\) ", r["stem"]))
        if len(_sm) >= 2 and "?" in re.sub(r"\[\[.*?\]\]", "", r["stem"][_sm[-1].end():]):
            errs.append(f"{q}: question after the last (N) statement; put it in the lead-in before (I)")
        if "vary" in r["styles"].split(";"):
            try:
                rendered, outcomes = render_vary(r)
            except Exception as e:
                errs.append(f"{q}: variant error: {e}"); continue
            for c in ("stem", "explanation") + tuple("option_" + L.lower() for L in LETTERS):
                if re.search(r"\b(your|the) (notes|lecture|slides|lectures)\b|according to (the|your)|as taught", r[c], re.I):
                    errs.append(f"{q}: {c} refers back to the notes or lecture")
            r = rendered
        elif "rotate" in r["styles"].split(";"):
            # rotate rows: vars = "Label B => target :: why || ..."; each entry must name an option, and the
            # stem carries {target}; check the row as drawn with every entry
            ents = []
            for part in r["vars"].split("||"):
                m = re.match(r"^\s*([^=]+?)\s*=>\s*(.+?)\s*::\s*(.*?)\s*$", part, re.S)
                if not m: errs.append(f"{q}: bad rotate entry {part.strip()!r}"); continue
                ents.append(m.groups())
            n0 = int(r["option_count"] or 0)
            opts0 = [r["option_" + L.lower()] for L in LETTERS][:n0]
            if len(ents) < 2: errs.append(f"{q}: rotate needs at least two entries")
            if "{target}" not in r["stem"]: errs.append(f"{q}: rotate stem has no {{target}}")
            for o, t, w in ents:
                if o not in opts0: errs.append(f"{q}: rotate option {o!r} is not an option")
            if not ents or ents[0][0] not in opts0: continue
            if r["correct"] != LETTERS[opts0.index(ents[0][0])]: errs.append(f"{q}: correct should name the first rotate entry")
            r = dict(r); r["stem"] = r["stem"].replace("{target}", ents[0][1]); r["vars"] = ""
        elif r["vars"]:
            try:
                rendered, variety = render(r)
            except Exception as e:
                errs.append(f"{q}: template error: {e}"); continue
            if rendered is None:
                errs.append(f"{q}: vars never produce a usable set of numbers"); continue
            if variety < 3: errs.append(f"{q}: vars give fewer than 3 different versions")
            r = rendered
        elif any("{" in v or "}" in v for v in row):
            errs.append(f"{q}: braces in a row with no vars")
        if not re.fullmatch(r"[a-z0-9_]+", r["id"]): errs.append(f"{q}: bad id")
        if r["id"] in seen: errs.append(f"{q}: duplicate id")
        seen.add(r["id"])
        for c in ("topic","stem","explanation"):
            if not r[c]: errs.append(f"{q}: empty {c}")
        if any("\n" in v or "\r" in v for v in row): errs.append(f"{q}: line break inside a field")
        errs += [f"{q}: {e}" for e in table_issues(dict(zip(COLS, row)))]
        st = r["styles"].split(";")
        if not r["styles"] or not set(st) <= STYLES: errs.append(f"{q}: bad styles {r['styles']!r}")
        if "mc" in st and "calc" not in st: errs.append(f"{q}: mc only goes on calc rows")
        if "calc" in st and "mc" not in st:
            raw = dict(zip(COLS, row))
            try:
                errs += [f"{q}: {e}" for e in typed_check(raw)]
            except Exception as e:
                errs.append(f"{q}: typed check error: {e}")
        try:
            n = int(r["option_count"])
        except ValueError:
            errs.append(f"{q}: option_count not a number"); continue
        if not 2 <= n <= 7: errs.append(f"{q}: option_count {n} out of range")
        opts = [r["option_" + L.lower()] for L in LETTERS]
        if not all(opts[:n]): errs.append(f"{q}: gap in options a..{LETTERS[n-1].lower()}")
        if any(opts[n:]): errs.append(f"{q}: text past option_count")
        if len(set(o.lower() for o in opts[:n])) != n: errs.append(f"{q}: duplicate option text")
        if re.match(r"^\(?[A-Ga-g][\.\)]\s", opts[0] or ""): errs.append(f"{q}: options carry letter prefixes")
        if r["correct"] not in LETTERS[:n]: errs.append(f"{q}: correct {r['correct']!r} not in A..{LETTERS[n-1]}")
        pins = [p for p in r["pinned"].split(";") if p]
        if any(p not in LETTERS[:n] for p in pins): errs.append(f"{q}: bad pinned {r['pinned']!r}")
        if r["shuffle"] not in ("all","pin","none"): errs.append(f"{q}: bad shuffle {r['shuffle']!r}")
        if r["shuffle"] == "pin" and not pins: errs.append(f"{q}: shuffle=pin but nothing pinned")
        agg = re.compile(r"\b(all|none|both|neither) of the (above|following)\b", re.I)
        combo = re.compile(r"^(?:(?:[A-G]|VII|VI|IV|V|I{1,3})(?:, | and | or )?)+(?: only)?$|\bexcept (?:[A-G]|[IV]+)\b|\b(?:[A-G]|[IV]+) and (?:[A-G]|[IV]+)\b")
        if re.search(r"\([A-G]\) ", r["stem"]): errs.append(f"{q}: stem statements must be numbered (I), (II), ... not lettered")
        for L, o in zip(LETTERS, opts[:n]):
            if agg.search(o) and L not in pins and r["shuffle"] != "none":
                errs.append(f"{q}: aggregate option {L} is not pinned")
            if combo.search(o) and r["shuffle"] != "none" and "fig" not in st:
                errs.append(f"{q}: option {L} refers to letters but shuffle is not none")
        for c in ("stem", "explanation") + tuple("option_" + L.lower() for L in LETTERS):
            if re.search(r"\b(your|the) (notes|lecture|slides|lectures)\b|according to (the|your)|as taught", r[c], re.I):
                errs.append(f"{q}: {c} refers back to the notes or lecture")
        if r["image"]:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.png", r["image"]): errs.append(f"{q}: image must be a bare .png filename")
            elif os.path.isdir(FIG_DIR) and not os.path.isfile(os.path.join(FIG_DIR, r["image"])) and not os.path.isfile(os.path.join(FIG_SRC, r["image"])): errs.append(f"{q}: image {r['image']} not found in {FIG_DIR} or {FIG_SRC}")
        if bool(r["image"]) != ("fig" in st): errs.append(f"{q}: rows with an image need the fig style, and only those rows")
        ordered = re.compile(r"^(Point [0-9A-G]|Loop [A-E]|[A-G0-9] to [A-G0-9])$|^[−-]?\d[\d.,]*(\s?%|\s?[A-Za-zµ·/]+(\s?[A-Za-zµ·/]+)*)?$")
        if all(ordered.match(o) for o in opts[:n]) and r["shuffle"] != "none":
            errs.append(f"{q}: options are figure labels or numbers, so shuffle must be none")
        aggs = [k for k, o in enumerate(opts[:n]) if agg.search(o)]
        if aggs and aggs != list(range(n - len(aggs), n)):
            errs.append(f"{q}: All/None option is not at the bottom")
        if re.search(r"\b(option|answer|choice) [A-G]\b|^[A-G] is\b|\. [A-G] (is|are)\b", r["explanation"]) and "combo" not in st:
            errs.append(f"{q}: explanation seems to cite option letters")
    n_rows = len(rows) - 1
    if expected_n is not None and n_rows != expected_n:
        errs.append(f"{n_rows} questions, expected {expected_n}")
    keys = [r[COLS.index("correct")] for r in rows[1:] if len(r) == len(COLS) and r[COLS.index("correct")] != "auto"]
    warns = [f"warning: {L} is the key on {keys.count(L)} of {len(keys)} items"
             for L in LETTERS if len(keys) >= 10 and keys.count(L) / len(keys) > 0.35]
    warns += ["warning: " + w for w in len_warns]
    print("\n".join(errs + warns) if errs else "\n".join(["OK"] + warns))


if __name__ == "__main__":
    import sys
    for path in sys.argv[1:]:
        print(f"== {path}")
        validate(path)
