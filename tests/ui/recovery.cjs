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
   let crashed=false,consent=false;
   const library={favorites:{},recent:{}};
   window.pywebview={api:{invoke:async(command,args)=>{
    if(command==='play')crashed=true;
    if(command==='skin_equip')consent=window.consent=args.publish;
    const data={
     snapshot:()=>state,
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
      crashed=false;
      return {failed:'p',exitMessage:'Код 1',diagnosis:{title:'Ошибка загрузчика',advice:'Проверь моды',action:'mods'}};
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
  await page.getByRole('button',{name:'Проверить моды'}).click();
  await page.locator('.installed-result').first().waitFor();
  assert((await page.locator('.installed-result').count())<130);
  await page.locator('#main').evaluate(el=>{el.scrollTop=el.scrollHeight;});
  await page.getByText('Sample 499',{exact:true}).waitFor();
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
