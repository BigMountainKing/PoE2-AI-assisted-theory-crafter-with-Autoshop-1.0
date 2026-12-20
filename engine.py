"""Local Path of Building Community integration for Path of Exile 2."""

import argparse
import ctypes
from itertools import islice
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from builds import load_build, parse_build


ROOT = Path(__file__).resolve().parent
VENDOR = ROOT / "vendor" / "pob"
SOURCE = VENDOR / "headless"
SRC = Path(os.environ.get("POE2_POB_SOURCE") or SOURCE).expanduser().resolve()


def _runtime_directory() -> Path:
    """Resolve an explicit runtime, a portable layout or a PoB source checkout."""
    if os.environ.get("POE2_POB_RUNTIME"):
        return Path(os.environ["POE2_POB_RUNTIME"]).expanduser().resolve()
    for path in (SRC, SRC.parent / "runtime", SOURCE, SRC.parent / "source" / "runtime"):
        if (path / "lua51.dll").is_file():
            return path
    return SOURCE


RUNTIME = _runtime_directory()
PORTABLE = VENDOR / "portable"
EXE = PORTABLE / "Path of Building-PoE2.exe"
VERSION = "0.26.0"
REVISION = "3d6df1a6600976d50131baa5698e606f31e51db5"
RELEASE_URL = f"https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases/tag/v{VERSION}"
RESULT_PREFIX = "POE2_RESULT:"
CORE_STATS = (
    "FullDPS", "CombinedDPS", "TotalDPS", "TotalDot", "AverageDamage", "AverageHit", "CritChance",
    "Life", "Mana", "EnergyShield", "Armour", "Evasion", "TotalEHP", "FireResist",
    "ColdResist", "LightningResist", "ChaosResist",
)


def _manifest_version(directory: Path) -> str:
    try:
        version = ET.parse(directory / "manifest.xml").find("Version")
        if version is not None:
            return version.attrib.get("number", "unknown")
    except (OSError, ET.ParseError):
        pass
    return "missing"


def _require_source() -> None:
    if not (SRC / "Data" / "Gems.lua").is_file():
        raise ValueError(f"PoB data missing from {SRC}. Run .\\setup-pob.ps1 -HeadlessOnly or check POE2_POB_SOURCE.")


def source_version() -> str:
    """Describe the data actually selected, without assuming overrides match the pin."""
    version = _manifest_version(SRC)
    if version == "missing" and SRC.name == "src":
        version = _manifest_version(SRC.parent)
    if version == "missing" and (SRC / "Data" / "Gems.lua").is_file():
        return "custom (unversioned)"
    return version


def require_runtime() -> None:
    _require_source()
    if sys.platform != "win32" or ctypes.sizeof(ctypes.c_void_p) != 8:
        raise ValueError("PoB calculations require Windows and 64-bit Python.")
    for path in (SRC / "HeadlessWrapper.lua", SRC / "_SimpleGraphic.def.lua",
                 RUNTIME / "lua51.dll", RUNTIME / "lua" / "dkjson.lua"):
        if not path.is_file():
            raise ValueError(f"Missing {path}. Run .\\setup-pob.ps1 -HeadlessOnly or check your PoB overrides.")


def worker_environment() -> dict[str, str]:
    """Freeze the resolved paths before launching a worker in a different directory."""
    env = os.environ.copy()
    env.pop("POE2_ACCESS_TOKEN", None)
    env.pop("CI", None)
    env.pop("REGENERATE_MOD_CACHE", None)
    env["POE2_POB_SOURCE"] = str(SRC)
    env["POE2_POB_RUNTIME"] = str(RUNTIME)
    return env


_FIELDS = re.compile(r'^\t{1,2}(\w+) = "((?:[^"\\]|\\.)*)",?$', re.MULTILINE)


def _entries(text: str, start_pattern: str):
    blocks = re.split(start_pattern, text, flags=re.MULTILINE)
    for identifier, body in zip(blocks[1::2], blocks[2::2]):
        fields = dict(_FIELDS.findall(body))
        if "name" in fields:
            yield identifier, fields


