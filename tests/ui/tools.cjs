const {chromium,launchOptions,uiServer}=require('./browser.cjs');
const assert=require('node:assert/strict');
const server=uiServer();
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch(launchOptions);
 try{
  for(const [width,height,deviceScaleFactor] of [[860,600,1.5],[1280,800,1.25],[1920,1080,1]]){
   const page=await browser.newPage({viewport:{width,height},deviceScaleFactor,reducedMotion:'reduce'});
   page.setDefaultTimeout(5000);
   const errors=[];
   page.on('pageerror',err=>errors.push(String(err)));
   await page.addInitScript(()=>{
    const p={id:'a',name:'Долина',version:'1.21.1',edition:'1.21.1 · Fabric',loader:'fabric',installed:true};
    const profiles=[p,{...p,id:'b',name:'Остров'}];
    const state={profiles,selected:'a',recent:['a'],activity:{},nickname:'Tester',memory:4096};
    window.calls=[];
    window.pywebview={api:{invoke:async(cmd,args)=>{
     window.calls.push(cmd);
     if(cmd==='retention'&&args?.save)window.saved=args.policy;
     const data={
      retention:args?.policy?{count:2,size:10485760}:{count:0,days:0,mib:0},
      snapshot:state,activity:{},statistics:[{name:p.name,seconds:1260,count:1,live:0}],
      downloads:{recent:[],active:{}},health:{runtime:'Fabric',java:'Java 21',issues:[],enabled:10,mods:10,worlds:1,free:1e9},
      compare:[{left:'Sodium',right:'—'}],worlds:{quick:true,worlds:[{title:'Лес',folder:'Forest'}]},
      backups:[{key:'copy',title:'Лес',build:'Долина',folder:'Forest',size:5242880,date:1710000000,reason:'Вручную'}],
      mods:Array.from({length:1000},(_,i)=>({file:'mod'+i+'.jar',name:'Test '+i,enabled:i!==718})),
      mod_history:[{key:'one',title:'Графика',old:'1',new:'2'}],
      java_list:[{path:'C:/Java/bin/java.exe',version:'21',vendor:'JVM',arch:'amd64'}],
      search:{installed:[],total_hits:1,hits:[{project_id:'abc',title:'Test pack',downloads:1200,author:'Demo',description:'Modrinth'}]},
      pack_plan:{title:'Test pack',confirm:true,label:'Скачать',lines:['1.0'],token:'one'},
      commit:{installed:'test.zip'}
     }[cmd];
     return {ok:true,data};
    }}};
   });
   await page.goto('http://127.0.0.1:'+server.address().port);
   const click=async selector=>page.locator(selector).first().click();
   const action=async a=>click('[data-do='+a+']');
   const close=()=>page.keyboard.press('Escape');
   const submit=()=>click('#dialog button[type=submit]');
   async function fit(){
    const bad=await page.evaluate(()=>[...document.querySelectorAll('#main,.modal-body,.tool-row,.catalog-result')].filter(el=>el.clientWidth>0&&el.scrollWidth>el.clientWidth+3).map(el=>el.className));
    assert.deepEqual(bad,[]);
   }
   async function review(name){
    await fit();
    if(width===860)await page.screenshot({path:'build/ui-tests/release-'+name+'.png',scale:'css',animations:'disabled'});
   }
   await click('.instance-title');await review('overview');
   await action('worlds');await page.locator('[data-do=worldSave]').waitFor();await review('worlds');
   await action('worldSave');await page.locator('[data-do=retention]').waitFor();await review('backups');
   await action('retention');await page.fill('#keep-count','3');await review('retention');await submit();
   await page.getByText(/под удаление попадает 2/).waitFor();await review('limits');await submit();
   await page.waitForFunction(()=>window.saved?.count===3);
   await action('backups');await action('worldRestore');await review('restore');await submit();
   await page.locator('[data-do=worldCopy]').waitFor();await fit();await close();
   await action('health');await page.locator('[data-do=repairFromTools]').waitFor();await review('health');await close();
   await action('compare');await submit();await page.getByText('Sodium',{exact:true}).waitFor();await review('compare');await close();
   await click('[data-key=settings][data-do=tab]');await action('javaList');await page.locator('[data-do=useRuntime]').first().waitFor();await review('java');await action('useRuntime');await submit();
   await click('[data-key=content][data-do=tab]');
   await page.locator('.installed-result').first().waitFor();
   await page.locator('#mod-filter').evaluate(el=>{el.value='disabled';el.dispatchEvent(new Event('change',{bubbles:true}));});
   await page.getByText('Test 718',{exact:true}).waitFor();
   assert.equal(await page.locator('.installed-result').count(),1);
   await review('mods');await action('historyMods');await page.locator('[data-do=historyUndo]').waitFor();await review('history');await action('historyUndo');await submit();
   await page.waitForFunction(()=>window.calls.includes('mod_version_undo'));
   await click('#profile-button');await click('#profile-menu [data-do=statistics]');await page.getByText('Игровое время',{exact:true}).last().waitFor();await review('stats');await close();
   await click('#utilities [data-do=downloads]');await page.locator('#job-now').waitFor();await review('downloads');await close();
   await click('#sections [data-do=discover]');
   for(const kind of ['modpack','resourcepack','shader']){
    await click('[data-do=packKind][data-key='+kind+']');
    await page.locator('[data-do=packPlan]').waitFor();await review(kind);
    assert.doesNotMatch(await page.locator('#catalog-results').innerText(),/modrinth/i);
   }
   if(width===860)await page.screenshot({path:'build/ui-tests/tools-packs.png',scale:'css'});
   await action('packPlan');await submit();
   await page.waitForFunction(()=>window.calls.includes('commit'));
   assert.deepEqual(errors,[]);
   console.log('OK tools, 1000 mods, catalog, scale',width,height,deviceScaleFactor);
   await page.close();
  }
 }finally{await browser.close();server.close();}
})().catch(err=>{console.error(err);server.close();process.exitCode=1;});
