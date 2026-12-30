"""Depth and slot checks for Depth 1/2/3 CSVs (Jordan 2026-11-04). Run after validate_csv.py prints OK.

python3 tools/check_depth.py --depth 3 content/questions/respiratory-mechanics-depth-3.csv [--lab] [--words N]

Rules updated 2026-11-12 (Jordan): less variation (Depth 2 about a third multi-row, Depth 3 two rows per slot),
no minimum slots per subtopic, more reasoning. --words N prints slots per transcript word for this set.

Slots: rows whose ids differ only by a trailing letter (phys_rm_d3_07a, _07b) form one slot; the page draws one
row per slot per attempt. Prints OK (plus warnings) or the errors.
"""
import csv, re, sys
from collections import defaultdict, Counter
LABEL_OPT = re.compile(r'^(Label|Curve|Line|Point|Box|Level|Compartment|Spirogram|Loop|Panel|Arrow|Section|Cell)?\s*[A-Z0-9]{1,4}$')

AGG = re.compile(r"\b(all|none) of the above\b|\bonly\b.*\band\b|^[IVX]+(,| and) ", re.I)
REASON = {"trap", "predict", "ar"}


def slot_of(qid):
    m = re.fullmatch(r"(.+_d[123]_\d{2,3})([a-z]?)", qid)
    return (m.group(1), m.group(2)) if m else (None, None)


def main(argv):
    depth, lab, paths, words = None, False, [], None
    it = iter(argv)
    for a in it:
        if a == "--depth": depth = int(next(it))
        elif a == "--lab": lab = True
        elif a == "--words": words = int(next(it))
        else: paths.append(a)
    if depth not in (1, 2, 3) or not paths:
        print(__doc__); return 2
    for path in paths:
        errs, warns = [], []
        rows = list(csv.DictReader(open(path, encoding="utf-8", newline="")))
        slots = defaultdict(list)
        for r in rows:
            s, letter = slot_of(r["id"])
            if s is None or f"_d{depth}_" not in r["id"]:
                errs.append(f"{r['id']}: id must look like <prefix>_d{depth}_NN or _NNa"); continue
            slots[s].append((letter, r))
        for s, rs in slots.items():
            letters = [l for l, _ in rs]
            if len(rs) == 1 and letters[0] not in ("", "a"):
                errs.append(f"{s}: a one-row slot takes no letter, or keeps 'a' after its other rows were cut (2026-11-12, keeps ids stable)")
            if len(rs) > 1 and sorted(letters) != [chr(97 + i) for i in range(len(rs))]:
                errs.append(f"{s}: rows must be lettered a, b, c... with no gaps")
            if len({r["topic"] for _, r in rs}) > 1:
                errs.append(f"{s}: rows in a slot must share one subtopic tag")
            stems = [r["stem"].strip().lower() for _, r in rs]
            if len(set(stems)) < len(stems) and depth == 3:
                errs.append(f"{s}: two rows of a Depth 3 slot have the same stem; each row is its own case")
            keys = [r["option_" + r["correct"].lower()] for _, r in rs if r["correct"] not in ("auto", "")]
            if depth == 3 and len(keys) > 1 and len(set(keys)) < len(keys):
                warns.append(f"{s}: two rows share the same key text; are they different cases?")
        # no label-matching figure items on lecture cards (Jordan 2026-11-12): options that are only
        # figure labels ("Label X", "Curve B", "Point C", "Level IV") or a rotating {target} label
        if not (lab and depth == 1):  # labs: identification allowed at Depth 1 only (Jordan 2026-11-17)
            for r in rows:
                opts = [r.get("option_" + x, "").strip() for x in "abcdefg"]
                opts = [o for o in opts if o]
                bare = bool(opts) and all(LABEL_OPT.match(o) for o in opts)
                if "rotate" in r["styles"].split(";") or (bare and (r.get("image") or "fig" in r["styles"].split(";"))):
                    errs.append(f"{r['id']}: label-matching figure item; ask the concept, or reason with the figure (Jordan 2026-11-12)")
        n = len(slots)
        multi = sum(1 for rs in slots.values() if len(rs) >= 2)
        if depth == 1 and multi:
            warns.append(f"{multi} Depth 1 slots hold more than one row (Depth 1 is one row per slot)")
        if depth == 2 and n and not 0.20 <= multi / n <= 0.50:
            warns.append(f"{multi} of {n} Depth 2 slots hold 2+ rows (target about a third)")
        if depth == 3:
            short = [s for s, rs in slots.items() if len(rs) < 2]
            if short: errs.append(f"Depth 3 slots with fewer than 2 rows: {', '.join(short)}")
            big = [s for s, rs in slots.items() if len(rs) > 3]
            if big: warns.append(f"Depth 3 slots with 4+ rows (2 is the norm, 3 only for real lecture cases): {', '.join(big)}")
        # subtopic weight: no minimum per tag (2026-11-12); flag one tag swallowing the set
        tags = Counter(rs[0][1]["topic"] for rs in slots.values())
        for tg, c in tags.items():
            if n >= 8 and c / n > 0.25: warns.append(f"subtopic '{tg}' holds {c} of {n} slots ({c / n:.0%}); is that its lecture weight?")
        # mix = expected share of an attempt: each slot counts once, split evenly over its rows
        def share(pred): return sum(sum(1 for _, r in rs if pred(r)) / len(rs) for rs in slots.values()) / max(1, len(slots))
        st = lambda r: set(r["styles"].split(";"))
        agg = share(lambda r: "combo" in st(r) or any(AGG.search(r.get("option_" + L, "") or "") for L in "abcdefg")
                    or ("vary" in st(r) and "neg" not in st(r)))
        reason = share(lambda r: bool(st(r) & REASON))
        reason3 = share(lambda r: bool(st(r) & (REASON | {"calc"})))
        neg = share(lambda r: "neg" in st(r))
        fig = share(lambda r: "fig" in st(r))
        if depth == 1:
            if agg > 0.30: errs.append(f"Depth 1 aggregates at {agg:.0%} (max 30%)")
            if reason > 0.30: warns.append(f"Depth 1 reasoning items at {reason:.0%} (target about 15-20%)")
        if depth == 2:
            if not 0.15 <= agg <= 0.50: warns.append(f"Depth 2 aggregates at {agg:.0%} (target about 20-35%)")
            if reason < 0.35: warns.append(f"Depth 2 reasoning items at {reason:.0%} (target about 50%)")
        if depth == 3 and reason3 < 0.70:
            errs.append(f"Depth 3 rows tagged trap/predict/ar/calc at {reason3:.0%} (min 70%)")
        summary = (f"{n} slots, {len(rows)} rows, {multi} multi-row slots; aggregates {agg:.0%}, negative {neg:.0%}, "
                   f"reasoning {reason:.0%}, figures {fig:.0%}; {len(tags)} subtopics")
        if words: summary += f"; 1 slot per {words // max(1, n)} transcript words in this set"
        print(f"== {path}\n{summary}")
        print("\n".join(errs + ["warning: " + w for w in warns]) if errs else "\n".join(["OK"] + ["warning: " + w for w in warns]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
