const {chromium, launchOptions} = require('./browser.cjs');
const assert=require('node:assert/strict');

const server=require('./browser.cjs').uiServer();

(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 let browser;
 try{
  browser=await chromium.launch(launchOptions);
  const page=await browser.newPage({viewport:{width:860,height:600}}),errors=[];
  page.on('pageerror',err=>errors.push(String(err)));
  await page.addInitScript(()=>{
   const profile={id:'fixture',name:'Выживание',version:'1.21.1',loader:'fabric',edition:'1.21.1 · Fabric',installed:true};
   const state={profiles:[profile],recent:[],selected:'fixture',activity:{}};
   let current='2.4', undo=null, recognized=false;
   window.calls=[];
   window.pywebview={api:{invoke:async(action,args)=>{
    window.calls.push([action,args]);
    const okay=data=>({ok:true,data});
    if(action==='snapshot')return okay(state);
    if(action==='activity')return okay({});
    if(action==='mods')return okay({mods:[{file:'my-mod.jar',name:'Большой мод с длинным русским названием',version:current,enabled:true,project:recognized?'proj':null,versioned:recognized}],undo});
    if(action==='mod_recognize'){recognized=true;return okay({linked:[{project:'proj',file:args.filename}],changed:true});}
    if(action==='mod_versions')return okay({current,currentId:'old',title:'Большой мод',versions:[
     {id:'beta',version:'2.6',channel:'beta',date:'2026-12-01',notes:'- Тестовые изменения'},
     {id:'stable',version:'2.5',channel:'release',date:'2026-11-29',notes:'<p><strong>Стабильные изменения</strong></p>'},
     {id:'old',version:'2.4',channel:'release',date:'2026-10-25',notes:'Старая версия'}]});
    if(action==='mod_version_plan'){
     if(args.version==='stable')return {ok:false,error:'Новая версия несовместима с «Другой мод».'};
     return okay({title:'Сменить версию «Большой мод»',label:'Применить версию',modVersion:{old:current,new:'2.6'},lines:['Добавить зависимость: Библиотека'],token:'version-fixture'});
    }
    if(action==='commit'){undo={title:'Большой мод',old:current,new:'2.6'};current='2.6';}
    if(action==='mod_version_undo'){current=undo.old;undo=null;}
    return okay(null);
   }}};
  });
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.locator('.instance-title').click();
  await page.getByRole('button',{name:'Контент',exact:true}).click();
  await page.getByRole('button',{name:'Найти версии: Большой мод с длинным русским названием'}).click();
  const dialog=page.locator('#dialog');
  await dialog.getByRole('heading',{name:'Сменить версию мода'}).waitFor();
  assert.equal(await dialog.locator('#mod-version').inputValue(),'stable');
  assert.equal(await dialog.locator('#mod-version option').count(),1);
  assert.equal((await dialog.locator('#mod-version-notes strong').textContent()).trim(),'Стабильные изменения');
  await dialog.getByRole('button',{name:'Проверить изменения'}).click();
  await dialog.getByText('Новая версия несовместима с «Другой мод».',{exact:true}).waitFor();
  assert(!await page.evaluate(()=>window.calls.some(([command])=>command==='commit')));
  await dialog.getByRole('checkbox',{name:'Показывать тестовые версии'}).check();
  assert.equal(await dialog.locator('#mod-version option').count(),2);
  await dialog.locator('.select-trigger').click();
  await page.getByRole('option',{name:/2\.6.*Бета/}).click();
  assert.equal((await dialog.locator('#mod-version-notes li').textContent()).trim(),'Тестовые изменения');
  await dialog.getByRole('button',{name:'Проверить изменения'}).click();
  await dialog.getByText('Добавить зависимость: Библиотека',{exact:true}).waitFor();
  assert(!await page.evaluate(()=>window.calls.some(([command])=>command==='commit')));
  await page.screenshot({path:'build/ui-tests/mod-version-confirmation.png',animations:'disabled'});
  await dialog.getByRole('button',{name:'Применить версию'}).click();
  const undo=page.getByRole('button',{name:'Откатить смену версии',exact:true});
  await undo.click();
  await dialog.getByRole('button',{name:'Откатить',exact:true}).click();
  await page.locator('#mod-results').getByText('2.4 · Включён').waitFor();
  await undo.waitFor({state:'hidden'});
  assert.deepEqual(errors,[]);
  assert.deepEqual(await page.evaluate(()=>window.calls.find(([a])=>a==='mod_recognize')[1]),{identifier:'fixture',filename:'my-mod.jar'});
  assert.deepEqual(await page.evaluate(()=>window.calls.filter(([a])=>a==='mod_version_plan').map(([,args])=>args.version)),['stable','beta']);
  console.log('Mod version UI OK: recognize a local JAR, select versions, conflict, preview, confirm, undo');
 }finally{await browser?.close();server.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
