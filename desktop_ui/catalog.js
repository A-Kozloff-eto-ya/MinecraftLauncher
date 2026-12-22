import {catalogKinds,catalogFilters} from './pack_catalog.js';
import {catalogText,summaryText} from './rich_text.js';
import {attr,collator,cover,empty,esc,field,fold,ico,loaderNames,loading,modIcon,search,select} from './ui.js';

export function createCatalog({$,s,by,selected,btn,rpc,handle}){
 let searchTimer;
 function queueSearch(value){
  s.catalog.query=value;
  clearTimeout(searchTimer);
  searchTimer=setTimeout(()=>handle('search'),420);
 }
 // Retain the last painted rows during short refreshes. They cannot be activated with stale data.
 function pendingResults(root,action=''){
  if(!root)return;
  if(!root.querySelector(':scope > .pending')){
   for(const node of root.children)node.inert=true;
   root.insertAdjacentHTML('afterbegin',loading(action));
  }
 }
 const counts=new Intl.NumberFormat('ru',{notation:'compact',maximumFractionDigits:1});
 let installing;
 function matchesTarget(kind,identifier){
  return s.route==='discover'&&s.catalog.kind===kind&&catalogTarget()?.id===identifier;
 }
 function catalogAction(id,installed){
  if(installing?.project===id&&matchesTarget(installing.kind,installing.identifier))
   return btn('Установка…','','none',undefined,'',true);
  return installed?btn('Установлен','check','none',undefined,'',true):btn('Установить','plus',s.catalog.kind==='mod'?'install':'packPlan',id,'primary');
 }
 function updateCard(id){
  const card=$(`#catalog-results .result-list:not([inert]) [data-project="${CSS.escape(id)}"]`);
  if(!card)return;
  const installed=s.catalog.installed.has(id);
  card.dataset.installed=String(installed);
  card.lastElementChild.outerHTML=catalogAction(id,installed);
 }
 function catalogCommit(kind,identifier,project){
  return async args=>{
   installing={kind,identifier,project};
   if(matchesTarget(kind,identifier))updateCard(project);
   try{return await rpc('commit',args);}
   finally{
    installing=null;
    if(matchesTarget(kind,identifier))updateCard(project);
   }
  };
 }
 function markInstalled(kind,identifier,projects){
  if(!matchesTarget(kind,identifier))return;
  const c=s.catalog,previous=c.installed;
  if(c.visibility==='installed')return catalogLoad();
  c.installed=kind==='mod'?new Set(projects):new Set([...previous,...projects]);
  paintCatalog(previous);
 }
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
  const hero=`<div class="surface catalog-hero" data-kind="${kind}"><h1>Каталог</h1><p>${info.hint}</p><div class="catalog-tabs" role="group" aria-label="Тип контента">${tabs}</div></div>`;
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
   const results=$('#catalog-results');
   // Never leave the previous build's installation badges under a new target.
   if(results&&c.targetId!==p?.id)results.replaceChildren();
   Object.assign(c,{targetId:p?.id,hits:[],seen:new Set(),installed:new Set(),offset:0,total:0});
   if(results)results.scrollTop=0;
  }
  if(c.visibility==='installed'){
   const serial=++c.serial;
   Object.assign(c,{loading:true,request:'local-'+serial,error:null,stopped:false});
   paintCatalog();
   try{
    const data=await rpc('mods',{identifier:p.id,catalog_only:true});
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
   c.offset+=d.hits.length;c.total=d.hits.length?d.total_hits:c.offset;
   // A commit can finish while this page is in flight, including its dependencies.
   const installed=new Set(d.installed);
   if(c.installed!==oldInstalled)for(const id of c.installed)installed.add(id);
   c.installed=installed;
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
    updateCard(id);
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
 function leaveCatalog(){
  cancelSearch();
  catalogObserver?.disconnect();
  catalogObserver=null;
  Object.assign(s.catalog,{hits:[],seen:new Set(),installed:new Set(),total:0,offset:0});
 }
 return {catalogTarget,catalogChoice,switchCatalog,discover,catalogLoad,catalogCommit,markInstalled,matchesTarget,
         watchCatalogEnd,cancelSearch,queueSearch,leaveCatalog};
}
