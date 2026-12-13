import {coverTools} from './covers.js';
import {createVersions} from './versions.js';
import {createPicker} from './picker.js';
import {tools} from './tools.js';
import {catalogKinds,catalogFilters} from './pack_catalog.js';
import {createUpdater} from './updater.js';
import {alignOverlayPixel,closeSelect,mountSelects} from './overlays.js';
import {AvatarView} from './avatar_view.js';
import {ModList} from './mod_list.js';
import {renderRichText,summaryText,catalogText} from './rich_text.js';

const $=(s,r=document)=>r.querySelector(s), main=$('#main'), dialog=$('#dialog'), menu=$('#context-menu');
const updateDialog=$('#update-dialog');
const esc=(x='')=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const icons={
 sun:'M12 7a5 5 0 1 1 0 10 5 5 0 1 1 0-10M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
 clock:'M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18M12 7v5l4 2',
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
const logo='<img class="brand-mark" src="brand/256.png" alt="" aria-hidden="true" draggable="false">';
const attr=(a,k)=>`data-do="${a}"${k===undefined?'':` data-key="${esc(k)}"`}`;
const mutate=new Set(['coverEdit','play','playWithoutSkins','create','createModded','importBuild','install','skinAdd','skinCopy','skinEdit','skinCape','skinNoCape','skinDelete','skinEquip','saveSettings','versions','edit','copy','exportBuild','delete','repair','importMods','toggleMod','removeMod','switchModVersion','undoModVersion','bulkModUpdates','recognizeMod']);
for(const name of ['worldPlay','worldCopy','worldRestore','worldSave','deleteBackup','historyUndo','packPlan','restoreBuild','purgeBuild','importPreferences','exportPreferences'])mutate.add(name);
const btn=(label,glyph,a,key,kind='',disabled=false,title=label)=>`<button type="button" class="btn ${kind}" ${attr(a,key)} ${mutate.has(a)?'data-lock':''} ${disabled||mutate.has(a)&&locked()?'disabled':''} title="${esc(title)}" aria-label="${esc(title)}">${glyph?ico(glyph):''}${label?`<span class="btn-label">${esc(label)}</span>`:''}</button>`;
const field=(label,content,full=false)=>`<label class="field${full?' full':''}"><span>${esc(label)}</span>${content}</label>`;
const input=(id,value='',other='')=>`<input id="${id}" value="${esc(value)}" ${other}>`;
const search=(id,ph,value)=>`<label class="search">${ico('search')}<input id="${id}" type="search" aria-label="${esc(id==='library-search'?'Поиск сборок':ph)}" placeholder="${esc(ph)}" value="${esc(value)}"></label>`;
const opt=(v,l,a)=>`<option value="${esc(v)}" ${v===a?'selected':''}>${esc(l)}</option>`;
const select=(id,pairs,active,label)=>`<select id="${id}" ${label?`aria-label="${esc(label)}"`:''}>${pairs.map(([v,l])=>opt(v,l,active)).join('')}</select>`;
const empty=(g,t,p,a='')=>`<div class="surface empty-box">${ico(g)}<h3>${esc(t)}</h3><p>${esc(p)}</p>${a}</div>`;
const loading=(action='')=>`<div class="empty-box pending" role="status"><span class="spinner"></span><p>Загрузка…</p>${action}</div>`;
// Retain the last painted rows during short refreshes. They cannot be activated with stale data.
function pendingResults(root,action=''){
 if(!root)return;
 if(!root.querySelector(':scope > .pending')){
  for(const node of root.children)node.inert=true;
  root.insertAdjacentHTML('afterbegin',loading(action));
 }
}
const loaders={vanilla:'Vanilla',fabric:'Fabric',forge:'Forge',neoforge:'NeoForge'};
const loaderNames={...loaders,vanilla:'Без модов (Vanilla)'};
const fold=text=>String(text??'').toLocaleLowerCase('ru').replaceAll('ё','е');
const collator=new Intl.Collator('ru',{numeric:true,sensitivity:'base'});
const cover=(p,cls='')=>`<span class="instance-icon ${Object.hasOwn(loaders,p?.loader)?p.loader:''} ${cls}">${p?.cover?.icon?`<img width="40" height="40" alt="" src="${esc(p.cover.icon)}">`:ico(p?.loader)}</span>`;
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
 query:'',sort:'recent',view:'grid',target:'', catalog:{...catalogFilters('mod'),serial:0,hits:[],seen:new Set(),installed:new Set(),total:0,offset:0},
 mods:null,modUndo:null,modQuery:'',modNames:new Set(),modConflictJump:null,appearance:null,look:null,avatar:{},walking:true};
