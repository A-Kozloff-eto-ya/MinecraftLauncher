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
   const rows=[
    {project:'a',title:'Главный мод улучшений',current:'2.0',enabled:true,choices:[{id:'a3',version:'3.0'},{id:'a2',version:'2.9'}]},
    {project:'b',title:'Дополнительная библиотека',current:'1.0',enabled:true,choices:[{id:'b2',version:'2.0'}]},
    {project:'c',title:'Другой мод',current:'1.1',enabled:true,choices:[{id:'c2',version:'2.0'}]},
   ];
   let actual=Object.fromEntries(rows.map(row=>[row.project,row.current])),pending=[],undo=null;
   window.bulkCalls=[];
   window.pywebview={api:{invoke:async(action,args)=>{
    window.bulkCalls.push([action,args]);
    const okay=data=>({ok:true,data});
    if(action==='snapshot')return okay(state);
    if(action==='activity')return okay({});
    if(action==='mods')return okay({mods:[...rows.map(row=>({file:row.project+'.jar',name:row.title,version:actual[row.project],enabled:row.enabled,project:row.project,versioned:true})),
     {file:'Импорт из архива.jar',name:'Локальный мод',version:'0.5',enabled:true,project:null,versioned:false}],undo});
    if(action==='mod_updates')return okay({token:'fixture-scan',updates:rows,local:1,unavailable:[],checked:3});
    if(action==='mod_update_notes')return okay('Описание версии '+args.version);
    if(action==='mod_updates_preflight'){
     if(args.selected.c)return okay({problem:'Локальный мод запрещает другую версию мода.',
      targetFile:'Импорт из архива.jar',keep:{project:'c',title:'Другой мод',version:'1.1'}});
     if(args.selected.a==='a2'&&args.selected.b!=='bExact'){
      if(!rows[1].choices.some(v=>v.id==='bExact'))rows[1].choices.push({id:'bExact',version:'0.9',required:true});
      return okay({problem:'Главный мод 2.9 требует библиотеку 0.9, а выбрана 2.0.',
       details:{dependent:'Главный мод улучшений',dependentVersion:'2.9',dependency:'Дополнительная библиотека',required:'0.9',selected:'2.0'},
       repair:{project:'b',version:'bExact',keep:false,label:'Выбрать Дополнительная библиотека 0.9',row:rows[1]}});
     }
     return okay({problem:null,fabricChecks:args.selected.b==='bExact'?['Совместимость подтверждена манифестами Fabric.']:[]});
    }
    if(action==='mod_updates_plan'){
     if(args.selected.c)return {ok:false,error:'Главный мод несовместим с «Другой мод».'};
     pending=rows.filter(row=>args.selected[row.project]).map(row=>({title:row.title,project:row.project,old:row.current,new:row.choices.find(v=>v.id===args.selected[row.project]).version,enabled:row.enabled}));
     return okay({title:'Применить обновления модов',label:'Обновить выбранные',modUpdates:pending,lines:['Установится весь выбранный набор.'],token:'fixture-plan'});
    }
    if(action==='commit'){
     assertNoConflict();undo={...pending[0],versions:pending};
     pending.forEach(change=>actual[change.project]=change.new);
    }
    if(action==='mod_version_undo'){undo.versions.forEach(change=>actual[change.project]=change.old);undo=null;}
    return okay(null);
   }}};
   function assertNoConflict(){if(pending.some(change=>change.project==='c'))throw Error('Conflict was applied');}
  });
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.locator('.instance-title').click();
  await page.getByRole('button',{name:'Контент',exact:true}).click();
   await page.locator('#mod-search').fill('Главный');
  await page.getByRole('button',{name:'Обновить всё',exact:true}).click();
  const dialog=page.locator('#dialog');
  await dialog.getByRole('heading',{name:'Обновления модов'}).waitFor();
  await dialog.getByText('Выбрано 3 из 3').waitFor();
   await dialog.getByText('Локальный мод запрещает другую версию мода.',{exact:true}).waitFor();
   await dialog.getByText('Импорт из архива.jar',{exact:true}).waitFor();
  assert(await dialog.getByRole('button',{name:'Посмотреть изменения'}).isDisabled());
  assert(!await page.evaluate(()=>window.bulkCalls.some(([command])=>command==='mod_updates_plan')));
  assert(!await page.evaluate(()=>window.bulkCalls.some(([command])=>command==='commit')));
   await page.screenshot({path:'build/ui-tests/mod-local-conflict-actions.png',animations:'disabled'});
   await dialog.getByRole('button',{name:'Показать мод в сборке'}).click();
   await dialog.waitFor({state:'hidden'});
   const fileCard=page.locator('[data-conflict-target]');
   await fileCard.getByText('Импорт из архива.jar',{exact:true}).waitFor();
   await page.waitForFunction(()=>document.activeElement?.hasAttribute('data-conflict-target'));
   assert(await fileCard.getByRole('button',{name:'Найти версии: Локальный мод'}).isVisible());
   assert.equal(await page.locator('#mod-search').inputValue(),'');
   await page.getByRole('button',{name:'К выбору обновлений',exact:true}).click();
   await dialog.getByText('Выбрано 3 из 3').waitFor();
   assert.equal(await page.locator('#mod-search').inputValue(),'Главный');
   assert.equal(await page.evaluate(()=>window.bulkCalls.filter(([command])=>command==='mod_updates').length),1);
   await dialog.getByRole('button',{name:'Оставить текущую версию'}).click();
  await dialog.getByText('Выбрано 2 из 3').waitFor();
   await dialog.getByText('По проверенным правилам конфликтов не найдено.').waitFor();
   assert(!await dialog.getByRole('checkbox',{name:'Другой мод',exact:true}).isChecked());
   assert(await dialog.getByRole('checkbox',{name:'Главный мод улучшений',exact:true}).isChecked());
   assert(await dialog.getByRole('checkbox',{name:'Дополнительная библиотека',exact:true}).isChecked());
   assert(!await page.evaluate(()=>window.bulkCalls.some(([command])=>command==='commit')));
  const a=dialog.locator('.mod-update-card').first();
  await a.locator('.select-trigger').click();
  await page.getByRole('option',{name:'2.9',exact:true}).click();
  await a.locator('summary').click();
  await a.getByText('Описание версии a2').waitFor();
  await dialog.locator('#bulk-preflight').getByText('Главный мод улучшений',{exact:true}).waitFor();
  await dialog.locator('#bulk-preflight').getByText('Версия 2.9',{exact:true}).waitFor();
  await dialog.locator('#bulk-preflight').getByText('В каталоге закреплена 0.9',{exact:true}).waitFor();
  await page.screenshot({path:'build/ui-tests/fabric-version-details.png',animations:'disabled'});
  await dialog.getByRole('button',{name:'Выбрать Дополнительная библиотека 0.9',exact:true}).click();
  assert.equal(await dialog.locator('#bulk-version-1').inputValue(),'bExact');
  await dialog.getByText('Совместимость подтверждена манифестами Fabric.',{exact:true}).waitFor();
  await page.screenshot({path:'build/ui-tests/mod-bulk-update-picker.png',animations:'disabled'});
  await dialog.getByRole('button',{name:'Посмотреть изменения'}).click();
  await dialog.getByText('2.0 → 2.9',{exact:true}).waitFor();
  await dialog.getByText('1.0 → 0.9',{exact:true}).waitFor();
  await dialog.getByRole('button',{name:'К выбору модов'}).click();
  await dialog.getByText('Выбрано 2 из 3').waitFor();
  assert.equal(await dialog.locator('#bulk-version-0').inputValue(),'a2');
  assert(!await dialog.getByRole('checkbox',{name:'Другой мод',exact:true}).isChecked());
  await dialog.getByRole('button',{name:'Посмотреть изменения'}).click();
  assert(!await page.evaluate(()=>window.bulkCalls.some(([command])=>command==='commit')));
  await dialog.getByRole('button',{name:'Обновить выбранные',exact:true}).click();
   await dialog.waitFor({state:'hidden'});
   await page.locator('#mod-search').fill('');
  await page.locator('#mod-results').getByText('2.9 · Включён').waitFor();
  await page.locator('#mod-results').getByText('0.9 · Включён').waitFor();
  await page.getByRole('button',{name:'Откатить обновление',exact:true}).click();
  await dialog.getByRole('button',{name:'Откатить',exact:true}).click();
  await page.locator('#mod-results').getByText('2.0 · Включён').waitFor();
  await page.locator('#mod-results').getByText('1.0 · Включён').waitFor();
  assert.deepEqual(errors,[]);
  console.log('Bulk-update UI OK: select and unselect, versions, notes, conflict, back, apply, undo');
 }finally{await browser?.close();server.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
