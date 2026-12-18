# -*- coding: utf-8 -*-
"""MathType <-> Word (.docx) helpers.

Reading  : pure Python + MathType's own MathPage.wll (MTEF -> LaTeX), no Word needed.
Writing  : Word COM (open a copy / the file), insert MathType's BlankEqn.doc, set TeX
           through MathPage.wll (MTSetEqnFromLangStr), then save.
"""
from __future__ import annotations

import base64
import ctypes
import io
import json
import os
import posixpath
import shutil
import struct
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import olefile
from lxml import etree

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

# mtlangTEX_INPUT
MTLANG_TEX = 1
# MTXFormEqn constants
MTXFM_LOCAL = -3
MTXFM_MTEF = 4
MTXFM_TEXT = 7

_MT_LOCK = threading.RLock()
_EDIT_LOCK = threading.Lock()
_CONVERTER: "MathPageConverter | None" = None


# --------------------------------------------------------------------------
# MathType installation discovery
# --------------------------------------------------------------------------
def _dir_from_local_server() -> str | None:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Equation.DSMT4\CLSID") as k:
            clsid = winreg.QueryValueEx(k, "")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32") as k:
            cmd = winreg.QueryValueEx(k, "")[0]
        cmd = cmd.strip()
        if cmd.startswith('"'):
            exe = cmd[1 : cmd.find('"', 1)]
        else:
            exe = cmd.split(" ")[0]
        if os.path.exists(exe):
            return os.path.dirname(exe)
    except Exception:
        pass
    return None


def find_mathtype_dir() -> str:
    """Locate the MathType installation directory."""
    candidates: list[str] = []
    env = os.environ.get("MATHTYPE_DIR")
    if env:
        candidates.append(env)
    reg_dir = _dir_from_local_server()
    if reg_dir:
        candidates.append(reg_dir)
    candidates += [
        r"C:\Program Files (x86)\MathType",
        r"C:\Program Files\MathType",
        r"C:\Program Files (x86)\Design Science\MathType",
        r"C:\Program Files\Design Science\MathType",
    ]
    for c in candidates:
        wll = _wll_path(c)
        if wll and os.path.isfile(wll):
            return os.path.abspath(c)
    raise FileNotFoundError(
        "未找到 MathType 安装目录（MathPage.wll）。可设置环境变量 MATHTYPE_DIR 指向 MathType 目录。"
    )


def _wll_path(mt_dir: str) -> str:
    bits = "64" if ctypes.sizeof(ctypes.c_void_p) == 8 else "32"
    p = os.path.join(mt_dir, "MathPage", bits, "MathPage.wll")
    if os.path.isfile(p):
        return p
    p2 = os.path.join(mt_dir, "MathPage", "MathPage.wll")
    return p2 if os.path.isfile(p2) else ""


def blank_equation_doc(mt_dir: str | None = None) -> str:
    mt_dir = mt_dir or find_mathtype_dir()
    p = os.path.join(mt_dir, "Office Support", "BlankEqn.doc")
    if not os.path.isfile(p):
        raise FileNotFoundError(f"未找到 MathType 空白公式模板：{p}")
    return p


# --------------------------------------------------------------------------
# MathPage.wll (MathType API) wrapper
# --------------------------------------------------------------------------
class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _DIMS(ctypes.Structure):
    _fields_ = [("baseline", ctypes.c_short), ("bounds", _RECT)]


