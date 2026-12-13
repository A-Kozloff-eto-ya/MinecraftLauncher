const {chromium, launchOptions} = require('./browser.cjs');
const assert=require('node:assert/strict');

const server=require('./browser.cjs').uiServer();

(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 let browser;
 try{
  browser=await chromium.launch(launchOptions);
  for(const mode of ['unmatched','offline','up-to-date','repair-without-updates','cancel-download']){
   const page=await browser.newPage({viewport:{width:860,height:600},reducedMotion:'reduce'}),errors=[];
   page.on('pageerror',err=>errors.push(String(err)));
   await page.addInitScript(mode=>{
    const profile={id:'fixture',name:'Сборка новичка',version:'1.21.1',loader:'fabric',edition:'1.21.1 · Fabric',installed:true};
    let active={}, endDownload;
    window.noviceCalls=[];
    const known=mode!=='unmatched'&&mode!=='offline';
    const row={project:'catalogMod',title:'Пример мода — распространённое длинное название по-русски',current:'1.0',enabled:true,choices:[{id:'next',version:'2.0'}]};
    window.pywebview={api:{invoke:async(action,args)=>{
     window.noviceCalls.push([action,args]);
     const okay=data=>({ok:true,data});
     if(action==='snapshot')return okay({profiles:[profile],recent:[],selected:'fixture',activity:{}});
     if(action==='activity')return okay(active);
     if(action==='mods')return okay({mods:[{file:'sample.jar',name:row.title,version:'1.0',enabled:true,project:known?'catalogMod':null,versioned:known}],undo:null});
     if(action==='mod_recognize')return okay({linked:[],changed:false,error:mode==='offline'?'Нет связи с каталогом. Проверь интернет.':''});
     if(action==='mod_updates')return okay({token:'scan',updates:mode==='cancel-download'?[row]:[],local:known?0:1,unavailable:[],checked:known?1:0,sources:{error:mode==='offline'?'Нет связи с каталогом. Проверь интернет.':'',linked:[]}});
     if(action==='mod_updates_preflight')return okay(mode==='repair-without-updates'&&!Object.keys(args.selected).length?
      {problem:'Установленная зависимость не подходит.',repair:{project:row.project,version:'next',row,label:'Выбрать версию 2.0'}}:{problem:null});
     if(action==='mod_updates_plan')return okay({title:'Применить обновления модов',label:'Обновить выбранные',modUpdates:[{title:row.title,old:'1.0',new:'2.0',enabled:true}],lines:[],token:'plan'});
     if(action==='commit'){
      active={busy:true,operation:'cancel-fixture',status:'Скачиваю sample.jar…',progress:.5};
      return await new Promise(resolve=>{endDownload=resolve;});
     }
     if(action==='cancel_operation'){
      active={};endDownload({ok:false,cancelled:true,error:'Действие отменено.'});return okay(active);
     }
     return okay(null);
    }}};
   },mode);
   await page.goto(`http://127.0.0.1:${server.address().port}/`);
   await page.locator('.instance-title').click();
   await page.getByRole('button',{name:'Контент',exact:true}).click();
   const dialog=page.locator('#dialog');
   if(mode==='unmatched'||mode==='offline'){
    await page.getByRole('button',{name:/^Найти версии:/}).focus();
    await page.keyboard.press('Enter');
    const notice=page.locator('#toast');
    await notice.waitFor();
    assert.match(await notice.textContent(),mode==='offline'?/Проверь интернет/:/можно заменить вручную/);
    console.log(`PASS ${mode}: keyboard access, distinct readable response, no changes`);
   }else{
    await page.getByRole('button',{name:'Обновить всё',exact:true}).click();
    await dialog.getByRole('heading',{name:'Обновления модов'}).waitFor();
    if(mode==='up-to-date'){
     await dialog.getByText('Среди проверенных модов нет более новых стабильных версий.').waitFor();
     await dialog.locator('#bulk-preflight[data-state=ready]').waitFor({state:'attached'});
     assert(await dialog.locator('#bulk-preflight').isHidden());
     assert.deepEqual(await dialog.getByRole('contentinfo').getByRole('button').allTextContents(),['Закрыть']);
     await page.screenshot({path:'build/ui-tests/novice-already-current.png',animations:'disabled'});
     await dialog.locator('footer').getByRole('button',{name:'Закрыть',exact:true}).click();
     await dialog.waitFor({state:'hidden'});
     console.log('PASS up-to-date: only Close is shown, no redundant idle status.');
    }else if(mode==='repair-without-updates'){
     await dialog.getByText('Установленная зависимость не подходит.').waitFor();
     await dialog.getByRole('button',{name:'Выбрать версию 2.0'}).click();
     await dialog.locator('#bulk-preflight[data-state=ready]').waitFor();
     assert(await dialog.getByRole('button',{name:'Посмотреть изменения'}).isEnabled());
     console.log('PASS repair without updates: existing conflict stays actionable.');
    }else{
     await dialog.getByRole('button',{name:'Посмотреть изменения'}).click();
     await dialog.getByText('1.0 → 2.0',{exact:true}).waitFor();
     assert.equal(await page.evaluate(()=>window.noviceCalls.filter(([cmd])=>cmd==='commit').length),0);
     await dialog.getByRole('button',{name:'Обновить выбранные'}).click();
     await dialog.getByText('Скачиваю sample.jar…',{exact:true}).waitFor();
     await dialog.getByRole('button',{name:'Отменить',exact:true}).click();
     await dialog.waitFor({state:'hidden'});
     await page.locator('#mod-results').getByText('1.0 · Включён').waitFor();
     await page.waitForFunction(()=>document.querySelector('#toast').textContent==='Действие отменено.');
     console.log('PASS cancel while downloading: confirmation is required, cancel remains visible, old version stays installed');
    }
   }
   assert.deepEqual(errors,[]);
   await page.close();
  }
 }finally{await browser?.close();server.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
