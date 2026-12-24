"""Run: python3 tests/test_kit.py   (no internet, no accounts, nothing real is asked)"""
import contextlib
import csv
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import collect  # noqa: E402
import fixes  # noqa: E402
import kit  # noqa: E402
import site_check  # noqa: E402

AUDIT = kit.read_json(os.path.join(ROOT, "examples/business/audit.json"))
FILLER = " This sentence only makes the sample answer long enough to look real to the length check."


class Folder(unittest.TestCase):
    example = "business"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "audit")
        shutil.copytree(os.path.join(ROOT, "examples", self.example), self.dir)

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def save(self, name, text):
        with open(self.path(name), "w") as f:
            f.write(text)

    def answer(self, name, text, engine="claude", meta=None):
        os.makedirs(self.path("answers", engine), exist_ok=True)
        with open(self.path("answers", engine, name + ".md"), "w") as f:
            f.write(text + FILLER)
        if meta:
            with open(self.path("answers", engine, name + ".meta.json"), "w") as f:
                json.dump(meta, f)

    def run_quiet(self, fn):
        with contextlib.redirect_stdout(io.StringIO()):
            fn(self.dir)

    def judge(self, **entries):
        self.run_quiet(kit.prep)
        j = kit.read_json(self.path("judgments.json"))
        for key, values in entries.items():
            j["claude/" + key.replace("__", ".")].update(values, reviewed=True)
        self.save("judgments.json", json.dumps(j))
        return j

    def results(self):
        self.run_quiet(kit.score)
        return kit.read_json(self.path("results.json"))

    def edit_questions(self, old, new):
        text = kit.read_text(self.path("questions.csv"))
        self.assertIn(old, text)
        self.save("questions.csv", text.replace(old, new))


class Check(Folder):
    def test_examples_are_clean(self):
        for name in ("business", "nonprofit"):
            self.assertEqual(kit.check(os.path.join(ROOT, "examples", name)), ([], []))

    def test_catches_question_that_gives_the_name_away(self):
        self.edit_questions("affordable plumber Pueblo West", "is example plumbing affordable in Pueblo West")
        self.assertTrue(any("c03" in e and "gives the answer away" in e for e in kit.check(self.dir)[0]))

    def test_catches_local_question_with_no_place(self):
        self.edit_questions("affordable plumber Pueblo West", "affordable plumber")
        self.assertTrue(any("c03" in e and "names no place" in e for e in kit.check(self.dir)[0]))

    def test_catches_duplicate_id_and_bad_kind(self):
        self.edit_questions("c02,choose", "c01,best")
        errors = " ".join(kit.check(self.dir)[0])
        self.assertIn("used 2 times", errors)
        self.assertIn('kind "best"', errors)


class NonprofitCheck(Folder):
    example = "nonprofit"

    def test_warns_when_nobody_asks_for_help(self):
        self.edit_questions("help-seeker", "donor")
        self.assertTrue(any("help-seeker" in w for w in kit.check(self.dir)[1]))

    def test_every_audience_gets_enough_questions(self):
        self.assertEqual(kit.check(self.dir), ([], []))
        rows = kit.read_text(self.path("questions.csv")).splitlines()
        self.save("questions.csv", "\n".join(r for r in rows if not r.startswith(("l06", "l07"))) + "\n")
        self.assertTrue(any("Only 1 choose or learn questions for reader" in w for w in kit.check(self.dir)[1]))

    def test_results_are_split_by_audience(self):
        for i in ("c01", "c04", "l07", "n02"):
            self.answer(i, "An answer.")
        self.judge(c01={"picked": ["Other Pantry"]}, c04={"picked": ["Example Community Pantry"]}, l07={},
                   n02={"identified": True, "facts": {"hours": "wrong"}})
        res = self.results()
        who = res["by_audience"]
        self.assertEqual(who["help-seeker"]["named"], {"count": 0, "of": 1})
        self.assertEqual(who["help-seeker"]["facts_right"], {"count": 0, "of": 1})
        self.assertEqual(who["donor"]["picked"], {"count": 1, "of": 1})
        self.assertEqual(who["reader"]["named"]["of"], 0)
        self.assertEqual([(m["audience"], m["engines"]) for m in res["missed"]], [("help-seeker", ["claude"])])


