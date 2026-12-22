const {chromium,launchOptions,uiServer}=require('./browser.cjs');
const {spawn}=require('node:child_process');
const readline=require('node:readline');
const assert=require('node:assert/strict');
const server=uiServer();
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({...launchOptions,ignoreDefaultArgs:['--hide-scrollbars']});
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
  const chooseTheme=async theme=>{
   await click('input[name=launcher-theme][value="'+theme+'"]');
   await page.waitForFunction(value=>(document.documentElement.dataset.theme||'default')===value,theme);
  };
  const checkInventoryCheckbox=async()=>{
   assert(await page.locator('.theme-choices input:checked').evaluate(el=>
    getComputedStyle(el).appearance==='none'&&getComputedStyle(el,'::before').clipPath!=='none'&&
    getComputedStyle(el.closest('label')).boxShadow.includes('inset')));
   const input=page.locator('#reduced-motion');
   const initial=await input.isChecked();
   const frame=()=>input.evaluate(el=>{
    const style=getComputedStyle(el);
    return [style.backgroundColor,style.border,style.boxShadow];
   });
   await input.uncheck();
   await input.hover();
   const empty=await frame();
   assert.match(empty[2],/inset/);
   await input.check();
   assert.deepEqual(await frame(),empty);
   assert(await input.evaluate(el=>{
    const mark=getComputedStyle(el,'::before');
    return mark.clipPath!=='none' && mark.opacity==='1';
   }));
   await input.setChecked(initial);
  };
  const checkInventoryPicker=async()=>{
   await click('[data-do=exportPreferences]');
   await page.locator('.picker-row').first().waitFor();
   for(const selector of ['.picker-place[aria-pressed=false]','.picker-row']){
    const item=page.locator(selector).first();
    await item.hover();
    assert.match(await item.evaluate(el=>getComputedStyle(el).boxShadow),/inset/,selector+' hover');
    assert.match(await item.locator('svg').first().evaluate(el=>getComputedStyle(el).backgroundImage),/theme-files\.svg/);
   }
   assert.equal(await page.locator('#file-filter').evaluate(el=>getComputedStyle(el).boxShadow),'none');
   assert(await page.locator('#dialog .modal-body').evaluate(el=>el.scrollHeight<=el.clientHeight));
   assert(await page.locator('#file-list').evaluate(el=>{
    el.scrollTop=100;
    return el.scrollTop>0&&getComputedStyle(el,'::-webkit-scrollbar-thumb').boxShadow.includes('inset');
   }));
   await page.keyboard.press('Escape');
   await page.locator('#dialog').waitFor({state:'hidden'});
  };
  const checkProfileTools=async()=>{
   await click('#profile-button');
   const menu=page.locator('#profile-menu:popover-open');
   const style=el=>{
    const s=getComputedStyle(el);
    return [s.backgroundColor,s.backgroundImage,s.borderTop,s.boxShadow,s.color];
   };
   const bevel=await menu.locator('[data-do=back]').evaluate(style);
   assert.match(bevel[3],/inset/);
   for(const action of ['settings','statistics','create']){
    const item=menu.locator('[data-do='+action+']');
    await item.hover();
    assert.deepEqual(await item.evaluate(style),bevel,action+' hover');
   }
   await page.mouse.move(1,1);
   await menu.locator('[data-do=settings]').focus();
   await page.keyboard.press('Tab');
   const focused=menu.locator('[data-do=statistics]:focus-visible');
   assert.deepEqual(await focused.evaluate(style),bevel,'keyboard focus');
   await page.keyboard.press('Escape');
  };
  const checkInventoryToast=async()=>{
   const toast=page.locator('#toast');
   await page.evaluate(()=>{
    const api=window.pywebview.api,invoke=api.invoke;
    api.invoke=(name,args)=>{
     if(name!=='versions')return invoke(name,args);
     api.invoke=invoke;
     return {ok:false,cancelled:true,error:'Действие отменено.'};
    };
   });
   await click('[data-do=versions]');
   await page.locator('#toast:not(.error)').waitFor();
   assert.equal(await toast.textContent(),'Действие отменено.');
   assert(await toast.evaluate(el=>{
    const style=getComputedStyle(el);
    return style.fontFamily.startsWith('"Minecraft Rus"')&&style.borderRadius==='0px'&&
     style.boxShadow.includes('inset')&&el.scrollWidth<=el.clientWidth;
   }));
  };
  const checkInventoryPanel=async selector=>{
   const panel=page.locator(selector).first();
   await panel.waitFor();
   const {light,dark}=await panel.evaluate(el=>{
    const style=getComputedStyle(el);
    const channels=value=>value.match(/\d+/g).slice(0,3).map(Number);
    return {light:channels(style.backgroundColor).every(c=>c>=150),dark:channels(style.color).every(c=>c<100)};
   });
   assert(light&&dark,'Expected dark text on a light Inventory panel: '+selector);
  };
  const checkLibraryActions=async()=>{
   const gear=page.locator('#utilities [data-do=settings] svg');
   await gear.hover();
   assert(await gear.evaluate(el=>{
    const style=getComputedStyle(el);
    return style.backgroundImage.includes('theme-items.svg')&&style.width==='20px'&&style.rotate==='none';
   }));
   const loader=await page.evaluate(async()=>{
    const {loading}=await import('./ui.js');
    const root=document.documentElement;
    const probe=document.createElement('div');
    probe.innerHTML=loading();
    document.body.append(probe);
    try{
     const style=getComputedStyle(probe.querySelector('.spinner'));
     const reduced=style.animationName;
     root.classList.remove('reduce-motion');
     return [style.backgroundImage.includes('theme-furnace.svg'),style.backgroundPositionX,reduced,style.animationName];
    }finally{
     root.classList.add('reduce-motion');
     probe.remove();
    }
   });
   assert.deepEqual(loader,[true,await page.locator('html').getAttribute('data-theme')==='inventory'?'0%':'100%','none','furnace']);
   const footer=page.locator('#library-footer');
   await page.mouse.move(1,1);
   const frame=el=>{
    const style=getComputedStyle(el);
    return [style.backgroundColor,style.backgroundImage,style.boxShadow];
   };
   assert.match((await footer.evaluate(frame))[2],/inset/);
   for(const action of ['statistics','backups','trash']){
    const button=footer.locator('[data-do='+action+']');
    const normal=await button.evaluate(frame);
    assert.match(normal[2],/inset/);
    assert.match(await button.evaluate(el=>getComputedStyle(el,'::before').backgroundImage),/theme-items\.svg/);
    await button.hover();
    const hover=await button.evaluate(frame);
    assert.notDeepEqual(hover,normal);
    assert.match(hover[2],/inset/);
   }
   await click('.instance [data-do=buildMenu]');
   const symbols=await page.locator('#context-menu .menu-item svg').evaluateAll(nodes=>nodes.map(el=>{
    const style=getComputedStyle(el);
    return [el.parentElement.dataset.do,style.backgroundImage.match(/theme-(\w+)\.svg/)?.[1],style.width,style.stroke];
   }));
   const sheets={play:'tabs',playWithoutSkins:'tabs',open:'items',coverEdit:'tools',folder:'files',
    copy:'tools',exportBuild:'tools',delete:'items'};
   assert(symbols.length>=7);
   for(const [action,sheet,width,stroke] of symbols){
    assert.deepEqual([sheet,width,stroke],[sheets[action],'20px','none'],action);
   }
   const copy=page.locator('#context-menu [data-do=copy]');
   await copy.hover();
   const motion=()=>copy.locator('svg').evaluate(el=>getComputedStyle(el).animationName);
   assert.equal(await motion(),'none');
   await page.locator('html').evaluate(el=>el.classList.remove('reduce-motion'));
   assert.equal(await motion(),'item-frames');
   await page.locator('html').evaluate(el=>el.classList.add('reduce-motion'));
   const remove=page.locator('#context-menu [data-do=delete]');
   await remove.hover();
   const highlighted=await remove.evaluate(frame);
   assert.match(highlighted[2],/inset/);
   await page.mouse.move(1,1);
   await page.keyboard.press('End');
   assert(await remove.evaluate(el=>el.matches(':focus-visible')));
   assert.deepEqual(await remove.evaluate(frame),highlighted);
   await page.keyboard.press('Escape');
  };
  const checkSkinPreview=async()=>{
   await click('#sections [data-do=skins]');
   const avatar=page.locator('#avatar[data-ready=true]');
   await avatar.waitFor();
   assert.deepEqual(await page.locator('#main, .skin-shelves').evaluateAll(nodes=>
    nodes.map(el=>el.scrollHeight-el.clientHeight)),[0,0],"Unexpected character page scroll");
   assert(await page.locator('.skin-scene').evaluate(scene=>{
    const buttons=[...scene.querySelectorAll('.avatar-tools button')];
    return scene.scrollWidth<=scene.clientWidth&&buttons.length===2&&buttons.every(button=>
     getComputedStyle(button).boxShadow.includes('inset')&&
     getComputedStyle(button,'::before').maskImage.includes('theme-avatar.svg'));
   }));
   const pose=()=>avatar.locator('.voxel-camera').evaluate(el=>el.style.transform);
   const initial=await pose();
   await avatar.press('ArrowLeft');
   await page.waitForFunction(old=>document.querySelector('#avatar .voxel-camera').style.transform!==old,initial);
   await click('[data-do=resetAvatar]');
   await page.waitForFunction(old=>document.querySelector('#avatar .voxel-camera').style.transform===old,initial);
  };
  const checkTabJoin=async()=>{
   const tab=page.locator('#sections button[aria-current]');
   const {x,y,width,height}=await tab.boundingBox();
   const top=(await page.locator('.page').boundingBox()).y;
   // A narrow strip across the join should be one continuous colour.
   const strip=await page.screenshot({clip:{x:Math.floor(x+width/2),y:y+height-2,width:1,height:top-y-height+4}});
   const colours=await page.evaluate(async data=>{
    const img=new Image();
    img.src='data:image/png;base64,'+data;
    await img.decode();
    const ctx=document.createElement('canvas').getContext('2d');
    ctx.drawImage(img,0,0);
    return new Set(new Uint32Array(ctx.getImageData(0,0,1,img.height).data.buffer)).size;
   },strip.toString('base64'));
   assert.equal(colours,1,'Line between the active tab and page');
  };
  await click('#utilities [data-do=settings]');
  assert.equal(await page.locator('[name=launcher-theme]:checked').inputValue(),'default');
  assert.equal(await page.locator('html').getAttribute('data-theme'),null);
  const nickname=await page.locator('#nickname').inputValue();
  await page.locator('#nickname').fill('Unsaved');
  await chooseTheme('inventory');
  await checkInventoryCheckbox();
  await checkInventoryPicker();
  await checkInventoryToast();
  assert.equal(await page.locator('#nickname').inputValue(),'Unsaved');
  await page.reload();
  await page.locator('html[data-theme=inventory] .slot-item').first().waitFor();
  // The highlights are directional, but the silhouettes must stay balanced.
  await page.evaluate(async()=>{
   const sprite=new Image();
   sprite.src='theme-tabs.svg';
   await sprite.decode();
   const ctx=document.createElement('canvas').getContext('2d');
   ctx.canvas.height=sprite.height;
   ctx.drawImage(sprite,0,0);
   const checkFrames=(name,x,y,size,stride,fixedRow,steps=12)=>{
    const read=i=>new Uint32Array(ctx.getImageData(x,y+i*stride,size,size).data.buffer);
    const start=read(0);
    let changed=false;
    for(let i=1;i<=steps;i++){
     const frame=read(i);
     if(!frame.some(pixel=>pixel>>>24))throw Error(name+' has an empty frame '+i);
     for(let j=0;j<frame.length;j++){
      if(frame[j]===start[j])continue;
      changed=true;
      if(i===steps)throw Error(name+' does not return to rest');
      if(fixedRow!==undefined?j>=fixedRow*size:(frame[j]>>>24)!==(start[j]>>>24))
       throw Error(name+' moved its outline or base on frame '+i);
     }
    }
    if(!changed)throw Error('Missing animation for '+name);
   };
   for(const [size,top] of [[14,0],[10,14]]){
    for(const [column,icon] of ['sword','compass','shirt'].entries()){
     checkFrames(icon,column*size,top,size,24);
     const pixels=ctx.getImageData(column*size,top,size,size).data;
     const alpha=(x,y)=>pixels[(y*size+x)*4+3];
     if(!alpha(size/2,size/2-1))throw Error('Missing '+icon);
     for(let y=0;y<size;y++)for(let x=0;x<size;x++){
      const u=size-1-x,v=size-1-y;
      const mirror=icon==='sword'?alpha(v,u):alpha(u,y);
      if(alpha(x,y)!==mirror || (icon==='compass'&&alpha(x,y)!==alpha(x,v)))
       throw Error(`Asymmetric ${size}px ${icon} at ${x},${y}`);
     }
    }
   }
   sprite.src='theme-play.svg';
   await sprite.decode();
   ctx.clearRect(0,0,ctx.canvas.width,ctx.canvas.height);
   ctx.drawImage(sprite,0,0);
   checkFrames('card play',0,0,16,16);
   sprite.src='theme-items.svg';
   await sprite.decode();
   ctx.clearRect(0,0,ctx.canvas.width,ctx.canvas.height);
   ctx.drawImage(sprite,0,0);
   checkFrames('chest',0,0,13,13,8);
   checkFrames('trash',6*13,0,13,13,5);
   checkFrames('gear',26,0,13,13,13);
   for(let i=0;i<=12;i++){
    const axle=ctx.getImageData(32,i*13+6,1,1).data;
    if(axle[3]!==255||axle[0]>50)throw Error('Settings axle shifted on frame '+i);
   }
   sprite.src='theme-tools.svg';
   await sprite.decode();
   ctx.clearRect(0,0,ctx.canvas.width,ctx.canvas.height);
   ctx.drawImage(sprite,0,0);
   for(const [i,name] of ['check','download','upload','refresh','search','plus','copy','warning','palette','sliders'].entries()){
    checkFrames(name,i*16,0,16,16,['search','warning','palette'].includes(name)?undefined:16);
   }
   sprite.src='theme-controls.svg';
   await sprite.decode();
   ctx.clearRect(0,0,ctx.canvas.width,ctx.canvas.height);
   ctx.drawImage(sprite,0,0);
   for(const [i,name] of ['grid','list','more','down','up','left','right','close','minimize','maximize'].entries()){
    checkFrames(name,i*16,0,16,16,16);
   }
   sprite.src='theme-furnace.svg';
   await sprite.decode();
   ctx.clearRect(0,0,ctx.canvas.width,ctx.canvas.height);
   ctx.drawImage(sprite,0,0);
   for(const offset of [0,16]){
    checkFrames('furnace',offset,0,16,16,undefined,8);
    const stone=ctx.getImageData(offset,0,16,8).data;
    for(let i=1;i<=8;i++){
     const frame=ctx.getImageData(offset,i*16,16,8).data;
     if(frame.some((v,j)=>v!==stone[j]))throw Error('Furnace casing moved');
    }
   }
  });
  const checkInventoryFonts=async()=>{
   const misses=await page.evaluate(async()=>{
    await document.fonts.ready;
    return [...document.querySelectorAll('body *')].filter(el=>{
     if(!el.getClientRects().length)return false;
     const usesPixel=pseudo=>getComputedStyle(el,pseudo).fontFamily.startsWith('"Minecraft Rus"');
     if(el.matches('input[placeholder],textarea[placeholder]')&&!usesPixel('::placeholder'))return true;
     const hasText=el.matches('select,input,textarea')||[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());
     return hasText&&!usesPixel();
    }).map(el=>el.id||el.className||el.tagName);
   });
   assert.deepEqual(misses,[],'Unexpected system fonts: '+misses.join(', '));
  };
  await checkInventoryFonts();
  const checkItemMotion=async()=>{
   const root=page.locator('html');
   assert(await root.evaluate(el=>el.classList.contains('reduce-motion')));
   const play=page.locator('.instance .subtle-play svg').first();
   await play.hover();
   assert.match(await play.evaluate(el=>getComputedStyle(el).backgroundImage),/theme-play\.svg/);
   assert.equal(await play.evaluate(el=>getComputedStyle(el).animationName),'none');
   await root.evaluate(el=>el.classList.remove('reduce-motion'));
   assert.equal(await play.evaluate(el=>getComputedStyle(el).animationName),'item-frames');
   await root.evaluate(el=>el.classList.add('reduce-motion'));
   for(const action of ['home','discover','skins','statistics','backups','trash']){
    const nav=['home','discover','skins'].includes(action);
    const button=page.locator((nav?'#sections':'#library-footer')+' [data-do='+action+']');
    const motion=()=>button.evaluate(el=>getComputedStyle(el,'::before').animationName);
    await button.hover();
    assert.equal(await motion(),'none');
    const checkFrames=el=>{
     const style=getComputedStyle(el,'::before');
     const animation=el.getAnimations({subtree:true}).find(a=>a.animationName==='item-frames');
     animation.pause();
     const samples=[0,.25,.58,1].map(t=>{
      animation.currentTime=t*animation.effect.getTiming().duration;
      return [style.backgroundPositionY,style.transform,style.translate,style.backgroundPositionX];
     });
     return samples;
    };
    await root.evaluate(el=>el.classList.remove('reduce-motion'));
    assert.equal(await motion(),'item-frames');
    const frames=await button.evaluate(checkFrames);
    assert.equal(new Set(frames.map(f=>f[0])).size,3);
    assert.deepEqual(frames[0],frames.at(-1));
    for(const [,transform,translate,x] of frames){
     assert.equal(transform,'none');
     assert.equal(translate,'none');
     assert.equal(x,frames[0][3]);
    }
    await page.emulateMedia({reducedMotion:'reduce'});
    assert.equal(await motion(),'none');
    await root.evaluate(el=>el.classList.add('reduce-motion'));
    await page.emulateMedia({reducedMotion:'no-preference'});
    if(nav)assert(await button.evaluate(el=>{
     const style=getComputedStyle(el,'::before');
     const size=innerWidth<=1110||innerHeight<=740?'20px':'28px';
     return style.backgroundImage.includes('theme-tabs.svg')&&style.imageRendering==='pixelated'&&
      style.width===size&&style.height===size;
    }));
   }
  };
  await checkItemMotion();
  for(const [family,sample] of [['Minecraft Rus','Профиль Ёжика'],['Minecraft',' '],['Monocraft','→']]){
   assert(await page.evaluate(async ([family,sample])=>{
    const fonts=await document.fonts.load('18px "'+family+'"',sample);
    return fonts.length>0&&getComputedStyle(document.querySelector('#sections button')).fontFamily.includes(family);
   },[family,sample]));
  }
  await checkProfileTools();
  await checkTabJoin();
  await checkLibraryActions();
  await click('.instance [data-do=buildMenu]');
  await checkInventoryPanel('#context-menu');
  assert.match(await page.locator('#context-menu .instance-icon').evaluate(el=>
   getComputedStyle(el,'::before').backgroundImage),/theme-loaders\.svg/);
  await click('#context-menu [data-do=coverEdit]');
  await checkInventoryPanel('#dialog .modal-body');
  await checkInventoryFonts();
  await checkInventoryPanel('.art-controls');
  await page.keyboard.press('Escape');
  await checkSkinPreview();
  await click('#utilities [data-do=settings]');
  assert.equal(await page.locator('#nickname').inputValue(),nickname);
  await page.setViewportSize({width:860,height:600});
  await chooseTheme('inventory-glass');
  await checkInventoryCheckbox();
  await checkInventoryPicker();
  await checkInventoryToast();
  await checkProfileTools();
  assert.equal(await page.locator('.theme-backdrop').count(),0);
  assert(await page.locator('.theme-choices').evaluate(el=>el.scrollWidth<=el.clientWidth));
  await click('#sections [data-do=home]');
  await checkInventoryFonts();
  await checkItemMotion();
  await checkTabJoin();
  await checkLibraryActions();
  await checkSkinPreview();
  await click('#utilities [data-do=settings]');
  await chooseTheme('glass');
  assert(!await page.evaluate(()=>getComputedStyle(document.body).fontFamily.includes('Minecraft Rus')));
  await page.waitForFunction(()=>document.documentElement.style.getPropertyValue('--cover-accent'));
  await click('#sections [data-do=home]');
  await editCover();
  await click('[data-cover=theme][data-index="14"]');
  await page.locator('[data-prop=zoom]').press('ArrowRight');
  await page.setViewportSize({width:860,height:600});
  await page.screenshot({path:'build/ui-tests/cover-editor.png',animations:'disabled'});
  await saveCover();
  await page.locator('.feature img[src="covers/14.webp"]').waitFor();
  await page.locator('.theme-backdrop[src="covers/14.webp"]').waitFor();
  await editCover();
  assert.equal(await page.locator('[data-prop=zoom]').inputValue(),'101');
  await click('[data-cover=shots]');
  await click('[data-cover=shot]');
  await saveCover();
  await page.locator('.feature img[src^="data:image/webp"]').waitFor();
  await page.locator('.theme-backdrop[src^="data:image/webp"]').waitFor();
  await click('#utilities [data-do=settings]');
  await chooseTheme('default');
  assert.equal(await page.locator('.theme-backdrop').count(),0);
  await click('#sections [data-do=home]');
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
  await click('#utilities [data-do=settings]');
  await chooseTheme('inventory');
  await click('#sections [data-do=home]');
  await click('.instance-title');
  await checkInventoryFonts();
  await click('[data-do=tab][data-key=settings]');
  await checkInventoryFonts();
  const checkGlyph=async(selector,sprite)=>{
   const glyph=page.locator(selector).first();
   assert(await glyph.evaluate((el,file)=>{
    const style=getComputedStyle(el);
    return style.backgroundImage.includes(file)&&style.stroke==='none'&&style.imageRendering==='pixelated';
   },sprite),selector);
  };
  await checkGlyph('.section h3 [data-glyph=cube]','theme-items.svg');
  await checkGlyph('.danger-zone h3 svg','theme-items.svg');
  await checkGlyph('[data-do=javaList] svg','theme-files.svg');
  await click('[data-do=tab][data-key=content]');
  await page.locator('.installed-result').first().waitFor();
  await checkGlyph('[data-do=historyMods] svg','theme-items.svg');
  await checkGlyph('[data-do=modFolder] svg','theme-files.svg');
  await checkInventoryPanel('[data-do=historyMods]');
  await click('.mod-filters .select-trigger');
  await page.locator('.select-panel:popover-open .select-option').first().waitFor();
  await checkInventoryFonts();
  await page.keyboard.press('Escape');
  await checkInventoryPanel('.installed-result');
  await page.locator('.installed-result .mod-image img').waitFor();
  const mounted=await page.locator('.installed-result').count();
  assert(mounted>0&&mounted<180,mounted);
  await page.locator('#mod-search').fill('demo999.jar');
  await page.getByText('Test 999',{exact:true}).waitFor();
  await page.locator('.installed-result:only-child .mod-image img').evaluate(img=>img.decode());
  await click('[data-do=contentKind][data-key=shader]');
  await page.locator('.pack-row .result-title').filter({hasText:'Test Shader'}).waitFor();
  await click('[data-do=packEnable]');
  await page.locator('[data-do=packDisable]').waitFor();
  await click('[data-do=packDisable]');
  await page.locator('[data-do=packEnable]').waitFor();
  await click('[data-do=contentKind][data-key=mod]');
  await page.getByText('Test 999',{exact:true}).waitFor();
  await click('[data-do=discoverFor]');
  await click('[data-do=packKind][data-key=shader]');
  await page.locator('[data-project="demoShader"][data-installed=true]').getByRole('button',{name:'Установлен',disabled:true}).waitFor();
  await page.locator('.catalog-result').first().hover();
  await checkInventoryPanel('.catalog-result:hover');
  await click('#catalog-sort + .select-trigger');
  await checkInventoryPanel('.select-panel:popover-open');
  assert(await page.locator('.select-panel:popover-open').evaluate(el=>{
   const panel=el.getBoundingClientRect(),row=el.querySelector('.select-option').getBoundingClientRect();
   return Math.abs((row.left-panel.left)-(panel.right-row.right))<1;
  }),'Short lists should have equal padding on both sides');
  await page.keyboard.press('Escape');
  await page.locator('#catalog-target + .select-trigger').waitFor();
  await click('[data-do=packKind][data-key=modpack]');
  const note=page.locator('.filters p.modpack-note');
  await note.waitFor();
  assert.equal(await page.locator('#catalog-target').count(),0);
  assert.equal(await note.textContent(),'Каждый модпак устанавливается как отдельная сборка.');
  assert.match(await note.evaluate(el=>getComputedStyle(el,'::before').backgroundImage),/theme-items\.svg/);
  assert.deepEqual(errors,[]);
  console.log('OK Python bridge, archive, restore, diagnosis and search;',mounted,'mounted of 1000 mods');
 }finally{
  python.stdin.end();
  await browser.close();server.close();
  assert.equal(await done,0);
 }
})().catch(err=>{console.error(err);server.close();process.exitCode=1;});
