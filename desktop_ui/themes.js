const choices = [
 ['default','Стандартная'], ['inventory','Inventory'],
 ['glass','Dynamic Glass'], ['inventory-glass','Inventory Glass']
];
const root = document.documentElement;
let saving = false;

export function themePicker(theme = 'default'){
 return `<fieldset class="theme-picker" ${saving?'disabled':''}>
  <legend>Тема лаунчера</legend>
  <div class="theme-choices">${choices.map(([id,label])=>`
   <label data-choice="${id}">
    <input type="radio" name="launcher-theme" value="${id}" ${theme===id?'checked':''}>
    <span class="theme-sample" aria-hidden="true"></span>${label}
   </label>`).join('')}
  </div>
 </fieldset>`;
}

export function applyTheme(theme){
 if(theme && theme!=='default' && choices.some(([id])=>id===theme))root.dataset.theme=theme;
 else delete root.dataset.theme;
}

// Save separately so an appearance change never commits or resets the other fields.
export async function saveTheme(input,state,rpc,sync){
 const picker=input.closest('fieldset');
 const value=input.value;
 saving=true;
 picker.disabled=true;
 try{
  await rpc('theme',{theme:value});
  state.theme=value;
  applyTheme(value);
  sync();
 }finally{
  saving=false;
  const current=document.querySelector('.theme-picker');
  if(current){
   current.disabled=false;
   const radio=current.querySelector('input[value="'+(root.dataset.theme||'default')+'"]');
   radio.checked=true;
   if(picker===current && document.activeElement===document.body)radio.focus({preventScroll:true});
  }
 }
}

export function slotItem(profile){
 const item=({fabric:'block',forge:'gear',neoforge:'gem',vanilla:'flower'})[profile.loader]||'block';
 const count=Number.isInteger(profile.modCount)&&profile.modCount>0?profile.modCount:'';
 return `<span class="slot-item item-${item}" aria-hidden="true">${count}</span>`;
}

let backdrop;
// Sample a small copy only when the image changes. Prefer bright, saturated pixels
// so dark foregrounds and shadows don't turn the controls grey.
function coverAccent(image){
 const canvas=document.createElement('canvas');
 canvas.width=canvas.height=24;
 const ctx=canvas.getContext('2d');
 ctx.drawImage(image,0,0,24,24);
 const pixels=ctx.getImageData(0,0,24,24).data;
 let weight=0;
 const sums=[0,0,0];
 for(let i=0;i<pixels.length;i+=4){
  const [r,g,b,a]=pixels.subarray(i,i+4);
  const high=Math.max(r,g,b);
  const w=(high-Math.min(r,g,b))*high**3*a;
  weight+=w;
  sums[0]+=r*w; sums[1]+=g*w; sums[2]+=b*w;
 }
 if(!weight)return '#ffdb9d';
 const max=Math.max(...sums);
 return 'rgb('+sums.map(c=>Math.round(128+127*c/max)).join(' ')+')';
}

export function setBackdrop(src){
 const theme=root.dataset.theme;
 if(!theme || theme==='inventory-glass'){
  backdrop?.remove();
  backdrop=null;
  root.style.removeProperty('--cover-accent');
  return;
 }
 if(!backdrop){
  backdrop=new Image();
  backdrop.className='theme-backdrop';
  backdrop.alt='';
  backdrop.onload=()=>{
   try{root.style.setProperty('--cover-accent',coverAccent(backdrop));}
   catch{root.style.removeProperty('--cover-accent');} // Some file-based WebViews restrict canvas reads.
  };
  document.body.prepend(backdrop);
 }
 if(backdrop.getAttribute('src')!==src)backdrop.src=src;
}
