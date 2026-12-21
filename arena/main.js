'use strict';

const ui = id => document.getElementById(id);
const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
}[c]));
const num = (n, digits=0) => Number.isFinite(n)
  ? n.toLocaleString('en-GB', {maximumFractionDigits:digits}) : '—';
const stages = ['Act 1','Act 2','Act 3','Act 4','Act 5','Act 6','Endgame'];
const elements = ['Fire','Cold','Lightning','Chaos'];
const colors = ['#f19771','#93cbfd','#edce76','#c69ce7'];
const nav = document.querySelectorAll('nav button');
const controls = ['refresh','reset','build','skill','secondary','stage','distance','boss'];
const get = (key, fallback) => {
  try {return JSON.parse(localStorage.getItem('poe2.'+key)) ?? fallback}
  catch {return fallback}
};
const put = (key,value) => {
  try {localStorage.setItem('poe2.'+key,JSON.stringify(value))}
  catch {ui('notice').textContent = 'Browser storage unavailable. Preferences may be lost.'}
};
let state, context={}, changes={}, snapshot='', busy=false, active='hero', liveTrade=false, demoTrade=false;
const selected = () => state.preview || state.build;
const dps = stats => stats.CombinedDPS ?? stats.TotalDPS;
const hit = stats => stats.AverageDamage ?? stats.AverageHit;
const group = (b,id) => b.groups.find(g => g.id === id);
const skillName = (b,id=b.skill) => group(b,id)?.name || 'Selected skill';
const encounter = () => ui('boss').selectedOptions[0]?.text || 'Saved enemy';
const option = (value,label) => `<option value="${esc(value)}">${esc(label)}</option>`;

window.api = async (path,payload) => {
  const options = payload === undefined ? {} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)
  };
  const response=await fetch(path,options);
  const data=await response.json();
  if(!response.ok || data.error)throw Error(data.error || 'Request failed');
  return data;
};

window.recordRun = (label,data) => {
  const b=selected(), key='runs.'+context.build;
  const rows=get(key,[]);
  rows.unshift({label,time:new Date().toLocaleString(),level:b.level,skill:skillName(b),
    gear:Object.values(b.gear).map(item => item.name),context:{...context},snapshot,data});
  put(key,rows.slice(0,150));
};
const metrics = b => ({
  DPS:dps(b.stats), Hit:hit(b.stats), Life:b.stats.Life, ES:b.stats.EnergyShield, Evasion:b.stats.Evasion,
  ...Object.fromEntries(elements.map(k=>[k,b.stats[k+'Resist']]))
});

window.tryGear = async (slot,raw) => {
  if (busy)return;
  if (await load(context,{...changes,[slot]:raw},snapshot)){
    recordRun('Gear · '+Object.keys(changes).map(k=>selected().gear[k]?.name || k).join(' + '),
      {before:metrics(state.build),after:metrics(selected())});
    go('hero');
    window.scrollTo(0,0);
  }
};
window.rankGear = (slot,rows,project=false) => api('/api/rank',{
  ...context, snapshot, changes, slot,project,rows:rows.map(({id,raw})=>({id,raw}))
});

