#!/usr/bin/env python3
"""Seen by AI Kit: turn the findings into fixes people and agents can act on. Standard library only.

  python3 fixes.py write   <folder>         check fixes.json, then write fixes.md and fixes.csv
  python3 fixes.py compare <old> <new>      write compare.md in <new>: what each fix's questions got before and after

See references/fixes.md for what goes in fixes.json.
"""
import argparse
import csv
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import Problem, read_answers, read_json, read_questions, table, write  # noqa: E402

WHO = {"writer": "Writer", "developer": "Developer", "listings": "Whoever manages listings", "leader": "Owner or director"}
NEEDED = ("id", "title", "change", "why", "done_when")
LISTS = ("audience", "pages", "answers", "check_again")


def text(value):
    return isinstance(value, str) and bool(value.strip())


def waiting(fix):
    """Questions a person still has to answer."""
    return [c["ask"] for c in fix.get("confirm", []) if not text(c.get("answer"))]


def status(fix):
    return f"Done {fix['done']}" if fix.get("done") else "Needs an answer first" if waiting(fix) else "Ready"


def load(folder):
    fixes, questions = read_json(os.path.join(folder, "fixes.json")), read_questions(folder)
    asked = {q["id"]: q for q in questions}
    have = {f"{e}/{i}" + (f".{s}" if s > 1 else "") for e, i, s, _ in read_answers(folder, questions)[0]}
    if not isinstance(fixes, list) or not fixes or not all(isinstance(f, dict) for f in fixes):
        raise Problem("fixes.json must be a list of fixes, most important first.")
    bad, seen = [], set()
    for n, f in enumerate(fixes, 1):
        i = f.get("id") or f"Fix number {n}"
        bad += [f'{i}: needs "{k}".' for k in NEEDED if not text(f.get(k))]
        if i in seen:
            bad.append(f"{i} is listed twice.")
        seen.add(i)
        if f.get("who") not in WHO:
            bad.append(f'{i}: who must be one of {", ".join(WHO)}.')
        wrong = [k for k in LISTS if not isinstance(f.get(k, []), list) or not all(text(v) for v in f.get(k, []))]
        bad += [f'{i}: "{k}" must be a list of text.' for k in wrong]
        confirm = f.get("confirm", [])
        if not isinstance(confirm, list) or not all(isinstance(c, dict) and text(c.get("ask")) for c in confirm):
            bad.append(f'{i}: each "confirm" entry needs an "ask".')
        if f.get("done") and not re.fullmatch(r"\d{4}-\d\d-\d\d", str(f["done"])):
            bad.append(f'{i}: "done" must be a date such as 2027-01-15.')
        if "answers" not in wrong:
            bad += [f"{i}: there's no answer called {a}." for a in f.get("answers", []) if a not in have]
        if "check_again" not in wrong:
            bad += [f"{i}: there's no question called {q}." for q in f.get("check_again", []) if q not in asked]
    if bad:
        raise Problem("Fix these in fixes.json:\n  " + "\n  ".join(bad))
    return fixes, asked


def brief(n, f, audit, asked):
    out = [f"## {n}. {f['title']}", "", f"**{status(f)}** · {WHO[f['who']]}"
           + (f" · Helps: {', '.join(f['audience'])}" if f.get("audience") else ""), "",
           f"**For:** {audit['name']} ({audit['domain']})", "", f"**Change:** {f['change']}", "", f"**Why:** {f['why']}", ""]
    if f.get("pages"):
        out += ["**Where:**", "", *[f"- {p}" for p in f["pages"]], ""]
    if waiting(f):
        out += ["**Answer these first.** Don't guess.", "", *[f"- [ ] {a}" for a in waiting(f)], ""]
    known = [c for c in f.get("confirm", []) if text(c.get("answer"))]
    if known:
        out += ["**Confirmed:**", "", *[f"- {c['ask']} {c['answer']}" for c in known], ""]
    if text(f.get("draft")):
        out += ["**Draft wording:**", "", *["> " + line for line in f["draft"].splitlines()], ""]
    out += [f"**Done when:** {f['done_when']}", ""]
    if f.get("check_again"):
        out += ["**Ask AI again later:**", "", *[f'- "{asked[q]["question"]}"' for q in f["check_again"]], ""]
    return out + ["**Rules:** Use only the facts in this brief and on the pages it lists. If something is missing or doesn't "
                  "match, stop and ask. Get approval before you publish.", ""]


