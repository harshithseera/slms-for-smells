"""
make_datasets.py -- builds the v2 training / evaluation data for the design-smell and code-smell SLMs.

Every label is computed by smell_rules.analyze_* on the RENDERED TEXT (never from generator state), so the label always matches
exactly what the model sees, whatever the formatting.  Splits:
  *_train, *_val, *_test_id          same distribution
  *_test_ood_style                   colon-style members + <angle> generics + Java-style return types (never in train unless --train-colon)
  *_test_ood_names                   unseen domain vocabulary and naming conventions (snake_case, IFoo, abbreviations)
  *_test_ood_scale                   much larger diagrams            (design)
  code_test_ood_lexical              unseen synonyms for the primitive-obsession / magic-number concepts (vat, gst, pincode, ...)
No structural duplicates are shared between splits.
"""
import random, json, hashlib, argparse, os, re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import smell_rules as R

# ----------------------------------------------------------------------------- vocabulary
TRAIN_NOUNS = """Order Customer Product Invoice Payment Shipment User Account Cart Ticket Booking Course Student Teacher Lecture Exam
Grade Employee Vehicle Reservation Review Coupon Warehouse Supplier Report Session Notification Subscription Playlist Track Album
Document Project Task Device Event Message Profile Catalog Loan Book Author Member Library Fine Hotel Room Guest Flight Seat
Passenger Menu Dish Table Recipe Ingredient Branch Teller Transaction Statement Budget Asset Ledger Policy Claim Premium Match
Player Team League Score Article Comment Tag Channel Post Follower Delivery Route Driver Parcel Depot Inventory Stock Batch
Contract Tender Vendor Quote Timesheet Payroll Shift Candidate Interview Offer Survey Question Answer Quiz Badge Lesson""".split()
OOD_NOUNS = """Patient Diagnosis Prescription Ward Clinic Sensor Gateway Firmware Telemetry Actuator Thermostat Quest Inventory Guild Avatar
Dungeon Spell Satellite Telescope Orbit Mission Payload Harvest Crop Tractor Irrigation Livestock Pesticide Turbine Pipeline Grid
Meter Tariff Reactor Vaccine Specimen Biopsy Aquifer Glacier Compiler Parser Token Lexer Bytecode Kernel Scheduler Mutex""".split()
ROLES = ["Service", "Repository", "Controller", "Manager", "Handler", "Factory", "Validator", "Mapper", "Gateway", "Processor",
         "Client", "Adapter", "Provider", "Builder", "Store", "Helper", "Engine", "Registry", "Planner", "Tracker"]
IMPL = ["DTO", "Entity", "Impl", "Model", "Record", "Info", "Data"]
VERBS = """create update delete find load save validate send calculate render export import sync archive notify schedule audit cancel
approve reject merge parse format encrypt fetch publish refresh generate check apply track resolve assign compute convert verify
register submit review open close reset normalize index search filter sort group release reserve match rank score transfer""".split()
HELD_VERBS = "ingest quantize reconcile hydrate migrate escalate triage provision decommission".split()
GENERIC_ATTRS = {  # name -> typical type; NONE of these contain a smell-concept token
    "id": "int", "name": "String", "status": "String", "createdAt": "Date", "updatedAt": "Date", "quantity": "int", "address": "String",
    "type": "String", "title": "String", "description": "String", "owner": "String", "total": "double", "version": "int", "code": "String",
    "label": "String", "priority": "int", "country": "String", "city": "String", "notes": "String", "rating": "double", "weight": "double",
    "color": "String", "size": "int", "url": "String", "token": "String", "count": "int", "active": "boolean", "enabled": "boolean",
    "age": "int", "height": "double", "width": "double", "price": "double", "amount": "double", "balance": "double", "level": "int",
    "startDate": "Date", "endDate": "Date", "dueDate": "Date", "category": "String", "score": "int", "language": "String", "path": "String",
    "tags": "List~String~", "items": "List~String~", "attributes": "Map~String, String~", "index": "int", "capacity": "int", "duration": "int"}
PNAMES = ["id", "name", "amount", "count", "flag", "value", "key", "limit", "offset", "query", "date", "userId", "orderId", "mode", "text",
          "target", "source", "level", "size", "options", "reason", "start", "end", "items", "ref", "label", "kind", "owner"]
