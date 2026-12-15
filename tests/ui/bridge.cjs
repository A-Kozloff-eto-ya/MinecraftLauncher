const {chromium,launchOptions,uiServer}=require('./browser.cjs');
const {spawn}=require('node:child_process');
const readline=require('node:readline');
const assert=require('node:assert/strict');
const server=uiServer();
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch(launchOptions);
 const python=spawn(process.env.LAUNCHER_PYTHON||'.venv/Scripts/python.exe',['-X','utf8','tests/ui/bridge.py'],{windowsHide:true,stdio:['pipe','pipe','inherit']});
 const done=new Promise(resolve=>python.on('exit',resolve));
 const pending=new Map();
 let seq=0;
 readline.createInterface({input:python.stdout}).on('line',line=>{
  const [id,result]=JSON.parse(line);
  pending.get(id)(result);pending.delete(id);
 });
 try{
  const page=await browser.newPage({viewport:{width:1000,height:700}});
  page.setDefaultTimeout(12000);
  const errors=[];
  page.on('pageerror',err=>errors.push(String(err)));
  await page.exposeFunction('invokeBackend',(name,args)=>new Promise(resolve=>{
   pending.set(++seq,resolve);python.stdin.write(JSON.stringify([seq,name,args])+'\n');
  }));
  await page.addInitScript(()=>{window.pywebview={api:{invoke:(name,args)=>window.invokeBackend(name,args)}};});
  await page.goto('http://127.0.0.1:'+server.address().port);
  const click=selector=>page.locator(selector).first().click();
  const editCover=async()=>{await click('.instance [data-do=buildMenu]');await click('#context-menu [data-do=coverEdit]');};
  const saveCover=async()=>{
   await click('#dialog button[type=submit]');
   await page.locator('#dialog').waitFor({state:'hidden'});
   await page.getByText('Оформление сохранено.').waitFor();
  };
  await editCover();
  await click('[data-cover=theme][data-index="14"]');
  await page.locator('[data-prop=zoom]').press('ArrowRight');
  await page.setViewportSize({width:860,height:600});
  await page.screenshot({path:'build/ui-tests/cover-editor.png',animations:'disabled'});
  await saveCover();
  await page.locator('.feature img[src="covers/14.webp"]').waitFor();
  await editCover();
  assert.equal(await page.locator('[data-prop=zoom]').inputValue(),'101');
  await click('[data-cover=shots]');
  await click('[data-cover=shot]');
  await saveCover();
  await page.locator('.feature img[src^="data:image/webp"]').waitFor();
  await editCover();
  await click('[data-cover=shots]');
  await page.locator('[data-shot]').nth(0).check();
  await page.locator('[data-shot]').nth(1).check();
  await saveCover();
  await page.locator('.instance img[src^="data:image/webp"]').waitFor();
  await editCover();
  await click('[data-cover=files]');
  for(const action of ['file','icon']){
   await click('[data-cover='+action+']');
   await click('.picker-row');
   await click('#dialog button[type=submit]');
   await page.locator('.art-editor').waitFor();
  }
  await saveCover();
  await page.locator('.instance-title .instance-icon img').first().waitFor();
  await editCover();
  await click('[data-cover=reset]');
  await saveCover();
  await page.waitForFunction(()=>!document.querySelector('.instance-icon img'));
  await page.setViewportSize({width:1000,height:700});
  await click('.instance-title');
  await click('[data-do=worlds]');await click('[data-do=worldSave]');
   await click('[data-do=verifyBackup]');await click('#dialog button[type=submit]');
   await page.getByText(/прошла проверку ZIP и level.dat/).waitFor();
  await click('[data-do=worldRestore]');await click('#dialog button[type=submit]');
  await page.waitForFunction(()=>document.querySelectorAll('[data-do=worldSave]').length===2);
  await click('[data-do=recoverWorld]');
  assert.equal(await page.locator('#world-name').inputValue(),'Damaged (копия)');
  await click('#dialog button[type=submit]');
  await page.waitForFunction(()=>document.querySelectorAll('[data-do=worldSave]').length===3);
  assert.equal(await page.locator('[data-do=recoverWorld]').count(),1);
  await page.keyboard.press('Escape');
  await click('[data-do=health]');
  await page.getByText(/1000 из 1000/).waitFor();
  await page.keyboard.press('Escape');
  await click('[data-do=tab][data-key=content]');
  await page.locator('.installed-result').first().waitFor();
  await page.locator('.installed-result .mod-image img').waitFor();
  const mounted=await page.locator('.installed-result').count();
  assert(mounted>0&&mounted<180,mounted);
  await page.locator('#mod-search').fill('demo999.jar');
  await page.getByText('Test 999',{exact:true}).waitFor();
  await page.locator('.installed-result:only-child .mod-image img').evaluate(img=>img.decode());
  assert.deepEqual(errors,[]);
  console.log('OK Python bridge, archive, restore, diagnosis and search;',mounted,'mounted of 1000 mods');
 }finally{
  python.stdin.end();
  await browser.close();server.close();
  assert.equal(await done,0);
 }
})().catch(err=>{console.error(err);server.close();process.exitCode=1;});
