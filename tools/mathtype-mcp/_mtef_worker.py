# -*- coding: utf-8 -*-
"""Isolated MathPage.wll worker: MTEF bytes -> LaTeX, via stdin/stdout JSON.

Keeping MTXFormEqn in a short-lived process prevents MathType's in-process WLL
state from interfering after Word/MathType COM edits in the MCP server process.
"""
from __future__ import annotations

import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathtype_core import MathPageConverter


def main() -> None:
    data = json.loads(sys.stdin.read() or "{}")
    items = data.get("items") or []
    out = []
    conv = None
    init_err = None
    try:
        conv = MathPageConverter()
    except Exception as e:  # pragma: no cover
        init_err = repr(e)
    for b64 in items:
        if conv is None:
            out.append({"error": init_err or "MathPage init failed"})
            continue
        try:
            mtef = base64.b64decode(b64)
            out.append({"latex": conv.mtef_to_latex(mtef)})
        except Exception as e:
            out.append({"error": str(e)})
    sys.stdout.write(json.dumps({"results": out}, ensure_ascii=False))


if __name__ == "__main__":
    main()