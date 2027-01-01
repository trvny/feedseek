// ── constants ────────────────────────────
const NS = 'fs:';
const FEED_TIMEOUT_MS = 15000;
const OPML_TIMEOUT_MS = 15000;
const MODEL_CATALOG_TIMEOUT_MS = 5000;
const FEED_CONCURRENCY = 12;
const PAGE_SIZE = 250;
const PARTIAL_RENDER_MS = 1000;
const MAX_ANCHOR_ITEMS = 2000;
const MAX_FEED_BYTES = 16 * 1024 * 1024;
const MAX_FEED_ITEMS = 10000;
const RSS_FALLBACK = "data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20viewBox='0%200%2024%2024'%3E%3Crect%20width='24'%20height='24'%20rx='5'%20fill='%23d6541a'/%3E%3Ccircle%20cx='7'%20cy='17'%20r='2'%20fill='%23fff'/%3E%3Cpath%20d='M5%2011a8%208%200%200%201%208%208h2.6A10.6%2010.6%200%200%200%205%208.4z'%20fill='%23fff'/%3E%3Cpath%20d='M5%205a14%2014%200%200%201%2014%2014h2.6A16.6%2016.6%200%200%200%205%202.4z'%20fill='%23fff'/%3E%3C/svg%3E";

// ── storage layer ────────────────────────────
const ls = {
  get: k => { try{ return localStorage.getItem(NS+k); }catch(e){ return null; } },
  set: (k,v) => { try{ localStorage.setItem(NS+k,v); return true; }catch(e){ return false; } },
  del: k => { try{ localStorage.removeItem(NS+k); return true; }catch(e){ return false; } },
};

// one-time migration of bare keys from the previous version
(function migrate(){
  try{
    const oldProxy = localStorage.getItem('proxy');
    const oldOpml  = localStorage.getItem('opml');
    const oldSnap  = localStorage.getItem('snap');
    if(oldProxy || oldOpml){
      const existing = JSON.parse(ls.get('cfg')||'{}');
      if(oldProxy && !existing.proxy) existing.proxy = oldProxy;
      if(oldOpml  && !existing.opml)  existing.opml  = oldOpml;
      ls.set('cfg', JSON.stringify(existing));
      localStorage.removeItem('proxy');
      localStorage.removeItem('opml');
    }
    if(oldSnap && !ls.get('snap')){
      ls.set('snap', oldSnap);
      localStorage.removeItem('snap');
    }
  }catch(e){}
})();

// ── config ────────────────────────────
let savedCfg = {};
try{ savedCfg = JSON.parse(ls.get('cfg')||'{}'); }catch{ /* Keep defaults for invalid saved JSON. */ }
const migratedProxy = window.FeedseekReaderUtils.migrateProxyPrefix(savedCfg.proxy || '');
if (migratedProxy !== savedCfg.proxy && savedCfg.proxy) {
  ls.set('cfg', JSON.stringify({...savedCfg, proxy:migratedProxy}));
}
const cfg = {
  proxy: migratedProxy,
  opml:  savedCfg.opml  || '../subscriptions.opml',
  favs:  savedCfg.favs !== false,
  thumbs: savedCfg.thumbs !== false,
};
function saveCfg(){
  ls.set('cfg', JSON.stringify({proxy:cfg.proxy, opml:cfg.opml, favs:cfg.favs, thumbs:cfg.thumbs}));
}

// ── subscription overlay ────────────────────────────
function loadOverlay(){
  try{
    const o = JSON.parse(ls.get('overlay')||'{}');
    const canon=window.FeedseekReaderCache?.canonicalFeedUrl||(u=>u);
    return { removed: Array.isArray(o.removed)?o.removed.map(canon):[],
             added:   Array.isArray(o.added)?o.added.map(x=>x&&typeof x==='object'?{...x,xmlUrl:canon(x.xmlUrl)}:x):[] };
  }catch(e){ return {removed:[], added:[]}; }
}
function saveOverlay(){ ls.set('overlay', JSON.stringify({removed:overlay.removed, added:overlay.added})); }
let overlay = loadOverlay();

// ── favicons ───────────────────────────────
ls.del('favs'); // Retire permanent failure markers and obsolete candidate indices.
function makeFav(iconUrl, siteUrl){
  if(!cfg.favs) return null;
  const utils=window.FeedseekReaderUtils;
  const img=document.createElement('img');
  img.className='fav';
  img.alt='';
  img.src=RSS_FALLBACK;
  utils.loadFavicon?.(img,utils.faviconCandidates(iconUrl,siteUrl,64),RSS_FALLBACK);
  return img;
}

