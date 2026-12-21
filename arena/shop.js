(() => {
  "use strict";
  const slots = ["Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots", "Belt", "Amulet", "Ring 1", "Ring 2"];
  const categories={
    'Weapon 1':[
      ['weapon.bow','Bow'],['weapon.crossbow','Crossbow'],['weapon.wand','Wand'],
      ['weapon.staff','Staff'],['weapon.sceptre','Sceptre'],['weapon.spear','Spear'],
      ['weapon.onemace','One-handed mace'],['weapon.twomace','Two-handed mace']
    ],
    'Weapon 2':[['armour.quiver','Quiver'],['armour.shield','Shield'],['armour.focus','Focus'],['armour.buckler','Buckler'],['weapon.sceptre','Sceptre']]
  };
  const slotLabel = slot => slot;
  const presets = {
    "Weapon 1": [["mixed","Mixed bow search"],["deadeye","Rod modifiers"],["swift","Arrow speed & damage"],["dps","Highest DPS"],["physical","Physical DPS"],["elemental","Elemental attack damage"],["gem","Projectile skill levels"],["extra","Additional arrows"],["cheap","Lowest price"]],
    "Weapon 2": [["rod","Lightning Rod weighting"],["fast","Attack speed weighting"],["cheap","Lowest price"]],
    weapon:[["dps","Highest DPS"],["physical","Physical DPS"],["cheap","Lowest price"]],
    defence:[["defence","Defensive weighting"],["cheap","Lowest price"]],
    other: [["defence","Defensive weighting"],["life","Life weighting"],["resist","Resistance weighting"],["cheap","Lowest price"]]
  };
  const defaults = {slot:"Helmet",preset:"defence",category:"",minLevel:"",minDps:"",
    league:"",price:"",currency:"exalted",gold:0,budget:0,base:"",level:"",dex:"",str:"",int:"",
    life:"",resist:"",chaosRes:"",move:"",limit:20,rankBy:"dps",snapshot:null};
  const demoDefaults={slot:"Ring 1",preset:"cheap",league:"Demo",price:2,budget:2,gold:800,limit:2,rankBy:"life"};
  let storageKey,state,project=false,liveTrade=false,demo=false;
  let container,build,ownedBuild,busy=false,notice="",ranking=null;
  let localText="",localSlot="";
  const rankFields=[["dps","Primary DPS"],["hit","Primary average hit"],["life","Life"],["es","Energy shield"]];
  function rankMetrics(){
    const fields=[...rankFields];
    if(build.stats.TotalDot || build.stats.TotalDotDPS)fields.push(["dot","Damage over time"]);
    if(build.stats["Minion.CombinedDPS"] || build.stats["Minion.TotalDPS"])fields.push(["minionDps","Minion DPS"]);
    if(build.profile==="lightning")fields.push(["rod","Rod average damage"],["arrow","Arrow combined DPS"]);
    return fields;
  }
  function currentPresets(){
    if(state.category==="weapon.bow")return presets["Weapon 1"];
    if(state.category==="armour.quiver")return presets["Weapon 2"];
    if(state.category?.startsWith("weapon."))return presets.weapon;
    return state.category?presets.defence:presets.other;
  }

  // Accept one or more PoB/English game tooltips, or a list of objects carrying raw item text.
  function localRows(text,slot){
    const content=text.trim().replace(/\r\n?/g,"\n");
    if(!content)throw Error("Paste an item first.");
    let lines;
    if(/^[\[{]/.test(content)){
      const data=JSON.parse(content);
      lines=Array.isArray(data)?data:data?.rows;
      if(!Array.isArray(lines))throw Error("Expected a JSON array of items with a raw field.");
      lines=lines.map(row=>typeof row==="string"?row:row?.raw);
    }else{
      lines=content.split(/\n(?=Item Class:|Rarity:)/);
      const entries=[];
      for(let i=0;i<lines.length;i++){
        if(lines[i].startsWith("Item Class:") && lines[i+1]?.startsWith("Rarity:")){
          entries.push(lines[i]+"\n"+lines[++i]);
        }else entries.push(lines[i]);
      }
      lines=entries;
    }
    if(!lines.length||lines.length>100)throw Error("Choose 1–100 items for one equipment slot.");
    return lines.map((raw,i)=>{
      if(typeof raw!=="string"||raw.length>8000||!/^Rarity: \S/m.test(raw)){
        throw Error("Item "+(i+1)+" needs English text with a Rarity line, up to 8,000 characters.");
      }
      raw=raw.trim().replace(/\r\n?/g,"\n");
      const fields=raw.split("\n");
      const rarity=fields.findIndex(x=>/^Rarity:/.test(x));
      const name=fields[rarity+1]||"Candidate "+(i+1);
      return {id:"local-"+i,local:true,name,slot,raw};
    });
  }
  function save() {
    try {localStorage.setItem(storageKey, JSON.stringify({...state,snapshot:state.snapshot?.local?null:state.snapshot}));}
    catch (error) {notice = "Could not persist shopping data locally: " + error.message;}
  }
  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const format = value => value === null || value === undefined ? "Unknown" : Number(value).toLocaleString();
  const time = value => value ? new Date(value).toLocaleString() : "Never";
  const money = value => value ? format(value.amount) + " " + value.currency : "Unknown";
  const validMetric = value => Number.isFinite(value);
  const metricValue = value => validMetric(value) ? value.toLocaleString(undefined,{maximumFractionDigits:1}) : "Unknown";
  function delta(value, baseline, percent = true) {
    if (!validMetric(value) || !validMetric(baseline)) return "";
    const difference = value - baseline;
    const signed = (number, digits) => (number > 0 ? "+" : "") + number.toLocaleString(undefined,{maximumFractionDigits:digits});
    return signed(difference,1) + (percent && baseline ? ` (${signed(100*difference/baseline,1)}%)` : "");
  }
  function safeLink(value) {
    try {
      const url = new URL(value);
      return url.origin === "https://www.pathofexile.com" && url.pathname.startsWith("/trade2/search/poe2/") ? esc(url.href) : "";
    } catch (_) {return "";}
  }
  if(typeof module!=="undefined" && module.exports){
    module.exports={localRows,delta,safeLink};
    return;
  }
  function activeSlot(slot){
    if(slot==="Weapon 1"||slot==="Weapon 2"){
      return slot+({2:" Swap",3:" Set 3"}[build.weaponSet]||"");
    }
    return slot;
  }
  function owned(row) {
    const gear = ownedBuild?.gear || {};
    return Object.values(gear).some(item => item && (
      (row.itemId && String(item.raw || "").includes("Unique ID: " + row.itemId)) ||
      (!String(item.raw || "").includes("Unique ID:") && item.name === row.name && String(item.raw || "").includes(row.base))
    ));
  }

  function options(list, selected) {
    return list.map(([value,label]) => `<option value="${esc(value)}" ${value===selected?"selected":""}>${esc(label)}</option>`).join("");
  }
  function input(field,label,placeholder="",type="number") {
    return `<label>${esc(label)}<input data-field="${field}" type="${type}" value="${esc(state[field])}" placeholder="${esc(placeholder)}" ${type==="number"?"min=\"0\"":""}></label>`;
  }
  function installStyles() {
    if (document.getElementById("arena-shop-style")) return;
    const el = document.createElement("style");
    el.id = "arena-shop-style";
    el.textContent = `
    .arena-shop{color:#dcccb3;font-family:inherit}.arena-shop h3{margin:0 0 12px;color:#efc27e;font-size:1.12rem}
    .arena-shop h4{margin:0;color:#f2dec3}.arena-shop section{border:1px solid #33454b;background:#101a20;padding:16px;border-radius:12px;margin-bottom:18px}
    .arena-shop .shop-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(138px,1fr));gap:12px}
    .arena-shop label{display:flex;flex-direction:column;gap:5px;color:#b7c1bd;font-size:.78rem}
    .arena-shop input,.arena-shop select{box-sizing:border-box;width:100%;border:1px solid #405154;border-radius:6px;padding:9px;background:#0e151a;color:#efe5d5;font:inherit;min-width:0}
    .arena-shop button,.arena-shop .shop-link{box-sizing:border-box;display:inline-block;padding:7px 11px;background:#233639;border:1px solid #506960;color:#b9e8d6;border-radius:6px;font:inherit;cursor:pointer;text-decoration:none}
    .arena-shop button:hover,.arena-shop .shop-link:hover{background:#31504b}.arena-shop button:disabled{opacity:.55;cursor:wait}
    .arena-shop button.primary{background:#efc27e;color:#1c211f;border-color:#efc27e;font-weight:600}
    .arena-shop .shop-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0 0}
    .arena-shop .shop-quiet{color:#8ba2a2;font-size:.82rem;line-height:1.45}
    .arena-shop .shop-status{color:#79ddc1;font-size:.8rem;font-weight:600}.arena-shop .shop-warning{color:#f0a48d}
    .arena-shop .shop-rows{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(270px,100%),1fr));gap:10px;margin-top:14px}
    .arena-shop .shop-item{background:#0e151a;border:1px solid #34464b;border-radius:8px;padding:13px;overflow-wrap:anywhere}
    .arena-shop .shop-item h4{color:#efc27e;font-size:1rem;font-weight:600;margin-bottom:4px}
    .arena-shop .shop-item p{margin:7px 0;font-size:.84rem;line-height:1.4}
    .arena-shop .shop-item details{margin:8px 0}.arena-shop .shop-item summary{cursor:pointer;color:#a9c4bf;font-size:.83rem}
    .arena-shop textarea{font:13px/1.5 Consolas,monospace;resize:vertical;width:100%;align-self:stretch}.arena-shop label:has(textarea){align-items:stretch}
    .arena-shop .shop-item ul{padding-left:19px;font-size:.8rem;line-height:1.35;color:#c5d5d1}
    .arena-shop .shop-total{display:flex;flex-wrap:wrap;gap:14px;margin-top:10px;font-size:.88rem}
    .arena-shop .shop-item .shop-line{margin-top:8px}.arena-shop .shop-item .shop-line button{font-size:.77rem}
    .arena-shop .shop-badge{border:1px solid #425e56;padding:3px 6px;border-radius:5px;color:#79ddc1;font-size:.74rem}
    .arena-shop .shop-compare{border-top:1px solid #34464b;margin-top:9px;padding-top:8px;font-size:.8rem}
    .arena-shop .shop-metric{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:5px 0;color:#c5d5d1}
    .arena-shop .shop-metric strong{text-align:right;color:#f2dec3;font-variant-numeric:tabular-nums}
    .arena-shop .shop-metric small{display:block;font-weight:400;font-size:.75rem}
    `;
    document.head.appendChild(el);
  }
  function rankedHTML(row, result, baseline, position) {
    if (!result || !baseline) return "";
    const metrics = [...rankMetrics(),["mana","Primary mana/use"]];
    const shortDex = validMetric(result.dex) && validMetric(result.req) && result.dex < result.req;
    const shortLevel = Number(row.requirements?.Level) > Number(build?.level);
    return `<div class="shop-compare">
      ${position && !result.error ? `<span class="shop-badge">Rank ${position}</span>` : ""}
      ${shortDex ? `<p class="shop-warning">Unwearable · ${esc(metricValue(result.dex))}/${esc(metricValue(result.req))} Dexterity</p>` : ""}
      ${shortLevel ? `<p class="shop-warning">Unwearable · requires level ${esc(row.requirements.Level)}</p>` : ""}
      ${result.error ? `<p class="shop-warning">${result.error.startsWith("Requires") ? "Unwearable · " : ""}${esc(result.error)}</p>` : ""}
      ${metrics.filter(([key])=>validMetric(result[key])).map(([key,label])=>{
        const change = validMetric(baseline[key]) ? result[key] - baseline[key] : 0;
        const mana = key === "mana";
        const style = change === 0 ? "shop-quiet" : (mana ? change < 0 : change > 0) ? "shop-status" : "shop-warning";
        return `<div class="shop-metric"><span>${label}</span><strong>${esc(metricValue(result[key]))}<small class="${style}">${esc(delta(result[key],baseline[key],!mana))}</small></strong></div>`;
      }).join("")}
    </div>`;
  }
  function rowHTML(row, saved, result, baseline, position) {
    if(row.local){
      return `<article class="shop-item"><h4>${esc(row.name)}</h4>
        <div class="shop-quiet">${esc(row.slot)} · Item ${Number(row.id.split("-")[1])+1}</div>
        ${rankedHTML(row,result,baseline,position)}
        <details><summary>Item text</summary><pre>${esc(row.raw)}</pre></details>
        <button data-action="test" data-id="${esc(row.id)}" ${busy?"disabled":""}>Preview in build</button>
      </article>`;
    }
    const wish = state.wishlist.find(item => item.id === row.id);
    const checked = row.available === false ? "Listing unavailable" : "Available when checked";
    const status = demo ? "Practice item" : owned(row) ? "Equipped" : wish?.ownership === "owned" ? "Owned" : wish?.ownership === "bought" ? "Purchased" : checked;
    const good = row.available !== false || owned(row) || wish?.ownership === "bought" || wish?.ownership === "owned";
    const requirements = Object.entries(row.requirements || {}).map(([k,v]) => esc(k) + " " + esc(v)).join(" · ");
    const props = Object.entries(row.properties || {}).filter(([k]) => !["Quality","Bow","Quiver"].includes(k)).map(([k,v]) => esc(k) + " " + esc(v)).join(" · ");
    const link = safeLink(row.link);
    return `<article class="shop-item"><h4>${esc(row.name)}</h4>
      <div class="shop-quiet">${esc(row.base)} · ${esc(requirements || "No requirements listed")}</div>
      <p><strong>${esc(money(row.price))}</strong> · <span class="${row.fee != null && Number(row.fee)>Number(state.gold) ? "shop-warning" : ""}">Gold ${esc(format(row.fee))}</span>${row.dps ? " · DPS " + esc(format(row.dps)) : ""}</p>
      <div class="shop-status ${good?"":"shop-warning"}">${esc(status)}</div>
      ${row.source?`<span class="shop-quiet">Found via ${esc(row.source)}</span>`:""}
      ${result?.projected?'<strong class="shop-warning"> · Projected with quality &amp; runes</strong>':""}
      ${rankedHTML(row,result,baseline,position)}
      ${props ? `<p class="shop-quiet">${props}</p>` : ""}
      <details><summary>Modifiers (${(row.mods || []).length})</summary><ul>${(row.mods||[]).map(m=>"<li>"+esc(m)+"</li>").join("")}</ul></details>
      <div class="shop-line">
        ${link ? `<a class="shop-link" href="${link}" target="_blank" rel="noopener noreferrer">Trade search</a>` : ""}
        ${result?.projected?`<button data-action="projected" data-id="${esc(row.id)}">Test projected</button>`:""}
        ${row.raw && typeof window.tryGear === "function" ? `<button data-action="test" data-id="${esc(row.id)}" ${busy?"disabled":""}>${result?.projected?"Test as listed":"Test in PoB"}</button>` : ""}
        ${saved ? `<button data-action="refresh" data-id="${esc(row.id)}" ${busy?"disabled":""}>Check</button><button data-action="remove" data-id="${esc(row.id)}">Remove</button>`
                 : `<button data-action="save-item" data-id="${esc(row.id)}" ${wish?"disabled":""}>${wish?"Saved":"Save to plan"}</button>`}
      </div>
      ${saved ? `<label class="shop-line">Ownership<select data-owner="${esc(row.id)}">${options([["planned","Planning to buy"],["bought","Purchased"],["owned","Already owned"],["skip","Skip"]],row.ownership || "planned")}</select></label>` : ""}
      <div class="shop-quiet">Checked ${esc(time(row.checked))}</div>
    </article>`;
  }
  function budgetHTML() {
    const planned = state.wishlist.filter(row => (!row.ownership || row.ownership==="planned") && !owned(row));
    const currencies = Object.create(null);
    let feesUnknown = 0, pricesUnknown = 0, totalFees = 0;
    for (const item of planned) {
      if (item.price) currencies[item.price.currency] = (currencies[item.price.currency] || 0) + Number(item.price.amount);
      else pricesUnknown++;
      if (item.fee === null || item.fee === undefined) feesUnknown++;
      else totalFees += Number(item.fee);
    }
    const costs = Object.entries(currencies).map(([k,v]) => format(v) + " " + k).join(" + ") || "0";
    const remaining = Number(state.budget) - (currencies[state.currency] || 0);
    const goldRemaining = Number(state.gold) - totalFees;
    return `<div class="shop-total"><strong>Planned: ${planned.length} · ${esc(costs)}${pricesUnknown?" + unknown price":""} · Gold ${esc(format(totalFees))}${feesUnknown?" + unknown fees":""}</strong>
      <span class="${remaining<0?"shop-warning":"shop-status"}">Remaining ${esc(format(remaining))} ${esc(state.currency)}</span>
      <span class="${goldRemaining<0?"shop-warning":"shop-status"}">Gold remaining ${esc(format(goldRemaining))}</span></div>
      ${Object.keys(currencies).some(k=>k!==state.currency)?"<p class='shop-quiet'>Other currencies are tracked separately.</p>":""}
      ${planned.some(p=>p.available===false)?"<p class='shop-warning shop-quiet'>Some planned listings are no longer available. Their last known costs are retained.</p>":""}`;
  }
  function rankingHTML(snapshot) {
    if (!snapshot.rows.length || typeof window.rankGear !== "function") return "";
    const baseline = ranking?.baseline;
    const available=new Set(snapshot.rows.filter(r=>r.available!==false).map(r=>r.id));
    const usable=ranking?.results.filter(result=>available.has(result.id)&&!result.error&&validMetric(result[state.rankBy]))||[];
    const eligible=usable.length;
    const better=usable.filter(r=>validMetric(baseline[state.rankBy])&&r[state.rankBy]>baseline[state.rankBy]).length;
    return `<div class="shop-line">
      <label>Rank by<select data-field="rankBy">${options(rankMetrics(),state.rankBy)}</select></label>
      ${snapshot.payload.category==="weapon.bow"?`<button data-action="project" ${busy?"disabled":""}>${project?"Rank as listed":"Estimate 20% quality + 2 Storm runes"}</button>`:""}
      <button data-action="rank" ${busy?"disabled":""}>${baseline ? "Re-rank against current build" : "Rank against current build"}</button>
      ${baseline ? `<span class="shop-quiet">${eligible}/${snapshot.rows.length} ranked · Each item replaces ${esc(activeSlot(snapshot.payload.slot))} in your current build.</span>` : ""}
    </div>
    ${project&&snapshot.payload.category==="weapon.bow"?'<p class="shop-warning">Hypothetical upgrades on unruned bows only. Assumes two sockets, two Greater Storm Runes and 20% quality. Check crafting eligibility. Materials cost extra. Other bows stay as listed.</p>':''}
    ${baseline ? `<p class="${better?'shop-status':'shop-warning'}">${better?better+(better===1?' upgrade':' upgrades')+' for this metric.':eligible?'No confirmed upgrades for this metric in the tested sample.':'No eligible items with this metric. Try another metric.'} ${esc(build.boss?.name||'Selected enemy')} · ${build.distance==null?"Saved distance":Number(build.distance)+" m"}</p>` : ''}
    ${baseline ? `<div class="shop-compare shop-quiet"><strong>Compared with current loadout</strong> · ${rankMetrics().filter(([k])=>validMetric(baseline[k])).map(([k,label])=>esc(label)+" "+esc(metricValue(baseline[k]))).join(" · ")}</div>` : "<p class='shop-quiet'>Rank these items using your selected PoB skill.</p>"}`;
  }
  function resultRowsHTML(snapshot) {
    if (!ranking) return snapshot.rows.map(row=>rowHTML(row,false)).join("");
    const results = new Map(ranking.results.map(result=>[result.id,result]));
    const score = row=>row.available!==false&&!results.get(row.id)?.error&&validMetric(results.get(row.id)?.[state.rankBy]) ? results.get(row.id)[state.rankBy] : -Infinity;
    const rows = [...snapshot.rows].sort((a,b)=>score(b)-score(a));
    return rows.map((row,index)=>rowHTML(row,false,results.get(row.id),ranking.baseline,score(row)===-Infinity?null:index+1)).join("");
  }
  function render() {
    if (!container) return;
    const snapshot = state.snapshot;
    const stats = build?.stats || {};
    const pair = [["exalted","Exalted"],["divine","Divine"],["chaos","Chaos"],["regal","Regal"],["alchemy","Alchemy"]];
    const saved = state.wishlist;
    const queryText = snapshot?.local ? `${snapshot.payload.slot} · ${snapshot.rows.length} local items` : snapshot
      ? `${snapshot.payload.league||""} · ${snapshot.payload.slot} · ${snapshot.payload.category||""} · Lv ${snapshot.payload.minLevel||1}–${snapshot.payload.level} · ${snapshot.searches?"mixed search":format(snapshot.total)+" listings"} · ${snapshot.rows.length} loaded · ${time(snapshot.checked)}` : "";
    container.innerHTML = `<div class="arena-shop">
      ${demo?`<section><h3>Offline demo · fictional offers</h3>
        <p>Use Spark and Ring 1. Select <b>Search trade</b> below to compare two Iron Rings by Life.
        Save one to your plan and refresh it to practise checking the price and gold fee.</p>
        <small>This demo only supports Demo league rings sorted by Lowest price. It has its own shopping plan.</small></section>`:""}
      <section><h3>Compare equipment in PoB</h3>
        <details><summary>How to choose an upgrade</summary>
          <ol>
            <li>Check the selected skill, enemy and weapon set. Rank one slot at a time.</li>
            <li>Choose a metric that matches your goal. A higher weapon DPS can still lower your skill damage.</li>
            <li>Preview a candidate and check attributes, resistances, mana and Spirit. Return to Autoshop to test the next slot against the preview.</li>
            <li>Use <b>Return to file</b> to clear previews. Track prices and gold separately for pasted items.</li>
          </ol>
        </details>
        <p>Paste English item text from PoB or the game, or JSON containing an array of objects with a <code>raw</code> field. Use the same gear slot for every item in a batch. Each item needs a Rarity line.</p>
        <div class="shop-grid">
          <label>Replace slot<select data-local="slot">${options(build.slots.map(s=>[s,s]),localSlot)}</select></label>
          <label>Rank by<select data-field="rankBy">${options(rankMetrics(),state.rankBy)}</select></label>
        </div>
        <label class="shop-line">Item text (1–100 items)
          <textarea data-local="items" rows="6" spellcheck="false" maxlength="850000" placeholder="Rarity: Rare&#10;Item name&#10;Base type&#10;…">${esc(localText)}</textarea>
        </label>
        <div class="shop-line">
          <button class="primary" data-action="local" ${busy||!localSlot?"disabled":""}>Rank pasted gear</button>
          ${demo?"":'<a class="shop-link" target="_blank" rel="noopener noreferrer" href="https://www.pathofexile.com/trade2">Open PoE2 trade ↗</a>'}
          <span class="shop-quiet">Previews never change the saved file. Confirm slot compatibility, requirements and socket effects in PoB.</span>
        </div>
      </section>
      ${liveTrade?`
      <section><h3>Shopping plan</h3>
        <div class="shop-grid">
          ${input("budget","Currency available")}
          <label>Budget currency<select data-field="currency">${options(pair,state.currency)}</select></label>
          ${input("gold","Gold available")}
        </div><div data-budget>${budgetHTML()}</div><div class="shop-line">
          <button data-action="refresh-all" ${busy||!saved.length?"disabled":""}>Refresh planned listings</button>
        </div>
        ${saved.length ? `<div class="shop-rows">${saved.map(row=>rowHTML(row,true)).join("")}</div>` : "<p class='shop-quiet'>Save promising listings below to compare prices, fees and ownership.</p>"}
      </section>
      <section><h3>Find gear on trade</h3>
        ${demo?"":`<p class="shop-quiet">The preset picks the sample. PoB ranks that sample against your current gear.
          Max item price applies to each offer. Your plan tracks totals and gold separately.
          Clear old filters when switching slots. Refresh saved offers before buying.</p>`}
        <div class="shop-grid">
          <label>Gear slot<select data-field="slot">${options(slots.map(s=>[s,slotLabel(s)]),state.slot)}</select></label>
          ${categories[state.slot]?`<label>Item category<select data-field="category">${options(categories[state.slot],state.category)}</select></label>`:""}
          <label>Search preset<select data-field="preset">${options(currentPresets(),state.preset)}</select></label>
          ${input("price","Max item price")}
          ${input("league","League",demo?"Demo":"Current softcore trade league","text")}
          ${input("base","Base type (optional)","","text")}
          <label>Listings to test (1–100)<input data-field="limit" type="number" min="1" max="100" step="1" value="${esc(state.limit)}"></label>
          ${input("minLevel","Min required level","Any")}
          ${input("level","Max required level",build?.level || 100)}
          ${state.category?.startsWith("weapon.")?input("minDps","Min weapon DPS","Optional"):""}
          ${input("dex","Max Dexterity",stats.Dex ?? "")}
          ${input("str","Max Strength",stats.Str ?? "")}
          ${input("int","Max Intelligence",stats.Int ?? "")}
        </div>
        ${state.category==="weapon.bow"?`<p class="shop-quiet">${state.preset==="mixed"?"Blends weapon DPS, weighted rod modifiers, projectile levels and elemental attacks. Duplicates count once. A blank DPS minimum applies a floor of about 75% of the opening DPS sample’s low end to the modifier search only.":"Trade selects candidates before PoB ranks them. Try Mixed bow search to include bows with lower weapon DPS."}</p>`:""}
        <details><summary class="shop-quiet" style="margin:12px 0;cursor:pointer">Additional filters</summary><div class="shop-grid">
          ${input("life","Min life")}
          ${input("resist","Min total elemental resistance")}
          ${input("chaosRes","Min chaos resistance")}
          ${input("move","Min movement speed")}
        </div></details>
        <div class="shop-line"><button class="primary" data-action="search" ${busy?"disabled":""}>Search trade</button>
          <span class="shop-quiet">Securable rare items. Blank level and bow Dexterity use your character. Other blank filters are unrestricted.</span></div>
      </section>`:`<p class="shop-quiet">Open Launch Autoshop.bat, sign in to PoB 2 under Items → Trade for these items, then reload this page. You can also paste items above to rank them locally.</p>`}
      ${notice ? `<p role="status" class="shop-quiet">${esc(notice)}</p>` : ""}
      ${snapshot ? `<section><h3>Results</h3>
        <div class="shop-line"><span class="shop-quiet">${esc(queryText)}</span>
          ${snapshot.local||demo?"":snapshot.searches?snapshot.searches.map(x=>`<a class="shop-link" href="${safeLink(x.link)}" target="_blank" rel="noopener noreferrer">${esc(x.label)} · ${esc(x.count)}</a>`).join(""):`<a class="shop-link" href="${safeLink(snapshot.link)}" target="_blank" rel="noopener noreferrer">Open results on trade</a>`}</div>
        ${rankingHTML(snapshot)}
        <div class="shop-rows">${resultRowsHTML(snapshot)}</div>
      </section>` : ""}
    </div>`;
    container.querySelectorAll("input,textarea,select,button").forEach(control=>{if(busy)control.disabled=true});
  }
  function onInput(event) {
    const field = event.target.dataset.field;
    if(event.target.dataset.local==="items")localText=event.target.value;
    if (!field || field === "slot" || event.target.tagName === "SELECT") return;
    state[field] = event.target.value;
    save();
    if (["budget","gold"].includes(field)) {
      const budget = container.querySelector("[data-budget]");
      if (budget) budget.innerHTML = budgetHTML();
    }
  }
  function onChange(event) {
    const field = event.target.dataset.field;
    if(event.target.dataset.local==="items")localText=event.target.value;
    if(event.target.dataset.local==="slot"){localSlot=event.target.value; return;}
    const id = event.target.dataset.owner;
    if (id) {
      const row = state.wishlist.find(item=>item.id===id);
      if (row) row.ownership = event.target.value;
    } else if (field) {
      state[field] = event.target.value;
      if (field === "slot") state.category=categories[state.slot]?.[0][0]||"";
      if (field === "slot" || field==="category") state.preset=currentPresets()[0][0];
      if (event.target.tagName !== "SELECT") return;
    } else return;
    save();
    render();
  }
  async function runSearch() {
    const stats = build?.stats || {};
    if(!state.price)throw Error("Set a maximum item price.");
    const payload = Object.fromEntries(["slot","category","preset","league","price","currency","base","level","minLevel","minDps","dex","str","int","life","resist","chaosRes","move","limit"].map(k=>[k,state[k]]));
    payload.level = payload.level || build?.level || 100;
    payload.dex = payload.dex || (state.category==="weapon.bow" ? stats.Dex : "");
    payload.limit = Math.max(1,Math.min(100,Math.round(Number(payload.limit)||20)));
    state.limit = payload.limit;
    project=false;
    if(!payload.category)delete payload.category;
    const result = await window.api("/api/trade",payload);
    payload.league = result.league;
    ranking = null;
    state.snapshot = {...result, payload, rows:result.rows.map(row=>({...row,league:payload.league}))};
    notice = result.rows.length ? "Results saved locally." : demo ? "Choose Demo league, Ring 1, Lowest price and 2 Exalted. Clear additional filters." : "No listings found for this search.";
    save();
    if (result.rows.length && typeof window.rankGear === "function") await runRanking();
  }
  async function runRanking() {
    const snapshot = state.snapshot;
    const rankedBuild = build;
    if (!snapshot?.rows.length || typeof window.rankGear !== "function") return;
    ranking = null;
    notice = `Testing ${snapshot.rows.length} items in PoB against the current build…`;
    render();
    try {
      const result = await window.rankGear(activeSlot(snapshot.payload.slot),snapshot.rows,project);
      if (build !== rankedBuild || state.snapshot !== snapshot) {
        notice = "The build changed during testing. Re-rank the listings against your current build.";
        return;
      }
      ranking = result;
      notice = `Tested ${result.results.length} items in PoB.`;
    } catch (error) {
      notice = "PoB ranking failed: " + error.message;
    }
  }
  async function refresh(rows) {
    let count = 0, missing = 0;
    const groups = new Map();
    for (const row of rows) {
      const key = JSON.stringify([row.queryId,row.league,row.slot]);
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(row);
    }
    for (const group of groups.values()) {
      for (let offset=0;offset<group.length;offset+=10) {
        const batch = group.slice(offset,offset+10);
        const first = batch[0];
        const result = await window.api("/api/trade",{action:"refresh",league:first.league,slot:first.slot,
          queryId:first.queryId,ids:batch.map(row=>row.id)});
        for (const row of batch) {
          const updated = result.rows.find(item=>item.id===row.id);
          if (updated) Object.assign(row,updated);
          else if (result.missing.includes(row.id)) {
            row.available = false;
            row.checked = result.checked;
            missing++;
          }
          count++;
          const current = state.snapshot?.rows.find(item=>item.id===row.id);
          if (current) {
            if (current.raw !== row.raw) ranking = null;
            Object.assign(current,row);
          }
        }
        save();
      }
    }
    notice = `Checked ${count} listing(s). ${missing} unavailable or no longer returned.`;
  }
  async function onAction(event) {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    let action = button.dataset.action;
    const id = button.dataset.id;
    const current=state.snapshot?.rows.find(item=>item.id===id);
    const planned=state.wishlist.find(item=>item.id===id);
    const row=action==="refresh"?planned:current||planned;
    if (action === "save-item" && row) {
      state.wishlist.push({...row,ownership:owned(row)?"owned":"planned"});
      save();render();return;
    }
    if (action === "remove") {
      state.wishlist = state.wishlist.filter(item=>item.id!==id);save();render();return;
    }
    if (action==="project" && !busy){project=!project;action="rank"}
    if (action==="projected" && row){
      const raw=ranking?.results.find(r=>r.id===id)?.projected;
      if(raw)window.tryGear(activeSlot(row.slot),raw);
      return;
    }
    if (action === "test" && row) {window.tryGear(activeSlot(row.slot),row.raw);return;}
    if (busy) return;
    busy = true;
    window.gearBusy?.(true);
    notice = action==="search"?"Fetching trade results and gold fees…":"Checking listing availability…";
    render();
    try {
      if (action==="local"){
        const rows=localRows(localText,localSlot);
        state.snapshot={local:true,rows,payload:{slot:localSlot}};
        project=false;
        await runRanking();
      } else if(action==="search") await runSearch();
      else if (action==="rank") await runRanking();
      else if (action==="refresh" && row) await refresh([row]);
      else if (action==="refresh-all") await refresh(state.wishlist.filter(item=>item.ownership==="planned"));
    } catch (error) {
      notice = error.message;
    } finally {
      busy = false;window.gearBusy?.(false);save();render();
    }
  }
  window.renderShop = (el,currentBuild,characterBuild,{liveTrade:enabled,demoTrade,id}) => {
    installStyles();
    liveTrade=enabled;
    demo=demoTrade===true;
    const key=(demo?"poe2.demo.gear.":"poe2.gear.")+id;
    if(storageKey!==key){
      storageKey=key; project=false; ranking=null; notice=""; localText=""; localSlot="";
      state={...defaults,...(demo?demoDefaults:{}),wishlist:[]};
      try{Object.assign(state,JSON.parse(localStorage.getItem(key)||"{}"))}catch{}
      if(!liveTrade)state.snapshot=null;
    }
    if(!currentBuild.slots.includes(localSlot))localSlot=currentBuild.slots[0]||"";
    if (container && container !== el) {
      container.removeEventListener("input",onInput);
      container.removeEventListener("change",onChange);
      container.removeEventListener("click",onAction);
    }
    if (container !== el) {
      el.addEventListener("input",onInput);
      el.addEventListener("change",onChange);
      el.addEventListener("click",onAction);
    }
    container = el;
    if (build !== currentBuild && ranking) {
      ranking = null;
      notice = "The build changed. Re-rank the items to compare with your current build.";
    }
    build = currentBuild;
    if(!rankMetrics().some(([key])=>key===state.rankBy))state.rankBy="dps";
    ownedBuild = characterBuild;
    render();
  };
})();