let history=[['home',null]], index=0, toastTimer, cancelModal, lastActivity, searchTimer, booted=false;
const by=id=>s.profiles.find(p=>p.id===id), selected=()=>by(s.selected), current=()=>by(s.detail);
const locked=()=>Boolean(s.activity.running||s.activity.busy);
const tracked=new Set(['world_copy','restore_world','world_backup','pack_plan','purge_build','versions','create','play','repair','copy','delete','import_build','export_build','import_mods','export_mods',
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
  if(!r.ok)throw Object.assign(Error(catalogText(r.error)),{cancelled:Boolean(r.cancelled)});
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
  const label=a.cancelling?'Отменяю…':'Отменить';
  if(button.title===label)continue;
  button.title=label;button.setAttribute('aria-label',label);
  if(button.closest('.job-strip'))button.innerHTML=ico('close')+'<span>'+label+'</span>';
  else button.textContent=label;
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
 const finished=s.activity.running&&!a.running;
 const old=locked();s.activity=a||{};
 if(finished)artwork.sync();
 const running=by(a?.running);
 const message=a?.cancelling?'Отмена после текущего шага…':a?.status||(a?.running?(running?`Сборка «${running.name}» запущена`:'Minecraft запущен'):'Игра не запущена');
 const key=JSON.stringify([message,a?.busy,a?.running,a?.progress,a?.operation]);
 if(lastActivity!==key){
  const live=$('#activity');live.parentElement.hidden=!(a.running||a.busy||a.operation);live.title=message;lastActivity=key;
  live.innerHTML=`<span class="status-dot${locked()?' green':''}${a?.busy?' pulse':''}"></span><span class="truncate activity-text">${esc(message)}</span>${a?.progress!=null?`<progress max="1" value="${Math.max(0,Math.min(1,a.progress))}"></progress>`:''}`;
 }
 if(old!==locked()) document.querySelectorAll('[data-lock]').forEach(x=>{x.disabled=locked()||(x.dataset.do==='exportMods'&&!s.modNames.size);});
 paintCancel();actions.paintJob(a);
 if(a?.failed){
  const p=by(a.failed);
  if(p&&a.diagnosis&&!dialog.open&&!updateDialog.open)showFailure(p,a);
  else notify([a.exitMessage||message,a.diagnosis?.title].filter(Boolean).join(' '),true);
 }
}
function showFailure(p,a){
 const d=a.diagnosis;
 const action={settings:'Открыть настройки',memory:'Проверить память',mods:'Проверить моды',repair:'Проверить файлы'}[d.action];
 const extra=action&&!(d.action==='mods'&&p.loader==='vanilla')?
  btn(action,'sliders','diagnosticAction',p.id):'';
 modal(d.title,`<p>${esc(a.exitMessage)}</p><p class="muted">${esc(d.advice)}</p>
   <div class="row wrap">${extra}${btn('Журнал игры','file','log',p.id)}</div>`,
   {icon:'warning',eyebrow:p.name+' · '+p.edition,label:'Закрыть'});
 const go=$('[data-do=diagnosticAction]',dialog);
 if(go)go.onclick=async()=>{
  closeModal();
  try{
   if(d.action==='settings')return await navigate('settings');
   await navigate('detail',p.id);
   if(d.action==='repair')return await actions.repair(p.id);
   await switchBuildTab(d.action==='mods'?'content':'settings');
  }catch(e){reportError(e);}
 };
}
async function refresh(redraw=true){
 const {activity:live,...data}=await rpc('snapshot');
 Object.assign(s,data);
 if(!by(s.target)||by(s.target).loader==='vanilla') s.target=(selected()?.loader!=='vanilla'&&selected()?.id)||s.profiles.find(p=>p.loader!=='vanilla')?.id||'';
 document.documentElement.classList.toggle('reduce-motion',s.reduceMotion);
 activity(live);if(redraw) render();
}
const profileMenu=$('#profile-menu');
let buildScroll=0;
$('.profile-builds').addEventListener('scroll',e=>{if(profileMenu.matches(':popover-open'))buildScroll=e.target.scrollTop;});
profileMenu.addEventListener('toggle',e=>{
 if(e.newState==='open')$('.profile-builds').scrollTop=buildScroll;
});
function chrome(){
 if(!$('#brand').childElementCount)$('#brand').innerHTML=logo+'<span>Minecraft</span>';
 $('#brand').dataset.do='home';
 if(!$('#window-controls').childElementCount)$('#window-controls').innerHTML=[['minimize','Свернуть'],['maximize','Развернуть или восстановить'],['close','Закрыть']]
  .map(([i,t])=>`<button class="${i}" ${attr('window',i)} title="${t}" aria-label="${t}">${ico(i)}</button>`).join('');
 const route=({detail:'home'})[s.route]||s.route;
 const nav=$('#sections');
 if(!nav.childElementCount)nav.innerHTML=['home','discover','skins'].map(r=>
  `<button ${attr(r)} aria-label="${routes[r][0]}">${ico(r==='home'?'triangle':routes[r][1])}<span>${routes[r][0]}</span><i class="nav-indicator" aria-hidden="true"></i></button>`).join('');
 const previous=$('[aria-current]',nav),next=$('[data-do="'+route+'"]',nav);
 if(previous!==next){
  const from=previous?.querySelector('.nav-indicator').getBoundingClientRect();
  previous?.removeAttribute('aria-current');
  next?.setAttribute('aria-current','page');
  moveIndicator(from,next?.querySelector('.nav-indicator'));
 }
 if(!$('#utilities').childElementCount)$('#utilities').innerHTML=btn('','download','downloads',undefined,'icon ghost',false,'Загрузки и операции')+
  btn('','settings','settings',undefined,'icon ghost',false,'Настройки');
 const settingsButton=$('#utilities [data-do=settings]');
 if(route==='settings')settingsButton.setAttribute('aria-current','page');
 else settingsButton.removeAttribute('aria-current');
 const person=$('#profile-button');
 const profileLabel='Профиль и сборки · '+s.nickname;
 if(person.title!==profileLabel||$('img',person)?.getAttribute('src')!==(s.face||'player.svg'))person.innerHTML=`<img width="26" height="26" alt="" src="${esc(s.face||'player.svg')}"><span class="truncate">${esc(s.nickname)}</span>${ico('down')}`;
 person.setAttribute('aria-label',profileLabel);
 person.title=person.getAttribute('aria-label');
 $('#profile-tools').innerHTML=`<strong class="truncate">${esc(s.nickname)}</strong><div class="row">
  ${btn('Назад','left','back',undefined,'compact',!index)}${btn('Вперёд','right','forward',undefined,'compact',index===history.length-1)}</div>
  ${btn('Профиль и настройки','settings','settings',undefined,'ghost compact')}
  ${btn('Игровое время','clock','statistics',undefined,'ghost compact')}
  ${btn('Создать сборку','plus','create',undefined,'ghost compact')}`;
 const shortcuts=[...s.profiles].sort((a,b)=>collator.compare(a.name,b.name)||a.id.localeCompare(b.id));
 $('.profile-builds').innerHTML=shortcuts.map(p=>`<button class="shortcut" ${attr('open',p.id)} ${current()?.id===p.id?'aria-current="page"':''} title="${esc(p.name)}">${cover(p)}<span class="truncate">${esc(p.name)}</span></button>`).join('');
}
function lastPlayed(time){
 if(!time)return '';
 const day=new Date(time*1000),today=new Date();
 if(!Number.isFinite(+day))return '';
 const yesterday=new Date(today);yesterday.setDate(today.getDate()-1);
 if(day.toDateString()===today.toDateString())return 'Запуск сегодня';
 if(day.toDateString()===yesterday.toDateString())return 'Запуск вчера';
 return 'Запуск '+day.toLocaleDateString('ru');
}
function featuredInfo(p){
 const parts=[loaders[p.loader]+' '+p.version];
 if(Number.isInteger(p.modCount)&&p.loader!=='vanilla'){
  const noun={one:'мод',few:'мода',many:'модов'}[new Intl.PluralRules('ru').select(p.modCount)]||'модов';
  parts.push(p.modCount+' '+noun);
 }
 if(p.lastPlayed)parts.push(lastPlayed(p.lastPlayed));
 if(!p.installed)parts.push('Требуется установка');
 return ico(p.loader)+parts.filter(Boolean).map(esc).join('<i aria-hidden="true"></i>');
}
function libraryRows(){
 const needle=fold(s.query.trim()), recent=id=>s.recent.includes(id)?s.recent.indexOf(id):Infinity;
 const list=s.profiles.filter(p=>fold(`${p.name} ${p.edition}`).includes(needle))
  .sort((a,b)=>(s.sort==='recent'&&recent(a.id)-recent(b.id))||collator.compare(a.name,b.name));
 if(!list.length) return empty('search','Сборки не найдены','Попробуй другое название, версию или загрузчик.');
 return `<div class="instance-grid${s.view==='list'?' list':''}">${list.map(p=>`<article data-build-context="${esc(p.id)}" class="surface instance${p.id===s.selected?' selected':''}">
   <button class="instance-title" ${attr('open',p.id)} title="${esc(p.name)}">${artwork.picture(p,true)}<span class="instance-label"><strong class="card-name">${esc(p.name)}</strong>
   <small class="truncate">${cover(p)}${esc(loaders[p.loader])} · ${esc(p.version)}</small></span></button>
    ${btn('','more','buildMenu',p.id,'icon card-actions',false,'Действия · '+p.name)}
   ${btn('','triangle','play',p.id,'icon subtle-play',false,`Запустить сборку «${p.name}»`)}</article>`).join('')}</div>`;
}
function libraryFooter(){
 const footer=$('#library-footer');
 const h=by(s.recent[0])||selected()||s.profiles[0];
 footer.hidden=s.route!=='home'||!h;
 footer.innerHTML=footer.hidden?'':`${btn('Игровое время','clock','statistics',undefined,'ghost compact')}${btn('Копии миров','box','backups',h.id,'ghost compact')}${btn('Корзина','trash','trash',undefined,'ghost compact')}<span class="build-number">Java Edition · ${esc(s.launcherUpdate?.current||'')}</span>`;
}
function home(){
 const h=by(s.recent[0])||selected()||s.profiles[0];
 if(!h) return `<div class="empty-main"><div class="center"><div class="welcome-mark">${logo}</div>
  <h1>Добро пожаловать</h1><p>Твой Minecraft начинается с первой сборки.</p>${btn('Создать сборку','plus','create',undefined,'primary')}
  ${btn('Импортировать из архива','download','importBuild',undefined,'ghost')}
  <div class="shortcut-hint">Быстрое создание — <kbd>N</kbd> / <kbd>Т</kbd></div></div>
  <footer>${btn('Корзина сборок','trash','trash',undefined,'ghost compact')}${btn('Копии миров','box','backups',undefined,'ghost compact')}</footer></div>`;
 return `<section class="page play-page"><div class="feature">${artwork.picture(h)}
  <div class="feature-content"><span class="kicker">${ico('clock')}${s.recent[0]===h.id?'Последняя сборка':'Выбранная сборка'}</span>
  <h1 class="card-name${h.name.length>26?' long':''}" title="${esc(h.name)}">${esc(h.name)}</h1>
  <p class="edition">${featuredInfo(h)}</p><div class="row wrap">
  ${btn('Играть','triangle','play',h.id,'primary')}${btn('Открыть сборку','right','open',h.id)}</div></div>
  </div>
  <div class="library"><div class="library-top"><div class="section-title"><h2>Мои сборки</h2><span>${s.profiles.length}</span></div>
  <div class="toolbar library-tools">${search('library-search','Поиск сборок…',s.query)}${select('library-sort',[['name','По названию'],['recent','Недавние']],s.sort,'Сортировка сборок')}
  <div class="segmented">${['grid','list'].map(k=>`<button class="btn icon" ${attr('view',k)} aria-pressed="${k===s.view}" aria-label="${k==='grid'?'Плитки':'Список'}">${ico(k)}</button>`).join('')}</div></div>
  <div class="row lib-actions">${btn('Импорт','upload','importBuild')}${btn('Создать сборку','plus','create')}</div></div>
  <div id="instances">${libraryRows()}</div></div>
 </section>`;
}
const counts=new Intl.NumberFormat('ru',{notation:'compact',maximumFractionDigits:1});
const catalogAction=(id,installed)=>installed?btn('Установлен','check','none',undefined,'',true):btn('Установить','plus',s.catalog.kind==='mod'?'install':'packPlan',id,'primary');
function catalogCard(h){
 const installed=s.catalog.installed.has(h.project_id);
 const title=catalogText(h.title);
 return `<article class="surface result catalog-result" data-project="${esc(h.project_id)}" data-installed="${installed}">${modIcon(h.icon_url,title)}
   <div class="result-details"><button class="result-title truncate" ${attr('project',h.project_id)} title="${esc(title)}">${esc(title)}</button>
   <small class="muted truncate">${esc(catalogText(h.organization||h.author))}</small><p class="summary">${esc(h.description)}</p>
   <div class="meta">${h.downloads?`<span title="Скачивания">${ico('download')} ${counts.format(h.downloads)}</span>`:''}${(h.display_categories||[]).slice(0,2).map(t=>`<span>${esc(catalogKinds[s.catalog.kind].categories[t]||loaderNames[t]||t)}</span>`).join('')}</div>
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
 if(c.loading&&!c.hits.length) return loading(btn('Отменить поиск','','cancelSearch'));
 if(c.stopped&&!c.hits.length) return empty('search','Поиск отменён','Запусти поиск снова, когда будешь готов.',btn('Искать снова','search','search'));
 if(c.error&&!c.hits.length) return empty('warning','Каталог недоступен',c.error,btn('Повторить','refresh','search'));
 if(!c.hits.length) return empty('search','Ничего не найдено','Попробуй другой запрос или измени фильтры.');
 return `<div class="result-list">${c.hits.map(catalogCard).join('')}</div><div class="catalog-tail">${catalogFooter()}</div><div class="catalog-sentinel" aria-hidden="true"></div>`;
}
const savedFilters=new Map();
function switchCatalog(kind){
 const c=s.catalog;
 if(c.kind===kind)return;
 const {query,sort,category,visibility}=c;
 savedFilters.set(c.kind,{kind:c.kind,query,sort,category,visibility});
 Object.assign(c,savedFilters.get(kind)||catalogFilters(kind),{hits:[],installed:new Set(),total:0,offset:0,error:null,stopped:false});
}
function catalogTarget(){
 if(s.catalog.kind==='modpack')return null;
 return s.catalog.kind==='mod'?by(s.target):by(s.packTarget)||selected()||s.profiles[0];
}
function catalogChoice(select,option,node){
 if(select.id!=='catalog-target'||!option)return;
 const p=by(option.value);
 if(!p)return;
 node.innerHTML=`<span class="catalog-build-meta">${cover(p)}<span><strong class="truncate">${esc(option.label)}</strong><small class="truncate">${esc(p.edition)}</small></span></span>`;
 node.title=option.label+' · '+p.edition;
}
function discover(){
 const c=s.catalog,kind=c.kind,info=catalogKinds[kind],mods=kind==='mod',standalone=kind==='modpack';
 const profiles=s.profiles.filter(x=>!mods||x.loader!=='vanilla'),names=new Map();
 for(const x of profiles) names.set(x.name,(names.get(x.name)||0)+1);
 const configs=[['auto','Автоматически'],['downloads','По загрузкам'],['relevance','По совпадению'],['newest','Сначала новые'],['updated','Обновлённые']];
 const tabs=Object.entries(catalogKinds).map(([key,item])=>`<button type="button" class="catalog-tab" ${attr('packKind',key)} aria-pressed="${key===kind}">${ico(item.icon)}${item.label}</button>`).join('');
 const hero=`<div class="surface catalog-hero"><h1>Каталог</h1><p>${info.hint}</p><div class="catalog-tabs" role="group" aria-label="Тип контента">${tabs}</div></div>`;
 if(!standalone&&!profiles.length)return `<section class="page catalog-page">${hero}${empty('cube',mods?'Нужна сборка с загрузчиком':'Нужна сборка',
  mods?'Создай сборку с Fabric, Forge или NeoForge, чтобы устанавливать совместимые моды.':'Создай сборку, в которую будут установлены наборы.',
  btn('Создать сборку','plus',mods?'createModded':'create',undefined,'primary'))}</section>`;
 const target=standalone?`<div class="field"><span>Сборка</span><div class="catalog-new">${ico('plus')}Новая сборка</div></div>`:
  field('Сборка',select('catalog-target',profiles.map(x=>[x.id,x.name+(names.get(x.name)>1?' · '+x.id.slice(0,6):'')]),catalogTarget()?.id));
 const categories=Object.entries(info.categories).sort((a,b)=>collator.compare(a[1],b[1]));
 return `<section class="page catalog-page">${hero}
   <div class="catalog"><aside class="filters"><h3>${ico('sliders')}Фильтры</h3>
   ${target}
   ${field('Сортировка',select('catalog-sort',configs,c.sort))}
   ${field('Категория',select('catalog-category',[['','Все категории'],...categories],c.category))}
   ${mods?field('Установка',select('catalog-visibility',[['all','Все моды'],['new','Скрыть установленные'],['installed','Установленные']],c.visibility)):''}
   ${btn('Избранное и история','file','catalogLibrary',undefined,'compact')}</aside><div class="catalog-content">
   <div class="toolbar">${search('catalog-search',info.placeholder,c.query)}${btn('Найти','search','search')}</div>
   <div id="catalog-results" class="catalog-results" tabindex="0" role="region" aria-label="Результаты поиска">${catalogResults()}</div></div></div></section>`;
}
async function catalogLoad(reset=true){
 const p=catalogTarget(),c=s.catalog;
 if((!p&&c.kind!=='modpack')||s.route!=='discover'||(!reset&&(searchTimer!==undefined||c.loading||c.offset>=c.total))) return;
 clearTimeout(searchTimer);searchTimer=undefined;
 if(c.request)rpc('cancel_search',{request:c.request}).catch(()=>{});
 if(reset){
  Object.assign(c,{hits:[],seen:new Set(),installed:new Set(),offset:0,total:0});
  const results=$('#catalog-results');
  if(results)results.scrollTop=0;
 }
 if(c.visibility==='installed'){
  const serial=++c.serial;
  Object.assign(c,{loading:true,request:'local-'+serial,error:null,stopped:false});
  paintCatalog();
  try{
   const data=await rpc('mods',{identifier:p.id});
   const files=Array.isArray(data)?data:data.mods;
   if(serial!==c.serial)return;
   c.hits=files.filter(m=>m.project&&fold(m.name+' '+m.file).includes(fold(c.query.trim()))).map(m=>({
    project_id:m.project,title:m.name,icon_url:m.icon,author:m.version,description:m.file
   }));
   c.installed=new Set(c.hits.map(h=>h.project_id));
   c.total=c.offset=c.hits.length;
  }catch(e){if(serial===c.serial)c.error=e.message;}
  finally{if(serial===c.serial){c.loading=false;c.request=null;paintCatalog();}}
  return;
 }
 const serial=++c.serial,request=globalThis.crypto.randomUUID(),oldInstalled=c.installed;
 Object.assign(c,{loading:true,error:null,stopped:false,request});paintCatalog();
 try {
  const query=c.query.trim(),sort=c.sort==='auto'?(query?'relevance':'downloads'):c.sort;
  const d=await rpc('search',{kind:c.kind,identifier:p?.id,query,offset:c.offset,category:c.category,sort,request});
  if(serial!==c.serial||catalogTarget()?.id!==p?.id)return;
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
 if(c.loading&&!c.hits.length){
  pendingResults(el,btn('Отменить поиск','','cancelSearch'));
  watchCatalogEnd();return;
 }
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
 if(root){
  root.classList.toggle('hide-installed',c.visibility==='new');
  if(c.visibility==='new'&&end){
   const status=$('.catalog-tail [role=status]',root);
   if(status&&!c.error)status.textContent='Показано '+c.hits.filter(h=>!c.installed.has(h.project_id)).length+' · проверено '+c.offset+' из '+c.total;
  }
 }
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
const modList=new ModList(main,modRow,fold);
function modRow(m){
 return `<article class="result surface installed-result" ${s.modConflictJump?.file===m.file?`data-conflict-target tabindex="-1" aria-label="${esc(m.name)} · ${esc(m.file)}"`:''}><label class="mod-selection"><input type="checkbox" class="pick-mod" aria-label="Отметить ${esc(m.name)}" data-key="${esc(m.file)}" ${s.modNames.has(m.file)?'checked':''}></label>
   ${modIcon(m.icon,m.name)}<div class="result-details">${m.project?`<button class="result-title truncate" ${attr('project',m.project)}>${esc(m.name)}</button>`:`<span class="result-title truncate">${esc(m.name)}</span>`}
   <span class="meta"><span class="mod-state${m.enabled?' enabled':''}">${m.version?esc(m.version)+' · ':''}${m.enabled?'Включён':'Отключён'}</span></span><small class="muted truncate">${esc(m.file)}</small></div>
   <div class="row wrap mod-row-actions">${m.versioned?btn('Сменить версию','refresh','switchModVersion',m.project,'compact ghost',false,'Сменить версию: '+m.name):
    btn('Найти версии','search','recognizeMod',m.file,'compact ghost',false,'Найти версии: '+m.name)}${btn(m.enabled?'Отключить':'Включить','','toggleMod',m.file)}${btn('','close','removeMod',m.file,'icon danger',false,'Удалить '+m.name)}</div></article>`;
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
 return `<div class="mods-pane"><div class="mods-controls"><div class="toolbar wrap">${search('mod-search','Установленные моды',s.modQuery)}${btn('Обновить всё','refresh','bulkModUpdates',p.id)}${btn('Найти в каталоге','compass','discoverFor',p.id)}${btn('Добавить файлы','upload','importMods',p.id)}</div>
 <div class="mod-options"><div class="mod-filters">${select('mod-filter',[['all','Все моды'],['enabled','Включённые'],['disabled','Отключённые'],['local','Локальные'],['catalog','Из каталога']],s.modFilter||'all','Показать моды')}
 ${select('mod-sort',[['file','По файлу'],['name','По названию'],['version','По версии'],['enabled','Сначала включённые']],s.modSort||'file','Упорядочить моды')}
 ${btn('История','clock','historyMods',p.id,'compact ghost')}</div>
 <div class="mods-actions"><div class="row wrap">${btn('Папка модов','folder','modFolder',p.id,'compact')}${btn('Экспорт ZIP','download','exportMods',p.id,'compact',!s.modNames.size)}</div><span id="mod-count" role="status">Отмечено: ${s.modNames.size}</span></div></div><div id="mod-conflict-jump">${modConflictBanner()}</div></div><div id="mod-undo">${modUndoAction()}</div><div id="mod-results">${loading()}</div></div>`;
}
const section=(glyph,title,body)=>`<section class="surface section${glyph==='trash'?' danger-zone':''}"><h3>${ico(glyph)}${title}</h3>${body}</section>`;
const foot=(...buttons)=>`<div class="foot">${buttons.join('')}</div>`;
const head=(title,sub)=>`<header class="page-head"><div><h1>${esc(title)}</h1><p class="sub">${esc(sub)}</p></div></header>`;
function detail(){
 const p=current();
 if(!p) return `<div class="page">${empty('box','Сборка не найдена','Возможно, она уже удалена.',btn('К библиотеке','left','home'))}</div>`;
 return `<section class="page detail-page"><div class="row instance-hero" data-build-context="${esc(p.id)}">${artwork.picture(p)}${cover(p,'large')}<div class="detail-name"><h1>${esc(p.name)}</h1><p class="sub">${esc(p.edition)}</p></div>
 <div class="row detail-actions">${btn('Играть','triangle','play',p.id,'primary')}${btn('','more','buildMenu',p.id,'icon',false,'Действия со сборкой')}</div></div>
 <div class="tabs">${[['overview','Обзор'],['content','Контент'],['settings','Настройки']].map(([k,t])=>`<button type="button" ${attr('tab',k)} aria-current="${s.tab===k}">${t}<span class="tab-indicator" aria-hidden="true" ${s.tab===k?'':'hidden'}></span></button>`).join('')}</div>
 <div class="detail-body">${detailBody(p)}</div></section>`;
}
function detailBody(p){
 if(s.tab==='content')return content(p);
 const runtime=p.loader==='vanilla'&&s.skinService?(p.runtime&&p.runtime!=='vanilla'?
  'Для общих скинов используется '+loaders[p.runtime]+'.':'Для общих скинов лаунчер может подобрать Fabric или Forge.'):'';
 if(s.tab==='overview')return section(p.installed?'check':'download',p.installed?'Сборка готова к игре':'Первый запуск',`<p>${p.installed?'Нажми «Играть», чтобы запустить эту сборку.':'Лаунчер скачает файлы Minecraft, Java и нужный загрузчик при первом запуске.'}</p>`
  +(runtime?`<p>${esc(runtime)} Запуск без сервиса доступен в меню «…».</p>`:'')
  +(p.lastLaunch?`<p class="runtime-info">Последний запуск · ${esc(loaders[p.lastLaunch.loader])} · Java <code>${esc(p.lastLaunch.java)}</code></p>`:'')
  +foot(btn('Проверить файлы','refresh','repair',p.id),btn('Журнал игры','file','log',p.id,'',!p.log),btn('Диагностика','sliders','health',p.id)))
  +`<div class="build-tools">${section('box','Миры', '<p>Сохранения, перенос между сборками и копии.</p>'+foot(btn('Миры','box','worlds',p.id),btn('Копии','download','backups',p.id)))}
   ${section('list','Состав сборки','<p>Версии, память и различия в списках модов.</p>'+foot(btn('Сравнить','sliders','compare',p.id,'',s.profiles.length<2),btn('Игровое время','clock','statistics')))}</div>`;
 return `<div class="stack settings-grid">${section('settings','Параметры сборки',`<div class="fields">${field('Название',input('profile-name',p.name,'maxlength="80"'))}
   ${field('Память, МБ',input('profile-memory',p.memory,`type="number" placeholder="${esc(s.memory)} (по умолчанию)"`))}</div>`+foot(btn('Сохранить','check','edit',p.id,'primary')))}
   ${section('sliders','Оформление','<p>Обложка, иконка, цвет акцента и скриншоты из игры.</p>'+foot(btn('Оформление','sliders','coverEdit',p.id)))}
   ${section('cube','Java для сборки',`<p class="runtime-info">${esc(p.javaOverride??'Общая настройка')||'Автоматически'}</p>`+foot(btn('Выбрать Java','folder','javaList',p.id)))}
   ${section('folder','Файлы и перенос','<p>Создай копию или экспортируй сборку с её настройками.</p>'+foot(btn('Копировать','box','copy',p.id),btn('Экспорт ZIP','download','exportBuild',p.id)))}
   ${section('trash','Удаление сборки','<p>Сборка и её миры останутся в корзине до окончательного удаления.</p>'+foot(btn('Удалить сборку','close','delete',p.id,'danger')))}</div>`;
}
function settings(){
 const recommended=s.recommendedMemory?`<small class="muted">Рекомендуемый объём для этого ПК — ${new Intl.NumberFormat('ru').format(s.recommendedMemory)} МБ.</small>`:'';
 return `<section class="page settings-page">${head('Настройки','Параметры по умолчанию для Minecraft Java Edition')}<div class="stack settings-grid">
   ${section('sliders','Параметры игры',`<div class="fields">${field('Ник в игре',input('nickname',s.nickname,'maxlength="16"'))}
   ${field('Память по умолчанию, МБ',input('memory',s.memory,'type="number"')+recommended)}
  ${field('Java',`<div class="row">${input('java',s.java,'placeholder="Автоматический выбор"')}${btn('Выбрать','folder','pickJava')}${btn('Найти','search','javaList')}</div><small class="muted">Указанный путь используется для игры и загрузчика. Очисти поле для автоматического выбора.</small>`,true)}</div>`
   +checkbox('reduced-motion','Уменьшить анимации интерфейса',s.reduceMotion)+foot(btn('Сохранить настройки','check','saveSettings',undefined,'primary')))}
   ${updateSettings()}
   ${section('box','Восстановление и перенос','<p>В JSON сохраняются ник, память, анимации и автообновление. Путь к Java и ключи скинов останутся на этом ПК.</p>'
    +foot(btn('Экспорт настроек','download','exportPreferences'),btn('Импорт настроек','upload','importPreferences'),btn('Корзина сборок','box','trash'),btn('Копии миров','download','backups')))}
   ${section('folder','Версии и файлы','<p>Обнови список доступных версий игры и мод-загрузчиков.</p>'+foot(btn('Обновить список','refresh','versions'),btn('Папка лаунчера','folder','folder')))}
   </div></section>`;
}
const checkbox=(id,label,state=false)=>`<label class="checkbox"><input id="${id}" type="checkbox" ${state?'checked':''}><span>${esc(label)}</span></label>`;
const {updateSettings,updateFlow,skipUpdate,installUpdate,showUpdateRelease}=createUpdater({s, $, rpc, notify, dialog, updateDialog, section, foot, checkbox, btn, ico, esc});
const skinModels=[['default','Обычные руки'],['slim','Тонкие руки']];
const getLook=id=>s.appearance?.looks?.find(look=>look.id===id);
const motionQuery=matchMedia('(prefers-reduced-motion: reduce)');
const motionAllowed=()=>!document.documentElement.classList.contains('reduce-motion')&&!motionQuery.matches;
function moveIndicator(from,marker){
 if(!from?.width||!marker||!motionAllowed())return;
 const to=marker.getBoundingClientRect();
 if(!to.width)return;
 marker.animate([
  {transform:`translateX(${from.left-to.left}px) scaleX(${from.width/to.width})`},
  {transform:'none'},
 ],{duration:160,easing:'cubic-bezier(.16, 1, .3, 1)'});
}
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
   ${s.appearance.shared?`<small class="sync-note" role="status">${esc(s.appearance.needsConsent?'Скин и плащ можно опубликовать по игровому нику.':s.appearance.sync?'Не опубликовано. '+s.appearance.sync:'Общий сервис скинов · '+s.nickname)}</small>`:''}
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
 return `<section class="page skin-page">${head('Персонаж','Выбирай скины и собирай образы для '+s.nickname)}
 <div id="skin-body">${s.appearance?skinLayout(s.appearance):loading()}</div></section>`;
}
function skinLayout(a){
 const custom=a.looks.filter(x=>x.custom), defaults=a.looks.filter(x=>!x.custom);
 return ` <div class="skin-layout"><section class="surface skin-stage" aria-label="Предпросмотр скина">
  <div class="skin-scene"><div class="skin-stage-top"><span class="skin-nickname truncate" title="${esc(s.nickname)}">${esc(s.nickname)}</span><div class="row avatar-tools">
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
 </section></div></div>`;
}
const modHeaderSize=new ResizeObserver(([entry])=>{
 if(entry.target.isConnected)main.style.setProperty('--mod-header',(entry.target.offsetHeight+6)+'px');
});
function render(animate=false){
 // A temporary motion preference preview belongs to the settings form only.
 document.documentElement.classList.toggle('reduce-motion',Boolean(s.reduceMotion));
 modHeaderSize.disconnect();
 modList.clear();
 closeSelect();
 if(stageAvatar){s.avatar=stageAvatar.pose;stageAvatar.dispose();stageAvatar=null;}
 const y=main.scrollTop;
 const pinned=Boolean(y&&$('.mods-pane.is-pinned',main));
 chrome();libraryFooter();
 main.classList.toggle('catalog-view',s.route==='discover');
 main.innerHTML=({home,discover,detail,settings,skins})[s.route]();
 const modHeader=$('.mods-controls',main);
 if(modHeader){
  modHeader.parentElement.classList.toggle('is-pinned',pinned);
  modHeaderSize.observe(modHeader);
 }
 artwork.sync();paintModRows();
 if(s.route==='discover'&&s.catalog.visibility==='installed'){
  for(const id of ['catalog-category','catalog-sort'])if($('#'+id))$('#'+id).disabled=true;
 }
 watchCatalogEnd();
 mountSelects(main,catalogChoice);
 main.scrollTop=y;
 if(animate&&motionAllowed())main.firstElementChild?.classList.add('page-enter');
 if(s.route==='skins'&&$('#avatar'))mountAvatar();
}
function mountAvatar(){
  stageAvatar=new AvatarView($('#avatar'),s.avatar);stageAvatar.walk(motionAllowed()&&s.walking);
  previewLook(stageAvatar,s.look);
}
async function switchBuildTab(key){
 const body=$('.detail-body',main),p=current();
 if(!body||!p)return;
 if(s.tab!==key){
  const previous=$('.tabs button[aria-current=true] .tab-indicator',main)?.getBoundingClientRect();
  closeSelect();modHeaderSize.disconnect();modList.clear();
  s.tab=key;
  for(const tab of main.querySelectorAll('.tabs [data-do=tab]')){
   const active=tab.dataset.key===key;
   tab.setAttribute('aria-current',String(active));
   $('.tab-indicator',tab).hidden=!active;
  }
  // Keep the hero (including custom artwork and its slideshow), tabs and keyboard focus.
  body.innerHTML=detailBody(p);
  const controls=$('.mods-controls',body);
  if(controls)modHeaderSize.observe(controls);
  paintModRows();mountSelects(body);
  moveIndicator(previous,$('.tabs button[aria-current=true] .tab-indicator',main));
 }
 if(key==='content')await reloadMods();
}
async function navigate(route,id=null,push=true){
 if(route==='detail'&&!by(id)){route='home';id=null;}
 const kind=route==='discover'?(id||'mod'):null;
 const detail=route==='detail'?id:null;
 const changed=s.route!==route||s.detail!==detail||(kind&&kind!==s.catalog.kind);
 if(changed)s.modConflictJump=null;
 if(changed&&s.route==='discover')cancelSearch();
 if(push&&changed){history=[...history.slice(0,index+1),[route,id]];index++;}
 if(route==='detail'&&s.detail!==id){
  s.tab='overview';s.mods=null;s.modUndo=null;s.modNames.clear();s.modQuery='';s.modFilter='all';s.filtered=null;s.selected=id;
 }
 if(kind){
  switchCatalog(kind);
  // Don't show an empty result or a previous target while the first page is pending.
  if(changed)Object.assign(s.catalog,{hits:[],loading:Boolean(catalogTarget()||kind==='modpack')});
 }
 if(changed){main.scrollTop=0;closeMenu();}Object.assign(s,{route,detail});render(changed);main.focus({preventScroll:true});
 if(route==='discover') await catalogLoad();
 if(route==='skins')await reloadAppearance();
}
let modRequest=0;
// Do not let the sticky search field drop down when a long list shrinks to one row.
// Reset to the first result on a new query, keeping the toolbar at its current height.
function filterModRows(){
 const pane=$('.mods-pane',main);
 if(!pane)return;
 const offset=pane.getBoundingClientRect().top-main.getBoundingClientRect().top;
 if(main.scrollTop){
  pane.classList.add('is-pinned');
  if(offset<0)main.scrollTop+=offset;
 }
 paintModRows();
}
function paintModRows(){
 const results=$('#mod-results');
 if(!results||!s.mods)return;
 const none=empty('box',s.modQuery?'Моды не найдены':'В сборке пока нет модов',s.modQuery?'Попробуй другой запрос.':'Установи мод из каталога или добавь файл с компьютера.');
 const filter=s.modFilter||'all',sort=s.modSort||'file';
 if(!s.filtered||s.filtered.source!==s.mods||s.filtered.filter!==filter||s.filtered.sort!==sort){
  const items=s.mods.filter(m=>({all:true,enabled:m.enabled,disabled:!m.enabled,local:!m.project,catalog:!!m.project})[filter]);
  items.sort((a,b)=>sort==='enabled'?Number(b.enabled)-Number(a.enabled):collator.compare(a[sort]||'',b[sort]||''));
  s.filtered={source:s.mods,filter,sort,items};
 }
 modList.show(results,s.filtered.items,s.modQuery,s.mods.length&&!s.filtered.items.length?
  empty('search','Нет подходящих модов','Измени фильтр или выбери «Все моды».'):none,s.modConflictJump?.file);
 syncModSelection();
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
 s.modQuery='';s.modFilter='all';render();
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
 let response;
 try{response=await rpc('mods',{identifier:id,include_undo:true});}
 catch(error){
  if(s.detail!==id||request!==modRequest)return;
  const results=$('#mod-results');
  if(results)results.innerHTML=empty('warning','Не удалось прочитать список модов',error.message,btn('Проверить файлы','refresh','repair',id));
  throw error;
 }
 if(s.detail!==id||request!==modRequest) return;
 const mods=Array.isArray(response)?response:response.mods;
 for(const mod of mods)mod.search=fold(`${mod.name} ${mod.file}`);
 s.modUndo=response.undo||null;
 s.mods=mods;s.modNames=new Set(mods.filter(x=>s.modNames.has(x.file)).map(x=>x.file));
 paintModRows();
 const undo=$('#mod-undo');if(undo)undo.innerHTML=modUndoAction();
}
let appearanceRequest=0;
async function reloadAppearance(preferred){
 const request=++appearanceRequest;
 let data;
 try{data=await rpc('appearance',{identifier:s.selected});}
 catch(error){
  if(s.route!=='skins'||request!==appearanceRequest)return;
  if(s.appearance)throw error;
  $('#skin-body').innerHTML=empty('warning','Не удалось загрузить скины',error.message,btn('Повторить','refresh','retryAppearance'));
  return;
 }
 if(s.route!=='skins'||request!==appearanceRequest)return;
 const first=!s.appearance;
 if(preferred===undefined&&!first&&JSON.stringify(data)===JSON.stringify(s.appearance))return;
 s.appearance=data;s.look=getLook(preferred)?.id||data.active||data.looks[0]?.id;textureCache.clear();
 if(!first){render();return;}
 // The page header is already in place. Only replace the pending region.
 $('#skin-body').innerHTML=skinLayout(data);
 mountAvatar();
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
const pickFiles=createPicker({$,s,dialog,esc,field,input,search,loading,ico,fold,modal,closeModal,rpc,val});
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
 modal(catalogText(d.title),versions+(d.name?field('Название сборки',input('import-name',d.name,'required maxlength="80"')):'')+(d.lines?.length?lines(d.lines):'')+entries,{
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
const {switchModVersion,bulkModUpdates}=createVersions({$,s,by,current,dialog,rpc,modal,closeModal,showModText,paintCancel,mountSelects,closeSelect,checkbox,field,select,esc,val,notify,reloadMods,confirmPlan,setModConflictJump,showConflictMod,reportError,lines,btn,ico});
async function create(modded=false){
 if(locked()) return;
 const data=await rpc('versions');
 const compatible=Object.fromEntries(Object.entries(data.loaders).map(([k,ids])=>[k,new Set(ids)]));
 const versionsFor=k=>k==='vanilla'?data.versions:data.versions.filter(v=>compatible[k]?.has(v.id));
 const ids=Object.keys(loaderNames).filter(k=>(!modded||k!=='vanilla')&&versionsFor(k).length);
 const warning=versionWarning(data);
 if(!ids.length)throw Error(warning||'Нет доступных версий. Обнови список версий в настройках.');
 modal('Создать сборку',`<p class="muted">У каждой сборки отдельная папка, моды и миры.</p>${warning?`<p role="status">${esc(warning)}</p>`:''}${field('Название',input('new-name','','required maxlength="80" placeholder="Например, Выживание" autofocus'))}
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
function showModText(element,source,projectKey,kind='mod'){
 renderRichText(element,source,{
  base:`https://modrinth.com/${kind}/${encodeURIComponent(projectKey)}`,
  openLink:url=>rpc('open_catalog_link',{url}).catch(reportError),
 });
}
async function project(key){
 const x=await rpc('project',{project:key}),pics=(x.gallery||[]).map(p=>media(p.url)).filter(Boolean);
 const kind=Object.hasOwn(catalogKinds,x.project_type)?x.project_type:'mod';
 const description=typeof x.description==='string'?x.description.trim():'',summary=summaryText(description);
 const body=(typeof x.body==='string'&&x.body.trim())||(/<[a-z]/i.test(description)?description:'');
 const lead=summary&&body!==description?`<p class="modal-lead">${esc(summary)}</p>`:'';
 modal(catalogText(x.title),`${lead}${body?'<div class="project-copy rich-copy"></div>':''}
 ${pics.length?`<div class="gallery">${pics.map(url=>`<img loading="lazy" decoding="async" alt="Скриншот проекта" src="${esc(url)}">`).join('')}</div>`:''}`,
 {wide:true,icon:'compass',eyebrow:'Карточка '+catalogKinds[kind].noun,footerExtra:'<button type="button" class="btn compact" id="bookmark" hidden></button>'});
 if(body)showModText($('.project-copy',dialog),body,x.slug||key,kind);
 const mark=$('#bookmark',dialog);
 const update=library=>{
  if(!mark.isConnected||!library?.favorites)return;
  mark.hidden=false;
  mark.textContent=Object.hasOwn(library.favorites,key)?'Убрать из избранного':'В избранное';
 };
 mark.onclick=async()=>{
  mark.disabled=true;
  try{update(await rpc('catalog_library',{action:'favorite',project:key,title:x.title}));}
  catch(e){reportError(e);}
  finally{mark.disabled=false;}
 };
 update(await rpc('catalog_library',{action:'view',project:key,title:x.title}));
}
let menuAnchor=null,menuOffset=null;
function closeMenu(restore=false){
 if(!menu.matches(':popover-open'))return;
 menu.hidePopover();
 const clear=()=>{if(!menu.matches(':popover-open'))menu.replaceChildren();};
 const exit=menu.getAnimations();
 if(exit.length)Promise.allSettled(exit.map(a=>a.finished)).then(clear);
 else clear();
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
  ${item('Открыть сборку','cube','open')}${item('Оформление','sliders','coverEdit')}${item('Открыть папку','folder','folder')}<hr>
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
 items[next]?.scrollIntoView({block:'nearest'});
});
const artwork=coverTools({by,esc,rpc,modal,closeModal,pickFiles,notify,refresh,dialog,motionAllowed,locked});
const actions={
 coverEdit:artwork.edit,
 packKind:kind=>{if(kind!==s.catalog.kind&&Object.hasOwn(catalogKinds,kind))return navigate('discover',kind);},
 async packPlan(project){
  const kind=s.catalog.kind,identifier=catalogTarget()?.id;
  const plan=await rpc('pack_plan',{kind,project,identifier});
  await confirmPlan(plan,async result=>{
   if(result.confirm)return confirmPlan(result,async id=>{await refresh(false);await navigate('detail',id);notify('Модпак установлен.');});
   notify('Установлено · '+result.installed);
  });
 },
 ...tools({s,btn,by,esc,rpc,modal,closeModal,field,input,select,val,notify,refresh,launchBuild,reloadMods,lines,dialog,$}),
 repairFromTools:id=>{closeModal();return actions.repair(id);},
 retryAppearance:()=>{$('#skin-body').innerHTML=loading();return reloadAppearance();},
 home:()=>navigate('home'),discover:()=>navigate('discover'),skins:()=>navigate('skins'),settings:()=>navigate('settings'),
 back:()=>{if(index) return navigate(...history[--index],false);},
 forward:()=>{if(index+1<history.length)return navigate(...history[++index],false);},
 window:control=>control==='close'&&locked()?notify('Дождись завершения текущей операции или выхода из игры.'):rpc('window',{control}),
 open:async key=>{await navigate('detail',key);if(!locked())await rpc('select',{identifier:key});},
 buildMenu:(key,anchor)=>openBuildMenu(key,anchor),
 discoverFor:key=>{s.target=s.packTarget=key;return navigate('discover');},
 create:()=>create(),createModded:()=>create(true),view:key=>{
  if(s.view===key)return;
  s.view=key;
  for(const item of main.querySelectorAll('[data-do=view]'))item.setAttribute('aria-pressed',String(item.dataset.key===key));
  $('#instances').innerHTML=libraryRows();artwork.sync();
  $('#instances').firstElementChild.classList.add('view-enter');
 },
 play:identifier=>launchBuild({identifier}),
 playWithoutSkins:identifier=>launchBuild({identifier,skin_service:false}),
 folder:identifier=>rpc('folder',{identifier}),modFolder:identifier=>rpc('folder',{identifier,mods:true}),
 tab:switchBuildTab,
 search:()=>catalogLoad(),more:()=>catalogLoad(false),cancelSearch,project,
 catalogLibrary:async()=>{
  const library=await rpc('catalog_library');
  const rows=items=>Object.entries(items).map(([id,title])=>btn(catalogText(title),'file','project',id,'ghost')).join('')||'<p class="muted">Пока пусто.</p>';
  modal('Избранное и история',`<div class="catalog-library"><h3>Избранное</h3>${rows(library.favorites)}<h3>Недавно просмотренные</h3>${rows(library.recent)}</div>`,
   {footerExtra:Object.keys(library.recent).length?btn('Очистить историю',null,'clearHistory',undefined,'compact'):''});
 },
 clearHistory:async()=>{await rpc('catalog_library',{action:'clear'});await actions.catalogLibrary();},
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
   if(s.route==='discover'&&c.kind==='mod'&&s.target===identifier&&Array.isArray(installed)){
    const previous=c.installed;c.installed=new Set(installed);paintCatalog(previous);
   }
  });
 },
 saveSettings:async()=>{await rpc('settings',{nickname:val('nickname'),memory:val('memory'),java:val('java'),reduce_motion:checked('reduced-motion')});await refresh();notify('Настройки сохранены.');},
 checkUpdate:()=>updateFlow(),skipUpdate,installUpdate,
 updateRelease:showUpdateRelease,updateLog:()=>rpc('update_log'),
 versions:async()=>{const warning=versionWarning(await rpc('versions',{refresh:true}));notify(warning||'Список версий обновлён.',Boolean(warning));},
 pickJava:async()=>{
  const path=val('java'),initial=path?.replace(/[\\/][^\\/]+$/,'');
  const picked=await pickFiles('java',{initial:initial||'C:\\Program Files\\Java'});
  if(picked){const value=await rpc('pick_java',{path:picked.paths[0]});if($('#java'))$('#java').value=value;}
 },
 edit:async identifier=>{await rpc('edit',{identifier,name:val('profile-name'),memory:val('profile-memory')});await refresh();notify('Настройки сборки сохранены.');},
 repair:async identifier=>{
  const result=await rpc('repair',{identifier});await refresh();
  if(current()?.id===identifier&&s.tab==='content')await reloadMods();
  notify(['Файлы сборки проверены.',...result?.messages||[]].join(' '));
 },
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
 trash:async()=>{
  const rows=await rpc('trash');
  modal('Корзина сборок',rows.length?rows.map(p=>`<div class="trash-entry"><strong>${esc(p.name)}</strong><small>${esc(p.edition)}</small>
   <div class="row wrap">${btn('Восстановить','refresh','restoreBuild',p.id)}${btn('Удалить навсегда','trash','purgeBuild',p.id,'danger')}</div></div>`).join(''):'<p>Корзина пуста.</p>');
 },
 restoreBuild:async identifier=>{
  await rpc('restore_build',{identifier});closeModal();await refresh(false);await navigate('detail',identifier);notify('Сборка восстановлена.');
 },
 purgeBuild:async identifier=>{
  const item=(await rpc('trash')).find(p=>p.id===identifier);if(!item)return;
  modal('Удалить навсегда?',`<p>Сборка «${esc(item.name)}» будет удалена вместе с файлами. Резервные копии миров останутся в разделе «Копии миров».</p>`,
    {label:'Удалить навсегда',danger:true,inlineErrors:true,submit:async()=>{
      await rpc('purge_build',{identifier});closeModal(true);await actions.trash();
    }});
 },
 exportPreferences:async()=>{
  const picked=await pickFiles('prefs_export',{filename:'launcher-settings.json'});
  if(picked){await rpc('export_preferences',{path:picked.paths[0],overwrite:picked.overwrite});notify('Настройки экспортированы.');}
 },
 importPreferences:async()=>{
  const picked=await pickFiles('prefs_import');
  if(picked)await confirmPlan(await rpc('import_preferences',{path:picked.paths[0]}),async()=>{await refresh();notify('Настройки восстановлены.');});
 },
 delete:identifier=>modal('Удалить сборку',`<p class="muted">Сборка «${esc(by(identifier).name)}» и её миры перейдут в корзину. Лаунчер также сохранит отдельные копии миров.</p>`,{
  label:'В корзину',danger:true,submit:async()=>{await rpc('delete',{identifier});closeModal(true);await refresh(false);await navigate('home');}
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
 skinEquip:async id=>{
  const equip=async publish=>{
   const result=await rpc('skin_equip',{look:id,identifier:s.selected,enabled:checked('avatar-enabled'),publish});
   if(publish)closeModal(true);
   await refresh(false);await reloadAppearance(id);
   notify(result?.synced===false?'Образ сохранён локально. '+(result.error||'Синхронизация не удалась.'):'Образ применён.',result?.synced===false);
  };
  if(!s.appearance.needsConsent)return equip(false);
  modal('Опубликовать образ?',`<p>Ник <strong>${esc(s.nickname)}</strong>, скин и плащ будут видны в общей галерее. Другие игроки смогут скачать PNG.</p>
   <p class="muted">При следующих запусках изменения будут отправляться автоматически для этого ника. Отмена оставит текущий образ без изменений.</p>`,
   {label:'Опубликовать и применить',submit:()=>equip(true),inlineErrors:true});
 },
 skinWalk:()=>{
  if(!motionAllowed())return;
  s.walking=!s.walking;stageAvatar?.walk(s.walking);
  const slot=$('#walk-slot');slot.innerHTML=walkControl();$('button',slot).focus({preventScroll:true});
 },
 resetAvatar:()=>stageAvatar?.reset(),
 dismiss:()=>closeModal(),none:()=>{},
};
function versionWarning(data){
 return data?.failed?.length?'Не удалось обновить '+data.failed.join(', ')+'. Показаны доступные сохранённые версии.':'';
}
async function launchBuild(args){
 const result=await rpc('play',args);await refresh();
 if(result?.warnings?.length)notify(result.warnings.join(' '),true);
}
async function handle(a,k,anchor){
 if(mutate.has(a)&&locked())return;
 try{if(a==='buildMenu')actions.buildMenu(k,anchor);else await actions[a]?.(k);}catch(e){reportError(e);}
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button[data-do]');
 if(b?.matches('#sections [aria-current],#utilities [aria-current]')&&b.dataset.do===s.route)return;
 if(b&&!b.disabled){if(menu.contains(b))closeMenu();if(profileMenu.contains(b))profileMenu.hidePopover();handle(b.dataset.do,b.dataset.key,b);}
});
document.addEventListener('load',e=>{
 if(e.target instanceof HTMLImageElement&&e.target.parentElement?.classList.contains('mod-image'))e.target.parentElement.classList.add('has-image');
},true);
document.addEventListener('input',e=>{
 const x=e.target;
 if(x.id==='library-search'){
  s.query=x.value;
  // Preserve the viewport while narrowing a scrolled library, including an empty result.
  const page=x.closest('.play-page');
  page.style.minHeight=s.query&&main.scrollTop?main.clientHeight+main.scrollTop+'px':'';
  $('#instances').innerHTML=libraryRows();artwork.sync();
 }
 if(x.id==='mod-search'){s.modQuery=x.value;modList.search(s.mods?.length,filterModRows);}
 if(x.id==='catalog-search'){s.catalog.query=x.value;clearTimeout(searchTimer);searchTimer=setTimeout(()=>handle('search'),420);}
});
document.addEventListener('change',e=>{
 const x=e.target;
 if(x.id==='mod-filter'||x.id==='mod-sort'){
  s.modFilter=val('mod-filter');s.modSort=val('mod-sort');filterModRows();
 }
 if(x.id==='catalog-target'){
  s.packTarget=x.value;
  if(by(x.value)?.loader!=='vanilla')s.target=x.value;
  handle('search');
 }
 if(x.id==='catalog-sort'){s.catalog.sort=x.value;handle('search');}
 if(x.id==='catalog-category'){s.catalog.category=x.value;handle('search');}
 if(x.id==='catalog-visibility'){
  s.catalog.visibility=x.value;
  for(const id of ['catalog-category','catalog-sort'])$('#'+id).disabled=x.value==='installed';
  handle('search');
 }
 if(x.id==='library-sort'){s.sort=x.value;$('#instances').innerHTML=libraryRows();artwork.sync();}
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
 if(profileMenu.matches(':popover-open'))return;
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
 if(updated&&!updateDialog.open&&!s.launcherUpdate.error)notify(`Лаунчер обновлён до версии ${s.launcherUpdate.current}.`);
 if(s.recovered?.length)notify('Восстановлены моды после прерванного обновления. '+s.recovered.join(', '));
}
document.addEventListener('visibilitychange',()=>{
 scheduleActivity();
});
motionQuery.addEventListener('change',()=>{
 const slot=$('#walk-slot');if(slot)slot.innerHTML=walkControl();
 stageAvatar?.walk(motionAllowed()&&s.walking);
});
chrome();main.innerHTML=loading();
window.addEventListener('pywebviewready',boot);
boot();