class MathPageConverter:
    """Thin ctypes wrapper around MathType's MathPage.wll API."""

    def __init__(self, mt_dir: str | None = None):
        self.mt_dir = mt_dir or find_mathtype_dir()
        self._dll_dirs: list[Any] = []
        for sub in (os.path.join("System"), os.path.join("System", "64"),
                    os.path.join("System", "32"), os.path.join("MathPage", "64"),
                    os.path.join("MathPage", "32")):
            d = os.path.join(self.mt_dir, sub)
            if os.path.isdir(d):
                try:
                    self._dll_dirs.append(os.add_dll_directory(d))
                except Exception:
                    pass
        wll = _wll_path(self.mt_dir)
        if not wll:
            raise FileNotFoundError("MathPage.wll not found")
        self.lib = ctypes.CDLL(wll)
        self._bind()

    def _bind(self) -> None:
        L = self.lib
        L.MTInitAPI.argtypes = [ctypes.c_short, ctypes.c_short]
        L.MTInitAPI.restype = ctypes.c_long
        L.MTAPIVersion.argtypes = [ctypes.c_int]
        L.MTAPIVersion.restype = ctypes.c_long
        L.MTXFormReset.argtypes = []
        L.MTXFormReset.restype = ctypes.c_long
        L.MTXFormSetTranslator.argtypes = [ctypes.c_short, ctypes.c_char_p]
        L.MTXFormSetTranslator.restype = ctypes.c_long
        L.MTXFormEqn.argtypes = [
            ctypes.c_short, ctypes.c_short, ctypes.c_void_p, ctypes.c_long,
            ctypes.c_short, ctypes.c_short, ctypes.c_void_p, ctypes.c_long,
            ctypes.c_char_p, ctypes.POINTER(_DIMS),
        ]
        L.MTXFormEqn.restype = ctypes.c_long
        L.MTXFormGetStatus.argtypes = [ctypes.c_int]
        L.MTXFormGetStatus.restype = ctypes.c_long
        L.MTSetEqnFromLangStr.argtypes = [
            ctypes.c_void_p, ctypes.c_short, ctypes.c_void_p, ctypes.c_long,
        ]
        L.MTSetEqnFromLangStr.restype = ctypes.c_long
        L.MTGetLangStrFromEqn.argtypes = [
            ctypes.c_void_p, ctypes.c_short, ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_long),
        ]
        L.MTGetLangStrFromEqn.restype = ctypes.c_long
        L.MTCloseOleObject.argtypes = [ctypes.c_long, ctypes.c_void_p]
        L.MTCloseOleObject.restype = ctypes.c_long

        with _MT_LOCK:
            L.MTInitAPI(0, 10000)

    # ---- MTEF -> LaTeX (no Word needed) ----
    def mtef_to_latex(self, mtef: bytes) -> str:
        if not mtef:
            raise ValueError("empty MTEF data")
        with _MT_LOCK:
            L = self.lib
            last = 0
            for _ in range(20):
                L.MTXFormReset()
                last = L.MTXFormSetTranslator(0, b"LaTeX.tdl")
                if last == 0:
                    break
                time.sleep(0.3)
            if last != 0:
                raise RuntimeError(f"MTXFormSetTranslator(LaTeX.tdl) failed: {last}")
            size = 262144
            src_buf = ctypes.create_string_buffer(mtef, len(mtef))
            for _ in range(3):
                out = ctypes.create_string_buffer(size)
                dims = _DIMS()
                st = 0
                for _try in range(8):
                    st = L.MTXFormEqn(
                        MTXFM_LOCAL, MTXFM_MTEF, ctypes.cast(src_buf, ctypes.c_void_p),
                        len(mtef), MTXFM_LOCAL, MTXFM_TEXT,
                        ctypes.cast(out, ctypes.c_void_p), size, b" ", ctypes.byref(dims),
                    )
                    if st == 0:
                        break
                    time.sleep(0.2)
                if st != 0:
                    raise RuntimeError(f"MTXFormEqn(MTEF->TeX) failed: {st}")
                actual = L.MTXFormGetStatus(-1)
                if actual > size:
                    size = actual + 1024
                    continue
                raw = out.raw[: actual if actual > 0 else len(out.raw)]
                raw = raw.split(b"\x00", 1)[0]
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    text = raw.decode("gbk", "replace")
                return text.strip()
            raise RuntimeError("MTXFormEqn output too large")

    # ---- TeX <-> MathType equation object ----
    def set_tex(self, ole_ptr: int, tex: str) -> int:
        """Call MTSetEqnFromLangStr(myObj, mtlangTEX_INPUT, ...). Returns status code."""
        with _MT_LOCK:
            buf = ctypes.create_unicode_buffer(tex)
            wlen = len(tex.encode("utf-16-le")) // 2
            return int(self.lib.MTSetEqnFromLangStr(
                ctypes.c_void_p(ole_ptr), MTLANG_TEX,
                ctypes.cast(buf, ctypes.c_void_p), wlen,
            ))

    def get_tex(self, ole_ptr: int) -> str:
        with _MT_LOCK:
            L = self.lib
            ln = ctypes.c_long(0)
            r = L.MTGetLangStrFromEqn(ctypes.c_void_p(ole_ptr), MTLANG_TEX, None, ctypes.byref(ln))
            if r != 0 or ln.value <= 0:
                return ""
            buf = ctypes.create_string_buffer(ln.value + 16)
            ln2 = ctypes.c_long(ln.value)
            r = L.MTGetLangStrFromEqn(
                ctypes.c_void_p(ole_ptr), MTLANG_TEX,
                ctypes.cast(buf, ctypes.c_void_p), ctypes.byref(ln2),
            )
            if r != 0:
                return ""
            raw = buf.raw[: max(ln2.value, ln.value)]
            raw = raw.split(b"\x00", 1)[0]
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                return raw.decode("gbk", "replace")

    def close_object(self, ole_ptr: int) -> int:
        with _MT_LOCK:
            return int(self.lib.MTCloseOleObject(1, ctypes.c_void_p(ole_ptr)))

    def api_version(self) -> int:
        with _MT_LOCK:
            return int(self.lib.MTAPIVersion(0))


