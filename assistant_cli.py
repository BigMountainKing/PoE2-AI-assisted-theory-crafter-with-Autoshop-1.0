"""Small JSON interfaces for agents. All calculations use the same model as the dashboard."""
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

import builds
import engine
from arena import model

DEFAULT_STATS = """CombinedDPS TotalDPS AverageDamage AverageHit FullDPS TotalDot
Minion.CombinedDPS Minion.TotalDPS Minion.AverageDamage Minion.TotalDot
Speed HitChance ProjectileCount CritChance GemLevel ManaCost ManaRegen Life Mana
EnergyShield Armour Evasion EvadeChance BlockChance DeflectChance Spirit SpiritUnreserved
FireResist ColdResist LightningResist ChaosResist FireResistTotal ColdResistTotal
LightningResistTotal ChaosResistTotal Str ReqStr Dex ReqDex Int ReqInt TotalEHP
PhysicalMaximumHitTaken FireMaximumHitTaken ColdMaximumHitTaken LightningMaximumHitTaken
ChaosMaximumHitTaken""".split()


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def _enemy(value):
    if value == "boss":
        return ""
    if value in ("saved", "normal"):
        return value
    match = next((b for b in model.bosses() if b["name"].casefold() == value.casefold()), None)
    if not match:
        raise ValueError("Unknown boss. Run the bosses command to list encounter names.")
    return match


def setup(args):
    raw, root = builds.load_build(args.source)
    enemy = _enemy(args.enemy)
    if args.enemy_level is not None:
        if args.enemy not in ("normal", "boss"):
            raise ValueError("--enemy-level requires --enemy normal or --enemy boss.")
        raw = model.prepare(raw, boss=enemy, skill=args.skill, secondary=0)[0]["xml"].encode()
        root = builds.parse_build(raw)
        config = builds._selected(root.find("Config"), "ConfigSet", "activeConfigSet")
        if config is None:
            config = root.find("Config")
        config.find("Input[@name='enemyLevel']").set("number", str(args.enemy_level))
        raw, enemy = ET.tostring(root, encoding="utf-8"), None
    return raw, enemy


def analyze(args):
    raw, enemy = setup(args)
    request, meta = model.prepare(raw, args.distance, args.stage, boss=enemy,
                                  skill=args.skill, secondary=args.secondary)
    result = model.batch([request])[0]
    if result.get("error"):
        raise ValueError(result["error"])
    stats = result["stats"]
    if args.stat:
        missing = set(args.stat)-set(stats)
        if missing:
            raise ValueError("Missing primary stats " + ", ".join(sorted(missing)))
    def pick(values):
        return values if args.all else {s:values[s] for s in args.stat or DEFAULT_STATS if s in values}
    warnings = []
    for attr in ("Str","Dex","Int"):
        if stats.get(attr,0) < stats.get("Req"+attr,0):
            warnings.append(f"Insufficient {attr}")
    if stats.get("SpiritUnreserved",0)<0:
        warnings.append("Over-reserved Spirit")
    config = ET.fromstring(request["xml"]).find("Config")
    selected = builds._selected(config, "ConfigSet", "activeConfigSet")
    settings = selected if selected is not None else config
    conditions = {n.get('name'):next((n.get(k) for k in ("number","boolean","string") if k in n.attrib),None)
                  for n in (settings.findall("Input") if settings is not None else [])
                  if n.get('name','').startswith(("enemy", "resistancePenalty", "quest", "condition", "multiplier"))}
    if settings is not None and any(c.get("enabled") != "false" and (c.text or "").strip()
                                    for c in settings.findall("CustomModifierBlock")):
        warnings.append("Custom modifiers are enabled. Check configuration before comparing.")
    meta.pop("gear")
    emit({**meta, "config":conditions, "warnings":warnings, "stats":pick(stats),
          "secondaryStats":pick(result["secondaryStats"]) if "secondaryStats" in result else None})


def read_candidates(path):
    with path.open("rb") as f:
        text = f.read(2_000_001)
    if len(text)>2_000_000:
        raise ValueError("Candidate file exceeds 2 MB.")
    text = text.decode("utf-8-sig").strip()
    if text.startswith("["):
        rows = json.loads(text)
    else:
        rows = [{"raw":s.strip()} for s in re.split(r"\n\s*\n(?=(?:Item Class|Rarity):)",text)]
    if not 1<=len(rows)<=100 or not all(isinstance(x,dict) and isinstance(x.get("raw"),str) for x in rows):
        raise ValueError("Supply one to 100 candidate objects with raw item text.")
    identities = set()
    for i,x in enumerate(rows,1):
        x["id"] = str(x.get("id",i))
        if not x["id"] or x["id"] in identities:
            raise ValueError("Each candidate must have a unique id.")
        identities.add(x["id"])
    return rows


def rank(args):
    raw, enemy = setup(args)
    rows = read_candidates(args.items)
    result = model.score(raw,args.distance,args.stage,{},enemy,
                         dict(skill=args.skill,secondary=args.secondary,slot=args.slot,rows=rows))
    baseline = result["baseline"].get(args.metric)
    if baseline is None:
        raise ValueError(f"Metric {args.metric} unavailable. Select the appropriate skill group or metric.")
    for item in result["results"]:
        if not item.get("error"):
            value = item.get(args.metric)
            if value is None:
                item["error"]="Metric unavailable on replacement"
            else:
                item["delta"]=value-baseline
                item["percent"]=round(100*(value-baseline)/abs(baseline),3) if baseline else None
    result["results"].sort(key=lambda r: ("delta" not in r, -r.get("delta",0)))
    emit(dict(metric=args.metric,slot=args.slot,**result))


