"use strict";
/* Keeps a copy of the game on the device, so the installed app opens without a connection.
   Every file in web/ the page uses must be listed; tests/test_app.py checks. */
const CACHE = "mexican-train-1";
const FILES = `./ app.js app.webmanifest art.js engine.js fancy.css index.html qr.js solo.js style.css icon.svg
  icon-180.png icon-192.png icon-512.png icon-maskable.png
  font-alfa.woff2 font-barlow.woff2 font-barlowbold.woff2 font-condensed.woff2 font-condensedbold.woff2
  fx-agave.webp fx-cactus.webp fx-car.webp fx-car2.webp fx-clear.webp fx-depot.webp fx-ground.webp fx-hero.webp fx-herosmall.webp
  fx-loco0.webp fx-loco1.webp fx-loco2.webp fx-loco3.webp fx-loco4.webp fx-loco5.webp fx-loco6.webp fx-loco7.webp fx-loco8.webp
  fx-loco9.webp fx-loco10.webp fx-logo.webp fx-pips.webp fx-planks.webp fx-puff.webp fx-siding1.webp fx-siding2.webp fx-siding3.webp
  fx-smoke.webp fx-stop.webp fx-tile.webp fx-tileflat.webp fx-tower.webp fx-track.webp`.split(/\s+/);

addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES.map(f => new Request(f, { cache: "reload" })))).then(() => skipWaiting()));
});
addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith("mexican-train-") && k !== CACHE).map(k => caches.delete(k)))).then(() => clients.claim()));
});

addEventListener("fetch", e => {
  const url = new URL(e.request.url), base = new URL("./", location).href, file = (url.origin + url.pathname).slice(base.length);
  if (e.request.method !== "GET" || !url.href.startsWith(base) || !FILES.includes(file || "./")) return;      // the server's own business
  const key = base + file;
  const fresh = fetch(key, { cache: "no-cache" }).then(async r => {
    if (r.ok) await (await caches.open(CACHE)).put(key, r.clone());
    return r;
  });
  const kept = () => caches.match(key);
  e.waitUntil(fresh.catch(() => { }));
  if (/\.(webp|woff2|png|svg)$/.test(file)) return e.respondWith(kept().then(r => r || fresh));               // pictures: at once, then update
  // The page and its code: the newest, unless the connection is down or slow.
  const slow = new Promise(r => setTimeout(r, 3000)).then(kept).then(r => r || fresh);
  e.respondWith(Promise.race([fresh.then(r => r.ok ? r : kept().then(k => k || r)), slow]).catch(() => kept().then(r => r || Response.error())));
});
