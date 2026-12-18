---
name: paper-to-cn-patent
description: Convert scientific papers, theses, technical reports, source code, figures, or research manuscripts into evidence-grounded Chinese invention patent drafts with independent source-grounded subagent review. Use when an AI agent must extract patentable technical contributions, map every claimed feature to source evidence, preserve core formulas as editable Office Math, generate claim-aligned flowcharts and methodology figures, compare a paper with an existing patent, audit support and consistency, or deliver separate Chinese DOCX files for claims, specification, abstract, and abstract figure.
---

# Paper to Chinese Patent

Use this file as the router for the patent-drafting workflow. Do not draft the
application directly from the paper abstract or contribution list.

## 1. Load the workflow

Read `manifest.yaml`, then read every file under `always_load`.

Detect these axes from the user's files and request:

- `source_format`: selectable PDF, scanned PDF, pasted text, or mixed project;
- `task_mode`: full draft, claim set, disclosure analysis, or paper-patent audit;
- `invention_type`: algorithm/software, apparatus/system, process/material, or mixed.

State the detected values in one short line. Load only the matching fragments
declared in the manifest. Load detailed references only when their condition
applies.

## 2. Preserve source grounding

Create stable source IDs before drafting:

- `P001...` for paper text blocks;
- `E001...` for equations;
- `F001...` for source figures;
- `C001...` for source-code or supplementary evidence.

Every material feature in a formal claim must map to one or more source IDs.
Use only `explicit`, `inherent`, `needs-confirmation`, or `unsupported` as
support states. Exclude `unsupported` features from formal claims.

Never infer inventorship, ownership, unpublished implementation details,
publication dates, prior-art conclusions, or legal sufficiency. Use
`[TO CONFIRM: specific question]` outside formal claims when facts are missing.

## 3. Draft through stage gates

Complete the stages in `static/core/workflow.md` in order. Persist the
intermediate artifacts specified there. Do not move to formal claims until the
source map, terminology ledger, inventories, evidence ledger, and invention
concept pass their gates.

For a full application, draft claims first, then align the specification,
figures, embodiments, and abstract to the claim terminology and step order.

## 4. Run independent source-grounded review

When the task drafts or revises formal claims, read
`references/source-grounded-review.md`. If the host can create an independent
subagent, the drafting agent must use one source-grounded reviewer at the claim
and full-draft checkpoints. Give the reviewer the raw sources and traceability
artifacts, but not the writer's private rationale or desired verdict.

The writer must answer every finding as `accepted`,
`rejected-with-evidence`, or `needs-inventor-confirmation`, revise the draft,
and resubmit it until the reviewer passes it or the protocol's stopping
condition applies. Persist immutable round snapshots and validate
`work/review-cycle.json` with `scripts/validate_review_cycle.py`.

If independent subagents are unavailable, prepare the same review bundle for
human or external-agent handoff, disclose that independent review did not run,
and label the result `incomplete draft`. A writer's self-review is not an
independent review.

## 5. Produce Chinese formal documents

Agent-facing analysis may use the user's preferred language. Produce formal
Chinese patent deliverables in Chinese:

- 权利要求书;
- 说明书;
- 说明书摘要;
- 摘要附图;
- figure labels and descriptions.

For algorithmic inventions, retain source-supported core formulas, define every
symbol, explain each formula's technical operation, and render formulas as
native editable equations in DOCX. The default new-package renderer uses Office
Math (OMML); when the target DOCX already contains MathType (`Equation.DSMT4`)
formulas or the user requests MathType, use the bundled MathType MCP instead.
Do not use plain LaTeX strings as the visible formula, and do not silently
convert a MathType document to Office Math.

### 5.1 Chinese drafting register

Read `references/zh-drafting-craft.md` before writing any Chinese claim,
specification section, embodiment, or terminology definition. Its rules are
mandatory, not stylistic preferences:

- define a term once, at first substantive use, as "本发明所称X，是指……" with
  what it is, where it comes from, and what it does in the method chain;
- keep one numbering system across claims, specification, figure nodes, and
  embodiments, and make every specification sub-heading an action phrase;
- never turn a paper's experimental scenario (such as "the text prompt stays
  unchanged and only the image is perturbed") into the technical problem,
  invention purpose, or beneficial effect; it may appear only as an explicit
  scope condition in the input definition;
- state the relationship between original and target task, not only their
  difference, and define tasks by task semantics rather than wording;
- give concrete parameter values with a source, never "按实验设定取值";
- record paper/code/claim differences as alternative embodiments instead of
  silently choosing one.

Generate the main flowchart from the ordered steps of the principal method
claim. Its final node must name the concrete domain output, such as a defect
detection result, target pose, state estimate, or control instruction. Reuse
the same main figure as the abstract figure and a specification figure.

### 5.2 MathType Word documents

When the supplied or target DOCX contains MathType OLE objects
(`ProgID="Equation.DSMT4"`, `word/embeddings/oleObjectN.bin`) or the user asks
for MathType formulas, read `references/mathtype-word-formulas.md` before
touching the document. The repository bundles `tools/mathtype-mcp/`, which
provides `list_equations`, `get_equation`, `replace_equations`,
`insert_equations`, and `edit_equations`. Start it with
`tools/mathtype-mcp/start_mcp.ps1` (HTTP endpoint
`http://127.0.0.1:39410/mcp`), list formulas first, then replace by formula
`index` or insert by a unique `search_text` anchor, preferably saving to
`output_path`. Read the document back after editing and verify formula count
and LaTeX. Never replace MathType objects with plain-text LaTeX or silently
re-render the whole package as OMML.

## 6. Validate before delivery

Populate the structured draft described in `references/draft-schema.md`, then
run:

```bash
python scripts/validate_patent_draft.py draft.json
python scripts/validate_review_cycle.py work/review-cycle.json
python scripts/build_patent_package.py draft.json --output-dir outputs --prefix patent
```

Run every command above with one interpreter that has all of
`requirements.txt` installed. `render_patent_docx.py` aborts with
`Native equations require latex2mathml` when `latex2mathml` is missing, so
resolve the dependency in an isolated environment first and reuse that
interpreter for validation and packaging; do not fall back to writing plain
LaTeX into the DOCX. When the deliverable uses MathType formulas, also read the
edited DOCX back with `list_equations`/`get_equation` and confirm every target
formula has a valid MathType object and LaTeX rather than a placeholder.
`build_patent_package.py` writes
`patent-独立审查记录.json` only if you copy `work/review-cycle.json` into the
output directory yourself.

Resolve all validation `ERROR` findings. Review every `WARNING` against the
source. Label the result `incomplete draft` when a required quality threshold
in `static/core/output-contract.md` is not met.

Before delivery, run the twelve-item consistency self-check in
`references/zh-drafting-craft.md` section 10. At minimum confirm: claim step
count equals specification step count equals main-flowchart node count; every
"本发明所称" definition appears once and names the term's role; equation numbers
match across claims, specification, and figure labels; beneficial-effect
paragraphs contain no experimental-scenario premise; and every parameter has a
concrete example value with a source.

The generated package is a drafting aid for inventor and patent-professional
review, not a patentability opinion, infringement opinion, or filing guarantee.