def _catalog():
    gems = SRC / "Data" / "Gems.lua"
    effects = {}
    for path in sorted((SRC / "Data" / "Skills").glob("*.lua")):
        effects.update({identifier: fields for identifier, fields in _entries(
            path.read_text(encoding="utf-8"), r'^skills\["([^"]+)"\] = \{'
        )})
    for ident, fields in _entries(
        gems.read_text(encoding="utf-8"), r'^\t\["([^"]+)"\] = \{'
    ):
        description = effects.get(fields.get("grantedEffectId"), {}).get("description", "")
        detail = " | ".join(filter(None, (fields.get("tagString"), description)))
        yield "gem", fields["name"], detail, f"{gems.relative_to(SRC)} [{ident}]"
    for path in sorted((SRC / "Data" / "Uniques").glob("*.lua")):
        for match in re.finditer(r"\[\[(.*?)\]\]", path.read_text(encoding="utf-8"), re.S):
            lines = list(filter(None, map(str.strip, match.group(1).splitlines())))
            if len(lines) >= 2:
                yield "unique", lines[0], "\n".join(lines[1:]), str(path.relative_to(SRC))
    for path in sorted((SRC / "Data" / "Bases").glob("*.lua")):
        for _, fields in _entries(
            path.read_text(encoding="utf-8"), r'^itemBases\["([^"]+)"\] = \{'
        ):
            detail = " | ".join(filter(None, (fields.get("type"), fields.get("implicit"))))
            yield "base", fields["name"], detail, str(path.relative_to(SRC))
    tree_version = re.search(
        r'^treeVersionList\s*=\s*\{[^\n]*"([0-9]+_[0-9]+)"\s*\}',
        (SRC / "GameVersions.lua").read_text(encoding="utf-8"), re.MULTILINE,
    )
    if tree_version:
        tree = SRC / "TreeData" / tree_version[1] / "tree.lua"
        nodes = re.compile(r'^\t\t\[\d+\]=\{\n(.*?)^\t\t\}', re.M | re.S)
        node_name = re.compile(r'^\t{3}name="((?:[^"\\]|\\.)*)",?$', re.M)
        node_stats = re.compile(r'^\t{3}stats=\{(.*?)^\t{3}\}', re.M | re.S)
        stat_text = re.compile(r'^\t{4}\[\d+\]="((?:[^"\\]|\\.)*)"', re.M)
        for node in nodes.findall(tree.read_text(encoding="utf-8")):
            name, stats = node_name.search(node), node_stats.search(node)
            if name and stats:
                detail = "\n".join(line.replace("\\n", "\n") for line in stat_text.findall(stats[1]))
                yield "passive", name[1], detail, str(tree.relative_to(SRC))


def _mechanics(query: str):
    targets = [
        *(SRC / "Modules").glob("Calc*.lua"), SRC / "Modules" / "ModParser.lua",
        SRC / "Modules" / "ConfigOptions.lua", SRC / "Data" / "SkillStatMap.lua",
    ]
    for path in sorted(targets):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if query in line.casefold():
                yield "mechanics", line.strip(), "", f"{path.relative_to(SRC)}:{number}"


def search(query: str, kind: str = "all", limit: int = 20) -> list[tuple[str, str, str, str]]:
    _require_source()
    query = query.strip().casefold()
    if not query or limit < 1:
        raise ValueError("Search requires a term and a positive result limit.")
    if kind == "mechanics":
        return list(islice(_mechanics(query), limit))
    matches = list({
        row for row in _catalog()
        if (kind in ("all", row[0]) or kind == "item" and row[0] in ("unique", "base"))
        and query in f"{row[1]} {row[2]}".casefold()
    })
    matches.sort(key=lambda row: (
        row[1].casefold() != query, query not in row[1].casefold(), row[1].casefold(), row,
    ))
    if kind == "all" and len(matches) < limit:
        matches.extend(islice(_mechanics(query), limit - len(matches)))
    return matches[:limit]


