const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {merge, Client} = require('./sync.js');
const calc = require('./calculations.js');
const clone = value => JSON.parse(JSON.stringify(value));
const initial = () => ({transactions:[{id:'a',date:'2026-09-01',amount:-10,category:'Other'}],snapshots:[],payeeOverrides:{a:'Other'},b1_td6:100});

test('merge preserves disjoint edits, added transactions, and null deletions', () => {
  const base = initial(), local = clone(base), remote = clone(base), conflicts = [];
  local.b1_td6 = 0;
  remote.transactions.push({id:'b',date:'2026-09-02',amount:-5});
  remote.payeeOverrides.a = null;
  const result = merge(base,local,remote,'',conflicts);
  assert.equal(result.b1_td6,0); assert.equal(result.transactions.length,2);
  assert.equal(result.payeeOverrides.a,null); assert.deepEqual(conflicts,[]);
});
test('conflicting transaction category edits require explicit resolution', () => {
  const base = initial(), local = clone(base), remote = clone(base), conflicts = [];
  local.transactions[0].category = 'Groceries'; remote.transactions[0].category = 'Travel';
  merge(base,local,remote,'',conflicts);
  assert.deepEqual(conflicts,['transactions.rows.a.category']);
  assert.equal(merge(base,local,remote,'',[],'remote').transactions[0].category,'Travel');
});
test('transaction deletion is not resurrected by unrelated edits', () => {
  const base = initial(), local = clone(base), remote = clone(base);
  local.transactions = []; remote.b1_td6 = 200;
  const result = merge(base,local,remote);
  assert.deepEqual(result.transactions,[]); assert.equal(result.b1_td6,200);
});

function harness() {
  const data = new Map(); const statuses = [];
  const storage = {getItem:k=>data.get(k) || null,setItem:(k,v)=>data.set(k,v)};
  let current = {revision:1,state:initial()}, posts = 0, failPull = false, loseReply = false;
  const client = new Client({api:'',key:'test',initial:initial(),storage,
    onState:()=>{},onEmpty:()=>{},onConflict:()=>{},onStatus:s=>statuses.push(s),
    fetch:async (url,opts) => {
      if (opts.method === 'GET') {
        if (failPull) throw new Error('offline');
        return {ok:true,status:200,json:async()=>clone(current)};
      }
      posts++;
      const req=JSON.parse(opts.body);
      if (current.mutationId === req.mutationId) return {ok:true,status:200,json:async()=>clone(current)};
      if (req.revision !== current.revision) return {ok:false,status:409,json:async()=>({current:clone(current)})};
      current={revision:current.revision+1,state:clone(req.state),mutationId:req.mutationId};
      if (loseReply) {loseReply=false;throw new Error('response lost');}
      return {ok:true,status:200,json:async()=>clone(current)};
    }});
  return {client,statuses,storage,get current(){return current;},set current(v){current=v;},get posts(){return posts;},set failPull(v){failPull=v;},set loseReply(v){loseReply=v;}};
}
function stop(h) { clearTimeout(h.client.timer); }
test('failed initial pull never pushes, even with queued changes', async () => {
  const h=harness(); h.failPull=true;
  h.client.change({...initial(),b1_td6:0});
  await h.client.sync(); stop(h);
  assert.equal(h.posts,0); assert.equal(h.client.ready,false);
});
test('opening with an unversioned stale cache adopts server without writing', async () => {
  const h=harness(); h.client.local.transactions=[];
  await h.client.sync(); stop(h);
  assert.equal(h.posts,0); assert.equal(h.client.local.transactions.length,1);
  assert.ok(h.storage.getItem('test-legacy-recovery'));
});
test('two devices editing different fields rebase safely', async () => {
  const h=harness(); await h.client.sync();
  const local=clone(h.client.local); local.b1_td6=0; h.client.change(local);
  const remote=clone(h.current); remote.revision++; remote.state.payeeOverrides.a=null; h.current=remote;
  await h.client.sync(); stop(h);
  assert.equal(h.current.state.b1_td6,0); assert.equal(h.current.state.payeeOverrides.a,null);
});
test('conflicting devices do not post until the user resolves', async () => {
  const h=harness(); await h.client.sync();
  h.client.change({...h.client.local,b1_td6:200});
  h.current={revision:2,state:{...initial(),b1_td6:300}};
  await h.client.sync(); assert.equal(h.posts,0); assert.ok(h.client.conflict);
  await h.client.resolve('remote'); stop(h);
  assert.equal(h.client.local.b1_td6,300); assert.equal(h.posts,0);
});
test('lost POST response is retried without creating a second revision', async () => {
  const h=harness(); await h.client.sync(); h.loseReply=true;
  h.client.change({...h.client.local,b1_td6:0}); await h.client.sync();
  assert.equal(h.current.revision,2);
  await h.client.sync(); stop(h);
  assert.equal(h.current.revision,2); assert.equal(h.client.local.b1_td6,0);
});
test('offline edits are persisted with their original base', async () => {
  const h=harness(); await h.client.sync(); h.failPull=true;
  h.client.change({...h.client.local,b1_td6:0}); await h.client.sync(); stop(h);
  const cache=JSON.parse(h.storage.getItem('test'));
  assert.equal(cache.base.b1_td6,100); assert.equal(cache.local.b1_td6,0);
});

