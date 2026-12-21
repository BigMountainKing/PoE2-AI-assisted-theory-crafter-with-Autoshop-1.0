"""No personal saves, network or external credentials are used."""
from contextlib import redirect_stdout
import http.client
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import builds
import engine
import theorycraft
from arena import __main__ as server
from arena import model, sync, trade


def cli(*args):
    buf = io.TextIOWrapper(io.BytesIO(), encoding="utf8")
    with patch.object(sys,"argv",["theorycraft.py", *map(str,args)]), redirect_stdout(buf):
        theorycraft.main()
        buf.flush()
        return buf.buffer.getvalue().decode("utf8")


class WorkbenchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_examples_and_share_roundtrip(self):
        classes = set()
        for entry in builds.examples():
            raw, root = builds.load_build(entry["id"])
            self.assertEqual(raw, builds.load_build(builds.encode_build(raw))[0])
            summary = json.loads(cli("build-summary",entry["id"],"--json"))
            self.assertEqual([1,2],[g["id"] for g in summary["skill_groups"]])
            self.assertIsNone(root.find("Import"))
            classes.add(summary["class"])
        self.assertGreaterEqual(len(classes),3)

    def test_invalid_inputs(self):
        for value in (b"not a code", b"<PathOfBuilding><Build/></PathOfBuilding>",
                      b"<!DOCTYPE PoE><PathOfBuilding2><Build/></PathOfBuilding2>"):
            with self.assertRaises(ValueError):
                builds.parse_build(value)
        with self.assertRaises(ValueError):
            builds.load_build("https://not-pobb.invalid/build")

    def test_immutable_output(self):
        a=self.tmp/"a.xml"
        cli("import-build","spark","-o",a)
        original=a.read_bytes()
        with self.assertRaises(FileExistsError):
            builds._write_output(a,b"new")
        b=self.tmp/"b.xml"
        cli("variant",a,"--slot","Ring 1","--unequip","--output",b)
        self.assertEqual(a.read_bytes(),original)
        self.assertNotIn("Ring 1",builds.summarize_build(builds.load_build(b)[1])["equipment"])

    def test_variant_and_saved_report(self):
        saved=self.tmp/"saved.xml"
        raw=builds.load_build("spark")[0]
        saved.write_bytes(raw.replace(b' mainSocketGroup="1"/>',
            b' mainSocketGroup="1"><PlayerStat stat="Life" value="420"/></Build>').replace(
                b'nameSpec="Spark"', b'nameSpec="&lt;script&gt;untrusted&lt;/script&gt;"'))
        result = self.tmp/"saved.html"
        cli("report",saved,"--saved","-o",result)
        page=result.read_text(encoding="utf-8")
        self.assertIn("420",page)
        self.assertIn("&lt;script&gt;",page)
        self.assertNotIn("<script>",page)
        self.assertNotIn(str(self.tmp),page)
        changed=self.tmp/"changed.xml"
        cli("skill-variant",saved,"--skill",1,"--quality",10,"--level",2,"-o",changed)
        _,root=builds.load_build(changed)
        self.assertIsNone(root.find("Build/PlayerStat"))
        self.assertEqual("10",root.find("Skills/SkillSet/Skill/Gem").get("quality"))

    def test_no_credentials_and_category_filters(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(ValueError):
                sync.fetch_character("test")
            with self.assertRaises(ValueError):
                sync.request_trade("search/poe2/Standard")
        with patch.dict(os.environ,{"POE2_ACCESS_TOKEN":"sample"}):
            self.assertNotIn("POE2_ACCESS_TOKEN",engine.worker_environment())
        query=trade.make_query({"slot":"Weapon 1","category":"weapon.wand","preset":"cheap",
                                "level":60,"minLevel":40,"price":5})
        filters=query["query"]["filters"]
        self.assertEqual(filters["type_filters"]["filters"]["category"]["option"],"weapon.wand")
        self.assertEqual(filters["req_filters"]["filters"]["lvl"],{"min":40,"max":60})
        with self.assertRaises(ValueError):
            trade.make_query({"slot":"Ring 1","category":"weapon.bow"})
        self.assertTrue(json.loads(cli("db","item","Goldrim","--offline","--json"))["source"])

    def test_local_http_routes(self):
        httpd=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        self.addCleanup(httpd.server_close)
        address="127.0.0.1:"+str(httpd.server_port)
        with patch.object(server,"URL","http://"+address), patch.object(model,"BUILD_DIRS",{"test":self.tmp}), \
                patch.object(server.Handler,"log_message",lambda *args:None):
            worker=threading.Thread(target=httpd.serve_forever,daemon=True)
            worker.start()
            try:
                def request(path,data=None,**headers):
                    conn=http.client.HTTPConnection(address, timeout=5)
                    try:
                        conn.request("GET" if data is None else "POST",path,data,
                                     headers={"Content-Type":"application/json",**headers})
                        response=conn.getresponse()
                        return response.status,response.read()
                    finally:
                        conn.close()
                self.assertEqual(request("/api/builds"),(200,b'[]'))
                with patch.dict(os.environ, POE2_TRADE_ADAPTER=""):
                    for state in ("offline", "sign-in-required", "authenticated"):
                        with patch.object(server, "pob_status", return_value=state):
                            self.assertEqual(json.loads(request("/api/status")[1]),
                                             {"trade": state == "authenticated", "demo": False})
                with patch.dict(os.environ, POE2_TRADE_ADAPTER=str(engine.ROOT / "examples/demo_provider.py")):
                    self.assertEqual(json.loads(request("/api/status")[1]), {"trade": True, "demo": True})
                self.assertEqual(request("/api/build",b"{}")[0],403)
                self.assertEqual(request("/api/build",b"x"*65536,Origin="https://foreign.invalid")[0],403)
                self.assertEqual(request("/api/build",b"{}",Origin=server.URL)[0],400)
                self.assertEqual(request("/api/status",Host="foreign.invalid")[0],403)
                self.assertEqual(request("/work/secret.xml")[0],404)
                self.assertEqual(request("/campaign.html?build=test")[0],200)
                self.assertIn(b"<title>PoE2 AI assisted theory crafter with Autoshop 1.0</title>",request("/")[1])
            finally:
                httpd.shutdown()
                worker.join()

    @unittest.skipUnless(sys.platform=="win32" and (engine.RUNTIME/"lua51.dll").is_file(),"Windows PoB required")
    def test_agent_workflow(self):
        path=self.tmp/"trial.xml"
        cli("skill-variant","spark","--skill",1,"--add","Lightning Mastery","-o",path)
        out=json.loads(cli("analyze",path,"--skill",1,"--secondary",2,"--enemy","normal","--enemy-level",56,"--distance",5))
        self.assertEqual(out["config"]["enemyLevel"],"56")
        self.assertEqual(out["config"]["enemyDistance"],"50")
        self.assertGreater(out["stats"]["TotalDPS"],0)
        self.assertGreater(out["secondaryStats"]["TotalDPS"],0)
        result=json.loads(cli("rank","spark","--slot","Ring 1","--metric","life","--items",engine.ROOT/"examples/rings.json"))
        self.assertGreater(result["results"][0]["delta"],0)
        self.assertIn("level",result["results"][-1]["error"])
