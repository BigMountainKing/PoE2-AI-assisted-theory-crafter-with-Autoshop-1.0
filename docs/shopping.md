# Autoshop playbook

Start with the player's problem. A faster clear skill, a larger hit on a boss and surviving a map can lead to three different purchases. Keep the current loadout as the free option. Recommend saving the currency when the sample contains no worthwhile upgrade.

| What you have | Where to start |
| --- | --- |
| A fresh clone | [Install, import the player's build and verify PoB trade](../README.md#start-here-if-you-are-the-ai-agent). |
| A signed-in PoB 2 window | [Search the current PoE2 league](integrations.md#signed-in-pob-2) with `py theorycraft.py pob-trade`. |
| No account connection | [Try the offline demo](#try-a-practice-search) to check local ranking. |
| In-game items, a trade page or a list from the player | [Rank copied items](#rank-copied-items). The calculator runs locally. |
| A trusted listing provider | [Search, refresh and rank](integrations.md#search-refresh-and-rank) from Python or use **Find gear on trade** in the dashboard. |
| A previous shopping list | [Recheck the plan](#when-a-listing-changes) against the latest equipment and remaining funds. |

## Try a practice search

After [installing the Windows calculator](../README.md#run-locally), stop any running dashboard. Run these commands in a fresh PowerShell window at the project root. Skip the import if the example is already in the library.

```powershell
py theorycraft.py import-build spark -o work/builds/spark.xml
$env:POE2_TRADE_ADAPTER = (Resolve-Path -LiteralPath .\examples\demo_provider.py).Path
py -m arena
```

1. Select **spark**, its Spark skill and **Autoshop**. Look for **Offline demo**. The demo has its own plan. All items, IDs, fees and prices below are fictional.
2. Use **Ring 1**, **Life**, **Demo** league, **Lowest price**, **2 Exalted** maximum and two listings. Clear any extra filters. Select **Search trade**.
3. Compare the price order with the PoB results. The level 35 example already wears a ring with +20 life. Its starting life is **515** in PoB v0.26.0.

| Search order | Item | Price | Gold | Life after swap | Change | Decision |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | Demo Ring 10 | 1 ex | 300 | 504 | −11 | Keep the equipped ring |
| 2 | Demo Ring 40 | 2 ex | 800 | 536 | +21 | Best for life if both costs fit |

4. Select **Save to plan** on Demo Ring 40. With 2 ex and 800 gold, both balances should reach zero. Reduce **Gold available** to 700. Wait for another 100 gold or find a different upgrade. Buying the cheaper ring would make this character weaker.
5. **Refresh planned listings** rechecks the offer. **Test in PoB** previews the swap on Character. **Return to file** clears preview changes.

Stop with Ctrl+C and close the practice shell to leave demo mode. Start the dashboard normally for pasted items or configure a [real listing source](integrations.md#listing-providers). The demo never queries the market.

## Establish the baseline

For a real request, check what the player already supplied. Ask only for missing details that affect the recommendation.

| Check | Record |
| --- | --- |
| Character | Latest save, level, class, active set, clear and boss groups, intended attacks, spells or minions, locked slots and owned alternatives. Separate bought items from equipped items. |
| Goal | Main bottleneck, must-keep mechanics, minimum movement speed, defence targets and acceptable losses. Decide whether to include future levels. |
| Market | League, platform, source, total budget per currency, spendable gold and known exchange rates. Keep currencies separate without a confirmed rate. |
| Conditions | Enemy, level, distance, buffs, charges, ailments, custom modifiers, campaign penalties and permanent rewards. Match the player's sheet before changing them. |

```powershell
py theorycraft.py build-list
py theorycraft.py build-summary work/builds/current.xml --json
py theorycraft.py loadout work/builds/current.xml
py theorycraft.py analyze work/builds/current.xml --skill 1 --enemy normal --enemy-level 73 --distance 5
```

Replace the example path, group and enemy settings. Use `slots` from **analyze** to pick the exact active slot, including `Weapon 1 Swap` where applicable. Keep the same settings within each comparison. For different weapon sets save separate PoB exports and repeat the test.

## Search for useful candidates

Search the PoE2 trade API through [signed-in PoB](integrations.md#signed-in-pob-2) first. Leave the league blank for the current softcore challenge league. Always record the resolved league. Use the player's explicit league when given. For comparable prices, keep the modifiers that drive value for that build, such as damage, attack speed and relevant skill levels. Leave out incidental light radius or reduced requirements unless the build depends on them. Check actual equip requirements on the finalists. If live access fails, explain the issue and use supplied offers. Never present a practice run, cached price or suggested stat target as an available listing.

**Search order determines which items reach PoB.** A standard search takes the first requested IDs in provider order, up to 100, then fetches details in groups of ten. There may be fewer usable rows. **Highest DPS** can miss lower-DPS weapons with better modifiers for this skill. PoB only ranks the sample it receives.

1. Set a per-item ceiling within the total budget. Start with the current required level as the maximum. Required level and item level are different. Use a minimum only to focus a noisy sample, then remove it for a second pass. Separate future-level upgrades and show how long the player must wait.
2. Choose the slot and category explicitly. Weapon defaults are bow and quiver. Clear stale base, minimum DPS, attribute and movement filters when switching slots. Enter attribute limits yourself where needed. Only blank bow Dexterity and maximum level inherit character values in the UI.
3. Start with a small sample, for example 20. Save promising offers before changing searches. Try a second ordering or a different constraint when the shortlist is weak. Deduplicate by listing ID and check for the same underlying item across queries. Respect provider limits.

| Goal | Searches to combine | What to verify in PoB |
| --- | --- | --- |
| Attack weapon | Compare **Highest DPS**, **Physical DPS** and **Lowest price**. Add a preferred base or speed filter on the trade site. | Skill damage, hit chance, attack speed, mana and offhand compatibility. |
| Bow and quiver | **Mixed bow search** samples DPS, rod modifiers, projectile levels and elemental attacks. Run **Additional arrows** and **Arrow speed & damage** separately. Compare both quiver weightings and a cheap pass. | Test each slot and the pair. Measure clear and triggered damage separately. More projectiles can help setup without multiplying a single hit. |
| Caster, minion or damage over time | Search trade for skill levels and relevant spell, minion or ailment modifiers. Paste the results. Weapon attack DPS is a poor proxy here. | Select the right skill and metric. Verify cast rate, Spirit, summons, uptime and resource costs. |
| Survival and movement | Combine defensive, life, resistance and lowest-price searches where available. For boots set a minimum movement speed. | Check each resistance separately, life, ES, mitigation, movement and the attribute lost with the old item. Total elemental resistance can hide a gap. |
| Unique, jewel or unusual slot | The built-in provider query requests securable rares. Search manually for the exact item and rolls. | Use an exposed slot if available. Otherwise make a separate PoB export and compare it against the original. |

The [API field reference](integrations.md#search-fields) lists supported filters. Run a broad pass before tightening them. A strict weapon DPS floor can remove the very upgrade you are trying to find. Treat projected quality and rune changes as a second scenario with separate costs and eligibility checks.

## Rank copied items

**Dashboard.** Pick the build, primary skill, optional secondary and encounter. In **Autoshop**, choose **Replace slot** and **Rank by**, paste 1–100 English tooltips for that slot, then select **Rank pasted gear**. Each needs a `Rarity:` line. **Preview in build** applies a temporary change. Return to Autoshop to rank the next slot against that preview. Keep an external price list for pasted items since the dashboard assigns local IDs.

**Agent CLI.** Supply a UTF-8 JSON array with unique `id` and `raw` fields like [these rings](../examples/rings.json), or plain English tooltips separated by blank lines. Keep the original offer metadata for each ID. From the project root, this price-free example tests eligibility and creates a separate PoB trial.

```powershell
py theorycraft.py rank spark --skill 1 --slot "Ring 1" --metric life --items examples/rings.json
$trial = Join-Path 'work' ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $trial | Out-Null
$items = Get-Content -Raw -Encoding UTF8 examples/rings.json | ConvertFrom-Json
($items | Where-Object id -eq 'life-40').raw | Set-Content -Encoding UTF8 "$trial/ring.txt"
py theorycraft.py variant spark --slot "Ring 1" --item "$trial/ring.txt" -o "$trial/ring.xml"
py theorycraft.py analyze "$trial/ring.xml" --skill 1
py theorycraft.py report spark "$trial/ring.xml" --skill 1 -o "$trial/comparison.html"
```

Expect `life-40` first. Exclude `too-high` because it requires level 70, even if it displays a large life value. For real candidates join scores to prices and links by ID, never by array position. Pass a single raw tooltip to `variant`. The HTML report uses saved scenarios, so repeat any temporary enemy overrides on both `analyze` commands.

| Objective | CLI metric | Interpretation |
| --- | --- | --- |
| Clear or sustained damage | `dps` | Primary skill combined DPS with total DPS fallback. Also check speed, coverage, costs and hit chance. |
| Single hit, damage over time or minions | `hit`, `dot`, `minionDps` | Use the matching skill group. Investigate missing or zero values and confirm summon counts. |
| Lightning Arrow and Lightning Rod together | `arrow`, `rod` | Arrow combined DPS and rod average damage per activation use different units. Model triggers and overlap separately in Boss simulator. |
| Life or energy shield | `life`, `es` | Verify the remaining defensive stats with `analyze`. A single stat cannot certify survivability. |

## Build a purchase order

1. Remove errored, incompatible, stale and unaffordable rows. Retain sidegrades that solve a specific constraint, such as enough Strength to replace a belt. Consider both ring positions. Compare each candidate with keeping the slot unchanged.
2. Shortlist a few different solutions per slot. Test promising pairs or sets within both budgets. Chain `variant` files by using the previous output as the next input. Keep alternative branches separate. Run `analyze` after each step. Never add individual upgrade percentages together.
3. Recheck equipped gems and gear, Str/Dex/Int against requirements, Spirit, mana, sockets, offhand, capped and uncapped resistances, life and ES. Inspect the original tooltip for conditional modifiers or rune effects that the imported version may miss. Test normal enemies and bosses separately.
4. Choose a safe first purchase that improves the priority goal on its own. If a ring supplies Dexterity needed after a belt swap, equip it first. If neither swap works alone, label the pair as dependent and show the combined cost before recommending it.
5. Show the next affordable step and what remains after each buy. Record currencies separately from gold. Unknown fees mean affordability is unverified. Only include exchanges the player has agreed to and state the rate used.

## When a listing changes

- With a provider, use **Save to plan** and **Refresh planned listings** or [refresh by query ID](integrations.md#search-refresh-and-rank). The plan tracks totals and does not enforce spending limits. Unavailable rows retain their last cost until skipped or removed.
- If an offer disappears, verify whether the player bought it. Mark it **Purchased**, **Already owned** or **Skip** as appropriate. Recheck price, fee, rolls and availability before recommending a substitute. Keep equipped purchases in the new baseline and deduct pending purchases only once.
- After gear changes, import a fresh save or clearly label the preview. Rerun the remaining slots with the updated budget and constraints. A replacement for a sold belt may change which ring is worth buying.

## Give the player a decision

Lead with **buy now**, **wait** or **keep current**, and why. State the league, platform, time checked, sample size, eligible count and whether the numbers are calculated, estimated or unverified. Show the best fallback separately so it is excluded from totals.

| Order | Slot and item | Price | Gold | Change vs previous step | Funds left | Source and identifying rolls |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Ring 1 · Demo Ring 40 | 2 ex | 800 | +21 life | 0 ex, 0 gold | Offline example · +40 life |

Use an exact listing link when verified. A provider's `link` normally opens a search. Label it **Trade search** and include name, base, price and distinguishing rolls so the player can locate the offer. If the source supplies no usable URL, give reproducible filters. Finish with final stats vs the starting build, combined costs, dependencies and any remaining risks.
