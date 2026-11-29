"""
smell_rules.py  --  ONE source of truth for parsing Mermaid class diagrams, defining the smell rules,
the system prompts, severity, output extraction and scoring.

Import this from: the training notebooks, the dataset generator, the MCP server (prompts + extract),
and the pipeline (gold labels, oracle DAD, rule-based detector).  Never copy the prompts by hand again.
"""
import re, json
from collections import Counter, defaultdict

DESIGN_SMELLS = ["God Class", "Cyclic Dependency", "Hub-like Modularization",
                 "Deep Hierarchy", "Wide Hierarchy", "Data Class"]
CODE_SMELLS = ["Long Parameter List", "Primitive Obsession", "Long Method", "Magic Number Risk"]

T = dict(god_methods=12, god_out=4, hub_in=5, hub_out=5, data_attrs=6, deep=4, wide=8, lpl=6, lm_ands=2)

# concept vocabularies.  *_TRAIN terms appear in training data; *_HELD terms appear ONLY in the lexical-OOD test split.
PO_TRAIN = ["email", "phone", "zip", "postal", "currency", "mobile"]
PO_HELD = ["telephone", "pincode", "postcode", "fax", "iban"]
MAGIC_TRAIN = ["tax", "discount", "retry", "timeout", "interest", "commission"]
MAGIC_HELD = ["vat", "gst", "retries", "attempts", "markup", "ttl"]
PO_TERMS = set(PO_TRAIN + PO_HELD)
MAGIC_TERMS = set(MAGIC_TRAIN + MAGIC_HELD)
PRIMS = {"string", "str", "int", "integer", "long", "short", "float", "double", "number"}
NUMERIC = {"int", "integer", "long", "short", "float", "double", "number"}

# ----------------------------------------------------------------------------- prompts
DESIGN_SYSTEM_REASONED = (
    "You detect design smells in UML class diagrams written in Mermaid. "
    "Count only distinct relationships. Dependencies are arrows between classes (-->, ..>, *--, o--, read from owner to part); "
    "inheritance is --|> or <|--; ignore plain links (--) and realization (..|>). "
    "Definitions: God Class = at least 12 methods and at least 4 outgoing dependencies. "
    "Hub-like Modularization = at least 5 incoming and at least 5 outgoing dependencies. "
    "Data Class = at least 6 attributes and no methods. "
    "Cyclic Dependency = classes that depend on each other through a directed dependency cycle (inheritance excluded). "
    "Deep Hierarchy = a leaf class at inheritance depth 4 or more. "
    "Wide Hierarchy = a parent with 8 or more direct subclasses. "
    "Output only one JSON object with keys: "
    "'metrics' (class, methods, attributes, out, in for every class with at least 8 methods, 5 attributes, 4 outgoing or 4 incoming dependencies), "
    "'cycles' (lists of class names), "
    "'hierarchies' (leaf, depth, chain for leaves at depth 3 or more; parent, children for parents with 6 or more subclasses), "
    "'smells' (objects with keys 'smell' and 'class'). Use empty lists when nothing applies.")
DESIGN_SYSTEM_DIRECT = (
    "You detect design smells in UML class diagrams written in Mermaid. "
    "Count only distinct relationships. Dependencies are arrows between classes (-->, ..>, *--, o--, read from owner to part); "
    "inheritance is --|> or <|--; ignore plain links (--) and realization (..|>). "
    "Definitions: God Class = at least 12 methods and at least 4 outgoing dependencies. "
    "Hub-like Modularization = at least 5 incoming and at least 5 outgoing dependencies. "
    "Data Class = at least 6 attributes and no methods. "
    "Cyclic Dependency = classes that depend on each other through a directed dependency cycle (inheritance excluded). "
    "Deep Hierarchy = a leaf class at inheritance depth 4 or more. "
    "Wide Hierarchy = a parent with 8 or more direct subclasses. "
    "Output only a JSON array of objects with keys 'smell' and 'class'. Output [] if there are no smells.")
