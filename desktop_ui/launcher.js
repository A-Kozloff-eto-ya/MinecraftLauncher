import {coverTools} from './covers.js';
import {applyTheme,themePicker,saveTheme,slotItem} from './themes.js';
import {createVersions} from './versions.js';
import {createPicker} from './picker.js';
import {tools} from './tools.js';
import {catalogKinds,catalogFilters} from './pack_catalog.js';
import {createUpdater} from './updater.js';
import {alignOverlayPixel,closeSelect,mountSelects} from './overlays.js';
import {AvatarView} from './avatar_view.js';
import {createCatalog} from './catalog.js';
import {contentTabs,createPackContent} from './pack_content.js';
import {createModContent} from './mod_content.js';
import {attr,checkbox,collator,cover,empty,esc,field,fold,foot,head,ico,input,loaderNames,
        loaders,loading,logo,media,opt,search,section,select} from './ui.js';
import {renderRichText,summaryText,catalogText} from './rich_text.js';

const $=(s,r=document)=>r.querySelector(s), main=$('#main'), dialog=$('#dialog'), menu=$('#context-menu');
const updateDialog=$('#update-dialog');
const mutate=new Set(['coverEdit','play','playWithoutSkins','create','createModded','importBuild','install','skinAdd','skinCopy','skinEdit','skinCape','skinNoCape','skinDelete','skinEquip','saveSettings','versions','edit','copy','exportBuild','delete','repair','importMods','toggleMod','removeMod','switchModVersion','undoModVersion','bulkModUpdates','recognizeMod']);
for(const name of ['worldPlay','worldCopy','worldRestore','recoverWorld','worldSave','deleteBackup','historyUndo','packPlan','restoreBuild','purgeBuild','importPreferences','exportPreferences','createPortable'])mutate.add(name);
const btn=(label,glyph,a,key,kind='',disabled=false,title=label)=>`<button type="button" class="btn ${kind}" ${attr(a,key)} ${mutate.has(a)?'data-lock':''} ${disabled||mutate.has(a)&&locked()?'disabled':''} title="${esc(title)}" aria-label="${esc(title)}">${glyph?ico(glyph):''}${label?`<span class="btn-label">${esc(label)}</span>`:''}</button>`;
const routes={home:['Играть','triangle'],discover:['Каталог','compass'],skins:['Персонаж','shirt'],settings:['Настройки','settings'],detail:['Сборка','cube']};
for(const name of ['packEnable','packDisable','packUp','packDown','removePack','packVersions','packUpdates','importPacks'])mutate.add(name);
const s={route:'home',detail:null,tab:'overview',contentKind:'mod',profiles:[],recent:[],selected:null,nickname:'Player',activity:{},reduceMotion:false,
 query:'',sort:'recent',view:'grid',target:'', catalog:{...catalogFilters('mod'),serial:0,hits:[],seen:new Set(),installed:new Set(),total:0,offset:0},
 mods:null,modUndo:null,modQuery:'',modNames:new Set(),modConflictJump:null,appearance:null,look:null,avatar:{},walking:true};
