# PoE2 AI assisted theory crafter with Autoshop 1.0

Give an AI agent a Path of Building 2 export and a goal. It can inspect the character, test new gear and supports, compare enemy settings, and return a local HTML report and separate PoB files. The same calculations drive a local browser dashboard.

This is an unofficial community project. It is not affiliated with or endorsed by Grinding Gear Games.

## Start with an agent

Clone this repository, open it in an agent workspace and give the agent a request like this.

> Read AGENTS.md. My build is in work/builds/current.xml. I keep dying in maps and have 20 exalted orbs. Compare my clear skill and boss skill separately. Test the most valuable changes first, preserve my resistance caps and attribute requirements, and show me the cost and tradeoffs. Leave the original unchanged.

Swap in any class, ascendancy, skill or budget. [Agent instructions](AGENTS.md) cover the analysis workflow, evidence and limitations. [More example tasks](docs/recipes.md) cover gear, passive trees, bossing and skill experiments. No AI subscription, model key or agent framework is required by this repository.

## Shop for upgrades

Autoshop tests up to 100 items at a time against the player's actual build. Paste English item text or run the [offline shopping demo](docs/shopping.md#try-a-practice-search). Live searches need a [separately configured listing provider](docs/integrations.md#listing-providers). The tool never buys anything.

Give your agent this starting prompt and adjust the goals and budget.

> Read AGENTS.md and docs/shopping.md. My PoB export is in work/builds/current.xml. I have 20 exalted orbs and 12,000 gold in total. Keep my weapons. Help me survive maps without sacrificing clear speed. Check the league, available listing source and my current equipment first. Test combinations in PoB, check requirements after each purchase and give me the best affordable first buy, a fallback and a table of remaining costs. If you cannot verify live offers, tell me which filters to use and rank the items I supply. Keep my original file unchanged.

The [shopping playbook](docs/shopping.md) covers search presets, damage and defence checks, gold fees, sold listings and purchase order. Agents can also [search, refresh and rank with Python](docs/integrations.md#search-refresh-and-rank).

## Run locally

Use 64-bit Windows with 64-bit Python 3.11 or newer for fresh calculations. The application uses the Python standard library. PowerShell setup downloads checksum-pinned [PoB Community for PoE2 v0.26.0](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases/tag/v0.26.0) and its headless wrappers. The release archive is about 422 MB. It stays under the ignored `vendor/` folder.

```powershell
.\setup-pob.ps1
py theorycraft.py pob status
py theorycraft.py import-build spark -o work/builds/spark.xml
py -m arena
```

Open [the local dashboard](http://127.0.0.1:8754) or double-click **Launch Theory Crafter.bat**. **Launch PoB.bat** opens the separate portable planner. Use `.\setup-pob.ps1 -HeadlessOnly` to skip desktop extraction. Both setup modes download the same archive. The service binds to loopback. Stop with Ctrl+C. Set `POE2_WORKBENCH_PORT` before launch to change the port.

### Bring your own character

1. Save a fresh character through PoB2's Import/Export Build tab or use a build the player supplied. Save edits before importing.
2. Put its XML in `work/builds/`, or save it in this installation’s `vendor/pob/portable/Builds/`. To import a file, PoB share code or HTTPS pobb.in URL use `import-build` below. The importer refuses to overwrite a file.
3. Select **Reload files**. Choose a character, its primary and optional secondary groups, then a target. Each file has its own snapshot history. The dashboard preserves the active equipment and weapon set. Change sets in PoB and save separate files to compare them.

```powershell
py theorycraft.py import-build "C:\Games\build.xml" -o work/builds/current.xml
py theorycraft.py build-list
py theorycraft.py build-summary work/builds/current.xml --json
py theorycraft.py analyze work/builds/current.xml --skill 1 --enemy normal --enemy-level 73 --distance 5
```

Pick group numbers from the actual summary. The command above uses group 1 as an illustration. A `.build` file from the in-game planner contains targets and hints. Use `planner` to inspect it, then test changes on a real PoB XML.

**Other operating systems** can use Python 3.11+ for local XML and share-code processing, saved-stat comparisons, saved HTML reports and database lookups. Replace `py` with `python3`. A fresh PoB calculation, the dashboard's calculation service and the bundled installer currently require Windows. No simulated results are substituted when the engine is unavailable.

## What you can do

| Task | How it works |
| --- | --- |
| Character analysis | Inspect active groups, gear, attributes, defences, damage, resources, conditions and minion output where PoB exposes it. |
| Gear upgrades | Paste up to 100 English item tooltips or a JSON list. PoB equips each candidate in memory. Rank by selected damage, hit, minion damage, Life or ES and flag incompatible items. |
| Boss simulator | Select one of 28 sourced profiles or a generic target. Vary damage uptime and health. The Lightning Arrow and Lightning Rod pair also has a dedicated trigger and overlap simulator. |
| Campaign | Use the [reward checklist](Campaign-Rewards.md) or the per-build browser tracker. Confirm claimed bonuses and check for existing quest settings. |
| Guides | Inspect a Build Planner file or variant ZIP. Generate an offline comparison with `report`. Run `py render_guide.py` for a worked Stormweaver progression in `work/stormweaver.html`. |
| Research | Search local PoB data, mechanics and the PoE2DB starter cache. Fetch specific missing item pages on demand. See [data sources](NOTICE.md). |

## Try a complete experiment

The four included examples cover spells, melee, bows, minions and damage over time. They contain no player accounts and are intentionally unoptimised. These commands compare the first linked support and rank example rings.

```powershell
py theorycraft.py examples
py theorycraft.py analyze spark --skill 1 --secondary 2
py theorycraft.py analyze minions --skill 1 --secondary 2
py theorycraft.py skill-variant spark --skill 1 --add "Lightning Mastery" -o work/trial.xml
py theorycraft.py compare spark work/trial.xml --stat TotalDPS --json
py theorycraft.py report spark work/trial.xml -o work/comparison.html
py theorycraft.py rank spark --slot "Ring 1" --metric life --items examples/rings.json
```

The report compares columns in input order and can hide unchanged stats. The rank test should place `life-40` above `life-10` and flag `too-high`. Reuse `examples/rings.json` as the candidate format. Use new filenames on repeated runs.

## Data and privacy

- The default workflow works with local files after setup. It never needs another application’s saved login. An optional user-authorized character API and local listing-provider interface are described in [integrations](docs/integrations.md). Autoshop 1.0 ranks items against your build. Live listing discovery requires a provider. Manual ranking works without one.
- Put private inputs, generated XMLs, reports and experiments under `work/`. A report contains character stats, skill and support names. PoB share codes can contain the entire build, notes and import metadata. Review before sharing.
- The dashboard snapshots original XMLs under `work/arena/`. Campaign selections, shopping plans and experiment history use browser storage on this origin. Keep this service on your own machine.
- PoB's numbers depend on version, selected skill, configuration and weapon set. Distinguish sustained damage from a single hit or burst. Timings, overlap, uptime, immunity phases and market availability all need independent checks.

## Development

```powershell
py -m unittest discover -v
node arena/sim.test.js
node --check arena/main.js
py audit_release.py
```

Node 20+ is only needed for JavaScript tests. Python integration tests skip when the Windows engine is missing. Continuous integration runs offline tests on Windows and Linux. A manually triggered workflow also installs the pinned Windows calculator. See [release checks](docs/release.md) before sharing a fork.
