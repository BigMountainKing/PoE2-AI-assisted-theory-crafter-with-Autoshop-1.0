"""Generate a self-contained comparison. Never embed XML, codes, file paths or notes."""
from html import escape
import math
from pathlib import Path
from xml.etree import ElementTree as ET

import builds
from arena import model
import engine
from experiments import saved_stats


METRICS = {
    "Damage": ["CombinedDPS", "TotalDPS", "AverageDamage", "AverageHit", "TotalDot",
               "Minion.CombinedDPS", "Minion.TotalDPS", "GemLevel", "Speed", "CritChance",
               "HitChance", "ProjectileCount"],
    "Defence": ["Life","EnergyShield","Armour","Evasion","EvadeChance","DeflectChance","BlockChance",
                "FireResist","ColdResist","LightningResist","ChaosResist","PhysicalMaximumHitTaken",
                "ChaosMaximumHitTaken","TotalEHP"],
    "Resources and requirements": ["Mana","ManaCost","ManaRegen","Spirit","SpiritUnreserved",
                                  "Str","ReqStr","Dex","ReqDex","Int","ReqInt"]
}


def num(value):
    if value is None or not math.isfinite(value):
        return "—"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def render(rows, saved):
    """Rows contain only metadata and calculated numbers. All build text is untrusted."""
    title = "Saved PoB values" if saved else "PoB " + engine.source_version() + " · recalculated"
    html = ['''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>PoE2 build comparison</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#0c151c;color:#e6f1f6;font:16px/1.5 system-ui,sans-serif}
main{max-width:1140px;margin:auto;padding:36px 20px}h1{font-size:clamp(27px,5vw,44px);letter-spacing:-.045em;margin:.25em 0}
b,small{color:#74dfcf}small{letter-spacing:.12em;font-size:12px;text-transform:uppercase}
p,footer{color:#aec2ce;max-width:82ch}details{margin:18px 0;border:1px solid #2a4557;border-radius:12px;background:#10232f}
summary{font-size:19px;font-weight:650;padding:16px;cursor:pointer}section{overflow:auto;padding:0 15px 14px}
table{font-variant-numeric:tabular-nums;width:100%;border-collapse:collapse;text-align:right}
th,td{padding:9px;border-top:1px solid #294351;white-space:nowrap}th:first-child{text-align:left;position:sticky;left:0;background:#10232f}
td em{display:block;font-size:.8em;font-style:normal;color:#94d7ed}label{cursor:pointer}
#diff:checked~details tr.same{display:none}article{padding:8px 16px;overflow-wrap:anywhere;border-left:3px solid #4d998f;margin:12px 0}
</style><main><small>PoE2 AI assisted theory crafter with Autoshop 1.0 · ''', escape(title), '</small><h1>Build comparison</h1>',
            '<p>Column 1 is the baseline. Deltas show the numerical change. Check active skills, enemy settings and conditional effects before comparing DPS.</p>']
    for i,(meta,stats,config) in enumerate(rows,1):
        skill = next(g for g in meta["groups"] if g["id"]==meta["skill"])
        name = " · ".join(str(x) for x in (meta["className"],meta["ascendancy"],skill["name"]) if x and x!="None")
        detail = " / ".join(skill["links"]) or "No linked supports listed"
        html.append(f'<article><b>{i} · {escape(name)}</b> · Level {meta["level"]} · Set {meta["weaponSet"]} · Group {meta["skill"]}<br>{escape(detail)}<br>{escape(config)}</article>')
    html.append('<input type="checkbox" id="diff"> <label for="diff">Only show changed values</label>')
    for heading,fields in METRICS.items():
        visible=[s for s in fields if any(s in stats for _,stats,_ in rows)]
        if not visible:
            continue
        html.append(f'<details open><summary>{heading}</summary><section><table><tr><th>PoB stat</th>')
        html.extend(f'<th>Build {i+1}</th>' for i in range(len(rows)))
        html.append('</tr>')
        for field in visible:
            vals=[r[1].get(field) for r in rows]
            html.append('<tr class="'+('same' if len(set(vals))==1 else 'changed')+'"><th>'+field+'</th>')
            for i,v in enumerate(vals):
                change=''
                if i and vals[0] is not None and v is not None and vals[0]!=v:
                    diff=v-vals[0]
                    change='<em>'+('+' if diff>0 else '')+num(diff)+'</em>'
                html.append('<td>'+num(v)+change+'</td>')
            html.append('</tr>')
        html.append('</table></section></details>')
    html.append('<footer>Missing values appear as —. Repeated hits, trigger timing, damage overlap and minion counts need separate checks. This community tool is unaffiliated with Grinding Gear Games.</footer></main></html>')
    return ''.join(html)


def create(args):
    if not 1<=len(args.sources)<=10:
        raise ValueError("Compare one to ten builds.")
    if args.saved and args.skill is not None:
        raise ValueError("Saved stats describe the saved skill. Omit --skill.")
    plans=[]
    for source in args.sources:
        raw,root=builds.load_build(source)
        request, meta=model.prepare(raw,skill=args.skill,secondary=0)
        if args.saved and int(root.find("Build").get("mainSocketGroup","1"))!=meta["skill"]:
            raise ValueError("Saved group unavailable. Recalculate before comparing.")
        cfg=root.find("Config")
        c=builds._selected(cfg,"ConfigSet","activeConfigSet")
        if c is None:
            c=cfg
        active={}
        custom=False
        if c is not None:
            active={n.get("name"):n.get("number") or n.get("string") for n in c.findall("Input")}
            custom=any(n.get('enabled')!='false' and (n.text or '').strip() for n in c.findall('CustomModifierBlock'))
        labels=[f"{k} {active[k]}" for k in ["enemyLevel","enemyDistance","enemyIsBoss","resistancePenalty"] if active.get(k)]
        labels.append("Custom modifiers active" if custom else "Check saved conditions")
        plans.append((request,meta,saved_stats(root) if args.saved else None," · ".join(labels)))
    readings=([{"stats":x[2]} for x in plans] if args.saved else model.batch([x[0] for x in plans]))
    for x in readings:
        if x.get("error"):
            raise ValueError(x["error"])
    rows=[(plan[1],x["stats"],plan[3]) for plan,x in zip(plans,readings,strict=True)]
    builds._write_output(args.output,render(rows,args.saved).encode())
    print(f"Report saved to {args.output}. Columns follow input order.")


def register(commands):
    parser=commands.add_parser("report",help="Generate a local HTML comparison of up to ten PoB builds")
    parser.add_argument("sources",nargs="+")
    parser.add_argument("--skill",type=int,help="Same one-based group for all recalculations")
    parser.add_argument("--saved",action="store_true",help="Use saved stats without PoB")
    parser.add_argument("-o","--output",type=Path,required=True)
    parser.set_defaults(run=create)