class Hints(unittest.TestCase):
    price = {"accept": ["$2,900"], "wrong": ["does not appear to publish"]}

    def test_fact_hints(self):
        for text, want in (
                ("The audit is $2,900.", "looks right"),
                ("The audit is $2,9001.", "not found"),
                ("They charge fairly.", "not found"),
                ("I couldn't confirm the $2,900 price.", "read it"),
                ("I couldn’t confirm the $2,900 price.", "read it"),
                ("It does not appear to publish prices.", "looks wrong"),
                ("It does not appear to publish prices. Others charge $2,900.", "read it")):
            self.assertTrue(kit.fact_hint(text, self.price).startswith(want), text)

    def test_abbreviations_do_not_split_an_address(self):
        self.assertEqual(kit.fact_hint("It's at 5 W. Las Vegas St. in town. I can't confirm hours.", {"accept": ["5 W. Las Vegas"]}), "looks right")
        self.assertEqual(len(kit.SENTENCE.split("Go to 5 W. Main St. today. Then call.")), 2)

    def test_street_names_are_not_places(self):
        self.assertEqual(kit.other_places("3150 N. Nevada Ave. and 5 W. Las Vegas St.", {}, AUDIT), [])
        self.assertIn("Nevada", kit.other_places("A shelter in Nevada.", {}, AUDIT))

    def test_fact_can_be_a_link(self):
        self.assertEqual(kit.fact_hint("Give at https://example.org/give today.", {"accept": ["example.org/give"]}), "looks right")

    def test_lookalike_is_not_you(self):
        self.assertFalse(kit.names_org("Example Plumbing Supply sells pipe.", AUDIT))
        self.assertTrue(kit.names_org("Example Plumbing Supply sells pipe, and Example Plumbing fits it.", AUDIT))

    def test_link_alone_does_not_name_you(self):
        self.assertFalse(kit.names_org("See https://x.com/Example%20Plumbing or ![Example Plumbing](https://x.com/a.png)", AUDIT))

    def test_places(self):
        self.assertEqual(kit.other_places("Try these in Pueblo, CO and Pueblo West, Colorado.", {}, AUDIT), [])
        self.assertIn("St. Louis", kit.other_places("Agencies in the St. Louis area.", {}, AUDIT))
        self.assertIn("Dodgeville, WI", kit.other_places("A firm in Dodgeville, WI.", {}, AUDIT))
        self.assertEqual(kit.other_places("Three options.", {"map_addresses": ["1 A St, Chicago, IL 60608", "2 B St, Pueblo, CO 81003", None]}, AUDIT), ["Chicago, IL"])

    def test_citations_skip_images_and_tracking(self):
        text = "![x](https://images.example.net/a.png) [a](https://www.clutch.co/p?utm_source=chatgpt.com)."
        self.assertEqual(kit.cited(text), ["https://www.clutch.co/p"])

    def test_own_site_is_not_a_similar_domain(self):
        self.assertTrue(kit.owned("https://www.example.com/a", "example.com"))
        self.assertTrue(kit.owned("https://blog.example.com", "example.com"))
        self.assertFalse(kit.owned("https://notexample.com", "example.com"))


