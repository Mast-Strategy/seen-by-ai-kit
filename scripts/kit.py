#!/usr/bin/env python3
"""Seen by AI Kit: check the setup, prepare answers for review, and score them. Standard library only.

  python3 kit.py check <folder>   find mistakes in audit.json, questions.csv and facts.json
  python3 kit.py pack  <folder>   write paste-pack.md, for asking assistants by hand
  python3 kit.py prep  <folder>   write judgments.json, one entry per answer, with hints to check
  python3 kit.py score <folder>   write results.json and scoreboard.md from the reviewed judgments

Answers live in answers/<engine>/<id>.md. Repeat samples are <id>.2.md, <id>.3.md.
"""
import argparse
import collections
import csv
import hashlib
import json
import os
import re
import sys
from urllib.parse import urlparse

KINDS = ("choose", "learn", "name")
VERDICTS = ("right", "wrong", "missing", "unsure")
PLACES = ("ok", "elsewhere")
STAGES = ("Found by name", "Facts right", "Cited", "Named", "Picked")
MIN_SAMPLE = 5          # fewer answers than this: too few to call a stage solid
MIN_AUDIENCE = 3        # choose and learn questions per audience
SOLID_KNOWN = 0.8       # stages 1 and 2
SOLID_VISIBLE = 0.2     # stages 3 to 5

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia"}
CITIES = ("New York City", "Long Island", "Los Angeles", "Chicago", "Houston", "Phoenix", "Philadelphia",
          "San Antonio", "San Diego", "Dallas", "Austin", "San Francisco", "Seattle", "Denver", "Nashville",
          "Boston", "Detroit", "Portland", "Las Vegas", "Baltimore", "Milwaukee", "Albuquerque", "Atlanta",
          "Miami", "Minneapolis", "St. Louis", "Pittsburgh", "Cincinnati", "Cleveland", "Tampa", "Orlando",
          "Charlotte", "Kansas City", "Indianapolis", "Salt Lake City", "New Orleans", "Sacramento")

URL = re.compile(r"https?://[^\s)\]>\"'<]+")
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
# Not after an initial or a short form, so "5 W. Main St. Denver" stays in one piece
SENTENCE = re.compile(r"(?<=[.!?])(?<!\b[A-Z]\.)(?<!\b(?:St|Dr|Mr|Ms|Rd|No)\.)(?<!\b(?:Ave|Mrs|Rev|Ste)\.)\s+|\n+")
STREET = r"(?! (?:St|Street|Ave|Avenue|Blvd|Rd|Road|Dr|Drive|Way|Ln|Lane)\b)"  # "Nevada Ave" isn't Nevada
DOUBT = re.compile(r"\b(not|no|never|cannot|unable|unclear|unconfirmed|without)\b|n['’]t\b", re.I)


class Problem(Exception):
    """A mistake in the user's files, shown without a traceback."""


# ---------- reading ----------

def read_json(path, default=None):
    if not os.path.exists(path):
        if default is not None:
            return default
        raise Problem(f"Missing {path}")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise Problem(f"{path} isn't valid JSON: {e}")


def read_questions(folder):
    path = os.path.join(folder, "questions.csv")
    if not os.path.exists(path):
        raise Problem(f"Missing {path}")
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [{(k or "").strip(): (v or "").strip() if isinstance(v, str) else "" for k, v in r.items()}
                for r in csv.DictReader(f)]
    missing = {"id", "kind", "audience", "local", "question"} - set(rows[0] if rows else {})
    if missing:
        raise Problem(f"questions.csv needs these columns: {', '.join(sorted(missing))}")
    return [r for r in rows if r["id"]]


