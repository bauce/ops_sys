const CACHE_NAME = 'ops-pwa-v1'
const PRECACHE_URLS = [
  '/',
  '/manifest.webmanifest',
  '/favicon.svg',
  '/icons/icon-192.png',
]

const OFFLINE_HTML = `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <title>当前离线 · 运维管理</title>
  <style>
    body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f4f6fb;font-family:-apple-system,'PingFang SC',sans-serif;color:#1f2937;padding:24px;box-sizing:border-box}
    .card{max-width:360px;width:100%;background:#fff;border:1px solid #e6eaf2;border-radius:16px;padding:28px 24px;text-align:center}
    h2{margin:0 0 8px;font-size:18px}
    p{margin:0 0 18px;font-size:13.5px;color:#64748b;line-height:1.6}
    button{background:#2f6feb;color:#fff;border:0;border-radius:10px;padding:10px 22px;font-size:14px;cursor:pointer}
  </style>
</head>
<body>
  <div class="card">
    <h2>当前网络已断开</h2>
    <p>请检查手机网络连接后重试，已缓存的页面在恢复网络后会自动更新。</p>
    <button onclick="location.reload()">重新加载</button>
  </div>
</body>
</html>`

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting())
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  )
})

function isStaticAsset(pathname) {
  return (
    pathname.startsWith('/assets/') ||
    pathname.startsWith('/icons/') ||
    pathname === '/favicon.svg' ||
    pathname === '/manifest.webmanifest'
  )
}

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return

  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return
  if (
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/print/') ||
    url.pathname.startsWith('/uploads/')
  ) {
    return
  }

  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone()
            caches.open(CACHE_NAME).then((cache) => cache.put('/', copy))
          }
          return res
        })
        .catch(() =>
          caches.match('/').then((cached) =>
            cached || new Response(OFFLINE_HTML, {
              headers: { 'Content-Type': 'text/html; charset=utf-8' },
            })
          )
        )
    )
    return
  }

  if (isStaticAsset(url.pathname)) {
    event.respondWith(
      caches.match(req).then((cached) => {
        const fetched = fetch(req)
          .then((res) => {
            if (res.ok) {
              const copy = res.clone()
              caches.open(CACHE_NAME).then((cache) => cache.put(req, copy))
            }
            return res
          })
          .catch(() => cached)
        return cached || fetched
      })
    )
  }
})
