const date=value=>value?new Date(value*1000).toLocaleString('ru',{dateStyle:'short',timeStyle:'short'}):'—';
const duration=n=>n>=3600?`${Math.floor(n/3600)} ч ${Math.floor(n/60)%60} мин`:n>=60?`${Math.floor(n/60)} мин`:`${n||0} с`;
const size=n=>n>=1073741824?(n/1073741824).toFixed(1)+' ГБ':(n/1048576).toFixed(1)+' МБ';

export function tools({s,btn,by,esc,rpc,modal,closeModal,field,input,select,val,notify,refresh,launchBuild,reloadMods,lines,pickFiles,dialog,$,locked}){
 const row=(name,meta='',actions='')=>`<article class="tool-row"><div><strong>${esc(name)}</strong><small>${esc(meta)}</small></div>${actions?`<div class="row wrap">${actions}</div>`:''}</article>`;
 const list=rows=>`<div class="tool-list">${rows.join('')||'<p class="muted">Пока пусто.</p>'}</div>`;
 const transferInfo=t=>t?.bytes?size(t.bytes)+' · Файлов загружено — '+t.completed:'';
 const builds=(id,except)=>field('Сборка',select('tool-target',s.profiles.filter(p=>p.id!==except).map(p=>[p.id,p.name+' · '+p.edition]),id));
 const copyName=folder=>field('Новая папка мира',input('world-name',folder+' (копия)','required maxlength="100"'));
 const reset=async message=>{closeModal(true);await refresh();notify(message);};
 let worlds=[],backups=[],snapshots=[],profile;
 const actions={
  async worlds(id){
   const data=await rpc('worlds',{identifier:id});
   profile=id;worlds=data.worlds;
   const body=list(worlds.map((w,i)=>row(w.title,[w.folder,w.version,date(w.date),w.message].filter(Boolean).join(' · '),
    (data.quick&&w.state!=='block'?btn('Играть','triangle','worldPlay',i,'compact primary'):'')+
    btn('Копировать','box','worldCopy',i,'compact')+btn('В архив','download','worldSave',i,'compact'))));
   modal('Миры',`<p class="muted">Миры из папки saves. ${data.quick?'Перед быстрым запуском сохранится копия.':'Открывай миры через меню одиночной игры.'}</p>`+body,
    {eyebrow:by(id).name,icon:'box',wide:true,footerExtra:btn('Резервные копии','box','backups',id)});
  },
  async worldPlay(i){
   const w=worlds[i],identifier=profile;
   modal('Запустить мир «'+w.title+'»?',`<p>${esc(w.message||'Перед запуском лаунчер сохранит резервную копию мира.')}</p>`,
    {label:'Играть',submit:async()=>{closeModal(true);await launchBuild({identifier,world:w.folder});}});
  },
  worldCopy(i){
   const w=worlds[i],identifier=profile;
   modal('Копировать мир',builds(identifier)+copyName(w.folder)+'<p class="muted">Название в игре сохранится. Оригинал останется на месте.</p>',
    {label:'Копировать',inlineErrors:true,submit:async()=>{
     await rpc('world_copy',{identifier,folder:w.folder,name:val('world-name'),target:val('tool-target')});
     closeModal(true);notify('Мир скопирован.');
    }});
  },
  async worldSave(i){
   const id=profile;
   closeModal();await rpc('world_backup',{identifier:id,folder:worlds[i].folder});
   await actions.backups(id);
  },
  async backups(id){
   profile=id||s.selected;backups=await rpc('backups');
   modal('Резервные копии',`<p class="muted">Все сборки · ${size(backups.reduce((n,b)=>n+(b.size||0),0))}. Восстановление создаёт отдельную папку мира.</p>`+
    list(backups.map((b,i)=>row(b.title,b.broken?'Не удалось прочитать архив':[b.build,date(b.date),size(b.size),b.reason].join(' · '),
     (!b.broken&&s.profiles.length?btn('Восстановить','refresh','worldRestore',i,'compact'):'')+btn('Удалить','trash','deleteBackup',i,'compact danger')))),
    {icon:'download',wide:true,footerExtra:btn('Автоочистка','sliders','retention')});
  },
  async retention(){
   const policy=await rpc('retention');
   const number=(key,max)=>input('keep-'+key,policy[key],'type="number" min="0" max="'+max+'" required step="1"');
   modal('Автоочистка копий',
    '<p>Для каждого мира всегда остаётся последняя автоматическая копия. Ручные архивы сохраняются. Ноль отключает соответствующий лимит.</p>'+
    field('Копий на мир · до 1000',number('count',1000))+
    field('Срок хранения, дней · до 3650',number('days',3650))+
    field('Общий объём автокопий, МБ · до 1 048 576',number('mib',1048576)),
    {label:'Проверить',inlineErrors:true,submit:async()=>{
     const limits=Object.fromEntries(['count','days','mib'].map(k=>[k,Number(val('keep-'+k))]));
     const result=await rpc('retention',{policy:limits});
     const summary=Object.values(limits).some(Boolean)?
      'По текущим правилам под удаление попадает '+result.count+' арх. ('+size(result.size)+'). Очистка выполняется после создания новой автоматической копии.':
      'Автоматическое удаление будет отключено.';
     modal('Сохранить правила?', '<p>'+esc(summary)+'</p>',
      {label:'Сохранить',inlineErrors:true,submit:async()=>{
       await rpc('retention',{policy:limits,save:true});closeModal(true);notify('Правила хранения сохранены.');
      }});
    }});
  },
  worldRestore(i){
   const b=backups[i];
   modal('Восстановить «'+b.title+'»',builds(by(b.profile)?.id||profile)+copyName(b.folder),
    {label:'Восстановить',inlineErrors:true,submit:async()=>{
     const identifier=val('tool-target');
     await rpc('restore_world',{identifier,key:b.key,name:val('world-name')});
     closeModal(true);await actions.worlds(identifier);
    }});
  },
  deleteBackup(i){
   const b=backups[i];
   modal('Удалить резервную копию?',row(b.title,date(b.date))+'<p>Вернуть этот архив будет нельзя. Сам мир останется на месте.</p>',
    {danger:true,label:'Удалить',submit:async()=>{await rpc('delete_backup',{key:b.key});await actions.backups(profile);}});
  },
  async statistics(){
   const stats=await rpc('statistics');
   const total=stats.reduce((n,p)=>n+(p.seconds||0)+(p.live||0),0);
   modal('Игровое время',`<p>Всего · ${duration(total)}</p><p class="muted">Считается время от запуска процесса игры до его закрытия, включая главное меню.</p>`+
    list(stats.sort((a,b)=>(b.seconds||0)-(a.seconds||0)).map(p=>row(p.name+' · '+duration((p.seconds||0)+p.live),
     `Запусков — ${p.count||0} · Последний — ${date(p.date)}${p.live?' · Сейчас в игре':' · Сессия — '+duration(p.duration)}`))));
  },
  async downloads(){
   const data=await rpc('downloads');
   modal('Загрузки и операции','<div id="job-now" class="pick-row" role="status"></div><h3>За этот сеанс</h3>'+
    list(data.recent.map(item=>row(item.title+' · '+item.outcome,[date(item.date),duration(item.seconds),transferInfo(item.transfers),item.detail].filter(Boolean).join(' · ')))),
    {icon:'clock',wide:true,footerExtra:btn('Обновить','refresh','downloads')});
   actions.paintJob(data.active);
  },
  paintJob(a){
   const box=$('#job-now',dialog);
   if(!box||!dialog.open||!a)return;
   box.innerHTML=row(a.busy?a.status||'Выполняется операция':'Активных загрузок нет',[a.progress==null?'':Math.round(a.progress*100)+'%',transferInfo(a.transfers)].filter(Boolean).join(' · '),
    a.operation?btn(a.cancelling?'Отмена…':'Отменить','close','cancelJob',a.operation,'compact',a.cancelling):'')+
     (a.transfers?.files||[]).map(f=>row(f.name,size(f.bytes)+(f.total?' из '+size(f.total):''))).join('');
  },
  async health(identifier){
   const d=await rpc('health',{identifier});
   modal('Состояние сборки',row(by(identifier).name,`${d.runtime} · Модов включено ${d.enabled} из ${d.mods} · Миров — ${d.worlds} · Свободно ${size(d.free)}`)+
    row('Java',d.java)+(d.issues.length?lines(d.issues):'<p>Проверка файлов установки и зависимостей не выявила проблем.</p>'),
    {icon:'sliders',wide:true,footerExtra:btn('Проверить файлы','refresh','repairFromTools',identifier)});
  },
  compare(identifier){
   modal('Сравнить с «'+by(identifier).name+'»',builds('',identifier),{label:'Сравнить',submit:async()=>{
    const other=val('tool-target'),a=by(identifier),b=by(other);
    const rows=await rpc('compare',{identifier,other});
    const pair=(x,y)=>`<div class="compare-row"><span>${esc(x)}</span><span>${esc(y)}</span></div>`;
    modal('Сравнение сборок',pair(a.name,b.name)+pair(a.edition,b.edition)+pair((a.memory||s.memory)+' МБ',(b.memory||s.memory)+' МБ')+
     '<h3>Различия модов · '+rows.length+'</h3>'+rows.map(r=>pair(r.left,r.right)).join(''),{icon:'list',wide:true});
   }});
  },
  async historyMods(id){
   profile=id;snapshots=await rpc('mod_history',{identifier:id});
   modal('История обновлений','<p>Выбери состояние перед обновлением. Лаунчер отменит и более поздние изменения версий.</p>'+
    list(snapshots.map((r,i)=>row(date(r.date)+' · '+r.title,r.old+' → '+r.new,btn('Вернуть','left','historyUndo',i,'compact')))),{icon:'clock',wide:true});
  },
  historyUndo(i){
   const item=snapshots[i],identifier=profile;
   modal('Вернуться к этой точке?',lines(snapshots.slice(0,Number(i)+1).map(r=>r.title+' · '+r.new+' → '+r.old)),
    {label:'Откатить',inlineErrors:true,submit:async()=>{
     await rpc('mod_version_undo',{identifier,key:item.key});closeModal(true);await reloadMods();notify('Версии восстановлены.');
    }});
  },
  async javaList(id){
   const choices=await rpc('java_list');
   const current=id?by(id).javaOverride:val('java');
   modal(id?'Java для сборки':'Установленные Java',
    '<p class="muted">Данные из файлов release. Лаунчер не запускает найденные программы для проверки.</p>'+
    (id?row('Общая настройка',s.java||'Автоматически',btn('Наследовать','','javaDefault',id,'compact')):'')+
    field('Путь к java.exe или javaw.exe',input('java-override',current||'','placeholder="Автоматический выбор"'))+
    list(choices.map((j,i)=>row([j.vendor,'Java '+j.version,j.arch].join(' '),j.path,btn('Выбрать','check','useRuntime',i,'compact')))),
    {wide:true,label:id?'Сохранить':'Подставить',inlineErrors:true,submit:async()=>{
     const java=val('java-override').trim();
     if(!id){closeModal(true);$('#java').value=java;return;}
     await rpc('build_java',{identifier:id,java});await reset('Настройка Java сохранена.');
    }});
   dialog.querySelectorAll('[data-do=useRuntime]').forEach(button=>button.onclick=()=>{
    $('#java-override').value=choices[button.dataset.key].path;
    $('#java-override').focus();
   });
  },
  async javaDefault(identifier){await rpc('build_java',{identifier});await reset('Применяется общая настройка Java.');}
 };
 return actions;
}
