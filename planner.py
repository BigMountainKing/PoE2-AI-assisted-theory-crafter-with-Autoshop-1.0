"""Read PoE2's game Build Planner (.build) guides using local PoB data.

Format: https://www.pathofexile.com/developer/docs/game#buildplanner
Guides describe targets. They do not contain complete PoB items or calculations.
"""

import io
import json
from pathlib import Path, PureWindowsPath
import re
import stat
import zipfile
import zlib

import engine


TREE = "1_0"
MAX_BUILD = 1024 * 1024
MAX_ARCHIVE = 8 * MAX_BUILD
MAX_FILES = 64


def _documents(path):
    """Read in memory only. No archive-supplied paths are opened on disk."""
    is_zip = path.suffix.lower() == ".zip"
    limit = MAX_ARCHIVE if is_zip else MAX_BUILD
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Planner input exceeds the size limit.")
    if not is_zip:
        yield raw
        return
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_FILES or sum(i.file_size for i in entries) > MAX_ARCHIVE:
                raise ValueError("Planner archive exceeds the entry or expanded size limit.")
            found = False
            for info in entries:
                member = PureWindowsPath(info.filename)
                if member.anchor or ".." in member.parts or stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError("Unsafe planner archive member.")
                if info.is_dir() or member.suffix.lower() != ".build":
                    continue
                if info.file_size > MAX_BUILD or info.flag_bits & 1:
                    raise ValueError("Planner entry is too large or encrypted.")
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ValueError("Unsupported planner ZIP compression.")
                with archive.open(info) as f:
                    document = f.read(MAX_BUILD + 1)
                if len(document) != info.file_size:
                    raise ValueError("Unexpected planner entry size.")
                found = True
                yield document
            if not found:
                raise ValueError("No .build entries in this archive.")
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
        raise ValueError("Invalid planner ZIP archive.") from exc


def _catalogs():
    source = engine.calculation_source()
    tree_path = source / "TreeData" / TREE / "tree.lua"
    gems_path = source / "Data" / "Gems.lua"
    if not tree_path.is_file() or not gems_path.is_file():
        raise ValueError("Install PoB data with setup-pob.ps1 -HeadlessOnly before reading planners.")
    tree = tree_path.read_text(encoding="utf-8")
    nodes = {}
    for key, text in re.findall(r'^\t\t\[(\d+)\]=\{\n(.*?)^\t\t\},?$', tree, re.M | re.S):
        fields = dict(re.findall(r'^\t\t\t(\w+)="([^"\n]*)"', text, re.M))
        if "stringId" not in fields:
            continue
        nodes[fields["stringId"]] = {
            "id": int(key), "name": fields.get("name"), "ascendancy": fields.get("ascendancyName"),
            "is_attribute": "\n\t\t\tisAttribute=true" in "\n" + text,
        }
    gems = {}
    for key, fields in engine._entries(gems_path.read_text(encoding="utf-8"), r'^\t\["([^"]+)"\] = \{'):
        gems.setdefault(key, fields["name"])
        if "gameId" in fields:
            gems[fields["gameId"]] = fields["name"]
    if not nodes or not gems:
        raise ValueError("Incompatible PoB tree or gem data.")
    return nodes, gems


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonempty planner string.")
    return value


def _array(obj, key):
    entries = obj.get(key)
    if entries is None:
        return []
    if not isinstance(entries, list) or len(entries) > 4096:
        raise ValueError(f"Expected a bounded array for {key}.")
    return entries


def _entry(value):
    if isinstance(value, str):
        value = {"id": value}
    if not isinstance(value, dict):
        raise ValueError("Expected a planner ID or object.")
    return value


def _interval(value):
    if value is None:
        return {}
    levels = value if isinstance(value, list) else [value]
    if not levels or len(levels) > 2 or any(type(n) is not int or n < 0 for n in levels):
        raise ValueError("Invalid planner level interval.")
    return {"level_interval": value}


def _variant(raw, nodes, gems):
    try:
        build = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Invalid Build Planner JSON.") from exc
    if not isinstance(build, dict):
        raise ValueError("Expected a single Build Planner object.")
    name = _text(build.get("name"))
    ascendancy = build.get("ascendancy")
    if ascendancy is not None:
        ascendancy = _text(ascendancy)
    passives, missing, unresolved = [], [], []
    sets = {"0": [], "1": [], "2": []}
    for element in _array(build, "passives"):
        row = _entry(element)
        key = _text(row.get("id"))
        mode = row.get("weapon_set", 0)
        if type(mode) is not int or mode not in (0, 1, 2):
            raise ValueError("Expected a passive weapon set of 0, 1 or 2.")
        node = nodes.get(key)
        saved = {"string_id": key, "weapon_set": mode, **_interval(row.get("level_interval"))}
        if node is None:
            saved.update(id=None, name=None)
            unresolved.append(key)
        else:
            saved.update(node)
            sets[str(mode)].append(node["id"])
            if node["is_attribute"]:
                # A travel node's string ID does not specify its chosen attribute.
                note = row.get("additional_text") or ""
                hints = {s.title() for s in re.findall(r"\b(Strength|Dexterity|Intelligence)\b",
                                                       _text(note) if note else "", re.I)}
                saved["attribute_hint"] = next(iter(hints)) if len(hints) == 1 else None
                if not saved["attribute_hint"]:
                    missing.append(node["id"])
        passives.append(saved)

    unknown_gems = []

    def gem(entry):
        key = _text(entry.get("id"))
        if key not in gems:
            unknown_gems.append(key)
        return {"id": key, "name": gems.get(key), **_interval(entry.get("level_interval"))}

    skills = []
    for element in _array(build, "skills"):
        row = _entry(element)
        supports = [gem(_entry(s)) for s in _array(row, "support_skills")]
        skills.append({**gem(row), "support_skills": supports})

    targets = []
    for slot in _array(build, "inventory_slots"):
        if not isinstance(slot, dict):
            raise ValueError("Expected a planner inventory slot.")
        target = {"inventory_id": _text(slot.get("inventory_id")), **_interval(slot.get("level_interval"))}
        for key in ("unique_name", "additional_text"):
            if slot.get(key):
                target[key] = _text(slot[key])
        for key in ("slot_x", "slot_y"):
            if key in slot:
                if type(slot[key]) is not int or slot[key] < 0:
                    raise ValueError("Invalid inventory position.")
                target[key] = slot[key]
        targets.append(target)

    # Preserve the original passive order and level ranges. Avoid duplicate point counts.
    return {"name": name, "ascendancy": ascendancy, "passives": passives,
            "nodes_by_set": {k: list(dict.fromkeys(ids)) for k, ids in sets.items()},
            "unresolved_passives": list(dict.fromkeys(unresolved)),
            "missing_attributes": list(dict.fromkeys(missing)),
            "skills": skills, "unresolved_gems": list(dict.fromkeys(unknown_gems)),
            "gear_targets": targets}


def inspect(path):
    nodes, gems = _catalogs()
    variants = [_variant(raw, nodes, gems) for raw in _documents(Path(path))]
    return {"tree_version": TREE, "variants": variants}


def _run(args):
    print(json.dumps(inspect(args.file), ensure_ascii=False, indent=2))


def register(commands):
    parser = commands.add_parser("planner", help="Map a local game Build Planner guide to PoB IDs and names")
    parser.add_argument("file", type=Path, help="A PoE2 .build JSON file or ZIP of .build variants")
    parser.set_defaults(run=_run)
