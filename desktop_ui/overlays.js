// Keep native selects as data/form controls, with a launcher-styled listbox for interaction.
let activeList;
let listSerial=0;
const fold=text=>text.toLocaleLowerCase('ru').replaceAll('ё','е');
export function closeSelect(restore=false){
 if(activeList)activeList(restore);
}
export function mountSelects(root){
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
  const chevron=document.createElement('span');
  chevron.className='select-arrow';
  trigger.append(caption,chevron);
  holder.append(trigger);
  const sync=()=>{
   caption.textContent=select.selectedOptions[0]?.label||'Выбрать';
   trigger.disabled=select.disabled||!select.options.length;
   trigger.title=caption.textContent;
  };
  new MutationObserver(sync).observe(select,{attributes:true,childList:true,subtree:true});
  select.addEventListener('change',sync);
  sync();
  function show(){
   if(trigger.disabled)return;
   if(trigger.getAttribute('aria-expanded')==='true'){closeSelect(true);return;}
   closeSelect();
   const panel=document.createElement('div');
   panel.className='select-panel';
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
   if(select.options.length>15)panel.append(filter);
   panel.append(list);
   holder.append(panel);
   const position=()=>{
    if(!trigger.isConnected){close();return;}
    const r=trigger.getBoundingClientRect();
    const above=r.top, below=innerHeight-r.bottom;
    const up=below<Math.min(panel.offsetHeight+6,265)&&above>below;
    panel.style.width=Math.min(innerWidth-16,Math.max(172,r.width))+'px';
    panel.style.maxHeight=Math.max(100,Math.min(338,(up?above:below)-10))+'px';
    panel.style.left=Math.max(8,Math.min(r.left,innerWidth-panel.offsetWidth-8))+'px';
    panel.style.top=Math.max(8,up?r.top-panel.offsetHeight-5:r.bottom+5)+'px';
   };
   function close(restore=false){
    if(activeList!==close)return;
    activeList=null;
    trigger.setAttribute('aria-expanded','false');
    trigger.removeAttribute('aria-controls');
    panel.inert=true;
    panel.setAttribute('aria-hidden','true');
    panel.hidePopover();
    window.removeEventListener('resize',position);
    document.removeEventListener('scroll',position,true);
    document.removeEventListener('pointerdown',outside,true);
    if(restore&&trigger.isConnected)trigger.focus({preventScroll:true});
    setTimeout(()=>panel.remove(),170);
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
   const key=e=>{
    if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close(true);return;}
    if(e.key==='Tab'){close();return;}
    if(!['ArrowDown','ArrowUp','Home','End'].includes(e.key))return;
    if(e.target===filter&&(e.key==='Home'||e.key==='End'))return;
    const options=[...list.querySelectorAll('[role=option]')];
    if(!options.length)return;
    e.preventDefault();const i=options.indexOf(document.activeElement);
    const next=e.key==='Home'?0:e.key==='End'?options.length-1:e.key==='ArrowDown'?Math.min(options.length-1,i+1):Math.max(0,i-1);
    options[next]?.focus();
   };
   filter.addEventListener('input',()=>{paint();position();});
   panel.addEventListener('keydown',key);
   activeList=close;
   paint();panel.showPopover();position();
   trigger.setAttribute('aria-expanded','true');trigger.setAttribute('aria-controls',list.id);
   window.addEventListener('resize',position);
   document.addEventListener('scroll',position,true);
   document.addEventListener('pointerdown',outside,true);
   if(filter.isConnected)filter.focus({preventScroll:true});
   else (list.querySelector('[aria-selected=true]')||list.querySelector('[role=option]'))?.focus();
  }
  trigger.addEventListener('click',show);
  trigger.addEventListener('keydown',e=>{if(e.key==='ArrowUp'||e.key==='ArrowDown'){e.preventDefault();show();}});
 }
}
