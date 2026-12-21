# Optional integrations

PoB XML import, local ranking and the dashboard work without an account connection. This repository never opens a PoB settings file or reuses another application's OAuth client.

## Character import

The simplest workflow is to save the character in the desktop planner, then use `import-build` or **Reload files**. For a detailed [PoE2 Get Character](https://www.pathofexile.com/developer/docs/reference#characters) JSON response already available to the player, run the following.

```powershell
py theorycraft.py character --file work/character.json -o work/builds/new-snapshot.xml
py theorycraft.py build-summary work/builds/new-snapshot.xml --json
```

For maintainers with a registered public OAuth client, `character --name` makes one read-only request to `api.pathofexile.com/character/poe2/<name>`. Follow [GGG's API policy](https://www.pathofexile.com/developer/docs) and [OAuth documentation](https://www.pathofexile.com/developer/docs/authorization). The operator supplies `POE2_CLIENT_ID`, `POE2_CONTACT` and a short-lived `POE2_ACCESS_TOKEN` with `account:characters` through the local process environment. Use the registered client’s authorization flow. The application supplies no bundled credentials, token store or token renewal. Never send secrets through chat or command line arguments.

```powershell
py theorycraft.py character --name "CharacterName" -o work/builds/second-snapshot.xml
```

Each snapshot is written once. Select the correct socket group after import. The API response may omit in-game toggles or rewards. When a request fails, check authorization and rate limits before retrying. The dashboard does not expose authenticated character requests.

## Listing providers

Start with the [shopping playbook](shopping.md) for goals, budgets and selection. Choose a source before promising live prices.

| Source | How to use it |
| --- | --- |
| Pasted items | In **Autoshop**, paste English tooltips from [trade](https://www.pathofexile.com/trade2) or PoB, or [candidate JSON](../examples/rings.json), then choose **Rank pasted gear**. No provider needed. |
| Offline demonstration | [Demo provider](../examples/demo_provider.py) simulates two rings. All prices, fees and IDs are fictional. Never present demo results or links as purchase options. |
| Live listings | Supply your own trusted Python adapter for a permitted listing source. No live provider ships with this project. The character API token does not enable shopping. |

### Search, refresh and rank

Run the whole block in a fresh PowerShell window at the repository root. It passes the embedded Python script to `py -` and saves fresh offers under `work/`. No dashboard or live service is needed. Ranking requires the [Windows PoB calculator](../README.md#run-locally). Close the practice shell when finished to discard its demo setting.

```powershell
$env:POE2_TRADE_ADAPTER = (Resolve-Path -LiteralPath .\examples\demo_provider.py).Path
$offers = 'work/demo-rings-' + [guid]::NewGuid().ToString('N') + '.json'
@'
import json
import sys
from pathlib import Path
from arena.trade import search

request = dict(league="Demo", slot="Ring 1", preset="cheap", currency="exalted",
               price=2, level=35, limit=2)
result = search(request)
rows = result["rows"]
if not rows:
    raise SystemExit("No matches. Check league, category and filters.")

# Refresh one group of up to ten offers from the same query, slot and league.
fresh = search(dict(action="refresh", league=request["league"], slot=request["slot"],
                    queryId=rows[0]["queryId"], ids=[r["id"] for r in rows]))
print("Missing", fresh["missing"])
items = [r for r in fresh["rows"] if r["available"]
         and r["price"]["currency"] == request["currency"]
         and r["price"]["amount"] <= request["price"]]
if not items:
    raise SystemExit("No priced offers in budget after refresh.")
for r in items:
    print(r["id"], r["name"], r["price"], r["fee"], r["checked"])
path = Path(sys.argv[1])
path.parent.mkdir(exist_ok=True)
with path.open("x", encoding="utf-8") as out:
    json.dump(items, out)
'@ | py - $offers
if ($LASTEXITCODE -ne 0) { throw "Search failed. Stop before ranking." }
py theorycraft.py rank spark --skill 1 --slot "Ring 1" --metric life --items $offers
```

Price order starts with `demo-10`. With the bundled Spark build and PoB v0.26.0, life starts at 515. PoB ranks `demo-40` first at **536 (+21)** and `demo-10` second at **504 (−11)**.

Match scores to offers by `id` for prices, fees, modifiers, links and check times. Exclude rows with `error` and flag unknown fees. A missing ID means the provider did not return it. A price alone cannot guarantee availability.

For a real search, substitute the reviewed provider path, league, filters, build, skill, active slot, metric and file prefix. Confirm the provider's platform. Save the league alongside results. The example refreshes just one query. Group larger samples by `(league, slot, queryId)`, refresh shortlisted IDs in batches of 1–10, then rerank changed items. Use each row's query ID, especially for mixed searches. A `link` opens search results only when the provider supplies a compatible official query ID. The demo returns no trade links.

### Dashboard and troubleshooting

After setting the variable, start or restart `py -m arena` in the **same shell**. From another terminal, check the running server at its displayed port.

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8754/api/status'
```

- `trade: false` means paste-only mode. `trade: true` means a path was configured. Check `demo` before interpreting any prices. If true, the server is using the bundled simulation. Otherwise, verify the provider with a small query. To disable it, stop the server, run `Remove-Item Env:POE2_TRADE_ADAPTER` and relaunch.
- The dashboard sends the same search and refresh objects to `POST /api/trade`. Use the exact local origin as the `Origin` header, `Content-Type: application/json` and a JSON object smaller than 1,200,000 bytes. A 403 signals a host, origin or content-type mismatch. For a 400, read the JSON `error`.
- **Provider unavailable** can mean a failed process, timeout, excessive output or invalid JSON. Check configuration and provider quotas before retrying. Fall back to pasted items when the source is unavailable. Distinguish a failed query from a successful query with zero matches.

### Search fields

The [query builder](../arena/trade.py) requests rare, `securable` items. To inspect a single preset offline, use `from arena.trade import make_query` and `print(make_query(request))` in Python. The `mixed` bow preset runs several queries through `search()`. PoB scores the returned sample.

| Fields | Meaning |
| --- | --- |
| `league`, `slot`, `category`, `preset` | Set the league explicitly. Weapon slots default to bow and quiver. Specify e.g. `Weapon 1`, `weapon.wand`, `dps` for a wand. Use `cheap` for lowest price. |
| `price`, `currency`, `limit` | Maximum per item in `exalted`, `chaos`, `divine`, `regal` or `alchemy`. Default 10 exalted. Limit 1–100, default 20. Check gold and total budget separately. |
| `minLevel`, `level`, `str`, `dex`, `int` | Minimum and maximum **required** level (1–100), plus optional maximum attribute requirements. Recheck after removing the old item. |
| `base`, `minDps`, `life`, `resist`, `chaosRes`, `move` | Base type, weapon DPS floor and optional minimum life, total elemental resistance, chaos resistance and movement speed. Total resistance can hide a shortfall in one element. |

Use these exact preset strings in Python. The display labels in Autoshop are longer.

| Slot and category | Supported presets |
| --- | --- |
| `Weapon 1` with `weapon.bow` | `mixed`, `dps`, `physical`, `deadeye` (rod modifiers), `swift` (speed and damage), `elemental`, `gem` (projectile levels), `extra` (additional arrows), `cheap` |
| Other weapons, e.g. `Weapon 1` with `weapon.wand` | `dps`, `physical`, `cheap` |
| `Weapon 2` with `armour.quiver` | `rod`, `fast`, `cheap` |
| `Helmet`, `Body Armour`, `Gloves`, `Boots`, `Belt`, `Amulet`, `Ring 1`, `Ring 2` | `defence`, `life`, `resist`, `cheap`. Omit category for these slots. |

Search with `Weapon 1` or `Weapon 2` even for a swap set. Use the exact active slot from `analyze` when **ranking**. To inspect the filters without calling a provider, run this at the project root.

```powershell
py -c "from arena.trade import make_query; import json; print(json.dumps(make_query(dict(slot='Boots',preset='cheap',level=70,price=5,currency='exalted',move=25,resist=30)),indent=2))"
```

### Provider contract

`POE2_TRADE_ADAPTER` must point to an absolute `.py` path. Review it before use. It runs with your user permissions and inherits the application environment except for `POE2_ACCESS_TOKEN`. Keep secrets out of build files, output and logs. The [bridge](../arena/sync.py) launches a new process per operation. Read one UTF-8 JSON object from stdin and write one JSON object to stdout. Each call has a 40-second timeout and 16 MiB output limit. The provider controls its source, permissions, quotas and backoff across calls. These paths identify local adapter operations.

| Operation | Input | Output |
| --- | --- | --- |
| Search | `path` of `search/poe2/<encoded league>` and `body` with a query and sort | `id`, `result` containing ordered listing IDs and `total` |
| Read up to ten offers | `path` of `fetch/<comma-separated IDs>?query=<id>` and `body` set to null | `result` containing entries with `id`, `item` and `listing` |

Use opaque query and listing IDs matching `[A-Za-z0-9_-]{1,1500}`. Keep the listing `id` separate from `item.id`. Each item needs `id`, `baseType` and `ilvl`. Include its actual rarity, name, requirements, properties, modifiers and sockets for accurate scoring. Each requirement or property uses the first value in a shape like `{"name":"Level","values":[["10",0]]}`. Supply `listing.price` as `{"amount":2,"currency":"exalted"}` and `listing.fee` as a gold amount when known. Inspect the normalized `raw` tooltip against the source before recommending an item. The integration provides no purchase, whisper or game-input action.

## Local data

`work/arena/cache/` holds numeric calculation results keyed by the request and installed engine files. `work/arena/snapshots/` holds copies of source XMLs. Browser storage contains per-build plans, scenario history and campaign choices. Wiping a working directory can destroy local saves. Make a separate backup before removing any installation.
