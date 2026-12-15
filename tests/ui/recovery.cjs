const {chromium,launchOptions,uiServer}=require('./browser.cjs');
const assert=require('node:assert/strict');
const server=uiServer();
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch(launchOptions);
 try{
  const page=await browser.newPage({viewport:{width:860,height:600},reducedMotion:'reduce'});
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on('pageerror',error=>errors.push(String(error)));
  await page.addInitScript(()=>{
   const profile={id:'p',name:'Сборка',edition:'1.21 · Fabric',loader:'fabric',installed:true};
   const state={profiles:[profile],selected:'p',recent:['p'],nickname:'Tester',memory:'4096',activity:{}};
    let crashed=false,consent=false,world;
   const library={favorites:{},recent:{}};
   window.pywebview={api:{invoke:async(command,args)=>{
      if(command==='play'){crashed=true;world=args.world;window.launchArgs=args;state.activity={running:'p'};}
    if(command==='skin_equip')consent=window.consent=args.publish;
    const data={
     snapshot:()=>state,
     statistics:()=>[],
       worlds:()=>({quick:true,worlds:[{folder:'Village',title:'Деревня',state:window.old?'warn':'ok',message:window.old?'Старая версия':''}]}),
       world_recovery:()=>{window.recovery=args;return {key:window.old?'older':'before',profile:'p',title:'Деревня',folder:'Village',fallback:window.old};},
      backups:()=>[{key:'newer',profile:'p',title:'Другой',folder:'Other'},
                   {key:'before',profile:'p',title:'Деревня',folder:'Village'}],
      restore_world:()=>{window.restored=args;},
     trash:()=>[{...profile,id:'removed',name:'Копия'}],
     restore_build:()=>{state.profiles.push({...profile,id:'removed',name:'Копия'});},
     search:()=>({hits:[{title:'Project',project_id:'mod',author:'Author',description:'Test'}],installed:[],total_hits:1}),
     project:()=>({title:'Project',description:'Demo'}),
     catalog_library:()=>{
      if(args.action==='favorite')library.favorites[args.project]=args.title;
      if(args.action==='view')library.recent[args.project]=args.title;
      return library;
     },
     versions:()=>({failed:['Forge']}),
     activity:()=>{
      if(!crashed)return {};
       if(window.deferCrash)return state.activity;
       crashed=false;state.activity={};window.reportedWorld=world;
       return {failed:'p',exitMessage:'Код 1',worldBackup:world==='Village'?'before':null,worldFolder:world,
               diagnosis:{title:'Ошибка загрузчика',advice:'Проверь моды',action:'mods'}};
     },
     mods:()=>Array.from({length:500},(_,i)=>({file:'mod'+i+'.jar',name:'Sample '+i,enabled:true})),
     appearance:()=>({looks:[{id:'one',name:'Образ',model:'default'}],shared:true,needsConsent:!consent,sync:consent?'Ник занят':null,active:'one'}),
     skin_equip:()=>({synced:false,error:'Ник занят'}),
    }[command];
    return {ok:true,data:data?.()};
   }}};
  });
  await page.goto('http://127.0.0.1:'+server.address().port);
  await page.locator('.feature [data-do=play]').click();
  await page.getByText('Ошибка загрузчика',{exact:true}).waitFor();
  assert.equal(await page.locator('[data-do=recoverWorld]').count(),0);
  await page.getByRole('button',{name:'Проверить моды'}).click();
  await page.locator('.installed-result').first().waitFor();
  assert((await page.locator('.installed-result').count())<130);
  await page.locator('#main').evaluate(el=>{el.scrollTop=el.scrollHeight;});
  await page.getByText('Sample 499',{exact:true}).waitFor();
  await page.locator('[data-do=tab][data-key=overview]').click();
  await page.locator('[data-do=worlds]').click();
  await page.locator('[data-do=worldPlay]').click();
  await page.evaluate(()=>{window.deferCrash=true;});
  await page.locator('#dialog button[type=submit]').click();
  await page.locator('[data-do=statistics]:visible').first().click();
  const statistics=page.locator('#dialog[open] h2').filter({hasText:'Игровое время'});
  await statistics.waitFor();
  await page.evaluate(()=>{window.deferCrash=false;});
  await page.waitForFunction(()=>window.reportedWorld==='Village');
  assert(await statistics.isVisible());
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Восстановить копию мира'}).click();
  assert.deepEqual(await page.evaluate(()=>window.recovery),{identifier:'p',folder:'Village',preferred:'before'});
  assert.equal(await page.locator('#world-name').inputValue(),'Village (копия)');
  assert.equal(await page.evaluate(()=>window.restored),undefined);
  await page.locator('#dialog button[type=submit]').click();
  await page.locator('[data-do=worldPlay]').waitFor();
  assert.deepEqual(await page.evaluate(()=>window.restored),{identifier:'p',key:'before',name:'Village (копия)'});
  await page.keyboard.press('Escape');
  await page.evaluate(()=>{window.old=true;});
  for(const mode of ['copy','original']){
   await page.locator('[data-do=worlds]').click();
   await page.locator('[data-do=worldPlay]').click();
   await page.getByRole('button',{name:'Создать копию и играть'}).waitFor();
   if(mode==='original'){
    await page.locator('[data-do=worldOriginal]').click();
    await page.getByText(/Minecraft откроет исходную папку/).waitFor();
   }
   await page.locator('#dialog button[type=submit]').click();
   await page.getByRole('button',{name:'Восстановить копию мира'}).click();
   await page.getByText(/Найдена другая проверенная копия/).waitFor();
   assert.equal(await page.evaluate(()=>window.launchArgs.world_mode),mode);
   await page.keyboard.press('Escape');
  }
  await page.locator('[data-do=tab][data-key=content]').click();
  await page.locator('#mod-search').fill('499');
  await page.waitForFunction(()=>document.querySelectorAll('.installed-result').length===1);
  await page.getByText('Sample 499',{exact:true}).waitFor();
  await page.locator('#utilities [data-do=settings]').click();
  await page.locator('[data-do=versions]').click();
  await page.locator('#toast').filter({hasText:'Не удалось обновить Forge'}).waitFor();
  await page.locator('#main [data-do=trash]').click();
  await page.locator('[data-do=restoreBuild]').click();
  await page.getByRole('heading',{name:'Копия',exact:true}).waitFor();
  await page.locator('#sections [data-do=discover]').click();
  await page.locator('.catalog-result [data-do=project]').click();
  await page.getByRole('button',{name:'В избранное'}).click();
  await page.getByRole('button',{name:'Убрать из избранного'}).waitFor();
  await page.keyboard.press('Escape');
  await page.locator('[data-do=catalogLibrary]').click();
  await page.waitForFunction(()=>document.querySelectorAll('.catalog-library [data-do=project]').length===2);
  await page.keyboard.press('Escape');
  await page.locator('#sections [data-do=skins]').click();
  await page.locator('[data-do=skinEquip]').click();
  await page.getByText('Опубликовать образ?').waitFor();
  assert.equal(await page.evaluate(()=>window.consent),undefined);
  await page.getByRole('button',{name:'Опубликовать и применить'}).click();
  await page.locator('.sync-note').filter({hasText:'Ник занят'}).waitFor();
  assert.equal(await page.evaluate(()=>window.consent),true);
  assert.deepEqual(errors,[]);
  console.log('PASS crash dialog, 500 mods, offline versions, trash, favorites, publication consent and errors');
 }finally{await browser.close();server.close();}
})().catch(error=>{console.error(error);server.close();process.exitCode=1;});
