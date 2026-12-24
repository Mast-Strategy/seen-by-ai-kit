# Writing the fix list

The report explains. The fix list gets done. Write `fixes.json` after the report, then run:

```bash
python3 <kit>/scripts/fixes.py write search-audit
```

It writes the same fixes two ways:

- **`fixes.md`** has one brief per fix, to do yourself, send to someone, or paste to an AI agent.
- **`fixes.csv`** has one row per fix, to import into Trello, Asana, Airtable or a spreadsheet.

## What goes in fixes.json

A list, most important first.

```json
[
  {
    "id": "hours",
    "title": "Make the pantry hours match on every page",
    "change": "Put the same hours on the Get Help and Contact pages, as plain text near the top.",
    "why": "Get Help says Tuesday and Thursday. Contact says weekdays. ChatGPT told someone to come on Monday.",
    "answers": ["chatgpt/n02"],
    "audience": ["People who need food"],
    "who": "writer",
    "pages": ["https://example.org/get-help", "https://example.org/contact"],
    "confirm": [{"ask": "What are the current pantry hours?", "answer": ""}],
    "draft": "",
    "done_when": "Both pages show the same hours, and staff have confirmed them.",
    "check_again": ["n02"]
  }
]
```

| Key | What goes in it |
|---|---|
| `id`, `title` | A short name for each. Start the title with a verb |
| `change` | Exactly what to do |
| `why` | What you found, in a sentence or two |
| `answers` | The answers that showed the problem, such as `chatgpt/n02`. Leave it empty for a website-only problem |
| `audience` | Who it helps, in plain words |
| `who` | `writer`, `developer`, `listings` or `leader` |
| `pages` | Full links to the pages or listings to change |
| `confirm` | Facts a person must supply. Leave `answer` empty until they do |
| `draft` | Suggested wording, if you have the facts to write it |
| `done_when` | How anyone can tell it's finished |
| `check_again` | Question ids to ask next time |
| `done` | The date it was finished. Add it later |

`id`, `title`, `change`, `why`, `who` and `done_when` are required.

## Rules

- **Never fill a gap with a guess.** If the site conflicts with itself or leaves something out, put the question in `confirm`. The fix stays "Needs an answer first" until someone answers.
- **Only block on what's needed.** If the work can start without an answer, leave the question out of `confirm` and mention it in `change`.
- **Make every question clear by itself.** They're collected into one list. "How does someone apply to the summer program?", not "How do they apply?"
- **One person, one fix.** If a writer and a developer both have work, make two fixes.
- **Each brief must make sense alone.** Whoever gets it hasn't read the report.
- **Leave out opinions about other organizations.** These get forwarded.
- **If the fix is about a fact, add it to `facts.json`** when it isn't there. Otherwise the next audit can't score it.
- **Aim for 5 to 12 fixes.** Skip anything that wouldn't change what people find.

When someone answers a `confirm` question, fill in `answer` and run it again. If the answer changes a fact, update `facts.json` too.

## Next time

Add a `done` date to each finished fix in the old audit. After the new audit is scored, run:

```bash
python3 <kit>/scripts/fixes.py compare old-audit new-audit
```

It writes `compare.md` in the new folder: what each fix's questions got before and after. It's a sign that a fix helped, not proof.
