export function createUpdater({s, $, rpc, notify, dialog, updateDialog, section, foot, checkbox, btn, ico, esc}){
 let updateRun=null;
 function updateStatus(u){
  if(!u.supported)return 'Автообновление доступно в версии, установленной через MinecraftLauncher-Setup.exe.';
  if(u.error)return u.error;
  return ({current:'Установлена последняя стабильная версия.',available:`Доступна версия ${u.version}.`,
   ready:`Версия ${u.version} скачана и проверена.`})[u.phase]||'Источник обновлений — стабильные релизы на GitHub.';
 }
 function updateSettings(){
  const u=s.launcherUpdate;if(!u)return '';
  return section('download','Обновления лаунчера',`<p>Установлена версия <strong>${esc(u.current)}</strong></p><p id="update-settings-status" class="update-settings-status">${esc(updateStatus(u))}</p>`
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
   downloading:s.portable?'Скачиваю Portable ZIP с GitHub. Проверю SHA-256 и версию.':'Скачиваю установщик с GitHub. После загрузки проверю его SHA-256 и версию.',
   current:'Установлена последняя стабильная версия.',
   ready:'Файл скачан и проверен. Лаунчер закроется на время установки и откроется снова. Сборки и настройки сохранятся.'
    +(run.awaitConfirmation?' Установка начнётся только после нажатия кнопки.':''),
   installing:s.portable?'Обновляю Portable. Лаунчер откроется снова.':'Запускаю установщик. Лаунчер откроется снова после обновления.',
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
  $('#update-symbol').classList.toggle('updating',['checking','downloading','installing'].includes(active));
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
  if(run?.startup&&['checking','downloading','ready'].includes(run.phase)){
   run.awaitConfirmation=true;clearInterval(run.countdown);$('#update-countdown')?.remove();paintUpdate(run);
  }
  return rpc('update_release',{latest:key==='latest'});
 }
 return {updateSettings,updateFlow,skipUpdate,installUpdate,showUpdateRelease};
}