PTYPES = ["String", "int", "double", "boolean", "long", "Date", "List~String~", "Map~String, int~", "Map~String, String~", "List~int~"]
EDGE_LABELS = ["uses", "creates", "owns", "calls", "has", "reads", "manages", "sends to", "depends on", "1..*"]
PO_PREFIX = ["", "", "", "billing", "customer", "contact", "primary", "shipping", "user", "home"]
PO_SUFFIX = ["", "", "Address", "Number", "Code", "No", "Id"]
PO_TYPES_STR = ["String", "String", "String", "String", "int", "long"]
PO_VALUE_OBJECTS = {"email": "EmailAddress", "phone": "PhoneNumber", "zip": "PostalCode", "postal": "PostalCode", "currency": "Currency",
                    "mobile": "PhoneNumber", "telephone": "PhoneNumber", "pincode": "PostalCode", "postcode": "PostalCode", "fax": "PhoneNumber", "iban": "Iban"}
MAGIC_NAMES = {"tax": ["taxRate", "salesTax", "taxPercent", "taxAmount"], "discount": ["discountPercentage", "discountRate", "discount", "maxDiscount"],
               "retry": ["maxRetryCount", "retryCount", "retryLimit", "retryDelay"], "timeout": ["timeoutSeconds", "timeoutMs", "connectTimeout", "readTimeout"],
               "interest": ["interestRate", "annualInterest"], "commission": ["commissionRate", "commissionPercent"],
               "vat": ["vatRate", "vatPercent"], "gst": ["gstRate", "gstPercent"], "retries": ["maxRetries", "retries"], "attempts": ["maxAttempts", "loginAttempts"],
               "markup": ["markupPercent", "markupRate"], "ttl": ["ttlSeconds", "cacheTtl"]}
MAGIC_VALUE_OBJECTS = ["TaxRate", "Duration", "Percentage", "Money", "RetryPolicy", "TimeoutPolicy"]
LM_TRAPS = ["handle", "expand", "brand", "standard", "candidate", "land", "android", "band", "demand", "command", "operand", "randomize"]

# ----------------------------------------------------------------------------- styles
@dataclass
class Style:
    layout: str = "multi"          # multi | single | mixed | colon
    attr_fmt: str = "type_first"   # type_first | name_colon | name_colon_sp | no_vis
    op_fmt: str = "plain"          # plain | ret_suffix | ret_colon | ret_prefix
    param_fmt: str = "name_colon"  # name_colon | type_first
    generic: str = "tilde"         # tilde | angle
    reverse_p: float = 0.0
    label_p: float = 0.0
    mult_p: float = 0.0
    parent_first: bool = False
    comp_agg_p: float = 0.1
    n_links: int = 0
    realize_p: float = 0.0
    dup_p: float = 0.0
    direction: bool = False

def sample_style(rng, kind="train", train_colon=0.0):
    s = Style(
        layout=rng.choices(["multi", "single", "mixed"], [50, 15, 35])[0],
        attr_fmt=rng.choices(["type_first", "name_colon", "name_colon_sp", "no_vis"], [55, 25, 10, 10])[0],
        op_fmt=rng.choices(["plain", "ret_suffix", "ret_colon"], [50, 15, 35])[0],
        param_fmt=rng.choices(["name_colon", "type_first"], [70, 30])[0],
        generic="tilde",
        reverse_p=rng.choice([0, 0, 0.3, 0.6]), label_p=rng.choice([0, 0, 0.3, 0.7]), mult_p=rng.choice([0, 0, 0.2]),
        parent_first=rng.random() < 0.5, comp_agg_p=rng.choice([0, 0.1, 0.25]), n_links=rng.choice([0, 0, 1, 2]),
        realize_p=rng.choice([0, 0, 0.1]), dup_p=rng.choice([0, 0, 0.04]), direction=rng.random() < 0.15)
    if kind == "ood_style" or (kind == "train" and rng.random() < train_colon):
        s.layout, s.generic = "colon", "angle"
        s.op_fmt = rng.choice(["ret_prefix", "ret_colon"]); s.attr_fmt = rng.choice(["name_colon", "type_first"])
    return s

