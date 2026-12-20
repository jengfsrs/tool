/* Offline cache. build.py fills in VERSION and FILES (the shell: page, catalog, CSVs, lecture text, math.js,
   icons), so every deploy gets a fresh shell cache. Media (slides, figures, guides, Anki decks, transcript PDFs)
   lives in one lasting cache, filled as it's opened or by "Save offline"; media.json lists a hash per file so a
   deploy drops only the copies that changed. */
const VERSION='__VERSION__',CACHE='pe-shell-'+VERSION,MEDIA='pe-media',FILES=__FILES__;
const isMedia=p=>/\/(slides|figures|guides|anki|transcripts)\//.test(p);
self.addEventListener('install',e=>{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(FILES.map(f=>new Request(f,{cache:'reload'})))))});
async function pruneMedia(){
  const shell=await caches.open(CACHE),r=await shell.match('media.json');if(!r)return;
  const now=await r.json(),m=await caches.open(MEDIA),old=await m.match('__hashes');
  const was=old?await old.json():{};
  const base=new URL('./',self.registration.scope).pathname;
  for(const q of await m.keys()){
    const p=new URL(q.url).pathname;if(!p.startsWith(base))continue;
    const rel=p.slice(base.length);if(rel==='__hashes')continue;
    if(!(rel in now)||(rel in was&&was[rel]!==now[rel]))await m.delete(q);
  }
  await m.put('__hashes',new Response(JSON.stringify(now)));
}
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k.startsWith('pe-shell-')&&k!==CACHE).map(k=>caches.delete(k))))
  .then(pruneMedia).catch(()=>{}).then(()=>self.clients.claim()))});
self.addEventListener('message',e=>{if(e.data==='update')self.skipWaiting()});
self.addEventListener('fetch',e=>{
  const r=e.request,u=new URL(r.url);if(r.method!=='GET'||u.origin!==location.origin)return;
  if(r.mode==='navigate'){e.respondWith(caches.open(CACHE).then(async c=>(await c.match('./'))||fetch(r)));return}
  if(isMedia(u.pathname)){
    e.respondWith(caches.open(MEDIA).then(async c=>{
      const hit=await c.match(r,{ignoreSearch:true});if(hit)return hit;
      const res=await fetch(r);if(res.ok&&res.status===200)c.put(r,res.clone()).catch(()=>{});return res;
    }));return;
  }
  e.respondWith(caches.open(CACHE).then(async c=>(await c.match(r,{ignoreSearch:true}))||fetch(r)));
});
