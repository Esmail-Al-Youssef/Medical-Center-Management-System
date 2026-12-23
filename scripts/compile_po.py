#!/usr/bin/env python3
"""Compile this project's simple UTF-8 django.po catalog to a GNU MO file."""
from __future__ import annotations
import ast
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PO = ROOT / "locale/en/LC_MESSAGES/django.po"
MO = ROOT / "locale/en/LC_MESSAGES/django.mo"


def parse_po(path: Path) -> dict[str, str]:
    """Parse the project's simple gettext catalog, including multiline headers."""
    catalog: dict[str, str] = {}
    current_id: str | None = None
    current_str: str | None = None
    active_field: str | None = None

    def flush() -> None:
        if current_id is not None and current_str is not None:
            catalog[current_id] = current_str

    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        if line.startswith("msgid "):
            flush()
            current_id = ast.literal_eval(line[6:])
            current_str = None
            active_field = "msgid"
        elif line.startswith("msgstr "):
            current_str = ast.literal_eval(line[7:])
            active_field = "msgstr"
        elif line.startswith('"'):
            fragment = ast.literal_eval(line)
            if active_field == "msgid" and current_id is not None:
                current_id += fragment
            elif active_field == "msgstr" and current_str is not None:
                current_str += fragment
            else:
                raise ValueError(f"Orphan PO continuation at line {line_number}: {line}")
        else:
            raise ValueError(f"Unsupported PO syntax at line {line_number}: {line}")

    flush()
    return catalog


def compile_mo(catalog: dict[str, str]) -> bytes:
    keys = sorted(catalog, key=lambda value: value.encode("utf-8"))
    ids = [key.encode("utf-8") for key in keys]
    strs = [catalog[key].encode("utf-8") for key in keys]
    n = len(keys)
    header_size = 7 * 4
    original_table = header_size
    translation_table = original_table + n * 8
    string_offset = translation_table + n * 8
    original_blob = bytearray()
    translation_blob = bytearray()
    original_records = []
    translation_records = []
    offset = string_offset
    for item in ids:
        original_records.append((len(item), offset + len(original_blob)))
        original_blob.extend(item + b"\0")
    offset = string_offset + len(original_blob)
    for item in strs:
        translation_records.append((len(item), offset + len(translation_blob)))
        translation_blob.extend(item + b"\0")
    output = bytearray(struct.pack("<7I", 0x950412DE, 0, n, original_table, translation_table, 0, 0))
    for record in original_records:
        output.extend(struct.pack("<2I", *record))
    for record in translation_records:
        output.extend(struct.pack("<2I", *record))
    output.extend(original_blob)
    output.extend(translation_blob)
    return bytes(output)


if __name__ == "__main__":
    catalog = parse_po(PO)
    invalid = [msgid for msgid, msgstr in catalog.items() if not msgstr.strip() or msgid == msgstr]
    if invalid:
        raise SystemExit(f"Invalid translations: {len(invalid)}")
    MO.write_bytes(compile_mo(catalog))
    print(f"compiled_entries={len(catalog)} output={MO.relative_to(ROOT)} bytes={MO.stat().st_size}")
