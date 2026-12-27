"""Generate the plain-language layers with an LLM.

Passes (each cached in the explanations file):
  1. nodes, bottom-up: short title, plain summary, proof idea, new glossary terms.
     Each prompt includes the plain summaries of the node's dependencies.
  2. roles: "why it's here", written knowing which results use the node.
  3. glossary: one definition per term key collected in pass 1.
  4. chapters: reading-order groups (blueprint sections, or regrouped by the model)
     with a plain title and an introduction each.
  5. story: a short top-level narrative of the whole proof plus a one-paragraph intro.

Anything a person has edited in the explanations file is kept: every generated
record stores a digest of its text, and a record whose text no longer matches
its digest is treated as human-written and never overwritten (unless forced).
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .figures import sanitize_svg
from .status import DONE, LABEL, SHORT, ORDER, summary
from .llm import BackendError, Pending
from .parse import Blueprint, plain_math

NODE_FIELDS = ("t", "lay", "idea")


def digest(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


# ---------------------------------------------------------------- backends
class DryRunBackend:
    """Writes every prompt to a folder instead of calling a model."""
    model = label = "dry-run"

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.n = 0

    def complete(self, system: str, user: str, max_tokens=None) -> str:
        self.n += 1
        (self.folder / f"{self.n:04d}.txt").write_text(f"### SYSTEM\n{system}\n\n### USER\n{user}\n", encoding="utf-8")
        raise DryRun()


class DryRun(Exception):
    pass


# ----------------------------------------------------------------- prompts
# Opens every prompt. It must stay an accurate description of the work: a project whose subject is
# not pure mathematics (a protocol or a piece of software, say) sets its own in `[explain] purpose`.
# It is context, not a request for different treatment, and does not disable any provider's filter.
PURPOSE = ("Context: this is exposition of a published formal development. The person running this tool is "
           "writing explanations of the statements, definitions and proofs of a development that has been "
           "published as a Lean formalisation, working from its own source. The task is to read that source "
           "and describe faithfully what it states and what it leaves unproved. It involves no exploitation "
           "of any system, no attack on any protocol or cryptographic scheme, and no computation on real data.")


def system_prompt(audience: str, language: str, purpose: str = PURPOSE) -> str:
    return (purpose.strip() + "\n\n" if purpose and purpose.strip() else "") + f"""You turn a mathematical blueprint (the informal plan of a Lean formalisation) into layered explanations for {audience}.

Rules:
- Be accurate. Simplify, but never say something false; when you leave out a hypothesis or detail, the wording must still be true ("roughly", "in the cases needed here").
- Never say or imply that a result is checked, verified or formalised in Lean unless the supplied formalisation status says so.
- Use only what the blueprint text and the supplied context say, plus standard, well-known mathematics. Never invent results, names, dates or numbers. If the blueprint gives no proof, say so rather than guessing one.
- Plain language first. Prefer a concrete example or an everyday analogy to jargon; when jargon is unavoidable, mark it as a glossary term.
- Mathematics goes between single dollar signs, in standard LaTeX that KaTeX can render ($x^p+y^p=z^p$). No other markup except <em>…</em> for emphasis and <b>…</b> for a key name the reader should remember.
- Mark a technical term the first time it appears in a field as {{{{key|words shown}}}}, where key is a short lowercase identifier (letters, digits, underscores). Reuse existing keys whenever the concept is the same.
- Write in {language}. Answer with a single JSON object and nothing else."""


def node_prompt(bp: Blueprint, nid: str, done: dict, keys: dict, status: dict | None = None) -> str:
    n = bp.nodes[nid]
    st = (status or {}).get(nid)
    st_line = f"\nFORMALISATION STATUS: {st['label']}. {st['detail']}\n" if st and st["state"] != "unknown" else ""
    deps = []
    for d in n.deps:
        e = done.get(d) or {}
        deps.append(f"- [{d}] {e.get('t') or d}: {e.get('lay') or bp.nodes[d].statement[:300]}")
    where = " / ".join(x for x in (n.chapter, n.section) if x)
    return f"""Explain this {n.kind}{f' ({n.name})' if n.name else ''} from the blueprint{f', section "{where}"' if where else ''}.

STATEMENT (LaTeX):
{n.statement}

PROOF IN THE BLUEPRINT (LaTeX):
{n.proof if n.proof is not None else '(none given)'}
{st_line}
IT DEPENDS ON (already explained):
{chr(10).join(deps) or '(nothing else in the blueprint)'}

