import {alignOverlayPixel,closeSelect,mountSelects} from './overlays.js';
import {AvatarView} from './avatar_view.js';
import {renderRichText,summaryText} from './rich_text.js';

const $=(s,r=document)=>r.querySelector(s), main=$('#main'), rail=$('#rail'), side=$('#side'), dialog=$('#dialog'), menu=$('#context-menu');
const updateDialog=$('#update-dialog');
const esc=(x='')=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const icons={
 cube:'M12 2.8 21 7.5v9L12 21.3 3 16.5v-9L12 2.8Z M3 7.5l9 4.8 9-4.8m-9 4.8v9',
 play:'M7 4l13 8-13 8z', plus:'M12 4v16M4 12h16', left:'m15 6-6 6 6 6', right:'m9 6 6 6-6 6',
 compass:'M12 2.5a9.5 9.5 0 1 1 0 19 9.5 9.5 0 0 1 0-19Z M16.3 7.7l-2.7 5.9-5.9 2.7 2.7-5.9Z',
 shirt:'m8 3-5.5 3.3L1.7 11 6 13l1.5-2v10h9V11l1.5 2 4.3-2-.8-4.7L16 3c-1.6 3.9-6.4 3.9-8 0Z',
 settings:'M9 4l1-2h4l1 2 2 1 2-.4 2 3.5-1.4 1.6v2.6l1.4 1.7-2 3.5-2-.4-2 1-1 2h-4l-1-2-2-1-2 .4-2-3.5 1.4-1.7V9.7L3 8.1l2-3.5 2 .4z M12 8a3 3 0 1 0 0 6 3 3 0 0 0 0-6',
 search:'M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13Zm5 11.5 4.5 4.5',
 down:'m6 9 6 6 6-6', up:'m6 15 6-6 6 6', close:'m6 6 12 12M18 6 6 18', minimize:'M4 12h16', maximize:'M4 4h16v16H4z',
 download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5', upload:'M12 16V4m-5 5 5-5 5 5M4 16v5h16v-5',
 folder:'M3 19V5h6l2 3h10v11z', grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 list:'M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1',
 ring:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z', check:'m5 12 4 4L19 6',
 fabric:'M4 19 18 5m-8 8V8l5-5h6v6l-5 5H9m-3 3v-4',
 forge:'M3 7h18l-3.8 5-4 1.5v3L17 20H7l3.8-3.5v-3L6 12 3 7z',
 neoforge:'m12 2 .8 3.2L16 6l-3.2.8-.8 3.2-.8-3.2L8 6l3.2-.8L12 2ZM3 10h6m6 0h6l-4 4-4 1v2l4 3H7l4-3v-2l-4-1-4-4Z',
 sliders:'M4 7h16M4 17h16m-12-3v6m8-16v6', refresh:'M20 5v5h-5m5 0a8 8 0 1 0 .1 5',
 box:'M3 4h18v16H3zM3 10h18m-12 5h6', file:'M5 3h9l5 5v13H5zM14 3v6h5M8 13h8m-8 4h8',
 more:'M5 12h.2M12 12h.2M19 12h.2', trash:'M4 6h16M9 6V3h6v3m3 0-1 15H7L6 6m4 4v7m4-7v7',
 warning:'M12 3 2 21h20L12 3Zm0 6v5m0 3v.2',
 walk:'M13 4a1.5 1.5 0 1 0 0 .1M6 11l4-3h3l3 4 3 1M9 21l3-6-2-2 2-5m0 7 4 2 1 4',
 pause:'M9 5v14m6-14v14',
};
const ico=(k,extra='')=>`<svg ${extra} viewBox="0 0 24 24" fill="${k==='triangle'?'currentColor':'none'}" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[k==='triangle'?'play':k]||icons.cube}"/></svg>`;
const logo='<img class="brand-mark" src="brand.svg" alt="" aria-hidden="true" draggable="false">';
const attr=(a,k)=>`data-do="${a}"${k===undefined?'':` data-key="${esc(k)}"`}`;
const mutate=new Set(['play','playWithoutSkins','create','createModded','importBuild','install','skinAdd','skinCopy','skinEdit','skinCape','skinNoCape','skinDelete','skinEquip','saveSettings','versions','edit','copy','exportBuild','delete','repair','importMods','toggleMod','removeMod','switchModVersion','undoModVersion','bulkModUpdates','recognizeMod']);
const btn=(label,glyph,a,key,kind='',disabled=false,title=label)=>`<button type="button" class="btn ${kind}" ${attr(a,key)} ${mutate.has(a)?'data-lock':''} ${disabled||mutate.has(a)&&locked()?'disabled':''} title="${esc(title)}" aria-label="${esc(title)}">${glyph?ico(glyph):''}${label?`<span class="btn-label">${esc(label)}</span>`:''}</button>`;
const field=(label,content,full=false)=>`<label class="field${full?' full':''}"><span>${esc(label)}</span>${content}</label>`;
const input=(id,value='',other='')=>`<input id="${id}" value="${esc(value)}" ${other}>`;
const search=(id,ph,value)=>`<label class="search">${ico('search')}<input id="${id}" type="search" aria-label="${esc(ph)}" placeholder="${esc(ph)}" value="${esc(value)}"></label>`;
const opt=(v,l,a)=>`<option value="${esc(v)}" ${v===a?'selected':''}>${esc(l)}</option>`;
const select=(id,pairs,active,label)=>`<select id="${id}" ${label?`aria-label="${esc(label)}"`:''}>${pairs.map(([v,l])=>opt(v,l,active)).join('')}</select>`;
const empty=(g,t,p,a='')=>`<div class="surface empty-box">${ico(g)}<h3>${esc(t)}</h3><p>${esc(p)}</p>${a}</div>`;
const loading=()=>'<div class="empty-box" role="status"><span class="spinner"></span><p>Загрузка…</p></div>';
const loaders={vanilla:'Vanilla',fabric:'Fabric',forge:'Forge',neoforge:'NeoForge'};
const loaderNames={...loaders,vanilla:'Без модов (Vanilla)'};
const categories={adventure:'Приключения',cursed:'Хоррор и странности',decoration:'Декор',economy:'Экономика',equipment:'Снаряжение',food:'Еда',
 game_mechanics:'Механики',library:'Библиотека',magic:'Магия',management:'Управление',minigame:'Мини-игры',mobs:'Мобы',optimization:'Оптимизация',
 social:'Общение',storage:'Хранение',technology:'Технологии',transportation:'Транспорт',utility:'Утилиты',worldgen:'Генерация мира'};
const fold=text=>String(text??'').toLocaleLowerCase('ru').replaceAll('ё','е');
const collator=new Intl.Collator('ru',{numeric:true,sensitivity:'base'});
const cover=(p,cls='')=>`<span class="instance-icon ${Object.hasOwn(loaders,p?.loader)?p.loader:''} ${cls}">${ico(p?.loader)}</span>`;
function media(raw) {
 if(typeof raw!=='string') return '';
 if(/^data:image\/png;base64,[a-z0-9+/=]+$/i.test(raw)) return raw;
 try { const u=new URL(raw);return u.origin==='https://cdn.modrinth.com'?u.href:''; } catch{return '';}
}
function modIcon(url,name){
 const src=media(url);
 return `<span class="mod-image" aria-hidden="true"><span class="mod-initial">${esc(name?.slice(0,1)||'M')}</span>${src?`<img width="52" height="52" loading="lazy" decoding="async" alt="" src="${esc(src)}">`:''}</span>`;
}
const routes={home:['Играть','play'],discover:['Каталог','compass'],skins:['Персонаж','shirt'],settings:['Настройки','settings'],detail:['Сборка','cube']};
const s={route:'home',detail:null,tab:'overview',profiles:[],recent:[],selected:null,nickname:'Player',activity:{},reduceMotion:false,
 query:'',sort:'name',view:'grid',target:'', catalog:{query:'',sort:'downloads',serial:0,hits:[],seen:new Set(),installed:new Set(),total:0,offset:0},
 mods:null,modUndo:null,modQuery:'',modNames:new Set(),modConflictJump:null,appearance:null,look:null,avatar:{},walking:true};
let updateRun=null;
let history=[['home',null]], index=0, toastTimer, cancelModal, lastActivity, searchTimer, booted=false;
const by=id=>s.profiles.find(p=>p.id===id), selected=()=>by(s.selected), current=()=>by(s.detail);
const locked=()=>Boolean(s.activity.running||s.activity.busy);
const tracked=new Set(['versions','create','play','repair','copy','delete','import_build','export_build','import_mods','export_mods',
 'project','install','toggle_mod','remove_mod','mod_versions','mod_recognize','mod_version_plan','mod_version_undo','mod_updates','mod_updates_plan','commit','skin_add','skin_copy_default','skin_edit','skin_cape','skin_delete','skin_equip','settings']);
