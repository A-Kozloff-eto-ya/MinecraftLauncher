const close = document.getElementById('startup-close');
function ready(){
 if(window.pywebview?.api.close_notice)close.disabled=false;
}
window.addEventListener('pywebviewready',ready);
close.addEventListener('click',()=>window.pywebview.api.close_notice());
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!close.disabled)close.click();});
ready();
