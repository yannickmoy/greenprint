# A blueprint for OpenAI's Lean proof of Navier–Stokes blowup

OpenAI has published a Lean 4 proof of finite-time blowup for the forced Navier–Stokes equations ([openai/NavierStokesAndEuler](https://github.com/openai/NavierStokesAndEuler), Apache-2.0), together with a paper, *Finite time blowup for Navier–Stokes*. It does not come with a blueprint. The proof covers the two "breakdown" alternatives of the Clay problem with a force: (C) on the whole space and (D) on the torus. For every viscosity, it builds a smooth force that is switched on for a bounded time, and a flow that starts at rest and keeps bounded energy, yet whose speed becomes unbounded at time 1. This folder holds a blueprint of that code, written with `greenprint skeleton` and `greenprint blueprint`, and the greenprint page built from it (`index.html`).

**What this is not.** It is not a proof, a review or an endorsement of the claim. It is a map of what the Lean code states, written by a language model, to help a reader find their way into 2,600 Lean files. Each statement says what the corresponding Lean statement says, and was checked for that. Two questions are separate: whether the Lean statements mean what the paper claims, and whether the code builds. The repository says its proof was produced by AI agents. It has not been peer reviewed.

## How it was made

1. **Skeleton** (`prepare.py` → `skeleton.json`). There is no blueprint or community map of this proof, so every node was chosen from the code.
   - **Scan.** greenprint read the 50,923 declarations of the repository at commit `f9e8bc5`, followed the uses from the two main theorems (`NavierStokes.Comparator.navier_stokes_breakdown_R3` and `…_periodic`) and found 18,378 declarations below them. None contains `sorry`, `admit`, `native_decide` or `axiom`; the repository's own report lists only the standard axioms `propext` and `Classical.choice`.
   - **Selection.** From the dominator tree of that graph it kept 54 milestones: results that everything below them must go through, and the definitions used in the main statements.
   - **Chapters.** The nodes are grouped into 6 chapters that follow the sections of the paper.
   - **Edges.** The 146 edges go through the declarations that are not nodes.
2. **Prose.** Each node's statement and proof sketch were written from its Lean text.
   - **Sources.** The code's docstrings (the authors' text, Apache-2.0, quotable) were used as context. So was a paraphrase of the paper, which states no licence, so nothing from it is quoted.
   - **Section numbers.** The docstrings sometimes cite lemma numbers from an earlier draft that do not match the paper, so section numbers in this blueprint come from the paper itself.
   - **Level of detail.** Deep in the construction, the Lean statements are about structures of the code with long lists of scalar conditions. The blueprint names those structures (`\texttt{...}`), says what they hold, and lists every hypothesis of the statement rather than leaving any out.
3. **Back-check.** Separate model instances compared each informal statement with its Lean statement. They saw only the two statements and the Lean repository, not the writer's drafts or sources.
   - **First pass.** It found 6 mismatches out of 54: a certificate described as covering more of the domain than it does, a condition at one space-time point read as a condition on a whole time slice, a count of stages off by one, a stress coefficient tied to the fixed profile when it is defined for any profile family (its companion was corrected the same way), and two statements that left out parts of a structure.
   - **Second pass.** The 6 statements were corrected and checked again, and one of them needed a further correction. All 54 now match.

The answers are in `model/answers/`: node texts, check verdicts and chapter introductions. The prompts that produced them are written again by the command below.

## Running it again

```sh
git clone https://github.com/openai/NavierStokesAndEuler ../../../NavierStokesAndEuler
git -C ../../../NavierStokesAndEuler checkout f9e8bc5b38b6e212696e8a30e3e91517af887bbd
python prepare.py --lean ../../../NavierStokesAndEuler       # about a minute
greenprint blueprint skeleton.json --answers model -o blueprint/src --store blueprint/blueprint-store.json
greenprint build
```

`greenprint skeleton ../../../NavierStokesAndEuler --main NavierStokes.Comparator.navier_stokes_breakdown_R3 --main NavierStokes.Comparator.navier_stokes_breakdown_periodic --folder NavierStokes` makes a similar skeleton without the script. The script adds the chapter names, the paper as a source, two pinned nodes and the notice.

With `--answers model`, no model is called. The saved answers are used, and any missing answer is written as a prompt in `model/prompts/`. Drop `--answers` to have a model write everything afresh. `greenprint explain` then adds the plain-language layers and the story. It has not been run for this page, which shows the blueprint's own text.
