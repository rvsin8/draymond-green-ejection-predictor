/Users/rav/.zprofile:8: no such file or directory: /Users/rav/.rbenv/bin/rbenv
// Historical read-only smoke on the actual one-port production app; no live data or training.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const base=process.env.EJECTION_LAB_TEST_URL, executablePath=process.env.CHROME_PATH, out=process.env.EJECTION_LAB_QA_OUTPUT;
if(!base||!executablePath||!out||!['127.0.0.1','localhost'].includes(new URL(base).hostname))throw new Error('Use a private loopback server, Chrome executable, and output directory.');
const {chromium}=require(process.env.PLAYWRIGHT_CORE_PATH||'playwright-core');
fs.mkdirSync(out,{recursive:true});
(async()=>{
 const browser=await chromium.launch({executablePath,headless:true});
 const report={scope:'private loopback unified production frontend and frozen read-only API; desktop plus phone viewport emulation; no live forecast, training or hosted deployment',browser:browser.version(),checks:[],errors:[]};
 const pageErrors=[];
 async function context(viewport,phone=false){
  const c=await browser.newContext({viewport,isMobile:phone,hasTouch:phone,reducedMotion:'reduce',deviceScaleFactor:1});
  await c.route('**/*',r=>new URL(r.request().url()).origin===new URL(base).origin?r.continue():r.abort());
  return c;
 }
 function monitor(p){p.on('pageerror',e=>pageErrors.push(e.stack));p.setDefaultTimeout(30000)}
 try{
  const desk=await context({width:1280,height:900}),p=await desk.newPage();monitor(p);
  await p.goto(base);await p.getByRole('heading',{name:'Draymond Green',exact:true}).waitFor();
  assert.match(await p.locator('header').innerText(),/No live forecasts/);
  assert.match(await p.locator('main').innerText(),/not a model prediction/);
  report.checks.push('actual root player profile and explicit historical-only disclaimer');
  await p.getByRole('heading',{name:'Pregame ejection risk by game'}).waitFor();
  const season=p.getByRole('combobox',{name:'Season',exact:true});
  let response=p.waitForResponse(r=>r.url().includes('/players/203110/games?season=2023')&&r.status()===200);
  await season.selectOption('2023');const games=await (await response).json();
  assert(games.length>0&&games.every(g=>g.kind==='backtest'));
  report.checks.push('season change retrieves actual recorded backtest rows');
  await p.getByRole('link',{name:'Backtest',exact:true}).click();
  await p.getByRole('heading',{name:'The evidence film room'}).waitFor();
  const select=p.getByRole('combobox',{name:'Prediction target'});
  for(const target of ['technical','flagrant','ejection_rest_of_game','ejection']){
   const res=p.waitForResponse(r=>r.url().endsWith('/backtest/'+target)&&r.status()===200);
   await select.selectOption(target);
   const card=await (await res).json();
   assert.equal(card.target,target);
   assert.deepEqual(card.test.seasons,[2021,2022,2023,2024,2025]);
   await p.getByRole('heading',{name:'The evidence film room'}).waitFor();
  }
  report.checks.push('all four frozen target tabs independently fetch correct historical study reports');
  for(const name of ['filmroom-alerts.svg','filmroom-margin.svg']){
   const img=p.locator('img[src$="'+name+'"]');await img.scrollIntoViewIfNeeded();
   await img.evaluate(i=>i.decode());
   assert(await img.evaluate(i=>i.naturalWidth>0));
   const served=Buffer.from(await (await p.request.get(new URL('/evidence/'+name,base).href)).body());
   const local=fs.readFileSync(path.join(__dirname,'../public/evidence',name));
   assert.equal(crypto.createHash('sha256').update(served).digest('hex'),crypto.createHash('sha256').update(local).digest('hex'));
  }
  report.checks.push('both actual filmroom SVGs load and served bytes match committed files');
  await p.screenshot({path:path.join(out,'backtest-desktop.png'),fullPage:false});
  await p.getByRole('link',{name:'Data quality',exact:true}).click();await p.getByText('37,983',{exact:true}).waitFor();
  assert.match(await p.locator('main').innerText(),/37,986/);report.checks.push('actual data-quality page shows recorded coverage denominator');
  await p.getByRole('link',{name:'Prototype (mock)',exact:true}).click();await p.getByRole('note').getByText('MOCK DATA: invented numbers, no model').waitFor();
  report.checks.push('prototype clearly identified as made up, not model or live data');
  await desk.close();
  const mobile=await context({width:390,height:844},true),m=await mobile.newPage();monitor(m);
  await m.goto(new URL('/#/backtest',base).href);await m.getByRole('heading',{name:'The evidence film room'}).waitFor();
  assert(await m.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  const img=m.locator('img[src$="filmroom-alerts.svg"]');await img.scrollIntoViewIfNeeded();await img.evaluate(i=>i.decode());
  assert(await img.evaluate(i=>i.naturalWidth>0));
  await m.screenshot({path:path.join(out,'backtest-phone-emulation.png')});
  report.checks.push('390px backtest layout and evidence SVG load without document overflow');
  await mobile.close();
  const failed=await context({width:1000,height:800}),q=await failed.newPage();monitor(q);
  await q.route('**/api/v1/backtest/*',r=>r.fulfill({status:503,contentType:'application/json',body:'{"detail":"Injected unavailable historical API"}'}));
  await q.goto(new URL('/#/backtest',base).href);
  await q.getByRole('alert').getByText('Injected unavailable historical API').waitFor();
  assert.equal(await q.getByRole('heading',{name:'The evidence film room'}).count(),0);
  assert.match(await q.locator('main').innerText(),/No placeholder numbers/);
  report.checks.push('actual unavailable-API state refuses stale or fabricated evidence/placeholder predictions');
  await failed.close();
  assert.deepEqual(pageErrors,[]);report.checks.push('zero uncaught browser JS errors');report.pass=true;
 }catch(e){report.errors.push(String(e),...pageErrors);report.pass=false;throw e}
 finally{fs.writeFileSync(path.join(out,'runtime-gate.json'),JSON.stringify(report,null,2)+'\n');await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