# ----------------------------------------------------------------------------- diagram model
class G:
    def __init__(self, rng, nouns, nstyle="camel", verbs=VERBS, max_name_words=1):
        self.r, self.nouns, self.nstyle, self.verbs = rng, nouns, nstyle, verbs
        self.cls, self.deps, self.inh, self.real, self.links = {}, {}, set(), set(), set()
        self.counter = 0

    def name(self):
        r = self.r
        while True:
            self.counter += 1
            st = self.nstyle
            if st == "camel":
                n = r.choice(self.nouns) + (r.choice(ROLES) if r.random() < 0.55 else "")
                if r.random() < 0.12: n = r.choice(self.nouns) + n
            elif st == "letters": n = chr(65 + self.counter - 1) if self.counter <= 26 else f"C{self.counter}"
            elif st == "module": n = f"Module{self.counter}"
            elif st == "impl": n = r.choice(self.nouns) + r.choice(IMPL)
            elif st == "snake": n = (r.choice(self.nouns) + "_" + r.choice(ROLES)).lower() if r.random() < 0.6 else r.choice(self.nouns).lower() + "_" + r.choice(self.nouns).lower()
            elif st == "iprefix": n = "I" + r.choice(self.nouns) + r.choice(ROLES)
            elif st == "abbr": n = r.choice(self.nouns)[:r.choice([3, 4])] + r.choice(["Svc", "Mgr", "Ctl", "Repo", "Util", "Hlp"])
            else: n = r.choice(self.nouns)
            if n not in self.cls: return n
            if self.counter > 400: n = f"{n}{self.counter}"; 
            if n not in self.cls: return n

    def rand_params(self, k=None, names=None):
        r = self.r
        k = r.choices([0, 1, 2, 3], [45, 25, 20, 10])[0] if k is None else k
        pn = r.sample(PNAMES, min(k, len(PNAMES)))
        while len(pn) < k: pn.append(f"p{len(pn)}")
        if names == "arg": pn = [f"arg{i}" for i in range(k)]
        elif names == "short": pn = [chr(97 + i) for i in range(k)]
        return [(n, r.choice(PTYPES)) for n in pn]

    def mk_op(self, used, name=None, params=None):
        r = self.r
        while name is None:
            c = r.choice(self.verbs) + r.choice(self.nouns)
            if c not in used: name = c
        used.add(name)
        return dict(vis=r.choices("+-#", [85, 10, 5])[0], name=name, params=self.rand_params() if params is None else params,
                    ret=r.choice(["void", "int", "String", "boolean", "double", "List~String~"]) if r.random() < 0.5 else None)

    def mk_attr(self, used, name=None, typ=None):
        r = self.r
        if name is None:
            pool = [k for k in GENERIC_ATTRS if k not in used]
            name = r.choice(pool) if pool else f"field{len(used)}"
            typ = GENERIC_ATTRS.get(name, "int")
        used.add(name)
        return dict(vis=r.choices("+-#", [35, 60, 5])[0], name=name, type=typ)

    def add(self, attrs=None, ops=None):
        r = self.r; n = self.name()
        na = r.randint(0, 4) if attrs is None else attrs
        no = r.choice([0, 1, 2, 3, 4, 5, 6]) if ops is None else ops
        ua, uo = set(), set()
        self.cls[n] = {"a": [self.mk_attr(ua) for _ in range(na)], "o": [self.mk_op(uo) for _ in range(no)], "ua": ua, "uo": uo}
        return n

    def dep(self, a, b, kind=None):
        if a != b and (a, b) not in self.deps:
            r = self.r
            self.deps[(a, b)] = kind or r.choices(["assoc", "dotted", "comp", "agg"], [70, 15, 8, 7])[0]

def has_path(g, src, targets):
    adj = defaultdict(list)
    for a, b in g.deps: adj[a].append(b)
    seen, st = set(), [src]
    while st:
        v = st.pop()
        if v in targets: return True
        if v in seen: continue
        seen.add(v); st += adj[v]
    return False

def pick_targets(g, k, exclude):
    pool = [n for n in g.cls if n not in exclude]; g.r.shuffle(pool); t = pool[:k]
    while len(t) < k: t.append(g.add(ops=g.r.randint(0, 3), attrs=g.r.randint(0, 2)))
    return t

def background(g, n, max_ops=6, max_attrs=4):
    r = g.r
    ns = [g.add(ops=r.randint(0, max_ops), attrs=r.randint(0, max_attrs)) for _ in range(n)]
    outd, ind = Counter(), Counter()
    for _ in range(r.randint(0, int(n * 1.6))):
        if n < 2: break
        i, j = sorted(r.sample(range(n), 2)); a, b = ns[i], ns[j]
        if outd[a] < 3 and ind[b] < 4 and (a, b) not in g.deps: g.dep(a, b); outd[a] += 1; ind[b] += 1
    for _ in range(r.choice([0, 0, 1, 1, 2])):
        p = g.add(); ks = [g.add(ops=r.randint(0, 3)) for _ in range(r.randint(2, 5))]
        for k in ks: g.inh.add((k, p))
        if r.random() < 0.3: c = g.add(); g.inh.add((c, ks[0]))
    if r.random() < 0.15:  # interface + realizations (ignored by the rules, but present in real diagrams)
        i = g.add(attrs=0, ops=r.randint(1, 3))
        for c in r.sample(list(g.cls), min(len(g.cls), r.randint(1, 3))):
            if c != i: g.real.add((c, i))

# ----------------------------------------------------------------------------- design smell injectors / near misses
def god(g, ops=None, outdeg=None):
    r = g.r; ops = ops if ops is not None else r.choice([12, 12, 12, 13, 14, 15, 16, 17, 18])
    n = g.add(attrs=r.randint(0, 3), ops=ops)
    for t in pick_targets(g, outdeg or r.choice([4, 4, 5, 6, 7]), {n}): g.dep(n, t)