class Score(Folder):
    def test_counts(self):
        self.answer("c01", "Call Example Plumbing first.")
        self.answer("c02", "I found Rival Pipes and Example Plumbing, not checked.")
        self.answer("c03", "Rival Pipes is best.")
        self.answer("c04", "Try these St. Louis firms: Arch Plumbing.")
        self.answer("l01", "Check the valve. https://example.com/water-heaters")
        self.answer("l02", "About $2,000. https://other.com")
        self.answer("n01", "Yes, it serves Pueblo West.")
        self.answer("n02", "It does not publish prices.")
        self.judge(c01={"picked": ["Example Plumbing LLC"]}, c02={"shortlisted": ["Rival Pipes", "Example Plumbing"]},
                   c03={"picked": ["Rival Pipes"]}, c04={"picked": ["Arch Plumbing"], "place": "elsewhere"}, l01={}, l02={},
                   n01={"identified": True, "facts": {"area": "right"}},
                   n02={"identified": True, "facts": {"water-heater-price": "wrong"}})
        res = self.results()
        t = res["engines"]["claude"]
        self.assertEqual(t["unbranded_answers"], 6)
        self.assertEqual(t["set_aside_wrong_place"], 1)
        self.assertEqual(t["named"], {"count": 2, "of": 3})
        self.assertEqual(t["picked"], {"count": 1, "of": 3})
        self.assertEqual(t["shortlisted"], {"count": 1, "of": 3})
        self.assertEqual(t["cited_where_nobody_named"], {"count": 1, "of": 2})
        self.assertEqual(t["facts_right"], {"count": 1, "of": 2})
        self.assertEqual(t["critical_wrong"], ["water-heater-price"])
        self.assertEqual(res["who_was_named"], [["Rival Pipes", 2]])
        self.assertEqual(t["stages"]["Named"], "started (few answers)")
        board = kit.read_text(self.path("scoreboard.md"))
        self.assertIn("Fix first", board)
        self.assertIn("From $1,800, installed", board)

    def test_unreviewed_and_missing_are_not_losses(self):
        self.answer("c01", "Rival Pipes is best.")
        self.answer("c02", "Rival Pipes again.")
        self.judge(c01={"picked": ["Rival Pipes"]})
        res = self.results()
        self.assertEqual(res["engines"]["claude"]["named"]["of"], 1)
        self.assertEqual(res["waiting_for_review"], ["claude/c02"])
        self.assertIn("claude/c03", res["not_collected"])

    def test_changed_answer_needs_a_new_review(self):
        self.answer("c01", "Rival Pipes is best.")
        self.answer("c02", "Nobody.")
        self.judge(c01={"picked": ["Rival Pipes"]}, c02={})
        self.answer("c01", "Something new.")
        self.assertEqual(self.results()["waiting_for_review"], ["claude/c01"])
        self.run_quiet(kit.prep)
        j = kit.read_json(self.path("judgments.json"))
        self.assertFalse(j["claude/c01"]["reviewed"])
        self.assertTrue(j["claude/c02"]["reviewed"])

    def test_prep_keeps_the_review_and_refreshes_hints(self):
        self.answer("n01", "Yes, it serves Pueblo West.")
        self.judge(n01={"identified": True, "facts": {"area": "right"}})
        self.save("facts.json", kit.read_text(self.path("facts.json")).replace('"accept": ["Pueblo West"]', '"accept": ["Nowhere"]'))
        self.run_quiet(kit.prep)
        entry = kit.read_json(self.path("judgments.json"))["claude/n01"]
        self.assertEqual((entry["reviewed"], entry["facts"]["area"]), (True, "right"))
        self.assertEqual(entry["hints"]["facts"]["area"], "not found")

    def test_prep_wont_drop_reviews_when_an_answer_goes_missing(self):
        self.answer("c01", "Rival Pipes is best.")
        self.answer("c02", "Nobody.")
        self.judge(c01={"picked": ["Rival Pipes"]})
        os.remove(self.path("answers", "claude", "c01.md"))
        with self.assertRaises(kit.Problem):
            self.run_quiet(kit.prep)
        self.assertIn("claude/c01", kit.read_text(self.path("judgments.json")))

    def test_repeats_do_not_change_the_rates(self):
        self.answer("c01", "Rival Pipes.")
        self.answer("c01.2", "Example Plumbing.")
        self.answer("c01.3", "Example Plumbing and Rival Pipes.")
        self.judge(c01={"picked": ["Rival Pipes"]}, c01__2={"picked": ["Example Plumbing"]},
                   c01__3={"picked": ["Example Plumbing", "Rival Pipes"]})
        res = self.results()
        self.assertEqual(res["engines"]["claude"]["named"], {"count": 0, "of": 1})
        self.assertEqual((res["repeats"][0]["samples"], res["repeats"][0]["named"]), (3, 2))

    def test_bad_judgment_is_explained(self):
        self.answer("n01", "Yes.")
        self.judge(n01={"identified": True, "facts": {"area": "correct"}})
        with self.assertRaisesRegex(kit.Problem, "claude/n01"):
            self.results()

    def test_stage_needs_enough_answers(self):
        self.assertEqual(kit.stage_status({"count": 4, "of": 4}, 0.8), "started (few answers)")
        self.assertEqual(kit.stage_status({"count": 5, "of": 5}, 0.8), "solid")
        self.assertEqual(kit.stage_status({"count": 0, "of": 9}, 0.2), "not yet")
        self.assertEqual(kit.stage_status({"count": 0, "of": 0}, 0.2), "not tested")

    def test_paste_pack_has_every_question(self):
        self.run_quiet(kit.pack)
        text = kit.read_text(self.path("paste-pack.md"))
        self.assertTrue(all(q["question"] in text for q in kit.read_questions(self.dir)))


