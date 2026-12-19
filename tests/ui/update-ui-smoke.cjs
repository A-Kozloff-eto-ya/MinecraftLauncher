const {chromium, launchOptions} = require('./browser.cjs');
const assert=require('node:assert/strict');

const server=require('./browser.cjs').uiServer();

(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 let browser;
 try{
  browser=await chromium.launch(launchOptions);
  for(const mode of ['auto','skip-ready','skip-download','manual','notes','early-notes','offline','current','retry']){
   const page=await browser.newPage({viewport:{width:860,height:600}}), errors=[];
   page.on('pageerror',error=>errors.push(String(error)));
   await page.addInitScript(mode=>{
    const idle={supported:true,current:'1.3.2',phase:'idle',received:0,total:0};
    const available={...idle,phase:'available',version:'1.3.3',total:22*1048576};
    let downloadResolve;
    const calls=window.updateCalls=[];
    window.finishDownload=()=>downloadResolve({...available,phase:'ready',received:available.total});
    window.pywebview={api:{invoke:async(command,args)=>{
     calls.push([command,args]);
     const data={snapshot:{profiles:[],recent:[],nickname:'Player',memory:'4096',activity:{},autoUpdate:mode!=='manual',launcherUpdate:idle},
      activity:{},update_status:{...available,phase:'downloading',received:11*1048576},
      update_cancel:idle,auto_update:args.enabled,
      update_check:mode==='offline'?{...idle,phase:'error',error:'GitHub не отвечает.'}:mode==='current'?{...idle,phase:'current'}:
       mode==='retry'?{...available,phase:'retry',error:'Предыдущее автообновление не завершилось.'}:available};
     if(mode==='early-notes'&&command==='update_check')await new Promise(resolve=>window.finishCheck=resolve);
     if(command==='update_download')return {ok:true,data:await new Promise(resolve=>{downloadResolve=resolve;})};
     return {ok:true,data:data[command]};
    }}};
   },mode);
   await page.goto(`http://127.0.0.1:${server.address().port}/`);
   const modal=page.locator('#update-dialog');
   const count=action=>page.evaluate(action=>window.updateCalls.filter(([command])=>command===action).length,action);
   if(mode==='manual'){
    await page.getByRole('button',{name:'Настройки',exact:true}).click();
    assert.equal(await modal.isVisible(),false);
    await page.locator('#auto-update').check();
    await page.waitForFunction(()=>window.updateCalls.some(([command,args])=>command==='auto_update'&&args.enabled));
    await page.getByRole('button',{name:'Проверить обновления',exact:true}).click();
   }
   if(['offline','retry','current'].includes(mode)){
    await page.waitForFunction(()=>window.updateCalls.some(([action])=>action==='update_check'));
    await modal.waitFor({state:'hidden'});
    assert.equal(await count('update_install'),0);
    if(mode!=='current')assert.match(await page.locator('#toast').textContent(),/GitHub|Предыдущее/);
   }else{
    await modal.waitFor({state:'visible'});
    if(mode==='early-notes'){
     await modal.getByRole('button',{name:'Релизы на GitHub'}).click();
     assert.equal(await count('update_release'),1);
     await page.evaluate(()=>window.finishCheck());
    }
    await page.waitForFunction(()=>document.querySelector('#update-bar').value===50);
    assert.equal(await modal.locator('#update-current').textContent(),'1.3.2');
    assert.equal(await modal.locator('#update-version').textContent(),'1.3.3');
    if(['notes','manual','skip-download'].includes(mode)){
     await modal.getByRole('button',{name:'Что изменилось на GitHub'}).click();
     assert.equal(await count('update_release'),1);
    }
    if(mode==='skip-download'){
     await page.keyboard.press('Escape');
     await modal.waitFor({state:'hidden'});
     assert.equal(await count('update_cancel'),1);
     await page.evaluate(()=>window.finishDownload());
     assert.equal(await count('update_install'),0);
    }else{
     await page.evaluate(()=>window.finishDownload());
     const install=modal.getByRole('button',{name:'Установить и перезапустить'});
     await install.waitFor();
     if(mode==='manual'||mode==='notes'||mode==='early-notes'){
      assert.equal(await modal.locator('#update-countdown').count(),0);
      assert.equal(await count('update_install'),0);
      await install.click();
      assert.equal(await count('update_install'),1);
     }else{
      await modal.locator('#update-countdown').waitFor();
      assert.equal(await count('update_install'),0);
      await page.screenshot({path:'build/ui-tests/update-countdown.png',animations:'disabled'});
      if(mode==='skip-ready'){
       await modal.getByRole('button',{name:'Запустить без обновления'}).click();
       await modal.waitFor({state:'hidden'});
       await page.clock.install();await page.clock.fastForward(6000);
       assert.equal(await count('update_install'),0);
      }else{
       await page.waitForFunction(()=>window.updateCalls.filter(([action])=>action==='update_install').length===1);
       await page.keyboard.press('Escape');
       assert.equal(await modal.isVisible(),true);
      }
     }
    }
   }
   assert.deepEqual(errors,[]);
   console.log(`OK ${mode}`);
   await page.close();
  }
 }finally{await browser?.close();server.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
