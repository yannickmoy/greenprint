# Editing the text

`greenprint/explanations.json` is the source of truth for the plain-language text. Commit it. Every field is yours to edit:

| Field | Where it appears |
|---|---|
| `nodes.<label>.t` | short plain title — map boxes, card headings |
| `nodes.<label>.lay` | "in plain words" |
| `nodes.<label>.why` | "why it's here" |
| `nodes.<label>.idea` | "how the proof goes" (`null` hides it) |
| `chapters[]` | title, intro, and the order of results; move labels between chapters freely |
| `story` | `intro` and `steps`, as `[heading, text]` pairs; a blank line in the text starts a new paragraph |
| `story.figures` | one SVG per step, or `null` |
| `glossary.<key>` | `name` and definition `d` |

In the text: `$...$` is maths, `{{key|words}}` links words to a glossary entry, and `<em>` and `<b>` are allowed.

**Your edits are protected.** Every machine-written field stores a fingerprint of its text. If the text no longer matches, greenprint treats it as written by a person and keeps it, even with `--force`. You can also set `"by": "human"` on a record to protect it outright.

## Illustrations

After the story is written, greenprint asks for one small SVG per step, so one extra call for each. Turn it off with `figures = false` or `--no-figures`. The model is asked for a concrete picture, a small worked example or the mechanism at work, and to label a simplified example as one.

To draw or replace one yourself in `story.figures`:

- use `viewBox="0 0 320 180"`;
- give colours as palette names — `ink`, `mute`, `teal`, `acc` (the one accent), `soft`, `card`, `bg`, `none` — so the figure follows the page's light and dark themes;
- write maths in labels as Unicode (ζ, x², √5). KaTeX doesn't render inside SVG.

A figure you edit is never redrawn, and it keeps its story step from being rewritten too.

Every figure passes a strict sanitizer before it reaches the page: only plain drawing elements and attributes survive, and scripts, event handlers, links, images, styles and outside references are removed. A malformed or malicious figure can't run anything — at worst it shows without its offending parts, or not at all.

The flt-regular example ships eight hand-drawn figures.