test('synced cache stores one copy of the ledger and reloads it', async () => {
  const h=harness(); await h.client.sync(); stop(h);
  const cache=JSON.parse(h.storage.getItem('test'));
  assert.equal(cache.local,null); assert.equal(cache.revision,1);
  const again=new Client({key:'test',initial:{},storage:h.storage});
  assert.deepEqual(again.local,again.base); assert.notEqual(again.local,again.base);
});
test('full storage reclaims space, then drops the cache instead of leaving it stale', async () => {
  const h=harness(); await h.client.sync(); stop(h);
  const removed=[]; let reclaimed=0, full=true;
  h.storage.setItem=()=>{ if (full) throw new Error('QuotaExceededError'); };
  h.storage.removeItem=k=>removed.push(k);
  h.client.reclaim=()=>{ reclaimed++; };
  assert.equal(h.client.persist(),false);
  assert.equal(reclaimed,1); assert.deepEqual(removed,['test']);
  assert.match(h.statuses.at(-1),/storage full/i);
  h.client.reclaim=()=>{ full=false; };
  assert.equal(h.client.persist(),true); assert.deepEqual(removed,['test']);
});

const categories=[{name:'Groceries'},{name:'Insurance'},{name:'Transfer',excluded:true},{name:'Renovation',oneOff:true}];
test('forecast excludes transfers, income, one-offs and excluded transactions', () => {
  const transactions=[['Groceries',-100],['Groceries',50],['Transfer',-5000],['Renovation',-5000]].map(([category,amount],i)=>({id:String(i),date:'2026-01-01',category,amount}));
  transactions.push({date:'2026-01-01',category:'Groceries',amount:-10000,excluded:true});
  const result=calc.forecast({transactions},categories,1000,'2026-01-01','2026-01-10');
  assert.equal(result.totalYtd,100); assert.equal(result.totalForecast,3650);
});
test('lumpy forecast uses annual override while cash dates remain unchanged', () => {
  const state={transactions:[{date:'2026-01-05',category:'Insurance',amount:-1200}],categoryAnnualForecast:{Insurance:{amount:1200,period:'year'}}};
  const before=clone(state), result=calc.forecast(state,categories,2000,'2026-01-01','2026-01-10');
  assert.equal(result.totalForecast,1200); assert.deepEqual(state,before);
});
test('a budgeted category is forecast at its budget, not at past overspending', () => {
  const state={transactions:[{date:'2026-01-05',category:'Groceries',amount:-5000}],categoryAnnualForecast:{Groceries:{amount:100,period:'fortnight'}}};
  const result=calc.forecast(state,categories,2000,'2026-01-01','2026-03-01');
  assert.equal(result.catRows.find(r=>r.cat==='Groceries').forecastCat,2600);
  assert.equal(result.totalForecast,2600);
});
test('the Nov 2026 reset takes Groceries out of the discretionary pool once', () => {
  const s={...initial(),schemaVersion:1,discretionaryCats:['Eating out','Groceries','Wine'],migrations:{receipt_paid_nov2026:true,transit_landed_nov2026:true}};
  const result=migrations().applyMigrations(clone(s));
  assert.deepEqual(result.discretionaryCats,['Eating out','Wine']);
  result.discretionaryCats.push('Groceries'); migrations().applyMigrations(result);
  assert.deepEqual(result.discretionaryCats,['Eating out','Wine','Groceries']);
});
test('forecast has no stale result after override edits or removal', () => {
  const state={transactions:[],categoryAnnualForecast:{Insurance:1200}};
  assert.equal(calc.forecast(state,categories,2000,'2026-01-01','2026-01-10').totalForecast,1200);
  state.categoryAnnualForecast.Insurance=0;
  assert.equal(calc.forecast(state,categories,2000,'2026-01-01','2026-01-10').totalForecast,0);
});
test('fortnight boundaries survive NZ DST and dates before the anchor', () => {
  assert.equal(calc.alignedStart('2026-09-23','2026-10-07'),'2026-10-07');
  assert.equal(calc.alignedStart('2026-09-23','2026-09-22'),'2026-09-09');
  assert.equal(calc.dayIndex('2026-09-23','2026-10-06'),14);
});
function migrations() {
  const context={};vm.createContext(context);vm.runInContext(fs.readFileSync(__dirname+'/migrations.js','utf8'),context);
  return context;
}
test('paid receipt migration drops the old holding and tracks the transfer in transit once', () => {
  const state={...initial(),schemaVersion:1,dvrp_net:91500,conservative_balance:0,b2_balance:3000000,b2_cash:0,migrations:{}};
  const result=migrations().applyMigrations(clone(state));
  assert.equal('dvrp_net' in result,false);
  assert.equal(JSON.stringify(result.b2_pending),JSON.stringify({amount:100000,baseline:3000000}));
  const context=migrations(), once=JSON.stringify(result);
  context.applyMigrations(result); assert.equal(JSON.stringify(result),once);
});
test('paid receipt migration adds to an existing transfer and never invents one without the old holding', () => {
  const held={...initial(),schemaVersion:1,dvrp_net:91500,b2_balance:10,b2_pending:{amount:50,baseline:5},migrations:{}};
  assert.equal(migrations().applyMigrations(clone(held)).b2_pending.amount,100050);
  const none={...initial(),schemaVersion:1,b2_balance:10,migrations:{}};
  assert.equal(migrations().applyMigrations(clone(none)).b2_pending,undefined);
});
test('the confirmed Nov 2026 transfer is cleared once; other pending transfers are kept', () => {
  const landed={...initial(),schemaVersion:1,b2_balance:3377984.69,b2_pending:{amount:100000,baseline:3319417.8119519996},migrations:{receipt_paid_nov2026:true}};
  const result=migrations().applyMigrations(clone(landed));
  assert.equal(result.b2_pending,null); assert.equal(result.migrations.transit_landed_nov2026,true);
  const other={...initial(),schemaVersion:1,b2_pending:{amount:100000,baseline:3000000},migrations:{receipt_paid_nov2026:true}};
  assert.deepEqual(migrations().applyMigrations(clone(other)).b2_pending,{amount:100000,baseline:3000000});
});
test('family commitments: seeded once, budget changes wait for their date and for funding', () => {
  const s={...initial(),schemaVersion:1,migrations:{receipt_paid_nov2026:true,transit_landed_nov2026:true,groceries_out_of_pool_nov2026:true}};
  const seeded=migrations().applyMigrations(clone(s));
  assert.equal(seeded.setAside.status,'planned');
  assert.equal(seeded.setAside.items.reduce((t,i)=>t+i.amount,0),83350);
  const src=fs.readFileSync(__dirname+'/app.js','utf8');
  const grab=name=>{const i=src.indexOf('  function '+name+'(');const j=src.indexOf('\n  }\n',i);assert.ok(i>=0&&j>i,name);return src.slice(i,j+4);};
  const run=(state,today)=>{const c={state};vm.createContext(c);
    vm.runInContext('function todayISO(){return '+JSON.stringify(today)+';}function parseISO(s){return new Date(s+"T00:00:00");}function pad2(n){return n<10?"0"+n:""+n;}'+
      grab('itemPayments')+grab('setAsideDrawn')+grab('setAsideOwed')+grab('setAsideRemaining')+grab('applyScheduledBudgets')+';result={changed:applyScheduledBudgets(),remaining:setAsideRemaining()};',c);return c.result;};
  const st=clone(seeded); st.categoryAnnualForecast={'Family payments':{amount:1267.5,period:'fortnight'}};
  assert.equal(run(st,'2026-12-29').changed,false);
  assert.equal(run(st,'2027-03-05').changed,true);
  assert.equal(st.categoryAnnualForecast['Family payments'].amount,1150);   // Sarah change waits for funding
  assert.equal(st.scheduledBudgetChanges[1].applied,null);
  st.setAside.status='funded';
  const r=run(st,'2027-03-05');
  assert.equal(st.categoryAnnualForecast['Family payments'].amount,150);
  // Felix paid, one month of child support + dog, and the January term of Isobel's fees (1 of 8)
  assert.equal(Math.round(r.remaining),83350-9000-1575-4175);
});
test('Sharesies balances: seeded once and the cash float includes the Simplicity Cash Fund', () => {
  const st={...initial(),schemaVersion:1,b1_float:50268.73,migrations:{receipt_paid_nov2026:true,transit_landed_nov2026:true,groceries_out_of_pool_nov2026:true,commitments_nov2026:true}};
  const r=migrations().applyMigrations(clone(st));
  assert.equal(r.b1_float,50268.73);
  assert.equal(JSON.stringify(r.acctActualBalance.Savings),JSON.stringify({amount:13725.61,asOf:'2026-12-01',manual:true}));
  assert.equal(r.acctActualBalance.Accruals.amount,6312.95);
  r.sharesies.bucket1=20000; const again=migrations().applyMigrations(r);
  assert.equal(again.sharesies.bucket1,20000);   // never re-seeded over Mark's later entries
});
test('family account: kept outside net worth, so nothing more is subtracted from drawdown', () => {
  const src=fs.readFileSync(__dirname+'/app.js','utf8');
  const grab=name=>{const i=src.indexOf('  function '+name+'(');const j=src.indexOf('\n  }\n',i);assert.ok(i>=0&&j>i,name);return src.slice(i,j+4);};
  const seeded=migrations().applyMigrations(clone({...initial(),schemaVersion:1,migrations:{receipt_paid_nov2026:true,transit_landed_nov2026:true,groceries_out_of_pool_nov2026:true,sharesies_dec2026:true}}));
  const run=(state,today)=>{const c={state};vm.createContext(c);
    vm.runInContext('function todayISO(){return '+JSON.stringify(today)+';}function pad2(n){return n<10?"0"+n:""+n;}'+
      grab('itemPayments')+grab('setAsideDrawn')+grab('setAsideOwed')+grab('setAsideRemaining')+';result={owed:setAsideOwed(),kept:setAsideRemaining()};',c);return c.result;};
  const st=clone(seeded); st.setAside.status='funded';
  assert.equal(run(st,'2026-12-20').kept,83350);
  st.familyAccount={balance:90000,asOf:'2026-12-20'};
  assert.equal(run(st,'2026-12-20').kept,0);          // the account sits outside net worth already
  assert.equal(run(st,'2026-12-20').owed,83350);
});
test('the Sharesies Kids account is read as the family set-aside, not as Savings', () => {
  const src=fs.readFileSync(__dirname+'/app.js','utf8');
  const feed=src.match(/const SHARESIES_FEED = (\[[^\n]*\]);/)[1];
  const c={};vm.createContext(c);vm.runInContext('result=(name=>{const F='+feed+';const h=F.find(([re])=>re.test(name));return h?h[1]:null;});',c);
  assert.equal(c.result("Mark Rees' Kids"),'family');
  assert.equal(c.result("Mark Rees' Savings"),'savings');
  assert.equal(c.result("Mark Rees' Bucket 1"),'bucket1');
  assert.equal(c.result("Mark Rees' Accurals"),'accruals');
});
test('retirement projection: plan, simulation and affordable spending behave sensibly', () => {
  const base={startAge:52,endAge:95,liquid:1000000,cashShare:0.1,ks:0,ksAge:65,superAge:65,superAmount:0,rCash:0,rGrowth:0,sdGrowth:0,rKs:0,sdKs:0,spend:20000,lumps:[]};
  const flat=calc.retirementProjection(base,50);
  assert.equal(flat.lastsTo,null); assert.equal(flat.success,1);           // 44 years x $20k < $1M
  assert.equal(Math.round(flat.plan[flat.plan.length-1].liquid),1000000-44*20000);
  const short=calc.retirementProjection({...base,spend:30000},50);
  assert.equal(short.lastsTo,52+33);                                        // $1M lasts 33 full years at $30k
  assert.equal(calc.affordableSpend(base,0,0),22700);                         // 1,000,000 / 44 rounded down to $100
  const lump=calc.retirementProjection({...base,spend:30000,lumps:[{age:60,amount:400000}]},50);
  assert.equal(lump.lastsTo,null);
  const vol=calc.retirementProjection({...base,rGrowth:0.035,sdGrowth:0.09,spend:45000},400);
  assert.ok(vol.success>0.2 && vol.success<1, String(vol.success));
  assert.equal(JSON.stringify(vol),JSON.stringify(calc.retirementProjection({...base,rGrowth:0.035,sdGrowth:0.09,spend:45000},400)));  // seeded: stable
  assert.ok(vol.band.every(b=>b.p10<=b.p50 && b.p50<=b.p90));
});
test('versioned migration preserves explicit zero and is idempotent', () => {
  const context={};vm.createContext(context);vm.runInContext(fs.readFileSync(__dirname+'/migrations.js','utf8'),context);
  const state=initial();state.b1_td6=0;state.b1_td12=0;
  const result=context.applyMigrations(state);
  assert.equal(result.b1_td6,0); assert.equal(result.b1_td12,0);
  const once=JSON.stringify(result);context.applyMigrations(result);assert.equal(JSON.stringify(result),once);
});

