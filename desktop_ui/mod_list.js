// Reuse existing rows when searching. For large packs, mount cards in groups
// as they approach the viewport. Keep a focused group mounted for keyboard users.
export class ModList {
 constructor(viewport, render, fold, icons) {
  this.render=render;
  this.fold=fold;
  this.icons=icons;
  this.observer=new IntersectionObserver(entries=>{
   // Read all outgoing heights before mounting rows changes the grid layout.
   const leaving=[];
   for(const {target,isIntersecting} of entries){
    if(!target.isConnected||!this.groups.has(target))continue;
    if(!isIntersecting&&target.firstElementChild&&!target.contains(document.activeElement)&&!target.querySelector('[data-conflict-target]')){
     leaving.push([target,target.offsetHeight]);
    }
   }
   for(const [target,height] of leaving){
    target.style.height=height+'px';
    target.replaceChildren();
   }
   for(const {target,isIntersecting} of entries){
    if(isIntersecting&&target.isConnected&&this.groups.has(target))this.mount(target);
   }
  },{root:viewport,rootMargin:'1200px 0px'});
 }
 clear(reset=true){
  this.observer.disconnect();
  clearTimeout(this.timer);
  this.groups=new WeakMap();
  if(reset)this.previous=null;
 }
 mount(group){
  if(group.firstElementChild)return;
  group.style.height='';
  const items=this.groups.get(group);
  group.innerHTML=items.map(this.render).join('');
  this.icons(group,items);
 }
 show(container,mods,query,empty,jump){
  this.clear(false);
  const needle=this.fold(query.trim());
  const matches=mods.filter(m=>m.search.includes(needle));
  if(!matches.length){container.innerHTML=empty;return;}
  if(mods.length<=100&&!mods.some(m=>m.lazyIcon)){
   if(this.previous!==mods||this.jump!==jump||!container.querySelector('.installed-result')){
    container.innerHTML='<div class="result-list">'+mods.map(this.render).join('')+'</div>';
   }
   this.previous=mods;this.jump=jump;
   const rows=container.firstElementChild.children;
   mods.forEach((m,i)=>{rows[i].hidden=!m.search.includes(needle);});
   return;
  }
  this.previous=null;
  const list=document.createElement('div');
  list.className='result-list';
  for(let i=0;i<matches.length;i+=24){
   const items=matches.slice(i,i+24);
   const group=document.createElement('div');
   group.className='result-list';
   this.groups.set(group,items);
   list.append(group);
   if(i===0||items.some(m=>m.file===jump))this.mount(group);
   else group.style.height=(items.length*100-12)+'px';
   this.observer.observe(group);
  }
  container.replaceChildren(list);
 }
 search(count,paint){
  clearTimeout(this.timer);
  if(count>100)this.timer=setTimeout(paint,110);
  else paint();
 }
}
