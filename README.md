# paper-to-cn-patent

把论文、技术报告、源码、附图或研究手稿转换为**有证据链、可追溯的中文发明专利草稿**的 Agent Skill。它不只生成一段专利文案，而是按固定工作流产出可校验的结构化草稿、独立审查记录以及可直接交付的 DOCX 文件（权利要求书、说明书、说明书摘要、摘要附图）。

本仓库派生自 [`snipp-zha/Paper-to-patent-Skill`](https://github.com/snipp-zha/Paper-to-patent-Skill)（上游 v2.1.0），并持续加入真实专利改写中的规则与工具。

## 核心能力

- **证据驱动**：每个素材中的技术特征映射到稳定的源 ID（`P` 文本 / `E` 公式 / `F` 附图 / `C` 代码与补充材料），限制 `unsupported` 内容进入正式权利要求。
- **阶段门控**：从 intake、source map、technical inventory、evidence ledger、claim strategy、claims 到 specification、figures、embodiment 逐阶段产物落盘，前序未过门不进入下一阶段。
- **独立审查**：草稿须经过独立的 source-grounded reviewer 审查，writer 逐条响应（`accepted` / `rejected-with-evidence` / `needs-inventor-confirmation`），并保留不可变轮次快照。
- **中文撰写工艺**：`references/zh-drafting-craft.md` 将术语定义、编号一致、实验场景不得写成发明目的、参数给真值、实施例表达等写成强制规则。
- **公式可编辑**：默认把 `draft.json` 中的 LaTeX 渲染为 Word 原生可编辑 Office Math（OMML）；若目标文档已有 MathType 公式或用户要求 MathType，则使用内置的 **MathType Word MCP** 读写 `.docx` 中的 MathType（`Equation.DSMT4`）对象。
- **自动校验**：`validate_patent_draft.py`、`validate_review_cycle.py`、`audit_claims.py` 等脚本检查权项、公式、来源映射、评审循环与一致性。

## 目录结构

```text
.
├── SKILL.md                  # Agent 路由入口
├── manifest.yaml             # 轴（source_format/task_mode/invention_type）、按需加载文件
├── references/               # 撰写指南、schema、MathType 公式流程等
├── static/                   # 阶段工作流、输出契约、类型片段
├── scripts/                  # 渲染、校验、构建、附图生成等脚本
├── tests/                    # 单元测试
├── evals/                    # 评估用例
└── tools/
    └── mathtype-mcp/         # 内置 MathType Word MCP（读写 .docx 中的 MathType 公式）
```

## 快速开始

### 1. 安装 Python 依赖

```bash
python -m pip install -r requirements.txt
```

`scripts/render_patent_docx.py` 需要 `latex2mathml` 将 LaTeX 转为可编辑的 Office Math；缺少依赖时会明确报错，不会退化为纯文本 LaTeX。

### 2. 作为 Skill 使用

将本目录放到你的 Agent Skill 搜索路径（例如 `~/.agents/skills/paper-to-cn-patent`），或直接把 `SKILL.md` 的内容交给支持 Skill 的 Agent。`SKILL.md` 是入口，`manifest.yaml` 给出按需加载的参考文件。

典型流程：

```bash
python scripts/validate_patent_draft.py work/06-draft.json
python scripts/validate_review_cycle.py work/review-cycle.json
python scripts/build_patent_package.py work/06-draft.json --output-dir outputs --prefix patent
```

### 3. MathType 公式支持（可选）

仓库内置 `tools/mathtype-mcp/`，用于读取、替换、插入已有 Word `.docx` 中的 MathType 公式。适用于“Word 里已有手敲 MathType 公式，需要 agent 定位并修改”的场景。

环境要求：Windows、Microsoft Word、MathType 7、Python 3.10+。

```powershell
python -m pip install -r tools/mathtype-mcp/requirements.txt
powershell -ExecutionPolicy Bypass -File tools/mathtype-mcp/start_mcp.ps1 -Restart
```

- 服务默认地址：`http://127.0.0.1:39410/mcp`（Streamable HTTP；也支持 `--stdio`）。
- 将 HTTP 地址添加到支持自定义 MCP 的客户端，或参考 `tools/mathtype-mcp/mcp_config.example.json` 配置 STDIO。
- MCP 工具：`mathtype_environment`、`list_equations`、`get_equation`、`replace_equations`、`insert_equations`、`edit_equations`。
- 读取公式使用纯 Python + MathType `MathPage.wll`，无需启动 Word；写操作通过 Word COM + MathType COM 完成，单次约 60–120 秒，建议先关闭目标 Word 文档并传入 `output_path` 另存。
- 在专利流程中的使用规则见 `references/mathtype-word-formulas.md`。

详情见 [`tools/mathtype-mcp/README.md`](tools/mathtype-mcp/README.md)。

## 测试

```bash
python -m pytest tests
```

## 与上游的差异

- 新增中文撰写工艺参考 `references/zh-drafting-craft.md` 与其约束的校验规则；
- 新增 MathType Word MCP 与 `references/mathtype-word-formulas.md`；
- 修复 `scripts/math_to_omml.py` 中 `\bar` / `\hat` / `\tilde` 等重音符号的 OMML 转换，以及上下标节点生成逻辑。

## 许可与致谢

本项目基于 [`snipp-zha/Paper-to-patent-Skill`](https://github.com/snipp-zha/Paper-to-patent-Skill)（v2.1.0）派生，遵循 MIT License；详见 [`LICENSE`](LICENSE)。

本工具生成的是专利草稿和校验辅助结果，不构成可专利性意见、侵权分析或递交保证；正式申请前请由发明人及具备资质的专利代理师复核。