CODE_SYSTEM = (
    "You predict potential code smells from UML class diagrams written in Mermaid. "
    "Long Parameter List: a method with 6 or more parameters (count each parameter once, even when its type contains a comma, such as Map~String, int~). "
    "Primitive Obsession: an attribute with a primitive type (String, int, long, double, float) used for email, phone, postal code or currency data; "
    "attributes with a dedicated type such as EmailAddress or Money are fine. "
    "Long Method: a method name that joins 3 or more actions with 'And' (at least two 'And' words); words that merely contain 'and', such as handle or Brand, do not count. "
    "Magic Number Risk: an attribute with a numeric primitive type (int, long, double, float) used for a tax, discount, retry, timeout, interest or commission value; "
    "dedicated types such as Money or Duration are fine. "
    "Output only a JSON array of objects with keys 'smell', 'class', 'method' (or 'attribute' if no method), 'reason'. "
    "Output [] if there are no potential code smells.")

# ----------------------------------------------------------------------------- parsing
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
def words(name): return [w.lower() for w in _WORD.findall(name)]

_REL = re.compile(r'^\s*([A-Za-z_]\w*)\s*(?:"[^"]*"\s*)?'
                  r'(<\|--|--\|>|<\|\.\.|\.\.\|>|\*--|--\*|o--|--o|-->|<--|\.\.>|<\.\.|--|\.\.)'
                  r'\s*(?:"[^"]*"\s*)?([A-Za-z_]\w*)\s*(?::\s*.*)?$')
_CLASS = re.compile(r'^\s*class\s+([A-Za-z_]\w*)(?:~[^~]*~)?\s*(.*)$')
_COLON = re.compile(r'^\s*([A-Za-z_]\w*)\s*:\s*(.+)$')

def _split_top(s):
    out, depth, tilde, cur = [], 0, False, ""
    for ch in s:
        if ch in "<([": depth += 1
        elif ch in ">)]": depth = max(0, depth - 1)
        elif ch == "~": tilde = not tilde
        if ch == "," and depth == 0 and not tilde:
            out.append(cur); cur = ""
        else: cur += ch
    out.append(cur)
    return [p.strip() for p in out if p.strip()]

def _member(raw):
    m = raw.strip()
    if not m or m.startswith("<<"): return None
    if m[0] in "+-#~": m = m[1:].strip()
    if not m: return None
    if "(" in m:
        pre = m[:m.index("(")].strip()
        if not pre: return None
        depth, end = 0, None
        for i, ch in enumerate(m[m.index("("):], m.index("(")):
            depth += ch == "("; depth -= ch == ")"
            if depth == 0: end = i; break
        inner = m[m.index("(") + 1:(end if end is not None else len(m))]
        return ("m", dict(name=pre.split()[-1].rstrip("$*"), nparams=len(_split_top(inner)), raw=raw.strip()))
    m = m.split("=")[0].strip().rstrip("$*")
    if ":" in m:
        n, t = m.split(":", 1); name, typ = n.strip(), t.strip()
    else:
        toks = m.split()
        name = toks[-1]; typ = toks[-2] if len(toks) > 1 else ""
        if len(toks) > 2 and toks[-2] in ("static", "final", "readonly"): typ = ""
    if not name or not re.match(r"^[A-Za-z_]\w*$", name): return None
    return ("a", dict(name=name, type=typ, raw=raw.strip()))

