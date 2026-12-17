self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open("reality-rpg-v1").then((cache) => {
      return cache.addAll(["/static/manifest.json"]);
    })
  );
});

self.addEventListener("fetch", (event) => {
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});