export function createVersions({$,s,by,current,dialog,rpc,modal,closeModal,showModText,paintCancel,mountSelects,closeSelect,checkbox,field,select,esc,val,notify,reloadMods,confirmPlan,setModConflictJump,showConflictMod,reportError,lines,btn,ico}){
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
return {switchModVersion,bulkModUpdates};
}
