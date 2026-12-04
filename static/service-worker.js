// Cambia el identificador para reemplazar recursos de una versión anterior.
const CACHE_NAME = "prevencionistas-sst-v18";
// Archivos necesarios para abrir la interfaz aunque la conexión no esté disponible.
const APP_SHELL = [
  "/",
  "/static/app.css",
  "/static/app.js",
  "/static/bootstrap.min.css",
  "/static/logo.webp",
  "/static/logo-horizontal.png",
  "/static/manifest.json",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png"
];

self.addEventListener("install", (event) => {
  // Precarga la estructura principal y activa la versión nueva sin esperar al cierre de pestañas.
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  // Elimina cachés viejas y toma control de las páginas abiertas.
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  // Las API, las fotos privadas y las exportaciones deben consultarse siempre al servidor.
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/evidencia/") ||
      url.pathname === "/exportar") return;

  // Para las páginas y recursos públicos, busca primero la versión más reciente y guarda una copia.
  event.respondWith(
    fetch(event.request)
      .then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
        }
        return response;
      })
      .catch(() => caches.match(event.request).then((cached) => cached || caches.match("/")))
  );
});