def calculation_source() -> Path:
    """Use the same data for CLI search, calculations, import and the dashboard."""
    return SRC


def calculate(source: str | Path) -> dict[str, int | float]:
    """Load a build and calculate finite top-level player stats."""
    xml, _ = load_build(source)
    return calculate_xml(xml)


def calculate_xml(xml: bytes) -> dict[str, int | float]:
    """Calculate finite top-level player stats using the upstream headless engine."""
    parse_build(xml)
    require_runtime()
    if xml.startswith((b"\xff\xfe", b"\xfe\xff")):
        xml = xml.decode("utf-16").encode("utf-8")
    xml = xml.removeprefix(b"\xef\xbb\xbf")
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--calculate-worker"],
            cwd=calculation_source(), input=xml, capture_output=True, timeout=90, check=False, env=worker_environment(),
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("PoB calculation timed out after 90 seconds.") from exc
    output = result.stdout.decode("utf-8", errors="replace")
    if result.returncode == 0:
        for line in output.splitlines():
            if line.startswith(RESULT_PREFIX):
                return json.loads(line.removeprefix(RESULT_PREFIX))
    reason = result.stderr.decode("utf-8", errors="replace").strip() or output.strip()
    raise ValueError(f"PoB calculation failed. {reason or f'Worker exit code {result.returncode}.'}")


