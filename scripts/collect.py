#!/usr/bin/env python3
"""Ask the questions for you, where a clean automatic way exists. Standard library only.

  python3 collect.py claude  <folder> [ids...]   Claude Code, one clean run per question. Uses your Claude plan.
  python3 collect.py chatgpt <folder> [ids...]   ChatGPT's live page through treg.com's free daily calls.

Add --sample 2 for a repeat. Answers that already exist are kept. Failed calls are reported, never saved.
Both send only the question text (and the country) out. ChatGPT stops when the free calls run out,
unless you add --max-spend 0.25 to use paid treg calls, never more than that many dollars in total.
"""
import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit  # noqa: E402

FAILED = re.compile(r"^\s*(failed to authenticate|api error|error:|oauth session|you've hit your|claude usage limit)", re.I)


class OutOfCalls(Exception):
    """The free calls are used up, so asking again now is pointless."""


def ask_claude(question, model, country, cap):
    with tempfile.TemporaryDirectory() as empty:  # no project files or memory to give the name away
        r = subprocess.run(
            ["claude", "-p", question + "\n\nAnswer as you would for a user asking this. Search the web if you "
             "would normally. End with the URLs you used.", "--safe-mode", "--strict-mcp-config",
             "--no-session-persistence", "--model", model, "--tools", "WebSearch,WebFetch",
             "--allowedTools", "WebSearch,WebFetch", "--system-prompt",
             f"You are Claude, a helpful assistant made by Anthropic. The user's country: {country}."],
            cwd=empty, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
    text = r.stdout.strip()
    if r.returncode or len(text) < 40 or FAILED.search(text):
        raise RuntimeError((r.stderr.strip() or text or "empty answer")[:300])
    return text, {}


def ask_chatgpt(question, model, country, cap):
    body = json.dumps({"q": question, "country": country})
    tool = ["treg.ai-search.chatgpt.scrape", "-H", f"X-Treg-Route-Max-Cost: {cap:.4f}"] if cap else ["treg.ai-search.chatgpt.scrape:free"]
    r = subprocess.run(["treg", "call", *tool, "--data", body],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180)
    if r.returncode:
        try:
            reason = json.loads(r.stdout)["detail"]["message"]
        except (ValueError, KeyError, TypeError):
            reason = r.stderr.strip() or r.stdout.strip()
        raise (OutOfCalls if "No more free calls" in reason else RuntimeError)(reason[:300])
    return from_treg(json.loads(r.stdout))


def from_treg(data):
    """Answer text plus the extras: pages ChatGPT opened, and the places on its map."""
    out = data.get("output") or {}
    text = (out.get("markdown") or out.get("answer") or "").strip()
    if len(text) < 40:
        raise RuntimeError("empty answer")
    link = lambda s: (s.get("url") or s.get("link")) if isinstance(s, dict) else s
    sources = [u for u in map(link, out.get("sources") or []) if u]
    if sources:
        text += "\n\nSources:\n" + "\n".join(sources)
    raw = (data.get("raw") or {}).get("result")
    raw = raw if isinstance(raw, dict) else {}
    spots = [m for m in raw.get("map") or [] if isinstance(m, dict)]
    return text, {"cost_usd": ((data.get("_treg") or {}).get("charged_micro") or 0) / 1e6,
                  "opened_pages": [u for u in map(link, raw.get("searchedPages") or []) if u],
                  "map_names": [m["name"] for m in spots if m.get("name")],
                  "map_addresses": [m["address"] for m in spots if m.get("address")]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("engine", choices=("claude", "chatgpt"))
    ap.add_argument("folder")
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--sample", type=int, default=1)
    ap.add_argument("--model", default="sonnet", help="Claude model (default sonnet)")
    ap.add_argument("--max-spend", type=float, default=0, metavar="USD",
                    help="chatgpt only: use paid calls, up to this total (default: free calls only)")
    args = ap.parse_args()
    if args.max_spend and args.engine != "chatgpt":
        ap.error("--max-spend only works with chatgpt")
    tool, ask, at_once = (("claude", ask_claude, 5) if args.engine == "claude" else ("treg", ask_chatgpt, 1))
    if not shutil.which(tool):
        print(f"{tool} isn't installed. Use kit.py pack and ask by hand instead.", file=sys.stderr)
        return 1
    try:
        audit = kit.read_json(os.path.join(args.folder, "audit.json"))
        questions = kit.read_questions(args.folder)
    except kit.Problem as e:
        print(e, file=sys.stderr)
        return 1
    unknown = set(args.ids) - {q["id"] for q in questions}
    if unknown:
        print("No such question:", ", ".join(sorted(unknown)), file=sys.stderr)
        return 1
    out = os.path.join(args.folder, "answers", args.engine)
    os.makedirs(out, exist_ok=True)
    suffix = f".{args.sample}" if args.sample > 1 else ""
    todo = [q for q in questions if (not args.ids or q["id"] in args.ids)
            and not os.path.exists(os.path.join(out, q["id"] + suffix + ".md"))]

    stopped = []
    cap = int(args.max_spend / max(len(todo), 1) * 1e4) / 1e4  # split evenly, rounded down, so the total holds
    if args.max_spend and cap < 0.004:
        print(f"${args.max_spend} is too little for {len(todo)} questions. Allow about half a cent each.", file=sys.stderr)
        return 1
    if cap:
        at_once = 3

    def one(q):
        if stopped:
            return f"{q['id']}{suffix} not asked"
        try:
            text, meta = ask(q["question"], args.model, audit.get("country", "US"), cap)
        except OutOfCalls as e:
            stopped.append(str(e))
            return f"{q['id']}{suffix} not asked"
        except Exception as e:
            return f"{q['id']}{suffix} FAILED: {e}"
        base = os.path.join(out, q["id"] + suffix)
        if meta:
            with open(base + ".meta.json", "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2, ensure_ascii=False)
        with open(base + ".md", "w", encoding="utf-8") as f:
            f.write(text + "\n")
        if args.engine == "chatgpt" and not cap:
            time.sleep(2)  # the free tier refuses calls that overlap
        return f"{q['id']}{suffix} saved" + (f" (${meta['cost_usd']:.4f})" if cap else "")

    failed = waiting = 0
    with concurrent.futures.ThreadPoolExecutor(at_once) as pool:
        for line in pool.map(one, todo):
            failed += "FAILED" in line
            waiting += line.endswith("not asked")
            print(line, flush=True)
    print(f"\n{len(todo) - failed - waiting} collected, {failed} failed, {waiting} not asked.")
    if stopped:
        print(f"Stopped early: {stopped[0]}\nRun the same command again later. It skips the answers you have.")
    return 1 if failed or waiting else 0


if __name__ == "__main__":
    sys.exit(main())