def cycle(g, k=None):
    r = g.r; k = k or r.choice([2, 2, 3, 3, 4, 5, 6])
    ring = [g.add(ops=r.randint(0, 4), attrs=r.randint(0, 2)) for _ in range(k)]
    for i in range(k): g.dep(ring[i], ring[(i + 1) % k])
    if r.random() < 0.4 and k >= 3: g.dep(ring[0], ring[2])
    others = [n for n in g.cls if n not in ring]
    if others and r.random() < 0.6:
        o = r.choice(others)
        if r.random() < 0.5: g.dep(o, r.choice(ring))
        elif not has_path(g, o, set(ring)): g.dep(r.choice(ring), o)
def hub(g, nin=None, nout=None):
    r = g.r; h = g.add(ops=r.randint(1, 6))
    nin = r.choice([5, 5, 6, 7, 8, 9]) if nin is None else nin; nout = r.choice([5, 5, 6, 7, 8, 9]) if nout is None else nout
    srcs = []
    pool = [n for n in g.cls if n != h]; r.shuffle(pool)
    while len(srcs) < nin:
        if pool and r.random() < 0.6: srcs.append(pool.pop())
        else: srcs.append(g.add(ops=r.randint(0, 3), attrs=r.randint(0, 2)))
    for x in srcs: g.dep(x, h)
    for t in pick_targets(g, nout, {h} | set(srcs)):
        if not has_path(g, t, {h}): g.dep(h, t)
def deep(g, depth=None):
    r = g.r; depth = depth or r.choice([4, 4, 5, 5, 6, 7, 8])
    prev = g.add(ops=r.randint(1, 3))
    for _ in range(depth):
        c = g.add(ops=r.randint(0, 3), attrs=r.randint(0, 2)); g.inh.add((c, prev))
        if r.random() < 0.25: g.inh.add((g.add(ops=r.randint(0, 2), attrs=0), prev))
        prev = c
def wide(g, k=None):
    r = g.r; k = k or r.choice([8, 8, 9, 10, 11, 12, 13, 14]); p = g.add(ops=r.randint(1, 4))
    for _ in range(k): g.inh.add((g.add(attrs=r.randint(0, 1), ops=r.randint(0, 2)), p))
def data(g, attrs=None):
    r = g.r; c = g.add(attrs=attrs or r.choice([6, 6, 7, 8, 9, 10, 11]), ops=0)
    for o in r.sample([n for n in g.cls if n != c], min(len(g.cls) - 1, r.randint(0, 2))): g.dep(o, c)
def diamond(g):
    a, b, c, e = [g.add(ops=g.r.randint(0, 3), attrs=g.r.randint(0, 2)) for _ in range(4)]
    for x, y in [(a, b), (a, c), (b, e), (c, e)]: g.dep(x, y)
def chain_dag(g):
    ring = [g.add(ops=g.r.randint(0, 3), attrs=g.r.randint(0, 2)) for _ in range(g.r.randint(3, 6))]
    for x, y in zip(ring, ring[1:]): g.dep(x, y)
INJECT = {"God Class": god, "Cyclic Dependency": cycle, "Hub-like Modularization": hub, "Deep Hierarchy": deep, "Wide Hierarchy": wide, "Data Class": data}
def near_miss(g, kind):
    r = g.r
    if kind == "God Class":
        god(g, ops=r.randint(8, 11), outdeg=r.randint(4, 7)) if r.random() < .5 else god(g, ops=r.choice([12, 12, 13, 15, 17]), outdeg=r.randint(0, 3))
    elif kind == "Hub-like Modularization":
        hub(g, nin=r.randint(5, 9), nout=r.randint(0, 4)) if r.random() < .5 else hub(g, nin=r.randint(0, 4), nout=r.randint(5, 9))
    elif kind == "Deep Hierarchy": deep(g, depth=r.choice([2, 3, 3]))
    elif kind == "Wide Hierarchy": wide(g, k=r.randint(5, 7))
    elif kind == "Data Class":
        data(g, attrs=r.randint(4, 5)) if r.random() < .5 else g.add(attrs=r.randint(6, 10), ops=r.randint(1, 4))
    elif kind == "Cyclic Dependency": diamond(g) if r.random() < .5 else chain_dag(g)

# ----------------------------------------------------------------------------- code smell injectors / near misses (work on existing classes)
def _rand_class(g): return g.r.choice(list(g.cls))
def _add_op(g, c, name, params): g.cls[c]["o"].append(g.mk_op(g.cls[c]["uo"], name=name, params=params))
def _add_attr(g, c, name, typ):
    g.cls[c]["a"].append(dict(vis=g.r.choices("+-#", [35, 60, 5])[0], name=name, type=typ)); g.cls[c]["ua"].add(name)
