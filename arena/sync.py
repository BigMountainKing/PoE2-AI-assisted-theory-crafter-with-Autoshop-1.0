"""Use signed-in PoB for listings. Character imports have a separate optional API."""
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote

import builds
import engine
from . import pob_bridge
from .pob_bridge import pob_status

MAX_BYTES = 16 * 1024 * 1024


def demo_provider():
    path = os.getenv("POE2_TRADE_ADAPTER")
    return bool(path) and Path(path).resolve() == Path(__file__).resolve().parents[1] / "examples/demo_provider.py"


def trade_mode():
    if not os.getenv("POE2_TRADE_ADAPTER"):
        return "pob"
    return "demo" if demo_provider() else "adapter"


def request_trade(path, body=None):
    """Use PoB's Trader unless the player explicitly selected an adapter."""
    adapter = os.getenv("POE2_TRADE_ADAPTER")
    if not adapter:
        return pob_bridge.request(path, body)
    script = Path(adapter)
    if not script.is_absolute() or script.suffix != ".py" or not script.is_file():
        raise ValueError("POE2_TRADE_ADAPTER must point to a trusted local Python script.")
    if not path.startswith(("search/poe2/", "fetch/")):
        raise ValueError("Unknown provider operation")
    payload = json.dumps({"path": path, "body": body}).encode()
    env = {k: v for k, v in os.environ.items() if k.upper() != "POE2_ACCESS_TOKEN"}
    try:
        p = subprocess.run([sys.executable, str(script)], input=payload, capture_output=True,
                           timeout=40, env=env)
        if p.returncode or len(p.stdout) > MAX_BYTES:
            raise ValueError()
        result = json.loads(p.stdout)
        if not isinstance(result, dict) or not isinstance(result.get("result"), list):
            raise ValueError()
        return result
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise ValueError("Listing provider unavailable. Check its configuration and rate limits.") from None


def fetch_character(name):
    """Use the operator's own authorized OAuth public client, with account:characters."""
    token = os.getenv("POE2_ACCESS_TOKEN", "")
    client = os.getenv("POE2_CLIENT_ID", "")
    contact = os.getenv("POE2_CONTACT", "")
    if not token or not client or not contact:
        raise ValueError("For online character access configure your registered client (docs/integrations.md), or import a local PoB export.")
    if not re.fullmatch(r"[!-~]+", token) or not re.fullmatch(r"[!-~]+", client+contact):
        raise ValueError("Check OAuth environment variables.")
    if not name or len(name)>100 or name in (".",".."):
        raise ValueError("Specify a character name.")
    conn = http.client.HTTPSConnection("api.pathofexile.com", timeout=25)
    try:
        conn.request("GET", "/character/poe2/" + quote(name, safe=""), headers={
            "Authorization": "Bearer " + token,
            "User-Agent": f"OAuth {client}/1.0.0 (contact: {contact}) PoE2AITheoryCrafter",
        })
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Character API returned HTTP {response.status}. Check authorization, name and rate limits before retrying.")
        data = response.read(MAX_BYTES + 1)
    finally:
        conn.close()
    return unpack(data, name)


def unpack(data, name=None):
    if len(data)>MAX_BYTES:
        raise ValueError("Character response exceeds 16 MiB.")
    obj = json.loads(data)
    c = obj.get("character", obj) if isinstance(obj, dict) else None
    if not isinstance(c,dict) or not c.get("name") or (name and c["name"] != name):
        raise ValueError("Missing or unexpected character in PoE2 API response.")
    if (c.get("realm", "poe2") != "poe2" or not isinstance(c.get("passives"),dict)
            or not isinstance(c.get("equipment"),list) or not c.get("class") or not c.get("level")):
        raise ValueError("Use the detailed PoE2 character response with passives and equipment.")
    for field in ("skills","jewels"):
        c.setdefault(field, [])
    for field in ("specialisations","skill_overrides","jewel_data","quest_stats"):
        c["passives"].setdefault(field, {})
    c["passives"].setdefault("hashes", [])
    c.setdefault("league","Standard")
    return c


_IMPORT = """
local c = require('dkjson').decode(pob_xml)
newBuild()
build.importTab.controls.charImportItemsIgnoreWeaponSwap.state = false
build.importTab:ImportPassiveTreeAndJewels(c)
build.importTab:ImportItemsAndSkills(c)
build.buildFlag = true
runCallback('OnFrame')
assert(not launch.promptMsg, launch.promptMsg)
print(pob_result_prefix .. require('dkjson').encode(assert(build:SaveDB('code'))))
"""


def convert(character):
    """Build a fresh XML. A separate client handles authentication and token renewal."""
    cmd = [sys.executable, "-c", "import sys;sys.path.insert(0,sys.argv[1]);"
           "from arena.sync import engine,_IMPORT;engine._calculate_worker(script=_IMPORT)", str(engine.ROOT)]
    engine.require_runtime()
    env = engine.worker_environment()
    try:
        proc = subprocess.run(cmd, cwd=engine.calculation_source(), env=env,
                              input=json.dumps(character).encode(), capture_output=True, timeout=90)
    except subprocess.TimeoutExpired:
        raise ValueError("PoB import timed out.") from None
    if proc.returncode == 0:
        for line in proc.stdout.splitlines():
            if line.startswith(engine.RESULT_PREFIX.encode()):
                xml = json.loads(line[len(engine.RESULT_PREFIX):]).encode()
                builds.parse_build(xml)
                return xml
    raise ValueError("PoB could not import that character. Try saving it in the desktop planner.")


def _run(args):
    if args.file:
        with args.file.open("rb") as f:
            c = unpack(f.read(MAX_BYTES+1))
    else:
        c = fetch_character(args.name)
    builds._write_output(args.output, convert(c))
    print(f"Saved a new snapshot to {args.output}. Inspect the selected skill and configuration before evaluating.")


def register(commands):
    cmd = commands.add_parser("character", help="Convert a detailed PoE2 character API response to a new PoB XML")
    src = cmd.add_mutually_exclusive_group(required=True)
    src.add_argument("--file", type=Path, help="Local PoE2 character JSON")
    src.add_argument("--name", help="Online lookup via your registered public OAuth client")
    cmd.add_argument("-o", "--output", type=Path, required=True)
    cmd.set_defaults(run=_run)