def parse(diagram):
    """-> dict(classes={name:{'attrs':[...],'methods':[...]}} (ordered by first appearance), deps={(a,b)}, inh={(child,parent)})"""
    classes, deps, inh = {}, set(), set()
    def cls(n): return classes.setdefault(n, {"attrs": [], "methods": []})
    def add_member(n, raw):
        mm = _member(raw)
        if mm: cls(n)["methods" if mm[0] == "m" else "attrs"].append(mm[1])
    in_brace = None
    for line in diagram.replace("\\n", "\n").splitlines():
        line = line.split("%%")[0].rstrip()
        if not line.strip() or line.strip() == "classDiagram" or line.strip().startswith("direction"): continue
        if in_brace is not None:
            if line.strip().startswith("}"): in_brace = None
            else: add_member(in_brace, line)
            continue
        mc = _CLASS.match(line)
        if mc:
            n, rest = mc.group(1), mc.group(2).strip(); cls(n)
            if "{" in rest:
                body = rest[rest.index("{") + 1:]
                if "}" in body:
                    for part in re.split(r"\s+(?=[+\-#~]\S)", body[:body.rindex("}")].strip()):
                        if part.strip(): add_member(n, part)
                else:
                    in_brace = n
                    if body.strip(): add_member(n, body)
            continue
        mr = _REL.match(line)
        if mr:
            a, op, b = mr.group(1), mr.group(2), mr.group(3); cls(a); cls(b)
            if a == b: continue
            if op in ("-->", "..>", "*--", "o--"): deps.add((a, b))
            elif op in ("<--", "<..", "--*", "--o"): deps.add((b, a))
            elif op == "--|>": inh.add((a, b))
            elif op == "<|--": inh.add((b, a))
            continue                                   # --, .., ..|>, <|.. : ignored by the rules
        mcol = _COLON.match(line)
        if mcol: add_member(mcol.group(1), mcol.group(2))
    return dict(classes=classes, deps=deps, inh=inh)

def diagram_classes(diagram): return list(parse(diagram)["classes"])

# ----------------------------------------------------------------------------- design analysis
def sev(v, lo, hi): return "low" if v < lo else ("medium" if v < hi else "high")

def graph_stats(model):
    names = list(model["classes"])
    out, inn = Counter(a for a, b in model["deps"]), Counter(b for a, b in model["deps"])
    parents = defaultdict(set); kids = defaultdict(set)
    for c, p in model["inh"]: parents[c].add(p); kids[p].add(c)
    memo = {}
    def depth(n, seen=()):
        if n in memo: return memo[n]
        if n in seen: return 0
        d = 0 if not parents[n] else 1 + max(depth(p, seen + (n,)) for p in parents[n])
        memo[n] = d; return d
    def chain(n):
        c = [n]
        while parents[c[-1]] and len(c) < 30:
            c.append(max(parents[c[-1]], key=lambda p: (depth(p), p)))
        return c
    return names, out, inn, parents, kids, depth, chain

def sccs(model):
    g = defaultdict(list)
    for a, b in model["deps"]: g[a].append(b)
    idx, low, st, on, res, i = {}, {}, [], set(), [], [0]
    def sc(v):
        idx[v] = low[v] = i[0]; i[0] += 1; st.append(v); on.add(v)
        for w in g[v]:
            if w not in idx: sc(w); low[v] = min(low[v], low[w])
            elif w in on: low[v] = min(low[v], idx[w])
        if low[v] == idx[v]:
            comp = []
            while True:
                w = st.pop(); on.discard(w); comp.append(w)
                if w == v: break
            res.append(comp)
    import sys; sys.setrecursionlimit(10000)
    for v in model["classes"]:
        if v not in idx: sc(v)
    return [c for c in res if len(c) >= 2]