function hero(){
  const b=selected(), o=b.stats;
  const warnings=['Str','Dex','Int'].filter(k=>o[k]<o['Req'+k]).map(k=>'Short '+(o['Req'+k]-o[k])+' '+k);
  for(const [slot,raw] of Object.entries(changes)){
    const lv=Number(raw.match(/^(?:LevelReq|Level|Requires: Level):?\s+(\d+)/m)?.[1] || 0);
    if(lv>b.level)warnings.push(slot+' requires level '+lv);
  }
  const tiles=[
    ['Selected DPS',dps(o),num(hit(o))+' average damage · '+num(o.Speed,2)+' uses/s'],
    ['Life',o.Life,num(o.EnergyShield)+' energy shield · '+num(o.Evasion)+' evasion'],
    ['Mana',o.Mana,num(o.ManaRegen,1)+' regen/s · '+num(o.ManaCost)+' mana per use'],
    ['Unreserved spirit',o.SpiritUnreserved,num(o.Spirit)+' total spirit']
  ];
  const secondary=b.secondaryStats;
  const minion=o['Minion.CombinedDPS'] ?? o['Minion.TotalDPS'];
  const saved=Number.isFinite(b.saved)?' · '+new Date(b.saved*1000).toLocaleString():'';
  const cls=[b.className,b.ascendancy].filter(s=>s && s!=='None').join(' / ');
  ui('hero').innerHTML=`
    <div class="row summary">
      <div><small>Level ${esc(b.level)} · ${esc(cls)} · Weapon set ${esc(b.weaponSet)}</small>
        <h1>${esc(skillName(b))}</h1><p>${esc(encounter())} · PoB ${esc(b.version)}${esc(saved)}</p>
      </div>
      <button id="goSim">Model a fight →</button>
    </div>
    ${warnings.length?'<p class="bad">'+esc(warnings.join(' · '))+'</p>':''}
    <div class="cards">${tiles.map(([k,v,note])=>`<div class="tile"><small>${k}</small><b>${num(v)}</b><span class="dim">${note}</span></div>`).join('')}</div>
    ${minion>0 ? `<p>Minion · <b>${num(minion)} DPS</b> · Check how many minions are included in PoB.</p>`:''}
    ${secondary && b.secondary ? `<p>Secondary · <b>${esc(skillName(b,b.secondary))}</b> · ${num(dps(secondary))} DPS · ${num(hit(secondary))} average damage · ${num(secondary.Speed,2)} uses/s</p>`:''}
    <p class="sub">PoB reports one selected group. Missing values appear as —. Verify skill parts, triggers, minion counts and overlaps in PoB before interpreting damage.</p>
    <div class="grid">
      <div>
        <div class="pane"><h2>Resistances</h2>
          ${elements.map((k,i)=>{
            const total=o[k+'ResistTotal'] ?? (o[k+'Resist']+(o[k+'ResistOverCap']||0));
            const cap=o[k+'ResistMax'] ?? 75;
            const width=Number.isFinite(total)?Math.max(0,Math.min(100,total/Math.max(1,cap)*100)):0;
            return `<div class="row"><span>${k}</span><b>${Number.isFinite(o[k+'Resist'])?num(o[k+'Resist'])+'%':'—'} <span class="dim">· ${Number.isFinite(total)?num(total)+'%':'—'} uncapped</span></b></div>
              <div class="track"><i style="width:${width}%;background:${colors[i]}"></i></div>`;
          }).join('')}
          <p class="sub">${context.stage==null?'Saved resistance penalty.':'−'+10*context.stage+'% elemental penalty.'} Includes PoB quest settings. Campaign checkmarks are separate.</p>
        </div>
        <div class="pane"><h2>Skill groups</h2>
          ${b.groups.map(g=>`<div class="detail"><b>${esc(g.name)}</b>
            <span class="badge">${g.id===b.skill?'Primary':g.id===b.secondary?'Secondary':''}</span>
            <div class="dim">${esc(g.label)} ${esc((g.links||[]).join(' · '))}</div></div>`).join('') || '<p>No skills available.</p>'}
        </div>
      </div>
      <div class="pane"><h2>Equipment</h2>
        <p>${['Str','Dex','Int'].map(k=>k+' '+num(o[k])+' / '+num(o['Req'+k])+' required').join(' · ')}</p>
        ${Object.entries(b.gear).map(([slot,item])=>`<details class="item"><summary>${esc(slot)}<strong>${esc(item.name)}</strong></summary>
          <pre>${esc(item.raw.replace(/^Unique ID:.*$/gm,''))}</pre></details>`).join('') || '<p>No equipment in this loadout.</p>'}
      </div>
    </div>`;
  ui('goSim').onclick=()=>go('sim');
}