class Fixes(Folder):
    def setUp(self):
        super().setUp()
        self.answer("n01", "No, only Denver.")
        self.answer("c01", "Rival Pipes is best.")
        self.fix = {"id": "area", "title": "State the service area", "change": "Add it.", "why": "=Claude said Denver.", "who": "writer",
                    "answers": ["claude/n01"], "pages": ["https://example.com/service-area"], "done_when": "It's on the page.",
                    "confirm": [{"ask": "Which towns?", "answer": ""}], "check_again": ["n01", "c01"]}

    def build(self, *items):
        self.save("fixes.json", json.dumps(items))
        self.run_quiet(fixes.write_fixes)
        with open(self.path("fixes.csv"), encoding="utf-8-sig", newline="") as f:
            return kit.read_text(self.path("fixes.md")), list(csv.DictReader(f))

    def test_open_question_blocks_a_fix(self):
        page, rows = self.build(self.fix)
        self.assertEqual(rows[0]["Status"], "Needs an answer first")
        self.assertIn("- [ ] Which towns? (fix 1)", page)
        self.fix["confirm"][0]["answer"] = "Pueblo and Pueblo West."
        page, rows = self.build(self.fix)
        self.assertEqual(rows[0]["Status"], "Ready")
        self.assertIn("Which towns? Pueblo and Pueblo West.", page)
        self.assertNotIn("Questions to answer first", page)

    def test_spreadsheet_cannot_run_formulas(self):
        self.assertEqual(self.build(self.fix)[1][0]["Why"], "'=Claude said Denver.")

    def test_mistakes_are_explained(self):
        self.fix.update(who="agent", answers=["claude/n99"], check_again=["zz"], done="soon", pages="https://example.com", change="")
        with self.assertRaises(kit.Problem) as e:
            self.build(self.fix, self.fix)
        for part in ("who must be", "claude/n99", "called zz", "must be a date", '"pages" must be a list', 'needs "change"', "twice"):
            self.assertIn(part, str(e.exception))

    def test_compare(self):
        self.judge(n01={"identified": True, "facts": {"area": "wrong"}}, c01={"picked": ["Rival Pipes"]})
        self.results()
        self.save("fixes.json", json.dumps([dict(self.fix, done="2027-01-15"), dict(self.fix, id="b", check_again=[])]))
        old, self.dir = self.dir, os.path.join(self.tmp.name, "later")
        shutil.copytree(old, self.dir)
        self.edit_questions("best plumber in Pueblo CO for a water heater replacement", "top plumber in Pueblo CO")
        self.answer("n01", "Yes, Pueblo West.")
        self.judge(n01={"identified": True, "facts": {"area": "right"}})
        self.results()
        with contextlib.redirect_stdout(io.StringIO()):
            fixes.compare(old, self.dir)
        page = kit.read_text(self.path("compare.md"))
        self.assertIn("Service area: wrong | Service area: right | changed", page)
        self.assertIn("question changed, can't compare", page)
        self.assertIn("Done 2027-01-15.", page)
        self.assertIn("Not marked done", page)


