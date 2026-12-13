import { marked } from './vendor/marked.esm.js';

const HTML = 'http://www.w3.org/1999/xhtml';
const allowed = new Set(('a abbr b blockquote br caption center code dd del details div dl dt em figcaption figure ' +
  'h1 h2 h3 h4 h5 h6 hr i img kbd li mark ol p pre s samp small span strong sub summary sup table tbody td ' +
  'tfoot th thead tr u ul').split(' '));
const hidden = new Set('applet audio button canvas form input link math meta noscript object script select style svg template textarea'.split(' '));
const videoHosts = new Set(['youtube.com', 'www.youtube.com', 'www.youtube-nocookie.com', 'youtube-nocookie.com', 'youtu.be', 'player.vimeo.com']);

function urlFor(raw, base, image = false) {
  const value = raw?.trim();
  if (!value || value.length > 4096 || /[\u0000-\u0020\u007f]/.test(value)) return null;
  try {
    const url = new URL(value, base);
    if ((url.protocol !== 'https:' && (image || url.protocol !== 'http:')) || url.username || url.password) return null;
    if (image && (url.port || !url.hostname.includes('.') || /^\d/.test(url.hostname.split('.').at(-1)) ||
        /\.(localhost|local|internal)\.?$/i.test(url.hostname))) return null;
    return url;
  } catch { return null; }
}

function integerAttr(source, target, name, min, max) {
  const raw = source.getAttribute(name);
  if (raw === null || !/^-?\d{1,5}$/.test(raw)) return;
  const value = Number(raw);
  if (value >= min && value <= max) target.setAttribute(name, String(value));
}

function safeLink(url, openLink) {
  const link = document.createElement('a');
  link.href = url.href;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  const follow = event => {
    if (event.type === 'auxclick' && event.button !== 1) return;
    event.preventDefault();
    event.stopPropagation();
    openLink(url.href);
  };
  link.addEventListener('click', follow);
  link.addEventListener('auxclick', follow);
  return link;
}

// Apply only to visible text. Link destinations and image addresses stay intact.
export function catalogText(value) {
  return String(value ?? '').replace(/(?:https?:\/\/)?(?:[\w-]+\.)*modrinth\.com(?:\/[^\s<>"']*)?|modrinth|модринт(?:х)?/gi, 'Каталог');
}

export function summaryText(source) {
  const value = String(source ?? '').slice(0, 2048);
  if (!/[<&]/.test(value)) return catalogText(value);
  const template = document.createElement('template');
  template.innerHTML = value;
  for (const element of template.content.querySelectorAll([...hidden, 'iframe', 'embed', 'video'].join(','))) element.remove();
  for (const element of template.content.querySelectorAll('p,br,hr,div,li,dt,dd,h1,h2,h3,h4,h5,h6')) element.after(' ');
  return catalogText(template.content.textContent.replace(/\s+/g, ' ').trim());
}

export function renderRichText(destination, source, {base, openLink}) {
  const value = String(source ?? '').trim().slice(0, 150_000);
  const template = document.createElement('template');
  try { template.innerHTML = marked.parse(value, {gfm: true, breaks: true}); }
  catch { destination.textContent = catalogText(value); return; }
  const fragment = document.createDocumentFragment();
  let remaining = 6000, pictures = 0;

  function copy(node, parent, depth) {
    if (--remaining < 0 || depth > 64) return;
    if (node.nodeType === Node.TEXT_NODE) {
      parent.append(document.createTextNode(catalogText(node.data)));
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE || node.namespaceURI !== HTML || hidden.has(node.localName)) return;
    const name = node.localName;
    if (name === 'iframe' || name === 'video' || name === 'embed') {
      const url = urlFor(node.getAttribute('src') || node.querySelector('source[src]')?.getAttribute('src'), base, true);
      if (url && (name === 'video' || videoHosts.has(url.hostname))) {
        const link = safeLink(url, openLink);
        link.textContent = 'Смотреть видео в браузере';
        parent.append(link);
      }
      return;
    }
    if (!allowed.has(name)) {
      for (const child of node.childNodes) copy(child, parent, depth + 1);
      return;
    }
    const url = name === 'a' ? urlFor(node.getAttribute('href'), base) : null;
    const tag = /^h[1-6]$/.test(name) ? 'h' + Math.min(Number(name[1]) + 2, 6) : name === 'center' ? 'div' : name;
    const element = url ? safeLink(url, openLink) : document.createElement(name === 'a' ? 'span' : tag);

    if (name === 'img') {
      const src = urlFor(node.getAttribute('src'), base, true);
      const alt = catalogText(node.getAttribute('alt')) || 'Изображение из описания';
      if (!src || ++pictures > 40) { parent.append(document.createTextNode(alt)); return; }
      element.alt = alt;
      element.loading = 'lazy';
      element.decoding = 'async';
      element.referrerPolicy = 'no-referrer';
      integerAttr(node, element, 'width', 1, 4096);
      integerAttr(node, element, 'height', 1, 4096);
      element.src = src.href;
    } else if (name === 'details') {
      element.open = node.hasAttribute('open');
    } else if (name === 'ol') {
      integerAttr(node, element, 'start', -9999, 9999);
    } else if (name === 'td' || name === 'th') {
      for (const attribute of ['colspan', 'rowspan']) integerAttr(node, element, attribute, 1, 40);
    }
    if (name === 'abbr' || name === 'a') {
      const title = node.getAttribute('title');
      if (title) element.title = catalogText(title.slice(0, 250));
    }
    if (name === 'center' || ['div','p'].includes(name) && node.getAttribute('align')?.toLowerCase() === 'center') {
      element.classList.add('rich-center');
    }
    for (const child of node.childNodes) copy(child, element, depth + 1);
    if (name === 'table') {
      const wrapper = document.createElement('div');
      wrapper.className = 'rich-table';
      wrapper.append(element);
      parent.append(wrapper);
    } else parent.append(element);
  }
  for (const node of template.content.childNodes) copy(node, fragment, 0);
  destination.replaceChildren(fragment);
}