let history=[['home',null]], index=0, toastTimer, cancelModal, lastActivity, booted=false, settingsReady=false;
let profilesById=new Map();
const by=id=>profilesById.get(id), selected=()=>by(s.selected), current=()=>by(s.detail);
const locked=()=>Boolean(s.activity.running||s.activity.busy);
const tracked=new Set(['pack_updates','pack_versions','pack_version_plan','import_packs','create_portable','world_copy','world_recovery','restore_world','world_backup','verify_backup','pack_plan','purge_build','versions','create','play','repair','copy','delete','import_build','export_build','import_mods','export_mods',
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
const pendingFailures=[];
function presentFailure(){
 if(dialog.open||updateDialog.open||!pendingFailures.length)return;
 const {profile,report}=pendingFailures.shift();
 showFailure(profile,report);
}
dialog.addEventListener('close',presentFailure);
updateDialog.addEventListener('close',presentFailure);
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
  const dot=$('.status-dot',live),text=$('.activity-text',live),progress=$('progress',live);
  dot.classList.toggle('green',locked());
  dot.classList.toggle('pulse',Boolean(a.busy));
  if(text.textContent!==message)text.textContent=message;
  progress.hidden=a.progress==null;
  if(!progress.hidden)progress.value=a.progress;
 }
 if(old!==locked()) document.querySelectorAll('[data-lock]').forEach(x=>{x.disabled=locked()||(x.dataset.do==='exportMods'&&!s.modNames.size);});
 paintCancel();actions.paintJob(a);
 if(a?.failed){
  const p=by(a.failed);
  if(p&&a.diagnosis){
   pendingFailures.push({profile:p,report:a});
   presentFailure();
  }
  else notify([a.exitMessage||message,a.diagnosis?.title].filter(Boolean).join(' '),true);
 }
}
function showFailure(p,a){
 const d=a.diagnosis;
 const action={settings:'Открыть настройки',memory:'Проверить память',mods:'Проверить моды',repair:'Проверить файлы'}[d.action];
 const extra=action&&!(d.action==='mods'&&p.loader==='vanilla')?
  btn(action,d.action==='settings'?'settings':'sliders','diagnosticAction',p.id):'';
 const recovery=a.worldBackup&&a.worldFolder?'<p>Лаунчер проверит копию перед запуском. Если она повреждена, он поищет другую копию этого мира.</p>'+
   btn('Восстановить копию мира','refresh','recoverWorld',JSON.stringify({identifier:p.id,folder:a.worldFolder,preferred:a.worldBackup})):'';
 modal(d.title,`<p>${esc(a.exitMessage)}</p><p class="muted">${esc(d.advice)}</p>
    <div class="row wrap">${extra}${btn('Журнал игры','file','log',p.id)}</div>${recovery}`,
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
 profilesById=new Map(s.profiles.map(p=>[p.id,p]));
 settingsReady=true;
 applyTheme(s.theme);
 if(!by(s.target)||by(s.target).loader==='vanilla') s.target=(selected()?.loader!=='vanilla'&&selected()?.id)||s.profiles.find(p=>p.loader!=='vanilla')?.id||'';
 document.documentElement.classList.toggle('reduce-motion',s.reduceMotion);
 activity(live);if(redraw) render();
}
const profileMenu=$('#profile-menu'),shortcuts=$('.profile-builds');
let buildScroll=0;
shortcuts.addEventListener('scroll',()=>{if(profileMenu.matches(':popover-open'))buildScroll=shortcuts.scrollTop;});
profileMenu.addEventListener('toggle',e=>{
 if(e.newState==='open')shortcuts.scrollTop=buildScroll;
});
let shortcutProfiles;
function syncShortcuts(){
 // Navigation changes the selection. Only a new snapshot replaces the profiles.
 if(shortcutProfiles!==s.profiles){
  const sorted=[...s.profiles].sort((a,b)=>collator.compare(a.name,b.name)||a.id.localeCompare(b.id));
  shortcuts.innerHTML=sorted.map(p=>`<button class="shortcut" ${attr('open',p.id)} title="${esc(p.name)}">${cover(p)}<span class="truncate">${esc(p.name)}</span></button>`).join('');
  shortcutProfiles=s.profiles;
 }
 const active=$('[aria-current]',shortcuts);
 if(active?.dataset.key===s.detail)return;
 active?.removeAttribute('aria-current');
 if(s.detail)$('[data-key="'+CSS.escape(s.detail)+'"]',shortcuts)?.setAttribute('aria-current','page');
}
function chrome(){
 if(!$('#brand').childElementCount)$('#brand').innerHTML=logo+'<span>Minecraft</span>';
 $('#brand').dataset.do='home';
 if(!$('#window-controls').childElementCount)$('#window-controls').innerHTML=[['minimize','Свернуть'],['maximize','Развернуть или восстановить'],['close','Закрыть']]
  .map(([i,t])=>`<button class="${i}" ${attr('window',i)} title="${t}" aria-label="${t}">${ico(i)}</button>`).join('');
 const route=({detail:'home'})[s.route]||s.route;
 const nav=$('#sections');
 if(!nav.childElementCount)nav.innerHTML=['home','discover','skins'].map(r=>
  `<button ${attr(r)} aria-label="${routes[r][0]}">${ico(routes[r][1])}<span>${routes[r][0]}</span><i class="nav-indicator" aria-hidden="true"></i></button>`).join('');
 const previous=$('[aria-current]',nav),next=$('[data-do="'+route+'"]',nav);
 if(previous!==next){
  const from=indicatorBounds(previous?.querySelector('.nav-indicator'));
  previous?.removeAttribute('aria-current');
  next?.setAttribute('aria-current','page');
  moveIndicator(from,next?.querySelector('.nav-indicator'));
 }
 if(!$('#utilities').childElementCount)$('#utilities').innerHTML=btn('','download','downloads',undefined,'icon ghost',false,'Загрузки и операции')+
  btn('','settings','settings',undefined,'icon ghost',false,'Настройки');
 const settingsButton=$('#utilities [data-do=settings]');
 settingsButton.disabled=!settingsReady;
 if(route==='settings')settingsButton.setAttribute('aria-current','page');
 else settingsButton.removeAttribute('aria-current');
 const person=$('#profile-button');
 const profileLabel='Профиль и сборки · '+s.nickname;
 if(person.title!==profileLabel||$('img',person)?.getAttribute('src')!==(s.face||'player.svg'))person.innerHTML=`<img width="26" height="26" alt="" src="${esc(s.face||'player.svg')}"><span class="truncate">${esc(s.nickname)}</span>${ico('down')}`;
 person.setAttribute('aria-label',profileLabel);
 person.title=person.getAttribute('aria-label');
 $('#profile-tools').innerHTML=`<strong class="truncate">${esc(s.nickname)}</strong><div class="row">
  ${btn('Назад','left','back',undefined,'compact',!index)}${btn('Вперёд','right','forward',undefined,'compact',index===history.length-1)}</div>
  ${btn('Профиль и настройки','settings','settings',undefined,'ghost compact',!settingsReady)}
  ${btn('Игровое время','clock','statistics',undefined,'ghost compact')}
  ${btn('Создать сборку','plus','create',undefined,'ghost compact')}`;
 syncShortcuts();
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
function compareBuilds(a,b){
 if(s.sort==='recent'){
  const first=s.recent.indexOf(a.id),second=s.recent.indexOf(b.id);
  if(first!==second)return first<0?1:second<0?-1:first-second;
 }
 return collator.compare(a.name,b.name);
}
function filterLibrary(){
 const grid=$('#instances .instance-grid'),needle=fold(s.query.trim());
 let found=false;
 for(const card of grid.children){
  const show=card.dataset.search.includes(needle);
  if(card.hidden===show)card.hidden=!show;
  if(show)found=true;
 }
 grid.hidden=!found;
 $('#library-empty').hidden=found;
}
function libraryRows(){
 const list=[...s.profiles].sort(compareBuilds);
 return `<div class="instance-grid${s.view==='list'?' list':''}">${list.map(p=>`<article data-build-context="${esc(p.id)}" data-search="${esc(fold(p.name+' '+p.edition))}" class="surface instance${p.id===s.selected?' selected':''}">
   <button class="instance-title" ${attr('open',p.id)} title="${esc(p.name)}">${artwork.picture(p,true)}<span class="instance-label"><strong class="card-name">${esc(p.name)}</strong>
   <small class="truncate">${cover(p)}${esc(loaders[p.loader])} · ${esc(p.version)}</small></span></button>
   ${slotItem(p)}
    ${btn('','more','buildMenu',p.id,'icon card-actions',false,'Действия · '+p.name)}
   ${btn('','triangle','play',p.id,'icon subtle-play',false,`Запустить сборку «${p.name}»`)}</article>`).join('')}</div>
   <div id="library-empty" hidden>${empty('search','Сборки не найдены','Попробуй другое название, версию или загрузчик.')}</div>`;
}
const featured=()=>by(s.recent[0])||selected()||s.profiles[0];
function libraryFooter(){
 const footer=$('#library-footer');
 const h=featured();
 footer.hidden=s.route!=='home'||!h;
 footer.innerHTML=footer.hidden?'':`${btn('Игровое время','clock','statistics',undefined,'ghost compact')}${btn('Копии миров','box','backups',h.id,'ghost compact')}${btn('Корзина','trash','trash',undefined,'ghost compact')}<span class="build-number">Java Edition · ${esc(s.launcherUpdate?.current||'')}</span>`;
}
function home(){
 const h=featured();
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
const {catalogTarget,catalogChoice,switchCatalog,discover,catalogLoad,catalogCommit,markInstalled,matchesTarget,
       watchCatalogEnd,cancelSearch,queueSearch,leaveCatalog}=createCatalog({$,s,by,selected,btn,rpc,handle});
const {content,modList,filterModRows,paintModRows,releaseMods,reloadMods,syncModSelection,
       setModConflictJump,showConflictMod,returnModUpdates}=createModContent({
 $,s,main,btn,by,locked,rpc,render,closeModal,notify,
});
function detail(){
 const p=current();
 if(!p) return `<div class="page">${empty('box','Сборка не найдена','Возможно, она уже удалена.',btn('К библиотеке','left','home'))}</div>`;
 return `<section class="page detail-page"><div class="row instance-hero" data-build-context="${esc(p.id)}">${artwork.picture(p)}${cover(p,'large')}<div class="detail-name"><h1>${esc(p.name)}</h1><p class="sub">${esc(p.edition)}</p></div>
 <div class="row detail-actions">${btn('Играть','triangle','play',p.id,'primary')}${btn('','more','buildMenu',p.id,'icon',false,'Действия со сборкой')}</div></div>
 <div class="tabs">${[['overview','Обзор'],['content','Контент'],['settings','Настройки']].map(([k,t])=>`<button type="button" ${attr('tab',k)} aria-current="${s.tab===k}">${t}<span class="tab-indicator" aria-hidden="true" ${s.tab===k?'':'hidden'}></span></button>`).join('')}</div>
 <div class="detail-body">${detailBody(p)}</div></section>`;
}
function detailBody(p){
 if(s.tab==='content')return contentTabs(s.contentKind)+(s.contentKind==='mod'?content(p):packContent.pane());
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
   ${section('palette','Оформление','<p>Обложка, иконка, цвет акцента и скриншоты из игры.</p>'+foot(btn('Оформление','palette','coverEdit',p.id)))}
   ${section('cube','Java для сборки',`<p class="runtime-info">${esc(p.javaOverride??'Общая настройка')||'Автоматически'}</p>`+foot(btn('Выбрать Java','folder','javaList',p.id)))}
   ${section('folder','Файлы и перенос','<p>Создай копию или экспортируй сборку с её настройками.</p>'+foot(btn('Копировать','copy','copy',p.id),btn('Экспорт ZIP','download','exportBuild',p.id)))}
   ${section('trash','Удаление сборки','<p>Сборка и её миры останутся в корзине до окончательного удаления.</p>'+foot(btn('Удалить сборку','close','delete',p.id,'danger')))}</div>`;
}
function settings(){
 const recommended=s.recommendedMemory?`<small class="muted">Рекомендуемый объём для этого ПК — ${new Intl.NumberFormat('ru').format(s.recommendedMemory)} МБ.</small>`:'';
 return `<section class="page settings-page">${head('Настройки','Параметры по умолчанию для Minecraft Java Edition')}${themePicker(s.theme)}<div class="stack settings-grid">
   ${section('sliders','Параметры игры',`<div class="fields">${field('Ник в игре',input('nickname',s.nickname,'maxlength="16"'))}
   ${field('Память по умолчанию, МБ',input('memory',s.memory,'type="number"')+recommended)}
  ${field('Java',`<div class="row">${input('java',s.java,'placeholder="Автоматический выбор"')}${btn('Выбрать','folder','pickJava')}${btn('Найти','search','javaList')}</div><small class="muted">Указанный путь используется для игры и загрузчика. Очисти поле для автоматического выбора.</small>`,true)}</div>`
   +checkbox('reduced-motion','Уменьшить анимации интерфейса',s.reduceMotion)+foot(btn('Сохранить настройки','check','saveSettings',undefined,'primary')))}
   ${updateSettings()}
   ${section('box','Восстановление и перенос','<p>В JSON сохраняются ник, память, тема, анимации и автообновление. Путь к Java и ключи скинов останутся на этом ПК.</p>'
    +foot(btn('Экспорт настроек','download','exportPreferences'),btn('Импорт настроек','upload','importPreferences'),btn('Корзина сборок','box','trash'),btn('Копии миров','download','backups')))}
   ${section('folder','Версии и файлы','<p>Обнови список доступных версий игры и мод-загрузчиков.</p>'+foot(btn('Обновить список','refresh','versions'),btn('Папка лаунчера','folder','folder')))}
   ${s.canCreatePortable?section('copy',s.portable?'Portable · переносная версия':'Переносная версия',
     '<p>'+(s.portable?'Данные хранятся в папке data рядом с лаунчером. ':'')+'Скопируй лаунчер и выбранные сборки на другой диск или флешку.</p>'
     +foot(btn('Создать переносную копию','copy','createPortable'))):''}
   </div></section>`;
}
const {updateSettings,updateFlow,skipUpdate,installUpdate,showUpdateRelease}=createUpdater({s, $, rpc, notify, dialog, updateDialog, section, foot, checkbox, btn, ico, esc});
const skinModels=[['default','Обычные руки'],['slim','Тонкие руки']];
const getLook=id=>s.appearance?.looks?.find(look=>look.id===id);
const motionQuery=matchMedia('(prefers-reduced-motion: reduce)');
const motionAllowed=()=>!document.documentElement.classList.contains('reduce-motion')&&!motionQuery.matches;
function indicatorBounds(marker){
 // Only the default theme renders sliding underline indicators.
 if(marker&&!document.documentElement.dataset.theme&&motionAllowed())return marker.getBoundingClientRect();
}
function moveIndicator(from,marker){
 if(!from?.width||!marker)return;
 marker.getAnimations().forEach(animation=>animation.cancel());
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
  ${look.custom?`<div class="look-actions">${btn('Редактировать','palette','skinEdit',look.id,'compact')}${btn(look.cape?'Заменить плащ':'Добавить плащ','shirt','skinCape',look.id,'compact')}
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
   ${avatarViewport('avatar',getLook(s.look))}<p id="avatar-hint"><span>Вращай мышью или стрелками</span><span class="hint-divider"> · </span><span>Масштаб колёсиком</span></p></div>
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
 if(s.query&&$('#instances'))filterLibrary();
 const modHeader=$('.mods-controls',main);
 if(modHeader){
  modHeader.parentElement.classList.toggle('is-pinned',pinned);
  modHeaderSize.observe(modHeader);
 }
 artwork.sync();paintModRows();packContent.paint();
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
async function switchBuildTab(key,kind=s.contentKind){
 const body=$('.detail-body',main),p=current();
 if(!body||!p)return;
 if(s.tab!==key||kind!==s.contentKind){
  if(kind!==s.contentKind){packContent.reset();s.contentKind=kind;}
  const previous=indicatorBounds($('.tabs button[aria-current=true] .tab-indicator',main));
  closeSelect();modHeaderSize.disconnect();modList.clear();
  s.tab=key;
  for(const tab of main.querySelectorAll('.tabs [data-do=tab]')){
   const active=tab.dataset.key===key;
   tab.setAttribute('aria-current',String(active));
   $('.tab-indicator',tab).hidden=!active;
  }
  // Keep the hero (including custom artwork and its slideshow), tabs and keyboard focus.
  body.innerHTML=detailBody(p);
  if(motionAllowed())body.firstElementChild?.classList.add('view-enter');
  const controls=$('.mods-controls',body);
  if(controls)modHeaderSize.observe(controls);
  paintModRows();mountSelects(body);
  moveIndicator(previous,$('.tabs button[aria-current=true] .tab-indicator',main));
 }
 if(key==='content'){
  if(s.contentKind==='mod')await reloadMods();
  else await packContent.reload();
 }
}
async function navigate(route,id=null,push=true){
 if(route==='detail'&&!by(id)){route='home';id=null;}
 const kind=route==='discover'?(id||'mod'):null;
 const detail=route==='detail'?id:null;
 const changed=s.route!==route||s.detail!==detail||(kind&&kind!==s.catalog.kind);
 if(changed)s.modConflictJump=null;
 if(changed&&s.route==='discover')leaveCatalog();
 if(changed&&s.route==='detail'){releaseMods();packContent.reset();}
 if(push&&changed){history=[...history.slice(0,index+1),[route,id]];index++;}
 if(route==='detail'&&s.detail!==id){
  s.contentKind=by(id).loader==='vanilla'?'resourcepack':'mod';
  s.tab='overview';s.mods=null;s.modUndo=null;s.modNames.clear();s.modQuery='';s.modFilter='all';s.filtered=null;s.selected=id;
  s.packTarget=id;
  if(by(id).loader!=='vanilla')s.target=id;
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
const pickFiles=createPicker({$,dialog,esc,field,input,search,loading,ico,fold,modal,closeModal,rpc,val});
dialog.addEventListener('cancel',e=>{
 e.preventDefault();
 if(dialog.dataset.submitting){if(s.activity.operation&&!s.activity.cancelling)handle('cancelJob',s.activity.operation);}
 else closeModal();
});
function versionsSummary(changes){
 return `<ul class="mod-update-summary">${changes.map(change=>`<li><strong>${esc(change.title)}</strong><span>${esc(change.old)} → ${esc(change.new)}${change.enabled?'':' · останется отключённым'}</span></li>`).join('')}</ul>`;
}
async function confirmPlan(d,done,back,commit=args=>rpc('commit',args)){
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
   closeModal(true);const result=await commit(args);if(done)await done(result);
  }});
}
const {switchModVersion,bulkModUpdates}=createVersions({$,s,by,current,dialog,rpc,modal,closeModal,showModText,paintCancel,mountSelects,closeSelect,checkbox,field,select,esc,val,notify,reloadMods,confirmPlan,setModConflictJump,showConflictMod,reportError});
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
 const route=s.route,detail=s.detail,kindAtOpen=s.catalog.kind,form=dialog.open?$('form',dialog):null;
 const x=await rpc('project',{project:key}),pics=(x.gallery||[]).map(p=>media(p.url)).filter(Boolean);
 if(s.route!==route||s.detail!==detail||s.catalog.kind!==kindAtOpen||form!==(dialog.open?$('form',dialog):null))return;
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
  ${item('Открыть сборку','cube','open')}${item('Оформление','palette','coverEdit')}${item('Открыть папку','folder','folder')}<hr>
  ${item('Копировать сборку','copy','copy')}${item('Экспорт ZIP','download','exportBuild')}<hr>${item('Удалить сборку','trash','delete',true)}`;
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
const artwork=coverTools({by,esc,rpc,modal,closeModal,pickFiles,notify,refresh,dialog,motionAllowed,locked,featured});
function discardStalePlan(plan,kind,identifier){
 if(matchesTarget(kind,identifier)&&!dialog.open&&!updateDialog.open)return false;
 if(plan?.token)rpc('cancel',{token:plan.token}).catch(()=>{});
 return true;
}
const packContent=createPackContent({$,s,btn,rpc,notify,modal,closeModal,pickFiles,confirmPlan,navigate,dialog});
const actions={
 ...packContent.actions,
 contentKind:kind=>switchBuildTab('content',kind),
 coverEdit:artwork.edit,
 packKind:kind=>{if(kind!==s.catalog.kind&&Object.hasOwn(catalogKinds,kind))return navigate('discover',kind);},
 async packPlan(project){
  const kind=s.catalog.kind,identifier=catalogTarget()?.id;
  const plan=await rpc('pack_plan',{kind,project,identifier});
  if(discardStalePlan(plan,kind,identifier))return;
  const complete=async result=>{
   if(result.confirm)return confirmPlan(result,async id=>{await refresh(false);await navigate('detail',id);notify('Модпак установлен.');});
   markInstalled(kind,identifier,[project]);
   notify(result.warning||((result.existing?'Уже установлено · ':'Установлено · ')+result.installed),Boolean(result.warning));
  };
  if(plan.existing)return complete(plan);
  await confirmPlan(plan,complete,undefined,catalogCommit(kind,identifier,project));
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
  const grid=$('#instances .instance-grid');
  grid.classList.toggle('list',key==='list');
  if(motionAllowed())grid.animate([{opacity:.78},{opacity:1}],{duration:165,easing:'ease-out'});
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
  if(!hit||!by(identifier))return;
  const plan=await rpc('install',{identifier,project:key,title:hit.title});
  if(discardStalePlan(plan,'mod',identifier))return;
  const complete=async result=>{
   notify(plan.existing?'Мод уже установлен.':'Мод установлен.');
   const installed=Array.isArray(result)?result:result.installed;
   const profile=by(identifier);
   if(profile&&Number.isInteger(result.modCount)){
    profile.modCount=result.modCount;
    if(s.route==='home'&&profile===(by(s.recent[0])||selected()||s.profiles[0])){
     $('.feature .edition').innerHTML=featuredInfo(profile);
    }
   }
   if(Array.isArray(installed))await markInstalled('mod',identifier,installed);
   if(s.detail===identifier&&s.tab==='content')await reloadMods();
  };
  if(plan?.existing)return complete(plan);
  await confirmPlan(plan,complete,undefined,catalogCommit('mod',identifier,key));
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
 createPortable:async()=>{
  const picked=await pickFiles('portable');
  if(!picked)return;
  const path=picked.paths[0];
  modal('Создать переносную копию',`<div class="stack">
   <p class="sync-note">${esc(path)}${path.endsWith('\\')?'':'\\'}MinecraftLauncher-Portable</p>
   <p>В копию войдут сохранённые настройки, общие файлы всех версий игры, скачанная лаунчером Java, скины и плащи. Для внешней Java включится автоматический выбор.</p>
   <p><strong>Только для личного использования.</strong> Копия содержит ключи публикации скинов. С ними можно менять скины от твоего имени. Не передавай эту папку другим.</p>
   ${s.profiles.length?'<h3>Сборки с модами и мирами</h3>'+s.profiles.map((p,i)=>checkbox('portable-'+i,p.name+' · '+p.edition,true)).join(''):''}
   </div>`,{icon:'copy',label:'Создать копию',inlineErrors:true,submit:async()=>{
    const identifiers=s.profiles.filter((_,i)=>$('#portable-'+i,dialog).checked).map(p=>p.id);
    const options=$('.modal-body',dialog);
    options.inert=true;
    let target;
    try{target=await rpc('create_portable',{path,identifiers});}
    finally{options.inert=false;}
    modal('Переносная копия готова',`<p>Запусти MinecraftLauncher.exe из новой папки.</p><p class="sync-note">${esc(target)}</p>`,{icon:'check'});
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
  filterLibrary();
 }
 if(x.id==='mod-search'){s.modQuery=x.value;modList.search(s.mods?.length,filterModRows);}
 if(x.id==='pack-search')packContent.filter(x.value);
 if(x.id==='catalog-search')queueSearch(x.value);
});
document.addEventListener('change',e=>{
 const x=e.target;
 if(x.name==='launcher-theme')saveTheme(x,s,rpc,artwork.sync).catch(reportError);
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
 if(x.id==='library-sort'){
  s.sort=x.value;
  const grid=$('#instances .instance-grid');
  grid.replaceChildren(...[...grid.children].sort((a,b)=>compareBuilds(by(a.dataset.buildContext),by(b.dataset.buildContext))));
 }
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
 if(p&&s.route==='detail'&&s.tab==='content'&&s.contentKind!=='mod'){
  try{await packContent.importPacks(files);}catch(e){reportError(e);}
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