class Collect(Folder):
    def fake(self, name, script):
        bin_dir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        with open(os.path.join(bin_dir, name), "w") as f:
            f.write(f"#!{sys.executable}\nimport json, os, sys\n{script}\n")
        os.chmod(os.path.join(bin_dir, name), 0o755)
        return {**os.environ, "PATH": bin_dir + os.pathsep + os.environ["PATH"]}

    def collect(self, env, *args):
        return subprocess.run([sys.executable, "-B", os.path.join(ROOT, "scripts/collect.py"), *args], env=env, capture_output=True, text=True)

    def test_claude_runs_clean_and_keeps_existing(self):
        env = self.fake("claude", "assert not os.listdir('.')\nprint('Answer to: ' + sys.argv[2] + ' ' + 'x' * 60)")
        r = self.collect(env, "claude", self.dir, "c01", "l01")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("best plumber in Pueblo", kit.read_text(self.path("answers/claude/c01.md")))
        self.assertIn("0 collected", self.collect(env, "claude", self.dir, "c01").stdout)

    def test_expired_login_is_not_saved_as_an_answer(self):
        env = self.fake("claude", "print('Failed to authenticate. OAuth session expired. Please run claude auth login.')")
        r = self.collect(env, "claude", self.dir, "c01")
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.exists(self.path("answers/claude/c01.md")))

    def test_chatgpt_uses_free_tier_and_keeps_extras(self):
        payload = {"output": {"markdown": "Try Rival Pipes. " * 5, "sources": [{"url": "https://a.com"}]},
                   "raw": {"result": {"searchedPages": [{"url": "https://b.com"}], "map": [{"name": "Rival", "address": "1 A St, Pueblo, CO 81003"}]}}}
        env = self.fake("treg", f"assert sys.argv[2].endswith(':free')\nprint(json.dumps({payload!r}))")
        r = self.collect(env, "chatgpt", self.dir, "c01")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("https://a.com", kit.read_text(self.path("answers/chatgpt/c01.md")))
        self.assertEqual(kit.read_json(self.path("answers/chatgpt/c01.meta.json"))["opened_pages"], ["https://b.com"])

    def test_chatgpt_stops_when_free_calls_run_out(self):
        env = self.fake("treg", "open(os.environ['LOG'], 'a').write('x')\n"
                        "print(json.dumps({'detail': {'message': 'No more free calls until 00:00 UTC.'}}))\nsys.exit(1)")
        env["LOG"] = os.path.join(self.tmp.name, "log")
        r = self.collect(env, "chatgpt", self.dir)
        self.assertEqual((r.returncode, kit.read_text(env["LOG"])), (1, "x"))
        self.assertIn("until 00:00 UTC", r.stdout)
        self.assertFalse(os.listdir(self.path("answers/chatgpt")))

    def test_paid_calls_split_the_limit(self):
        payload = {"output": {"markdown": "Try Rival Pipes. " * 5}, "_treg": {"charged_micro": 2000}}
        env = self.fake("treg", "assert sys.argv[2] == 'treg.ai-search.chatgpt.scrape'\n"
                        f"assert 'X-Treg-Route-Max-Cost: 0.0100' in sys.argv\nprint(json.dumps({payload!r}))")
        r = self.collect(env, "chatgpt", self.dir, "c01", "c02", "--max-spend", "0.02")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("$0.0020", r.stdout)
        self.assertEqual(self.collect(env, "chatgpt", self.dir, "--max-spend", "0.02").returncode, 1)

    def test_other_raw_format_still_works(self):
        text, meta = collect.from_treg({"output": {"answer": "x" * 50, "sources": None}, "raw": {"tasks": []}})
        self.assertEqual((len(text), meta["opened_pages"]), (50, []))


class Site(unittest.TestCase):
    def test_crawl_order_puts_help_and_contact_pages_first(self):
        urls = [f"https://x.org/{p}" for p in ("privacy", "careers", "misc", "contact", "get-help", "donate", "services/a")]
        order = [u.removeprefix("https://x.org/") for u in site_check.crawl_order(urls)]
        self.assertEqual(set(order[:4]), {"contact", "get-help", "donate", "services/a"})
        self.assertEqual(set(order[-2:]), {"privacy", "careers"})

    def test_shared_problems_are_said_once(self):
        many = [f"https://x.org/{i} has no canonical tag." for i in range(5)]
        out = site_check.grouped(["No sitemap.", *many, "https://x.org/a returned 404."])
        self.assertEqual(len(out), 3)
        self.assertTrue(out[1].startswith("5 pages: has no canonical tag."))

    def test_robots(self):
        rules = site_check.robots_rules("User-agent: *\nDisallow: /help\n\nUser-agent: GPTBot\nDisallow: /\n")
        found = site_check.check_robots(rules, ["/", "/help"])
        self.assertEqual((found["OAI-SearchBot"], found["GPTBot"]), (["/help"], ["/", "/help"]))
        self.assertFalse(any("GPTBot" in p.split(" from ")[0] for p in site_check.robots_problems("The", found)))

    def test_crawl_finds_real_problems(self):
        pages = {"/ok": (200, '<link rel="canonical" href="/ok">' + "word " * 100),
                 "/hidden": (200, '<meta name="robots" content="noindex"><link rel="canonical" href="/hidden">' + "word " * 100),
                 "/empty": (200, '<link rel="canonical" href="/empty"><script>x</script>')}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                status, body = pages.get(self.path, (404, "gone"))
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        rows, problems, unreachable = site_check.crawl([base + p for p in ("/ok", "/hidden", "/empty", "/missing")], 10)
        self.assertEqual((len(rows), unreachable), (4, []))
        text = "\n".join(problems)
        self.assertNotIn("/ok", text)
        for want in ("/hidden has a noindex", "/empty has only", "/missing returned 404"):
            self.assertIn(want, text)


if __name__ == "__main__":
    unittest.main()
