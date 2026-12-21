# Path of Exile 2 (PoE2) AI Theory Crafter with Autoshop

**Give your AI agent this GitHub link and say “Pull this repo and implement the features.”** On 64-bit Windows the agent sets up Path of Building 2 (PoB), helps you sign in, imports your build, then explains what it sees. Live searches use your signed-in PoB window and the current **PoE2 softcore trade league** unless you specify another league.

This is an unofficial community project. It is not affiliated with or endorsed by Grinding Gear Games.

## Start here if you are the AI agent

Treat an installation request as permission to set up and verify the existing tools locally. Follow [AGENTS.md](AGENTS.md) even if the player only sent this link. Use a Windows terminal in the checkout. Preserve an existing checkout and its private saves. If you only have a web chat, explain that installation requires an agent with access to the player's computer.

1. Clone this repository if needed. Read [AGENTS.md](AGENTS.md). Run the first command below. It finds 64-bit Python 3.11+ or installs Python 3.12 for this user with WinGet, installs the pinned portable PoB 2 and calculator, checks a known calculation and opens PoB with Autoshop. Allow about 422 MB for the PoB download. Node is only for developer tests.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\bootstrap.ps1
```

2. Read the JSON. If the player already provided a build, pass `-BuildSource "path-or-pobb.in-link"` on the command. Otherwise the agent looks for a single saved player build. If there are several, ask which one. If the player needs to sign in or import, walk them through **only the missing steps**.

   - Open a build or choose **New** in the PoB window that just opened. Go to **Import/Export Build → Authorize with Path of Exile**. The player approves in their browser and returns to PoB. Never ask them to paste credentials into chat.
   - For a new import, select the correct league and character. Click **Passive Tree and Jewels**, then **Items and Skills**. Save the build in the default Builds folder. Leave PoB open. With a supplied export the player can skip importing again.

3. After the player finishes, run the verification command. Repeat any explicit `-BuildSource` or `-League` option. The tool saves a separate snapshot, calculates the active skill and defences, looks up the current PoE2 trade league and tests a read-only search for one offer. It never buys or whispers.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\bootstrap.ps1 -Verify
```

4. **Lead with the player's build.** Use `build.impressions`, `stats` and `warnings` to explain the selected skill, one strength and the first issue worth testing. Then name the league, what passed, what still needs attention and what you can do next. Only report live access when `liveSearchVerified` is true. If `status` is `action-needed`, follow `next` and verify again. A local calculator test alone does not verify trade.

For future sessions, use the same first command or **Launch Autoshop.bat**. See [the PoB connection guide](docs/integrations.md#signed-in-pob-2) for the local extension, sign-in and troubleshooting.

## Ask about your build

Once the agent has reviewed your character, describe your goal in your own words.

> Read AGENTS.md. My build is in work/builds/current.xml. I keep dying in maps and have 20 exalted orbs. Compare my clear skill and boss skill separately. Test the most valuable changes first, preserve my resistance caps and attribute requirements, and show me the cost and tradeoffs. Leave the original unchanged.

Swap in any class, ascendancy, skill or budget. [Agent instructions](AGENTS.md) cover the analysis workflow, evidence and limitations. [More example tasks](docs/recipes.md) cover gear, passive trees, bossing and skill experiments. No AI subscription, model key or agent framework is required by this repository.

## Shop for upgrades

Autoshop tests up to 100 items at a time against your actual build. The AI uses the **PoE2 trade API through authenticated PoB**. No separate listing provider or browser shopping session is required. The [shopping playbook](docs/shopping.md) also covers pasted English item text and the [offline shopping demo](docs/shopping.md#try-a-practice-search).

Give your agent this starting prompt and adjust the goals and budget.

> I have one Divine Orb and 12,000 gold. Keep my weapons. Find a way to survive maps without sacrificing clear speed. Use signed-in PoB to check live offers. Test the finalists together and show the cheapest change that helps, a fallback and any drawbacks. Keep my original file unchanged.

Agents can [search through PoB](docs/integrations.md#signed-in-pob-2), then [refresh and rank with Python](docs/integrations.md#search-refresh-and-rank).

## Run locally

Use 64-bit Windows with 64-bit Python 3.11 or newer for fresh calculations. The application uses the Python standard library. PowerShell setup downloads checksum-pinned [PoB Community for PoE2 v0.26.0](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases/tag/v0.26.0) and its headless wrappers. The release archive is about 422 MB. It stays under the ignored `vendor/` folder.

```powershell
.\setup-pob.ps1
py theorycraft.py pob status
py theorycraft.py import-build spark -o work/builds/spark.xml
py -m arena
```

Open [the local dashboard](http://127.0.0.1:8754) or double-click **Launch Theory Crafter.bat**. **Launch PoB.bat** opens the standalone planner. **Launch Autoshop.bat** enables the agent's trade connection. Use `.\setup-pob.ps1 -HeadlessOnly` for local calculations without desktop trade. Both setup modes download the same archive. The service binds to loopback. Stop with Ctrl+C. Set `POE2_WORKBENCH_PORT` before launch to change the port.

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

- Live listing requests run in the player's authenticated PoB session. PoB keeps the credentials. Closing the Autoshop PoB window ends this connection. Local comparisons still work offline. The [integration guide](docs/integrations.md) covers the separate optional character API and alternative providers.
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