def get_converter() -> MathPageConverter:
    global _CONVERTER
    with _MT_LOCK:
        if _CONVERTER is None:
            _CONVERTER = MathPageConverter()
        return _CONVERTER


# --------------------------------------------------------------------------
# DOCX reading
# --------------------------------------------------------------------------
def _local(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    try:
        return etree.QName(tag).localname
    except Exception:
        return str(tag).split("}")[-1]


def _paragraph_text(p_el: Any) -> str:
    parts: list[str] = []
    for el in p_el.iter():
        ln = _local(el.tag)
        if ln == "t" and el.text:
            parts.append(el.text)
        elif ln == "tab":
            parts.append("\t")
        elif ln in ("br", "cr"):
            parts.append("\n")
    return "".join(parts)


def _extract_mtef_from_ole(ole_bytes: bytes) -> bytes:
    ole = olefile.OleFileIO(io.BytesIO(ole_bytes))
    streams = [s for s in ole.listdir() if s and s[-1].lower() == "equation native"]
    if not streams:
        raise ValueError("OLE 对象中没有 Equation Native 流（可能不是 MathType 公式）")
    raw = ole.openstream(streams[0]).read()
    if len(raw) >= 4:
        hdr = struct.unpack("<I", raw[:4])[0]
        if 4 <= hdr < len(raw) and raw[hdr] == 5:
            return raw[hdr:]
    idx = raw.find(b"\x05\x01\x00\x07\x07DSMT")
    if idx >= 0:
        return raw[idx:]
    if len(raw) > 28:
        return raw[28:]
    return raw


def _resolve_target(target: str) -> str:
    target = target.replace("\\", "/")
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join("word", target))


