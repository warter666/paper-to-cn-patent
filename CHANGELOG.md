# CHANGELOG

## 来源与独立

本仓库派生自 `https://github.com/snipp-zha/Paper-to-patent-Skill`（上游 v2.1.0）。
自本版起在本目录独立维护，不追踪上游 remote，也不再接受上游目录结构的约束。

与上游的差异：新增 `references/zh-drafting-craft.md`、`references/mathtype-word-formulas.md`、
`tools/mathtype-mcp/` 与 `CHANGELOG.md`；`SKILL.md`、`manifest.yaml`、
`cn-patent-drafting-guide.md`、`patent-figure-guide.md`、`validate_patent_draft.py`、
`test_validation.py`、`evals.json` 均有修改；`case/cross-modal-prompt-injection/`
为独立新增的真实案例。

## 2.3.0

### 新增

- `tools/mathtype-mcp/`：内置 MathType Word MCP，用于读写 `.docx` 中的 MathType
  `Equation.DSMT4` OLE 公式。
  - 读取：纯 Python 解析 OLE `Equation Native` 流，调用 MathType `MathPage.wll`
    将 MTEF 转为 LaTeX（读取不需要打开 Word）。
  - 写入：通过 Word COM 激活 MathType 对象，用 `BlankEqn.doc` 生成新公式并设置
    TeX，支持按编号替换、按正文锚点插入、文末插入，以及一次会话批量替换 + 插入。
  - 工具：`mathtype_environment`、`list_equations`、`get_equation`、
    `replace_equations`、`insert_equations`、`edit_equations`。
  - 支持 Streamable HTTP（默认 `http://127.0.0.1:39410/mcp`）与 STDIO。
- `references/mathtype-word-formulas.md`：在专利流程中使用 MathType MCP 的规则；
  明确已有 MathType 文档不得被静默转换为 Office Math。

### 修改

- `SKILL.md`：公式渲染规则改为默认 Office Math、用户已有/要求 MathType 时走
  `tools/mathtype-mcp`；新增 §5.2 与交付前 MathType 回读校验；版本 2.2.0 → 2.3.0。
- `manifest.yaml`：登记 `references/mathtype-word-formulas.md`；版本 2.2.0 → 2.3.0。
- `static/core/output-contract.md`、`static/core/workflow.md`、
  `references/draft-schema.md`：补充 MathType 公式输出与校验规则。
- `scripts/math_to_omml.py`：修复 `mover` 重音符号（如 `\bar`、`\hat`、`\tilde`）
  的 OMML 转换，并修正上标/下标节点生成逻辑。

## 2.2.0

来自一次真实的论文转专利改稿：一篇跨模态提示注入论文改写为中文发明专利，
权项、说明书、交底书、附图之间返工十余轮。本版把其中反复出现的错误固化为
规则和自动检查。

### 新增

- `references/zh-drafting-craft.md`：中文撰写工艺十条规则，每条含反例与正例。
  1. 术语一次定义，按方法角色定义（是什么、从哪来、用来干什么）；
  2. 步骤体系与编号唯一（权项、说明书、附图、实施例一致；小节标题为动作句）；
  3. 论文实验场景不得写成发明目的、技术问题或有益效果；
  4. 任务与概念按语义定义，且写清“区别 + 关系”，不只写差异；
  5. 参数给真值与出处，禁止“按实验设定取值”；
  6. 论文、代码、权项三方差异写入替代实施方式，不静默择一；
  7. 实施例二采用“引用 + 新增动作 + 效果归因”，不重复实施例一；
  8. 交底书与说明书术语、步骤号、式号同步，权项删除的特征同步删除；
  9. 附图内式号等于说明书正文式号，交付可编辑源而非仅位图；
  10. 交付前十二项一致性自检。

### 修改

- `SKILL.md`：新增 §5.1 “Chinese drafting register”，在写任何中文权项、说明书
  段落、实施例、术语定义前强制阅读新参考文件；§6 交付前增加十二项自检要点。
- `manifest.yaml`：登记新参考文件；版本 2.1.0 → 2.2.0。
- `references/cn-patent-drafting-guide.md`：新增“术语、编号与实施例”小节；
  §7 终审清单增加编号一致、单次定义、图内式号、效果段无场景前提、参数有出处、
  三方差异已记录六项。
- `references/patent-figure-guide.md`：新增“可编辑源与式号引用”小节，
  明确图内式号必须落在说明书编号集合内。

### 校验器

`scripts/validate_patent_draft.py` 新增六个检查码：

| 代码 | 级别 | 触发条件 |
| --- | --- | --- |
| `SCENE_PREMISE_IN_EFFECT` | ERROR | 技术问题或有益效果出现“文本不变”“仅扰动图像”等实验场景 |
| `VAGUE_PARAMETER` | ERROR | 出现“按实验设定取值”“视实验而定”类占位 |
| `BANNED_NARRATIVE` | WARNING | 技术问题、效果或摘要出现“攻击者/受害者/用户不知情/更符合实际” |
| `MIXED_STEP_NUMBERING` | WARNING | 权利要求混用 `S1`、`（1）`、`步骤1` 多种编号风格 |
| `DUPLICATE_DEFINITION` | WARNING | 同一术语被“本发明所称”重复定义 |
| `UNKNOWN_EQUATION_REF` | ERROR | 正文或附图引用了不存在的式号 |

检查只扫描正式可见文本，跳过 `source_map`、`source_location`、`evidence_ledger`
中的论文页码与引文，避免把论文式号误判为本文式号（该误判在试跑中实际出现过）。

### 测试与评估

- `tests/test_validation.py` 增至 11 项：新增 4 项针对上述规则的负向用例；
  `valid_draft()` 仍返回零 findings。
- `evals/evals.json` 增至 6 项：新增“实验场景不得写成优点 + 参数给真值”
  与“多轮改稿后全稿一致 + 交底书同步”两项。

### 未纳入本版

- 交底书（技术交底书）没有结构化 schema 与自动校验，目前只靠第 8 条规则约束。
- 附图仍由 `render_flowchart_svg.py` 生成 SVG；若发明人需要 PPT 原生形状改版，
  需另走本地 python-pptx 流程，本 skill 未内置该脚本。