function historyView(){
  ui('history').innerHTML=`<h1>History</h1><div class="grid">
    <div class="pane"><h2>Build snapshots</h2>
      <p>Open a previous save with its own skill selection. Your PoB file stays unchanged.</p>
      ${state.snapshots.map((n,i)=>`<div class="row detail">${esc(n.slice(0,19).replace(/ (..)-(..)-(..)/,' $1:$2:$3'))}<button data-snap="${i}">Inspect</button></div>`).join('')}
    </div>
    <div class="pane"><h2>Experiments</h2>
      <input id="filter" placeholder="Search by item, skill or stat" aria-label="Search history"><div id="runs"></div>
    </div></div>`;
  ui('history').querySelectorAll('[data-snap]').forEach(e=>e.onclick=async()=>{
    if(await load({build:context.build},{},state.snapshots[e.dataset.snap]))go('hero');
  });
  const rows=get('runs.'+context.build,[]);
  ui('filter').oninput=()=>{
    const query=ui('filter').value.toLowerCase();
    ui('runs').innerHTML=rows.filter(x=>JSON.stringify(x).toLowerCase().includes(query))
      .map(x=>`<details class="detail"><summary>${esc(x.label)}<div class="dim">${esc(x.time)} · ${esc(x.skill)}</div></summary>
        <pre>${esc(JSON.stringify(x,null,2))}</pre></details>`).join('') || '<p>Record a simulation or preview gear to add a result.</p>';
  };
  ui('filter').oninput();
}

function go(tab){
  if(!state)return;
  active=tab;
  nav.forEach(e=>{
    e.classList.toggle('on',e.dataset.tab===tab);
    ui(e.dataset.tab).hidden=e.dataset.tab!==tab;
  });
  const b=selected();
  if(tab==='hero')hero();
  if(tab==='history')historyView();
  if(tab==='sim' && ui('sim').model!==b){
    const render=b.profile==='lightning'?window.renderSim:window.renderGenericSim;
    render(ui('sim'),{...b,id:context.build,targetLabel:encounter()},state.preview?state.build:null);
    ui('sim').model=b;
  }
  if(tab==='shop')window.renderShop(ui('shop'),b,state.build,{liveTrade,demoTrade,id:context.build});
  if(tab==='campaign'){
    const frame=document.querySelector('iframe');
    frame.onload=()=>{
      if(context.stage==null)return;
      frame.contentWindow.postMessage({
        type:'baseline',stage:context.stage,values:elements.slice(0,3).map(k=>
          b.stats[k+'Resist']+(b.stats[k+'ResistOverCap']||0)+10*context.stage)
      },location.origin);
    };
    frame.src='/campaign.html?build='+encodeURIComponent(context.build);
  }
}

function renderControls(){
  if(!state)return;
  const b=state.build;
  ui('build').value=context.build;
  const skillOptions=b.groups.map(g=>option(g.id,`${g.id} · ${g.name}${g.label?' — '+g.label:''}`)).join('');
  ui('skill').innerHTML=skillOptions;
  ui('skill').value=b.skill;
  ui('secondary').innerHTML=option(0,'None')+skillOptions;
  ui('secondary').value=b.secondary||0;
  for (const el of ui('secondary').options)el.disabled=el.value===ui('skill').value;
  ui('boss').innerHTML=option('saved','Saved enemy')+option('normal','Normal enemy')+option('','Generic boss')
    +state.bosses.map(x=>option(x.name,`Act ${x.act} · ${x.name} · Lv ${x.level}`)).join('');
  ui('boss').value=context.boss??'saved';
  ui('stage').value=context.stage??'';
  ui('distance').value=context.distance??'';
}
function updatePreview(){
  let message=snapshot?'Viewing a snapshot. ':'';
  if(state.preview){
    const old=metrics(state.build), next=metrics(selected());
    const diff=['DPS','Hit','Life','ES'].filter(k=>Number.isFinite(next[k]-old[k]))
      .map(k=>k+' '+(next[k]>old[k]?'+':'')+num(next[k]-old[k]));
    message+='Preview · '+Object.keys(changes).join(' + ')+' · '+diff.join(' · ');
  }
  ui('preview').innerHTML=message?esc(message)+'<button id="clear">Return to file</button>':'';
  if(ui('clear'))ui('clear').onclick=()=>snapshot?load({build:context.build},{},''):load(context,{},'');
}

