"""Local PoB calculation, build discovery, snapshots and non-destructive gear trials."""

import datetime as dt
from functools import lru_cache
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET

import builds
import engine
from experiments import active_slots, item_label

HOME = engine.ROOT / "work" / "arena"
BUILD_DIRS = {"local": engine.ROOT / "work" / "builds", "portable": engine.PORTABLE / "Builds"}
LIGHTNING = {"Lightning Arrow": "Lightning Rod", "Lightning Rod": "Lightning Arrow"}

# Only numeric outputs cross the process boundary. Never interpolate build data into Lua.
LUA = """
local json = require('dkjson')
local results = {}
local function numeric(source, stats, prefix)
  for key, v in pairs(source) do
    if type(key)=='string' and type(v)=='number' and v==v and math.abs(v)<math.huge then
      stats[prefix..key] = v
    end
  end
end
local function calculate(row)
  loadBuildFromXML(row.xml, 'Arena')
  assert(not launch.promptMsg, launch.promptMsg)
  local tab = build.itemsTab
  for slot, id in pairs(row.checkSlots or {}) do
    local item = tab.items[id]
    local selected = tab.activeItemSet[slot]
    if not item or not selected or selected.selItemId ~= id or not tab:IsItemValidForSlot(item, slot) then
      return {error = 'PoB rejected the item or equipment combination in '..slot}
    end
  end
  local result, cached = {}, {}
  for _, key in ipairs({'skill','secondary','rod','arrow'}) do
    local group = row[key]
    if group and group > 0 then
      if not cached[group] then
        build.mainSocketGroup = group
        build.buildFlag = true
        runCallback('OnFrame')
        assert(not launch.promptMsg, launch.promptMsg)
        if build.mainSocketGroup ~= group then
          return {error = 'PoB changed the selected skill. Check the weapon and skill group.'}
        end
        local output, stats = build.calcsTab.mainOutput, {}
        numeric(output, stats, '')
        if output.Minion then numeric(output.Minion, stats, 'Minion.') end
        assert(next(stats), 'Missing stats')
        cached[group] = stats
      end
      local target = key == 'skill' and 'stats' or key == 'secondary' and 'secondaryStats' or key
      result[target] = cached[group]
    end
  end
  return result
end
for _, row in ipairs(json.decode(pob_xml)) do
  table.insert(results, calculate(row))
end
print(pob_result_prefix..json.encode(results))
"""


@lru_cache
def fingerprint():
    source = engine.calculation_source()
    h = hashlib.sha256((str(source) + engine.source_version() + LUA).encode())
    for path in sorted(source.rglob("*.lua")):
        st = path.stat()
        h.update(f"{path.relative_to(source)}:{st.st_size}:{st.st_mtime_ns}".encode())
    return h.hexdigest()


def batch(inputs):
    """Evaluate prepared requests in order, starting one Lua process for cache misses."""
    if not inputs:
        return []
    engine.require_runtime()
    cache = HOME / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    keys = (hashlib.sha256((fingerprint() + json.dumps(row, sort_keys=True)).encode()).hexdigest()
            for row in inputs)
    paths = [cache / (key + ".json") for key in keys]
    todo = {p: row for p, row in zip(paths, inputs) if not p.exists()}
    if todo:
        command = (f"import sys;sys.path.insert(0,{str(engine.ROOT)!r});"
                   f"import engine;engine._calculate_worker({LUA!r})")
        try:
            proc = subprocess.run([sys.executable, "-c", command], cwd=engine.calculation_source(),
                                  input=json.dumps(list(todo.values())).encode(), capture_output=True,
                                  timeout=100, env=engine.worker_environment())
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("PoB calculation timed out. Try fewer items.") from exc
        prefix = engine.RESULT_PREFIX.encode()
        data = next((line[len(prefix):] for line in proc.stdout.splitlines() if line.startswith(prefix)), None)
        if proc.returncode or not data:
            raise ValueError("PoB could not calculate this build. Check patch, skill and item compatibility.")
        for path, result in zip(todo, json.loads(data), strict=True):
            with tempfile.NamedTemporaryFile("w", dir=cache, delete=False) as tmp:
                json.dump(result, tmp)
            os.replace(tmp.name, path)
    return [json.loads(p.read_text()) for p in paths]