def _rand_op_name(g):
    return g.r.choice(g.verbs) + g.r.choice(g.nouns)
def lpl_pos(g, pstyle):
    n = g.r.choice([6, 6, 6, 7, 7, 8, 9, 10, 12]); _add_op(g, _rand_class(g), _rand_op_name(g), g.rand_params(n, names=pstyle))
def lpl_neg(g, pstyle):
    r = g.r; n = r.choice([3, 4, 5, 5, 5])
    ps = g.rand_params(n, names=pstyle)
    if r.random() < 0.4: ps = [(a, r.choice(["Map~String, int~", "Map~String, String~"])) if r.random() < 0.6 else (a, t) for a, t in ps]
    _add_op(g, _rand_class(g), _rand_op_name(g), ps)
def lm_pos(g, snake=False):
    r = g.r; k = r.choice([3, 3, 3, 4]); vs = r.sample(g.verbs, k); noun = r.choice(g.nouns)
    name = "_and_".join(vs) + "_" + noun.lower() if snake else "And".join([vs[0]] + [v.capitalize() for v in vs[1:]]) + noun
    _add_op(g, _rand_class(g), name, g.rand_params(r.choice([0, 0, 1, 2])))
def lm_neg(g, snake=False):
    r = g.r; v1, v2 = r.sample(g.verbs, 2); noun = r.choice(g.nouns)
    kind = r.choice(["one_and", "trap", "trap2"])
    if kind == "one_and": name = f"{v1}_and_{v2}_{noun.lower()}" if snake else f"{v1}And{v2.capitalize()}{noun}"
    elif kind == "trap": name = r.choice(LM_TRAPS) + noun
    else: name = f"{v1}{r.choice(LM_TRAPS).capitalize()}{r.choice(LM_TRAPS).capitalize()}"
    _add_op(g, _rand_class(g), name, g.rand_params(r.choice([0, 1, 2])))
def _po_name(r, term):
    base = r.choice(PO_PREFIX); suffix = r.choice(PO_SUFFIX)
    return (base + term.capitalize() if base else term) + suffix
def po_pos(g, terms):
    r = g.r; t = r.choice(terms)
    typ = r.choice(PO_TYPES_STR) if t in ("phone", "mobile", "zip", "telephone", "pincode", "fax") else "String"
    _add_attr(g, _rand_class(g), _po_name(r, t), typ)
def po_neg(g, terms):
    r = g.r; t = r.choice(terms)
    if r.random() < 0.7: _add_attr(g, _rand_class(g), _po_name(r, t), PO_VALUE_OBJECTS[t])
    else: _add_attr(g, _rand_class(g), r.choice(["name", "label", "note", "comment", "title"]) + r.choice(["Text", "Value", ""]), "String")
def magic_pos(g, terms):
    r = g.r; t = r.choice(terms); _add_attr(g, _rand_class(g), r.choice(MAGIC_NAMES[t]), r.choice(["double", "double", "int", "int", "long", "float"]))
def magic_neg(g, terms):
    r = g.r; t = r.choice(terms); nm = r.choice(MAGIC_NAMES[t]); k = r.choice(["vo", "vo", "string", "bool", "unrelated"])
    if k == "vo": _add_attr(g, _rand_class(g), nm, r.choice(MAGIC_VALUE_OBJECTS))
    elif k == "string": _add_attr(g, _rand_class(g), t + r.choice(["Code", "Policy", "Label", "Note"]), "String")
    elif k == "bool": _add_attr(g, _rand_class(g), t + r.choice(["Enabled", "Allowed", "Active"]), "boolean")
    else: _add_attr(g, _rand_class(g), r.choice(["quantity", "weight", "height", "capacity", "level", "size"]) + r.choice(["", "Max", "Limit"]), r.choice(["int", "double"]))

# ----------------------------------------------------------------------------- rendering
def _ty(s, style): return re.sub(r"~([^~]*)~", r"<\1>", s) if style.generic == "angle" else s
def fmt_attr(a, st):
    v = a["vis"]; t = _ty(a["type"], st)
    if st.attr_fmt == "type_first": return f"{v}{t} {a['name']}"
    if st.attr_fmt == "no_vis": return f"{t} {a['name']}"
    if st.attr_fmt == "name_colon": return f"{v}{a['name']}: {t}"
    return f"{v}{a['name']} : {t}"
def fmt_op(o, st):
    ps = ", ".join(f"{n}: {_ty(t, st)}" if st.param_fmt == "name_colon" else f"{_ty(t, st)} {n}" for n, t in o["params"])
    ret = _ty(o["ret"], st) if o["ret"] else None
    if st.op_fmt == "ret_prefix": return f"{o['vis']}{ret or 'void'} {o['name']}({ps})"
    if st.op_fmt == "ret_suffix" and ret: return f"{o['vis']}{o['name']}({ps}) {ret}"
    if st.op_fmt == "ret_colon" and ret: return f"{o['vis']}{o['name']}({ps}): {ret}"
    return f"{o['vis']}{o['name']}({ps})"

