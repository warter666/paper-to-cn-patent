# MathType Word Formulas

本 skill 内置了 [`tools/mathtype-mcp`](../tools/mathtype-mcp/README.md)，用于读写 Word `.docx` 里的 MathType（`Equation.DSMT4`）公式。

## When to use it

- 用户提供的 Word 文稿中已有 MathType OLE 公式，或用户明确要求交付 MathType 公式，而不是 Office Math（OMML）。
- 修改现有 MathType `.docx` 时，**不要**擅自把整份文档重排为 OMML，也不要重新从 draft JSON 生成后覆盖原文件；应使用 MathType MCP 在原文件中替换/插入公式，保留原排版、编号和 OLE 对象。
- 全新生成的专利包默认仍由 `scripts/render_patent_docx.py` 渲染为原生可编辑 Office Math（见 `static/core/output-contract.md`）。只有用户明确要求 MathType 时，才用 MathType 流程生成/编辑。

## Workflow

1. 启动服务（需要 Windows + Word + MathType 7）：

   ```powershell
   powershell -ExecutionPolicy Bypass -File tools/mathtype-mcp/start_mcp.ps1 -Restart
   ```

   服务地址 `http://127.0.0.1:39410/mcp`。若 agent 环境使用 MCP 连接器，先按客户端说明连接该 HTTP MCP，或使用 `tools/mathtype-mcp/mcp_config.example.json` 的 STDIO 配置。

2. 修改前先确认用户已保存并关闭目标 Word 文档；优先使用 `output_path` 另存副本（`backup=true` 可再生成 `.bak_时间戳` 备份）：

   ```json
   {"docx_path": "C:\\work\\patent\\claims.docx", "output_path": "C:\\work\\patent\\claims_rev.docx", "backup": true}
   ```

3. 用 `list_equations(docx_path, include_context=true)` 获取每一条公式的：
   - `index`：按文档顺序从 1 开始的编号；
   - `paragraph_index` / `paragraph_text`：所在段落与上下文（用于确认改的是哪条公式）；
   - `latex`：MathType 回读出的 LaTeX；
   - `display`：行内/行间样式。

4. 用 `edit_equations` 在同一 Word 会话中一次完成批量修改：
   - `replacements`: `[{"index": 1, "latex": "..."}]`，按编号替换，原位置不变；省略 `display` 时沿用原公式样式；
   - `insertions`: `[{"latex": "...", "search_text": "正文锚点", "position": "after", "occurrence": 1, "display": false}]`；不写 `search_text` 时在文末新起一段插入；
   - 先做替换再做插入，避免插入导致后续公式编号偏移。

5. 修改后重新 `list_equations` 或 `get_equation` 回读校验，确认公式数量和 LaTeX 正确；提醒用户重新打开 Word 以刷新 MathType 预览图。

6. 如果当前 agent 无法通过 MCP 连接器调用，可直接用 Python 调用同一核心模块：

   ```python
   import sys
   sys.path.insert(0, "tools/mathtype-mcp")
   import mathtype_core as mt

   eqs = mt.read_equations("input.docx")
   mt.edit_docx(
       "input.docx",
       replacements=[{"index": 1, "latex": r"E = mc^2"}],
       insertions=[{"latex": r"\alpha", "search_text": "其中", "position": "after"}],
       output_path="output.docx",
       backup=True,
   )
   ```

## Formula authoring rules

- 仍然遵守本 skill 的公式覆盖要求：核心公式必须保留，每个符号在 `description`/正文中定义，写清公式执行的技术操作。
- 替换或插入的 LaTeX 由 MathType 写成真正的公式对象，不得把 `$...$` 或 `\[...\]` 作为可见纯文本留在 Word 中。
- 公式编号、正文引用与图内式号必须继续与 draft JSON / 权利要求 / 说明书一致；改动公式内容后同步检查 `validate_patent_draft.py` 和十二项自检。
- 只支持 `.docx`；写操作要求本机安装 Word 和 MathType，单次调用可能耗时 60–120 秒，应留足超时。
- 若工具报「Word 中识别到的公式数量与 docx 解析数量不一致」，说明文档含受保护内容、文本框公式或非标准结构，应停止并报告，不要绕过检查强行改写。

## Limits

- 读取公式通常不需要 Word；替换/插入需要 Word COM + MathType COM，并在结束时关闭隐藏 Word 进程。
- 不能把 MathType 公式转换为 OMML，也不能把 OMML 公式转换为 MathType；两种公式体系不要在同一文档中静默混用。
- `search_text` 定位基于 Word 主文档正文文本，重复锚点用 `occurrence` 选择第几次出现，或改用更长且唯一的锚点。