def _mtef_to_latex_batch(mtefs: list[bytes]) -> list[dict[str, str]]:
    """Convert MTEF bytes to LaTeX in a fresh Python subprocess."""
    if not mtefs:
        return []
    worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_mtef_worker.py")
    payload = json.dumps(
        {"items": [base64.b64encode(m).decode("ascii") for m in mtefs]}
    ).encode("utf-8")
    proc = subprocess.run(
        [sys.executable, worker],
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=180,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", "replace")[-500:]
        return [{"error": f"MathPage 转换进程失败（{proc.returncode}）：{err}"}] * len(mtefs)
    try:
        data = json.loads(proc.stdout.decode("utf-8", "replace"))
        results = data.get("results") or []
        if len(results) != len(mtefs):
            return [{"error": "MathPage 转换进程返回数量不一致"}] * len(mtefs)
        return results
    except Exception as e:
        return [{"error": f"MathPage 转换结果解析失败：{e}"}] * len(mtefs)


def read_equations(docx_path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    """Return MathType equations of document.xml in document order.

    Each item: index (1-based), paragraph_index (1-based), paragraph_text, latex,
    display, embedding (word/embeddings/xxx.bin).
    """
    path = Path(docx_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"文件不存在：{path}")
    if path.suffix.lower() not in (".docx", ".docm", ".dotx", ".dotm"):
        raise ValueError("目前只支持 .docx（Word 的 MathType 公式 docx 文档）")
    with zipfile.ZipFile(path) as z:
        try:
            doc_xml = z.read("word/document.xml")
        except KeyError as e:
            raise ValueError(f"不是有效的 Word 文档：{path}") from e
        root = etree.fromstring(doc_xml)
        rels: dict[str, str] = {}
        try:
            rel_root = etree.fromstring(z.read("word/_rels/document.xml.rels"))
            for rel in rel_root:
                if _local(rel.tag) == "Relationship":
                    rid = rel.get("Id")
                    tgt = rel.get("Target")
                    if rid and tgt:
                        rels[rid] = tgt
        except KeyError:
            pass

        paras = [el for el in root.iter() if _local(el.tag) == "p"]
        pindex = {id(p): i + 1 for i, p in enumerate(paras)}

        out: list[dict[str, Any]] = []
        for el in root.iter():
            if _local(el.tag) != "object":
                continue
            ole_el = None
            for d in el.iter():
                if _local(d.tag) == "OLEObject":
                    prog = d.get("ProgID") or ""
                    if prog.startswith("Equation.DSMT"):
                        ole_el = d
                        break
            if ole_el is None:
                continue
            rid = (ole_el.get(f"{{{R_NS}}}id") or ole_el.get("r:id")
                   or ole_el.get("id"))
            if not rid or rid not in rels:
                continue
            member = _resolve_target(rels[rid])
            try:
                ole_bytes = z.read(member)
            except KeyError:
                # 有些生成器把嵌入对象放到了别的位置：按文件名回退搜索
                base = os.path.basename(member)
                cands = [n for n in z.namelist() if n.endswith("/" + base)]
                if not cands:
                    continue
                member = cands[0]
                ole_bytes = z.read(member)
            mtef: bytes | None = None
            error: str | None = None
            try:
                mtef = _extract_mtef_from_ole(ole_bytes)
            except Exception as exc:
                error = str(exc)
            anc = el.getparent()
            while anc is not None and _local(anc.tag) != "p":
                anc = anc.getparent()
            ptext = _paragraph_text(anc).strip() if anc is not None else ""
            if len(ptext) > 500:
                ptext = ptext[:500] + "…"
            out.append({
                "index": len(out) + 1,
                "paragraph_index": pindex.get(id(anc)) if anc is not None else None,
                "paragraph_text": ptext,
                "latex": "",
                "display": False,
                "embedding": member,
                "prog_id": ole_el.get("ProgID") or "",
                "_mtef": mtef,
                "_error": error,
            })
    # Convert all MTEF payloads in one isolated worker process.
    indices = [i for i, it in enumerate(out) if it.get("_mtef") is not None]
    results = _mtef_to_latex_batch([out[i]["_mtef"] for i in indices])
    res_map = {idx: r for idx, r in zip(indices, results)}
    for i, it in enumerate(out):
        if it.get("_mtef") is not None:
            r = res_map.get(i) or {"error": "unknown"}
            if "latex" in r:
                it["latex"] = r["latex"]
                it["display"] = str(r["latex"]).lstrip().startswith("\\[")
            else:
                it["latex"] = f"[解析失败: {r.get('error')}]"
        else:
            it["latex"] = f"[解析失败: {it.get('_error')}]"
        it.pop("_mtef", None)
        it.pop("_error", None)
    return out


# --------------------------------------------------------------------------
# TeX normalisation
# --------------------------------------------------------------------------
def normalize_tex_input(latex: str, display: bool | None = None) -> str:
    """Wrap TeX with the delimiters MathType uses to decide inline / display mode."""
    s = (latex or "").strip()
    if not s:
        raise ValueError("latex 不能为空")
    inner = s
    detected: bool | None = None
    if s.startswith("$$") and s.endswith("$$") and len(s) >= 4:
        inner, detected = s[2:-2], True
    elif s.startswith("\\[") and s.endswith("\\]") and len(s) >= 4:
        inner, detected = s[2:-2], True
    elif s.startswith("\\(") and s.endswith("\\)") and len(s) >= 4:
        inner, detected = s[2:-2], False
    elif s.startswith("$") and s.endswith("$") and len(s) >= 2:
        inner, detected = s[1:-1], False
    if display is None:
        display = detected if detected is not None else False
    inner = inner.strip()
    return ("\\[" + inner + "\\]") if display else ("$" + inner + "$")


# --------------------------------------------------------------------------
# Word COM editing
# --------------------------------------------------------------------------
def _get_mt_shapes(doc: Any) -> list[Any]:
    shapes: list[Any] = []
    n = int(doc.InlineShapes.Count)
    for i in range(1, n + 1):
        try:
            sh = doc.InlineShapes(i)
            # wdInlineShapeEmbeddedOLEObject = 1
            if int(sh.Type) != 1:
                continue
            try:
                prog = sh.OLEFormat.ProgID or ""
            except Exception:
                continue
            if prog.startswith("Equation.DSMT"):
                shapes.append(sh)
        except Exception:
            continue
    return shapes


def _delete_blank_bookmark(doc: Any) -> None:
    try:
        if doc.Bookmarks.Exists("MTBlankEqn"):
            doc.Bookmarks("MTBlankEqn").Delete()
    except Exception:
        pass


def _find_inserted_shape(doc: Any, anchor: int) -> Any | None:
    """Find the MathType shape whose range contains/near `anchor`."""
    best = None  # (score, shape)
    for sh in _get_mt_shapes(doc):
        try:
            st = int(sh.Range.Start)
            en = int(sh.Range.End)
        except Exception:
            continue
        if st - 3 <= anchor <= en + 3:
            score = abs(st - anchor)
        elif abs(st - anchor) <= 40:
            score = abs(st - anchor) + 100
        else:
            continue
        if best is None or score < best[0]:
            best = (score, sh)
    return best[1] if best else None


def _fill_shape(conv: MathPageConverter, sh: Any, tex_input: str) -> None:
    # Activate (opens MathType server / OLE object), like Word's MathType macro does.
    sh.OLEFormat.DoVerb(2)
    time.sleep(0.05)
    obj = None
    last_err = None
    for _ in range(5):
        try:
            obj = sh.OLEFormat.Object
            break
        except Exception as e:  # sometimes not ready immediately after DoVerb
            last_err = e
            time.sleep(0.3)
    if obj is None:
        raise RuntimeError(f"无法获取 MathType 公式对象：{last_err}")
    com_obj = getattr(obj, "_comobj", None)
    if com_obj is None:
        raise RuntimeError("MathType 对象缺少 COM 指针")
    ptr = int(ctypes.cast(com_obj, ctypes.c_void_p).value)
    try:
        stat = conv.set_tex(ptr, tex_input)
        if stat != 0:
            raise RuntimeError(f"MathType 设置 TeX 失败（错误码 {stat}）")
    finally:
        try:
            conv.close_object(ptr)
        except Exception:
            pass


def _replace_shape_in_doc(doc: Any, conv: MathPageConverter, sh: Any,
                          tex_input: str, blank_doc: str) -> None:
    start = int(sh.Range.Start)
    sh.Range.Delete()
    r = doc.Range(start, start)
    _delete_blank_bookmark(doc)
    r.InsertFile(blank_doc, "MTBlankEqn")
    anchor = start
    try:
        if doc.Bookmarks.Exists("MTBlankEqn"):
            anchor = int(doc.Bookmarks("MTBlankEqn").Range.Start)
    except Exception:
        pass
    new_sh = _find_inserted_shape(doc, anchor)
    if new_sh is None:
        raise RuntimeError("插入空白 MathType 公式后未能定位到新对象")
    _fill_shape(conv, new_sh, tex_input)
    _delete_blank_bookmark(doc)


def _insert_shape_in_doc(doc: Any, conv: MathPageConverter, tex_input: str,
                         blank_doc: str, point: int) -> None:
    r = doc.Range(point, point)
    _delete_blank_bookmark(doc)
    r.InsertFile(blank_doc, "MTBlankEqn")
    anchor = point
    try:
        if doc.Bookmarks.Exists("MTBlankEqn"):
            anchor = int(doc.Bookmarks("MTBlankEqn").Range.Start)
    except Exception:
        pass
    new_sh = _find_inserted_shape(doc, anchor)
    if new_sh is None:
        raise RuntimeError("插入空白 MathType 公式后未能定位到新对象")
    _fill_shape(conv, new_sh, tex_input)
    _delete_blank_bookmark(doc)


def _locate_search_text(doc: Any, search_text: str, occurrence: int) -> int:
    if not search_text:
        raise ValueError("search_text 不能为空")
    txt = doc.Content.Text
    pos = -1
    start = 0
    for _ in range(max(1, int(occurrence))):
        pos = txt.find(search_text, start)
        if pos < 0:
            raise ValueError(f"文档正文中找不到文本：{search_text!r}（第 {occurrence} 次）")
        start = pos + 1
    return pos


def _explicit_display(latex: Any) -> bool | None:
    s = str(latex or "").strip()
    if s.startswith("$$") or s.startswith("\\["):
        return True
    if s.startswith("$") or s.startswith("\\("):
        return False
    return None


def edit_docx(
    docx_path: str | os.PathLike[str],
    replacements: list[dict[str, Any]] | None = None,
    insertions: list[dict[str, Any]] | None = None,
    output_path: str | os.PathLike[str] | None = None,
    backup: bool = False,
) -> dict[str, Any]:
    """Serialize Word automation calls so two edits never collide."""
    with _EDIT_LOCK:
        return _edit_docx_unlocked(
            docx_path, replacements=replacements, insertions=insertions,
            output_path=output_path, backup=backup,
        )


def _edit_docx_unlocked(
    docx_path: str | os.PathLike[str],
    replacements: list[dict[str, Any]] | None = None,
    insertions: list[dict[str, Any]] | None = None,
    output_path: str | os.PathLike[str] | None = None,
    backup: bool = False,
) -> dict[str, Any]:
    """Replace and/or insert MathType equations inside a .docx using Word + MathType.

    replacements: [{"index": 1, "latex": "...", "display": optional bool}]
    insertions:   [{"latex": "...", "search_text": optional str, "occurrence": 1,
                    "position": "after"|"before", "display": false}]
                  search_text 省略时在文末新起一段插入。
    output_path: 省略则原地修改；指定则复制保存到新文件（原文件不动）。
    backup: 原地修改时，在文件旁生成 .bak_时间戳 备份。
    """
    replacements = replacements or []
    insertions = insertions or []

    src = Path(docx_path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"文件不存在：{src}")
    if src.suffix.lower() not in (".docx", ".docm", ".dotx", ".dotm"):
        raise ValueError("目前只支持 .docx")

    if output_path:
        work = Path(output_path).expanduser().resolve()
        if work != src:
            work.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, work)
    else:
        work = src
        if backup:
            stamp = time.strftime("%Y%m%d_%H%M%S")
            bak = src.with_name(src.stem + f".bak_{stamp}" + src.suffix)
            shutil.copyfile(src, bak)

    original = read_equations(src)
    orig_count = len(original)

    # Validate replacements before opening Word
    valid_replacements: list[dict[str, Any]] = []
    seen_idx: set[int] = set()
    for rep in replacements:
        idx = int(rep["index"])
        if idx < 1 or idx > orig_count:
            raise ValueError(f"公式编号越界：{idx}（共 {orig_count} 个公式）")
        if idx in seen_idx:
            raise ValueError(f"重复的公式编号：{idx}")
        seen_idx.add(idx)
        ds = rep.get("display")
        if ds is None:
            explicit = _explicit_display(rep.get("latex"))
            ds = explicit if explicit is not None else bool(original[idx - 1]["display"])
        tex_input = normalize_tex_input(rep["latex"], bool(ds))
        valid_replacements.append({"index": idx, "tex_input": tex_input, "display": bool(ds)})

    valid_insertions: list[dict[str, Any]] = []
    for ins in insertions:
        display = ins.get("display")
        if display is None:
            explicit = _explicit_display(ins.get("latex"))
            display = explicit if explicit is not None else False
        display = bool(display)
        tex_input = normalize_tex_input(ins["latex"], display)
        valid_insertions.append({
            "tex_input": tex_input,
            "display": display,
            "search_text": ins.get("search_text"),
            "occurrence": int(ins.get("occurrence", 1) or 1),
            "position": (ins.get("position") or "after").lower(),
        })

    import comtypes.client  # imported lazily; not needed for read-only tools

    conv = get_converter()
    blank_doc = blank_equation_doc(conv.mt_dir)

    word = None
    doc = None
    save_started = False
    try:
        word = comtypes.client.CreateObject("Word.Application", dynamic=True)
        word.Visible = False
        word.DisplayAlerts = 0
        try:
            word.ScreenUpdating = False
        except Exception:
            pass
        doc = word.Documents.Open(str(work))
        if bool(doc.ReadOnly):
            raise RuntimeError("文档以只读方式打开（可能正在 Word 中被占用），请先关闭后重试")
        try:
            doc.TrackRevisions = False
        except Exception:
            pass

        shapes = _get_mt_shapes(doc)
        if len(shapes) != orig_count:
            raise RuntimeError(
                f"Word 中识别到 {len(shapes)} 个 MathType 公式，而 docx 解析到 {orig_count} 个，"
                "为避免改错公式已中止。请确认文档未受保护、没有特殊文本框公式。"
            )

        # 1) replacements first (count stays the same, indices stay stable)
        for rep in sorted(valid_replacements, key=lambda x: x["index"]):
            shapes = _get_mt_shapes(doc)
            if len(shapes) != orig_count:
                raise RuntimeError("替换过程中公式数量发生变化，已中止")
            sh = shapes[rep["index"] - 1]
            _replace_shape_in_doc(doc, conv, sh, rep["tex_input"], blank_doc)

        # 2) insertions
        for ins in valid_insertions:
            search_text = ins.get("search_text")
            if search_text:
                pos = _locate_search_text(doc, search_text, ins["occurrence"])
                point = pos if ins["position"] == "before" else pos + len(search_text)
            else:
                end = int(doc.Content.End) - 1
                r_end = doc.Range(end, end)
                r_end.InsertAfter("\r")
                point = end + 1
            _insert_shape_in_doc(doc, conv, ins["tex_input"], blank_doc, point)

        save_started = True
        doc.Save()
        try:
            doc.Close(0)
        except Exception:
            pass
        doc = None
        try:
            word.Quit()
        except Exception:
            pass
        word = None
    except Exception:
        if doc is not None:
            try:
                if not save_started:
                    doc.Close(0)
                else:
                    doc.Close(0)
            except Exception:
                pass
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass
        raise

    after = read_equations(work)
    result = {
        "ok": True,
        "docx_path": str(work),
        "original_equation_count": orig_count,
        "equation_count": len(after),
        "replaced": [r["index"] for r in valid_replacements],
        "inserted_count": len(valid_insertions),
        "message": "已保存。修改预览图/排版可能需要重新打开 Word 文档后查看。",
    }
    return result