# Formalisation status

A large formalisation is rarely finished, so the page shows where it stands wherever a reader might look.

- **Header** — "X of N formalised in Lean", and a bar split by status.
- **Map** — each box's border shows whether the statement is in Lean, its fill whether the proof is. A "Show" menu picks out what's left to formalise, or what's done, and works with the chapter focus.
- **Cards** — a status line under the title, and a "Formalisation" section explaining what that status means, listing the unfinished results it relies on directly, and counting how many lie below it in all.
- **Story** — the model is given the counts, the status of the main results, each chapter's progress and the most important unfinished results. The last step says where things stand. It is told never to claim something is checked in Lean unless the blueprint says so.

## The states

| State | leanblueprint | Verso (current) | Verso (schema 11) |
|---|---|---|---|
| In Mathlib | `\mathlibok` | | statement `mathlib` |
| Formalised in Lean | `\leanok` on statement and proof, or on a definition | statement and proof (or implementation) `complete` or `linked` | proof `formalizedWithAncestors` |
| Proof done, waiting on prerequisites | | proof `waiting` — its own checks pass, something it uses isn't finished | proof `formalized` |
| Statement formalised, proof unfinished | `\leanok` on the statement only | statement done, proof `unfinished`, `stub` or `missing` | statement `formalized`, proof `incomplete`, `ready` or `none` |
| Not started | no `\leanok` | statement `missing`, `stub` or `unfinished` | statement `ready` or `blocked` |
| Unknown | | nothing recorded (`unassessed`, `awaiting-review`, `review-out-of-date` are described on the card) | |

`greenprint check` prints the same breakdown.

## Keeping the story true

When the formalisation moves on, running `greenprint explain` again rewrites the story and its illustrations so the last step stays accurate. Explanations of individual results are kept, and a story you edited yourself is never touched.

To rewrite one part deliberately:

```sh
greenprint explain --redo story,figures
```

Parts: `nodes`, `roles`, `glossary`, `chapters`, `story`, `figures`. Repeat the flag for several. As with `--force`, your own edits survive.
