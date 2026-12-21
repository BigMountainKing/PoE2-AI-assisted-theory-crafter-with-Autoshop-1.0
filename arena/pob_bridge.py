"""Local listing requests for the opt-in PoB 2 Autoshop launcher."""
import hashlib
import json
import os
import re
import subprocess
import time
from urllib.parse import unquote
import uuid

import engine

MAILBOX = engine.ROOT / "work" / "pob-trade"
LAUNCH_HASH = "d0ed5877d66682fd6734b7f58d71f9beb3887c62771263d591fb421d4106ab57"
HOOK = b"""
-- Local Autoshop extension for the project's portable PoB 2 v0.26.0
if os.getenv("POE2_AUTOSHOP") == "1" then
    local init = launch.OnInit
    function launch:OnInit()
        init(self)
        if self.main and self.main.onFrameFuncs then
            self.main.onFrameFuncs.Autoshop = dofile("../../../arena/pob_bridge.lua")
        end
    end
end
"""
TIMEOUT = 60
ID = r"[A-Za-z0-9_-]{1,1500}"


def launch():
    """Run the pinned project copy with a temporary, version-checked Lua extension."""
    if not engine.EXE.is_file():
        raise ValueError(r"Run .\setup-pob.ps1 first to install portable PoB 2.")
    entry = engine.PORTABLE / "Launch.lua"
    original = entry.read_bytes().removesuffix(HOOK)
    if hashlib.sha256(original).hexdigest() != LAUNCH_HASH:
        raise ValueError("Unexpected Launch.lua. Use this project's unmodified PoB 2 v0.26.0.")
    MAILBOX.mkdir(parents=True, exist_ok=True)
    if pob_status() != "offline":
        raise ValueError("Autoshop is already open. Use the existing PoB window.")
    extended = original + HOOK
    # Only the child launched here enables the extension. Keep normal launches unchanged.
    staging = entry.with_name("Launch.autoshop.tmp")
    staging.write_bytes(extended)
    staging.replace(entry)
    try:
        return subprocess.call([str(engine.EXE)], cwd=engine.PORTABLE,
                               env={**os.environ, "POE2_AUTOSHOP": "1"})
    finally:
        # Preserve an upstream update or user edit made while the planner was open.
        if entry.is_file() and entry.read_bytes() == extended:
            staging.write_bytes(original)
            staging.replace(entry)


def pob_status():
    """Read only the extension heartbeat. A live search verifies server authorization."""
    flag = MAILBOX / "session"
    try:
        if 0 <= time.time() - flag.stat().st_mtime < 8:
            state = flag.read_text(encoding="ascii")
            if state in ("authenticated", "sign-in-required"):
                return state
    except (OSError, UnicodeError):
        pass
    return "offline"


def operation(path, body):
    if path.startswith("search/poe2/") and isinstance(body, dict):
        league = unquote(path.removeprefix("search/poe2/"))
        if (re.fullmatch(r"[\w .'-]{1,100}", league) and league.strip() not in ("", ".", "..")
                and isinstance(body.get("query"), dict) and isinstance(body.get("sort"), dict)):
            return dict(op="search", league=league, query=json.dumps(body, allow_nan=False))
    match = re.fullmatch(rf"fetch/({ID}(?:,{ID}){{0,9}})\?query=({ID})", path)
    if match and body is None:
        return dict(op="fetch", ids=match[1], queryId=match[2])
    raise ValueError("Expected a PoE2 search or a refresh of up to ten listings.")


def request(path, body):
    message = operation(path, body)
    state = pob_status()
    if state == "offline":
        raise ValueError("Open Launch Autoshop.bat and keep PoB running with a build open.")
    if state != "authenticated":
        raise ValueError("Sign in inside PoB 2 under Items > Trade for these items.")
    request_id = uuid.uuid4().hex
    pending = MAILBOX / "request.json"
    response = MAILBOX / (request_id + ".json")
    message.update(id=request_id, expires=int(time.time()) + TIMEOUT)
    try:
        handle = pending.open("x", encoding="utf-8")
    except FileExistsError:
        raise ValueError("PoB is handling another search. Wait for it to finish.") from None
    try:
        with handle:
            json.dump(message, handle)
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            if response.is_file():
                with response.open("rb") as src:
                    result = json.loads(src.read(16 * 1024 * 1024))
                if isinstance(result, dict) and isinstance(result.get("result"), list):
                    return result
                raise ValueError("PoB trade failed. Check sign-in, league and rate limits in PoB.")
            time.sleep(0.1)
        raise ValueError("PoB trade timed out. Check the Trader window and wait before retrying.")
    finally:
        pending.unlink(missing_ok=True)
        response.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        raise SystemExit(launch())
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