def support_gem(name):
    """Identify a support using the installed patch. Reject ambiguous display names."""
    path = engine.calculation_source() / "Data/Gems.lua"
    found = []
    for block in path.read_text(encoding="utf-8").split('\n\t["')[1:]:
        fields = dict(re.findall(r'^\t\t(\w+) = "([^"]+)"', block, re.M))
        if fields.get("name","").casefold() == name.casefold() and fields.get("gemType")=="Support":
            found.append(fields)
    if len(found)!=1:
        raise ValueError(f"Unknown or ambiguous support {name!r}. Use the exact English tiered name.")
    g = found[0]
    return ET.Element("Gem", nameSpec=g["name"],gemId=g["gameId"],skillId=g["grantedEffectId"],
                      variantId=g["variantId"],level="1",quality="0",count="1",
                      enabled="true",enableGlobal1="true",enableGlobal2="true")


def skill_variant(args):
    _, root = builds.load_build(args.source)
    skills = root.find("Skills")
    selected = builds._selected(skills,"SkillSet","activeSkillSet")
    if selected is None:
        selected = skills
    groups = [g for g in selected.findall("Skill") if g.get("removed")!="true"] if selected is not None else []
    if not 1<=args.skill<=len(groups):
        raise ValueError("Choose a valid one-based skill group from build-summary.")
    group = groups[args.skill-1]
    gems = group.findall("Gem")
    if not gems or group.get("source"):
        raise ValueError("Edit an ordinary socket group rather than an automatically granted skill.")
    if not any([args.replace, args.add, args.remove, args.level is not None, args.quality is not None]):
        raise ValueError("Choose at least one gem edit.")
    if args.level is not None:
        gems[0].set("level",str(args.level))
    if args.quality is not None:
        gems[0].set("quality",str(args.quality))
    if args.replace or args.remove:
        old = args.replace[0] if args.replace else args.remove
        matches = [g for g in gems[1:] if g.get("nameSpec","").casefold()==old.casefold()]
        if len(matches)!=1:
            raise ValueError("Existing support must match one secondary socket.")
        target = matches[0]
        pos = list(group).index(target)
        group.remove(target)
        if args.replace:
            group.insert(pos,support_gem(args.replace[1]))
    if args.add:
        if len(gems)>=6:
            raise ValueError("All support sockets are occupied.")
        group.append(support_gem(args.add))
    root.find("Build").set("mainSocketGroup",str(args.skill))
    builds.clear_stats(root)
    builds._write_output(args.output,ET.tostring(root,encoding="utf-8",xml_declaration=True))
    print(f"Saved trial to {args.output}. Check support compatibility, socket availability and requirements in PoB.")


def register(commands):
    commands.add_parser("build-list",help="List local XML files recognized by the dashboard").set_defaults(run=lambda _:emit(model.list_builds()))
    commands.add_parser("bosses",help="List encounter data with provenance").set_defaults(run=lambda _:emit(model.bosses()))
    inspect = commands.add_parser("analyze",aliases=["analyse"],help="Return PoB group stats and conditions as JSON")
    inspect.set_defaults(run=analyze)
    output=inspect.add_mutually_exclusive_group()
    output.add_argument("--all",action="store_true",help="Return every numeric stat")
    output.add_argument("--stat",action="append",help="Select a primary stat (repeatable)")
    ranking = commands.add_parser("rank",help="Test local candidate tooltips and sort by measured improvement")
    ranking.set_defaults(run=rank)
    ranking.add_argument("--items",required=True,type=Path)
    ranking.add_argument("--slot",required=True)
    ranking.add_argument("--metric",choices=["dps","hit","dot","life","es","minionDps","rod","arrow"],default="dps")
    for parser in (inspect,ranking):
        parser.add_argument("source")
        parser.add_argument("--skill",type=int,help="Primary socket group number")
        parser.add_argument("--secondary",type=int,help="Optional second group number")
        parser.add_argument("--stage",type=int,choices=range(7),help="Set the resistance penalty to −10 times this number")
        parser.add_argument("--distance",type=float,help="Enemy distance in metres")
        parser.add_argument("--enemy",default="saved",help="saved, normal, boss or an encounter name")
        parser.add_argument("--enemy-level",type=int,choices=range(1,101),metavar="1..100")
    links=commands.add_parser("skill-variant",help="Prepare a separate test build with edited gems")
    links.add_argument("source")
    links.add_argument("--skill",type=int,required=True)
    links.add_argument("--level",type=int,choices=range(1,21),metavar="1..20")
    links.add_argument("--quality",type=int,choices=range(0,21),metavar="0..20")
    edit=links.add_mutually_exclusive_group()
    edit.add_argument("--replace",nargs=2,metavar=("OLD","NEW"))
    edit.add_argument("--add",metavar="SUPPORT")
    edit.add_argument("--remove",metavar="SUPPORT")
    links.add_argument("-o","--output",type=Path,required=True)
    links.set_defaults(run=skill_variant)
