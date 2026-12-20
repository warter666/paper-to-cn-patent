# -*- coding: utf-8 -*-
"""MathType MCP server for Word .docx files.

Run:
  python server.py                 # streamable HTTP on http://127.0.0.1:39410/mcp
  python server.py --stdio         # stdio mode (for MCP clients that launch a process)
  python server.py --port 39410

Tools:
  mathtype_environment()
  list_equations(docx_path)
  get_equation(docx_path, index)
  replace_equations(docx_path, replacements, output_path=None, backup=False)
  insert_equations(docx_path, insertions, output_path=None, backup=False)
  edit_equations(docx_path, replacements=None, insertions=None, output_path=None, backup=False)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

# make sure local imports work no matter the current directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import mathtype_core as core
from mcp.server.mcpserver import MCPServer

mcp = MCPServer(
    name="mathtype_word",
    instructions=(
        "读写 Word .docx 里的 MathType (Equation.DSMT4) 公式。"
        "先用 list_equations 获取公式编号(index)与 LaTeX；"
        "修改公式用 replace_equations/edit_equations；插入公式用 insert_equations。"
        "写操作会调用本机 Word + MathType，保存较慢（约 20-60 秒），请耐心等待，且操作前请确保目标文档已保存并关闭。"
    ),
)


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


@mcp.tool()
def mathtype_environment() -> str:
    """检查本机 MathType / Word 自动化环境是否可用。"""
    info: dict[str, Any] = {}
    try:
        conv = core.get_converter()
        info["mathtype_dir"] = conv.mt_dir
        info["mathpage_api_version"] = conv.api_version()
        info["blank_equation_doc"] = core.blank_equation_doc(conv.mt_dir)
    except Exception as e:
        info["mathtype_error"] = repr(e)
    try:
        info["python"] = sys.executable
        info["platform"] = sys.platform
        import comtypes  # noqa: F401
        import olefile  # noqa: F401
        info["deps_ok"] = True
    except Exception as e:
        info["deps_error"] = repr(e)
    try:
        import win32com.client  # noqa: F401
        info["pywin32"] = True
    except Exception:
        info["pywin32"] = False
    return _dumps(info)


@mcp.tool()
def list_equations(docx_path: str, include_context: bool = True, offset: int = 1, limit: int = 0) -> str:
    """列出 Word .docx 中的所有 MathType 公式及其 LaTeX。

    Args:
        docx_path: .docx 文件绝对路径（如 C:\\work\\patent\\claims.docx）。
        include_context: 是否返回每个公式所在段落的文字。
        offset: 起始公式编号（1-based，默认 1）。
        limit: 最多返回多少条；0 表示全部。
    Returns:
        JSON: {"docx_path", "count", "equations":[{"index", "paragraph_index",
        "paragraph_text", "latex", "display", "embedding"}]}
    """
    eqs = core.read_equations(docx_path)
    total = len(eqs)
    start = max(1, int(offset))
    end = total if int(limit) <= 0 else min(total, start - 1 + int(limit))
    items = []
    for it in eqs[start - 1 : end]:
        d = {
            "index": it["index"],
            "paragraph_index": it["paragraph_index"],
            "latex": it["latex"],
            "display": it["display"],
        }
        if include_context:
            d["paragraph_text"] = it["paragraph_text"]
        items.append(d)
    return _dumps({
        "docx_path": str(Path(docx_path).expanduser().resolve()),
        "count": total,
        "range": [start, end] if items else [],
        "equations": items,
    })


@mcp.tool()
def get_equation(docx_path: str, index: int) -> str:
    """按编号读取单个 MathType 公式（index 从 1 开始，来自 list_equations）。"""
    eqs = core.read_equations(docx_path)
    idx = int(index)
    if idx < 1 or idx > len(eqs):
        return _dumps({"error": f"公式编号越界：{idx}，共 {len(eqs)} 个公式"})
    return _dumps(eqs[idx - 1])


@mcp.tool()
def replace_equations(
    docx_path: str,
    replacements: list[dict[str, Any]],
    output_path: str | None = None,
    backup: bool = False,
) -> str:
    """替换一个或多个已有 MathType 公式的内容（保持编号不变）。

    Args:
        docx_path: 目标 .docx 路径。
        replacements: 列表，每项 {"index": 1, "latex": "x^2+\\\\frac{a}{b}"}；
            index 来自 list_equations；latex 可用不带定界符的 TeX，也接受 $...$/\\\\[...\\\\]。
            可选 "display": true/false；省略时沿用原公式的行内/行间属性。
        output_path: 若指定则另存为新文件（原文件不动），否则原地修改。
        backup: 原地修改时是否在旁生成 .bak_时间戳 备份文件。
    Returns:
        JSON 摘要。
    """
    if not isinstance(replacements, list) or not replacements:
        return _dumps({"ok": False, "error": "replacements 必须是非空列表"})
    try:
        res = core.edit_docx(
            docx_path, replacements=replacements, insertions=[],
            output_path=output_path, backup=backup,
        )
        return _dumps(res)
    except Exception as e:
        return _dumps({"ok": False, "error": str(e)})


@mcp.tool()
def insert_equations(
    docx_path: str,
    insertions: list[dict[str, Any]],
    output_path: str | None = None,
    backup: bool = False,
) -> str:
    """在 Word .docx 中插入新的 MathType 公式。

    Args:
        docx_path: 目标 .docx 路径。
        insertions: 列表，每项支持：
            {"latex": "x^2", "search_text": "在某段文字之后插入", "position": "after", "occurrence": 1, "display": false}
            - search_text 必填之一：在文档正文中搜索该文字，并在其前/后插入公式；
            - position: "after"（默认）或 "before"；
            - occurrence: 第几次出现（默认 1）；
            - search_text 省略时在文末新起一段插入；
            - display: true 使用 \\\\[...\\\\] 行间样式，false 使用 $...$ 行内样式（默认 false）。
        output_path: 若指定则另存为新文件（原文件不动），否则原地修改。
        backup: 原地修改时是否在旁生成 .bak_时间戳 备份文件。
    Returns:
        JSON 摘要。
    """
    if not isinstance(insertions, list) or not insertions:
        return _dumps({"ok": False, "error": "insertions 必须是非空列表"})
    try:
        res = core.edit_docx(
            docx_path, replacements=[], insertions=insertions,
            output_path=output_path, backup=backup,
        )
        return _dumps(res)
    except Exception as e:
        return _dumps({"ok": False, "error": str(e)})


@mcp.tool()
def edit_equations(
    docx_path: str,
    replacements: list[dict[str, Any]] | None = None,
    insertions: list[dict[str, Any]] | None = None,
    output_path: str | None = None,
    backup: bool = False,
) -> str:
    """在单个 Word 会话中一次性完成替换和插入（推荐批量修改时使用，只保存一次）。

    参数格式与 replace_equations / insert_equations 相同。
    先执行 replacements（公式编号不变），再执行 insertions。
    """
    try:
        res = core.edit_docx(
            docx_path, replacements=replacements or [], insertions=insertions or [],
            output_path=output_path, backup=backup,
        )
        return _dumps(res)
    except Exception as e:
        return _dumps({"ok": False, "error": str(e)})


def main() -> None:
    parser = argparse.ArgumentParser(description="MathType Word MCP server")
    parser.add_argument("--transport", choices=["streamable-http", "stdio"], default="streamable-http")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=39410)
    parser.add_argument("--stdio", action="store_true", help="等价于 --transport stdio")
    args = parser.parse_args()
    if args.stdio:
        args.transport = "stdio"
    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(
            transport="streamable-http",
            host=args.host,
            port=args.port,
            streamable_http_path="/mcp",
        )


if __name__ == "__main__":
    main()