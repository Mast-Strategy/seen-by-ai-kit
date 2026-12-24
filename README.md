# Seen by AI Kit

A free AI search audit for local businesses, service firms, nonprofits and ministries. It shows whether assistants like ChatGPT, Claude, Gemini and Perplexity can find you, get your facts right, and suggest you to the people you serve.

It runs as a [Claude Code](https://claude.com/claude-code) skill. The scoring scripts also work on their own with Python 3.9 or later, with nothing else to install.

## Why another audit tool?

Most tools ask "does AI recommend you?" and give you a score. For a small or young organization that score is usually zero, and a zero doesn't tell you what to do next.

This kit shows where you are on five stages, and which to work on:

| Stage | The question it answers |
|---|---|
| 1. Found by name | When someone asks about you by name, does AI know who you are? |
| 2. Facts right | Does it get your prices, hours, services and people right? |
| 3. Cited | Does it use your site as a source when nobody has named you? |
| 4. Named | When it lists organizations like yours, are you on the list? |
| 5. Picked | Are you one of the ones it actually recommends? |

It also tries to be fair:

- **You only lose a recommendation when someone else gets one.** Ask "why is my water heater leaking?" and the answer may not name any company. That isn't counted against you. The kit checks whether your site was used as a source instead.
- **Answers about the wrong city don't count.** If you're in Colorado and the assistant suggests companies in St. Louis, that answer is left out of your results.
- **Being listed isn't the same as being recommended.** "Call them first" counts as picked. "Here are six options I haven't checked" only counts as named.

## What you get

- **A report** in plain words: what AI gets right, what it gets wrong, and what to do first.
- **A fix list** you can act on. Each fix is its own brief: what to change, why, where, who should do it, and how to tell it's done. Do it yourself, send it to a teammate, or paste it to an AI agent.
- **The same list as a spreadsheet,** to import into Trello, Asana, Airtable or Google Sheets.
- **A before-and-after check.** Run the audit again later and see what each fix's questions got both times.

If a fix needs a fact only you know, such as your real hours, it's marked "Needs an answer first." That way nobody, person or agent, has to guess.

## For Profit or Nonprofit

The method is the same. The questions, facts and sources change. Results are broken out by audience, because a nonprofit can be easy for donors to find and hard for the people it serves.

- [For profit](profiles/business.md): buyers, prices, service area, reviews.
- [Nonprofit](profiles/nonprofit.md): donors, volunteers, people who need help, and people who read what you publish. Accuracy comes first, because a wrong address or eligibility rule can send someone in need to the wrong place.
- [Ministry add-on](profiles/ministry.md): service times, beliefs and accountability.

## Install

You need [Claude Code](https://claude.com/claude-code), Git, and Python 3.9 or later. This downloads the kit into your Claude Code skills folder:

```bash
git clone https://github.com/Mast-Strategy/seen-by-ai-kit.git ~/.claude/skills/seen-by-ai-kit
```

No Git? On GitHub, choose **Code**, then **Download ZIP**. Unzip it, rename the folder to `seen-by-ai-kit`, and move it into `~/.claude/skills/`.

Start a new Claude Code session in the folder where you want the audit saved, and ask: "Run a search audit for example.com."

To get the latest version later:

```bash
git -C ~/.claude/skills/seen-by-ai-kit pull
```

## What it costs

The kit is free. Asking Claude uses your Claude plan. Other assistants can be asked by hand for free. There's an optional ChatGPT collector that uses the free daily calls from [treg.com](https://treg.com), and it stops when they run out unless you set a spending limit.

## What it can't do

- **Promise a recommendation.** Nobody can. It measures, and points at what's worth fixing.
- **Give you a permanent score.** Answers change from run to run. Compare the same questions over time.
- **Do the reading for you without a check.** The scripts leave hints. Someone, you or Claude, reads each answer and decides.
- **Detect wrong places outside the U.S.** That hint only knows U.S. states and larger cities.

You may know this work as SEO, AEO or GEO. We just call it search.

## The free kit and the paid audit

This kit is the do-it-yourself version. [Mast Strategy](https://maststrategy.com) also sells a done-for-you Seen by AI Audit. You don't need it to use anything here, and the kit won't bring it up in your reports.

## Credits and license

MIT. Built on ideas and one script from [OpenAEO](https://github.com/wespreadjam/openaeo) by Jam. See [CREDITS.md](CREDITS.md).
