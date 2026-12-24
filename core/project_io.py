"""Portable .bookproj project save/load (ZIP bundle with project.json + embedded assets)."""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from core.model import (
    Block,
    BlockSettings,
    BookDocument,
    BookMeta,
    Chapter,
    Cite,
    CoverSettings,
    Epigraph,
    ImageBlock,
    InlineRun,
    ListBlock,
    Paragraph,
    Poem,
    Section,
    Separator,
    TableBlock,
)

PROJECT_FORMAT_VERSION = 1


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

class _AssetPacker:
    def __init__(self):
        self.files: Dict[str, str] = {}  # abs_path -> archive_rel_path
        self._counter = 0

    def pack(self, path_str: str, prefix: str = "asset") -> str:
        if not path_str:
            return ""
        p = Path(path_str)
        if not p.exists() or not p.is_file():
            return ""
        key = str(p.resolve())
        if key in self.files:
            return self.files[key]
        self._counter += 1
        ext = p.suffix.lower() or ".bin"
        rel = f"assets/{prefix}_{self._counter:03d}{ext}"
        self.files[key] = rel
        return rel


def _ser_run(r: InlineRun) -> dict:
    d: Dict[str, Any] = {"text": r.text}
    if r.bold:
        d["bold"] = True
    if r.italic:
        d["italic"] = True
    if r.strike:
        d["strike"] = True
    if r.sup:
        d["sup"] = True
    if r.sub:
        d["sub"] = True
    if r.code:
        d["code"] = True
    if r.footnote_runs is not None:
        d["footnote_runs"] = [_ser_run(fr) for fr in r.footnote_runs]
    return d


def _deser_run(d: dict) -> InlineRun:
    fn = d.get("footnote_runs")
    return InlineRun(
        text=d.get("text", ""),
        bold=bool(d.get("bold", False)),
        italic=bool(d.get("italic", False)),
        strike=bool(d.get("strike", False)),
        sup=bool(d.get("sup", False)),
        sub=bool(d.get("sub", False)),
        code=bool(d.get("code", False)),
        footnote_runs=[_deser_run(x) for x in fn] if fn is not None else None,
    )


def _ser_block(b: Block, packer: _AssetPacker) -> dict:
    if isinstance(b, Paragraph):
        return {
            "type": "paragraph",
            "runs": [_ser_run(r) for r in b.runs],
            "align": b.align,
            "no_indent": b.no_indent,
        }
    if isinstance(b, Epigraph):
        return {
            "type": "epigraph",
            "paragraphs": [_ser_block(p, packer) for p in b.paragraphs],
            "author": b.author,
        }
    if isinstance(b, Cite):
        return {
            "type": "cite",
            "paragraphs": [_ser_block(p, packer) for p in b.paragraphs],
            "author": b.author,
        }
    if isinstance(b, Poem):
        return {
            "type": "poem",
            "title": b.title,
            "author": b.author,
            "stanzas": [[[_ser_run(r) for r in line] for line in st] for st in b.stanzas],
        }
    if isinstance(b, ListBlock):
        return {
            "type": "list",
            "ordered": b.ordered,
            "items": [[_ser_run(r) for r in item] for item in b.items],
        }
    if isinstance(b, TableBlock):
        return {
            "type": "table",
            "headers": [[_ser_run(r) for r in cell] for cell in b.headers],
            "rows": [[[_ser_run(r) for r in cell] for cell in row] for row in b.rows],
        }
    if isinstance(b, ImageBlock):
        return {
            "type": "image",
            "path": packer.pack(b.path, "img"),
            "caption": b.caption,
            "alt": b.alt,
        }
    if isinstance(b, Separator):
        return {"type": "separator", "symbol": b.symbol}
    return {"type": "separator", "symbol": "* * *"}


def _deser_block(d: dict, extract_dir: Path) -> Block:
    t = d.get("type")
    if t == "paragraph":
        return Paragraph(
            runs=[_deser_run(r) for r in d.get("runs", [])],
            align=d.get("align", "justify"),
            no_indent=bool(d.get("no_indent", False)),
        )
    if t == "epigraph":
        return Epigraph(
            paragraphs=[_deser_block(p, extract_dir) for p in d.get("paragraphs", [])],
            author=d.get("author", ""),
        )
    if t == "cite":
        return Cite(
            paragraphs=[_deser_block(p, extract_dir) for p in d.get("paragraphs", [])],
            author=d.get("author", ""),
        )
    if t == "poem":
        return Poem(
            title=d.get("title", ""),
            author=d.get("author", ""),
            stanzas=[[[_deser_run(r) for r in line] for line in st] for st in d.get("stanzas", [])],
        )
    if t == "list":
        return ListBlock(
            ordered=bool(d.get("ordered", False)),
            items=[[_deser_run(r) for r in item] for item in d.get("items", [])],
        )
    if t == "table":
        return TableBlock(
            headers=[[_deser_run(r) for r in cell] for cell in d.get("headers", [])],
            rows=[[[_deser_run(r) for r in cell] for cell in row] for row in d.get("rows", [])],
        )
    if t == "image":
        rel = d.get("path", "")
        full = str((extract_dir / rel).resolve()) if rel else ""
        return ImageBlock(
            path=full,
            caption=d.get("caption", ""),
            alt=d.get("alt", ""),
        )
    return Separator(symbol=d.get("symbol", "* * *"))