ARROW = {"assoc": ("-->", "<--"), "dotted": ("..>", "<.."), "comp": ("*--", "--*"), "agg": ("o--", "--o")}
def render(g, st, rng):
    lines = ["classDiagram"] + (["  direction " + rng.choice(["LR", "TB"])] if st.direction else [])
    names = list(g.cls); rng.shuffle(names)
    for n in names:
        c = g.cls[n]; mem = [fmt_attr(a, st) for a in c["a"]] + [fmt_op(o, st) for o in c["o"]]
        if not mem: lines.append(f"  class {n}"); continue
        lay = st.layout if st.layout != "mixed" else rng.choice(["multi", "single"])
        if lay == "single" and (len(mem) > 4 or st.attr_fmt == "no_vis"): lay = "multi"   # single-line members need visibility markers to be separable
        if lay == "colon": lines += [f"  {n} : {m}" for m in mem]
        elif lay == "single": lines.append(f"  class {n} {{ " + " ".join(mem) + " }")
        else: lines += [f"  class {n} {{"] + [f"    {m}" for m in mem] + ["  }"]
    edges = []
    for (a, b), k in g.deps.items():
        fwd, rev = ARROW[k]
        if k in ("comp", "agg") and rng.random() > 0.5 + st.comp_agg_p * 2: fwd, rev = ARROW["assoc"]
        mult = f' "{rng.choice(["1", "*", "0..1"])}"' if rng.random() < st.mult_p else ""
        mult2 = f'"{rng.choice(["1", "*", "1..*"])}" ' if mult else ""
        lab = f" : {rng.choice(EDGE_LABELS)}" if rng.random() < st.label_p else ""
        edges.append(f"  {b}{mult} {rev} {mult2}{a}{lab}" if rng.random() < st.reverse_p else f"  {a}{mult} {fwd} {mult2}{b}{lab}")
        if rng.random() < st.dup_p: edges.append(f"  {a} {fwd} {b}")
    for c, p in g.inh: edges.append(f"  {p} <|-- {c}" if st.parent_first else f"  {c} --|> {p}")
    for c, i in g.real:
        if rng.random() < 0.8 or True: edges.append(f"  {c} ..|> {i}")
    cl = list(g.cls)
    for _ in range(st.n_links):
        if len(cl) >= 2: a, b = rng.sample(cl, 2); edges.append(f"  {a} -- {b}")
    rng.shuffle(edges)
    return "\n".join(lines + edges)

# ----------------------------------------------------------------------------- example builders
BOOST = {"Cyclic Dependency": 1.3, "Deep Hierarchy": 1.2, "Hub-like Modularization": 2.0, "Wide Hierarchy": 2.2}   # the two smells the v1 adapter was worst at
def est_tokens(s): return int(len(s) / 3.1)
def signature(text, kind):
    m = R.parse(text); names, out, inn, par, kids, depth, _ = R.graph_stats(m)
    rows = sorted((len(c["methods"]), len(c["attrs"]), out[n], inn[n], depth(n), len(kids[n])) for n, c in m["classes"].items())
    if kind == "code": rows = (rows, tuple(sorted((x["smell"], x.get("method", x.get("attribute", ""))) for x in R.analyze_code(text))))
    return hashlib.md5(repr(rows).encode()).hexdigest()

@dataclass
class Cfg:
    nouns: list
    nstyle_pool: list
    n_range: tuple
    style_kind: str = "train"
    max_ops: int = 6
    max_attrs: int = 4
    max_tokens: int = 2200
    verbs: list = field(default_factory=lambda: VERBS)
    po_terms: list = field(default_factory=lambda: R.PO_TRAIN)
    magic_terms: list = field(default_factory=lambda: R.MAGIC_TRAIN)
    train_colon: float = 0.0
    pstyles: list = field(default_factory=lambda: [None, None, "arg", "short"])
    shrink: bool = True      # soft-reject big diagrams so most examples look like real, human-sized diagrams
    max_classes: int = 28

