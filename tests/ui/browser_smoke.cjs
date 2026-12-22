const {chromium, launchOptions} = require('./browser.cjs');
const {resolve,join}=require("node:path");
const fs=require("node:fs");
const assert=require("node:assert/strict");
const galleryPath=resolve("build/ui-tests/skin-gallery-fixture.json");
const skinGallery=fs.existsSync(galleryPath)?JSON.parse(fs.readFileSync(galleryPath,"utf8")):null;
const fixtures=[
 {id:"adventure",modCount:86,lastPlayed:Date.now()/1000-86400,name:"Тихая долина",version:"1.21.1",loader:"fabric",edition:"1.21.1 · Fabric",installed:true,log:true,memory:null},
 {id:"create",name:"Мастерская Create",version:"1.20.1",loader:"forge",edition:"1.20.1 · Forge",installed:true,memory:4096},
 {id:"smooth",name:"Ванильное выживание",version:"1.21.4",loader:"vanilla",edition:"1.21.4 · Vanilla",installed:false},
 {id:"sky",name:"Зелёный небесный остров с невероятно длинным русским названием сборки",version:"1.21.1",loader:"neoforge",edition:"1.21.1 · NeoForge",installed:false},
];
const hits=[
 {project_id:"sodium",title:"Sodium",author:"CaffeineMC",icon_url:"https://cdn.modrinth.com/fixture/icon.png",description:"A rendering engine replacement for Minecraft with improved performance.",downloads:25000000,display_categories:["fabric","optimization"]},
 {project_id:"iris",title:"Iris Shaders",author:"Iris",description:"A modern shaders mod for Minecraft, built to work with Sodium.",downloads:14900000,display_categories:["fabric","decoration"]},
 {project_id:"lithium",title:"Lithium",author:"CaffeineMC",description:"A general-purpose optimization mod for Minecraft.",downloads:12800000,display_categories:["fabric","optimization"]},
 ...Array.from({length:57},(_,index)=>({project_id:"fixture"+index,title:"Тестовый мод "+(index+1)+(index%4===0?" с очень длинным названием и проверкой переноса длинного текста ".repeat(4):""),author:"Автор мода",
  description:index%3===0?"":index%3===1?"Короткое описание.":"Дополнительная карточка для проверки прокрутки в каталоге. ".repeat(6),downloads:1200+index})),
];
const server=require('./browser.cjs').uiServer();
(async()=>{
 await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
 const browser=await chromium.launch(launchOptions);
 try{
  const page=await browser.newPage({viewport:{width:1280,height:800},reducedMotion:'no-preference'});
  let releaseIcon;
  const iconGate=new Promise(resolve=>{releaseIcon=resolve;});
  await page.route("https://cdn.modrinth.com/fixture/icon.png",async route=>{
   await iconGate;
   await route.fulfill({contentType:"image/png",body:Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR1sAAAAASUVORK5CYII=","base64")});
  });
  page.setDefaultTimeout(7500);
  const errors=[];page.on("pageerror",err=>{errors.push(err.message);console.error(err);});
  page.on("console",message=>{if(message.type()==="error")console.error(message.text());});
  const cdp=await page.context().newCDPSession(page);
  await cdp.send("Runtime.enable");
  cdp.on("Runtime.exceptionThrown",evt=>console.error(JSON.stringify(evt.exceptionDetails)));
  await page.addInitScript(({profiles,hits,skinGallery})=>{
   const state={launcherUpdate:{current:"1.5.8"},profiles:[],selected:null,recent:[],nickname:"Player",memory:"4096",java:"",activity:{},skinService:true};
   const avatarImage="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR1sAAAAASUVORK5CYII=";
   const looks=[{id:"forest",name:"Лесной путешественник",model:"default",custom:true,cape:false,thumbnail:skinGallery?.looks['game-noor']?.thumbnail},
    ...(skinGallery?.looks['game-alex']?Object.values(skinGallery.looks):[
     {id:"game",name:"По умолчанию",model:"default",custom:false,cape:false},{id:"game-alex",name:"Алекс",model:"slim",custom:false,cape:false}])];
   let activeLook="forest";
   let rejectJob;
   const installed=[];
   let installProject;
   const activeSearches=new Map();
   window.activityCalls=0;
   window.avatarAssetCalls=0;
   window.catalogOffsets=[];
   window.fixture=()=>{state.profiles=[...profiles];state.selected=profiles[0].id;state.recent=[profiles[0].id];};
   window.fillProfiles=()=>{state.profiles=[...profiles,...Array.from({length:16},(_,i)=>({
    ...profiles[0],id:`rail-${i+1}`,name:`Ярус ${i+1}`,
   }))];};
   window.pywebview={api:{invoke:async(command,args)=>{
    if(command==="activity")window.activityCalls++;
    if(command==="play"){
     window.playArguments=args;
     state.activity={busy:true,operation:"launch-test",progress:.4,status:"Скачиваю файлы игры…"};
     return new Promise(resolve=>{rejectJob=resolve;});
    }
    if(command==="cancel_operation"){
     state.activity={...state.activity,cancelling:true};
     const response=structuredClone(state.activity);
     setTimeout(()=>{state.activity={};rejectJob({ok:false,cancelled:true,error:"Действие отменено."});},80);
     return {ok:true,data:response};
    }
    if(command==="search"&&args.query==="cancel-test"){
     return new Promise(resolve=>activeSearches.set(args.request,resolve));
    }
    if(command==="search"){
     window.catalogOffsets.push(args.offset);
     if(window.failCatalogPage&&args.offset===40){
      window.failCatalogPage=false;
      return {ok:false,error:"Сбой загрузки страницы"};
     }
     if(args.offset&&window.pauseCatalogPage){
      window.pauseCatalogPage=false;
      return new Promise(resolve=>activeSearches.set(args.request,resolve));
     }
    }
    if(command==="cancel_search"){
     activeSearches.get(args.request)?.({ok:false,cancelled:true,error:"Действие отменено."});
     activeSearches.delete(args.request);
     return {ok:true,data:true};
    }
    const data={snapshot:()=>state,activity:()=>structuredClone(state.activity),select:()=>{state.selected=args.identifier;},
     search:()=>({hits:hits.slice(args.offset,args.offset+20),installed:[...installed],total_hits:hits.length}),
     install:()=>{installProject=args.project;return {token:'install-test',title:'Установить мод',label:'Применить установку'};},
     commit:()=>{if(args.token==='install-test')installed.push(installProject);return [...installed];},
     mods:()=>window.showInstalled?Array.from({length:24},(_,i)=>({file:`мод-${i}.jar`,name:i===0?"Мод с очень длинным названием для проверки выравнивания текста и значка":"Мод "+(i+1),version:"1.2.3",enabled:i%2===0})):[],
     versions:()=>({versions:[{id:"26.4-rc-1",type:"snapshot"},{id:"1.21.1",type:"release"},{id:"24w33a",type:"snapshot"},{id:"1.20.1",type:"release"}],
      loaders:{fabric:["1.21.1","24w33a"],forge:["1.20.1"],neoforge:["1.21.1"]}}),
     create:()=>{const p={id:"new",name:args.name,loader:args.loader,edition:args.version+" · Fabric",version:args.version};state.profiles.push(p);state.selected=p.id;return p.id;},
     project:()=>({title:"Sodium",description:"Compatibility and performance.",body:"Project details"}),
     file_places:()=>[{name:"Загрузки",path:"D:/Тест"}],
     file_browse:()=>({path:"D:/Тест",parent:"D:/",entries:[
       {name:"Архив сборки.zip",path:"D:/Тест/Архив сборки.zip",folder:false},
      {name:"Мои сборки",path:"D:/Тест/Мои сборки",folder:true},
      {name:"Путник.png",path:"D:/Тест/Путник.png",folder:false}]}),
     import_build:()=>({token:"archive-fixture",title:"Импортировать сборку",name:"Архив сборки",lines:["Модов: 2"],label:"Импортировать"}),
     settings:()=>{state.nickname=args.nickname;state.memory=args.memory;state.java=args.java;state.reduceMotion=args.reduce_motion;},
     appearance:()=>({looks:looks.map(look=>({thumbnail:avatarImage,...look})),active:activeLook,shared:false}),
     avatar_textures:()=>{
      window.avatarAssetCalls++;window.previewLook=args.look;window.previewModel=args.model;
      const source=skinGallery?.textures?.[args.look]||skinGallery?.textures?.['game-noor'];
      return {skin:source?.skin||avatarImage,cape:looks.find(look=>look.id===args.look)?.cape?avatarImage:null,
       legacy:false,slim:args.model?args.model==='slim':source?.slim||false};
     },
     skin_add:()=>{looks.push({id:"uploaded",name:"Путник",model:"default",custom:true,cape:false,thumbnail:skinGallery?.looks['game-noor']?.thumbnail||avatarImage});return "uploaded";},
     skin_edit:()=>Object.assign(looks.find(look=>look.id===args.look),{name:args.name,model:args.model}),
     skin_cape:()=>{looks.find(look=>look.id===args.look).cape=Boolean(args.path);},
     skin_equip:()=>{activeLook=args.look;return {synced:true};},
     skin_delete:()=>{looks.splice(looks.findIndex(look=>look.id===args.look),1);},
    }[command];
    return data?{ok:true,data:data()}:{ok:true};
   }}};
  },{profiles:fixtures,hits,skinGallery});
  const url="http://127.0.0.1:"+server.address().port+"/";
  await page.goto(url);
  await page.getByRole("heading",{name:"Добро пожаловать"}).waitFor();
  assert.doesNotMatch(await page.locator("body").innerText(),/modrinth/i);
  await page.waitForFunction(()=>[...document.querySelectorAll(".brand-mark")].length===2 &&
    [...document.querySelectorAll(".brand-mark")].every(img=>img.complete&&img.naturalWidth>0));
  await page.waitForTimeout(1200);
  assert.equal(await page.evaluate(()=>window.activityCalls),0);
  await page.screenshot({path:"build/ui-tests/welcome.png"});
  await page.getByRole("button",{name:"Импортировать из архива"}).click();
  await page.getByRole("button",{name:"Архив сборки.zip"}).waitFor();
  assert(await page.locator(".file-picker").evaluate(el=>{
   const rect=sel=>el.querySelector(sel).getBoundingClientRect();
   const path=rect('.picker-path'),places=rect('.picker-places'),filter=rect('.picker-main .search');
   return Math.abs(path.left-places.left)<1&&Math.abs(places.top-filter.top)<1&&places.top-path.bottom>=10;
  }));
  await page.screenshot({path:"build/ui-tests/file-picker-styled.png",animations:"disabled"});
  await page.getByRole("button",{name:"Архив сборки.zip"}).click();
  await page.getByRole("dialog").getByRole("button",{name:"Открыть",exact:true}).click();
  await page.getByRole("heading",{name:"Импортировать сборку"}).waitFor();
  await page.getByRole("button",{name:"Отмена",exact:true}).click();
  await page.keyboard.press("n");
  await page.getByRole("dialog").waitFor();
  const snaps=page.getByRole("checkbox",{name:"Показывать снапшоты"});
  const versions=page.locator("#new-version");
  async function choose(label,entry){
    await page.getByRole("combobox",{name:label}).click();
    await page.getByRole("option",{name:entry,exact:true}).click();
  }
  assert.equal(await snaps.isChecked(),false);
  assert.deepEqual(await versions.locator("option").evaluateAll(opts=>opts.map(o=>o.value)),["1.21.1","1.20.1"]);
  assert(await snaps.evaluate(el=>{
   const style=getComputedStyle(el);
   return style.appearance==='none'&&style.width==='20px'&&style.height==='20px'&&getComputedStyle(el,'::before').opacity==='0';
  }));
  await snaps.press("Space");
  assert(await snaps.isChecked());
  assert(await snaps.evaluate(el=>el.matches(':focus-visible')&&getComputedStyle(el).outlineWidth==='2px'));
  await page.waitForFunction(()=>getComputedStyle(document.getElementById('show-snapshots'),'::before').opacity==='1');
  await page.screenshot({path:"build/ui-tests/checkbox-focus.png",animations:"disabled"});
  assert.equal(await versions.inputValue(),"1.21.1");
  assert.deepEqual(await versions.locator('optgroup[label="Снапшоты"] option').evaluateAll(opts=>opts.map(o=>o.value)),["26.4-rc-1","24w33a"]);
  await choose("Версия Minecraft","26.4-rc-1");
  await page.getByText("Показывать снапшоты",{exact:true}).click();
  assert.equal(await snaps.isChecked(),false);
  assert.equal(await versions.inputValue(),"1.21.1");
  await page.locator("#new-name").fill("Тестовая сборка");
  await choose("Загрузчик","Fabric");
  await snaps.check();
  assert.deepEqual(await versions.locator('optgroup[label="Снапшоты"] option').evaluateAll(opts=>opts.map(o=>o.value)),["24w33a"]);
  await choose("Версия Minecraft","24w33a");
  await choose("Загрузчик","Forge");
  assert.equal(await versions.inputValue(),"1.20.1");
  await page.getByText("Для этого загрузчика нет совместимых снапшотов.").waitFor();
  await choose("Загрузчик","Fabric");
  await page.getByRole("combobox",{name:"Версия Minecraft"}).click();
  await page.getByRole("option",{name:"24w33a",exact:true}).waitFor();
  await page.screenshot({path:"build/ui-tests/styled-versions.png",animations:"disabled"});
  await page.getByRole("option",{name:"24w33a",exact:true}).click();
  await page.screenshot({path:"build/ui-tests/snapshot-picker.png"});
  await page.getByRole("dialog").getByRole("button",{name:"Создать сборку"}).click();
  await page.getByRole("heading",{name:"Тестовая сборка"}).waitFor();
  assert.match(await page.locator(".instance-hero .sub").textContent(),/24w33a/);
  await page.getByRole("button",{name:"Контент",exact:true}).click();
  await page.getByText("В сборке пока нет модов").waitFor();
  await page.evaluate(()=>{window.showInstalled=true;});
  await page.getByRole("button",{name:"Контент",exact:true}).click();
  await page.locator(".installed-result").last().waitFor({state:"attached"});
  const modFolder=page.getByRole("button",{name:"Папка модов"}),exportZip=page.getByRole("button",{name:"Экспорт ZIP"});
  assert(await modFolder.isVisible()&&await exportZip.isDisabled());
  await page.setViewportSize({width:860,height:600});
  await page.locator(".mod-selection").first().click({position:{x:3,y:16}});
  assert(await page.locator(".pick-mod").first().isChecked());
  assert(await exportZip.isEnabled());
  await page.screenshot({path:"build/ui-tests/checkbox-mods.png",animations:"disabled"});
  await page.locator(".pick-mod").first().uncheck();
  assert(await exportZip.isDisabled());
  await page.setViewportSize({width:860,height:600});
  assert(await page.locator(".installed-result").first().evaluate(el=>{
   const cy=sel=>{const box=el.querySelector(sel).getBoundingClientRect();return (box.top+box.bottom)/2;};
   return Math.abs(cy('.pick-mod')-cy('.mod-image'))<1&&Math.abs(cy('.mod-image')-cy('.btn'))<1;
  }));
  assert(await page.locator("#main").evaluate(root=>{
   root.scrollTop=660;
   const toolbar=root.querySelector('.mods-controls').getBoundingClientRect();
   return root.scrollTop>=600&&Math.abs(toolbar.top-root.getBoundingClientRect().top)<1;
  }));
  await page.screenshot({path:"build/ui-tests/installed-sticky.png",animations:"disabled"});
  await page.locator('.pick-mod').nth(7).focus();
  for(let i=0;i<20;i++){
   await page.keyboard.press('Shift+Tab');
   assert(await page.evaluate(()=>{
    const active=document.activeElement;
    return !active.closest('.installed-result')||
     active.getBoundingClientRect().top>=document.querySelector('.mods-controls').getBoundingClientRect().bottom;
   }),'Sticky controls cover the focused mod action');
  }
  await page.setViewportSize({width:1280,height:800});
  await page.locator("#main").evaluate(el=>{el.scrollTop=0;});
  await page.getByRole("button",{name:"Найти в каталоге"}).click();
  await page.getByRole("button",{name:"Sodium"}).waitFor();
  await page.getByRole("button",{name:"Sodium"}).click();
  await page.getByRole("dialog").getByRole("heading",{name:"Sodium"}).waitFor();
  await page.keyboard.press("Escape");
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  await page.locator("#nickname").fill("NewName");
  await page.screenshot({path:"build/ui-tests/settings-aligned.png",animations:"disabled"});
  await page.getByLabel("Уменьшить анимации интерфейса").check();
  assert.equal(await page.locator("html").evaluate(el=>el.classList.contains("reduce-motion")),true);
  await page.getByRole("button",{name:"Сохранить настройки"}).click();
  await page.getByText("Настройки сохранены.").waitFor();
  assert.equal(await page.locator("#nickname").inputValue(),"NewName");
  await page.evaluate(()=>window.fixture());
  await page.getByRole("button",{name:"Сохранить настройки"}).click();
  await page.getByRole("button",{name:"Играть",exact:true}).first().click();
  await page.getByRole("heading",{name:"Мои сборки"}).waitFor();
  const showProfiles=async()=>{
   await page.locator('#profile-button').click();
   await page.locator('#profile-menu:popover-open').waitFor();
  };
  await showProfiles();
  const buildMenu=page.getByRole('group',{name:'Сборки',exact:true});
  const shortcuts=()=>buildMenu.locator('.shortcut').evaluateAll(nodes=>nodes.map(node=>node.dataset.key));
  const originalShortcuts=await shortcuts();
  const firstShortcut=await buildMenu.locator('.shortcut').first().elementHandle();
  assert.equal(originalShortcuts.length,fixtures.length);
  await buildMenu.getByRole('button',{name:'Мастерская Create',exact:true}).click();
  await page.getByRole('heading',{name:'Мастерская Create',exact:true}).waitFor();
  await showProfiles();
  assert.deepEqual(await shortcuts(),originalShortcuts);
  assert.equal(await buildMenu.locator('[aria-current="page"]').getAttribute('data-key'),'create');
  assert(await firstShortcut.evaluate(el=>el.isConnected),'Navigation rebuilt the profile menu');
  await page.getByRole('button',{name:'Назад',exact:true}).click();
  await page.getByRole('heading',{name:'Мои сборки'}).waitFor();
  await showProfiles();
  assert.deepEqual(await shortcuts(),originalShortcuts);
  await page.keyboard.press('Escape');
  await page.locator("#toast").waitFor({state:"hidden"});
  async function checkLayout(width){
   const layout=await page.evaluate(()=>{
    const box=sel=>document.querySelector(sel).getBoundingClientRect();
    const hero=box('.feature'), nav=box('#sections'), page=box('#main');
    return [document.querySelectorAll('#rail,#side').length,nav.bottom<=hero.top,hero.x,hero.width,page.width,
            new Set([...document.querySelectorAll('.instance')].map(card=>card.getBoundingClientRect().top)).size];
   });
   const padding=width===860?16:20;
   assert.deepEqual(layout,[0,true,padding,width-2*padding,width,1]);
  }
  await checkLayout(1280);
  await page.screenshot({path:"build/ui-tests/library.png"});
  await page.setViewportSize({width:860,height:600});
  await checkLayout(860);
  await page.screenshot({path:"build/ui-tests/library-small.png"});
  await page.setViewportSize({width:1280,height:800});
  const firstCard=await page.locator('.instance').first().elementHandle();
  await page.locator("#library-search").fill("create");
  assert.equal(await page.locator(".instance:visible").count(),1);
  await page.locator("#library-search").fill("зеленый");
  assert.equal(await page.locator(".instance:visible").count(),1);
  await page.locator(".instance-title:visible").click({button:"right"});
  const menu=page.getByRole("menu",{name:"Действия со сборкой"});
  await menu.waitFor();
  assert(await menu.evaluate(el=>el.scrollWidth===el.clientWidth));
  await page.keyboard.press("End");
  assert.equal(await page.evaluate(()=>document.activeElement.textContent.trim()),"Удалить сборку");
  await page.keyboard.press("Escape");
  await menu.waitFor({state:"hidden"});
  await page.locator("#library-search").fill("");
  await page.getByRole("button",{name:"Список",exact:true}).click();
  assert.equal(await page.locator(".instance-grid.list").count(),1);
  assert(await firstCard.evaluate(el=>el.isConnected),'Search or view change rebuilt the cards');
  await page.locator(".instance-title").first().click({button:"right"});
  const beforeBusy=await page.locator('#main').boundingBox();
  await menu.getByRole('menuitem',{name:'Играть без сервиса скинов'}).click();
  const stop=page.locator(".chrome [data-cancel-job]");
  await stop.waitFor({state:"visible"});
  assert.deepEqual(await page.locator("#main").boundingBox(),beforeBusy);
  assert.equal(await page.evaluate(()=>window.playArguments.skin_service),false);
  await page.screenshot({path:"build/ui-tests/cancel-action.png"});
  await stop.click();
  await page.getByText("Действие отменено.").waitFor();
  await stop.waitFor({state:"hidden"});
  await page.getByRole("button",{name:"Каталог",exact:true}).click();
  await page.getByRole("button",{name:"Sodium"}).waitFor();
  await page.locator("#catalog-search").fill("cancel-test");
  await page.getByRole("button",{name:"Отменить поиск"}).click();
  await page.getByRole("heading",{name:"Поиск отменён"}).waitFor();
  await page.locator("#catalog-search").fill("");
  await page.getByRole("button",{name:"Sodium"}).waitFor();
  await page.locator("#toast").waitFor({state:"hidden"});
  assert.doesNotMatch(await page.locator("body").innerText(),/modrinth/i);
  const firstIcon=page.locator('[data-project="sodium"] .mod-image');
  const iconBefore=await firstIcon.boundingBox();
  assert.equal(await firstIcon.locator(".mod-initial").isVisible(),true);
  releaseIcon();
  await firstIcon.locator("img").waitFor();
  assert.deepEqual(await firstIcon.boundingBox(),iconBefore);
  await page.getByRole("button",{name:"Sodium"}).click();
  const projectDialog=page.getByRole("dialog");
  await projectDialog.getByText("Карточка мода").waitFor();
  assert.doesNotMatch(await projectDialog.innerText(),/modrinth/i);
  await page.keyboard.press("Escape");
  await page.screenshot({path:"build/ui-tests/catalog.png"});
  async function checkPinnedCatalog(){
    const result=await page.evaluate(()=>{
      const filters=document.querySelector(".filters");
      const frame=filters.getBoundingClientRect();
      const icon=filters.querySelector(".instance-icon");
      const glyph=icon.querySelector("svg");
      const shape=icon.getBoundingClientRect(),symbol=glyph.getBoundingClientRect();
      const list=document.getElementById("catalog-results"),main=document.getElementById("main");
      list.scrollTop=650;
      const card=list.querySelectorAll('.catalog-result')[5];
      const rect=sel=>card.querySelector(sel).getBoundingClientRect();
      const image=rect('.mod-image'),action=rect('.btn');
      return {scroll:list.scrollTop,main:main.scrollTop,width:frame.width,
       before:frame.top,after:filters.getBoundingClientRect().top,
       dx:Math.abs((shape.left+shape.right-symbol.left-symbol.right)/2),
       dy:Math.abs((shape.top+shape.bottom-symbol.top-symbol.bottom)/2),
       right:Math.abs(document.querySelector('.catalog-content .toolbar .btn').getBoundingClientRect().right-card.getBoundingClientRect().right),
       center:Math.abs((image.top+image.bottom-action.top-action.bottom)/2)};
    });
    assert(result.scroll>300 && result.main===0);
    assert.equal(result.before,result.after);
    assert(result.width>=226 && result.dx<1 && result.dy<1);
    assert(result.right<1 && result.center<1,JSON.stringify(result));
  }
  await checkPinnedCatalog();
  await page.setViewportSize({width:860,height:600});
  await checkPinnedCatalog();
  const list=page.locator("#catalog-results");
  await page.evaluate(()=>{
   window.originalCard=document.querySelector('[data-project="sodium"]');
   window.originalIcon=window.originalCard.querySelector('img');
  });
  assert.equal(await page.getByRole("button",{name:"Показать ещё"}).count(),0);
  const scrollNearEnd=()=>list.evaluate(el=>{
   el.scrollTop=el.scrollHeight-el.clientHeight-70;
   return el.scrollTop;
  });
  await page.evaluate(()=>{window.catalogOffsets.length=0;});
  await page.locator("#catalog-search").fill("cancel-test");
  await scrollNearEnd();
  await page.getByRole("button",{name:"Отменить поиск"}).click();
  await page.getByRole("heading",{name:"Поиск отменён"}).waitFor();
  assert.deepEqual(await page.evaluate(()=>window.catalogOffsets),[]);
  await page.locator("#catalog-search").fill("");
  await page.getByText("Показано 20 из 60").waitFor();
  await page.evaluate(()=>{window.catalogOffsets.length=0;window.pauseCatalogPage=true;});
  await scrollNearEnd();
  const cancelPage=page.getByRole("button",{name:"Отменить загрузку"});
  await cancelPage.click();
  const continuePage=page.getByRole("button",{name:"Продолжить загрузку"});
  await continuePage.waitFor();
  assert.deepEqual(await page.evaluate(()=>window.catalogOffsets),[20]);
  await list.evaluate(el=>{el.scrollTop=0;});
  // A fresh search re-arms auto-loading after the explicit cancellation.
  await page.getByRole("button",{name:"Найти",exact:true}).click();
  await page.getByText("Показано 20 из 60").waitFor();
  await page.evaluate(()=>{
   window.originalCard=document.querySelector('[data-project="sodium"]');
   window.originalIcon=window.originalCard.querySelector('img');
   window.catalogOffsets.length=0;
  });
  const previousScroll=await scrollNearEnd();
  await page.getByText("Показано 40 из 60").waitFor();
  assert.deepEqual(await page.evaluate(()=>window.catalogOffsets),[20]);
  const afterPage=await list.evaluate(el=>({
   same:window.originalCard===el.querySelector('[data-project="sodium"]')&&window.originalIcon===el.querySelector('[data-project="sodium"] img'),
   scroll:el.scrollTop,
   heights:[...new Set([...el.querySelectorAll('.catalog-result')].map(card=>card.offsetHeight))],
  }));
  assert(afterPage.same && afterPage.scroll===previousScroll);
  assert.deepEqual(afterPage.heights,[132]);
  const stable=await list.evaluate(async el=>{
   const card=el.querySelector('[data-project="fixture33"]');
   el.scrollTop=0;
   const height=el.scrollHeight;
   el.scrollTop=card.offsetTop-el.firstElementChild.offsetTop;
   const top=el.scrollTop;
   await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
   return el.scrollTop===top&&el.scrollHeight===height&&card.offsetHeight===132;
  });
  assert(stable);
  await checkPinnedCatalog();
  const installTarget=list.locator('[data-project="fixture2"]');
  await installTarget.getByRole('button',{name:'Установить',exact:true}).click();
  const beforeInstall=await list.evaluate(el=>el.scrollTop);
  await page.getByRole('button',{name:'Применить установку',exact:true}).click();
  await installTarget.getByRole('button',{name:'Установлен',exact:true}).waitFor();
  assert.equal(await list.evaluate(el=>el.scrollTop),beforeInstall);
  assert.deepEqual(await page.evaluate(()=>window.catalogOffsets),[20]);
  await page.screenshot({path:"build/ui-tests/catalog-pinned.png"});
  await page.evaluate(()=>{window.failCatalogPage=true;});
  await scrollNearEnd();
  await page.getByText("Сбой загрузки страницы").waitFor();
  await page.getByRole("button",{name:"Повторить",exact:true}).click();
  await page.getByText("Показано 60 из 60").waitFor();
  await scrollNearEnd();
  assert.deepEqual(await page.evaluate(()=>window.catalogOffsets),[20,40,40]);
  await page.setViewportSize({width:1280,height:800});
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  await page.getByLabel("Уменьшить анимации интерфейса").uncheck();
  await page.getByRole("button",{name:"Сохранить настройки"}).click();
  await page.getByText('Настройки сохранены.').waitFor();
  await page.getByRole("button",{name:"Персонаж",exact:true}).click();
  const avatar=page.locator("#avatar[data-ready=true]");
  await avatar.waitFor();
  await page.getByRole("heading",{name:"Мои скины"}).waitFor();
  await page.waitForFunction(()=>document.querySelector('#avatar')?.dataset.visible==='true');
  const checkSkinLayout=async()=>{
   const overflow=await page.locator('#main, .skin-shelves').evaluateAll(nodes=>
    nodes.map(el=>el.scrollHeight-el.clientHeight));
   assert.deepEqual(overflow,[0,0],"The character page and standard skins should fit the window");
  };
  await checkSkinLayout();
  const frames=await avatar.evaluate(el=>{
   const leg=el.querySelector('.voxel-leg-left');
   return {name:getComputedStyle(leg).animationName,state:getComputedStyle(leg).animationPlayState,
    flags:{...el.dataset},motion:matchMedia('(prefers-reduced-motion: reduce)').matches,reduced:document.documentElement.classList.contains('reduce-motion'),faces:el.querySelectorAll('.voxel-face').length};
  });
  assert(frames.faces>=72&&frames.name==='avatar-stride'&&frames.state==='running',JSON.stringify(frames));
  const firstFrame=await avatar.screenshot();
  await page.waitForTimeout(295);
  assert(!(await avatar.screenshot()).equals(firstFrame),'Walking should change the painted frame');
  const initialCalls=await page.evaluate(()=>window.avatarAssetCalls);
  const angle=()=>avatar.locator('.voxel-camera').evaluate(el=>el.style.transform);
  const originalAngle=await angle(), bounds=await avatar.boundingBox();
  await page.mouse.move(bounds.x+bounds.width/2,bounds.y+bounds.height/2);
  await page.mouse.down();
  await page.mouse.move(bounds.x+bounds.width/2+74,bounds.y+bounds.height/2-24,{steps:10});
  await page.mouse.up();
  assert.notEqual(await angle(),originalAngle);
  const draggedAngle=await angle();
  const cameraDuration=()=>avatar.locator('.voxel-camera').evaluate(el=>parseFloat(getComputedStyle(el).transitionDuration));
  assert.equal(await cameraDuration(),0,'Dragging must track the pointer directly');
  await avatar.press('ArrowRight');
  await page.waitForFunction(previous=>document.querySelector('#avatar .voxel-camera').style.transform!==previous,draggedAngle);
  assert(await cameraDuration()>0,'Keyboard rotation should be interpolated');
  const zoom=await avatar.locator('.voxel-zoom').evaluate(el=>el.style.transform);
  await avatar.hover();
  await page.mouse.wheel(0,-95);
  await page.waitForFunction(previous=>document.querySelector('#avatar .voxel-zoom').style.transform!==previous,zoom);
  assert.equal(await page.evaluate(()=>window.avatarAssetCalls),initialCalls);
  await page.getByRole('button',{name:'Пауза',exact:true}).click();
  assert.equal(await avatar.locator('.voxel-leg-left').evaluate(el=>getComputedStyle(el).animationName),'none');
  await page.getByRole('button',{name:'Сбросить вид'}).click();
  await page.waitForFunction(expected=>document.querySelector('#avatar .voxel-camera').style.transform===expected,originalAngle);
  await page.getByRole('button',{name:'Ходьба',exact:true}).click();
  await page.screenshot({path:"build/ui-tests/skin-walk.png"});
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.getByRole('button',{name:'Ходьба',exact:true}).waitFor();
  assert(await page.getByRole('button',{name:'Ходьба',exact:true}).isDisabled());
  assert.equal(await cameraDuration(),0);
  await page.emulateMedia({reducedMotion:'no-preference'});
  const alex=page.locator('[data-do="skinPreview"][data-key="game-alex"]');
  await alex.press("Space");
  await page.waitForFunction(()=>window.previewLook==="game-alex");
  assert.equal(await alex.getAttribute("aria-pressed"),"true");
  assert.equal(await page.locator(".current-look").getAttribute("data-key"),"forest");
  await page.getByRole("button",{name:"Добавить скин",exact:true}).click();
  await page.getByRole("button",{name:"Путник.png"}).click();
  await page.getByRole("dialog").getByRole("button",{name:"Открыть",exact:true}).click();
  await page.getByRole("heading",{name:"Путник",exact:true}).waitFor();
  await page.getByRole("button",{name:"Редактировать",exact:true}).click();
  await page.locator("#skin-name").fill("Зимний путник");
  await choose("Модель рук","Тонкие руки");
  await page.waitForFunction(()=>window.previewModel==="slim");
  await page.waitForFunction(()=>document.querySelector('#skin-edit-preview .voxel-arm-right .voxel-face')?.style.width==='24px');
  await page.screenshot({path:"build/ui-tests/skin-edit.png",animations:"disabled"});
  await page.getByRole("button",{name:"Сохранить",exact:true}).click();
  await page.getByRole("heading",{name:"Зимний путник",exact:true}).waitFor();
  await page.getByRole("button",{name:"Добавить плащ",exact:true}).click();
  await page.getByRole("button",{name:"Путник.png"}).click();
  await page.getByRole("dialog").getByRole("button",{name:"Открыть",exact:true}).click();
  await page.getByText("Тонкие руки · С плащом",{exact:true}).waitFor();
  await page.getByRole("button",{name:"Применить",exact:true}).click();
  await page.getByText("Образ применён.",{exact:true}).waitFor();
  assert.equal(await page.locator(".current-look").getAttribute("data-key"),"uploaded");
  await page.locator('[data-do="skinPreview"][data-key="forest"]').click();
  await page.getByRole("button",{name:"Удалить",exact:true}).click();
  await page.getByRole("dialog").getByRole("button",{name:"Удалить",exact:true}).click();
  await page.locator('[data-do="skinPreview"][data-key="forest"]').waitFor({state:"detached"});
  assert.equal(await page.locator(".current-look").getAttribute("data-key"),"uploaded");
  await page.setViewportSize({width:860,height:600});
  await checkSkinLayout();
  assert(await page.locator(".skin-layout").evaluate(el=>el.scrollWidth===el.clientWidth));
  assert((await page.getByRole("button",{name:"Применить",exact:true}).boundingBox()).y+40<600);
  await page.screenshot({path:"build/ui-tests/skin-selector-compact.png",animations:"disabled"});
  assert(await page.locator(".skin-shelves").evaluate(list=>{
   const preview=document.querySelector('#avatar'), top=preview.getBoundingClientRect().top;
   const grid=list.querySelector('.skin-grid');
   const tile=grid.querySelector('[data-do=skinPreview]');
   grid.append(...Array.from({length:32},()=>tile.cloneNode(true)));
   const last=list.querySelector('.skin-shelf:last-child .skin-tile:last-child');
   last.scrollIntoView({block:'nearest',behavior:'instant'});
   return list.scrollTop>0 && last.getBoundingClientRect().bottom<=list.getBoundingClientRect().bottom+1
    && preview.getBoundingClientRect().top===top && document.querySelector('#main').scrollTop===0;
  }),"A long collection should scroll independently of the character preview");
  await page.getByRole("button",{name:"Играть",exact:true}).first().click();
  await page.getByRole("heading",{name:"Мои сборки"}).waitFor();
  assert(await page.evaluate(()=>document.querySelector('.main').scrollWidth<=document.querySelector('.main').clientWidth));
  assert(await page.locator(".library-tools").evaluate(el=>{
   const boxes=[...el.children].filter(child=>child.getClientRects().length).map(child=>child.getBoundingClientRect());
   return boxes.length===3&&boxes.every(box=>Math.abs(box.top-boxes[0].top)<1&&box.height===39);
  }));
  const long=page.locator('.instance-title').filter({hasText:'невероятно длинным'});
  await long.click({button:"right"});
  await menu.waitFor();
  await page.screenshot({path:"build/ui-tests/context-menu.png",animations:"disabled"});
  await menu.getByRole("menuitem",{name:"Удалить сборку"}).click();
  await page.getByRole("dialog").waitFor();
  assert(await page.locator(".modal-body").evaluate(el=>el.scrollWidth<=el.clientWidth));
  await page.getByRole("dialog").getByRole("button",{name:"Отмена"}).click();
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  await page.evaluate(()=>window.fillProfiles());
  await page.getByRole('button',{name:'Сохранить настройки',exact:true}).click();
  await page.waitForFunction(()=>document.querySelectorAll('.profile-builds .shortcut').length===20);
  await showProfiles();
  const longOrder=await shortcuts();
  const scrollBefore=await buildMenu.evaluate(el=>{el.scrollTop=el.scrollHeight;return el.scrollTop;});
  assert(scrollBefore>300);
  await buildMenu.getByRole('button',{name:'Ярус 16',exact:true}).click();
  await page.getByRole('heading',{name:'Ярус 16',exact:true}).waitFor();
  await showProfiles();
  assert.deepEqual(await shortcuts(),longOrder);
  assert.equal(await buildMenu.evaluate(el=>el.scrollTop),scrollBefore);
  assert.equal(await buildMenu.locator('[aria-current="page"]').getAttribute('data-key'),'rail-16');
  await page.keyboard.press('Escape');
  const settingsButton=page.locator('#utilities [data-do=settings]');
  const settingsBounds=await settingsButton.boundingBox();
  assert(settingsBounds.y+settingsBounds.height<=600);
  await settingsButton.click();
  await page.evaluate(()=>window.fixture());
  await page.getByLabel("Уменьшить анимации интерфейса").uncheck();
  await page.getByRole("button",{name:"Сохранить настройки"}).click();
  await page.getByRole("button",{name:"Играть",exact:true}).first().click();
  await page.getByRole("button",{name:"Создать сборку",exact:true}).last().click();
  await page.locator("#new-name").waitFor();
  await page.waitForTimeout(230);
  await page.screenshot({path:"build/ui-tests/polished-dialog.png"});
  await page.emulateMedia({forcedColors:"active"});
  assert.equal(await snaps.evaluate(el=>getComputedStyle(el).appearance),"auto");
  await snaps.press("Space");
  assert(await snaps.isChecked());
  assert.deepEqual(errors,[]);
  console.log("Chromium UI OK: living 3D preview, drag, keyboard, zoom, pause, no bridge calls during motion and previous UI checks.");
 }finally{await browser.close();server.close();}
})().catch(err=>{server.close();console.error(err);process.exitCode=1;});
