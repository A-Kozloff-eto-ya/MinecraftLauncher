import {attr,empty,esc,field,fold,ico,loading,modIcon,search,select} from './ui.js';
import {catalogKinds} from './pack_catalog.js';

export function contentTabs(kind){
 const tabs=['mod','shader','resourcepack'].map(key=>{
  const item=catalogKinds[key];
  return `<button type="button" class="catalog-tab" ${attr('contentKind',key)} aria-pressed="${key===kind}">${ico(item.icon)}${item.label}</button>`;
 });
 return `<div class="catalog-tabs content-tabs" role="group" aria-label="Контент сборки">${tabs.join('')}</div>`;
}

export function createPackContent({$,s,btn,rpc,notify,modal,closeModal,pickFiles,confirmPlan,navigate,dialog}){
 let data=null,serial=0,query='',updates=new Map();
 const context=()=>({identifier:s.detail,kind:s.contentKind});
 const visible=ctx=>s.route==='detail'&&s.detail===ctx.identifier&&s.tab==='content'&&s.contentKind===ctx.kind;
 const parameters=file=>{
  const item=data?.items.find(i=>i.file===file);
  if(!item)throw Error('Обнови список наборов.');
  return {...context(),filename:file,stamp:item.stamp};
 };
 function reset(){
  serial++;data=null;query='';updates.clear();
 }
 function pane(){
  return `<div class="mods-pane pack-pane">
   <div class="mods-controls">
    <div class="toolbar wrap">${search('pack-search',s.contentKind==='shader'?'Поиск шейдеров':'Поиск ресурспаков',query)}
    ${btn('Проверить обновления','refresh','packUpdates',undefined,'compact')}
    ${btn('Найти в каталоге','compass','packDiscover',undefined,'compact')}
    ${btn('Добавить ZIP','upload','importPacks',undefined,'compact')}
    ${btn('','folder','packFolder',undefined,'icon',false,'Открыть папку наборов')}</div>
    <div id="pack-hint" class="muted" role="status"></div>
   </div>
   <div id="pack-results">${loading()}</div>
  </div>`;
 }
 function row(item,index,enabled){
  const {name,file,project,version}=item;
  const shader=s.contentKind==='shader',active=item.enabled,update=updates.get(file);
  const title=project?`<button class="result-title truncate" ${attr('project',project)}>${esc(name)}</button>`:
    `<span class="result-title truncate">${esc(name)}</span>`;
  const state=active?(shader?'Активен':'Включён · Приоритет '+(index+1)):'Отключён';
  const position=(direction,text,disabled)=>btn('',direction,disabled?'none':direction==='up'?'packUp':'packDown',file,'icon compact',disabled,text+' · '+name);
  const move=!shader&&active&&enabled>1?position('up','Повысить приоритет',index===0)+position('down','Понизить приоритет',index===enabled-1):'';
  const action=active?'Отключить':shader?'Выбрать':'Включить';
  const info=version|| (item.folder?'Папка':project?'Каталог':'Локальный ZIP');
  return `<article class="result surface installed-result pack-row" data-enabled="${active}">
    ${modIcon(item.icon,name)}<div class="result-details">${title}
    <span class="meta"><span class="mod-state ${active?'enabled':''}">${esc(info)} · ${state}</span></span>
    <small class="muted truncate" title="${esc(file)}">${esc(file)}</small></div>
    <div class="row mod-row-actions">${move}
    ${item.folder?'':btn(update?'Обновить до '+update:version?'Сменить версию':'Найти версии',update?'refresh':'search','packVersions',file,'compact '+(update?'primary':'ghost'))}
    ${btn(action,'',active?'packDisable':'packEnable',file,'compact')}
    ${btn('','close','removePack',file,'icon danger',false,'Убрать из сборки · '+name)}</div></article>`;
 }
 function paint(){
  const target=$('#pack-results');
  if(!target||!data)return;
  const shader=s.contentKind==='shader';
  const hint=shader?'Можно выбрать один шейдер. Для работы нужен '+({optifine:'OptiFine',oculus:'Oculus',iris:'Iris'}[data.engine]||'Iris')+'.':
    'Чем выше ресурспак, тем выше его приоритет. Меняй порядок стрелками.';
  $('#pack-hint').textContent=hint+(data.offline?' Каталог недоступен. Показаны локальные файлы.':'');
  const enabled=data.items.filter(i=>i.enabled).length;
  const filter=fold(query.trim());
  const rows=data.items.map((item,index)=>fold(item.name+' '+item.file).includes(filter)?row(item,index,enabled):'').join('');
  target.innerHTML=rows?`<div class="result-list">${rows}</div>`:filter?
   empty('search','Ничего не найдено','Попробуй другой запрос.'):
   empty(catalogKinds[s.contentKind].icon,shader?'Шейдеров пока нет':'Ресурспаков пока нет','Выбери проект в каталоге или добавь ZIP с компьютера.');
 }
 async function reload(){
  const ctx=context(),request=++serial;
  if(!visible(ctx))return;
  const current=()=>visible(ctx)&&request===serial;
  try{
   const local=await rpc('packs',ctx);
   if(!current())return;
   const previous=new Map(data?.items.map(i=>[i.file,i]));
   data=local;
   for(const item of data.items){
    const old=previous.get(item.file);
    if(old?.stamp===item.stamp&&old?.version&&!item.version){
     Object.assign(item,{name:old.name,icon:old.icon,project:old.project,version:old.version});
    }
   }
   paint();
   if(local.items.some(i=>!i.folder&&!i.version)){
    rpc('packs',{...ctx,details:true}).then(full=>{
     if(current()){data=full;paint();}
    }).catch(error=>{if(current())notify(error.message,true);});
   }
  }catch(error){
   if(!current())return;
   if(data)notify(error.message,true);
   else $('#pack-results').innerHTML=empty('warning','Не удалось прочитать наборы',error.message,btn('Повторить','refresh','reloadPacks'));
  }
 }
 async function change(args,action){
  await rpc('pack_change',{...args,action});
  if(visible(args)){
   if(action==='remove')updates.delete(args.filename);
   await reload();
  }
 }
 async function importPacks(paths){
  const ctx=context();
  paths=paths?.length?paths:(await pickFiles('pack_import'))?.paths;
  if(!paths?.length||!visible(ctx))return;
  const plan=await rpc('import_packs',{...ctx,paths});
  await confirmPlan(plan,async count=>{
   if(visible(ctx))await reload();
   notify('Добавлено наборов: '+count+'.');
  });
 }
 async function versions(file){
  const args=parameters(file);
  const result=await rpc('pack_versions',args);
  if(!visible(args)||dialog.open)return;
  if(!result.versions.length)return notify('Других стабильных версий для этой сборки нет.');
  const options=result.versions.map(v=>[v.id,v.version+(v.date?' · '+v.date:'')]);
  modal(result.title,field('Стабильная версия',select('pack-version',options,options[0][0])),{
   label:'Далее',eyebrow:'Установлено · '+result.current,icon:'refresh',submit:async()=>{
    const plan=await rpc('pack_version_plan',{...args,version:$('#pack-version').value});
    closeModal(true);
    await confirmPlan(plan,async result=>{
     if(visible(args)){updates.delete(file);await reload();}
     notify(result?.warning||'Версия изменена.',Boolean(result?.warning));
    });
   }
  });
 }
 const actions={
  reloadPacks:reload,importPacks:()=>importPacks(),packVersions:versions,
  packFolder:()=>rpc('pack_folder',context()),
  packDiscover:()=>{s.packTarget=s.detail;return navigate('discover',s.contentKind);},
  packEnable:file=>change(parameters(file),'enable'),packDisable:file=>change(parameters(file),'disable'),
  packUp:file=>change(parameters(file),'up'),packDown:file=>change(parameters(file),'down'),
  removePack(file){
   const args=parameters(file);
   modal('Убрать из сборки?',`<p>${esc(file)}</p><p class="muted">${s.demo?'Изменится только демоверсия.':'Копия сохранится в папке сборки .launcher-pack-backups.'}</p>`,{
    label:'Убрать',danger:true,icon:'trash',submit:async()=>{await change(args,'remove');closeModal(true);}
   });
  },
  async packUpdates(){
   const ctx=context(),result=await rpc('pack_updates',ctx);
   if(!visible(ctx))return;
   updates=new Map(result.updates.filter(u=>data?.items.some(i=>i.file===u.file&&i.stamp===u.stamp)).map(u=>[u.file,u.version]));
   paint();
   if(result.offline)return notify('Каталог недоступен. Попробуй проверить позже.',true);
   const count=updates.size;
   const skipped=(result.local||0)+(result.unavailable||0);
   notify((count?'Доступно обновлений: '+count+'.':'Обновлений не найдено.')+(skipped?' Не проверено: '+skipped+'.':''));
  }
 };
 return {pane,paint,reset,reload,actions,importPacks,filter:value=>{query=value;paint();}};
}