def markdown(fixes, audit, asked):
    out = [f"# Fix list: {audit['name']}", "",
           "Most important first. Each fix stands on its own, so you can do it, assign it, or paste it to an AI agent.", ""]
    out += table(["#", "Fix", "Who", "Status"], [[n, f["title"], WHO[f["who"]], status(f)] for n, f in enumerate(fixes, 1)])
    asks = [(n, a) for n, f in enumerate(fixes, 1) if not f.get("done") for a in waiting(f)]
    if asks:
        out += ["## Questions to answer first", "", "Send these to someone who knows. The fixes that need them can't start until they're answered.", "",
                *[f"- [ ] {a} (fix {n})" for n, a in asks], ""]
    for n, f in enumerate(fixes, 1):
        out += brief(n, f, audit, asked)
    return "\n".join(out)


def cell(value):
    """Spreadsheets run a cell that starts with one of these as a formula."""
    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def spreadsheet(fixes, audit, asked):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Priority", "Title", "Status", "Who", "Helps", "Change", "Why", "Where", "Answer first", "Confirmed", "Draft",
                "Done when", "Ask AI again", "Organization", "Fix ID"])
    for n, f in enumerate(fixes, 1):
        known = [f"{c['ask']} {c['answer']}" for c in f.get("confirm", []) if text(c.get("answer"))]
        w.writerow([n, *map(cell, [f["title"], status(f), WHO[f["who"]], ", ".join(f.get("audience", [])), f["change"], f["why"],
                    "\n".join(f.get("pages", [])), "\n".join(waiting(f)), "\n".join(known), f.get("draft") or "", f["done_when"],
                    "\n".join(asked[q]["question"] for q in f.get("check_again", [])), audit["name"], f["id"]])])
    return out.getvalue()


def write_fixes(folder):
    audit = read_json(os.path.join(folder, "audit.json"))
    fixes, asked = load(folder)
    write(os.path.join(folder, "fixes.md"), markdown(fixes, audit, asked))
    path = os.path.join(folder, "fixes.csv")
    with open(path, "w", encoding="utf-8-sig", newline="") as f:  # the BOM makes Excel read accents correctly
        f.write(spreadsheet(fixes, audit, asked))
    print(f"Saved {path}")
    for f in fixes:
        if not f.get("check_again"):
            print(f"Look: {f['id']} has no question to ask again, so a later audit can't show if it helped.")
    ready = sum(status(f) == "Ready" for f in fixes)
    print(f"{len(fixes)} fixes: {ready} ready, {sum(status(f).startswith('Needs') for f in fixes)} need an answer first, "
          f"{sum(bool(f.get('done')) for f in fixes)} done.")


def outcome(row, labels):
    if row["place"] == "elsewhere":
        return "answered for the wrong place"
    if row["kind"] == "name":
        got = [] if row["identified"] else ["didn't know you"]
    else:
        got = [row["level"] or ("others named, not you" if row["orgs_named"] else "nobody named")]
    got += [f"{labels.get(k, k)}: {v}" for k, v in sorted(row["facts"].items())]
    if row["own_cited"]:
        got.append("cited your site")
    return ", ".join(got) or "knew you"


def compare(old, new):
    fixes, asked = load(old)
    now = {q["id"]: q["question"] for q in read_questions(new)}
    labels = {f["id"]: f["label"] for d in (old, new) for f in read_json(os.path.join(d, "facts.json"))}
    before, after = ({(r["engine"], r["id"]): r for r in read_json(os.path.join(d, "results.json"))["answers"] if r["sample"] == 1}
                     for d in (old, new))
    engines = sorted({e for e, _ in before} & {e for e, _ in after})
    if not engines:
        raise Problem("The two audits have no assistant in common, so there's nothing to compare.")
    out = [f"# Before and after: {read_json(os.path.join(new, 'audit.json'))['name']}", "",
           "One answer per question each time. Answers change from run to run, so a change here is a sign, not proof that the fix caused it.", ""]
    for n, f in enumerate(fixes, 1):
        rows = []
        for q in f.get("check_again", []):
            for e in engines:
                a, b = before.get((e, q)), after.get((e, q))
                if now.get(q) != asked[q]["question"]:
                    rows.append([asked[q]["question"], e, "-", "-", "question changed, can't compare"])
                elif not a or not b:
                    rows.append([asked[q]["question"], e, *[outcome(r, labels) if r else "-" for r in (a, b)], "not scored both times"])
                else:
                    x, y = outcome(a, labels), outcome(b, labels)
                    rows.append([asked[q]["question"], e, x, y, "same" if x == y else "changed"])
        out += [f"## {n}. {f['title']}", "", f"Done {f['done']}." if f.get("done") else "**Not marked done,** so don't credit this fix for any change.", ""]
        out += table(["Question", "Assistant", "Before", "After", "Result"], rows) if rows else ["No question to ask again.", ""]
    write(os.path.join(new, "compare.md"), "\n".join(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("write").add_argument("folder")
    c = sub.add_parser("compare")
    c.add_argument("old")
    c.add_argument("new")
    args = ap.parse_args()
    try:
        write_fixes(args.folder) if args.command == "write" else compare(args.old, args.new)
    except Problem as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