function lock(value){
  busy=value;
  ui("shop").inert=value;
  ui("shop").setAttribute("aria-busy",String(value));
  controls.forEach(k=>ui(k).disabled=value);
  nav.forEach(e=>e.disabled=value||!state);
}
window.gearBusy = value => lock(value);
function empty(message=''){
  state=null;
  active='hero';
  snapshot='';changes={};context={};
  ui('settings').hidden=!ui('build').options.length;
  for(const id of ['skill','secondary','boss'])ui(id).innerHTML='';
  controls.filter(k=>!['build','refresh'].includes(k)).forEach(k=>ui(k).disabled=true);
  nav.forEach(e=>{
    ui(e.dataset.tab).hidden=e.dataset.tab!=='hero';
    e.classList.toggle('on',e.dataset.tab==='hero');
    e.disabled=true;
  });
  ui('preview').textContent='';
  ui('notice').textContent=message;
  ui('hero').innerHTML=`<div class="pane empty"><small>Getting started</small>
    <h1>${message?'Could not open the build':'Choose a starting build'}</h1>
    <p>Save a Path of Building 2 XML in <code>work/builds/</code> or the portable planner’s <code>Builds</code> folder. Then select <b>Reload files</b>.</p>
    <p>To try the included example, run this command from the repository after installing PoB.</p>
    <pre>py theorycraft.py import-build spark --output work/builds/spark.xml</pre>
    <p>The dashboard reads local files. You can experiment without modifying the original save.</p>
  </div>`;
}

async function load(next,gear=changes,archive=snapshot){
  if(busy)return false;
  lock(true);
  ui('notice').textContent='Calculating in Path of Building…';
  try{
    const result=await api('/api/build',{...next,changes:gear,snapshot:archive});
    state=result;
    changes=gear; snapshot=archive;
    context={...next,skill:state.build.skill,secondary:state.build.secondary||0};
    put('lastBuild',context.build);
    ui('settings').hidden=false;
    ui('notice').textContent='';
    renderControls();
    updatePreview();
    go(active);
    return true;
  }catch(error){
    ui('notice').textContent=error.message;
    renderControls();
    return false;
  }finally{
    lock(false);
    if(!state)empty(ui('notice').textContent);
  }
}

async function scan(){
  if(busy)return;
  lock(true);
  ui('notice').textContent='Scanning local saves…';
  let files;
  try{
    const [list,status]=await Promise.all([api('/api/builds'),api('/api/status').catch(()=>({}))]);
    files=list;
    liveTrade=status.trade===true;
    demoTrade=status.demo===true;
  }catch(e){
    ui('notice').textContent=e.message;
  }finally{lock(false)}
  if(!files){if(!state)empty(ui('notice').textContent);return}
  ui('build').innerHTML=files.map(x=>option(x.id,x.name+' · '+x.source)).join('');
  if(!files.length){empty();return}
  const id=files.find(x=>x.id===(context.build||get('lastBuild','')))?.id ?? files[0].id;
  state=null;
  ui('build').value=id;
  await load({build:id},{},'');
}

ui('stage').innerHTML=option('','Saved penalty')+stages.map((s,i)=>option(i,`${s} · −${10*i}%`)).join('');
ui('distance').innerHTML=option('','Saved distance')+[0,2,3.5,5,7,10,15].map(x=>option(x,x+' m')).join('');
ui('build').onchange=()=>load({build:ui('build').value},{},'');
ui('reset').onclick=()=>load({build:context.build});
for(const key of ['stage','distance','boss','skill','secondary']){
  ui(key).onchange=()=>{
    const value=ui(key).value;
    const next={...context,[key]:key==='boss'?value:value===''?null:Number(value)};
    if(key==='skill')delete next.secondary;
    load(next);
  };
}
ui('refresh').onclick=scan;
nav.forEach(e=>e.onclick=()=>go(e.dataset.tab));
scan();
