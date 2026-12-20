#!/usr/bin/env python3
"""Validate traceability, completeness, and quality gates in a patent draft."""

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path


SOURCE_ID = re.compile(r"^[PEFC]\d{3,}$")
PLACEHOLDER = re.compile(r"\[(?:TO CONFIRM|待确认)[^\]]*\]", re.IGNORECASE)
VAGUE_RESULT = re.compile(r"(技术结果|处理结果|最终结果)")
SCENE_PREMISE = re.compile(
    r"(?:文本提示|文本侧|文本|输入|图像|模态|变量|参数)[^。；\n]{0,12}(?:保持不变|不变)"
    r"|(?:仅|只)(?:对|优化|改变|调整|扰动)?(?:图像|文本|一个变量|某一变量|单一变量|某一输入)(?:施加)?(?:扰动|改变|调整)?"
)
VAGUE_PARAM = re.compile(r"(?:按|根据|视)实验(?:设定|配置|需要|情况)取值|视实验而定")
BANNED_NARRATIVE = re.compile(r"(攻击者|受害者|用户不知情|更符合实际|彻底解决|完全消除)")
DEFINITION = re.compile(r"本发明所称([^，。；,]{1,12}?)(?:，|,)?是指")
EQUATION_REF = re.compile(r"式\s*[（(]\s*(\d+)\s*[）)]")
STEP_STYLE_PATTERNS = {
    "S-prefix": re.compile(r"(?<![A-Za-z])S\d+"),
    "parenthesized": re.compile(r"[（(]\d+[）)]"),
    "step-keyword": re.compile(r"步骤\s*\d+"),
}
SKIP_TEXT_KEYS = ("source", "locator", "summary", "quote", "note", "evidence_refs")