test('expired ingress HTML preserves edits and requests reconnect without posting', async () => {
 const h=harness();const edited={...initial(),b1_td6:123};h.client.change(edited);
 h.client.fetch=async()=>({status:200,ok:true,headers:{get:()=> 'text/html'},json:async()=>{throw new SyntaxError('The string did not match the expected pattern.');}});
 assert.equal(await h.client.sync(),false);stop(h);
 assert.equal(h.client.reconnectRequired,true);assert.equal(h.posts,0);
 assert.equal(JSON.parse(h.storage.getItem('test')).local.b1_td6,123);
 assert.match(h.statuses.at(-1),/tap Reconnect/);
});
test('Bucket 2 is removed: everything outside KiwiSaver counts in B3', () => {
  const src = fs.readFileSync(__dirname+'/app.js','utf8');
  const grab = name => { const i = src.indexOf('  function '+name+'('); const j = src.indexOf('\n  }\n', i); assert.ok(i >= 0 && j > i, name); return src.slice(i, j+4); };
  const targets = src.match(/const TARGETS = \{[^}]*\};/)[0];
  const totals = state => { const c = {state}; vm.createContext(c);
    vm.runInContext(targets+grab('b1PendingRemaining')+grab('b2PendingRemaining')+grab('switchInFlight')+grab('totalsFromState')+';result=totalsFromState();', c); return c.result; };
  const all = totals({conservative_balance:0, b2_balance:4000000, ks_balance:500000});
  assert.equal(all.b2, 0); assert.equal(all.b3, 4000000); assert.equal(all.ks, 500000);
  const mixed = totals({conservative_balance:300000, b2_balance:3700000, b2_cash:10000});
  assert.equal(mixed.b2, 0); assert.equal(mixed.b3, 4010000); assert.equal(mixed.bridgeVehicles, 310000);
});
test('every version string matches the add-on version', () => {
  const d = __dirname, read = f => fs.readFileSync(d+'/'+f,'utf8');
  const v = read('config.yaml').match(/^version: "([^"]+)"/m)[1];
  assert.equal(read('akahu-proxy.py').match(/^VERSION = "([^"]+)"/m)[1], v, 'server VERSION');
  for (const m of read('app.js').matchAll(/'X-Finance-Client':\s*'([^']+)'/g)) assert.equal(m[1], v, 'app.js client header');
  assert.equal(read('sync.js').match(/'X-Finance-Client':\s*'([^']+)'/)[1], v, 'sync.js client header');
  assert.match(read('financial-plan-dashboard.html'), new RegExp('Finance '+v.replace(/\./g,'\\.')+'<'), 'settings label');
  assert.equal(JSON.parse(fs.readFileSync(d+'/../finance_connector/server/app_contract.json','utf8')).app_version, v, 'connector contract');
});
test('forecast reset: drops the spending override and plans to 95, once', () => {
  const s = {...initial(), schemaVersion:1, projection:{realB3:3.5, longevityAge:90, spend:110000}, migrations:{receipt_paid_nov2026:true,transit_landed_nov2026:true,groceries_out_of_pool_nov2026:true,commitments_nov2026:true,sharesies_dec2026:true}};
  const r = migrations().applyMigrations(clone(s));
  assert.equal(r.projection.spend, undefined); assert.equal(r.projection.longevityAge, 95); assert.equal(r.projection.realB3, 3.5);
  r.projection.spend = 120000; const r2 = migrations().applyMigrations(r);
  assert.equal(r2.projection.spend, 120000);
});
test('Gentrack proceeds placeholder: added once to Bucket 1 and shrinks as money lands', () => {
  const s = {...initial(), schemaVersion:1, migrations:{receipt_paid_nov2026:true,transit_landed_nov2026:true,groceries_out_of_pool_nov2026:true,commitments_nov2026:true,sharesies_dec2026:true,forecast_reset_dec2026:true}};
  const r = migrations().applyMigrations(clone(s));
  assert.equal(r.b1_pending.amount, 87388); assert.equal(r.b1_pending.baseline, 50115.35);
  r.b1_pending = null; assert.equal(migrations().applyMigrations(r).b1_pending, null);
  const src = fs.readFileSync(__dirname+'/app.js','utf8');
  const grab = name => { const i = src.indexOf('  function '+name+'('); const j = src.indexOf('\n  }\n', i); assert.ok(i >= 0 && j > i, name); return src.slice(i, j+4); };
  const targets = src.match(/const TARGETS = \{[^}]*\};/)[0];
  const totals = state => { const c = {state}; vm.createContext(c);
    vm.runInContext(targets+grab('b1PendingRemaining')+grab('b2PendingRemaining')+grab('switchInFlight')+grab('totalsFromState')+';result=totalsFromState();', c); return c.result; };
  const base = { b1_float: 50115.35, sharesies: { bucket1: 50115.35 }, b1_pending: { amount: 87388, baseline: 50115.35 } };
  assert.equal(totals(base).b1_pending, 87388);
  assert.equal(Math.round(totals(base).b1 * 100) / 100, 137503.35);
  const half = { ...base, b1_float: 90115.35, sharesies: { bucket1: 90115.35 } };
  assert.equal(totals(half).b1_pending, 47388); assert.equal(Math.round(totals(half).b1 * 100) / 100, 137503.35);
  const all = { ...base, b1_float: 137503.35, sharesies: { bucket1: 137503.35 } };
  assert.equal(totals(all).b1_pending, 0); assert.equal(Math.round(totals(all).b1 * 100) / 100, 137503.35);
});