def read_answers(folder, questions):
    """[(engine, id, sample, path)], plus files that match no question."""
    root, ids, found, skipped = os.path.join(folder, "answers"), {q["id"] for q in questions}, [], []
    if not os.path.isdir(root):
        raise Problem(f"No answers yet: {root} doesn't exist")
    for engine in sorted(os.listdir(root)):
        if not os.path.isdir(os.path.join(root, engine)):
            continue
        for name in sorted(os.listdir(os.path.join(root, engine))):
            m = re.fullmatch(r"(.+?)(?:\.(\d+))?\.(?:md|txt)", name)
            if not m:
                continue
            if m.group(1) in ids:
                found.append((engine, m.group(1), int(m.group(2) or 1), os.path.join(root, engine, name)))
            else:
                skipped.append(f"{engine}/{name}")
    return found, skipped


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def meta_for(path):
    return read_json(re.sub(r"\.(md|txt)$", ".meta.json", path), {})


# ---------- matching ----------

def phrase(text):
    return re.compile(r"(?<!\w)" + re.escape(text.strip()) + r"(?!\w)", re.I)


def domain(url):
    url = url if "://" in url else "https://" + url
    return urlparse(url).netloc.lower().split("@")[-1].split(":")[0].removeprefix("www.")


def owned(url, own):
    d, own = domain(url), domain(own)
    return d == own or d.endswith("." + own)


def cited(text):
    """Links in the answer, without images or tracking tags."""
    links = (u.rstrip(".,;:*") for u in URL.findall(IMAGE.sub(" ", text)))
    return sorted({re.sub(r"[?&]utm_source=[^&#]*", "", u) for u in links})


def prose(text):
    return URL.sub(" ", IMAGE.sub(" ", text))


def names_org(text, audit):
    """True when the answer names the organization, skipping sentences about a look-alike."""
    names = [phrase(n) for n in [audit["name"], *audit.get("aliases", [])]]
    lookalikes = [phrase(n) for n in audit.get("not_confused_with", [])]
    for s in SENTENCE.split(prose(text)):
        for look in lookalikes:
            s = look.sub(" ", s)
        if any(n.search(s) for n in names):
            return True
    return False


def other_places(text, meta, audit):
    """Places outside the service area that the answer leans on. US only. A hint, not a verdict."""
    ok = [p.lower() for p in [audit.get("home", ""), *audit.get("places", [])] if p]
    fine = lambda place: any(place.lower() in p or p in place.lower() for p in ok)
    home_states = {n for a, n in STATES.items() if any(re.search(rf",\s*{a}\b", p, re.I) or n.lower() in p for p in ok)}
    seen = collections.Counter()
    for address in meta.get("map_addresses") or []:
        m = re.search(r",\s*([^,]+),\s*([A-Z]{2})\b", address or "")
        if m and STATES.get(m.group(2)) not in home_states and not fine(m.group(1)):
            seen[f"{m.group(1).strip()}, {m.group(2)}"] += 2
    body = prose(text)
    for name in STATES.values():
        if name not in home_states and not fine(name):
            seen[name] += len(re.findall(rf"\b{name}\b{STREET}", body))
    for city in CITIES:
        if not fine(city):
            seen[city] += len(re.findall(rf"\b{re.escape(city)}\b{STREET}", body))
    for m in re.finditer(r"\b([A-Z][\w.]+(?: [A-Z][\w.]+)*), ([A-Z]{2})\b", body):
        if m.group(2) in STATES and STATES[m.group(2)] not in home_states and not fine(m.group(1)):
            seen[f"{m.group(1)}, {m.group(2)}"] += 1
    return [p for p, n in seen.most_common(5) if n]


def fact_hint(text, fact):
    """Sort a fact into looks right / looks wrong / read it / not found. A person still decides."""
    right = doubt = wrong = False
    for s in SENTENCE.split(IMAGE.sub(" ", text)):  # links stay: a donation page is a fact too
        if any(phrase(a).search(s) for a in fact.get("accept", [])):
            if DOUBT.search(s):
                doubt = True
            else:
                right = True
        wrong = wrong or any(phrase(w).search(s) for w in fact.get("wrong", []))
    if (right and wrong) or (doubt and not wrong):
        return "read it: mixed or doubtful wording"
    if wrong:
        return "looks wrong"
    return "looks right" if right else "not found"