// ── feed parsing ───────────────────────────
const $ = s => document.querySelector(s);
// Directory links use #feed=; ?feed= stays readable for old bookmarks.
const linkParams = value => new URLSearchParams(String(value).replace(/^[?#]/,''));
const canonicalFeed = window.FeedseekReaderCache.canonicalFeedUrl;
function readLinkedFeed(){
  const url = new URL(location.href || document.baseURI);
  const name = linkParams(url.hash).get('feed') || url.searchParams.get('feed');
  return /^[A-Za-z0-9_-]+\.xml$/.test(name || '')
    ? canonicalFeed(new URL('../' + name, document.baseURI).href) : null;
}
let linkedFeed = readLinkedFeed();
let ITEMS = [], FILTER = null, FAILED = [], SOURCES = [], LOADED = 0, FEEDS = [];
let visibleCount = PAGE_SIZE;
let STATUS_ERROR = '', activeRun = null, runVersion = 0, hydrated = false;
let sourceFavorites = [];
try{
  const saved=JSON.parse(ls.get('sourceFavorites')||'[]');
  if(Array.isArray(saved)) sourceFavorites=saved.filter(value=>typeof value==='string').map(window.FeedseekReaderCache?.canonicalFeedUrl||(u=>u));
}catch{ sourceFavorites=[]; }

function safeHttpUrl(value, base=document.baseURI){
  const raw=String(value??'').trim();
  if(!raw) return '';
  try{
    const u=new URL(raw, base);
    return u.protocol==='http:' || u.protocol==='https:' ? u.href : '';
  }catch(e){ return ''; }
}
function prox(u){
  if(new URL(u,document.baseURI).origin===location.origin) return u;
  return cfg.proxy ? cfg.proxy + encodeURIComponent(u) : u;
}
function txt(el,...names){
  const wanted=new Set(names.map(n=>n.toLowerCase().replace(/^.*:/,'')));
  for(const c of el.children){
    const local=c.tagName.toLowerCase().replace(/^.*:/,'');
    if(wanted.has(local) && c.textContent.trim()) return c.textContent.trim();
  }
  return '';
}
function lnk(el){
  for(const c of el.children){
    const t=c.tagName.toLowerCase().replace(/^.*:/,'');
    if(t==='link'){
      const href=c.getAttribute('href');
      if(href && (c.getAttribute('rel')||'alternate')==='alternate') return href;
      if(c.textContent.trim()) return c.textContent.trim();
    }
  }
  return txt(el,'guid');
}
function clean(s){
  if(!s) return '';
  s=s.replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();
  return s.length>180 ? s.slice(0,180).replace(/\s+\S*$/,'')+'…' : s;
}
function host(url){ try{ return new URL(url).hostname; }catch(e){ return ''; } }
function mediaImg(n, base){
  const kids=n.getElementsByTagName('*');
  const local=e=>e.tagName.toLowerCase().replace(/^.*:/,'');
  for(const e of kids){
    if(local(e)==='thumbnail'){
      const u=safeHttpUrl(e.getAttribute('url'),base); if(u) return u;
    }
  }
  for(const e of kids){
    if(local(e)==='content'){
      const t=e.getAttribute('type')||'', m=e.getAttribute('medium')||'';
      const u=safeHttpUrl(e.getAttribute('url'),base);
      if(u && (m==='image'||t.startsWith('image'))) return u;
    }
  }
  for(const e of kids){
    if(local(e)==='enclosure'){
      const t=e.getAttribute('type')||'', u=safeHttpUrl(e.getAttribute('url'),base);
      if(u && t.startsWith('image')) return u;
    }
  }
  const body=txt(n,'encoded','content','description','summary');
  const m=body && body.match(/<img[^>]+src=["']([^"']+)["']/i);
  return m ? safeHttpUrl(m[1],base) : '';
}
function parseFeed(xml, source, feedUrl, opmlSite='', opmlIcon=''){
  const doc=new DOMParser().parseFromString(xml,'text/xml');
  if(doc.querySelector('parsererror')) throw new Error('bad xml');
  const root=doc.documentElement;
  const rootName=root?.tagName?.toLowerCase().replace(/^.*:/,'')||'';
  let feedIcon=safeHttpUrl(opmlIcon,feedUrl), feedSite=safeHttpUrl(opmlSite,feedUrl);

  if(rootName==='feed'){
    const atomIcon=safeHttpUrl(txt(root,'icon','logo'),feedUrl);
    if(atomIcon) feedIcon=atomIcon;
    feedSite=safeHttpUrl(lnk(root),feedUrl)||feedSite;
  }else if(rootName==='rss'){
    const channel=[...root.children].find(e=>e.tagName.toLowerCase().replace(/^.*:/,'')==='channel');
    if(channel){
      const image=[...channel.children].find(e=>e.tagName.toLowerCase().replace(/^.*:/,'')==='image');
      const rssIcon=image?safeHttpUrl(txt(image,'url'),feedUrl):'';
      if(rssIcon) feedIcon=rssIcon;
      feedSite=safeHttpUrl(lnk(channel),feedUrl)||feedSite;
    }
  }

  const entries=doc.querySelectorAll('item, entry');
  if(entries.length>MAX_FEED_ITEMS) throw new Error('feed exceeds entry limit');
  return [...entries].map(n=>{
    let ts=NaN;
    for(const name of ['pubdate','published','date','updated']){
      const value=txt(n,name);
      if(!value) continue;
      ts=Date.parse(value);
      if(!Number.isNaN(ts)) break;
    }
    const title=txt(n,'title')||'(untitled)';
    const url=safeHttpUrl(lnk(n),feedUrl);
    const id=txt(n,'id','guid');
    let desc=clean(txt(n,'description','summary','content','encoded'));
    if(desc && desc.toLowerCase()===title.toLowerCase()) desc='';
    const categories=[...n.children].filter(c=>c.tagName.toLowerCase().replace(/^.*:/, "")==="category")
      .map(c=>c.getAttribute("label")||c.getAttribute("term")||c.textContent.trim()).filter(Boolean);
    const authorNode=[...n.children].find(c=>c.tagName.toLowerCase().replace(/^.*:/, "")==="author");
    const author=authorNode ? (txt(authorNode,"name")||authorNode.textContent.trim()) : "";
    return {id, source, feedUrl, feedIcon, feedSite, title, desc, url, author, categories,
            ts:isNaN(ts)?0:ts, img:mediaImg(n,feedUrl)};
  }).filter(i=>i.title && i.url);
}
function rel(ts){
  if(!ts) return '';
  if(ts>Date.now()) return new Date(ts).toLocaleDateString(undefined,{year:'numeric',month:'short',day:'numeric'});
  const s=Math.max(0,(Date.now()-ts)/1000);
  if(s<3600) return Math.max(1,Math.round(s/60))+'m';
  if(s<86400) return Math.round(s/3600)+'h';
  if(s<604800) return Math.round(s/86400)+'d';
  return new Date(ts).toLocaleDateString(undefined,{month:'short',day:'numeric'});
}

// ── OPML helpers ───────────────────────────
function decodeXmlAttr(value){
  return String(value).replace(/&(?:#(x[0-9a-f]+|[0-9]+)|amp|quot|apos|lt|gt);/gi,(entity,numeric)=>{
    if(numeric){
      const radix=numeric[0].toLowerCase()==='x'?16:10;
      const digits=radix===16?numeric.slice(1):numeric;
      const code=Number.parseInt(digits,radix);
      try{ return Number.isFinite(code)?String.fromCodePoint(code):entity; }catch(e){ return entity; }
    }
    return ({'&amp;':'&','&quot;':'"','&apos;':"'",'&lt;':'<','&gt;':'>'})[entity.toLowerCase()]||entity;
  });
}
function parseOpml(text, base=document.baseURI){
  const src=String(text??'');
  if(/<!doctype|<!entity/i.test(src)) throw new Error('unsupported xml');
  const feeds=[];
  for(const match of src.matchAll(/<outline\b(?:[^>"']|"[^"]*"|'[^']*')*>/gi)){
    const attrs={};
    for(const attr of match[0].matchAll(/([:\w.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g)){
      attrs[attr[1].toLowerCase()]=decodeXmlAttr(attr[2]??attr[3]??'');
    }
    const rawXmlUrl=safeHttpUrl(attrs.xmlurl,base);
    const xmlUrl=rawXmlUrl&&(window.FeedseekReaderCache?.canonicalFeedUrl||(u=>u))(rawXmlUrl);
    const htmlUrl=safeHttpUrl(attrs.htmlurl,base);
    const icon=safeHttpUrl(
      attrs.icon||attrs.favicon||attrs.image||attrs.imageurl,
      base,
    );
    if(xmlUrl) feeds.push({title:attrs.title||attrs.text||'feed',xmlUrl,htmlUrl,icon});
  }
  return feeds;
}
function opmlOutlineCount(text){
  try{ return parseOpml(text).length; }catch(e){ return 0; }
}
function buildOpml(feeds){
  const esc=s=>String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  const body=feeds.map(f=>{
    const htmlUrl=f.htmlUrl?` htmlUrl="${esc(f.htmlUrl)}"`:'';
    const icon=f.icon?` icon="${esc(f.icon)}" favicon="${esc(f.icon)}" image="${esc(f.icon)}"`:'';
    return `    <outline type="rss" text="${esc(f.title)}" title="${esc(f.title)}" xmlUrl="${esc(f.xmlUrl)}"${htmlUrl}${icon}/>`;
  }).join('\n');
  return `<?xml version="1.0" encoding="UTF-8"?>\n<opml version="2.0">\n  <head><title>feed·seek subscriptions</title></head>\n  <body>\n${body}\n  </body>\n</opml>\n`;
}

// ── data loading ──────────────────────────
async function fetchText(url, options={}, timeoutMs=FEED_TIMEOUT_MS){
  await window.FeedseekReaderUtils.waitForFeedRequest(url,options.signal);
  options.signal?.throwIfAborted();
  const controller=new AbortController();
  const parent=options.signal;
  const abort=()=>controller.abort();
  if(parent){
    if(parent.aborted) abort();
    else parent.addEventListener('abort',abort,{once:true});
  }
  const timer=setTimeout(abort,timeoutMs);
  try{
    const r=await fetch(url,{...options,signal:controller.signal});
    if(!r.ok) throw new Error(String(r.status));
    return await window.FeedseekReaderUtils.readTextLimited(r,MAX_FEED_BYTES);
  }finally{
    clearTimeout(timer);
    if(parent) parent.removeEventListener('abort',abort);
  }
}
async function loadFeed(f, signal, modelUrl=''){
  if(modelUrl){
    try{
      const json=await fetchText(modelUrl,{redirect:'follow',signal},FEED_TIMEOUT_MS);
      return window.FeedseekReaderUtils.parseModelFeed(json,f,modelUrl,MAX_FEED_ITEMS);
    }catch(error){
      if(signal?.aborted) throw error;
      console.warn('Model Feed unavailable; using XML',f.xmlUrl,error);
    }
  }
  const xml=await fetchText(prox(f.xmlUrl),{redirect:'follow',signal},FEED_TIMEOUT_MS);
  return parseFeed(xml,f.title,f.xmlUrl,f.htmlUrl||'',f.icon||'');
}
function setProgress(done,total,version){
  if(version===runVersion) $('#prog').style.width=(done/total*100)+'%';
}
/** Entry identity: several entries may share one page URL. */
function itemKey(i){
  return JSON.stringify([i.feedUrl||i.source,i.source,i.id?'id':'url',i.id||i.url]);
}
/** Drop future-dated and duplicate entries; newest first. */
function prepareItems(items){
  const seen=new Set();
  const eligible=window.FeedseekReaderCache.omitFutureEntries?.(items) ?? items;
  return eligible.filter(i=>{
    const key=itemKey(i);
    if(seen.has(key)) return false;
    seen.add(key); return true;
  }).sort((a,b)=>b.ts-a.ts);
}
/** Redraws replace the whole list: never do it under a reader mid-interaction. */
function readerBusy(){
  return window.scrollY>0 || Boolean($('#sourcePicker').open)
    || Boolean(document.activeElement?.closest?.('#list'));
}
/** Focused article, else the first one in view; survives the final render. */
function readingAnchor(){
  const focused=document.activeElement?.closest?.('#list .item');
  if(focused) return {key:focused.dataset.key,top:focused.getBoundingClientRect().top,focus:true};
  if(!(window.scrollY>0)) return null;
  for(const el of document.querySelectorAll('#list .item')){
    const {top,bottom}=el.getBoundingClientRect();
    if(bottom>0) return {key:el.dataset.key,top};
  }
  return null;
}
function restoreAnchor(anchor){
  if(!anchor) return;
  const el=[...document.querySelectorAll('#list .item')].find(x=>x.dataset.key===anchor.key);
  if(!el) return;
  if(anchor.focus) el.focus({preventScroll:true});
  window.scrollBy(0,el.getBoundingClientRect().top-anchor.top);
}
async function run(){
  const version=++runVersion;
  if(activeRun) activeRun.abort();
  const controller=new AbortController();
  activeRun=controller;
  STATUS_ERROR='';
  $('#refresh').disabled=true;
  $('#refresh').setAttribute('aria-busy','true');
  if(!ITEMS.length) setMessage('Loading…');

  try{
    const customOpml=ls.get('customOpml');
    let feeds;
    try{
      let opmlText, opmlBase=document.baseURI;
      if(customOpml) opmlText=customOpml;
      else{
        opmlBase=new URL(cfg.opml,document.baseURI).href;
        opmlText=await fetchText(opmlBase,{cache:'no-cache',signal:controller.signal},OPML_TIMEOUT_MS);
      }
      feeds=parseOpml(opmlText,opmlBase);
    }catch(e){
      if(version!==runVersion || controller.signal.aborted) return;
      FEEDS=[]; LOADED=0; FAILED=[];
      STATUS_ERROR=customOpml ? 'Imported OPML is invalid.' : 'Could not load subscriptions.opml.';
      render();
      return;
    }

    const rm=new Set(overlay.removed.map(x=>safeHttpUrl(x)).filter(Boolean));
    feeds=feeds.filter(f=>!rm.has(f.xmlUrl));
    const have=new Set(feeds.map(f=>f.xmlUrl));
    for(const a of overlay.added){
      const xmlUrl=safeHttpUrl(a.xmlUrl);
      if(xmlUrl && !have.has(xmlUrl)){
        feeds.push({title:a.title||xmlUrl,xmlUrl}); have.add(xmlUrl);
      }
    }
    if(!feeds.length){
      if(version!==runVersion) return;
      ITEMS=[]; FEEDS=[]; FAILED=[]; SOURCES=[]; LOADED=0; FILTER=null; hydrated=false;
      STATUS_ERROR='No feeds in the OPML yet.';
      render();
      return;
    }

    // Queue foreign feeds first so local catalog waits never occupy every slot.
    const readerOrigin=new URL(document.baseURI).origin;
    const jobs=feeds.map((feed,index)=>({
      feed,index,local:new URL(feed.xmlUrl).origin===readerOrigin,
    }));
    const catalogRequest=jobs.some(job=>job.local)
      ? fetchText(
        new URL('../model-feeds.json',document.baseURI).href,
        {cache:'no-cache',signal:controller.signal},
        MODEL_CATALOG_TIMEOUT_MS,
      ).then(text=>window.FeedseekReaderUtils.modelFeedUrls(JSON.parse(text),document.baseURI))
        .catch(()=>new Map())
      : Promise.resolve(new Map());
    // A deep-linked feed goes before everything: request pacing makes the last slot ~40 s away.
    const target=linkedFeed; // Snapshot: the link can change mid-run.
    const linked=job=>Boolean(target) && canonicalFeed(job.feed.xmlUrl)===target;
    jobs.sort((a,b)=>Number(linked(b))-Number(linked(a)) || Number(a.local)-Number(b.local));
    const previous=ITEMS, partial=[];
    let lastPartial=-Infinity, awaitingLinked=jobs.some(linked);
    // Cold start only: a cached list is already readable and stays put until the refresh ends.
    let pendingPartial=0, drawn=0;
    const renderPartial=()=>{
      clearTimeout(pendingPartial);
      if(hydrated || version!==runVersion || controller.signal.aborted) return;
      if((awaitingLinked && linkedFeed===target) || partial.length===drawn || readerBusy()) return;
      const wait=PARTIAL_RENDER_MS-(Date.now()-lastPartial);
      if(wait>0){ pendingPartial=setTimeout(renderPartial,wait); return; }
      ITEMS=window.FeedseekReaderCache.mergeHistory(feeds,prepareItems(partial),previous);
      FEEDS=feeds; drawn=partial.length;
      render();
      lastPartial=Date.now();
    };
    let done=0;
    const settled=await window.FeedseekReaderUtils.allSettledLimited(jobs,FEED_CONCURRENCY,async job=>{
      try{
        const modelUrl=job.local?(await catalogRequest).get(job.feed.xmlUrl):undefined;
        const items=await loadFeed(job.feed,controller.signal,modelUrl);
        partial.push(...items);
        return items;
      }finally{
        // Empty, failed or missing linked feeds must not hold back the rest.
        if(linked(job)) awaitingLinked=false;
        renderPartial();
        done++; setProgress(done,feeds.length,version);
      }
    });
    const results=new Array(feeds.length);
    clearTimeout(pendingPartial);
    jobs.forEach((job,i)=>{ results[job.index]=settled[i]; });
    if(version!==runVersion || controller.signal.aborted) return;

    const merged=window.FeedseekReaderUtils.mergeRefreshResults(feeds,results,previous);
    const nextItems=merged.items, nextFailed=merged.failed;
    const anchor=readingAnchor();
    ITEMS=window.FeedseekReaderCache.mergeHistory(feeds,prepareItems(nextItems),previous);
    visibleCount=PAGE_SIZE;
    if(anchor){
      const at=shownItems().findIndex(i=>itemKey(i)===anchor.key);
      if(at>=visibleCount && at<MAX_ANCHOR_ITEMS) visibleCount=(Math.floor(at/PAGE_SIZE)+1)*PAGE_SIZE;
    }
    hydrated=true;
    FAILED=nextFailed;
    SOURCES=[...new Set(ITEMS.map(i=>i.source))].sort();
    LOADED=feeds.length-nextFailed.length;
    FEEDS=feeds;
    // The #add= offer can open Settings before the first load finishes.
    if($('#settings').open) renderManage();
    if(FILTER && !linkedFeed && !SOURCES.includes(FILTER)) FILTER=null;
    render();
    restoreAnchor(anchor);
    await window.FeedseekReaderCache.save(ITEMS);
  }catch(e){
    if(version===runVersion && !controller.signal.aborted){
      console.error(e);
      STATUS_ERROR='Unexpected reader error.';
      render();
    }
  }finally{
    finishRun(version);
  }
}
function finishRun(version){
  if(version!==runVersion) return;
  activeRun=null;
  $('#prog').style.width='0';
  $('#refresh').disabled=false;
  $('#refresh').removeAttribute('aria-busy');
}

// ── rendering ──────────────────────────
function setMessage(text){
  const msg=document.createElement('div');
  msg.className='msg';
  msg.textContent=text;
  $('#list').replaceChildren(msg);
}
function filterSourceChips(){
  const query=$('#sourceSearch').value.trim().toLocaleLowerCase();
  for(const row of $('#chips').children){
    row.hidden=row.dataset.all!=='true' && row.dataset.source!==FILTER &&
      !row.dataset.source.toLocaleLowerCase().includes(query);
  }
}
function sourceUrlMap(){
  const map=new Map();
  const add=(source,url)=>{
    if(!source||!url) return;
    if(!map.has(source)) map.set(source,new Set());
    map.get(source).add(url);
  };
  FEEDS.forEach(feed=>add(feed.title,feed.xmlUrl));
  ITEMS.forEach(item=>add(item.source,item.feedUrl));
  return map;
}
function renderSources(sources){
  const urlsBySource=sourceUrlMap();
  if(linkedFeed){
    FILTER=FEEDS.find(f=>canonicalFeed(f.xmlUrl)===linkedFeed)?.title
      ||ITEMS.find(i=>canonicalFeed(i.feedUrl)===linkedFeed)?.source||null;
    if(FILTER && !sources.includes(FILTER)) sources=[...sources,FILTER];
  }
  const migrated=new Set();
  for(const favorite of sourceFavorites){
    const urls=urlsBySource.get(favorite);
    if(urls?.size) urls.forEach(url=>migrated.add(url));
    else migrated.add(favorite);
  }
  if([...migrated].some(value=>!sourceFavorites.includes(value)) &&
     ls.set('sourceFavorites',JSON.stringify([...migrated]))) sourceFavorites=[...migrated];
  const favorites=new Set(sourceFavorites);
  const pinned=source=>favorites.has(source)||[...(urlsBySource.get(source)||[])].some(url=>favorites.has(url));
  const ordered=[...sources].sort((a,b)=>Number(pinned(b))-Number(pinned(a))||a.localeCompare(b));
  const chipFrag=document.createDocumentFragment();
  for(const entry of [null,...ordered]){
    const all=entry===null, source=all?'All':entry;
    const row=document.createElement('div');
    row.className='source-row'; row.dataset.source=source;
    if(all) row.dataset.all='true';
    const button=document.createElement('button');
    button.type='button';
    const selected=all?FILTER===null&&!linkedFeed:FILTER===source;
    button.className='chip'+(selected?' on':'');
    button.dataset.source=source;
    if(all) button.dataset.all='true';
    button.textContent=!all&&source==='All'?'All (source)':source;
    button.setAttribute('aria-pressed',String(selected));
    row.appendChild(button);
    if(!all){
      const star=document.createElement('button');
      star.type='button'; star.className='source-star'; star.dataset.source=source;
      star.textContent=pinned(source)?'★':'☆';
      star.setAttribute('aria-pressed',String(pinned(source)));
      star.setAttribute('aria-label',`${pinned(source)?'Unpin':'Pin'} ${source}`);
      row.appendChild(star);
    }
    chipFrag.appendChild(row);
  }
  $('#chips').replaceChildren(chipFrag);
  $('#sourceSelection').textContent=FILTER==='All'?'All (source)':FILTER||(linkedFeed?'Requested feed':'All');
  filterSourceChips();
}
/** Articles the active link or source filter lets through. */
function shownItems(){
  return linkedFeed?ITEMS.filter(i=>canonicalFeed(i.feedUrl)===linkedFeed)
    :FILTER?ITEMS.filter(i=>i.source===FILTER):ITEMS;
}
function render(){
  const sources=SOURCES.length?SOURCES:[...new Set(ITEMS.map(i=>i.source))].sort();
  if(FILTER && !linkedFeed && !sources.includes(FILTER)) FILTER=null;
  renderSources(sources);

  const shown=shownItems();
  const page=shown.slice(0,visibleCount);
  const itemCount=page.length<shown.length?`${page.length} of ${shown.length}`:String(shown.length);
  $('#count').textContent=`${itemCount} items · ${LOADED||sources.length} feeds`+(FAILED.length?` · ${FAILED.length} failed`:'');
  const listFrag=document.createDocumentFragment();
  for(const item of page){
    const url=safeHttpUrl(item.url); if(!url) continue;
    const link=document.createElement('a');
    const personal=/\/(?:trvny|(?:feed_)?github_personal)\.xml(?:$|\?)/.test(item.feedUrl||'');
    const meme=/\/(?:feed_)?memy\.xml(?:$|\?)/.test(item.feedUrl||'');
    link.className='item'+(personal?' item-github-personal':'')+(meme?' item-meme':'');
    link.href=url; link.target='_blank'; link.rel='noopener';
    link.dataset.key=itemKey(item);
    const text=document.createElement('div'); text.className='itxt';
    const source=document.createElement('div'); source.className='src';
    const fav=makeFav(item.feedIcon,item.feedSite||item.feedUrl); if(fav) source.appendChild(fav);
    source.appendChild(document.createTextNode(item.source||'feed'));
    if(personal){
      const kind=(item.categories||[]).find(c=>/^(Pull request|Issue|Release|Discussion|Repository)$/.test(c));
      if(kind){ const tag=document.createElement('span'); tag.className='kind'; tag.textContent=kind; source.appendChild(tag); }
    }
    const title=document.createElement('div'); title.className='t'; title.textContent=item.title||'(untitled)';
    text.append(source,title);
    if(item.desc){ const desc=document.createElement('div'); desc.className='desc'; desc.textContent=item.desc; text.appendChild(desc); }
    const meta=document.createElement('div'); meta.className='meta';
    meta.textContent=personal&&item.author?[item.author,rel(item.ts)].filter(Boolean).join(' · '):rel(item.ts);
    text.appendChild(meta);
    link.appendChild(text);
    if(cfg.thumbs && item.img){
      const imgUrl=safeHttpUrl(item.img,url);
      if(imgUrl){
        const thumb=document.createElement('img'); thumb.className='thumb'; thumb.loading='lazy'; thumb.alt=''; thumb.src=imgUrl;
        thumb.onerror=()=>thumb.remove(); link.appendChild(thumb);
      }
    }
    listFrag.appendChild(link);
  }
  if(page.length<shown.length){
    const more=document.createElement('button');
    more.type='button'; more.className='load-more';
    more.textContent=`Show ${Math.min(PAGE_SIZE,shown.length-page.length)} more`;
    listFrag.appendChild(more);
  }
  if(!shown.length && STATUS_ERROR){
    const msg=document.createElement('div'); msg.className='msg'; msg.textContent=STATUS_ERROR; listFrag.appendChild(msg);
  }else if(STATUS_ERROR){
    const warn=document.createElement('div'); warn.className='warn'; warn.textContent=STATUS_ERROR; listFrag.appendChild(warn);
  }
  if(FAILED.length){
    const warn=document.createElement('div'); warn.className='warn';
    warn.textContent=`⚠ ${FAILED.length} feed(s) failed${cfg.proxy?'':' — set a CORS proxy in ⚙'}`;
    listFrag.appendChild(warn);
  }
  if(!listFrag.childNodes.length){
    const msg=document.createElement('div'); msg.className='msg'; msg.textContent=linkedFeed?'No articles for this feed. Choose All to browse other sources.':'Nothing here.'; listFrag.appendChild(msg);
  }
  $('#list').replaceChildren(listFrag);
}

// ── events ─────────────────────────
document.addEventListener('click',e=>{
  const star=e.target.closest('.source-star');
  if(star){
    const source=star.dataset.source;
    const urls=[...(sourceUrlMap().get(source)||[])], keys=urls.length?urls:[source];
    const isPinned=sourceFavorites.includes(source)||keys.some(key=>sourceFavorites.includes(key));
    const next=isPinned?sourceFavorites.filter(value=>value!==source&&!keys.includes(value))
      : [...new Set([...sourceFavorites,...keys])];
    if(!ls.set('sourceFavorites',JSON.stringify(next))){
      $('#sourceError').textContent='Could not save pinned sources. Check browser storage and try again.';
      return;
    }
    sourceFavorites=next;
    $('#sourceError').textContent='';
    const sources=SOURCES.length?SOURCES:[...new Set(ITEMS.map(i=>i.source))].sort();
    renderSources(sources);
    for(const row of $('#chips').children){
      if(row.dataset.all!=='true' && row.dataset.source===source){ row.children[1]?.focus(); break; }
    }
    return;
  }
  const c=e.target.closest('.chip');
  if(c){
    const next=c.dataset.all==='true'?null:c.dataset.source;
    if(next!==FILTER || (linkedFeed && next===null)){
      if(linkedFeed){
        linkedFeed=null;
        const url=new URL(location.href);
        url.searchParams.delete('feed');
        if(linkParams(url.hash).has('feed')) url.hash='';
        history.replaceState(history.state,'',url.href);
      }
      FILTER=next; visibleCount=PAGE_SIZE; render();
    }
    $('#sourcePicker').open=false;
    $('#sourceSummary').focus();
  }
  if(e.target.closest('.load-more')){
    const before=document.querySelectorAll('#list .item').length;
    visibleCount+=PAGE_SIZE; render();
    document.querySelectorAll('#list .item')[before]?.focus();
  }
});
window.addEventListener?.('hashchange',()=>{
  offerLinkedAdd();
  const next=readLinkedFeed();
  if(next===linkedFeed) return;
  linkedFeed=next; FILTER=null; visibleCount=PAGE_SIZE; render();
});
$('#refresh').onclick=()=>void run();
$('#sourceSearch').oninput=filterSourceChips;
function openSettings(){
  proxyOffered=false;
  $('#proxy').value=cfg.proxy;
  $('#opml').value=cfg.opml;
  $('#showfavs').checked=cfg.favs;
  $('#showthumbs').checked=cfg.thumbs;
  const custom=ls.get('customOpml');
  $('#importStatus').textContent=custom
    ? `Using imported file (${opmlOutlineCount(custom)} feeds) instead of the OPML URL.`
    : '';
  $('#clearImport').style.display=custom?'':'none';
  renderManage();
  if(!$('#settings').open) $('#settings').showModal();
}
$('#gear').onclick=openSettings;

// Feed Catcher hand-off: #add=<url>&title=<title> only fills the form. Any site
// can link here, so nothing is stored until the user presses Add. The hash stays
// until the offer is used or dismissed, so a reload shows it again.
const DEFAULT_PROXY='https://feeds.bartek.lol/?url=';
let proxyOffered=false;
function forgetLinkedAdd(){
  const url=new URL(location.href||document.baseURI);
  const params=linkParams(url.hash);
  if(!params.has('add')) return;
  params.delete('add');
  params.delete('title');
  url.hash=params.toString();
  history.replaceState(history.state,'',url.href);
}
// close fires late: a newer offer may have reopened the dialog by then.
$('#settings').onclose=()=>{ if(!$('#settings').open) forgetLinkedAdd(); };
function offerLinkedAdd(){
  const url=new URL(location.href||document.baseURI);
  const params=linkParams(url.hash);
  const raw=params.get('add');
  if(raw===null) return false;
  // An https page cannot load http feeds, and the proxy refuses them too.
  const feed=/^https?:\/\//i.test(raw)?safeHttpUrl(raw.replace(/^http:/i,'https:')):'';
  if(!feed){ forgetLinkedAdd(); return true; }
  openSettings();
  $('#addTitle').value=(params.get('title')||'').slice(0,200);
  $('#addUrl').value=feed;
  proxyOffered=!cfg.proxy;
  // Only suggested in the text: the field stays as it is, so Save changes nothing.
  $('#importStatus').textContent='Check the URL, then press Add.'
    +(proxyOffered?` Add also turns on the CORS proxy ${DEFAULT_PROXY}, which most sites need.`:'');
  return true;
}
$('#importOpml').onclick=()=>$('#opmlFile').click();
$('#opmlFile').onchange=async e=>{
  const file=e.target.files[0]; e.target.value='';
  if(!file) return;
  const text=await file.text();
  const n=opmlOutlineCount(text);
  if(!n){ $('#importStatus').textContent='Invalid OPML file — no valid HTTP(S) feeds found.'; return; }
  ls.set('customOpml',text);
  $('#importStatus').textContent=`Imported ${file.name} (${n} feeds) — using this instead of the OPML URL.`;
  $('#clearImport').style.display='';
  $('#settings').close();
  void run();
};
$('#exportOpml').onclick=()=>{
  if(!FEEDS.length){ $('#importStatus').textContent='No feeds loaded yet — refresh first.'; return; }
  const blob=new Blob([buildOpml(FEEDS)],{type:'text/x-opml+xml'});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a'); a.href=url; a.download='subscriptions.opml';
  document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
};
$('#clearImport').onclick=()=>{
  ls.del('customOpml');
  $('#importStatus').textContent='';
  $('#clearImport').style.display='none';
  $('#settings').close();
  void run();
};
function renderManage(){
  const el=$('#manageList');
  if(!FEEDS.length){
    const empty=document.createElement('div');
    empty.style.cssText='color:var(--mut);font-size:12px;padding:6px 0';
    empty.textContent='No feeds loaded — hit ↻ first.';
    el.replaceChildren(empty); return;
  }
  const frag=document.createDocumentFragment();
  FEEDS.forEach((f,i)=>{
    const row=document.createElement('div'); row.className='mrow';
    const title=document.createElement('span'); title.className='mt'; title.textContent=f.title||f.xmlUrl;
    const remove=document.createElement('button'); remove.type='button'; remove.className='mx'; remove.dataset.index=String(i); remove.title='Remove'; remove.textContent='✕';
    row.append(title,remove); frag.appendChild(row);
  });
  el.replaceChildren(frag);
}
$('#manageList').onclick=e=>{
  const b=e.target.closest('.mx'); if(!b) return;
  const index=Number(b.dataset.index), f=FEEDS[index]; if(!f) return;
  overlay=loadOverlay(); // another open Reader may have saved since this one started
  if(overlay.added.some(a=>a.xmlUrl===f.xmlUrl)) overlay.added=overlay.added.filter(a=>a.xmlUrl!==f.xmlUrl);
  else if(!overlay.removed.includes(f.xmlUrl)) overlay.removed.push(f.xmlUrl);
  FEEDS.splice(index,1);
  saveOverlay(); renderManage(); void run();
};
$('#addFeed').onclick=()=>{
  const t=$('#addTitle').value.trim(), raw=$('#addUrl').value.trim();
  if(!raw) return;
  const safe=safeHttpUrl(raw);
  if(!safe){ $('#importStatus').textContent='Feed URL must be a valid http(s):// URL.'; return; }
  const u=canonicalFeed(safe); // as loadOverlay() will store it
  forgetLinkedAdd();
  if(FEEDS.some(f=>f.xmlUrl===u)){
    proxyOffered=false;
    $('#addTitle').value=''; $('#addUrl').value=''; $('#importStatus').textContent='Already subscribed.';
    return;
  }
  if(proxyOffered){
    proxyOffered=false;
    cfg.proxy=window.FeedseekReaderUtils.migrateProxyPrefix($('#proxy').value.trim()||DEFAULT_PROXY);
    $('#proxy').value=cfg.proxy;
    saveCfg();
  }
  overlay=loadOverlay(); // another open Reader may have saved since this one started
  overlay.removed=overlay.removed.filter(x=>x!==u);
  overlay.added=overlay.added.filter(a=>a.xmlUrl!==u);
  overlay.added.push({title:t||u,xmlUrl:u});
  saveOverlay();
  FEEDS.push({title:t||u,xmlUrl:u});
  $('#addTitle').value=''; $('#addUrl').value=''; $('#importStatus').textContent='';
  renderManage(); void run();
};
$('#cancel').onclick=()=>$('#settings').close();
$('#save').onclick=()=>{
  cfg.proxy=window.FeedseekReaderUtils.migrateProxyPrefix($('#proxy').value.trim());
  cfg.opml=$('#opml').value.trim()||'../subscriptions.opml';
  cfg.favs=$('#showfavs').checked;
  cfg.thumbs=$('#showthumbs').checked;
  saveCfg();
  $('#settings').close();
  void run();
};

// ── init ──────────────────────────
offerLinkedAdd();
const startupPromise=(async()=>{
  const items=await window.FeedseekReaderCache.load();
  if(items.length){ ITEMS=items; hydrated=true; render(); }
  await run();
})();
