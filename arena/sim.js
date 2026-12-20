(function (host) {
  'use strict';

  const MAX_RODS = 10, ROD_LIFE = 20, CHAIN_LIMIT = 8, STEP = 0.025;
  const numeric = (value, fallback) => value != null && Number.isFinite(Number(value)) ? Number(value) : fallback;
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  const fmt = value => Math.round(value).toLocaleString('en-GB');
  const escapeHTML = value => String(value).replace(/[&<>"']/g, char => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));

  function defaults(build) {
    const rod = build.rod || {}, arrow = build.arrow || {};
    return {
      duration: 30, target: 10, preplaced: 0,
      placement: clamp(Math.round(numeric(rod.ProjectileCount, 1)), 1, 10),
      triggers: clamp(Math.round(numeric(arrow.ProjectileCount, 1)), 1, 10),
      landing: 0, extraRegen: 0, overlap: 100, delay: 0, arrowHits: 1,
      shock: 0, shockUptime: 100, uptime: 100, cycle: 5,
      electrocuteEvery: 0, electrocuteDuration: 0, mana: true, startingMana: 100,
    };
  }

  function simulate(build, input, duration = 30, pool = 0) {
    const settings = {...defaults(build), ...input};
    const rod = build.rod || {}, arrow = build.arrow || {}, stats = build.stats || {};
    const maxMana = Math.max(0, numeric(stats.Mana, 0));
    const regen = Math.max(0, numeric(stats.ManaRegen, 0) + numeric(settings.extraRegen,0));
    const manaKnown = stats.Mana != null && Number.isFinite(Number(stats.Mana));
    const manaEnabled = settings.mana && manaKnown;
    let mana = maxMana * clamp(settings.startingMana / 100, 0, 1);
    let arrowDamage = 0, rodDamage = 0, arrowAttacks = 0, rodAttacks = 0, bursts = 0;
    let manaWait = 0, downtime = 0, expired = 0, depleted = 0;
    let rods = [], pending = [], action = null, nextId = 1;
    const timeline = [], checkpoints = {};
    const target = clamp(Math.round(settings.target), 0, MAX_RODS);
    const placement = clamp(Math.round(settings.placement), 1, MAX_RODS);
    const triggers = clamp(Math.round(settings.triggers), 0, MAX_RODS);
    const overlap = clamp(settings.overlap / 100, 0, 1);
    const speed = skill => Math.max(0, numeric(skill.Speed, 0));
    const cost = skill => Math.max(0, numeric(skill.ManaCost, 0));
    const damage = skill => Math.max(0, numeric(skill.AverageDamage, 0));
    function createRod(time) {return {id: nextId++, expires: time + ROD_LIFE, chains: CHAIN_LIMIT};}
    rods = Array.from({length: clamp(Math.round(settings.preplaced), 0, MAX_RODS)}, () => createRod(0));

    function hitMultiplier(time) {
      const shockActive = (time % Math.max(STEP, settings.cycle)) < settings.cycle * clamp(settings.shockUptime / 100, 0, 1);
      return 1 + (shockActive ? Math.max(0, settings.shock) / 100 : 0);
    }
    function bossAvailable(time) {
      const cycle = Math.max(STEP, settings.cycle);
      const normal = (time % cycle) < cycle * clamp(settings.uptime / 100, 0, 1);
      const electrocuted = settings.electrocuteEvery > 0 && time >= settings.electrocuteEvery &&
        (time % settings.electrocuteEvery) < settings.electrocuteDuration;
      return normal || electrocuted;
    }
    function resolveAction(time) {
      if (action.type === 'rod') {
        rodAttacks++;
        rodDamage += damage(rod) * settings.landing * hitMultiplier(time);
        for (let n = 0; n < placement; n++) {
          if (rods.length >= MAX_RODS) rods.shift();
          rods.push(createRod(time));
        }
      } else {
        arrowAttacks++;
        arrowDamage += damage(arrow) * Math.max(0, settings.arrowHits) * hitMultiplier(time);
        // A trigger spends one chain from each selected rod, oldest first.
        for (const active of rods.slice(0, triggers)) {
          active.chains--;
          pending.push(time + Math.max(0, settings.delay));
          if (!active.chains) depleted++;
        }
        rods = rods.filter(active => active.chains > 0);
      }
      action = null;
    }
    function snapshot(time) {
      return {time, damage: arrowDamage + rodDamage, arrowDamage, rodDamage, arrowAttacks, rodAttacks,
        bursts, rods: rods.length, mana, manaWait, downtime, expired, depleted};
    }
    const steps = Math.round(duration / STEP);
    for (let tick = 0; tick <= steps; tick++) {
      const time = tick * STEP;
      if (tick) mana = Math.min(maxMana, mana + regen * STEP);
      const previous = rods.length;
      rods = rods.filter(active => time < active.expires - 1e-7);
      expired += previous - rods.length;
      if (action && action.end <= time + 1e-7) resolveAction(time);
      // Once a burst has been triggered, its damage resolves after the configured delay.
      pending = pending.filter(end => {
        if (end > time + 1e-7) return true;
        bursts++;
        rodDamage += damage(rod) * overlap * hitMultiplier(time);
        return false;
      });
      if (pool > 0 && arrowDamage + rodDamage >= pool) return {...snapshot(time),kill:time};
      if (tick % 10 === 0 || tick === steps) timeline.push(snapshot(time));
      if ([5, 10, 30].includes(time)) checkpoints[time] = snapshot(time);
      if (tick === steps || action) continue;
      if (!bossAvailable(time)) {downtime += STEP; continue;}
      const needRods = rods.length < target && speed(rod) > 0;
      const skill = needRods ? rod : arrow;
      if (!speed(skill)) continue;
      if (manaEnabled && mana + 1e-7 < cost(skill)) {manaWait += STEP; continue;}
      if (manaEnabled) mana = Math.max(0, mana - cost(skill));
      action = {type: needRods ? 'rod' : 'arrow', end: time + 1 / speed(skill)};
    }
    return {...snapshot(duration), timeline, checkpoints, manaKnown, manaEnabled, maxMana, pendingBursts: pending.length};
  }

  const controls = [
    ['target','Target active rods',0,10,1,'Minimum to maintain. Each attack can place several.'],
    ['landing','Placement hits per rod attack',0,10,0.25,'Optional initial hits using the same damage as a burst'],
    ['preplaced','Pre-placed rods',0,10,1,'Present at encounter start, at no mana cost'],
    ['placement','Rods placed per attack',1,10,1,'Seeded from the Rod projectile count'],
    ['triggers','Rods triggered per arrow attack',0,10,1,'One chain spent per selected rod'],
    ['overlap','Rod burst overlap (%)',0,100,5,'Expected share of bursts that hit the target'],
    ['delay','Burst delay (s)',0,3,0.05,'From trigger to damage'],
    ['arrowHits','Arrow hits per attack',0,10,0.25,'Average direct Lightning Arrow hits on boss'],
    ['shock','Additional shock (%)',0,100,5,'Set to 0 for shock already included in PoB'],
    ['shockUptime','Additional shock uptime (%)',0,100,5,'Portion of each encounter cycle shocked'],
    ['uptime','Normal attack access (%)',0,100,5,'Fraction of encounter cycle available'],
    ['cycle','Encounter cycle (s)',1,15,0.5,'Attack access and shock repeat each cycle'],
    ['electrocuteEvery','Electrocute every (s)',0,30,0.5,'0 disables; assumed guaranteed interval'],
    ['electrocuteDuration','Electrocute duration (s)',0,10,0.25,'Overrides normal attack downtime'],
    ['extraRegen','Additional mana per second',0,200,1,'Average sustain from flasks or other sources beyond PoB'],
    ['startingMana','Starting mana (%)',0,100,5,'Percentage of PoB maximum mana'],
  ];

  const scenarioKey = id => 'poe2.scenarios.'+id;
  function readScenarios(id) {
    try {return JSON.parse(host.localStorage.getItem(scenarioKey(id))) || [];} catch (_) {return [];}
  }
  function saveScenarios(id,scenarios) {
    try {host.localStorage.setItem(scenarioKey(id), JSON.stringify(scenarios));} catch (_) { /* storage unavailable */ }
  }

  const styles = `
    .boss-sim {--sim-bg:#0e151a;--sim-panel:#152027;--sim-border:#2a3941;--sim-mint:#79ddc1;--sim-gold:#efc27e;color:#e8eeeb;font-size:14px;line-height:1.45}
    .boss-sim * {box-sizing:border-box}.boss-sim h2,.boss-sim h3,.boss-sim p{margin:0}.boss-sim h2{font-size:25px;font-weight:600;letter-spacing:-.02em}.boss-sim h3{font-size:15px;font-weight:600}.boss-sim .sim-muted{color:#a0b1b4;font-size:12px}.boss-sim header{display:flex;justify-content:space-between;gap:15px;align-items:center;margin-bottom:18px}.boss-sim .sim-layout{display:grid;grid-template-columns:minmax(250px,320px) minmax(0,1fr);gap:15px}.boss-sim .sim-panel{background:var(--sim-panel);border:1px solid var(--sim-border);border-radius:10px;padding:16px;min-width:0}.boss-sim .sim-input-panel{align-self:start;display:grid;gap:15px}.boss-sim fieldset{border:0;padding:0;margin:0;display:grid;gap:10px}.boss-sim legend{font-weight:600;color:var(--sim-gold);margin-bottom:8px;padding:0}.boss-sim .sim-row{display:grid;grid-template-columns:1fr 78px;align-items:center;gap:10px}.boss-sim .sim-row small{display:block;color:#94a6aa;font-size:11px;margin-top:2px}.boss-sim input[type=number],.boss-sim input[type=text]{background:#0e151a;color:inherit;border:1px solid #3a4c55;border-radius:6px;padding:8px;width:100%;font:inherit}.boss-sim input[type=checkbox]{accent-color:var(--sim-mint)}.boss-sim button{font:inherit;color:#e8eeeb;border:1px solid #3c4f57;border-radius:6px;background:#1b2a32;padding:7px 12px;cursor:pointer}.boss-sim button:hover{border-color:var(--sim-mint)}.boss-sim button.sim-primary{background:var(--sim-mint);color:#112925;border-color:transparent;font-weight:600}.boss-sim button[aria-pressed=true]{color:var(--sim-mint);border-color:var(--sim-mint)}.boss-sim .sim-results{min-width:0;display:grid;gap:15px;align-content:start}.boss-sim .sim-kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.boss-sim .sim-kpi{background:var(--sim-panel);border:1px solid var(--sim-border);border-radius:10px;padding:13px}.boss-sim .sim-kpi strong{display:block;font-size:23px;color:var(--sim-mint);font-weight:600;letter-spacing:-.02em;overflow-wrap:anywhere}.boss-sim .sim-kpi span{color:#a0b1b4;font-size:11px}.boss-sim .sim-flex{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.boss-sim .sim-split{display:flex;justify-content:space-between;gap:10px;align-items:center}.boss-sim .sim-table-wrap{overflow-x:auto}.boss-sim table{font-size:12px;border-collapse:collapse;width:100%;text-align:right;color:#e8eeeb;white-space:nowrap}.boss-sim th,.boss-sim td{padding:9px 7px;border-bottom:1px solid var(--sim-border)}.boss-sim th{color:#9caeaf;font-weight:500}.boss-sim th:first-child,.boss-sim td:first-child{text-align:left}.boss-sim .sim-svg{width:100%;height:auto;display:block;margin-top:10px}.boss-sim .sim-legend{display:flex;gap:14px;flex-wrap:wrap;color:#abbab9;font-size:12px}.boss-sim .sim-dot{width:8px;height:8px;border-radius:20px;display:inline-block;margin-right:4px}.boss-sim .sim-notes p{margin-top:7px}.boss-sim .sim-status{color:var(--sim-mint);font-size:12px}.boss-sim .sim-gold{color:var(--sim-gold)}.boss-sim .sim-name{flex:1;min-width:110px}.boss-sim .sim-details{display:flex;flex-wrap:wrap;gap:12px;color:#a0b1b4;font-size:12px;margin-top:10px}.boss-sim .sim-details b{color:#e9eeed}.boss-sim .sim-action{margin-top:13px}.boss-sim .sim-warning{color:#efc27e}.boss-sim .sim-bar{display:flex;height:6px;overflow:hidden;background:#2b3c44;border-radius:4px;margin:10px 0 5px}.boss-sim .sim-bar span{height:100%}.boss-sim .sim-source{margin-top:8px;color:#95a8ae;font-size:12px}.boss-sim .sim-chart-panel{padding-bottom:10px}@media(max-width:880px){.boss-sim .sim-layout{grid-template-columns:1fr}.boss-sim .sim-kpis{grid-template-columns:repeat(3,1fr)}}@media(max-width:480px){.boss-sim .sim-kpis{grid-template-columns:1fr}.boss-sim .sim-split{align-items:flex-start;flex-wrap:wrap}}
  `;

  function controlHTML(definition, settings) {
    const [key, label, min, max, step, help] = definition;
    return `<label class="sim-row"><span>${label}<small>${help}</small></span><input type="number" data-setting="${key}" min="${min}" max="${max}" step="${step}" value="${escapeHTML(settings[key])}"></label>`;
  }

  function chart(result, duration, metric) {
    const points = result.timeline.filter(point => point.time <= duration);
    const width = 700, height = 240, left = 60, right = 15, top = 12, bottom = 29;
    const plotWidth = width - left - right, plotHeight = height - top - bottom;
    const x = time => left + time / duration * plotWidth;
    const max = metric === 'damage' ? Math.max(1, ...points.map(p => p.damage)) : 100;
    const y = value => top + plotHeight * (1 - value / max);
    const manaMax = Math.max(1, result.maxMana);
    const path = getter => points.map((point, index) => `${index ? 'L' : 'M'} ${x(point.time).toFixed(2)} ${y(getter(point)).toFixed(2)}`).join(' ');
    const lines = metric === 'damage' ? [[p=>p.damage,'#79ddc1'],[p=>p.rodDamage,'#efc27e'],[p=>p.arrowDamage,'#89a3df']] : [[p=>p.rods*10,'#efc27e'],[p=>p.mana/manaMax*100,'#79ddc1']];
    const labels = metric === 'damage' ? ['Total damage','Rod damage','Arrow damage'] : ['Rods (10 = 100%)','Mana (% of maximum)'];
    const ticks = Array.from({length:5}, (_, index) => index / 4 * max);
    return `<svg class="sim-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${metric === 'damage' ? 'Cumulative encounter damage' : 'Rod and mana resources'} over ${duration} seconds">${ticks.map(val=>`<line x1="${left}" y1="${y(val)}" x2="${width-right}" y2="${y(val)}" stroke="#34434a" stroke-dasharray="3 5"/><text x="${left-8}" y="${y(val)+4}" text-anchor="end" font-size="10" fill="#9caeaf">${fmt(val)}${metric==='resources'?'%':''}</text>`).join('')}${Array.from({length:6},(_,i)=>duration*i/5).map(t=>`<text x="${x(t)}" y="${height-9}" font-size="10" fill="#9caeaf" text-anchor="middle">${Number(t.toFixed(1))}s</text>`).join('')}${lines.map(([getter,color])=>`<path d="${path(getter)}" fill="none" stroke="${color}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>`).join('')}</svg><div class="sim-legend">${lines.map((line,i)=>`<span><i class="sim-dot" style="background:${line[1]}"></i>${labels[i]}</span>`).join('')}</div>`;
  }

  const drafts=new Map();
  const pools = new Map();
  function renderSim(el, build, equipped) {
    build = build || {};
    let settings = {...defaults(build),...drafts.get(build.id)}, scenarios = readScenarios(build.id), metric = 'damage';
    let recent;
    el.innerHTML = `<style>${styles}</style><section class="boss-sim"><header><div><h2>Boss Simulator</h2><p class="sim-muted">Estimate from your PoB hits. Set triggers per arrow and overlap to match what you observe.</p></div><button data-sim="reset">Use build defaults</button></header><div data-sim="enemy" class="sim-panel encounter"></div><div class="sim-layout"><aside class="sim-panel sim-input-panel"><fieldset><legend>Rod setup &amp; trigger</legend>${controls.slice(0,8).map(c=>controlHTML(c,settings)).join('')}</fieldset><fieldset><legend>Ailments &amp; downtime</legend>${controls.slice(8,14).map(c=>controlHTML(c,settings)).join('')}</fieldset><fieldset><legend>Mana sustain</legend><label><input type="checkbox" data-setting="mana" ${settings.mana?'checked':''}> Limit attacks by available mana</label>${controls.slice(14).map(c=>controlHTML(c,settings)).join('')}</fieldset><div class="sim-source" data-sim="source"></div></aside><main class="sim-results"><div class="sim-kpis" data-sim="kpis"></div><section class="sim-panel sim-chart-panel"><div class="sim-split"><h3>Encounter timeline</h3><div class="sim-flex"><button data-duration="5">5s</button><button data-duration="10">10s</button><button data-duration="30" aria-pressed="true">30s</button></div></div><div class="sim-flex sim-action"><button data-metric="damage" aria-pressed="true">Cumulative damage</button><button data-metric="resources">Resources</button></div><div data-sim="chart"></div></section><section class="sim-panel"><h3>Damage by encounter length</h3><div class="sim-table-wrap" data-sim="windows"></div><div data-sim="details"></div><div data-sim="sweep" style="margin-top:16px"></div></section><section class="sim-panel"><div class="sim-split"><h3>Compare scenarios</h3><button data-sim="record" class="sim-primary">Record run</button></div><p class="sim-muted" style="margin-top:6px">Save a named set of assumptions to compare with the active build.</p><div class="sim-flex sim-action"><input class="sim-name" type="text" placeholder="Scenario name" aria-label="Scenario name" maxlength="60" data-sim="name"><button data-sim="save">Save scenario</button></div><div class="sim-table-wrap" data-sim="scenarios"></div><p class="sim-status" role="status" data-sim="status"></p></section><section class="sim-panel sim-notes"><h3>Model assumptions</h3><p class="sim-muted">PoB supplies average hit damage, attack speed, projectile count and mana costs. The model treats Lightning Rod AverageDamage as per burst and Lightning Arrow AverageDamage as per direct hit. Placement hits default to zero. Enter the expected number per placement attack to include them.</p><p class="sim-muted">At most 10 rods remain active, each lasts 20s and supports 8 chains. Lightning Arrow triggers the oldest rods first, up to the configured number per attack. Placing rods above the cap replaces the oldest. Damage resolves at completion of attack or the configured burst delay.</p><p class="sim-muted">Trigger count, overlap, shock beyond PoB, attack access and electrocution are user assumptions. Electrocution allows attacks during normally unavailable time, with an assumed periodic onset. Already started attacks and pending bursts resolve during downtime. Mana regenerates continuously and attacks wait for sufficient mana. Model resolution is 25ms.</p></section></main></div></section>`;
    const q = name => el.querySelector(`[data-sim="${name}"]`);
    const rod = build.rod || {}, arrow = build.arrow || {}, stats = build.stats || {};
    const sourceValue = (skill, property) => skill[property] != null && Number.isFinite(Number(skill[property])) ? Number(skill[property]).toLocaleString('en-GB',{maximumFractionDigits:2}) : 'Unavailable';
    q('source').innerHTML = `<b>PoB inputs</b><br>Rod hit: ${sourceValue(rod,'AverageDamage')} · APS: ${sourceValue(rod,'Speed')} · Mana: ${sourceValue(rod,'ManaCost')}<br>Arrow hit: ${sourceValue(arrow,'AverageDamage')} · APS: ${sourceValue(arrow,'Speed')} · Mana: ${sourceValue(arrow,'ManaCost')}<br>Mana pool: ${sourceValue(stats,'Mana')} · Regen/s: ${sourceValue(stats,'ManaRegen')}`;
    const boss=build.boss||{};
    const enemy=escapeHTML(boss.name||build.targetLabel||'Saved enemy');
    const params=['fire','cold','lightning','chaos'].map(k=>k+' '+(boss[k]==null?'PoB default':boss[k]+'%')).join(' · ');
    q('enemy').innerHTML=`<div><small>${boss.level?'Level '+Number(boss.level)+' · ':''}${build.distance==null?'Saved distance':Number(build.distance)+' m'}</small><h3>${enemy}</h3>
      <div class="sim-muted">${boss.name?escapeHTML(params)+' · Armour '+(boss.armour==null?'PoB default':fmt(boss.armour)):'Choose a campaign boss above or enter your own target life.'}</div>
      <div class="sim-muted">${escapeHTML(boss.note||'')}${/^https:\/\/poe2db\.tw\//.test(boss.url||"")?' <a target="_blank" rel="noopener" href="'+escapeHTML(boss.url)+'">Encounter data ↗</a>':''}</div></div>
      <div><div class="pool"><label>Life<input type="number" min="0" max="10000000000" data-sim="hp" placeholder="Enter HP"></label>
      <label>Energy shield<input type="number" min="0" data-sim="es"></label><button data-sim="restore">Reset</button></div>
      <div data-sim="ttk" aria-live="polite"></div></div>
      <div class="sim-muted" style="grid-column:1/-1">Estimated time to deplete life + shield, up to 5 minutes. No phase transitions, immunity, healing or shield recharge. Charts below keep running against an unlimited target.</div>`;
    const restorePool=()=>{q('hp').value=boss.hp||'';q('es').value=boss.es||0};
    restorePool();
    const poolKey=JSON.stringify([build.id,enemy]);
    const savedPool=pools.get(poolKey);
    if(savedPool){q('hp').value=savedPool.hp;q('es').value=savedPool.es}
    let kill;
    function timeToKill(){
      const hp=Number(q('hp').value), es=Math.max(0,Number(q('es').value));
      pools.set(poolKey,{hp,es});
      kill=null;
      if(!(hp>0)){q('ttk').textContent='Enter positive life for a kill estimate.';return}
      const fight=simulate(build,settings,300,hp+es);
      kill={hp,es,seconds:fight.kill||null,boss:boss.name||build.targetLabel||'Saved enemy'};
      q('ttk').textContent=fight.kill?'Kill in '+fight.kill.toFixed(2)+' s · '+fmt((hp+es)/fight.kill)+' effective DPS':'Over 5 min · '+fmt(hp+es-fight.damage)+' remaining';
      if(equipped){
        const before=simulate(equipped,settings,300,hp+es);
        q('ttk').textContent+=' · Equipped '+(before.kill?before.kill.toFixed(2)+' s':'>300 s')+' with same assumptions';
      }
    }
    q('hp').oninput=q('es').oninput=timeToKill;
    q('restore').onclick=()=>{restorePool();timeToKill()};
    function syncInputs() {
      el.querySelectorAll('[data-setting]').forEach(input => {
        if (input.type === 'checkbox') input.checked = Boolean(settings[input.dataset.setting]);
        else input.value = settings[input.dataset.setting];
      });
    }
    function update() {
      drafts.set(build.id,{...settings});timeToKill();
      recent = simulate(build, settings, 30);
      const current = recent.checkpoints[settings.duration];
      const trials=Array.from({length:11},(_,target)=>simulate(build,{...settings,target},settings.duration).damage);
      const best=Math.max(...trials);
      q('sweep').innerHTML='<h3>How many rods to maintain?</h3><p class="sim-muted">Tap a target to try it. Highest modelled damage in '+settings.duration+'s, holding all other assumptions fixed. Ties favour fewer rods.</p><div style="display:flex;gap:4px;align-items:end;height:98px">'+trials.map((v,i)=>'<button style="flex:1;padding:0;min-width:0;height:'+(30+65*v/(best||1))+'%;color:'+(i===trials.indexOf(best)?'#efc27e':'inherit')+'" data-target="'+i+'" title="'+fmt(v)+' damage" aria-pressed="'+(settings.target===i)+'">'+i+'</button>').join('')+'</div><p class="sim-gold">Best modelled target '+trials.indexOf(best)+' · '+fmt(best)+' damage · '+fmt(best-current.damage)+' above current</p>';
      q('kpis').innerHTML = `<div class="sim-kpi"><span>${settings.duration}s average DPS</span><strong>${fmt(current.damage/settings.duration)}</strong><span class="sim-gold">Expected</span></div><div class="sim-kpi"><span>Total damage</span><strong>${fmt(current.damage)}</strong><span>Rod + Lightning Arrow</span></div><div class="sim-kpi"><span>Rod bursts</span><strong>${fmt(current.bursts)}</strong><span>${fmt(current.rodAttacks)} placement · ${fmt(current.arrowAttacks)} arrow attacks</span></div>`;
      q('chart').innerHTML = chart(recent, settings.duration, metric);
      q('windows').innerHTML = `<table><thead><tr><th>Window</th><th>Total damage</th><th>Avg DPS</th><th>Rod damage</th><th>Arrow damage</th><th>Bursts</th></tr></thead><tbody>${[5,10,30].map(time=>{const row=recent.checkpoints[time];return `<tr><td>${time}s</td><td>${fmt(row.damage)}</td><td>${fmt(row.damage/time)}</td><td>${fmt(row.rodDamage)}</td><td>${fmt(row.arrowDamage)}</td><td>${fmt(row.bursts)}</td></tr>`;}).join('')}</tbody></table>`;
      const fraction = current.damage ? current.rodDamage/current.damage*100 : 0;
      const manaLabel = recent.manaEnabled ? `${fmt(current.mana)} ending mana · ${current.manaWait.toFixed(1)}s mana wait` : recent.manaKnown ? 'Mana limit disabled' : 'Mana pool unavailable; mana limit skipped';
      q('details').innerHTML = `<div class="sim-bar" aria-label="Rod share ${fraction.toFixed(1)} percent"><span style="width:${fraction}%;background:#efc27e"></span><span style="width:${100-fraction}%;background:#89a3df"></span></div><div class="sim-details"><span><b>${fraction.toFixed(0)}%</b> rod damage</span><span>${escapeHTML(manaLabel)}</span><span>${current.downtime.toFixed(1)}s downtime</span><span>${current.rods} active rods</span><span>${current.depleted} depleted</span><span>${current.expired} expired</span></div>`;
      if (!numeric(rod.Speed,0) || !numeric(arrow.Speed,0) || rod.AverageDamage == null || arrow.AverageDamage == null) q('details').innerHTML += '<p class="sim-warning sim-muted">One or more required PoB inputs are unavailable. The corresponding attacks or damage are omitted.</p>';
      q('scenarios').innerHTML = `<table><thead><tr><th>Scenario</th><th>5s DPS</th><th>10s DPS</th><th>30s DPS</th><th>Action</th></tr></thead><tbody><tr><td>Current</td>${[5,10,30].map(t=>`<td>${fmt(recent.checkpoints[t].damage/t)}</td>`).join('')}<td></td></tr>${scenarios.map((scenario,index)=>{const run=simulate(build,scenario.settings,30);return `<tr><td>${escapeHTML(scenario.name)}</td>${[5,10,30].map(t=>`<td>${fmt(run.checkpoints[t].damage/t)}</td>`).join('')}<td><button data-restore="${index}">Load</button> <button data-remove="${index}" aria-label="Delete ${escapeHTML(scenario.name)}">Delete</button></td></tr>`;}).join('')}</tbody></table>`;
    }
    el.querySelectorAll('[data-setting]').forEach(input=>input.addEventListener('input',()=>{
      if (input.type === 'checkbox') settings[input.dataset.setting] = input.checked;
      else if (input.value === '' || !Number.isFinite(Number(input.value))) return;
      else settings[input.dataset.setting] = clamp(Number(input.value), Number(input.min), Number(input.max));
      update();
    }));
    el.querySelectorAll('[data-setting]:not([type=checkbox])').forEach(input=>input.addEventListener('change',syncInputs));
    el.querySelectorAll('[data-duration]').forEach(button=>button.addEventListener('click',()=>{
      settings.duration=Number(button.dataset.duration);
      el.querySelectorAll('[data-duration]').forEach(item=>item.setAttribute('aria-pressed',item===button));
      update();
    }));
    el.querySelectorAll('[data-metric]').forEach(button=>button.addEventListener('click',()=>{
      metric=button.dataset.metric;
      el.querySelectorAll('[data-metric]').forEach(item=>item.setAttribute('aria-pressed',item===button));
      update();
    }));
    function refreshDuration() {el.querySelectorAll('[data-duration]').forEach(item=>item.setAttribute('aria-pressed',Number(item.dataset.duration)===settings.duration));}
    q('sweep').onclick=e=>{if(e.target.dataset.target!=null){settings.target=Number(e.target.dataset.target);syncInputs();update()}};
    q('reset').addEventListener('click',()=>{settings=defaults(build);syncInputs();refreshDuration();update();});
    q('save').addEventListener('click',()=>{
      const name=q('name').value.trim() || `Scenario ${scenarios.length+1}`;
      scenarios.push({name,settings:{...settings}});
      saveScenarios(build.id,scenarios); q('name').value=''; update(); q('status').textContent=`Saved ${name}.`;
    });
    q('scenarios').addEventListener('click',event=>{
      const button=event.target.closest('button'); if(!button) return;
      if(button.hasAttribute('data-restore')) {
        settings={...defaults(build),...scenarios[Number(button.dataset.restore)].settings};
        syncInputs();refreshDuration();update();q('status').textContent='Scenario loaded.';
      } else if(button.hasAttribute('data-remove')) {
        scenarios.splice(Number(button.dataset.remove),1);saveScenarios(build.id,scenarios);update();q('status').textContent='Scenario deleted.';
      }
    });
    q('record').addEventListener('click',async()=>{
      if(typeof host.recordRun !== 'function') {q('status').textContent='Recording unavailable.';return;}
      const label=q('name').value.trim() || `Boss simulator · ${settings.duration}s`;
      try {
        await host.recordRun(label,{kill,settings:{...settings}, inputs:[rod,arrow].map(({AverageDamage,Speed,ManaCost,ProjectileCount})=>({AverageDamage,Speed,ManaCost,ProjectileCount})),mana:stats.Mana,regen:stats.ManaRegen, checkpoints:recent.checkpoints});
        q('status').textContent='Run recorded.';
      } catch (error) {q('status').textContent=`Run could not be recorded: ${error.message || error}`;}
    });
    refreshDuration();
    update();
  }

  // One PoB socket group at a time. Never add independent DPS figures implicitly.
  function estimate(dps, uptime, life, shield=0) {
    if (!Number.isFinite(dps) || dps < 0) return {effective:null,seconds:null};
    const effective=dps * clamp(numeric(uptime,0),0,100) / 100;
    const pool=numeric(life,0)+Math.max(0,numeric(shield,0));
    const seconds=life>0 && effective>0 && Number.isFinite(pool) ? pool/effective : null;
    return {effective,seconds};
  }

  const genericDrafts=new Map();
  function renderGenericSim(el,build,equipped) {
    const boss=build.boss || {};
    const target=boss.name || build.targetLabel || 'Saved enemy';
    const key=JSON.stringify([build.id,target]);
    const initial={life:boss.hp??'',shield:boss.es??0,uptime:80};
    let draft=genericDrafts.get(key) || {...initial};
    const choices=[];
    for (const [field,id] of [['stats',build.skill],['secondaryStats',build.secondary]]) {
      if (!id || !build[field])continue;
      const name=build.groups.find(g=>g.id===id)?.name || 'Skill';
      for (const prefix of ['', 'Minion.']) {
        const dps=b=>b?.[field]?.[prefix+'CombinedDPS'] ?? b?.[field]?.[prefix+'TotalDPS'];
        if(prefix && !dps(build) && !dps(equipped))continue;
        choices.push({id:id+prefix,label:name+(prefix?' · Minion':''),dps});
      }
    }
    if(!choices.length){
      el.innerHTML='<p>Select an active skill to estimate fight duration.</p>';
      return;
    }
    const options=choices.map((o,i)=>`<option value="${i}">${escapeHTML(o.label)}</option>`).join('');
    const defenses=['fire','cold','lightning','chaos'].filter(k=>boss[k]!=null)
      .map(k=>k+' '+boss[k]+'%').join(' · ');
    const source=/^https:\/\/poe2db\.tw\//.test(boss.url||'')
      ? `<a href="${escapeHTML(boss.url)}" target="_blank" rel="noopener">Encounter data ↗</a>` : '';
    el.innerHTML=`<h1>Boss simulator</h1><div class="grid">
      <section class="pane editor"><h2>${escapeHTML(target)}</h2>
        <p>${escapeHTML(defenses || 'Choose an encounter above to apply its available defences.')} ${source}</p>
        <label>Damage source <select data-field="source">${options}</select></label>
        <label>Target life <input data-field="life" type="number" min="1" placeholder="Enter life or select an encounter"></label>
        <label>Energy shield <input data-field="shield" type="number" min="0"></label>
        <label><span>Damage uptime <output data-field="percent"></output></span>
          <input data-field="uptime" type="range" min="0" max="100"></label>
        <div class="row"><button data-field="reset">Reset</button>
          <button data-field="record" class="primary">Record run</button></div>
        <div role="status" data-field="status"></div>
      </section>
      <section class="pane"><small class="eyebrow">Estimated kill time</small>
        <h2 data-field="time" aria-live="polite"></h2>
        <div data-field="results" class="comparison"></div>
        <p class="sub">One source at a time. PoB’s combined DPS (or total DPS when unavailable) is scaled by the share of time it deals damage. Life and shield form one pool. Adjust uptime for movement and phases. This estimate omits recharge, healing, overlap, ramp-up and resource constraints.</p>
        <p class="sub">${escapeHTML(boss.note||'')}</p>
      </section></div>`;
    const q=name=>el.querySelector('[data-field="'+name+'"]');
    const showTime=t=>t===null?'—':t<.01?'<0.01 s':t.toFixed(2)+' s';
    const showDps=n=>Number.isFinite(n)?fmt(n):'—';
    let record;
    function update(){
      const choice=choices[+q('source').value];
      draft={life:q('life').value,shield:q('shield').value,uptime:+q('uptime').value};
      genericDrafts.set(key,draft);
      const calc=stats=>estimate(choice.dps(stats),draft.uptime,+draft.life,+draft.shield);
      const result=calc(build);
      const row=(label,stats)=>{
        const r=calc(stats);
        return `<tr><td>${label}</td><td>${showDps(choice.dps(stats))}</td><td>${showDps(r.effective)}</td><td>${escapeHTML(showTime(r.seconds))}</td></tr>`;
      };
      q('status').textContent='';
      q('time').textContent=result.effective===null?'No DPS reported for this source'
        :result.effective===0?'No damage at this uptime'
        :result.seconds===null?'Enter positive target life':showTime(result.seconds);
      q('percent').textContent=draft.uptime+'%';
      q('results').innerHTML=`<table><thead><tr><th>Gear</th><th>PoB DPS</th><th>Effective</th><th>Time</th></tr></thead>
        <tbody>${equipped?row('Equipped',equipped)+row('Preview',build):row('Equipped',build)}</tbody></table>`;
      record={target,source:choice.label,dps:choice.dps(build),...draft,...result};
      q('record').disabled=result.seconds===null;
    }
    function fill(){
      for(const k of ['life','shield','uptime'])q(k).value=draft[k];
      update();
    }
    for(const k of ['life','shield','uptime','source'])q(k).oninput=update;
    q('reset').onclick=()=>{draft={...initial};fill()};
    q('record').onclick=()=>{
      host.recordRun('Boss · '+target+' · '+record.source,record);
      q('status').textContent='Run recorded.';
    };
    if(!choices[0].dps(build)){
      const alt=choices.findIndex(c=>c.dps(build)>0);
      if(alt>=0)q('source').value=alt;
    }
    fill();
  }

  host.renderGenericSim=renderGenericSim;
  host.renderSim = renderSim;
  if (typeof module !== 'undefined' && module.exports) module.exports = {simulate,defaults,estimate};
})(typeof window === 'undefined' ? globalThis : window);