# ---------- commands ----------

def check(folder):
    audit = read_json(os.path.join(folder, "audit.json"))
    questions, facts = read_questions(folder), read_json(os.path.join(folder, "facts.json"))
    errors, warnings = [], []
    for key in ("name", "domain", "type", "home", "serves"):
        if not audit.get(key):
            errors.append(f'audit.json needs "{key}".')
    if audit.get("type") not in ("business", "nonprofit"):
        errors.append('audit.json "type" must be "business" or "nonprofit".')
    if audit.get("serves") not in ("local", "national"):
        errors.append('audit.json "serves" must be "local" or "national".')
    if errors:
        return errors, warnings
    places = [phrase(p) for p in [audit["home"], audit["home"].split(",")[0], *audit.get("places", [])]]
    names = [phrase(n) for n in [audit["name"], *audit.get("aliases", []), domain(audit["domain"])]]
    ids = [q["id"] for q in questions]
    for i, n in collections.Counter(ids).items():
        if n > 1:
            errors.append(f"{i} is used {n} times in questions.csv.")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", i):
            errors.append(f'"{i}" is not a usable id. Use letters, numbers, - and _.')
    for q in questions:
        i, named, placed = q["id"], any(n.search(q["question"]) for n in names), any(p.search(q["question"]) for p in places)
        if q["kind"] not in KINDS:
            errors.append(f'{i}: kind "{q["kind"]}" must be one of {", ".join(KINDS)}.')
        elif q["kind"] == "name" and not named:
            errors.append(f"{i}: a name question must name the organization.")
        elif q["kind"] != "name" and named:
            errors.append(f"{i}: only name questions may name the organization. This one gives the answer away.")
        if q["local"] not in ("yes", "no"):
            errors.append(f'{i}: local must be "yes" or "no".')
        elif q["local"] == "yes" and not placed:
            errors.append(f"{i}: marked local but names no place, so the assistant will guess one.")
        elif q["kind"] == "choose" and q["local"] == "no" and audit["serves"] == "local":
            warnings.append(f"{i}: you serve one area, but this question names no place. The assistant may guess one.")
    count = collections.Counter(q["kind"] for q in questions)
    for kind, least in (("choose", 8), ("learn", 5), ("name", 5)):
        if count[kind] < least:
            warnings.append(f"Only {count[kind]} {kind} questions. Aim for at least {least}.")
    if audit["type"] == "nonprofit":
        have = {q["audience"].lower() for q in questions}
        for who in ("donor", "volunteer", "help-seeker", "reader"):
            if who not in have:
                warnings.append(f"No {who} questions. Add some, or say in the report why they don't apply.")
    asked = collections.Counter(q["audience"].lower() for q in questions if q["kind"] != "name")
    for who in sorted({q["audience"].lower() for q in questions if q["audience"]}):
        if 0 < asked[who] < MIN_AUDIENCE:
            warnings.append(f"Only {asked[who]} choose or learn questions for {who}. Ask at least {MIN_AUDIENCE}, or don't draw conclusions about them.")
    seen = set()
    for f in facts:
        i = f.get("id") or "(no id)"
        if i in seen:
            errors.append(f"Fact {i} is listed twice.")
        seen.add(i)
        for key in ("id", "label", "truth", "page"):
            if not f.get(key):
                errors.append(f'Fact {i} needs "{key}".')
        if not f.get("asked_in"):
            warnings.append(f"Fact {i} has no question that asks about it, so it won't be checked.")
        for a in f.get("asked_in", []):
            if a not in ids:
                errors.append(f"Fact {i} points to question {a}, which doesn't exist.")
    if not any(f.get("critical") for f in facts):
        warnings.append("No fact is marked critical. Mark the ones that would cost money or hurt someone if wrong.")
    return errors, warnings


