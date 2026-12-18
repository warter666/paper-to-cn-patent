# Independent Source-Grounded Review Protocol

Use this protocol after claims are drafted and again after the full draft is
assembled. Its purpose is to catch source drift, not to add stylistic variety.

## Roles and separation

The writer is the parent agent. It selects the patent structure, drafts formal
text, answers findings, and owns revisions.

The reviewer is one independent child agent. It must work from a fresh or
minimal context containing the review task and artifact paths. Do not give it
the writer's private reasoning, preferred result, or a summary that replaces
the raw source. Reuse the reviewer across rounds so it can verify corrections,
but never ask it to rewrite the application.

The reviewer treats the source map and evidence ledger as indexes, not proof.
It must inspect the cited paper, figure, equation, code, or supplementary
material before accepting a feature as supported.

## Reviewer inputs

Each immutable round bundle must contain or point to:

- the raw paper and applicable supplementary materials;
- the source map, terminology ledger, technical inventories, and evidence ledger;
- the current claims and claim-feature map;
- at the full-draft checkpoint, the specification, formulas, figures, and embodiments;
- the previous review and writer response after round 1.

Do not include unrelated workspace files or unpublished facts outside the
user-authorized source set.

## Finding contract

The reviewer returns UTF-8 JSON with this shape:

```json
{
  "checkpoint": "claims",
  "round": 1,
  "verdict": "revise",
  "findings": [
    {
      "id": "R1-F001",
      "severity": "blocking",
      "category": "unsupported-feature",
      "draft_locator": "权利要求1：……",
      "source_ids_checked": ["P014", "E003"],
      "explanation": "该限定包含来源未公开的操作关系。",
      "required_action": "删除该关系，或由发明人提供可核验材料。"
    }
  ]
}
```

Allowed severity values are `blocking`, `major`, and `minor`. Allowed
categories are:

- `unsupported-feature`: no disclosed basis for a material feature;
- `semantic-drift`: the draft changes the disclosed meaning or relationship;
- `over-generalization`: the draft removes a source-required boundary;
- `missing-limitation`: a necessary disclosed condition is omitted;
- `formula-mismatch`: an expression, symbol, dependency, or operation is wrong;
- `terminology-conflict`: terms refer to the same object inconsistently;
- `enablement-gap`: a claimed operation lacks source-supported implementation detail;
- `figure-mismatch`: a figure adds, omits, or reorders technical operations;
- `effect-overstatement`: an asserted effect exceeds the disclosed evidence.

Every finding must identify a draft locator, explain the technical conflict,
and list the source IDs actually checked. For an absent disclosure, list the
closest relevant sources checked instead of inventing a supporting ID.

Use `pass` only when no `blocking` or `major` finding remains. Minor findings
may remain only when they cannot change claim scope, source fidelity, formula
meaning, or enablement; list them explicitly.

## Writer response contract

The writer must answer every finding in a separate JSON artifact:

```json
{
  "checkpoint": "claims",
  "round": 1,
  "responses": [
    {
      "finding_id": "R1-F001",
      "decision": "accepted",
      "evidence_ids": [],
      "reason": "删除来源未公开的操作关系。",
      "revision_locator": "权利要求1，第3项步骤"
    }
  ]
}
```

Allowed decisions are:

- `accepted`: revise or remove the challenged text and identify the revision;
- `rejected-with-evidence`: retain it only with exact source IDs and reasoning;
- `needs-inventor-confirmation`: remove it from formal claims and record a
  specific inventor question outside the formal text.

`needs-inventor-confirmation` is not a way to keep challenged text in place. If
you leave the text unchanged and list a question, the decision is inconsistent
with the contract; either remove the text or answer `rejected-with-evidence`.
Before choosing it, re-read the finding's `required_action` literally. When the
required action is executable inside the current constraints — for example a
relocation the reviewer already stated would not increase the claim count —
open a new round and execute it instead of deferring. Record the change of
decision in an amendment artifact next to the original response rather than
editing the original after the round was reviewed.

Silence is not a decision. A stylistic preference, common industry practice,
or the writer's prior reasoning is not evidence.

## Loop and stopping rules

Run the following loop independently for `claims` and `full-draft`:

1. The writer freezes a numbered draft snapshot and records its SHA-256.
2. The reviewer returns findings and `pass` or `revise`.
3. On `revise`, the writer answers every finding and creates a new snapshot.
4. The reviewer checks the new snapshot and the prior response.
5. Stop on `pass`, after three rounds, or when further progress requires new
   inventor evidence.

Do not claim a pass merely because the round limit was reached. If the limit or
an evidence boundary is reached with a blocking or major finding, set the cycle
and package status to `incomplete-draft` and list the unresolved questions.

When an inventor constraint changes the formal claim set — a new claim-count
cap, a deleted claim category, a changed independent claim — every completed
checkpoint is invalidated. Archive the whole previous cycle before starting the
new one: move `work/review-cycle.json` to `work/review-cycle-<label>.json` and
rename each `work/reviews/<checkpoint>/round-NN` directory with the same label.
If you reuse the round directories, `validate_review_cycle.py` fails with
`DRAFT_CHANGED` because the recorded hashes now describe different files, and a
later reviewer will read a stale cycle record and report the mismatch as a
finding. Write the new `work/review-cycle.json` only after the last checkpoint
of the new cycle passes, and point each round at its own snapshot rather than
at the working copy.

Use this top-level record shape. Artifact paths are relative to the directory
containing `review-cycle.json`:

```json
{
  "schema_version": "1.0",
  "task_mode": "full-draft",
  "mode": "multi-agent",
  "status": "passed",
  "writer_agent": "parent-writer",
  "reviewer_agent": "child-source-reviewer",
  "checkpoints": [
    {
      "name": "claims",
      "max_rounds": 3,
      "rounds": [
        {
          "round": 1,
          "draft": "reviews/claims/round-01/draft.txt",
          "draft_sha256": "<64 lowercase hexadecimal characters>",
          "review": "reviews/claims/round-01/review.json",
          "response": "reviews/claims/round-01/writer-response.json",
          "verdict": "revise"
        },
        {
          "round": 2,
          "draft": "reviews/claims/round-02/draft.txt",
          "draft_sha256": "<64 lowercase hexadecimal characters>",
          "review": "reviews/claims/round-02/review.json",
          "verdict": "pass"
        }
      ]
    },
    {
      "name": "full-draft",
      "max_rounds": 3,
      "rounds": []
    }
  ]
}
```

For a completed record every required checkpoint must contain at least one
round; the empty full-draft array above only illustrates the structure before
that checkpoint runs. Use `task_mode: claim-set` with only the `claims`
checkpoint for a claims-only task.

Store the orchestration record at `work/review-cycle.json` and validate it with:

```bash
python scripts/validate_review_cycle.py work/review-cycle.json
```

When the host cannot create an independent agent, prepare the review bundle,
set `mode` to `handoff-required`, and stop short of representing the draft as
independently reviewed.
