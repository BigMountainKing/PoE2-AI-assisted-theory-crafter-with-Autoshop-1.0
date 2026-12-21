"""First-run checks for the player and their AI agent. Run via bootstrap.ps1."""
import argparse
import json
import subprocess
import sys
import time

import engine
from . import first_build, sync, trade


def open_planner():
    """Keep PoB alive across the player's sign-in and the agent's verification turn."""
    proc = subprocess.Popen([sys.executable, "-m", "arena.pob_bridge"], cwd=engine.ROOT,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW)
    for _ in range(60):
        if sync.pob_status() != "offline":
            return
        if proc.poll() is not None:
            raise ValueError("Autoshop could not start. Run Launch Autoshop.bat to see the launch error.")
        time.sleep(0.25)


def run(build=None, league=None, *, check_only=False, verify=False):
    engine.require_runtime()
    if not engine.EXE.is_file():
        raise ValueError(r"Portable PoB 2 missing. Run .\bootstrap.ps1 without switches.")
    result = dict(game="PoE2", engine=engine.source_version(), next=[], capabilities=[])
    if engine.calculate("spark").get("Life") != 515:
        raise ValueError("Calculator self-test failed. Check the pinned PoB 2 installation.")
    result["capabilities"].extend(["Calculate PoB 2 builds", "Compare gear, gems and skills",
                                    "Rank pasted items", "Create local HTML comparison reports"])
    if check_only:
        result.update(status="local-check-passed", liveSearchVerified=False)
        return result

    steps = result["next"]
    if not verify and sync.pob_status() == "offline":
        try:
            open_planner()
        except (OSError, ValueError) as error:
            steps.append(str(error))

    # Review a supplied or unambiguous local build even if live trade is unavailable.
    try:
        player = first_build.review(build)
    except (OSError, ValueError, RuntimeError) as error:
        player = dict(ready=False, instructions=str(error))
    result["build"] = player
    result.update(mode=sync.trade_mode(), session=sync.pob_status(), liveSearchVerified=False)
    if result["mode"] != "pob":
        steps.append("An adapter overrides PoB. Use a fresh shell without POE2_TRADE_ADAPTER for verification.")
    else:
        try:
            result["league"] = trade.resolve_league(league)
        except ValueError as error:
            steps.append(str(error) + " Pass -League with the player's exact PoE2 league.")
        if result["session"] == "offline":
            steps.append("Open Launch Autoshop.bat, open a build and keep that PoB window running.")
        elif result["session"] != "authenticated":
            steps.append("In this PoB window select New or open a build, then Import/Export Build > "
                         "Authorize with Path of Exile. Complete sign-in there and keep the build open.")
        elif result.get("league"):
            try:
                sample = trade.search(dict(slot="Boots", league=result["league"], price=1,
                                           currency="divine", preset="cheap", limit=1))
                result.update(liveSearchVerified=True, sampleRows=len(sample["rows"]), checked=sample["checked"])
                result["capabilities"].append("Search live PoE2 listings through signed-in PoB")
                if sample["rows"]:
                    result["capabilities"].append("Fetch current offers for gear comparisons and price checks")
            except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
                steps.append(f"Live search unverified ({error}). Check Items > Trade for these items in PoB.")
    if not player["ready"]:
        steps.append(player["instructions"])
    result["status"] = "action-needed" if steps else "ready"
    if steps:
        steps.append("After completing the missing step, run bootstrap.ps1 -Verify.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", help="Player's XML, PoB code file or pobb.in URL")
    parser.add_argument("--league", help="Override the current PoE2 softcore league")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="Local engine test only")
    mode.add_argument("--verify", action="store_true", help="Repeat checks without launching another PoB")
    try:
        report = run(**vars(parser.parse_args()))
    except (ValueError, RuntimeError, OSError) as error:
        parser.exit(1, f"Setup check failed. {error}\n")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
