export function createPicker({$,dialog,esc,field,input,search,loading,ico,fold,modal,closeModal,rpc,val}){
const pickerConfig={
 portable:['Куда сохранить копию?','Будет создана папка MinecraftLauncher-Portable'],
 cover:['Выбрать изображение','PNG, JPG или WebP · до 24 МБ'],
 prefs_import:['Импорт настроек','Настройки лаунчера · JSON'],
 prefs_export:['Экспорт настроек','Настройки лаунчера · JSON'],
 build_import:['Импорт сборки','Архив ZIP или модпак (.mrpack)'],
 build_export:['Сохранить сборку','Архив ZIP'],
 mod_import:['Добавить моды','JAR, ZIP, RAR или 7z'],
 pack_import:['Добавить наборы','Архивы ZIP'],
 mod_export:['Сохранить моды','Архив ZIP'],
 texture:['Выбрать текстуру','Изображение PNG'],
 java:['Выбрать Java','Исполняемый файл java.exe или javaw.exe'],
};
function pickFiles(purpose,{filename='',initial}={}){
 return new Promise(resolve=>{
  const [title,format]=pickerConfig[purpose],saving=purpose.endsWith('_export'),multiple=['mod_import','pack_import'].includes(purpose);
  const folder=purpose==='portable',confirmLabel=folder?'Выбрать папку':saving?'Сохранить':'Открыть';
  let page=null,picked=new Set(),places=[],replaceTarget=null,serial=0,limit=120,browsing=false;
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
     ${saving?field(purpose==='prefs_export'?'Имя файла':'Имя архива',input('file-name',filename,'required maxlength="200"')):`<small class="muted" id="file-selected">${esc(format)}</small>`}
     <p id="file-notice" class="picker-notice" role="status" hidden></p>
    </div></div>`,{
    label:confirmLabel,icon:saving?'download':'folder',eyebrow:format,wide:true,
    cancel:()=>resolve(null),
    submit:async()=>{
     if(!page||browsing||address.value!==page.path)return;
     if(folder){done({paths:[page.path]});return;}
     if(!saving){if(picked.size)done({paths:[...picked]});return;}
     let target;
     panel.inert=true;
     try{target=await rpc('file_target',{purpose,path:page.path,filename:val('file-name')});}
     finally{panel.inert=false;}
     if(!panel.isConnected||!dialog.open)return;
     if(target.exists&&replaceTarget!==target.path){
      replaceTarget=target.path;notice('Файл с таким именем уже есть. Подтверди замену или укажи другое имя.');
      submit.textContent='Подтвердить замену';return;
     }
     done({paths:[target.path],overwrite:target.exists&&replaceTarget===target.path});
    }});
  const panel=$('.file-picker',dialog),list=$('#file-list',panel),address=$('#file-address',panel),
    filter=$('#file-filter',panel),up=$('#file-up',panel),submit=$('button[type=submit]',dialog);
  const notice=message=>{const el=$('#file-notice',panel);el.hidden=!message;el.textContent=message||'';};
  const resetReplace=()=>{replaceTarget=null;submit.textContent=confirmLabel;notice('');};
  function syncSelection(){
   list.inert=browsing||address.value!==page?.path;
   submit.disabled=!page||list.inert||(!folder&&!saving&&!picked.size)||Boolean(dialog.dataset.submitting);
  }
  function draw(){
   if(!page)return;
   const needle=fold(filter.value.trim()),entries=page.entries.filter(item=>fold(item.name).includes(needle));
   list.innerHTML=entries.slice(0,limit).map(item=>`<button type="button" class="picker-row" data-path="${esc(item.path)}"
    aria-pressed="${picked.has(item.path)}">${ico(item.folder?'folder':'file')}<span>${esc(item.name)}</span>${item.folder?ico('right'):''}</button>`).join('')
    +(entries.length>limit?'<button type="button" class="btn ghost picker-more">Показать ещё</button>':'')
    +(!entries.length?'<p class="picker-empty muted">Подходящих файлов и папок нет.</p>':'');
   const status=$('#file-selected',panel);
   if(status)status.textContent=picked.size?`Выбрано файлов: ${picked.size}`:(multiple?'Можно выбрать несколько файлов.':format);
   if(status)status.title=status.textContent;
   syncSelection();
  }
  async function go(path,fallback=false){
   const request=++serial;
   browsing=true;resetReplace();syncSelection();
   list.setAttribute('aria-busy','true');
   try{
    const result=await rpc('file_browse',{purpose,path});
    if(!panel.isConnected||request!==serial)return;
    page=result;picked.clear();filter.value='';address.value=page.path;up.disabled=!page.parent;limit=120;
    resetReplace();draw();list.scrollTop=0;paintPlaces();
   }catch(error){
    if(!panel.isConnected||request!==serial)return;
    if(fallback){go();return;}
    if(!page)list.textContent='Папку не удалось открыть.';
    else address.value=page.path;
    notice(error.message);
   }finally{
    if(request===serial){
     browsing=false;list.removeAttribute('aria-busy');syncSelection();
    }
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
   syncSelection();
   if(status)status.title=status.textContent;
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
  address.addEventListener('input',()=>{resetReplace();syncSelection();});
  address.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();go(address.value);}});
  filter.addEventListener('input',()=>{limit=120;draw();});
  $('#file-name',panel)?.addEventListener('input',resetReplace);
  submit.disabled=true;
  rpc('file_places').then(result=>{if(panel.isConnected){places=result;paintPlaces();}}).catch(()=>{});
  go(initial,Boolean(initial));
 });
}
return pickFiles;
}
