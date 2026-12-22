export const esc=(x='')=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const icons={
 sun:'M12 7a5 5 0 1 1 0 10 5 5 0 1 1 0-10M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
 clock:'M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18M12 7v5l4 2',
 cube:'M12 2.8 21 7.5v9L12 21.3 3 16.5v-9L12 2.8Z M3 7.5l9 4.8 9-4.8m-9 4.8v9',
 play:'M7 4l13 8-13 8z', plus:'M12 4v16M4 12h16', left:'m15 6-6 6 6 6', right:'m9 6 6 6-6 6',
 compass:'M12 2.5a9.5 9.5 0 1 1 0 19 9.5 9.5 0 0 1 0-19Z M16.3 7.7l-2.7 5.9-5.9 2.7 2.7-5.9Z',
 shirt:'m8 3-5.5 3.3L1.7 11 6 13l1.5-2v10h9V11l1.5 2 4.3-2-.8-4.7L16 3c-1.6 3.9-6.4 3.9-8 0Z',
 settings:'M9 4l1-2h4l1 2 2 1 2-.4 2 3.5-1.4 1.6v2.6l1.4 1.7-2 3.5-2-.4-2 1-1 2h-4l-1-2-2-1-2 .4-2-3.5 1.4-1.7V9.7L3 8.1l2-3.5 2 .4z M12 8a3 3 0 1 0 0 6 3 3 0 0 0 0-6',
 search:'M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13Zm5 11.5 4.5 4.5',
 down:'m6 9 6 6 6-6', up:'m6 15 6-6 6 6', close:'m6 6 12 12M18 6 6 18', minimize:'M4 12h16', maximize:'M4 4h16v16H4z',
 download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5', upload:'M12 16V4m-5 5 5-5 5 5M4 16v5h16v-5',
 folder:'M3 19V5h6l2 3h10v11z', grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 list:'M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1',
 check:'m5 12 4 4L19 6',
 fabric:'M4 19 18 5m-8 8V8l5-5h6v6l-5 5H9m-3 3v-4',
 forge:'M3 7h18l-3.8 5-4 1.5v3L17 20H7l3.8-3.5v-3L6 12 3 7z',
 neoforge:'m12 2 .8 3.2L16 6l-3.2.8-.8 3.2-.8-3.2L8 6l3.2-.8L12 2ZM3 10h6m6 0h6l-4 4-4 1v2l4 3H7l4-3v-2l-4-1-4-4Z',
 sliders:'M4 7h16M4 17h16m-12-3v6m8-16v6', refresh:'M20 5v5h-5m5 0a8 8 0 1 0 .1 5',
 box:'M3 4h18v16H3zM3 10h18m-12 5h6', file:'M5 3h9l5 5v13H5zM14 3v6h5M8 13h8m-8 4h8',
 more:'M5 12h.2M12 12h.2M19 12h.2', trash:'M4 6h16M9 6V3h6v3m3 0-1 15H7L6 6m4 4v7m4-7v7',
 warning:'M12 3 2 21h20L12 3Zm0 6v5m0 3v.2',
 walk:'M13 4a1.5 1.5 0 1 0 0 .1M6 11l4-3h3l3 4 3 1M9 21l3-6-2-2 2-5m0 7 4 2 1 4',
 pause:'M9 5v14m6-14v14',
};
// Shape aliases keep the other themes and Windows high contrast usable.
const outline={triangle:'play',copy:'box',palette:'sliders'};
export const ico=(k,extra='')=>{
 const glyph=Object.hasOwn(icons,k)||Object.hasOwn(outline,k)?k:'cube';
 return `<svg ${extra} data-glyph="${glyph}" viewBox="0 0 24 24" fill="${k==='triangle'?'currentColor':'none'}" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[outline[glyph]||glyph]}"/></svg>`;
};
export const logo='<img class="brand-mark" src="brand/256.png" alt="" aria-hidden="true" draggable="false">';
export const attr=(a,k)=>`data-do="${a}"${k===undefined?'':` data-key="${esc(k)}"`}`;
export const field=(label,content,full=false)=>`<label class="field${full?' full':''}"><span>${esc(label)}</span>${content}</label>`;
export const input=(id,value='',other='')=>`<input id="${id}" value="${esc(value)}" ${other}>`;
export const search=(id,ph,value)=>`<label class="search">${ico('search')}<input id="${id}" type="search" aria-label="${esc(id==='library-search'?'Поиск сборок':ph)}" placeholder="${esc(ph)}" value="${esc(value)}"></label>`;
export const opt=(v,l,a)=>`<option value="${esc(v)}" ${v===a?'selected':''}>${esc(l)}</option>`;
export const select=(id,pairs,active,label)=>`<select id="${id}" ${label?`aria-label="${esc(label)}"`:''}>${pairs.map(([v,l])=>opt(v,l,active)).join('')}</select>`;
export const empty=(g,t,p,a='')=>`<div class="surface empty-box">${ico(g)}<h3>${esc(t)}</h3><p>${esc(p)}</p>${a}</div>`;
export const loading=(action='')=>`<div class="empty-box pending" role="status"><span class="spinner"></span><p>Загрузка…</p>${action}</div>`;
export const loaders={vanilla:'Vanilla',fabric:'Fabric',forge:'Forge',neoforge:'NeoForge'};
export const loaderNames={...loaders,vanilla:'Без модов (Vanilla)'};
export const fold=text=>String(text??'').toLocaleLowerCase('ru').replaceAll('ё','е');
export const collator=new Intl.Collator('ru',{numeric:true,sensitivity:'base'});
export const cover=(p,cls='')=>`<span class="instance-icon ${Object.hasOwn(loaders,p?.loader)?p.loader:''} ${cls}">${p?.cover?.icon?`<img width="40" height="40" alt="" src="${esc(p.cover.icon)}">`:ico(p?.loader)}</span>`;
export function media(raw) {
 if(typeof raw!=='string') return '';
 if(/^data:image\/png;base64,[a-z0-9+/=]+$/i.test(raw)) return raw;
 try { const u=new URL(raw);return u.origin==='https://cdn.modrinth.com'?u.href:''; } catch{return '';}
}
export function modIcon(url,name){
 const src=media(url);
 return `<span class="mod-image" aria-hidden="true"><span class="mod-initial">${esc(name?.slice(0,1)||'M')}</span>${src?`<img width="52" height="52" loading="lazy" decoding="async" alt="" src="${esc(src)}">`:''}</span>`;
}
export const section=(glyph,title,body)=>`<section class="surface section${glyph==='trash'?' danger-zone':''}"><h3>${ico(glyph)}${title}</h3>${body}</section>`;
export const foot=(...buttons)=>`<div class="foot">${buttons.join('')}</div>`;
export const head=(title,sub)=>`<header class="page-head"><div><h1>${esc(title)}</h1><p class="sub">${esc(sub)}</p></div></header>`;
export const checkbox=(id,label,state=false)=>`<label class="checkbox"><input id="${id}" type="checkbox" ${state?'checked':''}><span>${esc(label)}</span></label>`;
