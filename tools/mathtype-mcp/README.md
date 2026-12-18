# MathType Word MCP

让 agent 直接读取、替换、插入 Word（`.docx`）里的 MathType 公式（`Equation.DSMT4` OLE 对象），不用手敲或手工切换。

本工具作为 [`paper-to-cn-patent`](../../README.md) 专利撰写 skill 的配套工具一起开源；也可以单独作为通用 MathType Word MCP 使用。

## 能力

- **读取**：纯 Python 解析 `word/embeddings/oleObjectN.bin` 的 `Equation Native` 流，再用 MathType 自带 `MathPage.wll` 把 MTEF 转成 LaTeX；**读取不需要打开 Word**。
- **替换**：通过 Word COM 激活 MathType OLE 对象，用 `BlankEqn.doc` 生成全新 MathType 公式并设为指定 TeX（避免旧内容残留），保持原位置和段落不变。
- **插入**：按正文文字定位（默认插在其后）或文末新起一段插入 MathType 公式；支持行内 `$...$` / 行间 `\[...\]`。
- **批量**：`edit_equations` 在一次 Word 会话内完成多公式替换 + 插入，只保存一次。

## 环境要求

- Windows
- Microsoft Word
- MathType 7（自动从注册表 `Equation.DSMT4\CLSID` 查找安装目录，也可设置环境变量 `MATHTYPE_DIR`）
- Python 3.10+；依赖见 `requirements.txt`

```powershell
python -m pip install -r tools/mathtype-mcp/requirements.txt
```

## 启动（Streamable HTTP，推荐）

```powershell
powershell -ExecutionPolicy Bypass -File tools/mathtype-mcp/start_mcp.ps1 -Restart
```

启动后地址：`http://127.0.0.1:39410/mcp`。脚本按以下顺序寻找 Python：环境变量 `MATHTYPE_PYTHON` → `.venv\Scripts\python.exe` → `py -3` → `python`。

在支持自定义 MCP 的客户端中新建 HTTP 连接器，URL 填 `http://127.0.0.1:39410/mcp`。如果客户端只支持 STDIO，使用 `mcp_config.example.json` 的格式（把路径改成实际路径）。

## 工具

| 工具 | 作用 |
|---|---|
| `mathtype_environment()` | 检查 MathType / Word 环境 |
| `list_equations(docx_path, include_context=true, offset=1, limit=0)` | 列出所有 MathType 公式的编号、段落上下文、LaTeX |
| `get_equation(docx_path, index)` | 读取指定编号公式 |
| `replace_equations(docx_path, replacements, output_path=null, backup=false)` | 替换已有公式（编号不变） |
| `insert_equations(docx_path, insertions, output_path=null, backup=false)` | 插入新公式 |
| `edit_equations(docx_path, replacements, insertions, output_path=null, backup=false)` | 一次会话批量替换 + 插入 |

### 调用示例

替换第 1、2 个公式：

```json
{
  "docx_path": "D:\\Files\\Todo\\专利\\权利要求书.docx",
  "replacements": [
    {"index": 1, "latex": "a^2+b^2=c^2"},
    {"index": 2, "latex": "x_p + \\frac{a}{b}"}
  ],
  "output_path": "D:\\Files\\Todo\\专利\\权利要求书_new.docx",
  "backup": true
}
```

在“对抗样本”后面插入公式，并在文末追加一个行间公式：

```json
{
  "docx_path": "D:\\Files\\Todo\\专利\\权利要求书.docx",
  "insertions": [
    {"latex": "z^2", "search_text": "对抗样本", "position": "after", "occurrence": 1},
    {"latex": "\\sum_{i=1}^{n} x_i", "display": true}
  ]
}
```

## 注意

- **写操作前请先保存并关闭目标 Word 文档**，否则 Word 可能以只读方式打开导致失败。
- 写操作会启动 Word + MathType（隐藏窗口），实测约 **60–120 秒**（取决于公式数量和文档大小），给工具调用留足超时时间。
- 写操作支持 `.docx`；建议传 `output_path` 另存副本；`backup=true` 在原文件旁生成 `.bak_时间戳` 备份。
- `search_text` 按 `doc.Content.Text` 中第 `occurrence` 次出现定位（包含标题、正文）；重复出现时调整 `occurrence` 或换更精确的文本。
- 若 Word 识别的公式数量与 docx 解析数量不一致，工具会中止而不是冒险写错位置。
- 修改后 MathType 预览图（WMF）由 Word 在保存时重新生成；若在 Word 中看到旧预览，重新打开文档即可。
- 读取转换放在独立子进程执行，避免 MathPage.wll 状态在 Word COM 编辑后被污染；`MTXFormSetTranslator` 带重试以应对 MathType 退出时的瞬时占用。