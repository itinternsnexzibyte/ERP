// Opens the app without internet. The build puts ID and FILES above this line. Company data never passes through here: /api is left alone.
/* global ID, FILES */
const HERE = 'erp-' + ID
self.addEventListener('install', (e) => e.waitUntil(caches.open(HERE).then((c) => c.addAll(FILES))))
self.addEventListener('activate', (e) => e.waitUntil(caches.keys().then((all) => Promise.all(all.filter((k) => k.startsWith('erp-') && k !== HERE).map((k) => caches.delete(k)))).then(() => self.clients.claim())))
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url)
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/')) return
  const have = (key) => caches.match(key, { ignoreVary: true })
  if (e.request.mode === 'navigate') {
    const net = fetch(e.request)
    e.respondWith(Promise.race([net, new Promise((_, no) => setTimeout(no, 8000))]).catch(async () => (await have('/')) ?? net))
  } else if (u.pathname.startsWith('/assets/')) e.respondWith(have(u.pathname).then((r) => r ?? fetch(e.request)))
  else if (FILES.includes(u.pathname)) e.respondWith(fetch(e.request).catch(async () => (await have(u.pathname)) ?? Response.error()))
})