def analyze_design(diagram):
    """Deterministic ground truth + the reasoning trace the SLM is trained to emit."""
    model = parse(diagram)
    names, out, inn, parents, kids, depth, chain = graph_stats(model)
    order = {n: i for i, n in enumerate(names)}
    metrics, smells = [], []
    for n in names:
        c = model["classes"][n]; nm, na = len(c["methods"]), len(c["attrs"])
        if nm >= 8 or na >= 5 or out[n] >= 4 or inn[n] >= 4:
            metrics.append({"class": n, "methods": nm, "attributes": na, "out": out[n], "in": inn[n]})
        if nm >= T["god_methods"] and out[n] >= T["god_out"]: smells.append(("God Class", n))
        if inn[n] >= T["hub_in"] and out[n] >= T["hub_out"]: smells.append(("Hub-like Modularization", n))
        if na >= T["data_attrs"] and nm == 0: smells.append(("Data Class", n))
    cycles = [sorted(c, key=order.get) for c in sccs(model)]
    cycles.sort(key=lambda c: order[c[0]])
    for cyc in cycles:
        for n in cyc: smells.append(("Cyclic Dependency", n))
    hier = []
    for n in names:
        if not kids[n] and depth(n) >= 3: hier.append({"leaf": n, "depth": depth(n), "chain": chain(n)})
        if not kids[n] and depth(n) >= T["deep"]: smells.append(("Deep Hierarchy", n))
    for n in names:
        if len(kids[n]) >= 6: hier.append({"parent": n, "children": len(kids[n])})
        if len(kids[n]) >= T["wide"]: smells.append(("Wide Hierarchy", n))
    smells.sort(key=lambda x: (DESIGN_SMELLS.index(x[0]), order[x[1]]))
    return {"metrics": metrics, "cycles": cycles, "hierarchies": hier,
            "smells": [{"smell": s, "class": c} for s, c in smells]}

def design_target(diagram, reasoned=True):
    a = analyze_design(diagram)
    return json.dumps(a if reasoned else a["smells"], separators=(",", ":"))

def design_severity(smell, cls, parsed):
    """Severity is NOT predicted by the SLM (it was ~coin-flip). Compute it from the SLM's own metrics. parsed = extract_obj() output."""
    if not isinstance(parsed, dict): return "medium"
    row = next((r for r in parsed.get("metrics", []) if r.get("class") == cls), {})
    try:
        if smell == "God Class": return sev(row["methods"], 14, 17)
        if smell == "Hub-like Modularization": return sev(min(row["in"], row["out"]), 6, 8)
        if smell == "Data Class": return sev(row["attributes"], 8, 10)
        if smell == "Cyclic Dependency":
            n = next(len(c) for c in parsed.get("cycles", []) if cls in c); return "low" if n == 2 else ("medium" if n == 3 else "high")
        if smell == "Deep Hierarchy": return sev(next(h["depth"] for h in parsed.get("hierarchies", []) if h.get("leaf") == cls), 5, 7)
        if smell == "Wide Hierarchy": return sev(next(h["children"] for h in parsed.get("hierarchies", []) if h.get("parent") == cls), 10, 13)
    except Exception: pass
    return "medium"

# ----------------------------------------------------------------------------- code analysis
def analyze_code(diagram):
    model = parse(diagram); out = []
    for n, c in model["classes"].items():
        for m in c["methods"]:
            if m["nparams"] >= T["lpl"]:
                out.append({"smell": "Long Parameter List", "class": n, "method": m["name"], "reason": f"{m['nparams']} parameters"})
            k = words(m["name"]).count("and")
            if k >= T["lm_ands"]:
                out.append({"smell": "Long Method", "class": n, "method": m["name"], "reason": f"joins {k + 1} actions with 'And'"})
        for a in c["attrs"]:
            toks, typ = words(a["name"]), a["type"].strip().lower()
            if typ in PRIMS:
                t = next((t for t in toks if t in PO_TERMS), None)
                if t: out.append({"smell": "Primitive Obsession", "class": n, "attribute": a["name"], "reason": f"raw {a['type'].strip()} used for {t}"})
            if typ in NUMERIC:
                t = next((t for t in toks if t in MAGIC_TERMS), None)
                if t: out.append({"smell": "Magic Number Risk", "class": n, "attribute": a["name"], "reason": f"raw {a['type'].strip()} used for {t}"})
    return out

def code_target(diagram): return json.dumps(analyze_code(diagram), separators=(",", ":"))

