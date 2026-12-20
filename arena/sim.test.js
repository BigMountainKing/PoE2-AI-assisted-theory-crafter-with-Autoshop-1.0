const assert = require('node:assert/strict');
const {simulate, defaults} = require('./sim.js');

const build = {
  rod: {AverageDamage:100, Speed:1, ProjectileCount:2, ManaCost:10},
  arrow: {AverageDamage:20, Speed:1, ProjectileCount:1, ManaCost:5},
  stats: {Mana:100, ManaRegen:10},
};
const base = {...defaults(build), mana:false};

// Opening actions complete at t=1, then every second.
const direct = simulate(build, {...base, target:0}, 30);
assert.equal(direct.checkpoints[5].damage,100);
assert.equal(direct.checkpoints[10].damage,200);
assert.equal(direct.damage,600);

// Preplaced rods trigger once per arrow attack; at most 8 chains per rod.
const chains = simulate(build, {...base,target:0,preplaced:1},30);
assert.equal(chains.bursts,8);
assert.equal(chains.depleted,1);
assert.equal(chains.rodDamage,800);
assert.equal(chains.damage,1400);
const overlap = simulate(build,{...base,target:0,preplaced:1,overlap:50},30);
assert.equal(overlap.rodDamage,400);
const delayed = simulate(build,{...base,target:0,preplaced:1,delay:1},30);
assert.equal(delayed.checkpoints[5].bursts,4);
assert.equal(delayed.checkpoints[5].damage,500);

// Rods expire after 20s even when never triggered; the cap is respected.
const expires = simulate(build,{...base,target:0,preplaced:10,triggers:0},30);
assert.equal(expires.expired,10);
assert.equal(expires.rods,0);
const capped = simulate(build,{...base,target:10,placement:6,triggers:0},30);
assert.ok(capped.timeline.every(point=>point.rods<=10));
assert.equal(capped.rodAttacks,4);

// Mana spends on attack starts and prevents casts that cannot be paid for.
const dry = simulate({...build,stats:{Mana:10,ManaRegen:0}},{...base,target:0,mana:true},30);
assert.equal(dry.arrowAttacks,2);
assert.equal(dry.mana,0);
assert.ok(dry.manaWait>=27.9);
const shocked = simulate(build,{...base,target:0,shock:20},30);
assert.ok(Math.abs(shocked.damage-720)<0.001);

const restricted = simulate(build,{...base,target:0,uptime:0},30);
assert.equal(restricted.damage,0);
const electrocuted = simulate(build,{...base,target:0,uptime:0,electrocuteEvery:5,electrocuteDuration:2},30);
assert.ok(electrocuted.damage>0);
assert.ok(electrocuted.damage<direct.damage);
assert.ok(electrocuted.downtime<restricted.downtime);

console.log('Boss simulator assertions passed');
const kill = simulate(build,{...base,target:0},300,60);
assert.equal(kill.kill,3);
assert.equal(simulate(build,{...base,target:0,uptime:0},300,60).kill,undefined);
const {estimate} = require('./sim.js');
assert.deepEqual(estimate(100, 75, 200, 100), {effective:75,seconds:4});
assert.deepEqual(estimate(100, 100, 0, 100), {effective:100,seconds:null});
assert.deepEqual(estimate(100, 0, 200), {effective:0,seconds:null});
assert.deepEqual(estimate(undefined, 100, 200), {effective:null,seconds:null});
assert.deepEqual(estimate(250, 120, 625), {effective:250,seconds:2.5});
console.log('Generic uptime and encounter tests passed');

const {localRows,delta,safeLink} = require('./shop.js');
const ring = 'Rarity: MAGIC\nIron Ring\nItem Level: 10\nImplicits: 0\n+20 to maximum Life';
const prior = 'Item Class: Rings\n'+ring;
const parsed = localRows(prior+'\n\n'+ring+'\n'+prior, 'Ring 1');
assert.deepEqual(parsed.map(x=>x.raw),[prior,ring,prior]);
assert.equal(parsed[0].name,'Iron Ring');
assert.deepEqual(localRows(JSON.stringify({rows:[{raw:ring},prior]}),'Ring 1').map(x=>x.raw), [ring,prior]);
assert.throws(()=>localRows('Bad input','Helmet'), /Rarity/);
assert.throws(()=>localRows(Array(101).fill(ring).join('\n'),'Ring 1'), /100/);
assert.equal(delta(120,100), '+20 (+20%)');
assert.equal(safeLink('javascript:alert(1)'),'');
assert.equal(safeLink('https://www.pathofexile.com.example/trade2/search/poe2/abc'),'');
assert.ok(safeLink('https://www.pathofexile.com/trade2/search/poe2/Standard/demo'));
console.log('Item input and trade URL tests passed');