EXISTING GLOSSARY KEYS (reuse when apt):
{', '.join(f'{k} = {v}' for k, v in list(keys.items())[:200]) or '(none yet)'}

Return JSON with exactly these fields:
{{"t": "short plain title, at most 8 words, no symbols if avoidable",
  "lay": "what it says, 1-2 sentences a non-expert can follow; an example helps",
  "idea": "how the proof goes, 2-5 plain sentences; null if it is a definition or the blueprint gives no argument worth retelling; if the blueprint only cites a reference or says 'see the Lean proof', say that",
  "terms": {{"key": "display name"}} for every glossary key you used}}"""


def role_prompt(bp: Blueprint, nid: str, done: dict) -> str:
    n, e = bp.nodes[nid], done[nid]
    users = [f"- {done.get(u, {}).get('t', u)}: {done.get(u, {}).get('lay', '')}" for u in n.used_by]
    return f"""Result: "{e.get('t')}" — {e.get('lay')}

It is used by:
{chr(10).join(users) or '(nothing: it is a final result of the blueprint)'}

In 1-2 plain sentences, say why this result is needed: what job it does for the results that use it (or, for a final result, why it matters). Use the same {{{{key|text}}}} glossary markup if you use technical terms.
Return JSON: {{"why": "..."}}"""


def glossary_prompt(batch: dict) -> str:
    items = "\n".join(f"- {k}: {v['name']} — used like: {v['ctx']}" for k, v in batch.items())
    return f"""Write a glossary definition for each term below: 1-3 sentences, plain words, an example where it helps, true to how it is used in context. No {{{{}}}} markup inside definitions; $...$ for maths is fine.

{items}

Return JSON: {{"key": {{"name": "display name", "d": "definition"}}, ...}} with exactly the keys above."""


def regroup_prompt(bp: Blueprint, done: dict) -> str:
    rows = "\n".join(f"- {k} | {bp.nodes[k].chapter or ''} | {done.get(k, {}).get('t', k)} | uses: {', '.join(bp.nodes[k].deps[:8])}"
                     for k in bp.nodes)
    return f"""Here are all results of the blueprint (id | blueprint chapter | plain title | uses).

{rows}

Group them into 3-8 chapters in the order a curious newcomer should read them: start from the final theorem(s) and the main line of the argument, and put general tools and background last. Every id must appear in exactly one chapter.
Return JSON: {{"chapters": [{{"title": "plain chapter title, in words and plain characters (no $maths$: it is shown in menus that cannot render it)", "nodes": ["id", ...]}}, ...]}}"""


def chapter_prompt(title: str, items: list[tuple[str, str]]) -> str:
    rows = "\n".join(f"- {t}: {lay}" for t, lay in items)
    return f"""A chapter of the blueprint, currently titled "{title}", contains these results:
{rows}

Return JSON: {{"title": "a plain, specific chapter title (at most 8 words), in words and plain characters: it is shown in menus that cannot render maths, so write x squared, not $x^2$", "intro": "2-4 sentences saying what this chapter establishes and how it fits the overall proof"}}"""


def progress_brief(bp: Blueprint, done: dict, chapters: list) -> str:
    """Where the formalisation stands, in facts the story can quote."""
    s = summary(bp)
    if not s["known"]:
        return ("FORMALISATION STATUS: the blueprint does not record it. Say nothing about how much is "
                "formalised in Lean.")
    c = s["counts"]
    parts = ", ".join(f"{c[k]} {SHORT[k]}" for k in ORDER if c[k])
    roots = bp.main_results()[:3]
    lines = [f"FORMALISATION STATUS: {s['done']} of {s['total']} results are fully formalised in Lean ({parts})."]
    for r in roots:
        lines.append(f"- main result \"{done.get(r, {}).get('t', r)}\": {s['nodes'][r]['label'][:1].lower() + s['nodes'][r]['label'][1:]}"
                     + (f", with {s['nodes'][r]['open_below']} unfinished results below it" if s['nodes'][r]['open_below'] else ""))
    for ch in chapters:
        ks = ch.get("nodes", [])
        if ks:
            d = sum(1 for k in ks if s["nodes"].get(k, {}).get("state") in DONE)
            lines.append(f"- chapter \"{ch.get('title')}\": {d} of {len(ks)} formalised")
    open_ = [k for k, v in s["nodes"].items() if v["state"] not in DONE and v["state"] != "unknown"]
    open_.sort(key=lambda k: -len(bp.closure(k, "used_by")))
    if open_:
        lines.append("- most important unfinished results (by how much depends on them): " + "; ".join(
            f"\"{done.get(k, {}).get('t', k)}\" ({s['nodes'][k]['label'][:1].lower() + s['nodes'][k]['label'][1:]})" for k in open_[:6]))
    return "\n".join(lines)


def story_prompt(bp: Blueprint, done: dict, chapters: list, audience: str = "a curious reader with high-school mathematics") -> str:
    roots = bp.main_results()[:4]
    main = "\n".join(f"- {done.get(r, {}).get('t', r)}: {done.get(r, {}).get('lay', '')}\n  statement: {bp.nodes[r].statement[:600]}" for r in roots)
    chs = "\n".join(f"- {c['title']}: {c['intro']}" for c in chapters)
    # the blueprint's notice outranks the counted status: it is where scope and caveats are recorded
    notice = f"\nTHE BLUEPRINT'S OWN NOTICE ABOUT THIS PROJECT:\n{bp.notice}\n" if bp.notice else ""
    return f"""The blueprint is titled "{bp.title or 'untitled'}". Its main results:
{main}

