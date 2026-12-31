"use strict";
/* Keeps a copy of the game on the device, so the installed app opens without a connection.
   Every file in web/ the page uses must be listed; tests/test_app.py checks. */
const CACHE = "mexican-train-1";
const FILES = `./ app.js app.webmanifest art.js engine.js fancy.css index.html qr.js solo.js style.css icon.svg
  snd-crossing.mp3 snd-depart.mp3 snd-rails.mp3 snd-steam.mp3
  snd-horn0.mp3 snd-horn1.mp3 snd-horn2.mp3 snd-horn3.mp3 snd-horn4.mp3 snd-horn5.mp3 snd-horn6.mp3 snd-horn7.mp3 snd-horn8.mp3 snd-horn9.mp3
  icon-180.png icon-192.png icon-512.png icon-maskable.png
  font-alfa.woff2 font-barlow.woff2 font-barlowbold.woff2 font-condensed.woff2 font-condensedbold.woff2
  fx-agave.webp fx-cactus.webp fx-clear.webp fx-depot.webp fx-depotnight.webp fx-lantern.webp fx-lights.webp fx-endleft.webp fx-endright.webp fx-ground.webp fx-hero.webp fx-herosmall.webp
  fx-carflat0.webp fx-carflat1.webp fx-carflat2.webp fx-carflat3.webp fx-carflat4.webp fx-carflat5.webp fx-carflat6.webp fx-carflat7.webp fx-carflat8.webp fx-carflat9.webp fx-carflat10.webp
  fx-cartall0.webp fx-cartall1.webp fx-cartall2.webp fx-cartall3.webp fx-cartall4.webp fx-cartall5.webp fx-cartall6.webp fx-cartall7.webp fx-cartall8.webp fx-cartall9.webp fx-cartall10.webp
  fx-loco0.webp fx-loco1.webp fx-loco2.webp fx-loco3.webp fx-loco4.webp fx-loco5.webp fx-loco6.webp fx-loco7.webp fx-loco8.webp
  fx-loco9.webp fx-loco10.webp fx-logo.webp fx-pips.webp fx-planks.webp fx-puff.webp fx-siding1.webp fx-siding2.webp fx-siding3.webp
  fx-siding4.webp fx-siding5.webp fx-siding6.webp fx-siding7.webp fx-siding8.webp fx-siding9.webp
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
  if (/\.(webp|woff2|png|svg|mp3)$/.test(file)) return e.respondWith(kept().then(r => r || fresh));               // pictures and sounds: at once, then update
  // The page and its code: the newest, unless the connection is down or slow.
  const slow = new Promise(r => setTimeout(r, 3000)).then(kept).then(r => r || fresh);
  e.respondWith(Promise.race([fresh.then(r => r.ok ? r : kept().then(k => k || r)), slow]).catch(() => kept().then(r => r || Response.error())));
});
