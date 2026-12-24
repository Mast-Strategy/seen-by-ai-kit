# Collecting answers

Save each answer as `answers/<engine>/<id>.md`. Repeats are `<id>.2.md` and `<id>.3.md`.

| Assistant | How |
|---|---|
| Claude | `collect.py claude`. Each question runs from an empty folder with no memory or settings. Call it "Claude (agent with web search)" in the report. It's close to the Claude app, not the same. |
| ChatGPT | By hand in a temporary chat. Or `collect.py chatgpt`, if the user has treg set up: free daily calls, or paid ones with `--max-spend` after the user agrees to an amount. |
| Gemini, Perplexity, Google AI Mode, Copilot | By hand. Run `kit.py pack` and paste. |

## Good samples

- **Ask by hand in a private or temporary chat,** so history and memory don't change the answer.
- **Copy the links too.** Use the assistant's own copy button.
- **Collect repeats for the choose questions that matter most:** three samples of each. Add `--sample 2` and `--sample 3`.
- **Use at least two assistants.** With one, say so next to every number.

## Known limits

- The ChatGPT collector takes a country, not a city. In our first test, questions with no city came back about St. Louis, Chicago, Minnesota and Long Island.
- The free ChatGPT calls have a daily limit, about 30 when we tested, which covers one audit. When they run out, the collector stops and says when they reset.
- The ChatGPT collector sends the question text to treg. Don't put private details in a question.
- Pages ChatGPT opened without citing are saved in `<id>.meta.json` when the source provides them. They're useful for seeing what it reads. By hand, you'll only have the citations.
- A failed call isn't an answer. The collector reports it and saves nothing, so run the command again.
