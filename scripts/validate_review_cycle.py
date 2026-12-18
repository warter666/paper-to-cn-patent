#!/usr/bin/env python3
"""Validate an independent writer-reviewer patent drafting cycle."""

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path


SHA256 = re.compile(r"^[0-9a-f]{64}$")
SEVERITIES = {"blocking", "major", "minor"}
CATEGORIES = {
    "unsupported-feature",
    "semantic-drift",
    "over-generalization",
    "missing-limitation",
    "formula-mismatch",
    "terminology-conflict",
    "enablement-gap",
    "figure-mismatch",
    "effect-overstatement",
}
DECISIONS = {"accepted", "rejected-with-evidence", "needs-inventor-confirmation"}


@dataclass
class Finding:
    level: str
    code: str
    message: str


def add(findings: list[Finding], level: str, code: str, message: str) -> None:
    findings.append(Finding(level, code, message))


def load_artifact(
    cycle_path: Path,
    relative_path: object,
    findings: list[Finding],
    label: str,
    parse_json: bool = True,
) -> tuple[Path | None, dict | None]:
    if not isinstance(relative_path, str) or not relative_path.strip():
        add(findings, "ERROR", "MISSING_ARTIFACT", f"{label}缺少文件路径。")
        return None, None
    root = cycle_path.parent.resolve()
    artifact = (root / relative_path).resolve()
    try:
        artifact.relative_to(root)
    except ValueError:
        add(findings, "ERROR", "ARTIFACT_SCOPE", f"{label}必须位于{root}内。")
        return None, None
    if not artifact.is_file():
        add(findings, "ERROR", "MISSING_ARTIFACT", f"{label}不存在：{relative_path}。")
        return artifact, None
    if not parse_json:
        return artifact, None
    try:
        return artifact, json.loads(artifact.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        add(findings, "ERROR", "INVALID_JSON", f"{label}不是有效UTF-8 JSON：{exc}。")
        return artifact, None


def validate_review(
    review: dict,
    checkpoint: str,
    round_number: int,
    verdict: str,
    findings: list[Finding],
) -> set[str]:
    prefix = f"{checkpoint}第{round_number}轮"
    if review.get("checkpoint") != checkpoint or review.get("round") != round_number:
        add(findings, "ERROR", "REVIEW_IDENTITY", f"{prefix}审查文件的关口或轮次不匹配。")
    if review.get("verdict") != verdict:
        add(findings, "ERROR", "VERDICT_MISMATCH", f"{prefix}记录与审查文件的结论不一致。")
    items = review.get("findings")
    if not isinstance(items, list):
        add(findings, "ERROR", "FINDINGS_ARRAY", f"{prefix}的findings必须是数组。")
        return set()
    ids: set[str] = set()
    blocking_or_major = False
    for item in items:
        if not isinstance(item, dict):
            add(findings, "ERROR", "INVALID_FINDING", f"{prefix}含非对象finding。")
            continue
        finding_id = str(item.get("id", "")).strip()
        if not finding_id or finding_id in ids:
            add(findings, "ERROR", "FINDING_ID", f"{prefix}含空或重复finding id：{finding_id!r}。")
        ids.add(finding_id)
        severity = item.get("severity")
        if severity not in SEVERITIES:
            add(findings, "ERROR", "FINDING_SEVERITY", f"{finding_id}的严重程度无效。")
        if severity in {"blocking", "major"}:
            blocking_or_major = True
        if item.get("category") not in CATEGORIES:
            add(findings, "ERROR", "FINDING_CATEGORY", f"{finding_id}的类别无效。")
        for field in ("draft_locator", "explanation", "required_action"):
            if not str(item.get(field, "")).strip():
                add(findings, "ERROR", "FINDING_DETAIL", f"{finding_id}缺少{field}。")
        source_ids = item.get("source_ids_checked")
        if not isinstance(source_ids, list) or not source_ids:
            add(findings, "ERROR", "REVIEW_SOURCE", f"{finding_id}未列出实际核查的来源ID。")
    if verdict == "pass" and blocking_or_major:
        add(findings, "ERROR", "FALSE_PASS", f"{prefix}仍有blocking或major问题却标记为pass。")
    if verdict == "revise" and not items:
        add(findings, "ERROR", "EMPTY_REVISION", f"{prefix}要求修改但没有finding。")
    return ids


def validate_response(
    response: dict,
    checkpoint: str,
    round_number: int,
    finding_ids: set[str],
    findings: list[Finding],
) -> None:
    prefix = f"{checkpoint}第{round_number}轮"
    if response.get("checkpoint") != checkpoint or response.get("round") != round_number:
        add(findings, "ERROR", "RESPONSE_IDENTITY", f"{prefix}答复文件的关口或轮次不匹配。")
    items = response.get("responses")
    if not isinstance(items, list):
        add(findings, "ERROR", "RESPONSES_ARRAY", f"{prefix}的responses必须是数组。")
        return
    responded: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            add(findings, "ERROR", "INVALID_RESPONSE", f"{prefix}含非对象response。")
            continue
        finding_id = str(item.get("finding_id", "")).strip()
        if not finding_id or finding_id in responded:
            add(findings, "ERROR", "RESPONSE_ID", f"{prefix}含空或重复finding_id：{finding_id!r}。")
        responded.add(finding_id)
        decision = item.get("decision")
        if decision not in DECISIONS:
            add(findings, "ERROR", "RESPONSE_DECISION", f"{finding_id}的处理决定无效。")
        if not str(item.get("reason", "")).strip():
            add(findings, "ERROR", "RESPONSE_REASON", f"{finding_id}缺少处理理由。")
        if decision == "accepted" and not str(item.get("revision_locator", "")).strip():
            add(findings, "ERROR", "REVISION_LOCATOR", f"{finding_id}接受后未标出修改位置。")
        if decision == "rejected-with-evidence" and not item.get("evidence_ids"):
            add(findings, "ERROR", "REJECTION_EVIDENCE", f"{finding_id}驳回意见但未提供证据ID。")
    missing = finding_ids - responded
    extra = responded - finding_ids
    if missing:
        add(findings, "ERROR", "UNANSWERED_FINDING", f"{prefix}未答复：{sorted(missing)}。")
    if extra:
        add(findings, "ERROR", "UNKNOWN_FINDING_RESPONSE", f"{prefix}答复未知问题：{sorted(extra)}。")


def validate(data: dict, cycle_path: Path) -> list[Finding]:
    findings: list[Finding] = []
    if data.get("schema_version") != "1.0":
        add(findings, "ERROR", "SCHEMA_VERSION", "review cycle schema_version必须为1.0。")
    task_mode = data.get("task_mode")
    if task_mode not in {"claim-set", "full-draft"}:
        add(findings, "ERROR", "TASK_MODE", "task_mode必须为claim-set或full-draft。")
    if data.get("mode") != "multi-agent":
        add(findings, "ERROR", "INDEPENDENCE", "未完成独立多Agent审查。")
    writer = str(data.get("writer_agent", "")).strip()
    reviewer = str(data.get("reviewer_agent", "")).strip()
    if not writer or not reviewer or writer == reviewer:
        add(findings, "ERROR", "AGENT_SEPARATION", "writer_agent与reviewer_agent必须非空且不同。")
    status = data.get("status")
    if status not in {"passed", "incomplete-draft"}:
        add(findings, "ERROR", "CYCLE_STATUS", "status必须为passed或incomplete-draft。")

    checkpoints = data.get("checkpoints")
    if not isinstance(checkpoints, list):
        add(findings, "ERROR", "CHECKPOINTS_ARRAY", "checkpoints必须是数组。")
        return findings
    required = {"claims"} if task_mode == "claim-set" else {"claims", "full-draft"}
    seen: set[str] = set()
    all_passed = True
    for checkpoint in checkpoints:
        if not isinstance(checkpoint, dict):
            add(findings, "ERROR", "INVALID_CHECKPOINT", "checkpoint必须是对象。")
            continue
        name = checkpoint.get("name")
        if name not in {"claims", "full-draft"} or name in seen:
            add(findings, "ERROR", "CHECKPOINT_NAME", f"关口名称无效或重复：{name!r}。")
            continue
        seen.add(name)
        max_rounds = checkpoint.get("max_rounds")
        if not isinstance(max_rounds, int) or not 1 <= max_rounds <= 3:
            add(findings, "ERROR", "MAX_ROUNDS", f"{name}的max_rounds必须为1至3。")
            max_rounds = 3
        rounds = checkpoint.get("rounds")
        if not isinstance(rounds, list) or not rounds:
            add(findings, "ERROR", "ROUNDS_ARRAY", f"{name}没有审查轮次。")
            all_passed = False
            continue
        if len(rounds) > max_rounds:
            add(findings, "ERROR", "ROUND_LIMIT", f"{name}超过max_rounds。")
        for index, round_item in enumerate(rounds, start=1):
            if not isinstance(round_item, dict) or round_item.get("round") != index:
                add(findings, "ERROR", "ROUND_SEQUENCE", f"{name}轮次必须从1连续编号。")
                continue
            verdict = round_item.get("verdict")
            if verdict not in {"pass", "revise"}:
                add(findings, "ERROR", "VERDICT", f"{name}第{index}轮结论无效。")
                continue
            draft_path = round_item.get("draft")
            draft, _ = load_artifact(
                cycle_path,
                draft_path,
                findings,
                f"{name}第{index}轮草稿",
                parse_json=False,
            )
            expected_hash = str(round_item.get("draft_sha256", "")).lower()
            if not SHA256.fullmatch(expected_hash):
                add(findings, "ERROR", "DRAFT_HASH", f"{name}第{index}轮缺少有效SHA-256。")
            elif draft and draft.is_file():
                actual_hash = hashlib.sha256(draft.read_bytes()).hexdigest()
                if actual_hash != expected_hash:
                    add(findings, "ERROR", "DRAFT_CHANGED", f"{name}第{index}轮草稿在审查后发生变化。")
            _, review = load_artifact(cycle_path, round_item.get("review"), findings, f"{name}第{index}轮审查")
            finding_ids = set()
            if review is not None:
                finding_ids = validate_review(review, name, index, verdict, findings)
            if verdict == "revise":
                _, response = load_artifact(cycle_path, round_item.get("response"), findings, f"{name}第{index}轮答复")
                if response is not None:
                    validate_response(response, name, index, finding_ids, findings)
            elif round_item.get("response"):
                add(findings, "WARNING", "PASS_RESPONSE", f"{name}第{index}轮已通过，无需答复文件。")
        if rounds[-1].get("verdict") != "pass":
            all_passed = False
    missing = required - seen
    if missing:
        add(findings, "ERROR", "MISSING_CHECKPOINT", f"缺少审查关口：{sorted(missing)}。")
        all_passed = False
    if status == "passed" and not all_passed:
        add(findings, "ERROR", "FALSE_CYCLE_PASS", "仍有未通过关口却将cycle标记为passed。")
    if status == "incomplete-draft":
        add(findings, "ERROR", "INCOMPLETE_CYCLE", "独立审查未通过；草稿只能标记为incomplete draft。")
    return findings


def format_report(findings: list[Finding]) -> str:
    if not findings:
        return "PASS: 独立多Agent审查记录完整且所有必需关口已通过。\n"
    lines = [f"{item.level}\t{item.code}\t{item.message}" for item in findings]
    errors = sum(item.level == "ERROR" for item in findings)
    warnings = sum(item.level == "WARNING" for item in findings)
    lines.extend(("", f"汇总: {errors} 个错误, {warnings} 个警告"))
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cycle", type=Path, help="UTF-8 review-cycle JSON")
    parser.add_argument("--report", type=Path, help="Write the validation report")
    parser.add_argument("--json", action="store_true", help="Print findings as JSON")
    args = parser.parse_args()
    cycle_path = args.cycle.resolve()
    data = json.loads(cycle_path.read_text(encoding="utf-8"))
    findings = validate(data, cycle_path)
    report = format_report(findings)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report, encoding="utf-8")
    if args.json:
        print(json.dumps([item.__dict__ for item in findings], ensure_ascii=False, indent=2))
    else:
        print(report, end="")
    return 1 if any(item.level == "ERROR" for item in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