def make_design(rng, cfg, counts):
    g = G(rng, cfg.nouns, rng.choice(cfg.nstyle_pool), cfg.verbs)
    n = max(2, int(rng.triangular(cfg.n_range[0], cfg.n_range[1], cfg.n_range[0] + (cfg.n_range[1] - cfg.n_range[0]) * 0.3)))
    background(g, n, cfg.max_ops, cfg.max_attrs)
    k = rng.choices([0, 1, 2, 3], [0.17, 0.45, 0.28, 0.10])[0]
    w = [BOOST.get(s, 1.0) / (1 + counts[s] / 50.0) for s in R.DESIGN_SMELLS]
    chosen = []
    while len(chosen) < k:
        s = rng.choices(R.DESIGN_SMELLS, w)[0]
        if s not in chosen: chosen.append(s)
    for s in chosen: INJECT[s](g)
    rest = [s for s in R.DESIGN_SMELLS if s not in chosen]
    for s in rng.sample(rest, rng.choice([0, 0, 1, 1, 2])): near_miss(g, s)
    if cfg.shrink and (len(g.cls) > cfg.max_classes or (len(g.cls) > 16 and rng.random() < 0.35) or (len(g.cls) > 12 and rng.random() < 0.1)): return None
    st = sample_style(rng, cfg.style_kind, cfg.train_colon)
    text = render(g, st, rng)
    if est_tokens(text) > cfg.max_tokens: return None
    return text, dict(style=f"{st.layout}/{st.generic}/{st.op_fmt}", names=g.nstyle, n_classes=len(g.cls), est_tokens=est_tokens(text), injected=chosen)

def make_code(rng, cfg, counts):
    g = G(rng, cfg.nouns, rng.choice(cfg.nstyle_pool), cfg.verbs)
    n = rng.randint(*cfg.n_range)
    background(g, n, cfg.max_ops, cfg.max_attrs)
    pstyle = rng.choice(cfg.pstyles); snake = rng.random() < 0.15
    k = rng.choices([0, 1, 2, 3], [0.22, 0.43, 0.25, 0.10])[0]
    smells = R.CODE_SMELLS
    w = [1.0 / (1 + counts[s] / 50.0) for s in smells]; chosen = []
    while len(chosen) < k:
        s = rng.choices(smells, w)[0]
        if s not in chosen: chosen.append(s)
    pos = {"Long Parameter List": lambda: lpl_pos(g, pstyle), "Long Method": lambda: lm_pos(g, snake),
           "Primitive Obsession": lambda: po_pos(g, cfg.po_terms), "Magic Number Risk": lambda: magic_pos(g, cfg.magic_terms)}
    neg = {"Long Parameter List": lambda: lpl_neg(g, pstyle), "Long Method": lambda: lm_neg(g, snake),
           "Primitive Obsession": lambda: po_neg(g, cfg.po_terms), "Magic Number Risk": lambda: magic_neg(g, cfg.magic_terms)}
    for s in chosen:
        for _ in range(rng.choice([1, 1, 1, 2])): pos[s]()
    for s in smells:
        if s not in chosen:
            for _ in range(rng.choice([0, 1, 1, 2])): neg[s]()
    if cfg.shrink and len(g.cls) > cfg.max_classes: return None
    st = sample_style(rng, cfg.style_kind, cfg.train_colon)
    text = render(g, st, rng)
    if est_tokens(text) > cfg.max_tokens: return None
    return text, dict(style=f"{st.layout}/{st.generic}/{st.op_fmt}", names=g.nstyle, n_classes=len(g.cls), est_tokens=est_tokens(text), injected=chosen, pstyle=pstyle or "named")

def build_split(kind, name, n, seed, cfg, seen_sig, reasoned=True):
    rng = random.Random(seed); rows, counts = [], Counter(); tries = 0
    smells = R.DESIGN_SMELLS if kind == "design" else R.CODE_SMELLS
    while len(rows) < n:
        tries += 1
        if tries > n * 60: raise RuntimeError(f"{name}: cannot reach {n} unique examples")
        ex = (make_design if kind == "design" else make_code)(rng, cfg, counts)
        if not ex: continue
        text, meta = ex
        sig = signature(text, kind)
        if sig in seen_sig: continue
        seen_sig.add(sig)
        if kind == "design": target = R.design_target(text, reasoned); gold = R.analyze_design(text)["smells"]; system = R.DESIGN_SYSTEM_REASONED if reasoned else R.DESIGN_SYSTEM_DIRECT
        else: target = R.code_target(text); gold = json.loads(target); system = R.CODE_SYSTEM
        for sm in {x["smell"] for x in gold}: counts[sm] += 1
        meta.update(split=name, gold_smells=sorted({x["smell"] for x in gold}), n_gold=len(gold))
        rows.append({"messages": [{"role": "system", "content": system}, {"role": "user", "content": text},
                                  {"role": "assistant", "content": target}], "meta": meta})
    return rows