let outstanding=0,pollTimer,observing=false;
function scheduleActivity(delay){
 clearTimeout(pollTimer);
 if(delay!==undefined||outstanding||s.activity.busy||s.activity.running){
  pollTimer=setTimeout(async()=>{
   if(observing){scheduleActivity(160);return;}
   observing=true;
   try{activity((await window.pywebview.api.invoke('activity',{})).data);}catch{}
   finally{observing=false;scheduleActivity();}
  },delay??(outstanding||s.activity.busy?(document.hidden?1000:350):1900));
 }
}
async function rpc(name,args={}) {
 const watch=tracked.has(name);
 if(watch){outstanding++;scheduleActivity(110);}
 try{
  const r=await window.pywebview.api.invoke(name,args);
  if(!r.ok)throw Object.assign(Error(r.error),{cancelled:Boolean(r.cancelled)});
  return r.data;
 }finally{if(watch){outstanding--;scheduleActivity(outstanding?undefined:0);}}
}
function notify(message,error=false){
 const t=$('#toast');t.hidden=false;t.textContent=message;t.classList.toggle('error',error);
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>{t.hidden=true;},error?6800:3200);
}
const reportError=error=>notify(error.message,!error.cancelled);
function paintCancel(){
 const a=s.activity;
 const inForm=Boolean(dialog.open&&dialog.dataset.submitting);
 for(const button of document.querySelectorAll('[data-cancel-job]')){
  button.hidden=!a.operation||(button.closest('dialog')? !inForm:inForm);
  button.disabled=Boolean(a.cancelling);
  button.dataset.key=a.operation||'';
  button.textContent=a.cancelling?'Отменяю…':'Отменить';
 }
 const note=$('.operation-note',dialog);
 if(note){
  const result=dialog.dataset.operationResult;
  note.hidden=!(inForm&&a.busy)&&!result;
  const text=result||(a.cancelling?'Жду завершения текущего шага…':a.status||'Выполняется…');
  if(note.textContent!==text)note.textContent=text;
 }
}
function activity(a){
 if(!a)return;
 const old=locked();s.activity=a||{};
 const running=by(a?.running);
 const message=a?.cancelling?'Отмена после текущего шага…':a?.status||(a?.running?(running?`Сборка «${running.name}» запущена`:'Minecraft запущен'):'Игра не запущена');
 const key=JSON.stringify([message,a?.busy,a?.running,a?.progress]);
 if(lastActivity!==key){
  const live=$('#activity');live.title=message;lastActivity=key;
  live.innerHTML=`<span class="status-dot${locked()?' green':''}${a?.busy?' pulse':''}"></span><span class="truncate activity-text">${esc(message)}</span>${a?.progress!=null?`<progress max="1" value="${Math.max(0,Math.min(1,a.progress))}"></progress>`:''}`;
 }
 if(old!==locked()) document.querySelectorAll('[data-lock]').forEach(x=>{x.disabled=locked()||(x.dataset.do==='exportMods'&&!s.modNames.size);});
 paintCancel();
 if(a?.failed) notify(a.exitMessage||message,true);
}
async function refresh(redraw=true){
 const {activity:live,...data}=await rpc('snapshot');
 Object.assign(s,data);
 if(!by(s.target)||by(s.target).loader==='vanilla') s.target=(selected()?.loader!=='vanilla'&&selected()?.id)||s.profiles.find(p=>p.loader!=='vanilla')?.id||'';
 document.documentElement.classList.toggle('reduce-motion',s.reduceMotion);
 activity(live);if(redraw) render();
}
function chrome(){
 $('#brand').innerHTML=logo+'<span>Minecraft</span>';$('#brand').dataset.do='home';
 $('#history').innerHTML=[['back','left','Назад',!index],['forward','right','Вперёд',index===history.length-1]]
  .map(([a,i,t,d])=>`<button ${attr(a)} ${d?'disabled':''} title="${t}" aria-label="${t}">${ico(i)}</button>`).join('');
 $('#crumbs').innerHTML=ico(routes[s.route][1])+`<span class="truncate">${esc(current()?.name||routes[s.route][0])}</span>`;
 $('#window-controls').innerHTML=[['minimize','Свернуть'],['maximize','Развернуть или восстановить'],['close','Закрыть']]
  .map(([i,t])=>`<button class="${i}" ${attr('window',i)} title="${t}" aria-label="${t}">${ico(i)}</button>`).join('');
 const nav=(r,t=routes[r][0],g=routes[r][1])=>`<button ${attr(r)} ${s.route===r?'aria-current="page"':''} title="${t}" aria-label="${t}">${ico(g)}</button>`;
 const shortcuts=[...s.profiles].sort((a,b)=>collator.compare(a.name,b.name)||a.id.localeCompare(b.id));
 const previousScroll=$('.rail-builds',rail)?.scrollTop||0;
 rail.innerHTML=['home','discover','skins'].map(r=>nav(r)).join('')+`<hr><button ${attr('create')} data-lock ${locked()?'disabled':''} aria-label="Создать сборку" title="Создать сборку (N)">${ico('plus')}</button>`
  +(shortcuts.length?`<div class="rail-builds" role="group" aria-label="Сборки">${shortcuts.map(p=>`<button class="shortcut" data-build-context="${esc(p.id)}" ${attr('open',p.id)} ${current()?.id===p.id?'aria-current="page"':''} title="${esc(p.name)}" aria-label="${esc(p.name)}">${cover(p)}</button>`).join('')}</div>`:'')
  +'<span class="spacer"></span>'+nav('settings');
 const list=$('.rail-builds',rail);if(list)list.scrollTop=previousScroll;
}
function rightPane(){
 const has=s.profiles.length>0;
 const link=(a,i,t)=>`<button class="checklist" ${attr(a)}>${ico(i)}<span>${t}</span></button>`;
 side.innerHTML=`<div class="side-card"><div class="side-title">Профиль Minecraft</div><div class="inside">
   <button class="identity" ${attr('settings')}><span class="face">${esc(s.nickname.slice(0,2).toUpperCase())}</span>
   <div><strong class="truncate">${esc(s.nickname)}</strong><small>Локальный профиль</small></div>${ico('right')}</button></div></div>
   <div class="side-card"><div class="side-title">${has?'Быстрые действия':'Первые шаги'}</div><div class="inside">
   ${has?link('importBuild','download','Импорт сборки'):link('create','ring','Создать сборку')}
   ${link('skins','shirt','Скин и плащ')}${link('settings','sliders','Java и память')}</div></div>
   <button class="side-spotlight${has?' abstract':''}" ${attr('discover')}>${has?ico('compass','class="spotlight-icon"'):''}<span class="spot-label">Каталог модов</span><strong>Открой новые моды</strong>
   <p>Каталог проектов для твоей версии Minecraft.</p></button><p class="side-note">${ico('cube')}<small>Minecraft Java Edition</small></p>`;
}
function libraryRows(){
 const needle=fold(s.query.trim()), recent=id=>s.recent.includes(id)?s.recent.indexOf(id):Infinity;
 const list=s.profiles.filter(p=>fold(`${p.name} ${p.edition}`).includes(needle))
  .sort((a,b)=>(s.sort==='recent'&&recent(a.id)-recent(b.id))||collator.compare(a.name,b.name));
 if(!list.length) return empty('search','Сборки не найдены','Попробуй другое название, версию или загрузчик.');
 return `<div class="instance-grid${s.view==='list'?' list':''}">${list.map(p=>`<article data-build-context="${esc(p.id)}" class="surface instance${p.id===s.selected?' selected':''}">
   <button class="instance-title" ${attr('open',p.id)} title="${esc(p.name)}">${cover(p)}<span><strong class="card-name">${esc(p.name)}</strong>
   <small class="truncate">${esc(p.edition)}</small></span></button>
   ${btn('','triangle','play',p.id,'icon subtle-play',false,`Запустить сборку «${p.name}»`)}</article>`).join('')}</div>`;
}
function home(){
 const h=by(s.recent[0])||selected()||s.profiles[0];
 if(!h) return `<div class="empty-main"><div class="center"><div class="welcome-mark">${logo}</div>
  <h1>Добро пожаловать</h1><p>Твой Minecraft начинается с первой сборки.</p>${btn('Создать сборку','plus','create',undefined,'primary')}
  <div class="shortcut-hint">Быстрое создание — <kbd>N</kbd> / <kbd>Т</kbd></div></div>
  <footer><p>Уже есть готовая сборка?</p>${btn('Импортировать из архива','download','importBuild')}</footer></div>`;
 return `<section class="page"><header class="page-head"><div><h1>Играть</h1><p class="sub">Сборки Minecraft и быстрый запуск</p></div>
  <div class="row">${btn('Импорт','download','importBuild')}${btn('Создать сборку','plus','create',undefined,'primary')}</div></header>
  <div class="feature"><div class="feature-content"><span class="kicker">${s.recent[0]===h.id?'Продолжить игру':'Выбранная сборка'}</span>
  <h2 class="card-name">${esc(h.name)}</h2><p class="edition">${esc(h.edition)}</p><div class="row wrap">
  ${btn('Играть','triangle','play',h.id,'primary')}${btn('Открыть сборку','right','open',h.id)}</div></div></div>
  <div class="library"><div class="section-title"><h2>Библиотека</h2><span>${s.profiles.length}</span></div>
  <div class="toolbar library-tools">${search('library-search','Поиск сборок',s.query)}${select('library-sort',[['name','По названию'],['recent','По последнему запуску']],s.sort,'Сортировка сборок')}
  <div class="segmented">${['grid','list'].map(k=>`<button class="btn icon" ${attr('view',k)} aria-pressed="${k===s.view}" aria-label="${k==='grid'?'Плитки':'Список'}">${ico(k)}</button>`).join('')}</div></div>
  <div id="instances">${libraryRows()}</div></div></section>`;
}
const counts=new Intl.NumberFormat('ru',{notation:'compact',maximumFractionDigits:1});
const catalogAction=(id,installed)=>installed?btn('Установлен','check','none',undefined,'',true):btn('Установить','plus','install',id,'primary');
function catalogCard(h){
 const installed=s.catalog.installed.has(h.project_id);
 return `<article class="surface result catalog-result" data-project="${esc(h.project_id)}" data-installed="${installed}">${modIcon(h.icon_url,h.title)}
   <div class="result-details"><button class="result-title truncate" ${attr('project',h.project_id)} title="${esc(h.title)}">${esc(h.title)}</button>
   <small class="muted truncate">${esc(h.organization||h.author)}</small><p class="summary">${esc(h.description)}</p>
   <div class="meta">${h.downloads?`<span title="Скачивания">${ico('download')} ${counts.format(h.downloads)}</span>`:''}${(h.display_categories||[]).slice(0,2).map(t=>`<span>${esc(categories[t]||loaderNames[t]||t)}</span>`).join('')}</div>
   </div>${catalogAction(h.project_id,installed)}</article>`;
}
function catalogFooter(){
 const c=s.catalog;
 return `<span role="status">${c.error?esc(c.error):`Показано ${c.hits.length} из ${c.total}`}</span>
   ${c.loading?`<div class="row"><span class="spinner" aria-hidden="true"></span>${btn('Отменить загрузку','','cancelSearch')}</div>`:
    c.error?btn('Повторить','refresh','more'):c.stopped&&c.offset<c.total?btn('Продолжить загрузку','down','more'):''}`;
}
function catalogResults(){
 const c=s.catalog;
 if(c.loading&&!c.hits.length) return `${loading()}<div class="catalog-tail">${btn('Отменить поиск','','cancelSearch')}</div>`;
 if(c.stopped&&!c.hits.length) return empty('search','Поиск отменён','Запусти поиск снова, когда будешь готов.',btn('Искать снова','search','search'));
 if(c.error&&!c.hits.length) return empty('warning','Каталог недоступен',c.error,btn('Повторить','refresh','search'));
 if(!c.hits.length) return empty('search','Моды не найдены','Попробуй другой запрос или выбери другую сборку.');
 return `<div class="result-list">${c.hits.map(catalogCard).join('')}</div><div class="catalog-tail">${catalogFooter()}</div><div class="catalog-sentinel" aria-hidden="true"></div>`;
}
function discover(){
 const p=s.profiles.filter(x=>x.loader!=='vanilla'), names=new Map();
 const target=by(s.target);
 for(const x of p) names.set(x.name,(names.get(x.name)||0)+1);
 const configs=[['downloads','По загрузкам'],['relevance','По совпадению'],['newest','Сначала новые'],['updated','Обновлённые']];
 return `<section class="page catalog-page"><div class="surface catalog-hero">${ico('compass','class="hero-stamp"')}<span class="kicker">Новый контент</span>
   <h1>Каталог модов</h1><p>Поиск по версии игры и загрузчику твоей сборки.</p></div>
   ${p.length?`<div class="catalog"><aside class="filters"><h3>Фильтры</h3>
   <div class="catalog-filter-build">${field('Сборка',select('catalog-target',p.map(x=>[x.id,x.name+(names.get(x.name)>1?' · '+x.id.slice(0,6):'')]),s.target))}
   ${target?`<div class="catalog-build-meta">${cover(target)}<span>${esc(target.edition)}</span></div>`:''}</div>
   ${field('Сортировка',select('catalog-sort',configs,s.catalog.sort))}</aside><div class="catalog-content">
   <div class="toolbar">${search('catalog-search','Поиск модов',s.catalog.query)}${btn('Найти','search','search')}</div>
   <div id="catalog-results" class="catalog-results" tabindex="0" role="region" aria-label="Результаты поиска модов">${catalogResults()}</div></div></div>`:empty('cube','Нужна сборка с загрузчиком','Создай сборку с Fabric, Forge или NeoForge, чтобы устанавливать совместимые моды.',btn('Создать сборку','plus','createModded',undefined,'primary'))}</section>`;
}
async function catalogLoad(reset=true){
 const p=by(s.target),c=s.catalog;
 if(!p||s.route!=='discover'||(!reset&&(searchTimer!==undefined||c.loading||c.offset>=c.total))) return;
 clearTimeout(searchTimer);searchTimer=undefined;
 if(c.request)rpc('cancel_search',{request:c.request}).catch(()=>{});
 if(reset){
  Object.assign(c,{hits:[],seen:new Set(),installed:new Set(),offset:0,total:0});
  const results=$('#catalog-results');
  if(results)results.scrollTop=0;
 }
 const serial=++c.serial,request=globalThis.crypto.randomUUID(),oldInstalled=c.installed;
 Object.assign(c,{loading:true,error:null,stopped:false,request});paintCatalog();
 try {
  const d=await rpc('search',{identifier:p.id,query:c.query.trim(),offset:c.offset,sort:c.query.trim()&&c.sort==='downloads'?'relevance':c.sort,request});
  if(serial!==c.serial||s.target!==p.id) return;
   for(const hit of d.hits) if(!c.seen.has(hit.project_id)){
    c.seen.add(hit.project_id);c.hits.push({...hit,description:summaryText(hit.description)});
   }
  c.offset+=d.hits.length;c.total=d.hits.length?d.total_hits:c.offset;c.installed=new Set(d.installed);
 }catch(err){if(serial===c.serial&&!err.cancelled)c.error=err.message;}
 finally{if(serial===c.serial){c.loading=false;c.request=null;paintCatalog(oldInstalled);}}
}
function paintCatalog(oldInstalled){
 const el=$('#catalog-results'),c=s.catalog;
 if(!el)return;
 const list=el.firstElementChild;
 if(!c.hits.length||!list?.classList.contains('result-list')){el.innerHTML=catalogResults();watchCatalogEnd();return;}
 // Keep existing cards and decoded thumbnails in place when fetching another page.
 if(oldInstalled&&oldInstalled!==c.installed){
  for(const id of new Set([...oldInstalled,...c.installed])){
   const installed=c.installed.has(id);
   if(installed===oldInstalled.has(id))continue;
   const card=list.querySelector(`[data-project="${CSS.escape(id)}"]`);
   if(card){card.dataset.installed=String(installed);card.lastElementChild.outerHTML=catalogAction(id,installed);}
  }
 }
 const count=list.childElementCount;
 if(count<c.hits.length)list.insertAdjacentHTML('beforeend',c.hits.slice(count).map(catalogCard).join(''));
 const footer=list.nextElementSibling;
 if(footer.contains(document.activeElement))el.focus({preventScroll:true});
 footer.innerHTML=catalogFooter();
 watchCatalogEnd();
}
let catalogObserver;
function watchCatalogEnd(){
 catalogObserver?.disconnect();
 const root=$('#catalog-results'),end=root&&$('.catalog-sentinel',root),c=s.catalog;
 if(!end||c.loading||c.stopped||c.error||c.offset>=c.total)return;
 // Let the browser notify us near the end without work on every scroll event.
 catalogObserver=new IntersectionObserver((entries,observer)=>{
  if(catalogObserver===observer&&end.isConnected&&!c.stopped&&!c.error&&entries.some(entry=>entry.isIntersecting))catalogLoad(false);
 },{root,rootMargin:'0px 0px 160px'});
 catalogObserver.observe(end);
}
function cancelSearch(){
 clearTimeout(searchTimer);searchTimer=undefined;
 const c=s.catalog,request=c.request;
 if(!request)return;
 c.serial++;Object.assign(c,{request:null,loading:false,stopped:true});paintCatalog();
 rpc('cancel_search',{request}).catch(()=>{});
}
function modRows(){
 if(!s.mods) return loading();
 const list=s.mods.filter(m=>fold(`${m.name} ${m.file}`).includes(fold(s.modQuery.trim())));
 if(!list.length) return empty('box',s.modQuery?'Моды не найдены':'В сборке пока нет модов',s.modQuery?'Попробуй другой запрос.':'Установи мод из каталога или добавь файл с компьютера.');
 return `<div class="result-list">${list.map(m=>`<article class="result surface installed-result" ${s.modConflictJump?.file===m.file?`data-conflict-target tabindex="-1" aria-label="${esc(m.name)} · ${esc(m.file)}"`:''}><label class="mod-selection"><input type="checkbox" class="pick-mod" aria-label="Отметить ${esc(m.name)}" data-key="${esc(m.file)}" ${s.modNames.has(m.file)?'checked':''}></label>
   ${modIcon(m.icon,m.name)}<div class="result-details">${m.project?`<button class="result-title truncate" ${attr('project',m.project)}>${esc(m.name)}</button>`:`<span class="result-title truncate">${esc(m.name)}</span>`}
   <span class="meta">${esc(m.version)} · ${m.enabled?'Включён':'Отключён'}</span><small class="muted truncate">${esc(m.file)}</small></div>
   <div class="row wrap mod-row-actions">${m.versioned?btn('Сменить версию','refresh','switchModVersion',m.project,'compact ghost',false,'Сменить версию: '+m.name):
    btn('Найти версии','search','recognizeMod',m.file,'compact ghost',false,'Найти версии: '+m.name)}${btn(m.enabled?'Отключить':'Включить','','toggleMod',m.file)}${btn('','close','removeMod',m.file,'icon danger',false,'Удалить '+m.name)}</div></article>`).join('')}</div>`;
}
function modUndoAction(){
 const u=s.modUndo;
 const bulk=u?.versions?.length>1;
 return u?`<div class="mod-undo"><small>${bulk?`Последнее обновление · модов: ${u.versions.length}`:`${esc(u.title)} · ${esc(u.old)} → ${esc(u.new)}`}</small>${btn(bulk?'Откатить обновление':'Откатить смену версии','left','undoModVersion',s.detail,'compact')}</div>`:'';
}
function modConflictBanner(){
 const jump=s.modConflictJump;
 if(!jump)return '';
 return `<div class="mod-conflict-jump"><div><small>Мод из проверки совместимости</small><strong>${esc(jump.file)}</strong></div>
  ${btn('К выбору обновлений','left','returnModUpdates',undefined,'compact')}</div>`;
}
function content(p){
 if(p.loader==='vanilla') return empty('cube','Эта сборка без модов','Для установки модов нужна сборка с поддерживаемым загрузчиком.',btn('Создать сборку с модами','plus','createModded',undefined,'primary'));
 return `<div class="mods-controls"><div class="toolbar wrap">${search('mod-search','Установленные моды',s.modQuery)}${btn('Обновить всё','refresh','bulkModUpdates',p.id)}${btn('Найти в каталоге','compass','discoverFor',p.id)}${btn('Добавить файлы','upload','importMods',p.id)}</div>
 <div class="mods-actions"><div class="row wrap">${btn('Папка модов','folder','modFolder',p.id,'compact')}${btn('Экспорт ZIP','download','exportMods',p.id,'compact',!s.modNames.size)}</div><span id="mod-count" role="status">Отмечено: ${s.modNames.size}</span></div><div id="mod-conflict-jump">${modConflictBanner()}</div></div><div id="mod-undo">${modUndoAction()}</div><div id="mod-results">${modRows()}</div>`;
}
const section=(title,body)=>`<section class="surface section"><h3>${title}</h3>${body}</section>`;
const foot=(...buttons)=>`<div class="foot">${buttons.join('')}</div>`;
const head=(title,sub)=>`<header class="page-head"><div><h1>${esc(title)}</h1><p class="sub">${esc(sub)}</p></div></header>`;
function detail(){
 const p=current();
 if(!p) return `<div class="page">${empty('box','Сборка не найдена','Возможно, она уже удалена.',btn('К библиотеке','left','home'))}</div>`;
 const overview=section(p.installed?'Сборка готова к игре':'Первый запуск',`<p>${p.installed?'Нажми «Играть», чтобы запустить эту сборку.':'Лаунчер скачает файлы Minecraft, Java и нужный загрузчик при первом запуске.'}</p>`
  +foot(btn('Проверить файлы','refresh','repair',p.id),btn('Журнал игры','file','log',p.id,'',!p.log)));
 const settings=`<div class="stack">${section('Параметры сборки',`<div class="fields">${field('Название',input('profile-name',p.name,'maxlength="80"'))}
   ${field('Память, МБ',input('profile-memory',p.memory,`type="number" placeholder="${esc(s.memory)} (по умолчанию)"`))}</div>`+foot(btn('Сохранить','check','edit',p.id,'primary')))}
   ${section('Файлы и перенос','<p>Создай копию или экспортируй сборку с её настройками.</p>'+foot(btn('Копировать','box','copy',p.id),btn('Экспорт ZIP','download','exportBuild',p.id)))}
   ${section('Удаление сборки','<p>Будут удалены файлы этой сборки и её локальные миры.</p>'+foot(btn('Удалить сборку','close','delete',p.id,'danger')))}</div>`;
 return `<section class="page"><div class="row instance-hero" data-build-context="${esc(p.id)}">${cover(p,'large')}<div class="detail-name"><h1>${esc(p.name)}</h1><p class="sub">${esc(p.edition)}</p></div>
 <div class="row detail-actions">${btn('Играть','triangle','play',p.id,'primary')}${btn('','more','buildMenu',p.id,'icon',false,'Действия со сборкой')}</div></div>
 <div class="tabs">${[['overview','Обзор'],['content','Контент'],['settings','Настройки']].map(([k,t])=>`<button type="button" ${attr('tab',k)} aria-current="${s.tab===k}">${t}<span class="tab-indicator" aria-hidden="true" ${s.tab===k?'':'hidden'}></span></button>`).join('')}</div>
 ${s.tab==='content'?content(p):s.tab==='settings'?settings:overview}</section>`;
}
function settings(){
 const recommended=s.recommendedMemory?`<small class="muted">Рекомендуемый объём для этого ПК — ${new Intl.NumberFormat('ru').format(s.recommendedMemory)} МБ.</small>`:'';
 return `<section class="page">${head('Настройки','Параметры по умолчанию для Minecraft Java Edition')}<div class="stack">
   ${section('Параметры игры',`<div class="fields">${field('Ник в игре',input('nickname',s.nickname,'maxlength="16"'))}
   ${field('Память по умолчанию, МБ',input('memory',s.memory,'type="number"')+recommended)}
   ${field('Java',`<div class="row">${input('java',s.java,'placeholder="Автоматический выбор"')}${btn('Выбрать','folder','pickJava')}</div>`,true)}</div>`
   +checkbox('reduced-motion','Уменьшить анимации интерфейса',s.reduceMotion)+foot(btn('Сохранить настройки','check','saveSettings',undefined,'primary')))}
   ${updateSettings()}
   ${section('Версии и файлы','<p>Обнови список доступных версий игры и мод-загрузчиков.</p>'+foot(btn('Обновить список','refresh','versions'),btn('Папка лаунчера','folder','folder')))}
   </div></section>`;
}
const checkbox=(id,label,state=false)=>`<label class="checkbox"><input id="${id}" type="checkbox" ${state?'checked':''}><span>${esc(label)}</span></label>`;
function updateStatus(u){
 if(!u.supported)return 'Автообновление доступно в версии, установленной через MinecraftLauncher-Setup.exe.';
 if(u.error)return u.error;
 return ({current:'Установлена последняя стабильная версия.',available:`Доступна версия ${u.version}.`,
  ready:`Версия ${u.version} скачана и проверена.`})[u.phase]||'Источник обновлений — стабильные релизы на GitHub.';
}
function updateSettings(){
 const u=s.launcherUpdate;if(!u)return '';
 return section('Обновления лаунчера',`<p>Установлена версия <strong>${esc(u.current)}</strong></p><p id="update-settings-status" class="update-settings-status">${esc(updateStatus(u))}</p>`
  +(u.supported?checkbox('auto-update','Проверять и устанавливать обновления при запуске',s.autoUpdate):'')
  +foot(u.supported?btn('Проверить обновления','refresh','checkUpdate'):'',btn('Релизы на GitHub','file','updateRelease','latest'),
        u.hasLog?btn('Журнал установки','list','updateLog'):''));
}
function bindUpdate(u){
 s.launcherUpdate=u;
 const status=$('#update-settings-status');if(status)status.textContent=updateStatus(u);
}
const sizeText=new Intl.NumberFormat('ru',{maximumFractionDigits:1});
function paintUpdate(run){
 const u=s.launcherUpdate, active=run.phase, installing=active==='installing', ready=active==='ready';
 $('#update-current').textContent=u.current;
 $('#update-target').hidden=!u.version;$('#update-version').textContent=u.version||'';
 const message=({checking:'Проверяю стабильные релизы на GitHub…',
  downloading:'Скачиваю установщик с GitHub. После загрузки проверю его SHA-256 и версию.',
  current:'Установлена последняя стабильная версия.',
  ready:'Файл скачан и проверен. Лаунчер закроется на время установки и откроется снова. Сборки и настройки сохранятся.'
   +(run.awaitConfirmation?' Установка начнётся только после нажатия кнопки.':''),
  installing:'Запускаю установщик. Лаунчер откроется снова после обновления.',
  error:run.error||u.error||'Не удалось проверить обновление.',retry:u.error})[active];
 if($('#update-message').textContent!==message)$('#update-message').textContent=message;
 const progress=$('#update-progress');progress.hidden=!['downloading','ready'].includes(active)||!u.total;
 if(!progress.hidden){
  const percent=Math.round(100*Math.min(u.received,u.total)/u.total);
  $('#update-bar').value=percent;
  const mb=bytes=>sizeText.format(bytes/1048576);
  $('#update-bytes').textContent=`${mb(u.received)} из ${mb(u.total)} МБ · ${percent} %`;
 }
 if(run.controls===active)return;
 run.controls=active;
 $('#update-release').innerHTML=btn(u.version?'Что изменилось на GitHub':'Релизы на GitHub','file','updateRelease',undefined,'ghost',installing);
 $('#update-actions').innerHTML=
  btn(ready||['checking','downloading','retry'].includes(active)?(run.startup?'Запустить без обновления':'Закрыть без установки'):'Закрыть',null,'skipUpdate',undefined,ready?'':'primary',installing)
  +(ready?btn('Установить и перезапустить','download','installUpdate',undefined,'primary'):'');
 if(ready&&run.startup&&!run.awaitConfirmation){
  const counter=document.createElement('span');counter.id='update-countdown';counter.className='muted';
  $('#update-actions').prepend(counter);
 }
 if(!installing)$('[data-do=skipUpdate]',updateDialog).focus({preventScroll:true});
}
function closeUpdate(run){
 if(updateRun!==run)return;
 updateRun=null;clearTimeout(run.poll);clearTimeout(run.deadline);clearInterval(run.countdown);
 updateDialog.close();
}
function skipUpdate(){
 const run=updateRun;if(!run||run.phase==='installing')return;
 closeUpdate(run);
 if(['checking','downloading'].includes(run.phase))rpc('update_cancel').catch(()=>{});
}
function updateCountdown(run){
 const until=performance.now()+5000;
 const tick=()=>{
  if(updateRun!==run)return;
  const seconds=Math.max(0,Math.ceil((until-performance.now())/1000));
  if(!seconds){installUpdate();return;}
  $('#update-countdown').textContent=`Автоустановка через ${seconds} с`;
 };
 tick();run.countdown=setInterval(tick,200);
}
async function installUpdate(){
 const run=updateRun;if(run?.phase!=='ready')return;
 clearInterval(run.countdown);run.phase='installing';paintUpdate(run);
 try{await rpc('update_install');}catch(error){run.phase='error';run.error=error.message;paintUpdate(run);}
}
async function updateFlow(startup=false){
 if(updateRun||dialog.open||!s.launcherUpdate?.supported)return;
 const run={startup,phase:'checking'};updateRun=run;
 $('#update-symbol').innerHTML=ico('download');updateDialog.showModal();paintUpdate(run);
 if(startup)run.deadline=setTimeout(()=>{
  if(updateRun!==run||run.phase!=='checking')return;
  bindUpdate({...s.launcherUpdate,phase:'error',error:'GitHub не ответил вовремя. Повтори проверку в настройках.'});
  skipUpdate();notify(s.launcherUpdate.error,true);
 },8500);
 const poll=async()=>{
  if(updateRun!==run||run.phase!=='downloading')return;
  try{
   const u=await rpc('update_status');
   if(updateRun===run&&run.phase==='downloading'&&u.phase==='downloading'){bindUpdate(u);paintUpdate(run);}
  }catch{}
  if(updateRun===run&&run.phase==='downloading')run.poll=setTimeout(poll,400);
 };
 try{
  let u=await rpc('update_check');if(updateRun!==run)return;
  clearTimeout(run.deadline);bindUpdate(u);
  if(u.phase==='available'||u.phase==='retry'&&!startup){
   run.phase='downloading';paintUpdate(run);run.poll=setTimeout(poll,200);
   u=await rpc('update_download');if(updateRun!==run)return;
   clearTimeout(run.poll);bindUpdate(u);
  }
  run.phase=u.phase;
 }catch(error){
  if(updateRun!==run)return;
  clearTimeout(run.deadline);clearTimeout(run.poll);
  run.phase='error';run.error=error.message;bindUpdate({...s.launcherUpdate,phase:'error',error:run.error});
 }
 if(startup&&run.phase!=='ready'){
  closeUpdate(run);
  if(s.launcherUpdate.error)notify(s.launcherUpdate.error,run.phase==='error');
  return;
 }
 paintUpdate(run);if(startup&&run.phase==='ready'&&!run.awaitConfirmation)updateCountdown(run);
}
updateDialog.addEventListener('cancel',e=>{e.preventDefault();skipUpdate();});
function showUpdateRelease(key){
 const run=updateRun;
 if(run?.startup&&['downloading','ready'].includes(run.phase)){
  run.awaitConfirmation=true;clearInterval(run.countdown);$('#update-countdown')?.remove();paintUpdate(run);
 }
 return rpc('update_release',{latest:key==='latest'});
}
const skinModels=[['default','Обычные руки'],['slim','Тонкие руки']];
const getLook=id=>s.appearance?.looks?.find(look=>look.id===id);
const motionQuery=matchMedia('(prefers-reduced-motion: reduce)');
const motionAllowed=()=>!s.reduceMotion&&!motionQuery.matches;
function walkControl(){
 const moving=motionAllowed()&&s.walking;
 return `<button type="button" class="btn compact walk-control" ${attr('skinWalk')} aria-pressed="${moving}" ${motionAllowed()?'':'disabled'}
  title="${motionAllowed()?(moving?'Поставить ходьбу на паузу':'Включить ходьбу'):'Анимации отключены в настройках'}">${ico(moving?'pause':'walk')}<span>${moving?'Пауза':'Ходьба'}</span></button>`;
}
function avatarViewport(id,look){
 const thumb=media(look?.thumbnail);
 return `<div id="${id}" class="avatar-viewport" tabindex="0" role="region" aria-label="Вращаемая модель персонажа Minecraft" aria-describedby="${id}-hint">
  ${thumb?`<img class="voxel-placeholder" src="${esc(thumb)}" alt="" draggable="false">`:''}</div>`;
}
function skinInfo(look){
 if(!look)return '';
 const active=look.id===s.appearance.active;
 return `<div class="look-label"><span class="kicker">${active?'Активный образ':'Предпросмотр'}</span><h2>${esc(look.name)}</h2>
  <p>${look.model==='slim'?'Тонкие руки':'Обычные руки'}${look.cape?' · С плащом':''}</p></div>
  ${btn('Применить','check','skinEquip',look.id,'primary equip-look')}
  ${look.custom?`<div class="look-actions">${btn('Редактировать','sliders','skinEdit',look.id,'compact')}${btn(look.cape?'Заменить плащ':'Добавить плащ','shirt','skinCape',look.id,'compact')}
   ${look.cape?btn('Убрать плащ','close','skinNoCape',look.id,'compact'):''}${active?'':btn('Удалить','trash','skinDelete',look.id,'compact danger')}</div>`:
   `<div class="look-actions">${btn('Сохранить как свой','plus','skinCopy',look.id,'compact')}</div>`}`;
}
function skinCard(look){
 const img=media(look.thumbnail),active=look.id===s.appearance.active;
 return `<button type="button" class="skin-tile${active?' current-look':''}" ${attr('skinPreview',look.id)} aria-pressed="${s.look===look.id}" title="${esc(look.name)}">
  <span class="skin-art">${img?`<img src="${esc(img)}" alt="" loading="lazy" decoding="async" draggable="false">`:ico('shirt')}
  ${active?`<span class="skin-equipped" aria-label="Активный скин" title="Активный скин">${ico('check')}</span>`:''}</span>
  <span class="skin-tile-name truncate">${esc(look.name)}</span></button>`;
}
function skins(){
 const a=s.appearance;
 if(!a)return `<section class="page">${head('Персонаж','Скины и плащи')}${loading()}</section>`;
 const custom=a.looks.filter(x=>x.custom), defaults=a.looks.filter(x=>!x.custom);
 return `<section class="page skin-page">${head('Персонаж','Выбирай скины и собирай образы для '+s.nickname)}
 <div class="skin-layout"><section class="surface skin-stage" aria-label="Предпросмотр скина">
  <div class="skin-scene"><div class="skin-stage-top"><span class="skin-nickname truncate">${esc(s.nickname)}</span><div class="row avatar-tools">
   <span id="walk-slot">${walkControl()}</span>${btn('','refresh','resetAvatar',undefined,'icon ghost',false,'Сбросить вид')}</div></div>
   ${avatarViewport('avatar',getLook(s.look))}<p id="avatar-hint">Перетаскивай или используй стрелки · Масштаб колёсиком</p></div>
  <div id="skin-info" class="skin-info">${skinInfo(getLook(s.look))}</div>
  ${!a.shared&&selected()?`<div class="skin-build">${checkbox('avatar-enabled','Использовать в выбранной сборке',a.enabled)}</div>`:''}
 </section><div class="skin-shelves"><section class="skin-shelf" aria-labelledby="saved-skins-title">
  <div class="shelf-title"><div><h2 id="saved-skins-title">Мои скины</h2><p>Выбери карточку, чтобы примерить скин, или добавь свой PNG.</p></div><span class="skin-count">${custom.length}</span></div>
  <div class="skin-grid"><button type="button" class="skin-tile skin-add" ${attr('skinAdd')} data-lock aria-label="Добавить скин" ${locked()?'disabled':''}>
   <span class="skin-art"><span class="skin-add-symbol">${ico('plus')}</span><small>PNG · 64×64 или 64×32</small></span><span class="skin-tile-name">Добавить скин</span></button>${custom.map(skinCard).join('')}</div>
 </section><section class="skin-shelf" aria-labelledby="default-skins-title">
  <div class="shelf-title"><div><h2 id="default-skins-title">Стандартные скины</h2><p>${defaults.length<=1?'Другие стандартные скины появятся после установки Minecraft.':'Готовые образы из установленного Minecraft.'}</p></div></div>
  <div class="skin-grid">${defaults.map(skinCard).join('')}</div>
 </section></div></div></section>`;
}
function render(animate=false){
 closeSelect();
 if(stageAvatar){s.avatar=stageAvatar.pose;stageAvatar.dispose();stageAvatar=null;}
 const y=main.scrollTop;chrome();
 if(s.route==='home')rightPane();
 $('#workspace').classList.toggle('full',s.route!=='home');side.hidden=s.route!=='home';
 main.classList.toggle('catalog-view',s.route==='discover');
 main.innerHTML=({home,discover,detail,settings,skins})[s.route](); main.scrollTop=y;
 watchCatalogEnd();
 mountSelects(main);
 if(animate)main.firstElementChild?.classList.add('page-enter');
 if(s.route==='skins'&&$('#avatar')){
  stageAvatar=new AvatarView($('#avatar'),s.avatar);stageAvatar.walk(motionAllowed()&&s.walking);
  previewLook(stageAvatar,s.look);
 }
}
async function switchBuildTab(key){
 const changed=s.tab!==key;
 const previous=$('.tabs button[aria-current=true] .tab-indicator',main)?.getBoundingClientRect();
 const keepFocus=Boolean(document.activeElement?.closest('.tabs'));
 s.tab=key;render();
 const active=$('.tabs button[aria-current=true]',main);
 if(keepFocus)active?.focus({preventScroll:true});
 if(changed){
  main.firstElementChild?.classList.add('tab-enter');
  const marker=active&&$('.tab-indicator',active);
  const next=marker?.getBoundingClientRect();
  if(motionAllowed()&&previous?.width&&next?.width){
   marker.animate([
    {transform:`translateX(${previous.left-next.left}px) scaleX(${previous.width/next.width})`},
    {transform:'none'},
   ],{duration:225,easing:'cubic-bezier(.16, 1, .3, 1)'});
  }
 }
 if(key==='content')await reloadMods();
}
async function navigate(route,id=null,push=true){
 if(route==='detail'&&!by(id)){route='home';id=null;}
 const changed=s.route!==route||s.detail!==id;
 if(changed)s.modConflictJump=null;
 if(changed&&s.route==='discover')cancelSearch();
 if(push&&changed){history=[...history.slice(0,index+1),[route,id]];index++;}
 if(route==='detail'&&s.detail!==id){
  s.tab='overview';s.mods=null;s.modUndo=null;s.modNames.clear();s.modQuery='';s.selected=id;
 }
 if(changed){main.scrollTop=0;closeMenu();}Object.assign(s,{route,detail:id});render(changed);main.focus({preventScroll:true});
 if(route==='discover') await catalogLoad();
 if(route==='skins') await reloadAppearance();
}
let modRequest=0;
function paintModRows(){
 const results=$('#mod-results');
 if(results){results.innerHTML=modRows();syncModSelection();}
}
function setModConflictJump(jump){
 s.modConflictJump=jump;
 const banner=$('#mod-conflict-jump');
 if(banner)banner.innerHTML=modConflictBanner();
 paintModRows();
}
async function showConflictMod(identifier,file,back){
 if(s.detail!==identifier||s.tab!=='content')return;
 closeModal(true);
 const jump={file,back,query:s.modQuery};
 s.modQuery='';
 const input=$('#mod-search');if(input)input.value='';
 setModConflictJump(jump);
 await reloadMods();
 if(s.modConflictJump!==jump)return;
 const row=$('[data-conflict-target]',main);
 if(!row){notify(`Файл «${file}» больше не найден в сборке.`,true);return;}
 row.scrollIntoView({block:'center',behavior:'instant'});row.focus({preventScroll:true});
}
function returnModUpdates(){
 const jump=s.modConflictJump;
 if(!jump)return;
 if(!s.modQuery&&jump.query){s.modQuery=jump.query;const input=$('#mod-search');if(input)input.value=s.modQuery;}
 setModConflictJump(null);jump.back();
}
function syncModSelection(){
 const count=$('#mod-count'),button=$('[data-do=exportMods]');
 if(count)count.textContent=`Отмечено: ${s.modNames.size}`;
 if(button)button.disabled=locked()||!s.modNames.size;
}
async function reloadMods(){
 const id=s.detail;if(!id||by(id)?.loader==='vanilla')return;
 const request=++modRequest;
 const response=await rpc('mods',{identifier:id,include_undo:true});
 if(s.detail!==id||request!==modRequest) return;
 const mods=Array.isArray(response)?response:response.mods;
 s.modUndo=response.undo||null;
 s.mods=mods;s.modNames=new Set(mods.filter(x=>s.modNames.has(x.file)).map(x=>x.file));
 paintModRows();
 const undo=$('#mod-undo');if(undo)undo.innerHTML=modUndoAction();
}
let appearanceRequest=0;
async function reloadAppearance(preferred){
 const request=++appearanceRequest;
 const data=await rpc('appearance',{identifier:s.selected});
 if(s.route!=='skins'||request!==appearanceRequest)return;
 s.appearance=data;s.look=getLook(preferred)?.id||data.active||data.looks[0]?.id;textureCache.clear();render();
}
let stageAvatar,editorAvatar;
const textureCache=new Map();
async function previewLook(view,look,model){
 if(!view||!look)return;
 const key=JSON.stringify([look,model]),request=Symbol();view.request=request;
 if(!textureCache.has(key)){
  if(textureCache.size>=16)textureCache.delete(textureCache.keys().next().value);
  textureCache.set(key,rpc('avatar_textures',{look,model}));
 }
 const task=textureCache.get(key);
 try{
  const {skin,cape,slim,legacy}=await task,source=media(skin);
  if(!source)throw Error('Не удалось открыть текстуру скина.');
  if(!view.controller.signal.aborted&&view.request===request)view.load({skin:source,cape:media(cape),slim,legacy});
 }catch(error){
  if(textureCache.get(key)===task)textureCache.delete(key);
  if(!view.controller.signal.aborted&&view.request===request)reportError(error);
 }
}
function showLook(id){
 const look=getLook(id);
 if(!look||id===s.look)return;
 s.look=id;
 for(const card of main.querySelectorAll('[data-do=skinPreview]'))card.setAttribute('aria-pressed',String(card.dataset.key===id));
 $('#skin-info').innerHTML=skinInfo(look);previewLook(stageAvatar,id);
}
async function addLook(path){
 const id=await rpc('skin_add',{path});
 await reloadAppearance(id);notify('Скин добавлен в коллекцию.');
}
function editLook(id){
 const look=getLook(id);
 if(!look?.custom)return;
 modal('Редактировать скин',`<div class="skin-editor"><div class="skin-editor-scene">${avatarViewport('skin-edit-preview',look)}<p class="muted" id="skin-edit-preview-hint">Поверни модель, чтобы рассмотреть детали.</p></div>
  <div class="skin-editor-fields">${field('Название',input('skin-name',look.name,'required maxlength="64"'))}
  ${field('Модель рук',select('skin-model',skinModels,look.model))}<p class="muted">Чтобы обновить образ в игре, нажми «Применить» после сохранения.</p></div></div>`,{
  icon:'shirt',label:'Сохранить',wide:true,submit:async()=>{
   await rpc('skin_edit',{look:id,name:val('skin-name'),model:val('skin-model')});closeModal(true);await reloadAppearance(id);
  }});
 const model=$('#skin-model');editorAvatar=new AvatarView($('#skin-edit-preview'));
 const draw=()=>previewLook(editorAvatar,id,model.value);
 model.addEventListener('change',draw);draw();
}
const val=id=>$('#'+id)?.value;
const checked=id=>Boolean($('#'+id)?.checked);
const lines=items=>`<ul class="lines">${items.map(text=>`<li>${esc(text)}</li>`).join('')}</ul>`;
function modal(title,body,{label='Готово',cancelLabel='Отмена',submit,cancel,wide=false,danger=false,icon,eyebrow,inlineErrors=false,footerExtra=''}={}){
 closeMenu();
 if(dialog.open) closeModal();
 cancelModal=cancel;dialog.classList.toggle('wide',wide);
 dialog.classList.toggle('dialog-danger',danger);
 dialog.innerHTML=`<form novalidate><header class="modal-head">
 <span class="dialog-symbol">${ico(icon||(danger?'warning':submit?'cube':'file'))}</span>
 <div class="modal-title-wrap">${eyebrow?`<span class="dialog-eyebrow">${esc(eyebrow)}</span>`:''}<h2 id="modal-title">${esc(title)}</h2></div>
 ${btn('','close','dismiss',undefined,'icon ghost dialog-close',false,'Закрыть')}</header>
 <div class="modal-body">${body}</div><footer class="modal-footer">${footerExtra}<span class="operation-note muted" role="status" hidden></span>
 ${submit?btn(cancelLabel,'','dismiss',undefined,'ghost'):''}<button type="button" class="btn cancel-job" ${attr('cancelJob')} data-cancel-job hidden>Отменить</button>
 <button type="${submit?'submit':'button'}" class="btn ${danger?'danger solid':'primary'}" ${submit?'':attr('dismiss')}>${esc(label)}</button></footer></form>`;
 if(submit) $('form',dialog).addEventListener('submit',async e=>{
  e.preventDefault();if(dialog.dataset.submitting)return;
  const invalid=e.currentTarget.querySelector(':invalid');
  if(invalid){
   const label=invalid.labels?.[0]?.firstElementChild?.textContent;
   dialog.dataset.operationResult=label?`Проверь поле «${label}».`:'Заполни обязательные поля.';
   paintCancel();invalid.focus();return;
  }
  const button=$('button[type=submit]',dialog);button.disabled=true;dialog.dataset.submitting='true';
  delete dialog.dataset.operationResult;
  const dismiss=[...dialog.querySelectorAll('[data-do=dismiss]')];dismiss.forEach(x=>{x.disabled=true;});paintCancel();
  try{await submit();}catch(err){
   if((err.cancelled||inlineErrors)&&button.isConnected)dialog.dataset.operationResult=err.message;
   else reportError(err);
  }finally{
   button.disabled=false;dismiss.forEach(x=>{x.disabled=false;});
   if(button.isConnected){delete dialog.dataset.submitting;paintCancel();}
  }
 });
 dialog.showModal();
 mountSelects(dialog);
 if(danger) $('.modal-footer [data-do=dismiss]',dialog)?.focus({preventScroll:true});
}
function closeModal(confirmed=false){
 if(!dialog.open)return;
 closeSelect();
 editorAvatar?.dispose();editorAvatar=null;
 const cancel=cancelModal;cancelModal=null;dialog.close();if(cancel&&!confirmed) cancel();
 delete dialog.dataset.submitting;delete dialog.dataset.operationResult;paintCancel();
}
const pickerConfig={
 build_import:['Импорт сборки','Архив ZIP или модпак (.mrpack)'],
 build_export:['Сохранить сборку','Архив ZIP'],
 mod_import:['Добавить моды','JAR, ZIP, RAR или 7z'],
 mod_export:['Сохранить моды','Архив ZIP'],
 texture:['Выбрать текстуру','Изображение PNG'],
 java:['Выбрать Java','Исполняемый файл java.exe или javaw.exe'],
};
function pickFiles(purpose,{filename='',initial}={}){
 return new Promise(resolve=>{
  const [title,format]=pickerConfig[purpose],saving=purpose.endsWith('_export'),multiple=purpose==='mod_import';
  let page=null,picked=new Set(),places=[],replaceTarget=null,serial=0,limit=120;
  const done=choice=>{closeModal(true);resolve(choice);};
  modal(title,`<div class="file-picker">
     <div class="picker-path"><button type="button" class="btn icon" id="file-up" aria-label="Папка выше" title="Папка выше">${ico('up')}</button>
      <input id="file-address" aria-label="Путь к папке" placeholder="Путь к папке">
      <button type="button" class="btn icon" id="file-go" aria-label="Перейти к папке" title="Перейти к папке">${ico('right')}</button>
     </div>
    <aside class="picker-places" aria-label="Расположения"></aside>
    <div class="picker-main">
     ${search('file-filter','Фильтр по названию','')}
     <div id="file-list" class="picker-list" aria-label="Файлы и папки">${loading()}</div>
     ${saving?field('Имя архива',input('file-name',filename,'required maxlength="200"')):`<small class="muted" id="file-selected"></small>`}
     <p id="file-notice" class="picker-notice" role="status" hidden></p>
    </div></div>`,{
    label:saving?'Сохранить':'Открыть',icon:saving?'download':'folder',eyebrow:format,wide:true,
    cancel:()=>resolve(null),
    submit:async()=>{
     if(!page)return;
     if(!saving){if(picked.size)done({paths:[...picked]});return;}
     const target=await rpc('file_target',{purpose,path:page.path,filename:val('file-name')});
     if(target.exists&&replaceTarget!==target.path){
      replaceTarget=target.path;notice('Файл с таким именем уже есть. Подтверди замену или укажи другое имя.');
      submit.textContent='Подтвердить замену';return;
     }
     done({paths:[target.path],overwrite:target.exists&&replaceTarget===target.path});
    }});
  const panel=$('.file-picker',dialog),list=$('#file-list',panel),address=$('#file-address',panel),
    filter=$('#file-filter',panel),up=$('#file-up',panel),submit=$('button[type=submit]',dialog);
  const notice=message=>{const el=$('#file-notice',panel);el.hidden=!message;el.textContent=message||'';};
  const resetReplace=()=>{replaceTarget=null;submit.textContent=saving?'Сохранить':'Открыть';notice('');};
  function draw(){
   if(!page)return;
   const needle=fold(filter.value.trim()),entries=page.entries.filter(item=>fold(item.name).includes(needle));
   list.innerHTML=entries.slice(0,limit).map(item=>`<button type="button" class="picker-row" data-path="${esc(item.path)}"
    aria-pressed="${picked.has(item.path)}">${ico(item.folder?'folder':'file')}<span>${esc(item.name)}</span>${item.folder?ico('right'):''}</button>`).join('')
    +(entries.length>limit?'<button type="button" class="btn ghost picker-more">Показать ещё</button>':'')
    +(!entries.length?'<p class="picker-empty muted">Подходящих файлов и папок нет.</p>':'');
   const status=$('#file-selected',panel);
   if(status)status.textContent=picked.size?`Выбрано файлов: ${picked.size}`:(multiple?'Можно выбрать несколько файлов.':format);
   submit.disabled=(!saving&&!picked.size)||Boolean(dialog.dataset.submitting);
  }
  async function go(path,fallback=false){
   const request=++serial;
   try{
    const result=await rpc('file_browse',{purpose,path});
    if(!panel.isConnected||request!==serial)return;
    page=result;picked.clear();filter.value='';address.value=page.path;up.disabled=!page.parent;limit=120;
    resetReplace();draw();list.scrollTop=0;paintPlaces();
   }catch(error){
    if(!panel.isConnected||request!==serial)return;
    if(fallback){go();return;}
    if(!page)list.textContent='Папку не удалось открыть.';
    notice(error.message);
   }
  }
  function paintPlaces(){
   const root=$('.picker-places',panel);
   root.innerHTML=places.map(item=>`<button type="button" class="picker-place" data-path="${esc(item.path)}" aria-pressed="${page?.path===item.path}">${ico('folder')}<span>${esc(item.name)}</span></button>`).join('');
  }
  function selectFile(item,row){
   if(item.folder){go(item.path);return;}
   if(saving){$('#file-name',panel).value=item.name;resetReplace();picked=new Set([item.path]);}
   else if(multiple){if(picked.has(item.path))picked.delete(item.path);else picked.add(item.path);}
   else picked=new Set([item.path]);
   for(const option of list.querySelectorAll('.picker-row'))option.setAttribute('aria-pressed',String(picked.has(option.dataset.path)));
   const status=$('#file-selected',panel);
   if(status)status.textContent=picked.size===1&&!multiple?item.name:`Выбрано файлов: ${picked.size}`;
   submit.disabled=!saving&&!picked.size;
   row.focus({preventScroll:true});
  }
  panel.addEventListener('click',event=>{
   const row=event.target.closest('.picker-row,.picker-place');
   if(row?.classList.contains('picker-place'))go(row.dataset.path);
   else if(row&&page){const item=page.entries.find(entry=>entry.path===row.dataset.path);if(item)selectFile(item,row);}
   else if(event.target.closest('.picker-more')){limit+=120;draw();}
  });
  list.addEventListener('dblclick',event=>{
   const row=event.target.closest('.picker-row');
   if(row&&!saving&&!multiple&&picked.has(row.dataset.path))done({paths:[row.dataset.path]});
  });
  up.addEventListener('click',()=>{if(page?.parent)go(page.parent);});
  $('#file-go',panel).addEventListener('click',()=>go(address.value));
  address.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();go(address.value);}});
  filter.addEventListener('input',()=>{limit=120;draw();});
  $('#file-name',panel)?.addEventListener('input',resetReplace);
  submit.disabled=true;
  rpc('file_places').then(result=>{if(panel.isConnected){places=result;paintPlaces();}}).catch(()=>{});
  go(initial,Boolean(initial));
 });
}
dialog.addEventListener('cancel',e=>{
 e.preventDefault();
 if(dialog.dataset.submitting){if(s.activity.operation&&!s.activity.cancelling)handle('cancelJob',s.activity.operation);}
 else closeModal();
});
function versionsSummary(changes){
 return `<ul class="mod-update-summary">${changes.map(change=>`<li><strong>${esc(change.title)}</strong><span>${esc(change.old)} → ${esc(change.new)}${change.enabled?'':' · останется отключённым'}</span></li>`).join('')}</ul>`;
}
async function confirmPlan(d,done,back){
 if(!d)return;
 const entries=(d.entries||[]).map((e,i)=>{
  const statuses={ok:'Добавить',warn:'Всё равно добавить',conflict:'Заменить файл',skip:'Пропустить',block:'Заблокировано'};
  return `<div class="pick-row"><strong>${esc(e.name)}</strong>${e.reason?`<small class="muted">${esc(e.reason)}</small>`:''}
  ${['ok','warn','conflict'].includes(e.state)?checkbox('import-choice-'+i,statuses[e.state],e.state==='ok'):`<small>${esc(statuses[e.state])}</small>`}</div>`;
 }).join('');
 const versions=d.modUpdates?versionsSummary(d.modUpdates):d.modVersion?`<div class="update-versions mod-version-summary"><div><span>Текущая версия</span><strong>${esc(d.modVersion.old)}</strong></div><div><span>Выбранная версия</span><strong>${esc(d.modVersion.new)}</strong></div></div>`:'';
 modal(d.title,versions+(d.name?field('Название сборки',input('import-name',d.name,'required maxlength="80"')):'')+(d.lines?.length?lines(d.lines):'')+entries,{
   label:d.label,wide:Boolean(d.entries||d.modUpdates),icon:d.entries?'upload':'download',eyebrow:d.entries?'Локальные файлы':'Проверка перед установкой',
   cancelLabel:back?'К выбору модов':'Отмена',
   cancel:()=>rpc('cancel',{token:d.token}).catch(()=>{}).then(()=>back?.()),
  submit:async()=>{
   const args={token:d.token,values:{name:val('import-name'),selected:(d.entries||[]).map((_,i)=>checked('import-choice-'+i))}};
    if(d.modVersion||d.modUpdates){
    let result;
    try{result=await rpc('commit',args);}catch(error){closeModal(true);reportError(error);return;}
    closeModal(true);if(done)await done(result);return;
   }
   closeModal(true);const result=await rpc('commit',args);if(done)await done(result);
  }});
}
async function switchModVersion(project){
 const profile=current();if(!profile)return;
 const filename=s.mods?.find(m=>m.project===project&&m.versioned)?.file;
 if(!filename)return;
 const identifier=profile.id,d=await rpc('mod_versions',{identifier,project});
 if(s.detail!==identifier||s.tab!=='content'||dialog.open)return;
 const versions=d.versions.filter(v=>v.id!==d.currentId);
 if(!versions.length){modal(d.title,'<p class="modal-lead">Других совместимых версий пока нет.</p>',{icon:'refresh',eyebrow:profile.name});return;}
 modal('Сменить версию мода',`<div class="mod-picker-identity"><h3>${esc(d.title)}</h3><p class="muted">Установленная версия <strong>${esc(d.current)}</strong></p></div>
  <div id="mod-version-picker"></div>${checkbox('mod-version-tests','Показывать тестовые версии')}
   <div id="mod-version-notes" class="mod-version-notes rich-copy muted"></div>`,{
   icon:'refresh',eyebrow:`${profile.name} · ${profile.edition}`,label:'Проверить изменения',inlineErrors:true,
   submit:async()=>{
    const version=val('mod-version');
    picker.inert=true;tests.disabled=true;closeSelect();
    let plan;
    try{plan=await rpc('mod_version_plan',{identifier,project,version});}
    finally{picker.inert=false;tests.disabled=false;}
    await confirmPlan(plan,async()=>{if(s.detail===identifier)await reloadMods();notify('Версия мода изменена. Откат доступен во вкладке «Контент».');});
   },
  });
 const labels={release:'',beta:' · Бета',alpha:' · Альфа'};
 const picker=$('#mod-version-picker'),tests=$('#mod-version-tests'),notes=$('#mod-version-notes');
 const updateNotes=()=>{
  const choice=versions.find(v=>v.id===val('mod-version'));
   if(choice?.notes) showModText(notes,choice.notes,project);
   else notes.textContent=choice?'Автор не добавил описание изменений.':'Нет других стабильных версий. Можно показать тестовые.';
  delete dialog.dataset.operationResult;paintCancel();
 };
 const draw=()=>{
  closeSelect();
  const shown=versions.filter(v=>tests.checked||v.channel==='release'),previous=val('mod-version');
  picker.innerHTML=shown.length?field('Версия для установки',select('mod-version',shown.map(v=>[v.id,`${v.version}${labels[v.channel]||''}${v.date?' · '+v.date:''}`]),previous,'Версия для установки')):'';
  $('button[type=submit]',dialog).disabled=!shown.length;
  mountSelects(picker);updateNotes();
 };
 picker.addEventListener('change',updateNotes);
 tests.addEventListener('change',draw);draw();
}
async function bulkModUpdates(identifier){
 const profile=by(identifier);if(!profile)return;
 if(s.modConflictJump)setModConflictJump(null);
 const data=await rpc('mod_updates',{identifier});
 if(s.detail!==identifier||s.tab!=='content'||dialog.open)return;
 if(data.sources?.changed)await reloadMods();
 if(s.detail!==identifier||s.tab!=='content'||dialog.open)return;
 const scan=data.token, cache=new Map(), betaApprovals=new Map();
 const rows=data.updates;
 const choices=rows.map(row=>({selected:true,id:row.choices[0].id}));
 let checking=false,queued=null,delay,serial=0;
 const selectedVersions=()=>Object.fromEntries(rows.flatMap((row,i)=>choices[i].selected?[[row.project,choices[i].id]]:[]));
 const betaTokens=selected=>[...betaApprovals.values()].filter(offer=>selected[offer.project]===offer.version).map(offer=>offer.token);
 function updateArgs(selected){
  const test_dependencies=betaTokens(selected);
  return {identifier,scan,selected,...(test_dependencies.length?{test_dependencies}:{})};
 }
 const recognized=data.sources?.linked?.length||0;
 const noticeLines=[recognized?`Связь с каталогом найдена для файлов: ${recognized}.`:'',
  data.sources?.duplicates?'Моды с несколькими файлами одной записи каталога пропущены. Убери дубликаты перед обновлением.':'',
  data.sources?.incompatible?'Некоторые файлы из каталога не подходят версии Minecraft или загрузчику сборки.':'',
  data.sources?.error?'Не все локальные файлы удалось проверить. '+data.sources.error:'',
  data.local?`Файлов без связи с каталогом: ${data.local}. Они остаются без изменений.`:''].filter(Boolean);
 const notices=noticeLines.map(message=>`<p class="muted">${esc(message)}</p>`).join('')+
  (data.unavailable.length?`<details class="mod-update-skipped"><summary>Не удалось сравнить версии · ${data.unavailable.length}</summary><p>${esc(data.unavailable.join(', '))}</p></details>`:'');
 function useRepair(repair){
  const i=rows.findIndex(row=>row.project===repair.project);
  if(repair.keep){if(i>=0)choices[i].selected=false;}
  else if(i<0){rows.push(repair.row);choices.push({selected:true,id:repair.version});}
  else{rows[i]=repair.row;choices[i]={selected:true,id:repair.version};}
  closeModal(true);show();
  const target=rows.findIndex(row=>row.project===repair.project);
  if(target>=0)$(`#mod-update-${target}`,dialog)?.focus();
 }
 function enqueue(panel,submit){
  clearTimeout(delay);
  const request=++serial;
  const selected=selectedVersions();
  if(submit)submit.disabled=true;
  panel.hidden=false;panel.dataset.state='checking';
  $('.bulk-preflight-copy',panel).textContent=Object.keys(selected).length?'Проверяю совместимость выбранных версий…':'Проверяю установленные версии…';
  $('.bulk-conflict-actions',panel).replaceChildren();
  delay=setTimeout(()=>{queued={request,panel,submit,selected};drain();},120);
 }
 async function drain(){
  if(checking||!queued)return;
  checking=true;
  try{
   while(queued){
    const {request,panel,submit,selected}=queued;queued=null;
    if(request!==serial||!panel.isConnected||!dialog.open)continue;
    let result;
    try{result=await rpc('mod_updates_preflight',updateArgs(selected));}
    catch(error){result={problem:error.message};}
    if(request!==serial||!panel.isConnected||!dialog.open)continue;
    const count=Object.keys(selected).length;
    panel.dataset.state=result.problem?'conflict':'ready';
    const dependency=result.details;
    const conflict=dependency?`<div class="bulk-conflict-columns"><div><small>Мод</small><strong>${esc(dependency.dependent)}</strong>
      <span>Версия ${esc(dependency.dependentVersion)}</span></div><div><small>Зависимость</small><strong>${esc(dependency.dependency)}</strong>
      <span>В каталоге закреплена ${esc(dependency.required)}</span><span>Выбрана ${esc(dependency.selected)}</span></div></div>`:
     `<strong>${esc(result.problem)}</strong>`;
     const checks=result.fabricChecks||[], betas=result.testDependencies||[];
     const keep=result.keep;
    panel.hidden=!rows.length&&!result.problem&&!checks.length;
     $('.bulk-preflight-copy',panel).innerHTML=result.problem?conflict+(result.hint?`<small>${esc(result.hint)}</small>`:'')+
      (result.targetFile?`<small class="bulk-conflict-file">Файл в сборке <code>${esc(result.targetFile)}</code></small>`:'')+
      (keep?`<small>Можно оставить «${esc(keep.title)}» на версии ${esc(keep.version)}.</small>`:''):
     (count?'По проверенным правилам конфликтов не найдено.':rows.length?'Нет выбранных изменений.':'')+
     checks.map(line=>`<small>${esc(line)}</small>`).join('')+
     betas.map(line=>`<small class="bulk-beta-note">Разрешённая бета-зависимость · ${esc(line)}</small>`).join('');
     if(result.problem||betaTokens(selected).length){
      const actions=$('.bulk-conflict-actions',panel);
      const addAction=(label,action,title)=>{
       const button=document.createElement('button');button.type='button';button.className='btn compact';button.textContent=label;
       if(title)button.title=title;
       button.addEventListener('click',action);actions.append(button);
      };
      if(result.beta){
       const offer=result.beta;
       addAction(`Разрешить бету ${offer.title} ${offer.number}`,()=>{
        betaApprovals.set(offer.token,offer);
        enqueue(panel,submit);$('.bulk-preflight-copy',panel).focus({preventScroll:true});
       });
      }
      if(result.repair&&!result.repair.keep)addAction(result.repair.label,()=>useRepair(result.repair));
      const keepIndex=keep?rows.findIndex(row=>row.project===keep.project):-1;
      if(keepIndex>=0&&choices[keepIndex].selected){
       addAction('Оставить текущую версию',()=>{
        const toggle=$(`#mod-update-${keepIndex}`,dialog);
        toggle.checked=false;toggle.dispatchEvent(new Event('change'));
        toggle.focus({preventScroll:true});
       },`${keep.title} · ${keep.version}`);
      }else if(result.repair?.keep&&Object.hasOwn(selected,result.repair.project)){
       addAction(result.repair.label,()=>useRepair(result.repair));
      }
      if(result.targetFile)addAction('Показать мод в сборке',()=>showConflictMod(identifier,result.targetFile,show).catch(reportError));
      if(!result.problem&&betas.length)addAction('Отозвать разрешение на беты',()=>{
       betaApprovals.clear();enqueue(panel,submit);$('.bulk-preflight-copy',panel).focus({preventScroll:true});
      });
     }
    if(submit)submit.disabled=Boolean(result.problem)||!count;
   }
  }finally{checking=false;}
 }
 function show(){
  if(s.detail!==identifier||s.tab!=='content'||dialog.open)return;
  const items=rows.map((row,i)=>`<article class="mod-update-card" data-update-index="${i}">
    <div class="mod-update-identity">${checkbox('mod-update-'+i,row.title,choices[i].selected)}
    <small class="muted">Установлена версия ${esc(row.current)}${row.enabled?'':' · мод отключён'}</small></div>
    ${field('Версия для установки',select('bulk-version-'+i,row.choices.map(v=>[v.id,`${v.version}${v.required?' · По требованию мода':v.date?' · '+v.date:''}`]),choices[i].id,'Версия для '+row.title))}
    <details name="mod-changelog" class="mod-update-notes"><summary>Что изменилось</summary><div class="mod-version-notes rich-copy muted"></div></details>
   </article>`).join('');
  const intro=rows.length?'Можно снять галочки или выбрать другие версии. Подходящую версию зависимости лаунчер предложит отдельно.':
   !data.checked?'В этой сборке нет модов, связанных с каталогом.':data.unavailable.length===data.checked?
   'Не удалось сравнить версии установленных модов.':'Среди проверенных модов нет более новых стабильных версий.';
  modal('Обновления модов',`<p class="modal-lead">${intro}</p>
   ${notices}<div class="row wrap bulk-mod-picker" ${rows.length?'':'hidden'}>${checkbox('bulk-select-all','Выбрать все',true)}<span id="bulk-mod-count" class="muted" role="status"></span></div>
   <div id="bulk-mod-choices" class="mod-update-list">${items}</div>`,{
    wide:true,icon:'refresh',eyebrow:`${profile.name} · ${profile.edition}`,label:rows.length?'Посмотреть изменения':'Закрыть',inlineErrors:true,
     footerExtra:'<div id="bulk-preflight" class="bulk-preflight"><div class="bulk-preflight-copy" role="status" tabindex="-1"></div><div class="bulk-conflict-actions"></div></div>',
    submit:rows.length?async()=>{
     const selected=selectedVersions();
     const body=$('.modal-body',dialog);body.inert=true;closeSelect();
     let plan;
      try{plan=await rpc('mod_updates_plan',updateArgs(selected));}finally{body.inert=false;}
     await confirmPlan(plan,async()=>{
      if(s.detail===identifier)await reloadMods();
      notify(`Обновлено модов: ${Object.keys(selected).length}. Откат доступен во вкладке «Контент».`);
     },show);
    }:undefined,
   });
  const all=$('#bulk-select-all',dialog), group=$('#bulk-mod-choices',dialog), submit=$('button[type=submit]',dialog), panel=$('#bulk-preflight',dialog);
  function selection(){
   const count=choices.filter(x=>x.selected).length;
   const selected=selectedVersions();
   for(const [token,offer] of betaApprovals)if(selected[offer.project]!==offer.version)betaApprovals.delete(token);
   all.checked=count===rows.length;all.indeterminate=Boolean(count&&count<rows.length);
   $('#bulk-mod-count',dialog).textContent=`Выбрано ${count} из ${rows.length}`;enqueue(panel,submit);
   delete dialog.dataset.operationResult;paintCancel();
  }
  async function notes(card,i){
    const details=$('.mod-update-notes',card),slot=$('.mod-version-notes',details),version=choices[i].id, row=rows[i];
   if(!details.open)return;
   if(!cache.has(version))cache.set(version,rpc('mod_update_notes',{identifier,scan,project:row.project,version})
    .catch(error=>{cache.delete(version);throw error;}));
   slot.textContent='Загружаю список изменений…';
    try{
     const copy=await cache.get(version);
     if(slot.isConnected&&choices[i].id===version&&details.open){
      if(copy)showModText(slot,copy,row.project);
      else slot.textContent='Автор не добавил описание изменений.';
     }
    }
   catch(error){if(slot.isConnected&&choices[i].id===version)slot.textContent=error.message;}
  }
  all.addEventListener('change',()=>{
   choices.forEach((value,i)=>{value.selected=all.checked;$('#mod-update-'+i,group).checked=all.checked;});selection();
  });
  for(const [i,card] of [...group.children].entries()){
   $('#mod-update-'+i,card).addEventListener('change',e=>{choices[i].selected=e.target.checked;selection();});
   $('#bulk-version-'+i,card).addEventListener('change',e=>{choices[i].id=e.target.value;selection();notes(card,i);});
   $('.mod-update-notes',card).addEventListener('toggle',e=>{if(e.target===e.currentTarget)notes(card,i);});
  }
  selection();
 }
 show();
}
async function create(modded=false){
 if(locked()) return;
 const data=await rpc('versions');
 const compatible=Object.fromEntries(Object.entries(data.loaders).map(([k,ids])=>[k,new Set(ids)]));
 const versionsFor=k=>k==='vanilla'?data.versions:data.versions.filter(v=>compatible[k]?.has(v.id));
 const ids=Object.keys(loaderNames).filter(k=>(!modded||k!=='vanilla')&&versionsFor(k).length);
 if(!ids.length)throw Error('Нет доступных версий. Обнови список версий в настройках.');
 modal('Создать сборку',`<p class="muted">У каждой сборки отдельная папка, моды и миры.</p>${field('Название',input('new-name','','required maxlength="80" placeholder="Например, Выживание" autofocus'))}
 <div class="fields create-fields">${field('Загрузчик',select('new-loader',[]))}${field('Версия Minecraft',select('new-version',[]))}</div>
 <div class="version-options">${checkbox('show-snapshots','Показывать снапшоты')}
   <p class="muted" id="version-hint" aria-live="polite">Показываются только стабильные версии.</p>
 </div>`,{
  label:'Создать сборку',icon:'plus',eyebrow:'Библиотека Minecraft',submit:async()=>{
   const loader=val('new-loader'),version=val('new-version');
   if(!loader||!version)return;
   const id=await rpc('create',{name:val('new-name'),loader,version});
   closeModal(true);await refresh(false);await navigate('detail',id);
  }});
 const loader=$('#new-loader'),version=$('#new-version'),snapshots=$('#show-snapshots'),hint=$('#version-hint');
 snapshots.setAttribute('aria-describedby',hint.id);
 function updateVersions(){
  const wantSnapshots=snapshots.checked, previous=version.value;
  const usable=ids.filter(k=>versionsFor(k).some(v=>wantSnapshots||v.type==='release'));
  const active=usable.includes(loader.value)?loader.value:usable[0];
  loader.innerHTML=usable.map(k=>opt(k,loaderNames[k],active)).join('')||opt('','Нет доступных загрузчиков','');
  const available=active?versionsFor(active).filter(v=>wantSnapshots||v.type==='release'):[];
  const stable=available.filter(v=>v.type==='release'), experimental=available.filter(v=>v.type==='snapshot');
  const next=available.some(v=>v.id===previous)?previous:(stable[0]||experimental[0])?.id;
  const group=(label,items)=>items.length?`<optgroup label="${label}">${items.map(v=>opt(v.id,v.id,next)).join('')}</optgroup>`:'';
  version.innerHTML=group('Снапшоты',experimental)+group('Стабильные версии',stable)||opt('','Нет доступных версий','');
  loader.disabled=!usable.length;version.disabled=!available.length;
  $('button[type=submit]',dialog).disabled=!available.length;
  hint.textContent=!available.length?'Стабильных версий нет. Включи показ снапшотов.':!wantSnapshots?'Показываются только стабильные версии.':
   experimental.length?'В списке также есть предрелизы и кандидаты в релиз.':'Для этого загрузчика нет совместимых снапшотов.';
 }
 loader.addEventListener('change',updateVersions);
 snapshots.addEventListener('change',updateVersions);
 updateVersions();
}
function showModText(element,source,projectKey){
 renderRichText(element,source,{
  base:`https://modrinth.com/mod/${encodeURIComponent(projectKey)}`,
  openLink:url=>rpc('open_catalog_link',{url}).catch(reportError),
 });
}
async function project(key){
 const x=await rpc('project',{project:key}),pics=(x.gallery||[]).map(p=>media(p.url)).filter(Boolean);
 const description=typeof x.description==='string'?x.description.trim():'',summary=summaryText(description);
 const body=(typeof x.body==='string'&&x.body.trim())||(/<[a-z]/i.test(description)?description:'');
 const lead=summary&&body!==description?`<p class="modal-lead">${esc(summary)}</p>`:'';
 modal(x.title,`${lead}${body?'<div class="project-copy rich-copy"></div>':''}
 ${pics.length?`<div class="gallery">${pics.map(url=>`<img loading="lazy" decoding="async" alt="Скриншот проекта" src="${esc(url)}">`).join('')}</div>`:''}`,
 {wide:true,icon:'compass',eyebrow:'Карточка мода'});
 if(body)showModText($('.project-copy',dialog),body,x.slug||key);
}
let menuAnchor=null,menuOffset=null;
function closeMenu(restore=false){
 if(!menu.matches(':popover-open'))return;
 menu.hidePopover();
 if(restore&&menuAnchor?.isConnected)menuAnchor.focus({preventScroll:true});
 menuAnchor=null;menuOffset=null;
}
function positionMenu(){
 if(!menu.matches(':popover-open'))return;
 if(!menuAnchor?.isConnected){closeMenu();return;}
 const bounds=menuAnchor.getBoundingClientRect();
 if(main.contains(menuAnchor)){
  const viewport=main.getBoundingClientRect();
  if(bounds.bottom<viewport.top||bounds.top>viewport.bottom){closeMenu();return;}
 }
 const {width,height}=menu.getBoundingClientRect();
 const [x,y]=menuOffset||[bounds.width-width,bounds.height+7];
 menu.style.left=`${alignOverlayPixel(bounds.left+x,8,innerWidth-width-8)}px`;
 menu.style.top=`${alignOverlayPixel(bounds.top+y,8,innerHeight-height-8)}px`;
}
function openBuildMenu(key,anchor,x,y){
 const p=by(key);if(!p||dialog.open)return;
 closeMenu();menuAnchor=anchor;
 const bounds=anchor.getBoundingClientRect();
 menuOffset=x===undefined||y===undefined?null:[x-bounds.left,y-bounds.top];
 const item=(text,glyph,action,danger=false)=>`<button type="button" role="menuitem" class="menu-item${danger?' danger':''}" ${attr(action,p.id)}
  ${mutate.has(action)?'data-lock':''} ${mutate.has(action)&&locked()?'disabled':''}>${ico(glyph)}<span>${esc(text)}</span></button>`;
 menu.innerHTML=`<div class="menu-caption">${cover(p)}<div><strong>${esc(p.name)}</strong><small>${esc(p.edition)}</small></div></div>
  ${item('Играть','triangle','play')}${s.skinService?item('Играть без сервиса скинов','shirt','playWithoutSkins'):''}
  ${item('Открыть сборку','cube','open')}${item('Открыть папку','folder','folder')}<hr>
  ${item('Копировать сборку','box','copy')}${item('Экспорт ZIP','download','exportBuild')}<hr>${item('Удалить сборку','trash','delete',true)}`;
 menu.showPopover();
 positionMenu();
 menu.querySelector('[role=menuitem]:not(:disabled)')?.focus({preventScroll:true});
}
document.addEventListener('contextmenu',e=>{
 const item=e.target.closest('[data-build-context]');
 if(!item||dialog.open)return;
 e.preventDefault();
 const point=e.clientX||e.clientY?[e.clientX,e.clientY]:[];
 openBuildMenu(item.dataset.buildContext,item.matches('button')?item:item.querySelector('button')||item,...point);
});
document.addEventListener('pointerdown',e=>{if(!e.target.closest('#context-menu'))closeMenu();});
main.addEventListener('scroll',positionMenu,{passive:true});
window.addEventListener('resize',()=>closeMenu());
menu.addEventListener('keydown',e=>{
 if(e.key==='Escape'){e.preventDefault();closeMenu(true);return;}
 if(e.key==='Tab'){closeMenu(true);return;}
 if(!['ArrowUp','ArrowDown','Home','End'].includes(e.key))return;
 e.preventDefault();
 const items=[...menu.querySelectorAll('[role=menuitem]:not(:disabled)')];
 const index=items.indexOf(document.activeElement);
 const next=e.key==='Home'?0:e.key==='End'?items.length-1:(index+(e.key==='ArrowDown'?1:-1)+items.length)%items.length;
 items[next]?.focus({preventScroll:true});
});
const actions={
 home:()=>navigate('home'),discover:()=>navigate('discover'),skins:()=>navigate('skins'),settings:()=>navigate('settings'),
 back:()=>{if(index) return navigate(...history[--index],false);},
 forward:()=>{if(index+1<history.length)return navigate(...history[++index],false);},
 window:control=>control==='close'&&locked()?notify('Дождись завершения текущей операции или выхода из игры.'):rpc('window',{control}),
 open:async key=>{await navigate('detail',key);if(!locked())await rpc('select',{identifier:key});},
 buildMenu:(key,anchor)=>openBuildMenu(key,anchor),
 discoverFor:key=>{s.target=key;return navigate('discover');},
 create:()=>create(),createModded:()=>create(true),view:key=>{s.view=key;render();},
 play:async identifier=>{await rpc('play',{identifier});await refresh();},
 playWithoutSkins:async identifier=>{await rpc('play',{identifier,skin_service:false});await refresh();},
 folder:identifier=>rpc('folder',{identifier}),modFolder:identifier=>rpc('folder',{identifier,mods:true}),
 tab:switchBuildTab,
 search:()=>catalogLoad(),more:()=>catalogLoad(false),cancelSearch,project,
 cancelJob:async identifier=>{
  if(!identifier||s.activity.operation!==identifier||s.activity.cancelling)return;
  s.activity.cancelling=true;paintCancel();
  try{activity(await rpc('cancel_operation',{identifier}));}
  catch(error){s.activity.cancelling=false;paintCancel();throw error;}
 },
 install:async key=>{
  const c=s.catalog,identifier=s.target,hit=c.hits.find(h=>h.project_id===key);
  if(hit&&by(identifier))await confirmPlan(await rpc('install',{identifier,project:key,title:hit.title}),installed=>{
   notify('Мод установлен.');
   if(s.route==='discover'&&s.target===identifier&&Array.isArray(installed)){
    const previous=c.installed;c.installed=new Set(installed);paintCatalog(previous);
   }
  });
 },
 saveSettings:async()=>{await rpc('settings',{nickname:val('nickname'),memory:val('memory'),java:val('java'),reduce_motion:checked('reduced-motion')});await refresh();notify('Настройки сохранены.');},
 checkUpdate:()=>updateFlow(),skipUpdate,installUpdate,
 updateRelease:showUpdateRelease,updateLog:()=>rpc('update_log'),
 versions:async()=>{await rpc('versions',{refresh:true});notify('Список версий обновлён.');},
 pickJava:async()=>{
  const path=val('java'),initial=path?.replace(/[\\/][^\\/]+$/,'');
  const picked=await pickFiles('java',{initial:initial||'C:\\Program Files\\Java'});
  if(picked){const value=await rpc('pick_java',{path:picked.paths[0]});if($('#java'))$('#java').value=value;}
 },
 edit:async identifier=>{await rpc('edit',{identifier,name:val('profile-name'),memory:val('profile-memory')});await refresh();notify('Настройки сборки сохранены.');},
 repair:async identifier=>{await rpc('repair',{identifier});await refresh();notify('Файлы сборки проверены.');},
 log:async identifier=>modal('Журнал игры',`<pre>${esc(await rpc('log',{identifier}))}</pre>`,{wide:true}),
 importBuild:async()=>{
  const picked=await pickFiles('build_import');
  if(picked)await confirmPlan(await rpc('import_build',{path:picked.paths[0]}),async id=>{await refresh(false);await navigate('detail',id);});
 },
 exportBuild:identifier=>modal('Экспорт сборки',checkbox('with-worlds','Включить сохранения миров'),{
  label:'Выбрать ZIP',submit:async()=>{const worlds=checked('with-worlds');closeModal(true);
   const picked=await pickFiles('build_export',{filename:`minecraft-${by(identifier).version}.zip`});
   if(picked){const name=await rpc('export_build',{identifier,worlds,path:picked.paths[0],overwrite:picked.overwrite});notify(`Сохранено в ${name}.`);}
  }
 }),
 copy:identifier=>modal('Копировать сборку',field('Название',input('copy-name',by(identifier).name.slice(0,65)+' — копия','required maxlength="80"'))+checkbox('with-worlds','Копировать сохранения миров'),{
  label:'Копировать',submit:async()=>{const id=await rpc('copy',{identifier,name:val('copy-name'),worlds:checked('with-worlds')});closeModal(true);await refresh(false);await navigate('detail',id);}
 }),
 delete:identifier=>modal('Удалить сборку',`<p class="muted">Сборка «${esc(by(identifier).name)}» и её локальные миры будут удалены.</p>`,{
  label:'Удалить сборку',danger:true,submit:async()=>{await rpc('delete',{identifier});closeModal(true);await refresh(false);await navigate('home');}
 }),
 importMods:async(identifier,paths)=>{
  paths=paths?.length?paths:(await pickFiles('mod_import'))?.paths;
  if(paths)await confirmPlan(await rpc('import_mods',{identifier,paths}),async count=>{await reloadMods();notify(`Импортировано файлов: ${count}.`);});
 },
 toggleMod:async filename=>{const plan=await rpc('toggle_mod',{identifier:s.detail,filename});if(plan)await confirmPlan(plan,reloadMods);else await reloadMods();},
 switchModVersion,
 recognizeMod:async filename=>{
  const identifier=s.detail;if(!identifier)return;
  const result=await rpc('mod_recognize',{identifier,filename});
  if(s.detail!==identifier||s.tab!=='content'||dialog.open)return;
  if(result.changed)await reloadMods();
  if(s.detail!==identifier||s.tab!=='content'||dialog.open)return;
  if(result.linked.length){await switchModVersion(result.linked[0].project);return;}
  notify(result.error||(result.duplicates?'В сборке уже есть другой файл этого мода. Убери дубликат и повтори поиск.':
   result.incompatible?'Файл найден в каталоге, но не подходит этой версии Minecraft или загрузчику.':
    'В каталоге нет файла с такой контрольной суммой. Этот мод можно заменить вручную.'),Boolean(result.error));
 },
  bulkModUpdates,returnModUpdates,
 undoModVersion:identifier=>{
  const u=s.modUndo;if(!u)return;
  const bulk=u.versions?.length>1;
  modal(bulk?'Откатить обновление':'Откатить смену версии',(bulk?`<p class="modal-lead">Вернуть предыдущие версии всех модов из последнего обновления?</p>${versionsSummary(u.versions.map(v=>({...v,old:v.new,new:v.old})))}`:
   `<p class="modal-lead">Вернуть «${esc(u.title)}» с версии ${esc(u.new)} на ${esc(u.old)}?</p>`)+`
   <p class="muted">Лаунчер вернёт файлы модов из снимка. Миры и конфиги не изменятся.</p>`,{
    icon:'refresh',label:'Откатить',inlineErrors:true,submit:async()=>{
     await rpc('mod_version_undo',{identifier});closeModal(true);if(s.detail===identifier)await reloadMods();notify(bulk?'Прежние версии модов восстановлены.':'Прежняя версия мода восстановлена.');
    },
   });
 },
 removeMod:filename=>modal('Удалить мод',`<p class="muted">${esc(filename)}</p>`,{label:'Удалить',danger:true,
  submit:async()=>{await rpc('remove_mod',{identifier:s.detail,filename});closeModal(true);await reloadMods();}
 }),
 exportMods:async identifier=>{
  const names=[...s.modNames],picked=await pickFiles('mod_export',{filename:`minecraft-${by(identifier).version}-mods.zip`});
  if(picked){const name=await rpc('export_mods',{identifier,names,path:picked.paths[0],overwrite:picked.overwrite});notify(`Сохранено в ${name}.`);}
 },
 skinPreview:showLook,skinEdit:editLook,
 skinAdd:async()=>{const picked=await pickFiles('texture');if(picked)await addLook(picked.paths[0]);},
 skinCopy:async id=>{const added=await rpc('skin_copy_default',{look:id});await reloadAppearance(added);notify('Образ добавлен в коллекцию.');},
 skinCape:async id=>{const picked=await pickFiles('texture');if(picked){await rpc('skin_cape',{look:id,path:picked.paths[0]});await reloadAppearance(id);}},
 skinNoCape:async id=>{await rpc('skin_cape',{look:id});await reloadAppearance(id);},
 skinDelete:id=>modal('Удалить скин',`<p>«${esc(getLook(id)?.name)}» будет удалён из коллекции.</p>`,{icon:'trash',danger:true,label:'Удалить',
  submit:async()=>{await rpc('skin_delete',{look:id});closeModal(true);await reloadAppearance();}}),
 skinEquip:async id=>{const result=await rpc('skin_equip',{look:id,identifier:s.selected,enabled:checked('avatar-enabled')});
  await reloadAppearance(id);notify(result?.synced===false?'Скин сохранён. Лаунчер попробует синхронизировать его при запуске игры.':'Образ применён.',result?.synced===false);},
 skinWalk:()=>{
  if(!motionAllowed())return;
  s.walking=!s.walking;stageAvatar?.walk(s.walking);
  const slot=$('#walk-slot');slot.innerHTML=walkControl();$('button',slot).focus({preventScroll:true});
 },
 resetAvatar:()=>stageAvatar?.reset(),
 dismiss:()=>closeModal(),none:()=>{},
};
async function handle(a,k,anchor){
 if(mutate.has(a)&&locked())return;
 try{if(a==='buildMenu')actions.buildMenu(k,anchor);else await actions[a]?.(k);}catch(e){reportError(e);}
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button[data-do]');
 if(b&&!b.disabled){if(menu.contains(b))closeMenu();handle(b.dataset.do,b.dataset.key,b);}
});
document.addEventListener('load',e=>{
 if(e.target instanceof HTMLImageElement&&e.target.parentElement?.classList.contains('mod-image'))e.target.parentElement.classList.add('has-image');
},true);
document.addEventListener('input',e=>{
 const x=e.target;
 if(x.id==='library-search'){s.query=x.value;$('#instances').innerHTML=libraryRows();}
 if(x.id==='mod-search'){s.modQuery=x.value;$('#mod-results').innerHTML=modRows();}
 if(x.id==='catalog-search'){s.catalog.query=x.value;clearTimeout(searchTimer);searchTimer=setTimeout(()=>handle('search'),420);}
});
document.addEventListener('change',e=>{
 const x=e.target;
 if(x.id==='catalog-target'){s.target=x.value;render();handle('search');}
 if(x.id==='catalog-sort'){s.catalog.sort=x.value;handle('search');}
 if(x.id==='library-sort'){s.sort=x.value;$('#instances').innerHTML=libraryRows();}
 if(x.id==='reduced-motion')document.documentElement.classList.toggle('reduce-motion',x.checked);
 if(x.id==='auto-update'){
  x.disabled=true;
  rpc('auto_update',{enabled:x.checked}).then(value=>{s.autoUpdate=value;})
   .catch(error=>{x.checked=s.autoUpdate;reportError(error);}).finally(()=>{x.disabled=false;});
 }
 if(x.matches('.pick-mod')){if(x.checked)s.modNames.add(x.dataset.key);else s.modNames.delete(x.dataset.key);syncModSelection();}
});
document.addEventListener('keydown',e=>{
 if(dialog.open||updateDialog.open||e.repeat)return;
 if(e.key==='Enter'&&e.target.id==='catalog-search'){e.preventDefault();handle('search');return;}
 if(e.target.matches('input,textarea,select'))return;
 if(e.code==='KeyN'&&!e.ctrlKey&&!e.altKey&&!e.metaKey){e.preventDefault();handle('create');}
 if(e.altKey&&['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();handle(e.key==='ArrowLeft'?'back':'forward');}
});
$('#drag-area').addEventListener('dblclick',()=>handle('window','maximize'));
document.addEventListener('dragover',e=>e.preventDefault());
document.addEventListener('drop',e=>e.preventDefault());
window.launcherDrop=async files=>{
 const p=current()||selected();
 if(locked()||dialog.open||updateDialog.open)return;
 if(s.route==='skins'){
  const png=files.find(path=>/\.png$/i.test(path));
  try{if(png)await addLook(png);else notify('Перетащи скин в формате PNG.',true);}catch(e){reportError(e);}
  return;
 }
 if(!p||p.loader==='vanilla'){notify('Выбери сборку с загрузчиком модов.',true);return;}
 try{await navigate('detail',p.id);await actions.tab('content');await actions.importMods(p.id,files);}catch(e){reportError(e);}
};
async function boot(){
 if(booted||!window.pywebview?.api?.invoke)return;
 booted=true;try{await refresh();}catch(e){notify(e.message,true);booted=false;return;}
 scheduleActivity();
 const updated=s.launcherUpdate?.updated;
 if(s.autoUpdate)await updateFlow(true);
 if(updated&&!updateRun&&!s.launcherUpdate.error)notify(`Лаунчер обновлён до версии ${s.launcherUpdate.current}.`);
}
document.addEventListener('visibilitychange',()=>{
 scheduleActivity();
});
motionQuery.addEventListener('change',()=>{
 const slot=$('#walk-slot');if(slot)slot.innerHTML=walkControl();
 stageAvatar?.walk(motionAllowed()&&s.walking);
});
chrome();rightPane();main.innerHTML=loading();
window.addEventListener('pywebviewready',boot);
boot();
