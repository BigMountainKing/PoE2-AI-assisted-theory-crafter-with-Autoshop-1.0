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

The default **Gear** workflow accepts item text from the [official trade site](https://www.pathofexile.com/trade2) or PoB, and JSON such as [the ring samples](../examples/rings.json). No remote market provider is included or enabled by default.

An operator with their own permitted listing source can connect it with `POE2_TRADE_ADAPTER`. Use an absolute path to a trusted local Python script that you reviewed. Restart the dashboard to expose the extra controls. The script executes as your user. Treat it as trusted code, separate from user-provided build data. The application passes the operator's environment except for `POE2_ACCESS_TOKEN`. Keep any secrets out of build files, provider output and logs.

The interface sends one UTF-8 JSON document on standard input and expects a UTF-8 JSON object on standard output. The paths below identify logical operations to the adapter. The adapter chooses its data source. It must enforce its own permissions, quotas and backoff.

| Operation | Input | Output |
| --- | --- | --- |
| Search | `path` of `search/poe2/<encoded league>` and `body` with a query and sort | `id`, `result` containing ordered listing IDs and `total` |
| Read up to ten offers | `path` of `fetch/<comma-separated IDs>?query=<id>` and `body` set to null | `result` containing entries with `id`, `item` and `listing` |

See `arena/trade.py` for the expected item, property, requirement, price and fee fields. Provider IDs are treated as opaque tokens. Trade links only resolve when a provider supplies compatible official query IDs. Search presets affect sampling. Local PoB scoring determines the final ranking. Requests time out after 40 seconds. The integration contains no purchase, whisper or game-input action.

## Local data

`work/arena/cache/` holds numeric calculation results keyed by the request and installed engine files. `work/arena/snapshots/` holds copies of source XMLs. Browser storage contains per-build plans, scenario history and campaign choices. Wiping a working directory can destroy local saves. Make a separate backup before removing any installation.
