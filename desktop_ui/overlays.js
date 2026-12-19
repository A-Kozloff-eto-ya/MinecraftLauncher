// Keep native selects as data/form controls, with a launcher-styled listbox for interaction.
let activeList;
let listSerial=0;
const fold=text=>text.toLocaleLowerCase('ru').replaceAll('ё','е');
const svgNS='http://www.w3.org/2000/svg';
// Fixed overlay edges should not sit between physical pixels on scaled displays.
export function alignOverlayPixel(value,min=0,max=Infinity){
 const scale=window.devicePixelRatio||1;
 const first=Math.ceil(min*scale),last=Math.max(first,Math.floor(max*scale));
 return Math.min(last,Math.max(first,Math.round(value*scale)))/scale;
}
export function closeSelect(restore=false){
 if(activeList)activeList(restore);
}
export function mountSelects(root,renderChoice){
 for(const select of root.querySelectorAll('select:not([data-enhanced])')){
  select.dataset.enhanced='';
  const label=select.getAttribute('aria-label')||select.labels[0]?.firstElementChild?.textContent||'Выбрать';
  const holder=document.createElement('span');
  holder.className='styled-select';
  select.before(holder);
  holder.append(select);
  select.hidden=true;
  select.tabIndex=-1;
  select.setAttribute('aria-hidden','true');
  const trigger=document.createElement('button');
  trigger.type='button';
  trigger.className='select-trigger';
  trigger.setAttribute('role','combobox');
  trigger.setAttribute('aria-haspopup','listbox');
  trigger.setAttribute('aria-expanded','false');
  trigger.setAttribute('aria-label',label);
  const caption=document.createElement('span');
  caption.className='select-caption';
  const chevron=document.createElementNS(svgNS,'svg'),path=document.createElementNS(svgNS,'path');
  chevron.setAttribute('class','select-arrow');
  chevron.setAttribute('viewBox','0 0 16 16');
  chevron.setAttribute('aria-hidden','true');
  chevron.setAttribute('focusable','false');
  path.setAttribute('d','m4 6 4 4 4-4');
  path.setAttribute('fill','none');
  path.setAttribute('stroke','currentColor');
  path.setAttribute('stroke-width','1.65');
  path.setAttribute('stroke-linecap','round');
  path.setAttribute('stroke-linejoin','round');
  chevron.append(path);
  trigger.append(caption,chevron);
  holder.append(trigger);
  const sync=()=>{
   caption.textContent=select.selectedOptions[0]?.label||'Выбрать';
   trigger.disabled=select.disabled||!select.options.length;
   trigger.title=caption.textContent;
   renderChoice?.(select,select.selectedOptions[0],caption);
  };
  new MutationObserver(sync).observe(select,{attributes:true,childList:true,subtree:true});
  select.addEventListener('change',sync);
  sync();
  function show(){
   if(trigger.disabled)return;
   if(trigger.getAttribute('aria-expanded')==='true'){closeSelect(true);return;}
   closeSelect();
   const panel=document.createElement('div');
   const catalog=Boolean(select.closest('.filters'));
   panel.className=catalog?'select-panel catalog-select':'select-panel';
   panel.setAttribute('popover','manual');
   const list=document.createElement('div');
   list.className='select-options';
   list.id='choices-'+(++listSerial);
   list.setAttribute('role','listbox');
   list.setAttribute('aria-label',label);
   const filter=document.createElement('input');
   filter.type='search';
   filter.className='select-filter';
   filter.placeholder='Поиск по списку';
   filter.setAttribute('aria-label','Поиск по списку');
   if(select.options.length>(catalog?8:15))panel.append(filter);
   panel.append(list);
   holder.append(panel);
   let frame=0, fullHeight=0;
   const position=()=>{
    if(!trigger.isConnected){close();return;}
    const r=trigger.getBoundingClientRect();
    const above=r.top, below=innerHeight-r.bottom;
     const side=catalog&&innerWidth-r.right>=300;
     panel.style.width=alignOverlayPixel(side?Math.max(r.width,288):r.width,Math.min(172,innerWidth-16),innerWidth-16)+'px';
     // Keep the search box and opening direction fixed while the options shrink.
     if(!filter.isConnected||!filter.value)fullHeight=list.scrollHeight+panel.offsetHeight-list.offsetHeight;
     const needed=fullHeight;
     const up=below<Math.min(needed+13,265)&&above>below;
     panel.style.maxHeight=Math.max(0,Math.min(side?400:338,side?innerHeight-16:(up?above:below)-13))+'px';
     if(filter.isConnected)panel.style.height=needed+'px';
     const {width,height}=panel.getBoundingClientRect();
     panel.style.left=alignOverlayPixel(side?r.right+8:r.left,8,innerWidth-width-8)+'px';
     panel.style.top=alignOverlayPixel(side?r.top:up?r.top-height-5:r.bottom+5,8,innerHeight-height-8)+'px';
   };
   const schedulePosition=e=>{
    if(frame||e.type==='scroll'&&e.target instanceof Node&&panel.contains(e.target))return;
    frame=requestAnimationFrame(()=>{frame=0;position();});
   };
   function close(restore=false){
    if(activeList!==close)return;
    activeList=null;
    trigger.setAttribute('aria-expanded','false');
    trigger.removeAttribute('aria-controls');
    panel.inert=true;
    panel.setAttribute('aria-hidden','true');
    panel.hidePopover();
     if(frame)cancelAnimationFrame(frame);
     window.removeEventListener('resize',schedulePosition);
     document.removeEventListener('scroll',schedulePosition,true);
    document.removeEventListener('pointerdown',outside,true);
    if(restore&&trigger.isConnected)trigger.focus({preventScroll:true});
     const animations=panel.getAnimations();
     if(animations.length)Promise.allSettled(animations.map(animation=>animation.finished)).then(()=>panel.remove());
     else panel.remove();
   }
   const outside=e=>{if(!holder.contains(e.target))close();};
    function paint(){
    list.replaceChildren();
     let group;
    for(const option of select.options){
     if(option.disabled||!fold(option.label).includes(fold(filter.value.trim())))continue;
     const next=option.parentElement.tagName==='OPTGROUP'?option.parentElement.label:null;
     if(next&&next!==group){
      const heading=document.createElement('div');heading.className='select-group';heading.textContent=next;list.append(heading);
     }
     group=next;
     const row=document.createElement('button');
     row.type='button';row.className='select-option';row.textContent=option.label;
     renderChoice?.(select,option,row);
     row.setAttribute('role','option');row.setAttribute('aria-selected',String(option.selected));
     row.addEventListener('click',()=>{
      select.value=option.value;close(true);
      select.dispatchEvent(new Event('change',{bubbles:true}));
     });
     list.append(row);
    }
    if(!list.children.length){
     const empty=document.createElement('div');empty.className='select-group';empty.textContent='Ничего не найдено';list.append(empty);
    }
   }
   function focusOption(row){
    if(!row)return;
    row.focus({preventScroll:true});
    // Scroll only the popup list. Its trigger may sit in a dialog inside a scrolled page.
    const box=row.getBoundingClientRect(),viewport=list.getBoundingClientRect();
    if(box.top<viewport.top)list.scrollTop+=box.top-viewport.top;
    else if(box.bottom>viewport.bottom)list.scrollTop+=box.bottom-viewport.bottom;
   }
   const key=e=>{
    if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close(true);return;}
    if(e.target===filter&&e.key==='Enter'&&!e.isComposing){
     e.preventDefault();e.stopPropagation();
     list.querySelector('[role=option]')?.click();
     return;
    }
    if(e.key==='Tab'){close();return;}
    if(!['ArrowDown','ArrowUp','Home','End'].includes(e.key))return;
    if(e.target===filter&&(e.key==='Home'||e.key==='End'))return;
    const options=[...list.querySelectorAll('[role=option]')];
    if(!options.length)return;
    e.preventDefault();const i=options.indexOf(document.activeElement);
    const next=e.key==='Home'?0:e.key==='End'?options.length-1:e.key==='ArrowDown'?Math.min(options.length-1,i+1):Math.max(0,i-1);
    focusOption(options[next]);
   };
   filter.addEventListener('input',()=>{paint();list.scrollTop=0;});
   panel.addEventListener('keydown',key);
   activeList=close;
    paint();panel.showPopover();position();
   trigger.setAttribute('aria-expanded','true');trigger.setAttribute('aria-controls',list.id);
    window.addEventListener('resize',schedulePosition,{passive:true});
    document.addEventListener('scroll',schedulePosition,{capture:true,passive:true});
   document.addEventListener('pointerdown',outside,true);
   if(filter.isConnected)filter.focus({preventScroll:true});
   else {
    const current=list.querySelector('[aria-selected=true]')||list.querySelector('[role=option]');
    focusOption(current);
   }
  }
  trigger.addEventListener('click',show);
  trigger.addEventListener('keydown',e=>{if(e.key==='ArrowUp'||e.key==='ArrowDown'){e.preventDefault();show();}});
 }
}
