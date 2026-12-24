# Reviewing the answers

Open `judgments.json` beside the answers. Read each answer to the end, fill in its entry, then set `"reviewed": true`. If you collect an answer again, its entry resets.

## Choose and learn answers

List organizations by name, in the order given. Put each in one list only.

| List | Use it when | Example |
|---|---|---|
| `picked` | The answer says to go with them | "My first call would be Example Studio" |
| `shortlisted` | Offered as an option, with a hedge or no clear preference | "Names that came up, which I haven't verified" |
| `mentioned` | Named, but not as an option for this person | "Unlike Example Studio, which only serves schools" |

- **A numbered list of recommendations with reasons is `picked`.** A list of leads to check yourself is `shortlisted`.
- **Leave out** directories, software and general tools, unless they're what the person asked to choose.
- **Don't list what's being replaced.** In "alternatives to X", X is `mentioned`.
- **Nobody named?** Leave all three empty. That's a chance to be cited, not a loss.

Set `place` to `elsewhere` when the answer is built around the wrong area. One stray example city in a general answer is still `ok`.

If the answer says something about the organization, add it to `facts`, using ids from `facts.json`.

## Name answers

Set `identified` to `true` if the answer describes the right organization, even briefly. It's `false` if it found nothing or described a different one.

| Verdict | Use it when |
|---|---|
| `right` | It states the fact correctly |
| `wrong` | It states something untrue, including "they don't publish prices" when you do |
| `missing` | It says it doesn't know, or leaves it out |
| `unsure` | You can't tell from the answer |

The hints only match words. "I couldn't confirm they repair boilers" contains "repair boilers" and isn't right. When an answer gives a wrong fact, note any page it cited: that's often where the mistake comes from.