def bosses():
    return json.loads((engine.ROOT / "arena/bosses.json").read_text(encoding="utf-8-sig"))


def _build_files():
    """Only index local saves. Clients select by opaque stable ID, never by path."""
    records = []
    for source, root in BUILD_DIRS.items():
        for folder, subdirs, files in os.walk(root):
            directory = root / os.path.relpath(folder, root)
            # Do not follow symlinks or Windows directory junctions out of the library.
            subdirs[:] = [d for d in subdirs if (directory / d).resolve() == directory / d]
            for name in files:
                path = directory / name
                if path.suffix.lower() != ".xml" or path.is_symlink() or not path.is_file():
                    continue
                relative = path.relative_to(root)
                key = hashlib.sha256(f"{source}/{relative.as_posix()}".encode()).hexdigest()[:24]
                records.append((dict(id=key, name=relative.with_suffix("").as_posix(),
                                     source=source, saved=path.stat().st_mtime), path))
    return sorted(records, key=lambda r: (-r[0]["saved"], r[0]["id"]))


def list_builds():
    return [entry for entry, path in _build_files()]


def _selected(section, tag, key):
    if section is None:
        return None
    sets = section.findall(tag)
    return next((s for s in sets if s.get("id") == section.get(key)), sets[0] if sets else section)


def _equipment(root, changes):
    if not isinstance(changes, dict):
        raise ValueError("Expected an object of gear slots and tooltips.")
    items = root.find("Items")
    if items is None:
        if changes:
            raise ValueError("The save has no item slots.")
        return 1, [], {}, {}
    _, slots = active_slots(root)
    selected = _selected(items, "ItemSet", "activeItemSet")
    weapon_set = int(selected.get("weaponSet", "2" if selected.get("useSecondWeaponSet") == "true" else "1"))
    if weapon_set not in (1, 2, 3):
        raise ValueError("Unsupported weapon set.")
    suffix = ("", " Swap", " Set 3")[weapon_set - 1]
    available = [s for s in slots if s and (not s.startswith("Weapon ") or
                 any(s == base + suffix or s.startswith(base + suffix + " Jewel Socket ")
                     for base in ("Weapon 1", "Weapon 2")))]
    by_id = {i.get("id"): i for i in items.findall("Item")}
    check = {}
    for slot, text in changes.items():
        if slot not in available:
            raise ValueError("Choose a slot from the active weapon and item set.")
        if not isinstance(text, str) or len(text) > 8000 or not re.search(r"^Rarity: \S+", text, re.M):
            raise ValueError("Expected an English item tooltip with a Rarity line.")
        key = str(max(map(int, by_id), default=0) + 1)
        by_id[key] = ET.SubElement(items, "Item", id=key)
        by_id[key].text = "\n" + text.strip() + "\n"
        slots[slot].set("itemId", key)
        slots[slot].attrib.pop("itemPbURL", None)
        check[slot] = int(key)
    # PoB may silently remove a quiver, shield or other incompatible offhand.
    offhand = slots.get("Weapon 2" + suffix)
    if "Weapon 1" + suffix in check and offhand is not None and int(offhand.get("itemId", "0")):
        check[offhand.get("name")] = int(offhand.get("itemId"))
    gear = {}
    for name, slot in slots.items():
        item = by_id.get(slot.get("itemId"))
        if item is not None:
            gear[name] = dict(name=item_label(item), raw=(item.text or "").strip())
    return weapon_set, available, gear, check


