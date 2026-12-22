import {setBackdrop} from './themes.js';

const titles=['Мастерская','Небесный остров','Лунная тайга','Зимняя долина','Незер','Край','Сакура','Лесной замок',
 'Горное озеро','Чародейская башня','Янтарные пещеры','Старый мост','Вечерний завод','Парящие сады','Северное сияние',
 'Снежные пики','Багровый портал','Звёздный край','Осенний лес','Цитадель','Песчаный берег','Крепость','Кузница','Полярная ночь','Тихая долина'];
const defaults={mode:'auto',theme:0,accent:'#70e8a1',x:50,y:50,zoom:100,shade:0,favorites:[]};
const dynamic=new Set(['gallery','custom','latest','random','slides']);
function readableAccent(hex){
 const [r,g,b]=hex.slice(1).match(/../g).map(n=>parseInt(n,16));
 return .2126*r+.7152*g+.0722*b<135?'color-mix(in srgb,'+hex+' 50%,white)':hex;
}
const art=(index,small=false)=>index===24?'valley.webp':'covers/'+(small?'s':'')+index+'.webp';
function automatic(p){
 const names=[[/create|завод|механ|мастерск/i,0],[/sky|небес|остров/i,1],[/незер|nether/i,4],[/сакур|sakura/i,6],[/снег|зим/i,3],[/магия|magic/i,9],[/долин/i,24],[/выжив/i,2]];
 for(const [re,index] of names)if(re.test(p.name))return index;
 const group={fabric:[24,2,14,6,8,18],forge:[0,12,10,19,22,11],neoforge:[9,7,5,16,17,21],vanilla:[24,3,8,15,20,23]}[p.loader]||[24];
 return group[Array.from(p.id).reduce((sum,c)=>sum+c.charCodeAt(0),0)%group.length];
}
const theme=(p,s)=>s.mode==='builtin'?s.theme:automatic(p);
function decorate(node,data,processed=false){
 const v=node.style;
 v.setProperty('--tint',data.accent);
 v.setProperty('--veil',data.shade/100);
 v.setProperty('--point',processed?'50% 50%':data.x+'% '+data.y+'%');
 v.setProperty('--scale',processed?1:data.zoom/100);
}
export function coverTools({by,esc,rpc,modal,closeModal,pickFiles,notify,refresh,dialog,motionAllowed,locked,featured}){
 let timer,lastBanner;
 function showBanner(id,src){
  lastBanner={id,src};
  setBackdrop(src);
 }
 const paused=new Set();
 const observer=new IntersectionObserver(entries=>{
  for(const entry of entries)if(entry.isIntersecting){
   observer.unobserve(entry.target);
   if(entry.target.isConnected)load(entry.target,0);
  }
 },{rootMargin:'240px'});
 async function load(img,slide){
  const identifier=img.dataset.art,size=img.dataset.size;
  if(!img.isConnected||img.dataset.pending)return;
  img.dataset.pending='true';
  try{
   const url=await rpc('cover_image',{identifier,size,slide});
   if(!img.isConnected||!url)return;
   if(img.src===url)return;
   // Decode the next slide offscreen. Keep the current cover until its replacement is ready.
   const fade=img.dataset.size==='banner'&&motionAllowed();
   if(fade){
    const next=new Image();next.src=url;await next.decode();
    if(!img.isConnected)return;
   }
   const previous=fade?img.cloneNode():null;
   if(previous){
    previous.removeAttribute('data-art');
    previous.removeAttribute('data-pending');
    const style=getComputedStyle(img);
    for(const prop of ['transform','transformOrigin','objectPosition'])previous.style[prop]=style[prop];
    img.after(previous);
    const transition=previous.animate([{opacity:1},{opacity:0}],{duration:380,easing:'ease-in-out',fill:'forwards'});
    transition.onfinish=transition.oncancel=()=>previous.remove();
   }
   img.src=url;
   if(size==='banner')showBanner(identifier,url);
   decorate(img.parentElement,{...defaults,...by(identifier)?.cover},true);
  }catch{}finally{delete img.dataset.pending;}
 }
 function picture(p,small=false){
  const data=p.cover||defaults;
  return '<span class="cover-layer" aria-hidden="true"><img alt="" decoding="async" '+(small?'loading="lazy" ':'')+'data-art="'+esc(p.id)+'" data-size="'+(small?'card':'banner')+'" src="'+art(theme(p,data),small)+'"></span>';
 }
 function sync(){
  clearInterval(timer);observer.disconnect();
  const banner=document.querySelector('#main img[data-art][data-size="banner"]');
  if(banner)showBanner(banner.dataset.art,banner.getAttribute('src'));
  else{
   const profile=featured();
   if(!profile)showBanner(null,'valley.webp');
   else if(lastBanner?.id===profile.id)setBackdrop(lastBanner.src);
   else showBanner(profile.id,art(theme(profile,profile.cover||defaults)));
  }
  for(const img of document.querySelectorAll('#main [data-art]')){
   const p=by(img.dataset.art),data={...defaults,...p.cover};
   const panel=img.closest('.instance,.feature,.instance-hero');
   panel.style.setProperty('--tint',readableAccent(data.accent));
   decorate(img.parentElement,data);
   if(!dynamic.has(data.mode))continue;
   observer.observe(img);
   if(data.mode==='slides'&&img.dataset.size==='banner'&&data.favorites.length>1){
    let pos=0;
    if(panel.classList.contains('feature')&&motionAllowed()){
     panel.querySelector('.art-pause')?.remove();
     const button=document.createElement('button');
     button.type='button';button.className='btn compact art-pause';
     const label=()=>button.textContent=paused.has(p.id)?'Продолжить показ':'Пауза';
     label();
     button.onclick=()=>{if(paused.has(p.id))paused.delete(p.id);else paused.add(p.id);label();};
     panel.append(button);
    }
    timer=setInterval(()=>{
     if(paused.has(p.id)||document.hidden||dialog.open||locked()||!motionAllowed()||!img.isConnected||img.getBoundingClientRect().bottom<=0)return;
     pos=(pos+1)%data.favorites.length;
     load(img,pos);
    },12000);
   }
  }
 }
 async function edit(identifier){
  const p=by(identifier),shots=await rpc('cover_shots',{identifier});
  let style={...defaults,...p.cover},path=null,shot=null,icon=null,iconUrl=style.icon,request=0;
  style.favorites=style.favorites.filter(item=>shots.includes(item));
  let selected=style.favorites[0]||shots[0],tab=style.mode==='builtin'||style.mode==='auto'?'themes':['gallery','custom'].includes(style.mode)?'files':'shots';
  const ranges=[['x','По горизонтали',0,100],['y','По вертикали',0,100],['zoom','Масштаб',100,220],['shade','Затемнение',0,80]];
  function show(){
   const control=(name,text,extra='')=>'<button type="button" class="btn compact" data-cover="'+name+'" '+extra+'>'+text+'</button>';
   const tabs=[['themes','Коллекция'],['files','Свои файлы'],['shots','Скриншоты']];
   const html='<div class="art-editor"><div class="art-samples"><div class="art-banner"><span class="cover-layer"><img alt=""></span><div><strong>'+esc(p.name)+'</strong><span>Играть</span></div></div>'+
    '<div class="art-tile"><span class="cover-layer"><img alt=""></span><div><span class="art-icon"></span><b>'+esc(p.name)+'</b></div></div></div>'+
    '<div class="art-status" role="status"></div><div class="art-layout"><div><div class="row art-tabs">'+tabs.map(([k,t])=>control(k,t)).join('')+'</div><div class="art-source"></div></div>'+
    '<div class="art-controls">'+ranges.map(([key,label,min,max])=>'<label>'+label+' <output></output><input type="range" min="'+min+'" max="'+max+'" data-prop="'+key+'" value="'+style[key]+'"></label>').join('')+
    '<label class="art-color">Цвет акцента <input type="color" value="'+style.accent+'" data-prop="accent"></label></div></div></div>';
   modal('Оформление',html,{icon:'palette',wide:true,eyebrow:p.name,inlineErrors:true,label:'Сохранить',footerExtra:control('reset','Сбросить'),submit:async()=>{
    await rpc('cover_save',{identifier,style,path,shot,icon});
    closeModal(true);await refresh();notify('Оформление сохранено.');
   }});
   const root=dialog.querySelector('.art-editor'),find=sel=>root.querySelector(sel);
   const source=find('.art-source'),status=find('.art-status');
   const submit=dialog.querySelector('[type=submit]');
   function paint(){
    root.style.setProperty('--tint',readableAccent(style.accent));
    root.querySelectorAll('.cover-layer').forEach(node=>decorate(node,style));
    find('.art-icon').innerHTML=iconUrl?'<img alt="" src="'+esc(iconUrl)+'">':'';
    root.querySelectorAll('input[type=range]').forEach(x=>x.previousElementSibling.textContent=x.value+'%');
   }
   function choose(){
    root.querySelectorAll('[data-cover]').forEach(btn=>{
     const action=btn.dataset.cover;
     if(['themes','files','shots'].includes(action))btn.setAttribute('aria-pressed',String(tab===action));
     else if(['latest','random','slides','gallery','auto','custom'].includes(action))btn.setAttribute('aria-pressed',String(style.mode===action));
     else if(action==='theme')btn.setAttribute('aria-pressed',String(style.mode==='builtin'&&style.theme===Number(btn.dataset.index)));
    });
   }
   async function preview(){
    const token=++request;
    choose();paint();submit.disabled=true;
    let url=art(theme(p,style));
    const setPicture=()=>{
     find('.art-banner img').src=url;
     find('.art-tile .cover-layer img').src=dynamic.has(style.mode)?url:art(theme(p,style),true);
    };
    try{
     if(dynamic.has(style.mode)){
      status.textContent='Готовлю предпросмотр…';
      if(style.mode==='slides'&&!style.favorites.length)throw Error('Добавь два скриншота в избранное.');
      const args=style.mode==='custom'?{path,shot}:style.mode==='slides'?{shot:style.favorites.includes(selected)?selected:style.favorites[0]}:{};
      url=await rpc('cover_preview',{identifier,mode:style.mode,...args});
     }
     if(token!==request||!root.isConnected)return;
     setPicture();
     status.textContent=({auto:'Автоматически · '+titles[automatic(p)],builtin:titles[style.theme],custom:shot||'Свой файл',gallery:'Галерея проекта',latest:'Последний скриншот',random:'Случайный кадр при открытии лаунчера',slides:'Избранное · '+style.favorites.length+' из 24 · смена каждые 12 секунд'})[style.mode];
     submit.disabled=style.mode==='slides'&&style.favorites.length<2;
     if(submit.disabled)status.textContent+=' · нужно хотя бы два кадра';
    }catch(error){
     if(token!==request||!root.isConnected)return;
     status.textContent=error.message;url=art(automatic(p));setPicture();
    }
   }
   function drawSources(){
    if(tab==='themes'){
     source.innerHTML='<div class="art-grid">'+control('auto','Авто')+titles.map((title,i)=>control('theme','<img width="112" height="56" loading="lazy" alt="" src="'+art(i,true)+'"><span>'+title+'</span>','data-index="'+i+'" title="'+title+'"')).join('')+'</div>';
    }else if(tab==='files'){
     source.innerHTML='<div class="row wrap">'+control('file','Выбрать обложку')+((style.custom||path||shot)?control('custom','Свой файл'):'')+(style.gallery?control('gallery','Галерея проекта'):'')+'</div><p>PNG, JPG или WebP до 24 МБ. Копия останется в сборке.</p><div class="row wrap">'+control('icon','Выбрать иконку')+(iconUrl?control('clearIcon','Убрать иконку'):'')+'</div>';
    }else{
     source.innerHTML=shots.length?'<div class="row wrap">'+control('latest','Последний')+control('random','Случайный')+control('slides','Слайд-шоу')+'</div><p>Нажми на имя для выбора одного кадра. Отметь от 2 до 24 кадров для слайд-шоу.</p><div class="art-shots"></div>':'<p>В папке screenshots пока пусто. Сделай снимок в игре клавишей F2.</p>';
     if(shots.length){
      const list=find('.art-shots');
      let offset=0;
      function more(){
       const start=offset;offset+=40;
       list.insertAdjacentHTML('beforeend',shots.slice(start,offset).map((name,i)=>'<div><input type="checkbox" aria-label="В избранное · '+esc(name)+'" data-shot="'+(start+i)+'" '+(style.favorites.includes(name)?'checked':'')+'>'+control('shot',esc(name),'data-index="'+(start+i)+'"')+'</div>').join(''));
       if(offset<shots.length)list.insertAdjacentHTML('beforeend',control('more','Ещё'));
      }
      more();list.onclick=e=>{if(e.target.dataset.cover==='more'){e.target.remove();more();}};
     }
    }
    choose();
   }
   drawSources();preview();
   root.addEventListener('input',e=>{
    const key=e.target.dataset.prop;
    if(key){style[key]=key==='accent'?e.target.value:Number(e.target.value);paint();}
    if(e.target.hasAttribute('data-shot')){
     const name=shots[Number(e.target.dataset.shot)];
     if(e.target.checked&&style.favorites.length>=24){e.target.checked=false;status.textContent='Уже выбрано 24 кадра.';return;}
     if(e.target.checked){style.favorites=[...style.favorites,name];selected=name;}
     else style.favorites=style.favorites.filter(n=>n!==name);
     style.mode='slides';preview();
    }
   });
   dialog.querySelector('form').addEventListener('click',async e=>{
    const button=e.target.closest('[data-cover]');
    if(!button||dialog.dataset.submitting)return;
    const action=button.dataset.cover;
    if(tabs.some(([k])=>action===k)){tab=action;drawSources();return;}
    if(action==='reset'){style={...defaults,gallery:p.cover?.gallery,custom:p.cover?.custom};path=shot=iconUrl=null;icon='';tab='themes';show();return;}
    if(action==='file'||action==='icon'){
     closeModal(true);
     const picked=await pickFiles('cover');
     if(picked){
      const file=picked.paths[0];
      try{
       const src=await rpc('cover_preview',{identifier,path:file,icon:action==='icon'});
       if(action==='icon'){icon=file;iconUrl=src;}
       else{path=file;shot=null;style.mode='custom';}
      }catch(err){show();findError(err.message);return;}
     }
     show();return;
    }
    if(action==='clearIcon'){icon='';iconUrl=null;drawSources();paint();return;}
    if(action==='theme'){style.theme=Number(button.dataset.index);style.mode='builtin';}
    else if(action==='shot'){shot=shots[Number(button.dataset.index)];path=null;style.mode='custom';}
    else if(['latest','random','slides','auto','gallery','custom'].includes(action))style.mode=action;
    else return;
    preview();
   });
  }
  function findError(message){dialog.dataset.operationResult=message;dialog.querySelector('.operation-note').hidden=false;dialog.querySelector('.operation-note').textContent=message;}
  show();
 }
 return {picture,sync,edit};
}