def stats(rows, kind):
    smells = R.DESIGN_SMELLS if kind == "design" else R.CODE_SMELLS
    c = Counter(s for r in rows for s in r["meta"]["gold_smells"])
    toks = [r["meta"]["est_tokens"] for r in rows]; out_toks = [len(r["messages"][2]["content"]) / 3.1 for r in rows]
    inj = Counter(); suc = Counter()
    for r in rows:
        for sm in r["meta"]["injected"]:
            inj[sm] += 1; suc[sm] += sm in r["meta"]["gold_smells"]
    return dict(n=len(rows), injection_success={sm: f"{suc[sm]}/{inj[sm]}" for sm in smells}, clean_pct=round(100 * sum(1 for r in rows if not r["meta"]["gold_smells"]) / len(rows), 1),
                diagrams_with_smell={s: c[s] for s in smells}, mean_classes=round(sum(r["meta"]["n_classes"] for r in rows) / len(rows), 1),
                est_input_tokens_mean=int(sum(toks) / len(toks)), est_input_tokens_max=max(toks),
                est_output_tokens_mean=int(sum(out_toks) / len(out_toks)), est_output_tokens_max=int(max(out_toks)),
                styles=dict(Counter(r["meta"]["style"] for r in rows).most_common(4)))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data"); ap.add_argument("--scale", type=float, default=1.0, help="multiplies split sizes")
    ap.add_argument("--seed", type=int, default=7); ap.add_argument("--train-colon", type=float, default=0.0,
                    help="fraction of TRAIN diagrams in colon/angle/Java style (makes ood_style in-distribution)")
    ap.add_argument("--direct", action="store_true", help="design targets are a bare JSON array (no metrics/cycles reasoning)")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    S = lambda x: max(20, int(x * a.scale))
    train_cfg = lambda **kw: Cfg(nouns=TRAIN_NOUNS, nstyle_pool=["camel"] * 7 + ["letters", "module", "impl"], train_colon=a.train_colon, **kw)
    ood_names = dict(nouns=OOD_NOUNS + TRAIN_NOUNS[:10], nstyle_pool=["snake", "iprefix", "abbr", "camel"], verbs=VERBS + HELD_VERBS)
    plans = {
      "design": [("train", S(6000), train_cfg(n_range=(2, 14))),
                 ("val", S(300), train_cfg(n_range=(2, 14))), ("test_id", S(600), train_cfg(n_range=(2, 14))),
                 ("test_ood_style", S(300), Cfg(nouns=TRAIN_NOUNS, nstyle_pool=["camel"] * 7 + ["letters", "module", "impl"], n_range=(2, 14), style_kind="ood_style")),
                 ("test_ood_names", S(300), Cfg(n_range=(2, 14), **ood_names)),
                 ("test_ood_scale", S(200), Cfg(nouns=TRAIN_NOUNS, nstyle_pool=["camel", "camel", "impl"], n_range=(22, 32), max_ops=3, max_attrs=2, max_tokens=3300, shrink=False))],
      "code":   [("train", S(5000), Cfg(nouns=TRAIN_NOUNS, nstyle_pool=["camel"] * 7 + ["letters", "module", "impl"], n_range=(2, 9), train_colon=a.train_colon, max_tokens=1800)),
                 ("val", S(250), train_cfg(n_range=(2, 9), max_tokens=1800)), ("test_id", S(500), train_cfg(n_range=(2, 9), max_tokens=1800)),
                 ("test_ood_style", S(250), Cfg(nouns=TRAIN_NOUNS, nstyle_pool=["camel"] * 7 + ["impl"], n_range=(2, 9), style_kind="ood_style", max_tokens=1800)),
                 ("test_ood_names", S(250), Cfg(n_range=(2, 9), max_tokens=1800, **ood_names)),
                 ("test_ood_lexical", S(300), Cfg(nouns=TRAIN_NOUNS, nstyle_pool=["camel"] * 7 + ["impl"], n_range=(2, 9), max_tokens=1800,
                                                  po_terms=R.PO_HELD, magic_terms=R.MAGIC_HELD, verbs=VERBS + HELD_VERBS)),
                 ("test_ood_scale", S(150), Cfg(nouns=TRAIN_NOUNS, nstyle_pool=["camel", "impl"], n_range=(16, 24), max_ops=3, max_attrs=2, max_tokens=3000, shrink=False))]}
    report = {}
    for kind in ("design", "code"):
        seen = set(); report[kind] = {}
        for i, (name, n, cfg) in enumerate(plans[kind]):
            rows = build_split(kind, name, n, a.seed * 1000 + i + (0 if kind == "design" else 500), cfg, seen, reasoned=not a.direct)
            with open(f"{a.out}/{kind}_{name}.jsonl", "w") as f:
                for r in rows: f.write(json.dumps(r) + "\n")
            report[kind][name] = stats(rows, kind); print(kind, name, report[kind][name]["n"], flush=True)
    json.dump(report, open(f"{a.out}/dataset_stats.json", "w"), indent=1)

if __name__ == "__main__": main()