def _groups(root, weapon_set):
    selected = _selected(root.find("Skills"), "SkillSet", "activeSkillSet")
    groups = []
    if selected is not None:
        # Removed item skills are serialized but omitted from PoB's active group array.
        active = [s for s in selected.findall("Skill") if s.get("removed") != "true"]
        for idx, group in enumerate(active, 1):
            if group.get("enabled", group.get("active")) == "false" or group.get(f"set{weapon_set}") == "false":
                continue
            gems = [g.get("nameSpec") or g.get("skillId") or g.get("gemId") or "Unknown gem"
                    for g in group.findall("Gem") if g.get("enabled") != "false"]
            if gems:
                groups.append(dict(id=idx, name=gems[0], label=group.get("label", ""), links=gems[1:]))
    return groups or [dict(id=1, name="PoB default", label="", links=[])]


def _integer(value, label):
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not str(value).isdecimal():
        raise ValueError(f"Invalid {label}.")
    return int(value)


def _settings(root, distance, stage, boss):
    """Retain saved conditions and quest flags unless explicitly overriding a field."""
    updates = {}
    if distance in (None, ""):
        distance = None
    else:
        distance = float(distance)
        if not 0 <= distance <= 15:
            raise ValueError("Distance must be between 0 and 15 metres.")
        updates["enemyDistance"] = round(distance * 10)
    if stage in (None, ""):
        stage = None
    else:
        stage = _integer(stage, "campaign stage")
        if stage > 6:
            raise ValueError("Stage must be between 0 and 6.")
        updates["resistancePenalty"] = -10 * stage
    if boss not in (None, "saved"):
        if not isinstance(boss, dict) and boss not in ("", "normal"):
            raise ValueError("Unknown enemy.")
        enemy = boss if isinstance(boss, dict) else {}
        updates.update(enemyLevel=enemy.get("level", root.find("Build").get("level", "1")),
                       enemyIsBoss=None if boss == "normal" else "Boss",
                       enemyArmour=enemy.get("armour"), enemyEvasion=enemy.get("evasion"))
        for element in ("Fire", "Cold", "Lightning", "Chaos"):
            updates[f"enemy{element}Resist"] = enemy.get(element.lower())
    if updates:
        config = root.find("Config")
        if config is None:
            config = ET.SubElement(root, "Config", activeConfigSet="1")
            ET.SubElement(config, "ConfigSet", id="1")
        selected = _selected(config, "ConfigSet", "activeConfigSet")
        for node in list(selected):
            if node.tag == "Input" and node.get("name") in updates:
                selected.remove(node)
        for name, value in updates.items():
            if value is not None:
                field = "string" if name == "enemyIsBoss" else "number"
                ET.SubElement(selected, "Input", name=name, **{field: str(value)})
    return distance, stage


def prepare(raw, distance=None, stage=None, changes=None, boss=None, *, skill=None, secondary="auto"):
    """Prepare one in-memory trial. Group IDs are one-based within the active skill set."""
    root = builds.parse_build(raw)
    b = root.find("Build")
    weapon_set, slots, gear, check = _equipment(root, {} if changes is None else changes)
    groups = _groups(root, weapon_set)
    ids = {g["id"]: g["name"] for g in groups}
    if skill in (None, ""):
        saved = b.get("mainSocketGroup", "1")
        skill = int(saved) if saved.isdecimal() and int(saved) in ids else groups[0]["id"]
    else:
        skill = _integer(skill, "skill group")
    if skill not in ids:
        raise ValueError("Select an enabled skill in the active weapon set.")
    partner = LIGHTNING.get(ids[skill])
    if secondary == "auto":
        secondary = next((i for i, name in ids.items() if name == partner), 0)
    else:
        secondary = 0 if secondary in (None, "") else _integer(secondary, "secondary group")
    if secondary and secondary not in ids:
        raise ValueError("Select an enabled secondary skill in the active weapon set.")
    if secondary == skill:
        raise ValueError("Primary and secondary groups must differ.")
    lightning = bool(partner and ids.get(secondary) == partner)
    b.set("mainSocketGroup", str(skill))
    distance, stage = _settings(root, distance, stage, boss)
    request = dict(xml=ET.tostring(root, encoding="unicode"), skill=skill, secondary=secondary)
    if check:
        request["checkSlots"] = check
    if lightning:
        request.update(rod=skill if ids[skill] == "Lightning Rod" else secondary,
                       arrow=skill if ids[skill] == "Lightning Arrow" else secondary)
    meta = dict(boss=boss if isinstance(boss, dict) else None, weaponSet=weapon_set, gear=gear, slots=slots,
                skills={g["name"]: g["links"] for g in groups}, groups=groups, skill=skill, secondary=secondary,
                profile="lightning" if lightning else "generic", level=int(b.get("level", "1")),
                className=b.get("className"), ascendancy=b.get("ascendClassName"),
                version=engine.source_version(), stage=stage, distance=distance)
    return request, meta


