const {chromium, launchOptions} = require('./browser.cjs');
const assert=require('node:assert/strict');
const server=require('./browser.cjs').uiServer();

(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch(launchOptions);
 try{
  const page=await browser.newPage({viewport:{width:860,height:600},reducedMotion:'reduce'}), errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.addInitScript(()=>{
   const profile={id:'forge',name:'Выживание',version:'1.20.1',loader:'forge',edition:'1.20.1 · Forge',installed:true};
   const rows=[
    {project:'jei',title:'JEI',current:'15.20',enabled:true,choices:[{id:'jei244',version:'15.75.0.244'},{id:'jeiOther',version:'15.74'}]},
    {project:'other',title:'Другой мод',current:'1.0',enabled:true,choices:[{id:'other2',version:'2.0'}]},
   ];
   window.calls=[];
   window.pywebview={api:{invoke:async(action,args)=>{
    window.calls.push([action,args]);
    const okay=data=>({ok:true,data});
    if(action==='snapshot')return okay({profiles:[profile],recent:[],selected:'forge',activity:{}});
    if(action==='activity')return okay({});
    if(action==='mods')return okay({mods:[],undo:null});
    if(action==='mod_updates')return okay({token:'scan',updates:rows,local:0,unavailable:[],checked:2});
    if(action==='mod_updates_preflight'){
     if(!args.selected.jei)return okay({problem:null});
     const token='offer:'+args.selected.jei;
     if(args.test_dependencies?.includes(token))return okay({problem:null,testDependencies:['MezzConfig · 0.7.1']});
     return okay({problem:'JEI требует MezzConfig. Подходящая версия помечена как бета.',
      beta:{token,project:'jei',version:args.selected.jei,title:'MezzConfig',number:'0.7.1'},
      keep:{project:'jei',title:'JEI',version:'15.20'}});
    }
    if(action==='mod_updates_plan')return okay({title:'Применить обновления модов',label:'Обновить выбранные',lines:[
     'Добавить зависимость: MezzConfig · 0.7.1 (бета, разрешена для этого обновления)',
    ],modUpdates:[{title:'JEI',old:'15.20',new:'15.74',enabled:true}],token:'preview'});
    return okay(null);
   }}};
  });
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.locator('.instance-title').click();
  await page.getByRole('button',{name:'Контент',exact:true}).click();
  await page.getByRole('button',{name:'Обновить всё',exact:true}).click();
  const dialog=page.locator('#dialog');
  const allow=dialog.getByRole('button',{name:'Разрешить бету MezzConfig 0.7.1'});
  const review=dialog.getByRole('button',{name:'Посмотреть изменения'});
  const jei=dialog.getByRole('checkbox',{name:'JEI',exact:true});
  await allow.waitFor();
  assert(await review.isDisabled());
  await page.screenshot({path:'build/ui-tests/jei-mezzconfig-beta.png',animations:'disabled'});
  await dialog.getByRole('button',{name:'Оставить текущую версию'}).click();
  await dialog.getByText('Выбрано 1 из 2').waitFor();
  assert(!await jei.isChecked());
  assert(await dialog.getByRole('checkbox',{name:'Другой мод',exact:true}).isChecked());
  await jei.check();
  await allow.click();
  await dialog.getByText('Разрешённая бета-зависимость · MezzConfig · 0.7.1').waitFor();
  await dialog.getByRole('button',{name:'Отозвать разрешение на беты'}).click();
  await allow.waitFor();
  assert(await review.isDisabled());
  await allow.click();
  await dialog.getByText('Разрешённая бета-зависимость · MezzConfig · 0.7.1').waitFor();
  await dialog.locator('.mod-update-card').first().locator('.select-trigger').click();
  await page.getByRole('option',{name:'15.74',exact:true}).click();
  await allow.waitFor();
  assert(await review.isDisabled());
  await allow.click();
  await review.click();
  await dialog.getByText('Добавить зависимость: MezzConfig · 0.7.1 (бета, разрешена для этого обновления)').waitFor();
  const call=await page.evaluate(()=>window.calls.find(([cmd])=>cmd==='mod_updates_plan'));
  assert.deepEqual(call[1].test_dependencies,['offer:jeiOther']);
  assert(!await page.evaluate(()=>window.calls.some(([cmd])=>cmd==='commit')));
  assert.deepEqual(errors,[]);
  console.log('PASS beta dependency: keep current, approve, revoke, change selected version, review without committing.');
 }finally{await browser.close();server.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