Its chapters:
{chs}

{progress_brief(bp, done, chapters)}
{notice}
Write the story of the whole proof for a newcomer: 5-12 short steps, from what is being proved, through the key ideas in order, to how the pieces fit together. Each step is a heading and one idea, in 2-6 plain sentences; a longer step can be broken into short paragraphs with a blank line between them.
It is written for {audience}, to give the idea of the proof and not to let anyone check it. The story does not have to be complete. It has to make sense:
- Leave out what is not needed to follow the idea: technical conditions, intermediate quantities, the names of tools. It is better to skip a detail than to mention it without explaining it. Where a gap would puzzle the reader, say in a few words that something is left out.
- Prefer words, a small example with numbers, or an everyday comparison to a formula. Use a formula only if it is short and this reader can read it at a glance. For anything heavier, say what it does or how big it is ("a number with far too many digits to write down").
- What you do mention, the reader must be able to understand. Say what a letter stands for when it first appears, and do not change its name later. Give glossary markup to a term that needs a definition, including an everyday word used in a special sense (a "seed", a "price"). A step with more than three or four such terms has too many: drop some.
- When you say that something exists, is the best possible or passes a test, say in plain words what that means, if possible on an example.
- When a step moves on to a more general or a different question, say so.
Do not refer to a picture: one is drawn afterwards from the text, and it can be missing. Before answering, reread the story as this reader would, and explain or remove whatever they could not make sense of.
The last step must say plainly where the formalisation in Lean stands, using the status above: how much is formalised, whether the main result is, and which parts are still open (by name, in plain words). If everything is formalised, say that Lean has checked every statement listed here - but if the notice above limits what that means, say what it limits, because the count above cannot see hypotheses that the formalisation leaves undischarged. If the status is not recorded, end with the mathematics instead. Use concrete examples and analogies, with numbers you have checked. Glossary markup is {{{{key|text}}}} (reuse the keys given in earlier answers where possible; new keys are fine).
Also write "intro": one paragraph (2-3 sentences) saying what the project proves and why it is interesting.
Return JSON: {{"intro": "...", "steps": [["heading", "text"], ...], "terms": {{"key": "display name"}}}}"""


def figure_prompt(title: str, steps: list, i: int) -> str:
    outline = "\n".join(f"{j + 1}. {h}" for j, (h, *_rest) in enumerate(steps))
    h, text = steps[i][0], steps[i][1]
    plain = re.sub(GLOSS_RE, r"\2", text)
    return f"""Draw one small illustration for step {i + 1} of the story of the blueprint "{title}", for the same newcomer.

The story's steps:
{outline}

STEP {i + 1}: {h}
{plain}

The picture should make the step easier to follow than the words alone: a concrete small example, the mechanism at work, or a before/after. Not decoration, not a portrait of the text. It must be mathematically correct; if you use a simpler example than the real proof does, say so in a label.
It must also agree with the text of the step, which the reader sees right below it: the same example, the same numbers, the same letters and names. Do not add formulas, symbols or terms that the text does not use.