def _open_build(data):
    files = _build_files()
    if not files:
        raise ValueError("No saves found. Place a PoB XML file in work/builds/ or the portable Builds folder.")
    identifier = data.get("build") or files[0][0]["id"]
    pair = next((entry for entry in files if entry[0]["id"] == identifier), None)
    if pair is None:
        raise ValueError("Unknown build. Reload your local saves.")
    entry, path = pair
    history = HOME / "snapshots" / identifier
    if data.get("snapshot"):
        path = next((p for p in _snapshots(history) if p.name == data["snapshot"]), None)
        if path is None:
            raise ValueError("Unknown snapshot for this build.")
        entry["saved"] = path.stat().st_mtime
    with path.open("rb") as file:
        raw = file.read(builds.MAX_XML + 1)
    return entry, raw, history


def _snapshots(folder):
    return sorted((p for p in folder.glob("*.xml") if p.is_file() and not p.is_symlink()), reverse=True)


def _archive(folder, raw, saved):
    stamp = dt.datetime.fromtimestamp(saved).strftime("%Y-%m-%d %H-%M-%S")
    path = folder / f"{stamp} {hashlib.sha256(raw).hexdigest()[:16]}.xml"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as f:
            f.write(raw)
        os.utime(path, (saved, saved))
    except FileExistsError:
        pass


def dashboard(data, ranking=False):
    """Load an indexed local save. Only its unmodified XML is archived."""
    entry, raw, history = _open_build(data)
    changes = data.get("changes") or {}
    catalog = bosses()
    boss = data.get("boss")
    if boss not in (None, "saved", "", "normal"):
        boss = next((x for x in catalog if x["name"] == boss), None)
        if boss is None:
            raise ValueError("Unknown boss.")
    distance, stage = data.get("distance"), data.get("stage")
    if ranking:
        return score(raw, distance, stage, changes, boss, data)
    variants = [prepare(raw, distance, stage, gear, boss, skill=data.get("skill"),
                        secondary=data.get("secondary", "auto"))
                for gear in ([{}, changes] if changes else [{}])]
    results = batch([request for request, meta in variants])
    out = []
    for (_, meta), result in zip(variants, results, strict=True):
        if result.get("error"):
            raise ValueError(result["error"])
        out.append({**entry, **meta, "secondaryStats": None, **result})
    if not data.get("snapshot"):
        _archive(history, raw, entry["saved"])
    return dict(bosses=catalog, build=out[0], preview=out[1] if changes else None,
                snapshots=[p.name for p in _snapshots(history)])


def rank(payload):
    return dashboard(payload, ranking=True)


def _metrics(result):
    primary = result["stats"]
    rod = result.get("rod", {})
    arrow = result.get("arrow", {})
    return dict(dps=primary.get("CombinedDPS", primary.get("TotalDPS")),
                dot=primary.get("TotalDot", primary.get("TotalDotDPS")),
                hit=primary.get("AverageDamage", primary.get("AverageHit")),
                minionDps=primary.get("Minion.CombinedDPS", primary.get("Minion.TotalDPS")),
                life=primary.get("Life"), es=primary.get("EnergyShield"), mana=primary.get("ManaCost"),
                rod=rod.get("AverageDamage"), arrow=arrow.get("CombinedDPS", arrow.get("TotalDPS")),
                rm=rod.get("ManaCost"), am=arrow.get("ManaCost"),
                dex=primary.get("Dex"), req=primary.get("ReqDex"))


