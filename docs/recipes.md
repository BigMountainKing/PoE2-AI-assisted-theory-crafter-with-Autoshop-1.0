# Agent recipes

All commands run at the repository root. Paths after `-o` must be new. Group numbers count socket groups in the active skill set. Disabled groups can leave gaps. Check `groups` in the analysis output before choosing a number.

## Compare an item with the equipped one

```powershell
py theorycraft.py loadout slam
py theorycraft.py loadout slam --slot "Ring 1"
py theorycraft.py variant slam --slot "Ring 1" --unequip -o work/no-ring.xml
py theorycraft.py compare slam work/no-ring.xml --stat Life --json
py theorycraft.py variant slam --slot "Ring 1" --item work/ring.txt -o work/new-ring.xml
py theorycraft.py analyze work/new-ring.xml --skill 1
```

Use the exact slot name printed for this build. For multiple replacements, start each new variant from the preceding one. The browser's equipment preview can also combine slots. Use `rank` for slot validation and eligibility checks. A raw XML variant is a proposed edit and still needs PoB verification.

## Rank many items

Use the [shopping playbook](shopping.md) to build a shortlist and verify the purchase order. Start with a [live PoE2 search through signed-in PoB](integrations.md#signed-in-pob-2). The [offline walkthrough](integrations.md#search-refresh-and-rank) includes runnable search and refresh requests.

```powershell
py theorycraft.py rank bow --skill 1 --secondary 2 --slot "Weapon 1" --metric rod --items work/bows.json --enemy boss --distance 2
py theorycraft.py rank spark --skill 1 --slot "Ring 1" --metric life --items examples/rings.json
```

Supply a UTF-8 JSON array of one to 100 objects with unique `id` and English `raw` tooltip text. Blank-line-separated item tooltips also work in the CLI. A candidate can carry a local ID that links back to a separate price list. Ranking uses calculated stat changes. Filter the supplied sample by currency, total price, gold, league and platform before ranking. The result cannot establish that an item is still for sale.

Metrics include `dps` (PoB CombinedDPS with TotalDPS fallback), `hit`, `dot`, `minionDps`, `life`, `es` and two metrics for the specialised pair, `rod` and `arrow`. PoB may expose different outputs per skill. For other objectives, make a variant and select named stats with `analyze --stat`. Investigate zero or absent metrics before reporting.

## Change links and test coverage

```powershell
py theorycraft.py pob search "Rapid Attacks" --kind gem
py theorycraft.py skill-variant bow --skill 1 --add "Rapid Attacks II" -o work/rapid.xml
py theorycraft.py skill-variant work/rapid.xml --skill 1 --replace "Rapid Attacks II" "Fork" -o work/fork.xml
py theorycraft.py analyze work/fork.xml --skill 1 --secondary 2 --enemy normal --distance 7
py theorycraft.py report bow work/rapid.xml work/fork.xml --skill 1 -o work/links.html
py theorycraft.py export-build work/fork.xml -o work/fork-code.txt
```

Use `--level` and `--quality` to alter the first gem in the group. `--remove "Fork"` removes a secondary socket by name. These tools test hypotheses and do not verify gem availability. The report recalculates the saved configurations. Temporary `analyze` overrides do not edit those configurations.

## Compare a guide with the player

1. Use a PoB share for a complete build or download a guide's Build Planner export. Keep the archive locally. Run `py theorycraft.py planner work/guide.zip` for a ZIP or `py theorycraft.py planner work/example.build` for one variant. This requires installed PoB data.
2. Read each variant's `nodes_by_set`. Set 0 contains shared nodes, and sets 1 and 2 contain weapon-specific nodes. Count shared costs once per set. Check `missing_attributes`, `unresolved_passives` and `unresolved_gems`. Planner equipment describes targets. It does not imply a character owns those rolls.
3. Compare the player's baseline, changed links on existing gear, then larger respecs and hypothetical gear separately. Use PoB for tree editing and save each plan to a new XML. Check that the correct passive tree, jewels and support groups survive reloading.
4. Generate an HTML report in the order the player should read the columns. It omits raw XML, local paths and notes. Share it only after reviewing its contents.

## Research and campaign

```powershell
py theorycraft.py pob search "Mind Over Matter" --kind mechanics
py theorycraft.py db item Goldrim --offline --json
py theorycraft.py db search resistance --field mod --json
py theorycraft.py bosses
py theorycraft.py analyze slam --enemy "The Rust King" --skill 2
```

`--stage 0` sets zero resistance penalty. `--stage 6` sets −60%. Both preserve quest flags. Inspect the [campaign checklist](../Campaign-Rewards.md) and the player's uncapped character sheet when reconstructing missing bonuses.

The editable historical Stormweaver example lives in `guide/`. Run `py render_guide.py` for an offline HTML guide. `examples/references.json` links the original public builds. The optional `--reference` argument expects the matching archived Stormweaver XML and embeds that file in the output for the historical ring benchmark. Keep the result private unless reviewed.