def pack(folder):
    out = ["# Questions to ask by hand", "",
           "Start a fresh private or temporary chat for each question. Copy the whole answer, with its links,",
           "into `answers/<engine>/<id>.md`. For a repeat, use `<id>.2.md` and `<id>.3.md`.", ""]
    for q in read_questions(folder):
        out += [f"**{q['id']}**", "", "```text", q["question"], "```", ""]
    write(os.path.join(folder, "paste-pack.md"), "\n".join(out))


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("Saved", path)


def prep(folder):
    audit, questions = read_json(os.path.join(folder, "audit.json")), read_questions(folder)
    facts = read_json(os.path.join(folder, "facts.json"))
    path = os.path.join(folder, "judgments.json")
    old, new, by_id = read_json(path, {}), {}, {q["id"]: q for q in questions}
    answers, skipped = read_answers(folder, questions)
    changed = []
    for engine, qid, sample, apath in answers:
        text, meta, key = read_text(apath), meta_for(apath), f"{engine}/{qid}" + (f".{sample}" if sample > 1 else "")
        mark = hashlib.sha256(text.encode()).hexdigest()[:12]
        before = old.get(key) or {}
        same = before.get("answer_hash") == mark
        if before.get("reviewed") and not same:
            changed.append(key)
        entry = {"question": by_id[qid]["question"], "reviewed": False, "answer_hash": mark}
        if by_id[qid]["kind"] == "name":
            entry["identified"] = None
            asked = [f for f in facts if qid in f.get("asked_in", [])]
            entry["facts"] = {f["id"]: None for f in asked}
            entry["hints"] = {"truth": {f["id"]: f["truth"] for f in asked},
                              "facts": {f["id"]: fact_hint(text, f) for f in asked}}
        else:
            entry.update(picked=[], shortlisted=[], mentioned=[], place="ok", facts={})
            entry["hints"] = {"names_you": names_org(text, audit), "other_places": other_places(text, meta, audit),
                              "businesses_on_map": meta.get("map_names") or []}
        if len(text.strip()) < 80:
            entry["hints"]["warning"] = "Very short. Check that the answer was collected properly."
        if same:  # keep the review, refresh the hints
            entry = {**entry, **before, "hints": entry["hints"]}
        new[key] = entry
    dropped = [k for k in old if k not in new and old[k].get("reviewed")]
    if dropped:
        raise Problem("These reviewed answers are missing from answers/, so nothing was changed: " + ", ".join(dropped))
    write(path, json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    print(f"{sum(not e['reviewed'] for e in new.values())} of {len(new)} answers still need review.")
    if changed:
        print("Changed since you reviewed them, so review them again:", ", ".join(changed))
    if skipped:
        print("Skipped (no matching question id):", ", ".join(skipped))


def validate(key, j, kind, fact_ids):
    bad = []
    if kind == "name" and not isinstance(j.get("identified"), bool):
        bad.append('"identified" must be true or false')
    if kind != "name":
        for level in ("picked", "shortlisted", "mentioned"):
            if not isinstance(j.get(level), list) or not all(isinstance(x, str) for x in j.get(level, [])):
                bad.append(f'"{level}" must be a list of names')
        if j.get("place") not in PLACES:
            bad.append('"place" must be "ok" or "elsewhere"')
    for f, v in (j.get("facts") or {}).items():
        if f not in fact_ids:
            bad.append(f'unknown fact "{f}"')
        elif v not in VERDICTS:
            bad.append(f'fact "{f}" must be one of {", ".join(VERDICTS)}')
    return [f"{key}: {b}" for b in bad]


def ratio(n, d):
    return {"count": n, "of": d}


def stage_status(r, solid):
    if not r["of"]:
        return "not tested"
    if not r["count"]:
        return "not yet"
    if r["of"] < MIN_SAMPLE:
        return "started (few answers)"
    return "solid" if r["count"] / r["of"] >= solid else "started"


def tally(rows, critical):
    """Numbers for one group of answers. Uses first samples only, so repeats can't tilt the rates."""
    first = [r for r in rows if r["sample"] == 1]
    named = [r for r in first if r["kind"] == "name"]
    open_ = [r for r in first if r["kind"] != "name"]
    fair = [r for r in open_ if r["place"] == "ok"]
    chances = [r for r in fair if r["orgs_named"]]
    rest = [r for r in fair if not r["orgs_named"]]
    verdicts = [(f, v) for r in named for f, v in r["facts"].items()]
    facts = collections.Counter(v for _, v in verdicts)
    out = {
        "found": ratio(sum(r["identified"] for r in named), len(named)),
        "facts_right": ratio(facts["right"], len(verdicts)),
        "facts": {v: facts[v] for v in VERDICTS},
        "critical_wrong": sorted({f for r in first for f, v in r["facts"].items() if v == "wrong" and f in critical}),
        "unbranded_answers": len(open_), "set_aside_wrong_place": len(open_) - len(fair),
        "naming_chances": len(chances),
        "named": ratio(sum(r["level"] is not None for r in chances), len(chances)),
        "picked": ratio(sum(r["level"] == "picked" for r in chances), len(chances)),
        "shortlisted": ratio(sum(r["level"] == "shortlisted" for r in chances), len(chances)),
        "mentioned": ratio(sum(r["level"] == "mentioned" for r in chances), len(chances)),
        "cited": ratio(sum(r["own_cited"] for r in fair), len(fair)),
        "cited_where_nobody_named": ratio(sum(r["own_cited"] for r in rest), len(rest)),
        "opened_not_cited": sum(r["own_opened"] and not r["own_cited"] for r in fair),
    }
    status = [stage_status(out["found"], SOLID_KNOWN), stage_status(out["facts_right"], SOLID_KNOWN),
              stage_status(out["cited"], SOLID_VISIBLE), stage_status(out["named"], SOLID_VISIBLE),
              stage_status(out["picked"], SOLID_VISIBLE)]
    if out["critical_wrong"] and status[1] == "solid":
        status[1] = "started"
    out["stages"] = dict(zip(STAGES, status))
    out["work_on_next"] = next((s for s, v in out["stages"].items() if v != "solid" and v != "not tested"), None)
    return out


def missed(rows):
    """Questions where an assistant named others and left you out. First samples only."""
    out = {}
    for r in rows:
        if r["sample"] == 1 and r["kind"] != "name" and r["place"] == "ok" and r["orgs_named"] and r["level"] is None:
            out.setdefault(r["id"], {"audience": r["audience"], "question": r["question"], "engines": []})["engines"].append(r["engine"])
    return sorted(out.values(), key=lambda m: (m["audience"], m["question"]))


def score(folder):
    errors, _ = check(folder)
    if errors:
        raise Problem("Fix the setup first (kit.py check):\n  " + "\n  ".join(errors))
    audit, questions = read_json(os.path.join(folder, "audit.json")), read_questions(folder)
    facts = read_json(os.path.join(folder, "facts.json"))
    judgments, by_id = read_json(os.path.join(folder, "judgments.json")), {q["id"]: q for q in questions}
    fact_ids, critical = {f["id"] for f in facts}, {f["id"] for f in facts if f.get("critical")}
    me = {n.lower() for n in [audit["name"], *audit.get("aliases", [])]}
    rows, waiting, bad = [], [], []
    answers, skipped = read_answers(folder, questions)
    for engine, qid, sample, apath in answers:
        key, q = f"{engine}/{qid}" + (f".{sample}" if sample > 1 else ""), by_id[qid]
        j, text = judgments.get(key), read_text(apath)
        if not j or not j.get("reviewed") or j.get("answer_hash") != hashlib.sha256(text.encode()).hexdigest()[:12]:
            waiting.append(key)
            continue
        problems = validate(key, j, q["kind"], fact_ids)
        if problems:
            bad += problems
            continue
        meta, urls = meta_for(apath), cited(text)
        levels = {lv: j.get(lv, []) for lv in ("picked", "shortlisted", "mentioned")}
        level = next((lv for lv, names in levels.items() if any(n.lower() in me for n in names)), None)
        opened = meta.get("opened_pages") or []
        rows.append({
            "engine": engine, "id": qid, "sample": sample, "kind": q["kind"], "audience": q["audience"].lower() or "general",
            "question": q["question"], "identified": bool(j.get("identified")), "facts": j.get("facts") or {},
            "place": j.get("place", "ok"), "level": level,
            "orgs": levels["picked"] + levels["shortlisted"],
            "orgs_named": bool(levels["picked"] or levels["shortlisted"] or level),
            "own_cited": any(owned(u, audit["domain"]) for u in urls),
            "own_opened": any(owned(u, audit["domain"]) for u in opened),
            "cited_domains": sorted({domain(u) for u in urls}), "opened_domains": sorted({domain(u) for u in opened})})
    if bad:
        raise Problem("Fix these in judgments.json:\n  " + "\n  ".join(bad))
    if not rows:
        raise Problem('Nothing to score. Review judgments.json and set "reviewed": true on each entry you finish.')

    engines = sorted({r["engine"] for r in rows})
    unbranded = [r for r in rows if r["kind"] != "name" and r["sample"] == 1 and r["place"] == "ok"]
    others, cites = collections.defaultdict(set), collections.defaultdict(set)
    for r in unbranded:
        for o in {o.strip() for o in r["orgs"]}:
            if o.lower() not in me:
                others[o].add((r["engine"], r["id"]))
        for d in r["cited_domains"]:
            if not owned(d, audit["domain"]):
                cites[d].add((r["engine"], r["id"]))
    groups = collections.defaultdict(list)
    for r in rows:
        groups[(r["engine"], r["id"])].append(r)
    repeats = [{"engine": e, "id": i, "samples": len(g), "named": sum(r["level"] is not None for r in g),
                "cited": sum(r["own_cited"] for r in g),
                "always_there": sorted(set.intersection(*[{o.lower() for o in r["orgs"]} for r in g]))}
               for (e, i), g in sorted(groups.items()) if len(g) > 1 and g[0]["kind"] != "name"]
    top = lambda d: [[k, len(v)] for k, v in sorted(d.items(), key=lambda kv: (-len(kv[1]), kv[0].lower()))]
    expected = {(e, q["id"]) for e in engines for q in questions}
    results = {
        "organization": audit["name"], "engines": {e: tally([r for r in rows if r["engine"] == e], critical) for e in engines},
        "all": tally(rows, critical),
        "by_audience": {a: tally([r for r in rows if r["audience"] == a], critical) for a in sorted({r["audience"] for r in rows})},
        "missed": missed(rows),
        "who_was_named": top(others), "cited_domains": top(cites), "repeats": repeats,
        "set_aside": [{"engine": r["engine"], "id": r["id"], "question": r["question"]} for r in rows if r["place"] == "elsewhere"],
        "waiting_for_review": waiting, "not_collected": sorted("/".join(k) for k in expected - {(a[0], a[1]) for a in answers}),
        "skipped_files": skipped, "answers": rows}
    write(os.path.join(folder, "results.json"), json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    board = scoreboard(audit, facts, results)
    write(os.path.join(folder, "scoreboard.md"), board)
    print("\n" + board)


def of(r):
    return f"{r['count']} of {r['of']}" if r["of"] else "-"


def table(head, rows):
    clean = lambda c: str(c).replace("|", "\\|")
    return ["| " + " | ".join(map(clean, r)) + " |" for r in [head, ["---"] * len(head), *rows]] + [""]


def scoreboard(audit, facts, res):
    engines, label = res["engines"], {f["id"]: f for f in facts}
    out = [f"# Scoreboard: {audit['name']}", ""]
    if res["waiting_for_review"]:
        out += [f"**Incomplete:** {len(res['waiting_for_review'])} answers haven't been reviewed and aren't counted.", ""]
    if res["not_collected"]:
        out += [f"**Not collected:** {len(res['not_collected'])} answers are missing. They're left out, not counted as losses.", ""]
    wrong = [(e, f) for e, t in engines.items() for f in t["critical_wrong"]]
    if wrong:
        out += ["## Fix first: critical facts AI gets wrong", ""]
        out += table(["Assistant", "Fact", "Truth", "Page that shows it"],
                     [[e, label[f]["label"], label[f]["truth"], label[f]["page"]] for e, f in wrong])
    out += ["## Where you are", ""]
    counts = ("found", "facts_right", "cited", "named", "picked")
    out += table(["Stage", *engines],
                 [[f"{n}. {s}", *[f"{t['stages'][s]} ({of(t[c])})" for t in engines.values()]]
                  for n, (s, c) in enumerate(zip(STAGES, counts), 1)]
                 + [["**Work on next**", *[t["work_on_next"] or "Keep it up" for t in engines.values()]]])
    out += ["Rule of thumb: stages 1 and 2 are solid at 80%, stages 3 to 5 at 20%, with at least 5 answers.", "",
            "## Unbranded questions", ""]
    out += table(["", *engines, "All"], [[name, *[get(t) for t in [*engines.values(), res["all"]]]] for name, get in (
        ("Answers", lambda t: t["unbranded_answers"]),
        ("Set aside: answered for the wrong place", lambda t: t["set_aside_wrong_place"]),
        ("Named somebody (you could have been named)", lambda t: t["naming_chances"]),
        ("...picked you", lambda t: of(t["picked"])),
        ("...shortlisted you", lambda t: of(t["shortlisted"])),
        ("...only mentioned you", lambda t: of(t["mentioned"])),
        ("Named nobody (you could have been cited)", lambda t: t["cited_where_nobody_named"]["of"]),
        ("...cited your site", lambda t: of(t["cited_where_nobody_named"])))])
    out += ["## By audience", ""]
    out += table(["Audience", "Found by name", "Facts right", "Cited", "Named", "Picked"],
                 [[a, *[of(t[c]) for c in counts]] for a, t in res["by_audience"].items()])
    out += ["All assistants together. These are small groups, so read them as leads to follow, not rates.", ""]
    if res["missed"]:
        out += ["## Where others were named and you weren't", ""]
        out += table(["Audience", "Question", "Assistant"], [[m["audience"], m["question"], ", ".join(m["engines"])] for m in res["missed"]])
    facts_rows = []
    for f in facts:
        cells = []
        for e in engines:
            v = [r["facts"][f["id"]] for r in res["answers"] if r["engine"] == e and r["sample"] == 1 and f["id"] in r["facts"]]
            cells.append(", ".join(dict.fromkeys(v)) or "-")
        facts_rows.append([f["label"], f["truth"], *cells])
    if facts_rows:
        out += ["## Fact check", ""] + table(["Fact", "Truth", *engines], facts_rows)
    if res["who_was_named"]:
        out += ["## Who else was named", ""] + table(["Organization", "Answers"], res["who_was_named"][:12])
    if res["cited_domains"]:
        out += ["## Sites cited most", ""] + table(["Site", "Answers"], res["cited_domains"][:12])
    if res["repeats"]:
        out += ["## Repeat samples", ""] + table(["Question", "Samples", "Named you", "Cited you", "Named every time"],
            [[f"{r['engine']}/{r['id']}", r["samples"], r["named"], r["cited"], ", ".join(r["always_there"]) or "nobody"] for r in res["repeats"]])
    out += ["Rates use the first sample of each question. Answers change from run to run, so treat small differences as noise.", ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("check", "pack", "prep", "score"))
    ap.add_argument("folder")
    args = ap.parse_args()
    try:
        if args.command == "check":
            errors, warnings = check(args.folder)
            for e in errors:
                print("Fix: ", e)
            for w in warnings:
                print("Look:", w)
            print(f"\n{len(errors)} to fix, {len(warnings)} to look at.")
            return 1 if errors else 0
        {"pack": pack, "prep": prep, "score": score}[args.command](args.folder)
    except Problem as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