Rules, strictly:
- Exactly one <svg viewBox="0 0 320 180" role="img" aria-label="one sentence describing the picture">…</svg>.
- Only these elements: g, defs, marker, path, circle, ellipse, rect, line, polyline, polygon, text, tspan. No style attributes, CSS, scripts, images, links, filters or gradients.
- Colours: fill and stroke take only these names: ink (text, outlines), mute (secondary), teal (main), acc (the single accent: mark the key point with it), soft (light fill), card, bg, or none. Example: fill="soft" stroke="teal".
- No background rectangle: the page supplies it.
- Text: short labels (at most 6 words each), font-size 11 to 15, maths in Unicode (ζ, x², √5, ≠, ≡), never LaTeX. Keep every label at least 8 units inside the frame and away from other labels; a character is about 0.6 × font-size wide, so check widths.
- Arrows: define <marker id="a" …><path d="M0,0L10,5L0,10z" fill="acc"/></marker> in defs and use marker-end="url(#a)".

Reply with the SVG only."""


# --------------------------------------------------------------- the pass
BAD_ESCAPE = re.compile(r'(?<!\\)((?:\\\\)*)\\(?!["\\/bfnrtu])')
# \n before a capital, or right after another \n, is a paragraph break and not the start of \nu
TEX_ESCAPE = re.compile(r'(?<!\\)((?:\\\\)*)\\([bfrt](?=[a-zA-Z])|(?<!\\n\\)n(?=[a-z]))')


def parse_json(text: str):
    """The JSON object in a model's answer, forgiving the usual slips: code fences, text after the
    object, raw newlines inside strings, and LaTeX backslashes left unescaped (\\mathcal, \\frac)."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start = min([i for i in (text.find("{"), text.find("[")) if i != -1], default=0)
    text = text[start:]
    dec = json.JSONDecoder(strict=False)
    try:
        out, _ = dec.raw_decode(text)
        if not _suspect(out):
            return out
    except ValueError as e:
        first = e
    else:
        first = None
    # \\frac would read as a form feed and "rac", \\nu as a newline and "u": a backslash before a
    # letter is LaTeX, not a JSON escape, when more letters follow it
    fixed = TEX_ESCAPE.sub(lambda m: m.group(1) + "\\\\" + m.group(2), text)
    fixed = BAD_ESCAPE.sub(lambda m: m.group(1) + "\\\\", fixed)
    try:
        return dec.raw_decode(fixed)[0]
    except ValueError:
        if first is None:
            return out
        raise first


def _suspect(o) -> bool:
    """Control characters where LaTeX was meant: \\f, \\b, or a tab or newline glued to letters."""
    if isinstance(o, dict):
        return any(_suspect(v) for v in o.values())
    if isinstance(o, list):
        return any(_suspect(v) for v in o)
    return isinstance(o, str) and bool(re.search(r"[\f\b]|\t[a-z]|\n(?:u|abla|eq|ot|i\b|ewline)", o))

# {{key|shown text}}: the shown text may hold braces, as LaTeX like \sqrt{12} does
GLOSS_RE = r"\{\{(\w+)\|((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}\}"

PARTS = ("nodes", "roles", "glossary", "chapters", "story", "figures")


class Explainer:
    def __init__(self, bp: Blueprint, store_path: Path, backend, audience: str, language: str = "English",
                 workers: int = 4, force: bool = False, log=print, figures: bool = True, redo=(),
                 purpose: str = PURPOSE):
        self.bp, self.path, self.backend = bp, Path(store_path), backend
        self.sys = system_prompt(audience, language, purpose)
        self.audience, self.language = audience, language
        self.workers, self.force, self.log, self.figures = workers, force, log, figures
        self.redo = set(redo)
        self.refused: list[str] = []
        self.unusable: list[str] = []
        self.pending: list[str] = []
        bad = self.redo - set(PARTS)
        if bad:
            raise ValueError(f"unknown part(s) to redo: {', '.join(sorted(bad))}; choose from {', '.join(PARTS)}")
        self.status = summary(bp)["nodes"]
        self.store = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.store.setdefault("nodes", {})
        self.store.setdefault("glossary", {})
        self.store.setdefault("terms", {})
        self.calls = 0
        self._lock, self._stop = threading.Lock(), threading.Event()

    # -- helpers
    def again(self, part: str) -> bool:
        """Whether machine-written text for this part should be rewritten (human edits always stay)."""
        return self.force or part in self.redo

    def save(self):
        if isinstance(self.backend, DryRunBackend):
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.store, indent=1, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def human(rec: dict, fields) -> bool:
        """True if a person edited this record since it was generated."""
        if rec.get("by") == "human":
            return True
        return "_d" in rec and rec["_d"] != digest(*(rec.get(f) for f in fields))

    @property
    def who(self) -> str:
        return getattr(self.backend, "label", None) or getattr(self.backend, "model", "model")

    def call(self, prompt: str, max_tokens=None, key: str | None = None) -> str:
        """One model call; temporary failures are retried with a growing pause."""
        for attempt in range(4):
            if self._stop.is_set():
                raise BackendError("stopped after an earlier fatal error", fatal=True)
            with self._lock:
                self.calls += 1
            try:
                try:
                    return self.backend.complete(self.sys, prompt, max_tokens, key=key)
                except TypeError:                      # a backend that takes no key
                    return self.backend.complete(self.sys, prompt, max_tokens)
            except BackendError as e:
                if e.refused and attempt == 0:
                    self.log(f"  declined by the provider ({e}); trying once more")
                    continue
                if e.refused:
                    raise
                if e.fatal or attempt == 3:
                    self._stop.set()
                    raise
                self.log(f"  {e} - retrying in {5 * 2 ** attempt} s")
                time.sleep(5 * 2 ** attempt)

    def ask(self, prompt: str, check, max_tokens=None, what: str = "", key: str | None = None):
        """The model's JSON answer, or None if this request was declined, unreadable or not answered yet."""
        for attempt in range(2):
            try:
                raw = self.call(prompt, max_tokens, key=key)
            except Pending:                     # --answers: the prompt is written, the answer is not there yet
                with self._lock:
                    self.pending.append(key or what)
                return None
            except BackendError as e:
                if not e.refused:
                    raise
                with self._lock:
                    self.refused.append(what or prompt.split("\n", 1)[0][:80])
                self.log(f"  skipped {what or 'one request'}: the provider declined it")
                return None
            try:
                out = parse_json(raw)
                check(out)
                return out
            except (ValueError, KeyError, TypeError, AssertionError) as e:
                prompt += f"\n\nYour previous answer could not be used ({e}). Answer again with valid JSON only."
                last = (str(e) or type(e).__name__, (raw or "").strip())
        # skip this one, as for a declined request, rather than stop the whole run
        with self._lock:
            self.unusable.append(what or prompt.split("\n", 1)[0][:80])
        excerpt = last[1][:300].replace("\n", " ")
        self.log(f"  skipped {what or 'one request'}: no usable JSON twice in a row ({last[0]}); "
                 f"the answer began: {excerpt!r}")
        return None

    # -- pass 1
    def nodes_pass(self):
        recs = self.store["nodes"]
        for level in self.bp.topo_levels():
            todo = []
            for k in level:
                n, r = self.bp.nodes[k], recs.get(k)
                src = n.digest()
                if r and (self.human(r, NODE_FIELDS) or (not self.again("nodes") and r.get("src") == src)):
                    continue
                todo.append(k)
            if not todo:
                continue
            keys = dict(self.store["terms"])

            def one(k):
                def check(o):
                    assert isinstance(o.get("t"), str) and isinstance(o.get("lay"), str)
                out = self.ask(node_prompt(self.bp, k, recs, keys, self.status), check, what=f"the explanation of {k}", key=f"lay-{k}")
                return k, out
            with ThreadPoolExecutor(self.workers) as ex:
                for k, out in ex.map(one, todo):
                    if out is None:
                        continue
                    rec = recs.setdefault(k, {})
                    rec.update(t=out["t"].strip(), lay=out["lay"].strip(),
                               idea=(out.get("idea") or None), src=self.bp.nodes[k].digest(), by=self.who)
                    rec["_d"] = digest(*(rec.get(f) for f in NODE_FIELDS))
                    if not self.role_human(rec):
                        rec.pop("_dw", None)          # summary changed: role must be redone
                    for tk, tv in (out.get("terms") or {}).items():
                        if re.fullmatch(r"\w+", tk):
                            self.store["terms"].setdefault(tk, tv)
                    self.log(f"  explained {k}")
            self.save()

    # -- pass 2
    @staticmethod
    def role_human(r: dict) -> bool:
        return bool(r.get("why")) and (r.get("by") == "human" or ("_dw" in r and r["_dw"] != digest(r.get("why"))))

    def roles_pass(self):
        recs = self.store["nodes"]
        todo = [k for k in self.bp.nodes if k in recs and not self.role_human(recs[k])
                and (self.again("roles") or "_dw" not in recs[k])]

        def one(k):
            out = self.ask(role_prompt(self.bp, k, recs), lambda o: o["why"].strip(), what=f"the role of {k}", key=f"role-{k}")
            return k, out
        with ThreadPoolExecutor(self.workers) as ex:
            for k, out in ex.map(one, todo):
                if out is None:
                    continue
                recs[k]["why"] = out["why"].strip()
                recs[k]["_dw"] = digest(recs[k]["why"])
        self.save()
        self.log(f"  roles written for {len(todo)} results")

    # -- pass 3
    def glossary_pass(self):
        g, terms = self.store["glossary"], self.store["terms"]
        texts = [v for r in self.store["nodes"].values() for v in (r.get("lay"), r.get("idea"), r.get("why")) if v]
        texts += [s[1] for s in self.store.get("story", {}).get("steps", [])]
        texts += [c.get("intro", "") for c in self.store.get("chapters", [])]
        used = {}
        for t in texts:
            for k, shown in re.findall(GLOSS_RE, t):
                used.setdefault(k, []).append(re.sub(GLOSS_RE, r"\2", t)[:220])
        todo = {k: dict(name=terms.get(k, k.replace('_', ' ')), ctx=" … ".join(v[:2]))
                for k, v in used.items() if k not in g or (self.again("glossary") and not self.human(g[k], ("name", "d")))}
        items = list(todo.items())
        for i in range(0, len(items), 25):
            batch = dict(items[i:i + 25])
            out = self.ask(glossary_prompt(batch), lambda o: [o[k]["d"] for k in batch], max_tokens=4000,
                           what="a batch of glossary terms", key=f"glossary-{i // 25 + 1}")
            if out is None:
                continue
            for k in batch:
                g[k] = dict(name=out[k].get("name") or batch[k]["name"], d=out[k]["d"], by=self.who)
                g[k]["_d"] = digest(g[k]["name"], g[k]["d"])
            self.save()
        self.log(f"  glossary: {len(todo)} new terms, {len(g)} in total")

    # -- pass 4
    def chapters_pass(self, mode: str):
        chs = self.store.get("chapters")
        edited = chs and (self.store.get("chapters_by") == "human" or self.store.get("_dch") != self.chapters_digest())
        # The blueprint's own sections can change under a stored set of chapters: a new chapter in
        # the skeleton, or one renamed or dropped. Keeping the old chapters then files the new
        # results under headings that say nothing about them, and the page shows the old structure
        # with the new count. Rebuild instead, unless a human wrote the chapters: those are never
        # discarded, so say plainly what is missing from them.
        # With --answers, the first run has no chapter texts to read and stores the chapters with
        # empty introductions; without this the structure then looks settled and the texts written
        # for the second run are never picked up.
        if chs and self.store.get("chapters_by") != "human" and any(not c.get("intro") for c in chs):
            blank = sum(1 for c in chs if not c.get("intro"))
            self.log(f"  {blank} chapter introduction(s) are empty; asking for them again")
            chs, edited = None, False
        if chs and all(c.get("source") is not None for c in chs):
            want = {n.chapter or "Results" for n in self.bp.nodes.values()}
            have_src = {c["source"] for c in chs}
            if want != have_src:
                added, dropped = sorted(want - have_src), sorted(have_src - want)
                how = "; ".join(x for x in (f"{len(added)} new" if added else "",
                                            f"{len(dropped)} no longer in the blueprint" if dropped else "") if x)
                if self.store.get("chapters_by") == "human":
                    self.log(f"  the blueprint's chapters changed ({how}), but these were written by "
                             f"hand and are kept; new results are filed under existing chapters")
                else:
                    self.log(f"  the blueprint's chapters changed ({how}); rebuilding them")
                    chs, edited = None, False
        if chs and (not self.again("chapters") or edited):
            have = {k for c in self.store["chapters"] for k in c["nodes"]}
            missing = [k for k in self.bp.nodes if k not in have]
            gone = have - set(self.bp.nodes)
            for c in self.store["chapters"]:
                c["nodes"] = [k for k in c["nodes"] if k not in gone]
            if missing:   # new results: put them in the chapter of their blueprint section
                by_title = {c.get("source"): c for c in self.store["chapters"]}
                for k in missing:
                    sec = self.bp.nodes[k].chapter
                    (by_title.get(sec) or self.store["chapters"][-1])["nodes"].append(k)
                self.log(f"  added {len(missing)} new results to existing chapters")
            if not edited:
                self.store["_dch"] = self.chapters_digest()
            self.save()
            return
        recs = self.store["nodes"]
        groups = None
        if mode == "llm":
            ids = set(self.bp.nodes)

            def check(o):
                seen = [k for c in o["chapters"] for k in c["nodes"]]
                assert set(seen) == ids and len(seen) == len(ids), "every id exactly once"
            try:
                out = self.ask(regroup_prompt(self.bp, recs), check, max_tokens=8000, what="the regrouping into chapters", key="regroup")
                if out is None:
                    raise RuntimeError("declined")
                groups = [(c["title"], None, c["nodes"]) for c in out["chapters"]]
            except RuntimeError:
                self.log("  regrouping failed; falling back to blueprint sections")
        if groups is None:
            order: dict = {}
            for k, n in sorted(self.bp.nodes.items(), key=lambda kv: kv[1].order):
                order.setdefault(n.chapter or "Results", []).append(k)
            groups = [(t, t, ks) for t, ks in order.items()]
        chapters = []
        for title, source, ks in groups:
            ks = self.reading_order(ks)
            out = self.ask(chapter_prompt(title, [(recs.get(k, {}).get("t", k), recs.get(k, {}).get("lay", "")) for k in ks]),
                           lambda o: (o["title"], o["intro"]), what=f"the introduction of chapter {title}",
                           key="intro-" + (re.sub(r"[^a-z0-9]+", "-", (source or title).lower()).strip("-")[:40] or "x"))
            if out is None:
                out = {"title": title or "Results", "intro": ""}
            # the title also goes in a <select>, which renders no maths: spell any out
            t = plain_math(out["title"]) or out["title"]
            chapters.append(dict(id=re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:40] or f"ch{len(chapters)}",
                                 title=t, intro=out["intro"], nodes=ks, source=source))
        seen = set()
        for c in chapters:            # make ids unique
            while c["id"] in seen:
                c["id"] += "-x"
            seen.add(c["id"])
        self.store["chapters"] = chapters
        self.store["_dch"] = self.chapters_digest()
        self.save()
        self.log(f"  {len(chapters)} chapters")

    def chapters_digest(self):
        return digest([(c.get("title"), c.get("intro"), c.get("nodes")) for c in self.store.get("chapters", [])])

    def reading_order(self, ks):
        """Top-down: results closest to a final theorem first, then blueprint order."""
        depth: dict = {}

        def d(k, stack=()):
            if k not in depth:
                ups = [u for u in self.bp.nodes[k].used_by if u not in stack]
                depth[k] = 0 if not ups else 1 + min(d(u, stack + (k,)) for u in ups)
            return depth[k]
        return sorted(ks, key=lambda k: (d(k), self.bp.nodes[k].order))

    # -- pass 5
    def story_pass(self):
        st = self.store.get("story")
        edited = st and (st.get("by") == "human" or st.get("_d") != digest(st.get("intro"), st.get("steps"))
                         or ("_dfig" in st and st["_dfig"] != digest(st.get("figures"))))   # a person's figure keeps its story
        brief = digest(progress_brief(self.bp, self.store["nodes"], self.store["chapters"]))
        if st and not edited and not self.again("story") and st.get("_dn") not in (None, digest(self.bp.notice or "")):
            self.log("  the blueprint's notice has changed since the story was written: rewriting the story")
        elif st and not edited and not self.again("story") and st.get("_dp") not in (None, brief):
            self.log("  the formalisation has moved on since the story was written: rewriting the story")
        elif st and (not self.again("story") or edited):
            return
        # a step is a [heading, text] pair; anything a model adds after the text is dropped rather
        # than wasting a retry, which is what the figure pass does with it too
        out = self.ask(story_prompt(self.bp, self.store["nodes"], self.store["chapters"], self.audience),
                       lambda o: [(s[0], s[1]) for s in o["steps"]] and o["intro"], max_tokens=8000,
                       what="the story", key="story")
        if out is None:
            return
        out["steps"] = [[s[0], s[1]] for s in out["steps"]]
        for tk, tv in (out.get("terms") or {}).items():
            if re.fullmatch(r"\w+", tk):
                self.store["terms"].setdefault(tk, tv)
        self.store["story"] = dict(intro=out["intro"], steps=out["steps"], by=self.who)   # old figures go with the old story
        self.store["story"]["_d"] = digest(out["intro"], out["steps"])
        self.store["story"]["_dp"] = brief
        self.store["story"]["_dn"] = digest(self.bp.notice or "")
        self.save()
        self.log("  story written")

    def figures_pass(self):
        st = self.store.get("story") or {}
        steps = st.get("steps") or []
        if not steps:
            return
        figs = st.get("figures")
        edited = figs is not None and (st.get("by") == "human" and "_dfig" not in st
                                       or ("_dfig" in st and st["_dfig"] != digest(figs)))
        if edited or (figs is not None and len(figs) == len(steps) and all(figs) and not self.again("figures")):
            return
        figs = list(figs or []) + [None] * (len(steps) - len(figs or []))
        figs = figs[:len(steps)]
        todo = [i for i in range(len(steps)) if self.again("figures") or not figs[i]]

        def one(i):
            prompt = figure_prompt(self.bp.title or "", steps, i)
            for attempt in range(2):
                try:
                    raw = self.call(prompt, 4000, key=f"figure-{i + 1}")
                except Pending:
                    with self._lock:
                        self.pending.append(f"figure-{i + 1}")
                    return i, None
                except BackendError as e:
                    if not e.refused:
                        raise
                    with self._lock:
                        self.refused.append(f"the illustration of story step {i + 1}")
                    return i, None
                if sanitize_svg(raw):
                    m = re.search(r"<svg.*</svg>", raw, re.S)
                    return i, m.group(0)
                prompt += "\n\nThat answer could not be used: reply with one valid <svg> element only, following the rules."
            self.log(f"  no usable figure for step {i + 1}; it will show without one")
            return i, None
        with ThreadPoolExecutor(self.workers) as ex:
            for i, svg in ex.map(one, todo):
                figs[i] = svg
        st["figures"] = figs
        st["_dfig"] = digest(figs)
        self.save()
        self.log(f"  {sum(1 for f in figs if f)} of {len(steps)} story figures drawn")

    def note_meta(self):
        if self.calls and not isinstance(self.backend, DryRunBackend):
            self.store.setdefault("meta", {}).update(model=self.who, audience=self.audience, language=self.language)

    def estimate(self) -> int:
        """Rough number of model calls a full run from scratch would make."""
        n = len(self.bp.nodes)
        n_ch = len({x.chapter for x in self.bp.nodes.values()})
        return 2 * n + n_ch + 1 + max(1, n // 10) + (8 if self.figures else 0)

    def run(self, chapters="sections"):
        try:
            self.log("Pass 1/6: explaining results, dependencies first")
            self.nodes_pass()
            self.log("Pass 2/6: why each result is needed")
            self.roles_pass()
            self.log("Pass 3/6: chapters")
            self.chapters_pass(chapters)
            self.log("Pass 4/6: the story")
            self.story_pass()
            self.log("Pass 5/6: glossary")
            self.glossary_pass()
            if self.figures:
                self.log("Pass 6/6: illustrations for the story")
                self.figures_pass()
            self.note_meta()
        except BackendError as e:
            self.note_meta()
            self.save()
            self.log(f"Stopped: {e}\nProgress so far is saved; run the same command again to continue.")
            raise
        except DryRun:
            self.log(f"Dry run: the first prompt that would be sent is in {self.backend.folder}. "
                     "Later passes need earlier answers, so only pending prompts of the current pass are written.")
        self.save()
        if self.refused:
            self.log(f"The provider declined {len(self.refused)} request(s), skipped: " + "; ".join(self.refused) +
                     ". Run the same command again to retry them (perhaps with --model), or write them by hand.")
        if self.pending:
            self.log(f"{len(self.pending)} prompt(s) have no answer yet: " + ", ".join(self.pending[:8])
                     + ("..." if len(self.pending) > 8 else "")
                     + ". Write each answer next to its prompt, then run the same command again.")
        if self.unusable:
            self.log(f"{len(self.unusable)} answer(s) could not be read, skipped: " + "; ".join(self.unusable) +
                     ". Run the same command again to retry them.")
        self.log(f"Done: {self.calls} model calls.")