# ----------------------------------------------------------------------------- output extraction + scoring
def _clean_evidence(obj):
    """Drop malformed evidence rows (e.g. Gemini writing metrics as strings) so lookups on them can't crash."""
    if isinstance(obj, dict):
        for k, t in (("metrics", dict), ("hierarchies", dict), ("cycles", list)):
            if k in obj:
                obj[k] = [x for x in obj[k] if isinstance(x, t)] if isinstance(obj[k], list) else []
    return obj

def extract_obj(raw):
    txt = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try: return _clean_evidence(json.loads(txt))
    except Exception:
        m = re.search(r"[\[{].*[\]}]", txt, re.S)
        try: return _clean_evidence(json.loads(m.group(0))) if m else None
        except Exception: return None

def extract_findings(raw):
    """Accepts the reasoned object OR a bare array. -> (list_of_finding_dicts, ok)"""
    obj = extract_obj(raw)
    if isinstance(obj, dict): obj = obj.get("smells")
    if not isinstance(obj, list) or not all(isinstance(x, dict) for x in obj): return [], False
    return obj, True

def key_of(kind, x):
    return (x.get("smell"), x.get("class")) if kind == "design" else (x.get("smell"), x.get("class"), x.get("method") or x.get("attribute"))

def prf(tp, fp, fn):
    P = tp / max(tp + fp, 1); R = tp / max(tp + fn, 1); return P, R, 2 * P * R / max(P + R, 1e-9)

def score(kind, preds, golds):
    """preds/golds: lists (one per diagram) of finding dicts. -> per-smell and micro P/R/F1, clean accuracy, exact match."""
    smells = DESIGN_SMELLS if kind == "design" else CODE_SMELLS
    tp, fp, fn = Counter(), Counter(), Counter(); clean = clean_ok = exact = 0
    for p, g in zip(preds, golds):
        pk, gk = {key_of(kind, x) for x in p}, {key_of(kind, x) for x in g}
        exact += pk == gk
        if not gk: clean += 1; clean_ok += not pk
        for k in pk: (tp if k in gk else fp)[k[0]] += 1
        for k in gk - pk: fn[k[0]] += 1
    res = {s: dict(zip("PRF", prf(tp[s], fp[s], fn[s]))) | dict(support=tp[s] + fn[s]) for s in smells}
    res["micro"] = dict(zip("PRF", prf(sum(tp.values()), sum(fp.values()), sum(fn.values()))))
    res["macro_F"] = sum(res[s]["F"] for s in smells) / len(smells)
    res["clean_acc"] = (clean_ok, clean); res["exact"] = exact / max(len(golds), 1)
    return res

# ----------------------------------------------------------------------------- self test against the hand-labelled seeded diagrams
def selftest(store, library, notes):
    d = lambda x: {(f["smell"], f["class"]) for f in analyze_design(x)["smells"]}
    c = lambda x: {(f["smell"], f["class"], f.get("method") or f.get("attribute")) for f in analyze_code(x)}
    assert d(store) == {("God Class", "StoreManager"), ("Data Class", "CustomerRecord"), ("Cyclic Dependency", "CartService"),
                        ("Cyclic Dependency", "PricingService"), ("Cyclic Dependency", "DiscountService")}, d(store)
    assert c(store) == {("Long Parameter List", "PaymentGateway", "processPayment"), ("Long Method", "PaymentGateway", "validateAndChargeAndNotifyPayment"),
                        ("Primitive Obsession", "PaymentGateway", "email"), ("Primitive Obsession", "PaymentGateway", "phone"),
                        ("Magic Number Risk", "PaymentGateway", "taxRate")}, c(store)
    assert d(library) == {("Hub-like Modularization", "CatalogHub"), ("Deep Hierarchy", "Paperback")}, d(library)
    assert c(library) == {("Long Parameter List", "LoanDesk", "registerLoan"), ("Primitive Obsession", "LoanDesk", "zipCode"),
                           ("Magic Number Risk", "LoanDesk", "maxRetryCount")}, c(library)
    assert d(notes) == set() and c(notes) == set()
    return True
