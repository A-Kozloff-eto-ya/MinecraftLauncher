import {ModList} from './mod_list.js';
import {attr,collator,empty,esc,fold,loading,media,modIcon,search,select} from './ui.js';

export function createModContent({$,s,main,btn,by,locked,rpc,render,closeModal,notify}){
 async function loadIcons(group,items){
  const names=items.filter(m=>m.lazyIcon).map(m=>m.file);
  if(!names.length)return;
  const rows=[...group.children];
  try{
   const icons=await rpc('mod_icons',{identifier:s.detail,names});
   for(const [index,row] of rows.entries()){
    if(!row.isConnected)continue;
    const mod=items[index],url=mod.lazyIcon&&media(icons[mod.file]);
    if(url)row.querySelector('.mod-image').outerHTML=modIcon(url,mod.name);
   }
  }catch{
   // A missing thumbnail leaves the initial in place, without blocking the mod list.
  }
 }
 const modList=new ModList(main,modRow,fold,loadIcons);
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
  try{response=await rpc('mods',{identifier:id,include_undo:true,lazy_icons:true});}
  catch(error){
   if(s.detail!==id||request!==modRequest)return;
   const results=$('#mod-results');
   if(results)results.innerHTML=empty('warning','Не удалось прочитать список модов',error.message,btn('Проверить файлы','refresh','repair',id));
   throw error;
  }
  if(s.detail!==id||request!==modRequest) return;
  const mods=Array.isArray(response)?response:response.mods;
  const profile=by(id);
  if(profile)profile.modCount=mods.filter(mod=>mod.enabled).length;
  for(const mod of mods)mod.search=fold(`${mod.name} ${mod.file}`);
  s.modUndo=response.undo||null;
  s.mods=mods;s.modNames=new Set(mods.filter(x=>s.modNames.has(x.file)).map(x=>x.file));
  paintModRows();
  const undo=$('#mod-undo');if(undo)undo.innerHTML=modUndoAction();
 }
 function releaseMods(){
  modRequest++;
  modList.clear();
  s.mods=s.filtered=s.modUndo=s.modConflictJump=null;
  s.modNames.clear();
 }
 return {content,modList,filterModRows,paintModRows,releaseMods,reloadMods,syncModSelection,
         setModConflictJump,showConflictMod,returnModUpdates};
}