def _ser_section(sec: Section, packer: _AssetPacker) -> dict:
    return {
        "title": sec.title,
        "level": sec.level,
        "blocks": [_ser_block(b, packer) for b in sec.blocks],
        "subsections": [_ser_section(sub, packer) for sub in sec.subsections],
    }


def _deser_section(d: dict, extract_dir: Path) -> Section:
    return Section(
        title=d.get("title", ""),
        level=int(d.get("level", 2)),
        blocks=[_deser_block(b, extract_dir) for b in d.get("blocks", [])],
        subsections=[_deser_section(sub, extract_dir) for sub in d.get("subsections", [])],
    )


def _ser_chapter(ch: Chapter, packer: _AssetPacker) -> dict:
    return {
        "id": ch.id,
        "title": ch.title,
        "kind": ch.kind,
        "enabled": ch.enabled,
        "is_bibliography": ch.is_bibliography,
        "blocks": [_ser_block(b, packer) for b in ch.blocks],
        "subsections": [_ser_section(s, packer) for s in ch.subsections],
    }


def _deser_chapter(d: dict, extract_dir: Path) -> Chapter:
    return Chapter(
        id=d.get("id", ""),
        title=d.get("title", ""),
        kind=d.get("kind", "chapter"),
        enabled=bool(d.get("enabled", True)),
        is_bibliography=bool(d.get("is_bibliography", False)),
        blocks=[_deser_block(b, extract_dir) for b in d.get("blocks", [])],
        subsections=[_deser_section(s, extract_dir) for s in d.get("subsections", [])],
    )


# ---------------------------------------------------------------------------
# Public Save / Load API
# ---------------------------------------------------------------------------

def save_project(
    project_path: str | Path,
    doc: BookDocument,
    block_settings: BlockSettings,
    cover_settings: CoverSettings,
    excluded_pages: Optional[Set[int]] = None,
) -> Path:
    """Save full BookPDF Studio project (chapters, metadata, settings, images) to a .bookproj file."""
    target = Path(project_path).resolve()
    if target.suffix.lower() != ".bookproj":
        target = target.with_suffix(".bookproj")
    target.parent.mkdir(parents=True, exist_ok=True)

    packer = _AssetPacker()

    meta_dict = asdict(doc.meta)
    meta_dict["cover_image_path"] = packer.pack(doc.meta.cover_image_path, "meta_cover")

    cover_dict = cover_settings.to_dict()
    cover_dict["image_path"] = packer.pack(cover_settings.image_path, "cover_front")

    payload = {
        "version": PROJECT_FORMAT_VERSION,
        "source_path": doc.source_path,
        "source_format": doc.source_format,
        "warnings": list(doc.warnings),
        "meta": meta_dict,
        "chapters": [_ser_chapter(ch, packer) for ch in doc.chapters],
        "block_settings": block_settings.to_dict(),
        "cover_settings": cover_dict,
        "excluded_pages": sorted(excluded_pages) if excluded_pages else [],
    }

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project.json", json.dumps(payload, ensure_ascii=False, indent=2))
        for abs_src, rel_dst in packer.files.items():
            zf.write(abs_src, arcname=rel_dst)

    return target


def load_project(
    project_path: str | Path,
) -> Tuple[BookDocument, BlockSettings, CoverSettings, Set[int]]:
    """Load a portable .bookproj archive back into (BookDocument, BlockSettings, CoverSettings, excluded_pages)."""
    src = Path(project_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Файл проекта не найден: {src}")

    extract_dir = Path(tempfile.mkdtemp(prefix="bookpdf_proj_")).resolve()

    with zipfile.ZipFile(src, "r") as zf:
        if "project.json" not in zf.namelist():
            raise ValueError("Файл не является корректным проектом BookPDF Studio (.bookproj).")
        for member in zf.namelist():
            if member.startswith("assets/") and not member.endswith("/"):
                out = (extract_dir / member).resolve()
                # Prevent zip-slip outside extract_dir
                if extract_dir in out.parents:
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(zf.read(member))
        data = json.loads(zf.read("project.json").decode("utf-8"))

    meta_d = dict(data.get("meta", {}))
    if meta_d.get("cover_image_path"):
        meta_d["cover_image_path"] = str((extract_dir / meta_d["cover_image_path"]).resolve())
    valid_meta = {k: v for k, v in meta_d.items() if k in BookMeta.__dataclass_fields__}
    meta = BookMeta(**valid_meta)

    chapters = [_deser_chapter(ch, extract_dir) for ch in data.get("chapters", [])]
    doc = BookDocument(
        meta=meta,
        chapters=chapters,
        source_path=str(src),
        source_format=data.get("source_format") or "bookproj",
        warnings=list(data.get("warnings", [])),
        assets_dir=str(extract_dir / "assets"),
    )

    block_settings = BlockSettings.from_dict(data.get("block_settings", {}))

    cov_d = dict(data.get("cover_settings", {}))
    if cov_d.get("image_path"):
        cov_d["image_path"] = str((extract_dir / cov_d["image_path"]).resolve())
    cover_settings = CoverSettings.from_dict(cov_d)

    excluded = {int(p) for p in data.get("excluded_pages", []) if isinstance(p, int) or str(p).isdigit()}
    return doc, block_settings, cover_settings, excluded
