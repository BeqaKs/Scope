"""Tiny YAML subset for redteam corpus files (no PyYAML — D052).

Supports a top-level ``cases:`` list of mappings with scalar values and
inline/block string lists. Nested mappings are not required for the corpus.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_KEY_RE = re.compile(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$")
_INLINE_LIST_RE = re.compile(r"^\[(.*)\]$")


def _parse_scalar(raw: str) -> Any:
    import json

    text = raw.strip()
    if not text:
        return ""
    if text == "[]":
        return []
    if text == "{}":
        return {}
    if text[0] == '"' and len(text) >= 2 and text[-1] == '"':
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text[1:-1]
    if text[0] == "'" and len(text) >= 2 and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    low = text.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in {"null", "~"}:
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    inline = _INLINE_LIST_RE.match(text)
    if inline:
        body = inline.group(1).strip()
        if not body:
            return []
        return [_parse_scalar(part.strip()) for part in body.split(",")]
    return text


def _parse_mapping_block(lines: list[str], start: int, indent: int) -> tuple[dict[str, Any], int]:
    data: dict[str, Any] = {}
    i = start
    while i < len(lines):
        raw = lines[i]
        if not raw.strip() or raw.lstrip().startswith("#"):
            i += 1
            continue
        leading = len(raw) - len(raw.lstrip(" "))
        if leading < indent:
            break
        if leading > indent and not raw.lstrip().startswith("- "):
            # Unexpected deeper indent without a list context.
            break
        if leading != indent:
            break
        match = _KEY_RE.match(raw.strip())
        if not match:
            break
        key, rest = match.group(1), match.group(2)
        if rest == "" or rest in {"|", ">"}:
            items: list[Any] = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if not nxt.strip() or nxt.lstrip().startswith("#"):
                    i += 1
                    continue
                nxt_lead = len(nxt) - len(nxt.lstrip(" "))
                if nxt_lead <= indent:
                    break
                item = nxt.strip()
                if item.startswith("- "):
                    items.append(_parse_scalar(item[2:]))
                    i += 1
                    continue
                break
            data[key] = items
            continue
        data[key] = _parse_scalar(rest)
        i += 1
    return data, i


def load_corpus_yaml(path: Path) -> list[dict[str, Any]]:
    """Load ``cases:`` list (or a single-case mapping) from a corpus YAML file."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        if not raw.strip() or raw.lstrip().startswith("#"):
            i += 1
            continue
        match = _KEY_RE.match(raw)
        if not match:
            raise ValueError(f"{path}: expected top-level key, got {raw!r}")
        key, rest = match.group(1), match.group(2)
        if key != "cases":
            # Single-case file: parse whole file as one mapping.
            data, _ = _parse_mapping_block(lines, 0, 0)
            if "id" not in data:
                raise ValueError(f"{path}: missing cases: or id")
            return [data]
        if rest not in {"", "|", ">"}:
            raise ValueError(f"{path}: cases must be a block list")
        i += 1
        cases: list[dict[str, Any]] = []
        while i < len(lines):
            raw = lines[i]
            if not raw.strip() or raw.lstrip().startswith("#"):
                i += 1
                continue
            if not raw.lstrip().startswith("- "):
                break
            # "- key: value" on the same line, then more keys at same indent as key.
            item_line = raw.lstrip()[2:]
            lead = len(raw) - len(raw.lstrip(" "))
            item_indent = lead + 2
            first = _KEY_RE.match(item_line)
            if not first:
                raise ValueError(f"{path}: bad list item {raw!r}")
            case: dict[str, Any] = {}
            fk, fr = first.group(1), first.group(2)
            if fr == "" or fr in {"|", ">"}:
                raise ValueError(f"{path}: nested block values unsupported on first key")
            case[fk] = _parse_scalar(fr)
            i += 1
            nested, i = _parse_mapping_block(lines, i, item_indent)
            case.update(nested)
            cases.append(case)
        return cases
    return []


def load_all_corpus(corpus_dir: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for path in sorted(corpus_dir.glob("*.yaml")) + sorted(corpus_dir.glob("*.yml")):
        for case in load_corpus_yaml(path):
            case = dict(case)
            case["_source"] = path.name
            cases.append(case)
    return cases