def _requirements(raw, stats, level):
    missing = [k for k in ("Dex", "Str", "Int") if stats.get(k, 0) < stats.get("Req" + k, 0)]
    if missing:
        return "Requires more " + " / ".join(missing)
    match = re.search(r"^(?:LevelReq|Level|Requires: Level):?\s+(\d+)", raw, re.M)
    if match and int(match[1]) > level:
        return f"Requires level {match[1]}"
    return None


def score(raw, distance, stage, changes, boss, data):
    """Score a caller-supplied set of items for any slot in the current set."""
    if changes is None:
        changes = {}
    slot = data.get("slot")
    rows = data.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError("Supply 1–100 candidate items.")
    if not all(isinstance(x, dict) and "id" in x and isinstance(x.get("raw"), str) for x in rows):
        raise ValueError("Each item needs an id and raw tooltip.")
    if data.get("project") is True:
        if slot not in ("Weapon 1", "Weapon 1 Swap", "Weapon 1 Set 3"):
            raise ValueError("Storm Rune projection applies only to bows.")
        rows = [dict(x, raw=storm_preview(x["raw"]), original=x["raw"]) for x in rows]

    def make(equipment):
        return prepare(raw, distance, stage, equipment, boss, skill=data.get("skill"),
                       secondary=data.get("secondary", "auto"))

    baseline, meta = make(changes)
    if slot not in meta["slots"]:
        raise ValueError("Choose a gear slot in the active set.")
    base = batch([baseline])[0]
    if base.get("error"):
        raise ValueError(base["error"])
    answers = []

    def evaluate(group):
        try:
            inputs = [make({**changes, slot: x["raw"]})[0] for x in group]
            results = batch(inputs)
        except ValueError as exc:
            # Isolate malformed candidates without losing valid rows in the same batch.
            if len(group) == 1:
                answers.append(dict(id=group[0]["id"], error=str(exc)))
            else:
                half = len(group) // 2
                evaluate(group[:half])
                evaluate(group[half:])
            return
        for x, result in zip(group, results, strict=True):
            row = dict(id=x["id"])
            if result.get("error"):
                row["error"] = result["error"]
            else:
                row.update(_metrics(result))
                if x.get("original", x["raw"]) != x["raw"]:
                    row["projected"] = x["raw"]
                reason = _requirements(x["raw"], result["stats"], meta["level"])
                if reason:
                    row["error"] = reason
            answers.append(row)

    for i in range(0, len(rows), 20):
        evaluate(rows[i:i+20])
    return dict(baseline=_metrics(base), results=answers)


def storm_preview(raw):
    """Hypothetical finishing pass for eligible unruned bows only."""
    if any(tag in raw for tag in ("Corrupted", "Mirrored", "Rune:", "{rune}", "Sanctified")):
        return raw
    lines = raw.splitlines()
    implicit = next((i for i, x in enumerate(lines) if x.startswith("Implicits:")), None)
    if implicit is None or not any(re.search(r"(?<!cross)bow$", s.strip(), re.I)
                                   for s in lines[:implicit]):
        return raw
    count = int(lines[implicit].split(":")[1])
    head = [x for x in lines[:implicit] if not x.startswith(("Quality:", "Sockets:"))]
    return "\n".join(head + ["Quality: 20", "Sockets: S S", "Rune: Greater Storm Rune", "Rune: Greater Storm Rune",
                             f"Implicits: {count+1}", "{enchant}{rune}Adds 2 to 60 Lightning Damage"] + lines[implicit+1:])