def iter_formal_text(value):
    """按正式文本口径遍历草稿，跳过论文坐标、引文摘要等非正式内容。"""
    if isinstance(value, dict):
        for key, item in value.items():
            if any(token in str(key).lower() for token in SKIP_TEXT_KEYS):
                continue
            yield from iter_formal_text(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_formal_text(item)
    elif isinstance(value, str):
        yield value
QUALITY_THRESHOLDS = {
    "evidence_support": 4,
    "claim_architecture": 4,
    "terminology_consistency": 4,
    "enablement_detail": 3,
    "technical_effect_reasoning": 3,
}


@dataclass
class Finding:
    level: str
    code: str
    message: str


def add(findings: list[Finding], level: str, code: str, message: str) -> None:
    findings.append(Finding(level, code, message))


def validate(data: dict) -> list[Finding]:
    findings: list[Finding] = []
    required = (
        "title",
        "metadata",
        "source_analysis",
        "source_map",
        "terminology_ledger",
        "formula_inventory",
        "figure_inventory",
        "evidence_ledger",
        "claims",
        "claim_feature_map",
        "figures",
        "specification",
        "abstract",
        "quality_assessment",
    )
    for key in required:
        if key not in data:
            add(findings, "ERROR", "MISSING_KEY", f"缺少顶层字段：{key}。")

    claims = data.get("claims", [])
    numbers = [claim.get("number") for claim in claims]
    if not claims:
        add(findings, "ERROR", "NO_CLAIMS", "完整草稿必须包含权利要求。")
    elif numbers != list(range(1, len(numbers) + 1)):
        add(findings, "ERROR", "CLAIM_SEQUENCE", f"权利要求编号不连续：{numbers}。")
    for claim in claims:
        text = str(claim.get("text", ""))
        if not text.strip():
            add(findings, "ERROR", "EMPTY_CLAIM", f"权利要求{claim.get('number')}为空。")
        if PLACEHOLDER.search(text):
            add(
                findings,
                "ERROR",
                "CLAIM_PLACEHOLDER",
                f"权利要求{claim.get('number')}仍含待确认标记。",
            )

    source_records = data.get("source_map", [])
    source_ids = set()
    for record in source_records:
        source_id = str(record.get("id", ""))
        if not SOURCE_ID.fullmatch(source_id):
            add(findings, "ERROR", "SOURCE_ID", f"无效来源ID：{source_id!r}。")
        if source_id in source_ids:
            add(findings, "ERROR", "DUPLICATE_SOURCE_ID", f"来源ID重复：{source_id}。")
        source_ids.add(source_id)
        if not record.get("locator"):
            add(findings, "WARNING", "SOURCE_LOCATOR", f"{source_id}缺少页码、章节或行号。")

    canonical_terms = set()
    forbidden_aliases = set()
    for item in data.get("terminology_ledger", []):
        canonical = str(item.get("canonical_zh", "")).strip()
        if not canonical:
            add(findings, "ERROR", "CANONICAL_TERM", "术语表存在空的canonical_zh。")
        elif canonical in canonical_terms:
            add(findings, "ERROR", "DUPLICATE_TERM", f"规范术语重复：{canonical}。")
        canonical_terms.add(canonical)
        forbidden_aliases.update(
            str(alias).strip() for alias in item.get("forbidden_aliases", []) if str(alias).strip()
        )

    ledger_ids = set()
    for item in data.get("evidence_ledger", []):
        ledger_id = str(item.get("id", ""))
        if not ledger_id:
            add(findings, "ERROR", "LEDGER_ID", "证据台账条目缺少ID。")
        elif ledger_id in ledger_ids:
            add(findings, "ERROR", "DUPLICATE_LEDGER_ID", f"证据台账ID重复：{ledger_id}。")
        ledger_ids.add(ledger_id)
        status = item.get("support_status")
        if status not in {"explicit", "inherent", "needs-confirmation", "unsupported"}:
            add(findings, "ERROR", "SUPPORT_STATUS", f"{ledger_id}的支持状态无效：{status}。")
        referenced = item.get("source_ids", [])
        if status in {"explicit", "inherent"} and not referenced:
            add(findings, "ERROR", "MISSING_SOURCE_LINK", f"{ledger_id}没有来源ID。")
        for source_id in referenced:
            if source_ids and source_id not in source_ids:
                add(findings, "ERROR", "UNKNOWN_SOURCE_ID", f"{ledger_id}引用未知来源ID：{source_id}。")

    mapped_claims = set()
    for mapping in data.get("claim_feature_map", []):
        claim_number = mapping.get("claim_number")
        mapped_claims.add(claim_number)
        if claim_number not in numbers:
            add(findings, "ERROR", "UNKNOWN_CLAIM", f"特征映射引用不存在的权利要求：{claim_number}。")
        if not str(mapping.get("feature", "")).strip():
            add(findings, "ERROR", "EMPTY_FEATURE", "权利要求特征映射存在空特征。")
        evidence_ids = mapping.get("evidence_ids", [])
        if not evidence_ids:
            add(
                findings,
                "ERROR",
                "UNMAPPED_FEATURE",
                f"权利要求{claim_number}的特征“{mapping.get('feature', '')}”没有证据ID。",
            )
        for evidence_id in evidence_ids:
            if evidence_id not in ledger_ids:
                add(
                    findings,
                    "ERROR",
                    "UNKNOWN_EVIDENCE_ID",
                    f"权利要求{claim_number}引用未知证据ID：{evidence_id}。",
                )
    for number in numbers:
        if number not in mapped_claims:
            add(findings, "ERROR", "CLAIM_NOT_MAPPED", f"权利要求{number}没有特征证据映射。")
    formal_text = "\n".join(str(claim.get("text", "")) for claim in claims)
    formal_text += "\n" + json.dumps(data.get("specification", {}), ensure_ascii=False)
    for alias in sorted(forbidden_aliases):
        if alias in formal_text:
            add(findings, "ERROR", "FORBIDDEN_ALIAS", f"正式文本使用了禁用别名：{alias}。")

    # 中文撰写工艺检查：场景前提、含糊参数、禁用叙述、编号风格、定义重复、式号引用。
    # 只扫描正式可见文本，跳过 evidence/source_map 中的论文坐标与引文。
    spec = data.get("specification", {})
    invention = spec.get("invention_content", {})
    argument_text = "\n".join(
        str(part)
        for field in ("problem", "beneficial_effects")
        for part in (invention.get(field) or [])
    )
    if SCENE_PREMISE.search(argument_text):
        add(
            findings,
            "ERROR",
            "SCENE_PREMISE_IN_EFFECT",
            "技术问题或有益效果中出现论文实验场景（如固定某输入不变、仅调整某变量），应改为输入定义处的条件限定。",
        )

    formal_text = "\n".join(
        list(iter_formal_text(claims))
        + list(iter_formal_text(spec))
        + list(iter_formal_text(data.get("abstract", {})))
        + list(
            str(node.get("label", ""))
            for figure in data.get("figures", [])
            for node in figure.get("nodes", [])
        )
    )
    if VAGUE_PARAM.search(formal_text):
        add(
            findings,
            "ERROR",
            "VAGUE_PARAMETER",
            "具体实施方式出现“按实验设定取值”类占位表述，必须给出示例值与出处。",
        )
    if BANNED_NARRATIVE.search(argument_text + "\n" + str(data.get("abstract", ""))):
        add(
            findings,
            "WARNING",
            "BANNED_NARRATIVE",
            "技术问题、有益效果或摘要出现“攻击者/受害者/用户不知情/更符合实际/彻底解决”类叙述，应改写为中性的技术描述。",
        )

    claim_step_styles = {
        style
        for style, pattern in STEP_STYLE_PATTERNS.items()
        if any(pattern.search(str(claim.get("text", ""))) for claim in claims)
    }
    if len(claim_step_styles) > 1:
        add(
            findings,
            "WARNING",
            "MIXED_STEP_NUMBERING",
            f"权利要求混用了多种步骤编号风格：{sorted(claim_step_styles)}。",
        )

    definitions: dict[str, int] = {}
    for term in DEFINITION.findall(formal_text):
        cleaned = term.strip()
        definitions[cleaned] = definitions.get(cleaned, 0) + 1
    for term, count in definitions.items():
        if count > 1:
            add(
                findings,
                "WARNING",
                "DUPLICATE_DEFINITION",
                f"术语“{term}”被“本发明所称”重复定义{count}次，应只在首次实质使用处定义一次。",
            )

    known_equations = {
        equation.get("number") for equation in spec.get("equations", [])
    }
    cited_numbers = {
        int(number) for number in EQUATION_REF.findall(formal_text)
    }
    unknown = sorted(number for number in cited_numbers if number not in known_equations)
    if unknown:
        add(
            findings,
            "ERROR",
            "UNKNOWN_EQUATION_REF",
            f"正文或附图引用了不存在的公式编号：{unknown}；现有编号为{sorted(known_equations)}。",
        )

    source_analysis = data.get("source_analysis", {})
    equations = spec.get("equations", [])
    formula_inventory = data.get("formula_inventory", [])
    for item in formula_inventory:
        source_id = item.get("source_id")
        if source_ids and source_id not in source_ids:
            add(findings, "ERROR", "FORMULA_INVENTORY_SOURCE", f"公式清单引用未知来源ID：{source_id}。")
        if not item.get("disposition"):
            add(findings, "ERROR", "FORMULA_DISPOSITION", f"来源公式{source_id}缺少处理去向。")
    expected_formula_count = source_analysis.get("formula_count_in_source")
    if isinstance(expected_formula_count, int) and expected_formula_count != len(formula_inventory):
        add(
            findings,
            "WARNING",
            "FORMULA_INVENTORY_COUNT",
            f"来源标记{expected_formula_count}个公式，公式清单记录{len(formula_inventory)}个。",
        )
    if "equations" not in spec:
        add(findings, "ERROR", "EQUATIONS_ARRAY", "说明书必须包含equations数组。")
    if source_analysis.get("contains_core_formulas") and not equations:
        add(findings, "ERROR", "MISSING_CORE_EQUATIONS", "来源包含核心公式，但说明书未收录公式。")
    equation_numbers = [equation.get("number") for equation in equations]
    if equation_numbers and equation_numbers != list(range(1, len(equation_numbers) + 1)):
        add(findings, "ERROR", "EQUATION_SEQUENCE", f"公式编号不连续：{equation_numbers}。")
    for equation in equations:
        number = equation.get("number")
        if not equation.get("latex"):
            add(findings, "ERROR", "EQUATION_LATEX", f"公式{number}缺少可转换的LaTeX源。")
        if not equation.get("source_ids"):
            add(findings, "ERROR", "EQUATION_SOURCE", f"公式{number}缺少来源ID。")
        for source_id in equation.get("source_ids", []):
            if source_ids and source_id not in source_ids:
                add(findings, "ERROR", "EQUATION_SOURCE", f"公式{number}引用未知来源ID：{source_id}。")
        if not equation.get("symbols"):
            add(findings, "ERROR", "EQUATION_SYMBOLS", f"公式{number}缺少结构化符号定义。")
        if not equation.get("technical_role"):
            add(findings, "ERROR", "EQUATION_ROLE", f"公式{number}缺少技术作用说明。")

    figures = data.get("figures", [])
    for item in data.get("figure_inventory", []):
        source_id = item.get("source_id")
        if source_ids and source_id not in source_ids:
            add(findings, "ERROR", "FIGURE_INVENTORY_SOURCE", f"附图清单引用未知来源ID：{source_id}。")
        if not item.get("disposition"):
            add(findings, "ERROR", "FIGURE_DISPOSITION", f"来源附图{source_id}缺少处理去向。")
    figure_numbers = [figure.get("number") for figure in figures]
    if not figures:
        add(findings, "ERROR", "NO_FIGURES", "完整草稿必须包含至少一幅专利附图。")
    elif figure_numbers != list(range(1, len(figure_numbers) + 1)):
        add(findings, "ERROR", "FIGURE_SEQUENCE", f"附图编号不连续：{figure_numbers}。")
    abstract_figure = data.get("abstract_figure_number")
    if abstract_figure not in figure_numbers:
        add(findings, "ERROR", "ABSTRACT_FIGURE", "摘要附图编号未指向现有附图。")
    for figure in figures:
        if not figure.get("source_ids"):
            add(findings, "WARNING", "FIGURE_SOURCE", f"图{figure.get('number')}缺少来源ID或重绘依据。")
        for source_id in figure.get("source_ids", []):
            if source_ids and source_id not in source_ids:
                add(
                    findings,
                    "ERROR",
                    "FIGURE_SOURCE",
                    f"图{figure.get('number')}引用未知来源ID：{source_id}。",
                )
        end_nodes = set(str(node.get("id")) for node in figure.get("nodes", []))
        for edge in figure.get("edges", []):
            end_nodes.discard(str(edge.get("from")))
        for node in figure.get("nodes", []):
            if str(node.get("id")) in end_nodes and VAGUE_RESULT.search(str(node.get("label", ""))):
                add(
                    findings,
                    "ERROR",
                    "VAGUE_FINAL_RESULT",
                    f"图{figure.get('number')}末端节点使用了模糊结果名称。",
                )

    for field in ("technical_field", "background", "embodiments", "figure_descriptions"):
        if not spec.get(field):
            add(findings, "ERROR", "SPEC_SECTION", f"说明书缺少或清空了字段：{field}。")
    invention = spec.get("invention_content", {})
    for field in ("problem", "solution", "beneficial_effects"):
        if not invention.get(field):
            add(findings, "ERROR", "INVENTION_CONTENT", f"发明内容缺少：{field}。")

    abstract = re.sub(r"\s+", "", str(data.get("abstract", "")))
    if not abstract:
        add(findings, "ERROR", "EMPTY_ABSTRACT", "说明书摘要为空。")
    elif len(abstract) > 300:
        add(findings, "WARNING", "ABSTRACT_LENGTH", f"摘要约{len(abstract)}字，建议人工核对篇幅。")

    quality = data.get("quality_assessment", {})
    if quality.get("status") not in {"review-draft", "incomplete-draft"}:
        add(
            findings,
            "WARNING",
            "DRAFT_STATUS",
            "quality_assessment.status建议使用review-draft或incomplete-draft。",
        )
    scores = quality.get("scores", {})
    for dimension, threshold in QUALITY_THRESHOLDS.items():
        item = scores.get(dimension)
        if not isinstance(item, dict) or not isinstance(item.get("score"), int):
            add(findings, "ERROR", "QUALITY_SCORE", f"缺少质量评分：{dimension}。")
            continue
        score = item["score"]
        if score < 1 or score > 5:
            add(findings, "ERROR", "QUALITY_RANGE", f"{dimension}评分超出1-5：{score}。")
        elif score < threshold:
            add(
                findings,
                "ERROR",
                "QUALITY_THRESHOLD",
                f"{dimension}评分{score}，低于交付阈值{threshold}。",
            )
        if not str(item.get("evidence", "")).strip():
            add(findings, "WARNING", "QUALITY_EVIDENCE", f"{dimension}评分缺少依据。")

    if source_analysis.get("contains_core_formulas"):
        formula_item = scores.get("formula_coverage", {})
        if formula_item.get("score", 0) < 4:
            add(findings, "ERROR", "FORMULA_SCORE", "存在核心公式时，formula_coverage必须至少为4。")
    if figures:
        figure_item = scores.get("figure_alignment", {})
        if figure_item.get("score", 0) < 4:
            add(findings, "ERROR", "FIGURE_SCORE", "存在附图时，figure_alignment必须至少为4。")

    return findings


def format_report(findings: list[Finding]) -> str:
    if not findings:
        return "PASS: 草稿通过结构、溯源和质量门槛检查。\n"
    lines = [f"{item.level}\t{item.code}\t{item.message}" for item in findings]
    errors = sum(item.level == "ERROR" for item in findings)
    warnings = sum(item.level == "WARNING" for item in findings)
    lines.extend(("", f"汇总: {errors} 个错误, {warnings} 个警告"))
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", type=Path, help="UTF-8 structured patent draft JSON")
    parser.add_argument("--report", type=Path, help="Write the validation report to a file")
    parser.add_argument("--json", action="store_true", help="Print findings as JSON")
    args = parser.parse_args()

    data = json.loads(args.draft.read_text(encoding="utf-8"))
    findings = validate(data)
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
