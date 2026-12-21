"""Exercise the pinned PoB 2 Trader, substituting only its network transport."""
from pathlib import Path
import subprocess
import sys
import unittest

import engine
from arena import pob_bridge

SCRIPT = r"""
local json = require("dkjson")
newBuild()
assert(main.mode == "BUILD" and build.itemsTab.tradeQuery.tradeQueryRequests)
local dir = pob_user_dir .. "/"
local function read(file)
    local h = assert(io.open(dir..file, "rb"), file)
    local raw = h:read("*a")
    h:close()
    return raw
end
local source = pob_xml:gsub('local dir = "[^"]+"', 'local dir = pob_user_dir .. "/"')
local tick = assert(loadstring(source))()
local now = 0
GetTime = function() now = now + 200 return now end
main.api.authToken = nil
tick()
assert(read("session") == "sign-in-required")
main.api.authToken = "fixture"
tick()
assert(read("session") == "authenticated")
local requests = 0
function launch:DownloadPage(url, callback, options)
    requests = requests + 1
    local data
    if requests == 1 then
        assert(url == "https://www.pathofexile.com/api/trade2/search/poe2/Test%20League", url)
        assert(json.decode(options.body).query.stats)
        data = {id="qid", total=1, result={"row"}}
    else
        assert(url == "https://www.pathofexile.com/api/trade2/fetch/row?query=qid", url)
        data = {result={{id="row", item={name="Example"}, listing={
            account={name="private"}, price={amount=1, currency="divine"}, fee=9}}}}
    end
    callback({header="HTTP/1.1 200 OK\r\n", body=json.encode(data)})
end
local function submit(id, message)
    message.id = id:rep(32)
    message.expires = os.time() + 60
    local h = assert(io.open(dir.."request.json", "wb"))
    h:write(json.encode(message))
    h:close()
    tick()
    tick()
    return json.decode(read(message.id .. ".json"))
end
local found = submit("a", {op="search", league="Test League",
    query='{"query":{"stats":[]},"sort":{"price":"asc"}}'})
assert(found.id == "qid" and found.result[1] == "row")
local row = submit("b", {op="fetch", ids="row", queryId="qid"}).result[1]
assert(row.item.name == "Example" and row.listing.fee == 9 and not row.listing.account)
assert(submit("c", {op="fetch", ids="../foo", queryId="qid"}).error)
assert(requests == 2)
print(pob_result_prefix .. "ok")
"""


@unittest.skipUnless(sys.platform == "win32" and (engine.RUNTIME / "lua51.dll").is_file(),
                     "Windows PoB required")
class NativeTraderTest(unittest.TestCase):
    def test_trader_queue(self):
        source = Path(pob_bridge.__file__).with_suffix(".lua").read_bytes()
        cmd = [sys.executable, "-c", "import sys;sys.path.insert(0,sys.argv[1]);"
               "import engine;engine._calculate_worker(script=sys.argv[2])", str(engine.ROOT), SCRIPT]
        proc = subprocess.run(cmd, input=source, capture_output=True, timeout=90,
                              env=engine.worker_environment(), cwd=engine.calculation_source())
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))
        self.assertIn(engine.RESULT_PREFIX + "ok", proc.stdout.decode(errors="replace"))