def _calculate_worker(script=None) -> None:
    # Load the official LuaJIT DLL and isolate its process-global state from the CLI.
    require_runtime()
    dll_directory = os.add_dll_directory(str(RUNTIME))
    with dll_directory, tempfile.TemporaryDirectory(prefix="poe2-headless-") as user_dir:
        lua = ctypes.CDLL(str(RUNTIME / "lua51.dll"))
        state_type = ctypes.c_void_p
        lua.luaL_newstate.restype = state_type
        lua.luaL_openlibs.argtypes = [state_type]
        lua.luaL_openlibs.restype = None
        lua.lua_pushlstring.argtypes = [state_type, ctypes.c_char_p, ctypes.c_size_t]
        lua.lua_pushlstring.restype = None
        lua.lua_setfield.argtypes = [state_type, ctypes.c_int, ctypes.c_char_p]
        lua.lua_setfield.restype = None
        lua.luaL_loadbuffer.argtypes = [state_type, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
        lua.luaL_loadbuffer.restype = ctypes.c_int
        lua.lua_pcall.argtypes = [state_type, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        lua.lua_pcall.restype = ctypes.c_int
        lua.lua_tolstring.argtypes = [state_type, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
        lua.lua_tolstring.restype = ctypes.c_char_p
        lua.lua_close.argtypes = [state_type]
        lua.lua_close.restype = None

        state = lua.luaL_newstate()
        if not state:
            raise ValueError("PoB could not create a Lua state.")
        try:
            lua.luaL_openlibs(state)
            globals_index = -10002  # LUA_GLOBALSINDEX in Lua 5.1
            for name, value in (
                (b"pob_runtime", RUNTIME.as_posix().encode()),
                (b"pob_user_dir", Path(user_dir).as_posix().encode()),
                (b"pob_xml", sys.stdin.buffer.read()),
                (b"pob_result_prefix", RESULT_PREFIX.encode()),
            ):
                lua.lua_pushlstring(state, value, len(value))
                lua.lua_setfield(state, globals_index, name)
            bootstrap = b"""
package.path = pob_runtime .. '/lua/?.lua;' .. pob_runtime .. '/lua/?/init.lua;' .. package.path
package.cpath = pob_runtime .. '/?.dll;' .. package.cpath
arg = {}
local upstream_dofile = dofile
function dofile(path)
    local result = upstream_dofile(path)
    if path == '_SimpleGraphic.def.lua' then
        GetScriptPath = function() return pob_user_dir end
    end
    return result
end
dofile('HeadlessWrapper.lua')
dofile = upstream_dofile
assert(not launch.promptMsg, launch.promptMsg)
assert(loadBuildFromXML, 'The official headless wrapper did not initialize.')
"""
            default_script = b"""
loadBuildFromXML(pob_xml, 'CLI calculation')
assert(not launch.promptMsg, launch.promptMsg)
assert(build and build.targetVersion and build.calcsTab and build.calcsTab.mainOutput,
       'PoB did not calculate this build. Open and update it in the GUI, then save it again.')
local stats = {}
for key, value in pairs(build.calcsTab.mainOutput) do
    if type(key) == 'string' and type(value) == 'number' and
       value == value and value ~= math.huge and value ~= -math.huge then
        stats[key] = value
    end
end
assert(next(stats), 'PoB did not return numeric stats for this build.')
print(pob_result_prefix .. require('dkjson').encode(stats))
"""
            script = bootstrap + (script.encode() if isinstance(script, str) else script or default_script)
            if (lua.luaL_loadbuffer(state, script, len(script), b"pob_engine")
                    or lua.lua_pcall(state, 0, 0, 0)):
                error = lua.lua_tolstring(state, -1, None)
                raise ValueError(error.decode("utf-8", errors="replace") if error else "Lua error")
        finally:
            lua.lua_close(state)


def _status(args: argparse.Namespace) -> None:
    print(f"PoB data version {source_version()} at {calculation_source()}")
    print(f"Workspace pin v{VERSION} ({REVISION[:12]})")
    try:
        require_runtime()
    except ValueError as exc:
        print(f"Calculations unavailable. {exc}")
    else:
        print(f"Headless runtime ready at {RUNTIME}")
    print(f"Portable app version {_manifest_version(PORTABLE)} at {EXE}")
    print(f"Release {RELEASE_URL}")


def _search(args: argparse.Namespace) -> None:
    rows = search(args.query, args.kind, args.limit)
    for kind, name, detail, location in rows:
        print(f"[{kind}] {name} ({location})")
        if detail:
            print("\n".join(f"  {line}" for line in detail.splitlines()))
    if not rows:
        print("No matches in the selected PoB data.")


def _launch(args: argparse.Namespace) -> None:
    if not EXE.is_file():
        raise ValueError(f"PoB portable app missing from {EXE}. Run .\\setup-pob.ps1 without -HeadlessOnly.")
    os.startfile(str(EXE), cwd=str(PORTABLE))
    print(f"Opened PoB 2 from {PORTABLE}")


def _calculate(args: argparse.Namespace) -> None:
    stats = calculate(args.build)
    if args.json:
        print(json.dumps(stats, indent=2, sort_keys=True))
    else:
        for stat in CORE_STATS:
            if stat in stats:
                print(f"{stat:16} {stats[stat]:,.6g}")


def register(subparsers) -> None:
    parser = subparsers.add_parser("pob", help="Search or run the local Path of Building engine")
    commands = parser.add_subparsers(dest="pob_command", required=True)
    commands.add_parser("status", help="Show the installed PoB version and paths").set_defaults(run=_status)
    commands.add_parser("launch", help="Open the portable PoB desktop app").set_defaults(run=_launch)
    lookup = commands.add_parser("search", help="Find items, gem text, or mechanics in PoB")
    lookup.add_argument("query", help="Case-insensitive literal text")
    lookup.add_argument("--kind", choices=("all", "gem", "item", "unique", "base", "passive", "mechanics"), default="all")
    lookup.add_argument("--limit", type=int, default=20)
    lookup.set_defaults(run=_search)
    calc = commands.add_parser("calculate", help="Recalculate a PoB 2 build with the local engine")
    calc.add_argument("build", help="A local path, share code, pobb.in link, or bundled example ID")
    calc.add_argument("--json", action="store_true", help="Print every finite top-level player stat as JSON")
    calc.set_defaults(run=_calculate)


if __name__ == "__main__" and sys.argv[1:] == ["--calculate-worker"]:
    try:
        _calculate_worker()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
