"use strict";
/* ---------- helpers ---------- */
const $ = s => document.querySelector(s);
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === false || v == null) continue;
    if (k === "html") el.innerHTML = v;                   // only ever our own SVG
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el && typeof v === "boolean") el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat(9).filter(k => k != null && k !== false));
  return el;
}
const art = (html, cls) => h("span", { html, class: cls || null });
const lo = t => t >> 4, hi = t => t & 15, dbl = t => lo(t) === hi(t);
const has = (t, v) => lo(t) === v || hi(t) === v;
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const saved = {
  get: k => { try { return localStorage.getItem("mt." + k); } catch { return null; } },
  set: (k, v) => { try { v == null ? localStorage.removeItem("mt." + k) : localStorage.setItem("mt." + k, v); } catch { /* private mode */ } },
};

let token = saved.get("token"), me = null, info = {};
let numbers = saved.get("numbers") === "1", muted = saved.get("muted") === "1", buzzes = saved.get("buzz") !== "0";
let G = null, order = [], selected = null, polling = null, overlay = null, clockEnd = 0, seenRound = "", yardScroll = {};
let toastTimer, toastAt = 0, aboutTile = false;

// A message just below whatever bar is at the top, so it never covers whose turn it is.
function toast(text, stay) {
  const t = $("#toast"), bar = innerHeight > innerWidth && $(".own") || $(".table:not(.screen) .status") || $(".table .head");
  t.style.top = (bar ? bar.getBoundingClientRect().bottom : 0) + 12 + "px";
  t.textContent = text;
  t.classList.add("show");
  toastAt = Date.now(); aboutTile = false;
  clearTimeout(toastTimer);
  if (!stay) toastTimer = setTimeout(hideToast, Math.max(3200, text.length * 65));
}
const hideToast = () => { aboutTile = false; $("#toast").classList.remove("show"); };

// A nudge when it's your turn, stronger when you're probably watching the big screen. iPhones have no such thing.
const canBuzz = Boolean(navigator.vibrate) && matchMedia("(pointer: coarse)").matches;
const buzz = () => { if (canBuzz && buzzes && !bigScreen) navigator.vibrate(G && G.big ? [300, 120, 300] : 150); };
let solo = false;                                        // no server: games against the computer on this device
async function api(path, body, signal) {
  if (solo) return Solo.api(path, body, signal);
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  let timer;
  if (!signal) { const late = new AbortController(); signal = late.signal; timer = setTimeout(() => late.abort(), 15000); }
  const res = await fetch("api/" + path, {
    method: body ? "POST" : "GET", headers, signal, body: body ? JSON.stringify(body) : undefined,
  }).finally(() => clearTimeout(timer));
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || "The server had a problem"), { status: res.status });
  return data;
}
// Wrap a click handler: show errors, and ignore double clicks while waiting.
const guard = fn => async e => {
  e && e.preventDefault && e.preventDefault();
  if (guard.busy) return;
  guard.busy = true;
  try { await fn(e); } catch (err) {
    if (err.status === 401 && me) signedOut(); else toast(err.status ? err.message : "Can't reach the server");
  } finally { guard.busy = false; }
};
let bigScreen = false;                                   // this device is the shared screen of a Big Screen game
const act = (type, extra) => api("games/" + G.code, { type, ...(bigScreen && { screen: true }), ...extra });

/* ---------- sound: short clips of real trains (see SOUND_CREDITS) ---------- */
let audio, mixer, stuck = false;                         // stuck: the sound system says it is running, but isn't
const CLIPS = ["rails", "crossing", "depart", "steam", "horn0", "horn1", "horn2", "horn3", "horn4", "horn5", "horn6", "horn7", "horn8", "horn9"];
const clips = {};                                        // name -> a promise of the file, later of the sound in it
for (const k of CLIPS) (clips[k] = fetch(`snd-${k}.mp3`).then(r => r.ok ? r.arrayBuffer() : Promise.reject(r.status))).catch(() => { delete clips[k]; });
// The place sounds go to: a limiter, so that several at once never crackle. Null while muted.
function speaker(tap) {
  if (muted) return null;
  try {
    if (tap && stuck) { audio.close().catch(() => { }); audio = chugging = null; stuck = false; patience = Math.min(patience * 2, 16000); }      // only a tap may start a new one
    if (!audio) {
      audio = new (window.AudioContext || window.webkitAudioContext)();
      for (const k of Object.keys(clips)) (clips[k] = clips[k].then(data => data instanceof AudioBuffer ? data : new Promise((done, failed) => audio.decodeAudioData(data, done, failed)))).catch(() => { });
      mixer = audio.createDynamicsCompressor(); mixer.threshold.value = -12; mixer.connect(audio.destination);
    }
    if (audio.state !== "running") audio.resume().catch(() => { });
    return mixer;
  } catch { return null; }
}
// Phones only allow sound once the page has been tapped.
for (const type of ["pointerup", "touchend", "keydown"]) addEventListener(type, e => { speaker(e); listen(); }, { capture: true, passive: true });
// iPhones can lose a page's sound for good once the phone was locked, a call came in or another app was used:
// it still says "running", but its clock stands still. So look at the clock, and start afresh at the next tap.
// Some phones are only slow to start, and starting afresh would make them begin again. So give it time, and more each time.
let listening = null, patience = 2000;
function listen() {
  if (!audio || muted || document.hidden || listening === audio) return;
  const was = listening = audio, since = Date.now(), at = was.currentTime;
  const check = () => {
    const alive = was.currentTime !== at;
    if (!alive && was === audio && !document.hidden && Date.now() - since < patience) return setTimeout(check, 250);
    if (listening === was) listening = null;
    if (was === audio && !document.hidden) stuck = !alive;
  };
  setTimeout(check, 250);
}
const wakeSound = () => { if (audio && !document.hidden) { speaker(); listen(); } };
document.addEventListener("visibilitychange", wakeSound);
addEventListener("pageshow", wakeSound);
async function sound(name, volume, skip = 0, late = 500) {
  const out = speaker(), asked = Date.now();
  if (!out || !clips[name]) return;
  try {
    const [clip] = await Promise.all([clips[name], audio.state === "running" || audio.resume()]);
    if (muted || Date.now() - asked > late) return;      // better silent than late
    const src = audio.createBufferSource(), gain = audio.createGain();
    src.buffer = clip; gain.gain.value = volume;
    src.connect(gain); gain.connect(out); src.start(0, skip);
  } catch { /* a game without sound is still a game */ }
}
const turnSound = () => sound("rails", .65);             // a turn is over
const crossing = () => sound("crossing", 1);             // someone is down to one tile
const HORN_NAMES = ["Steam whistle", "Shrill whistle", "Little engine", "Mainline freight", "Streamliner", "Five-chime", "Three-chime", "Deep diesel", "Quick toot", "Yard horn"];      // snd-horn0.mp3 and so on
const horn = i => sound("horn" + (G && G.players[i] ? G.players[i].horn ?? 0 : 0), .9, 0, 2000);        // a player's own: their turn has come, or they won
/* The winner's engine chugs away: slow at first, quicker as it gathers speed, then fainter and duller
   with distance, until a second after it has left the screen. `gone` is how far through it is, 0 to 1. */
const FAR = 1;
let chugging = null;
async function chugAway(seconds, gone) {
  const out = speaker(), asked = Date.now();
  if (!out || !clips.depart) return;
  try {
    const [clip] = await Promise.all([clips.depart, audio.state === "running" || audio.resume()]);
    const at = audio.currentTime, late = (Date.now() - asked) / 1000, all = seconds + FAR, end = at + all * (1 - gone) - late;
    if (muted || end - at < .5 || !G || G.status === "playing") return;
    hushTrain();
    const src = audio.createBufferSource(), gain = audio.createGain(), air = audio.createBiquadFilter();
    const speed = g => .75 + .45 * g, away = Math.max(at + .01, end - all * .52);
    src.buffer = clip; src.loop = true;
    src.playbackRate.setValueAtTime(speed(gone), at); src.playbackRate.linearRampToValueAtTime(speed(1), end);
    air.type = "lowpass"; air.frequency.setValueAtTime(12000, at); air.frequency.setValueAtTime(12000, away); air.frequency.exponentialRampToValueAtTime(900, end);
    gain.gain.setValueAtTime(.8, at); gain.gain.setValueAtTime(.8, away); gain.gain.exponentialRampToValueAtTime(.05, end); gain.gain.linearRampToValueAtTime(0, end + .1);
    src.connect(air); air.connect(gain); gain.connect(out); src.start(at); src.stop(end + .1);
    chugging = { src, gain };
  } catch { /* as above */ }
}
function hushTrain() {                                   // muted, or everyone has moved on
  if (!chugging) return;
  const { src, gain } = chugging, now = audio.currentTime;
  chugging = null;
  try { gain.gain.cancelScheduledValues(now); gain.gain.setTargetAtTime(0, now, .05); src.stop(now + .3); } catch { /* already over */ }
}
const clunk = () => sound("rails", .5, .14);             // straight to the clack
const hiss = () => sound("steam", 1);                    // someone had to draw
const SOUND_CREDITS = [["Rails", "stephan", "Public domain", "Complete_train_ride_4_minutes.ogg"], ["Departing engine", "aradlaw", "Public domain", "Steam_engine.ogg"], ["Railroad crossing", "VincentLR", "CC BY-SA 4.0", "Il_segnale_acustico_di_un_passaggio_a_livello_automatico.wav"],
  ["Steam whistle", "Glaneur de sons", "CC BY 3.0", "Train_sounds_from_Iowa_-_Glaneur_de_sons.ogg"], ["Shrill whistle", "Work With Sounds / Konrad Gutkowski", "CC BY 4.0", "WWS_SteamWhistle.ogg"],
  ["Little engine", "Alex Alex Lep", "Public domain", "Parovoz_sound.ogg"], ["Mainline freight", "HarveyHenkelmann", "Public domain", "AirChime_K5LA.ogg"], ["Streamliner", "HarveyHenkelmann", "Public domain", "Nathan_P5.ogg"],
  ["Five-chime", "HarveyHenkelmann", "Public domain", "Nathan_M5.ogg"], ["Three-chime", "HarveyHenkelmann", "Public domain", "Leslie_S-3L.ogg"], ["Deep diesel", "HarveyHenkelmann", "Public domain", "Leslie_A200-156.ogg"],
  ["Quick toot", "HarveyHenkelmann", "Public domain", "Prime_PM-920.ogg"], ["Yard horn", "Work With Sounds / Konrad Gutkowski", "CC BY 4.0", "WWS_Signalhorn.ogg"],
  ["Steam", "Work With Sounds / Technical Museum of Slovenia", "CC BY 4.0", "WWS_SteamlocomotiveS06-018Steamrelease.ogg"]];
const LICENSES = { "CC BY 4.0": "https://creativecommons.org/licenses/by/4.0/", "CC BY-SA 4.0": "https://creativecommons.org/licenses/by-sa/4.0/", "CC BY 3.0": "https://creativecommons.org/licenses/by/3.0/" };
const soundCredits = () => h("details", { class: "rules" }, h("summary", {}, "Sound credits"),
  h("p", { class: "muted" }, "Real recordings from Wikimedia Commons, shortened and adjusted for this game. Each clip keeps the license of its recording."),
  h("ul", { class: "credits" }, SOUND_CREDITS.map(([what, who, license, file]) => h("li", {}, h("a", { href: "https://commons.wikimedia.org/wiki/File:" + file, target: "_blank", rel: "noopener" }, what), `: ${who}, `,
    LICENSES[license] ? h("a", { href: LICENSES[license], target: "_blank", rel: "noopener" }, license) : license.toLowerCase()))));

/* ---------- a steady hand ---------- */
// Every update redraws the page, which would swallow a click between press and release, or stop a scroll.
// So updates wait until the finger or mouse button is up and any scrolling has settled, but not for long.
const press = { ids: new Set(), at: 0, fresh: false, scrolled: 0, flung: 0, turning: 0, touch: false, swiped: false };
addEventListener("pointerdown", e => { press.at = Date.now(); press.ids.add(e.pointerId); press.fresh = true; press.touch = false; }, true);
for (const type of ["pointerup", "pointercancel"]) addEventListener(type, e => press.ids.delete(e.pointerId), true);
// Scrolling by touch cancels the pointer, so follow the finger itself as well.
// The end is listened for on what was touched, because it may have been redrawn away by then.
const fingerUp = e => { if (!e.touches.length) { press.touch = false; if (press.swiped) press.flung = Date.now(); } };
addEventListener("touchstart", e => {
  press.touch = true; press.swiped = false;
  for (const type of ["touchend", "touchcancel"]) e.target.addEventListener(type, fingerUp, { once: true, passive: true });
}, { capture: true, passive: true });
addEventListener("touchmove", () => { press.swiped = true; }, { capture: true, passive: true });
addEventListener("scroll", () => { press.scrolled = Date.now(); }, { capture: true, passive: true });
const pressing = () => Date.now() < press.turning || (press.ids.size > 0 || press.touch || Date.now() - press.flung < 1500 && Date.now() - press.scrolled < 120) && Date.now() - press.at < 6000;
async function steady() { while (pressing()) await new Promise(r => setTimeout(r, 40)); }

/* ---------- navigation ---------- */
const go = hash => { if (location.hash === hash) route(); else location.hash = hash; };
const goHome = () => { if (location.hash === "#/") route(); else location.replace("#/"); };        // from a game that is gone, so Back doesn't return to it
const screenCode = () => (location.hash.match(/^#\/s\/([A-Za-z0-9]{5})$/) || [])[1];
const inviteCode = () => (location.hash.match(/^#\/g\/([A-Za-z0-9]{5})$/) || [])[1];

let restScroll = () => { };                              // the hand stays where it was scrolled to
function show(...nodes) {
  const was = document.activeElement, focus = was && was.id, keyboard = was && was.closest(".table") && was.matches(":focus-visible");
  const kept = [".platform", ".hand"].map(q => [q, $(q) ? $(q).scrollTop : 0]);
  $("#app").replaceChildren(...nodes);
  restScroll = () => kept.forEach(([q, top]) => { if (top && $(q)) $(q).scrollTop = top; });
  restScroll();
  // If the focused tile or button is gone, someone playing by keyboard carries on from their hand.
  const again = focus && document.getElementById(focus) || keyboard && $(".hand button");
  if (again) again.focus({ preventScroll: true });
}
// Open a dialog, or close it with null. The page behind is out of reach meanwhile, and gets the focus back after.
let opener = "";
function showOverlay(node) {
  const old = $("#overlay .sheet"), next = node && node.querySelector(".sheet"), was = document.activeElement;
  const title = s => s.querySelector("h2").textContent;
  const same = old && next && title(old) === title(next) && { top: old.querySelector(".within").scrollTop, open: [...old.querySelectorAll("details")].map(d => d.open), focus: was && old.contains(was) && was.id };
  if (node && !old) { opener = was && was.id || ""; hideToast(); }
  overlay = node ? true : null;
  $("#overlay").replaceChildren(...(node ? [node] : []));
  $("#app").inert = Boolean(node);
  if (next) {
    next.querySelector("h2").id = "sheet-title";
    next.setAttribute("aria-labelledby", "sheet-title");
    const within = next.querySelector(".within");
    if (same) next.querySelectorAll("details").forEach((d, i) => { d.open = same.open[i]; });
    (same && same.focus && document.getElementById(same.focus) || within).focus({ preventScroll: true });
    if (same) within.scrollTop = same.top;
  } else if (old) {
    const back = opener && document.getElementById(opener);
    if (back) back.focus({ preventScroll: true });
    if (resultsDue) setTimeout(showResults, 250, resultsDue);
  }
}
let veiled = null;                                       // where the press began: dragging out of a dialog must not close it
function sheet(...kids) {
  return h("div", { class: "veil", onpointerdown: e => { veiled = e.target; }, onclick: e => { if (e.target === veiled && veiled.classList.contains("veil")) showOverlay(null); } },
    h("div", { class: "sheet", role: "dialog", "aria-modal": "true" },
      h("div", { class: "shut" }, h("button", { id: "shut", type: "button", "aria-label": "Close", html: ICONS.close, onclick: () => showOverlay(null) })), h("div", { class: "within", tabindex: -1 }, ...kids)));      // only this part scrolls
}
// Ask before doing something that matters, on a proper sign rather than a browser pop-up.
function ask(title, text, yes, fn, no = "Never mind") {
  showOverlay(sheet(h("h2", {}, title), h("p", {}, text),
    h("div", { class: "foot" }, closeBtn(no), h("button", { id: "yes", class: "btn", onclick: guard(async () => { await fn(); showOverlay(null); }) }, yes))));
}
const askEnd = (code, lobby, done) => ask(solo ? "End this game?" : "End game " + code + "?",
  solo ? "This throws the game away. It can't be reopened, and it won't count in your history." : lobby ? "This closes the game for everyone who has joined. The invite code will stop working."
    : "This stops the game for everyone, for good. It can't be reopened, and it won't count in the scores or history.",
  "End the game", async () => {
    if (polling) polling.abort();
    try { await api("games/" + code, { type: "end" }); } catch (e) { if (e.status !== 404) { if (G) enterGame(code); throw e; } }
    done();
  }, "Keep it running");

addEventListener("keydown", e => { if (e.key === "Escape") { if (overlay) showOverlay(null); else if (allTrains) showTrains(false); else if (selected != null) { selected = null; renderTable(); } } });

function route(keepPlace) {
  if (polling) polling.abort();
  if (Date.now() - toastAt > 500) hideToast();           // unless it says why we came here
  if (keepPlace !== true) scrollTo(0, 0);
  if (/^#\/[gs]\//.test(location.hash) && !inviteCode() && !screenCode()) {
    toast("That invite link is incomplete. Ask for the 5-letter code.");
    history.replaceState(null, "", "#/");
  }
  hushTrain();
  polling = null; G = null; order = []; selected = null; yardScroll = {}; seenRound = resultsDue = resultsSeen = ""; allTrains = false;
  document.title = "Mexican Train";
  showOverlay(null);
  bigScreen = Boolean(me && screenCode());
  document.documentElement.classList.toggle("tv", bigScreen);
  stirred();
  if (!me) return authPage();
  if (bigScreen) return enterGame(screenCode().toUpperCase());
  if (inviteCode()) return enterGame(inviteCode().toUpperCase());
  if (location.hash === "#/stats") return statsPage();
  homePage();
}
function signedOut() {
  const other = saved.get("token");
  if (other && other !== token) return location.reload();        // signed in again in another tab: carry on as them
  token = me = null; saved.set("token", null); route();
}

/* ---------- train colors ---------- */
const colorOf = i => TRAIN_COLORS[G.players[i].color];
const usualColor = () => { const c = saved.get("color"); return c == null ? undefined : +c; };
function colorPicker() {
  const mine = G.players[G.you].color;
  return h("div", { class: "colors", role: "group", "aria-label": "Your train color" }, TRAIN_COLORS.map((color, c) => {
    const owner = G.players.find((p, i) => p.color === c && i !== G.you && !p.bot);
    const label = COLOR_NAMES[c] + (owner ? `, taken by ${owner.name}` : "");
    return h("button", {
      id: "color-" + c, type: "button", class: "swatch", style: `--c:${color}`, title: label, "aria-label": label,
      "aria-pressed": String(c === mine), disabled: Boolean(owner),
      onclick: guard(async () => {
        if (c === G.players[G.you].color) return;
        await act("color", { color: c });
        saved.set("color", c);
      }),
    }, c === mine ? "✓" : owner ? owner.name[0].toUpperCase() : "");
  }));
}

// Everyone gets a horn of their own by chance, and may swap it in the lobby for any that no other person has.
function hornPicker() {
  const mine = G.players[G.you].horn;
  return h("div", { class: "horns", role: "group", "aria-label": "Your horn" }, HORN_NAMES.map((name, n) => {
    const owner = G.players.find((p, i) => p.horn === n && i !== G.you && !p.bot);
    return h("button", {
      id: "horn-" + n, type: "button", class: "horn", "aria-pressed": String(n === mine), disabled: Boolean(owner), title: owner ? `${owner.name} has this one` : `Hear and choose ${name}`,
      onclick: guard(async () => {
        sound("horn" + n, .9);
        if (n === G.players[G.you].horn) return;
        await act("horn", { horn: n });
      }),
    }, h("span", {}, name), owner && h("small", {}, owner.name));
  }));
}

/* ---------- menus ---------- */
function poster() {
  return h("header", { class: "poster" }, h("div", { class: "steam", "aria-hidden": "true" }, Array.from({ length: 16 }, () => h("i"))), h("h1", { "aria-label": "Mexican Train" }, h("img", { src: "fx-logo.webp", alt: "", width: 1216, height: 493 })));
}

function authPage(mode = "guest", typed) {
  if (solo) mode = "guest";
  const code = inviteCode();
  const upgrade = me && me.guest;
  if (upgrade && mode === "guest") mode = "register";
  const name = h("input", { id: "name", autocomplete: "username", maxlength: 16, required: true, value: typed != null ? typed : me ? me.name : "" });
  const wrong = h("p", { class: "wrong", role: "alert" });
  const pass = h("input", { id: "pass", type: "password", autocomplete: mode === "login" ? "current-password" : "new-password", required: true });
  const tabs = [["guest", "Play as guest"], ["register", "New account"], ["login", "Sign in"]].filter(t => !(upgrade && t[0] === "guest"));
  const cover = [helpButton("link"), installLink()];
  const text = {
    guest: solo ? "Take on the computer. Your games and scores stay on this device." : "Just pick a name and play. You can turn this into an account later and keep your results.",
    register: "An account keeps your game history and puts you on the scoreboard, on any device.",
    login: upgrade ? "Your guest games and results will move to the account you sign in to." : "Welcome back.",
  }[mode];
  show(h("main", { class: "page" }, poster(),
    h("form", { class: "card", style: "max-width:460px;margin:auto", onsubmit: guard(async () => {
      wrong.textContent = "";
      let r;
      try { r = await api(mode, { name: name.value, password: pass.value }); } catch (e) {
        if (!e.status) throw e;
        wrong.textContent = e.message;
        return;
      }
      if (r.token) { token = r.token; saved.set("token", token); }
      me = r.user;
      route();
    }) },
      code && !solo && h("p", {}, h("b", {}, "You're invited to game " + code.toUpperCase() + ".")),
      !solo && h("div", { class: "tabs", role: "tablist" }, tabs.map(([id, label]) =>
        h("button", { id: "tab-" + id, type: "button", role: "tab", "aria-selected": String(id === mode), onclick: () => authPage(id, name.value) }, label))),
      h("p", { class: "muted" }, text),
      h("label", { class: "field" }, "Name", name),
      mode !== "guest" && h("label", { class: "field" }, "Password", pass),
      wrong,
      h("div", { class: "row" },
        h("button", { class: "btn" }, { guest: solo && me ? "Change name" : "Climb aboard", register: "Create account", login: "Sign in" }[mode]),
        upgrade || solo && me ? h("button", { type: "button", class: "link", onclick: route }, solo ? "Cancel" : "Not now") : cover))));
}

/* ---------- full screen on a phone or tablet held sideways ---------- */
// Browsers want a tap before going full screen. Chrome makes an exception as the device is really
// turned; elsewhere the next tap in the game does it. Leaving full screen keeps it off until the
// next turn, or the button. iPhones can't do it at all, so they never see the button.
const handheld = matchMedia("(pointer: coarse)").matches && Boolean(document.fullscreenEnabled), sideways = matchMedia("(orientation: landscape)");
let fullNext = true;                                     // go full screen at the next chance
const goFull = () => document.documentElement.requestFullscreen({ navigationUI: "hide" }).then(() => { fullNext = false; }, () => { });
const fullButton = () => handheld && h("button", { class: "icon full", id: "full-btn", "aria-label": "Full screen", html: ICONS.full, onclick: goFull });
// The shared screen of a Big Screen game has one of its own, on the invite page and during play.
const toggleFull = () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => { });
const fullLabel = () => document.fullscreenElement ? "Exit full screen" : "Full screen";
document.addEventListener("fullscreenchange", () => { const b = $("#screen-full"); if (b) b.textContent = fullLabel(); });
// The mouse pointer is in the way on a full-screen big screen, so it goes once nobody has touched anything for a while.
const REST = 3000;
const isFull = () => Boolean(document.fullscreenElement) || matchMedia("(display-mode: fullscreen)").matches || innerHeight >= screen.height;      // F11 too
let resting = 0, pointerAt = "";
function stirred(e) {
  if (e && e.type === "pointermove") {                   // browsers also report a move when the page changes under a still mouse
    const at = e.screenX + "," + e.screenY;
    if (at === pointerAt) return;
    pointerAt = at;
  }
  clearTimeout(resting);
  document.documentElement.classList.remove("resting");
  if (bigScreen && isFull()) resting = setTimeout(() => document.documentElement.classList.toggle("resting", bigScreen && isFull()), REST);
}
for (const type of ["pointermove", "pointerdown", "wheel", "keydown"]) addEventListener(type, stirred, { capture: true, passive: true });
document.addEventListener("fullscreenchange", () => stirred());
addEventListener("resize", () => stirred());
function leaveFull() {
  fullNext = true;
  if (handheld && !bigScreen && document.fullscreenElement) document.exitFullscreen().catch(() => { });
}
const wantsFull = () => fullNext && !bigScreen && $(".table") && !document.fullscreenElement;
function turned() {
  if (screen.orientation ? !screen.orientation.type.startsWith("landscape") : !sideways.matches) return leaveFull();
  fullNext = true;
  if (wantsFull()) goFull();
}
if (handheld) {
  if (screen.orientation && screen.orientation.addEventListener) screen.orientation.addEventListener("change", turned);
  else sideways.addEventListener("change", turned);
  addEventListener("pointerup", () => { if (sideways.matches && wantsFull()) { fullNext = false; goFull(); } });
}

/* ---------- putting the game on a home screen ---------- */
const apple = /iPhone|iPad|iPod/.test(navigator.userAgent) || /Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1;
const android = /Android/.test(navigator.userAgent);
const installed = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
let installPrompt = null;                                // the browser's own offer, if it makes one
const canInstall = () => !installed() && Boolean(installPrompt || apple || android);
const installLink = () => h("span", { class: "install-link", hidden: !canInstall() }, h("button", { type: "button", class: "link", onclick: () => showOverlay(sheet(installTip(), h("div", { class: "foot" }, closeBtn(), installBtn()))) }, "Install app"));
const installBtn = () => installPrompt && h("button", { class: "btn", onclick: guard(async () => {
  const offer = installPrompt;
  installPrompt = null;                                  // it can only be used once
  offer.prompt();
  await offer.userChoice;
  showOverlay(null); showInstall();
}) }, "Install");
function installTip() {
  const step = (...text) => h("li", {}, h("span", {}, text)), glyph = name => h("i", { class: "glyph", html: ICONS[name] });
  const how = installPrompt ? null
    : apple ? [step("Tap ", glyph("share"), h("b", {}, "Share"), " in Safari. You may need to tap ", h("b", {}, "•••"), " first."), step("Scroll down and choose ", glyph("add"), h("b", {}, "Add to Home Screen"), "."), step("Tap ", h("b", {}, "Add"), ".")]
      : [step("Tap ", glyph("dots"), " to open the browser menu."), step("Choose ", h("b", {}, "Install app"), " or ", h("b", {}, "Add to Home screen"), "."), step("Follow the prompts to add it.")];
  return [h("div", { class: "install-head" }, h("img", { src: "icon-192.png", alt: "", width: 64, height: 64 }), h("h2", {}, "Put it on your home screen")),
    h("p", {}, solo ? "It opens like any other app, and works without the internet." : "Open the game in one tap. The computer it runs on still has to be switched on."),
    how && h("ol", { class: "steps" }, how),
    apple && h("p", { class: "muted" }, solo ? "Do this before you start playing: the home screen version keeps its own games and scores." : "The home screen version signs in separately, so use an account to keep your results together.")];
}
function installCard() {
  return h("section", { class: "card install-card", hidden: !canInstall() }, installTip(),
    h("div", { class: "row" }, installBtn(), h("button", { class: "btn plain", onclick: () => { saved.set("tip", "0"); homePage(); } }, "Not now")));
}
// The browser can make its offer after the page is drawn.
function showInstall() {
  document.querySelectorAll(".install-link").forEach(x => { x.hidden = !canInstall(); });
  const card = $(".install-card");
  if (card) card.replaceWith(installCard());
}
addEventListener("beforeinstallprompt", e => { e.preventDefault(); installPrompt = e; showInstall(); });
addEventListener("appinstalled", () => { installPrompt = null; showInstall(); toast("Installed. Look for the red locomotive."); });

/* ---------- how to play ---------- */
const helpButton = (cls = "btn small plain") => h("button", { id: "help", type: "button", class: cls, onclick: () => showOverlay(helpSheet()) }, "How to play");
function helpSheet() {
  const line = (...tiles) => h("div", { class: "left demo", role: "img", "aria-label": "Example train: " + tiles.map(t => t.join(" ")).join(", then ") }, tiles.map(([a, b]) => art(tileArt(a, b, true, numbers))));
  const part = (title, ...text) => [h("h3", {}, title), ...text.map(t => typeof t === "string" ? h("p", {}, t) : t)];
  return sheet(h("h2", {}, "How to play"),
    h("p", {}, "Empty your hand by adding dominoes to trains. When someone runs out, everyone else scores the dots they still hold. After the last round, the lowest total wins. From the second round on, each player's total so far is on the cab of their locomotive."),
    part("Building a train", "Every train starts from the engine, a double that changes each round. Each domino must match the number at the end of the train. That number is on the round badge.",
      line([12, 5], [5, 9], [9, 2])),
    part("Your turn", "Play one domino on your own train, on the Mexican Train, or on anyone's train that is open.",
      "Tap a domino, then tap where it goes, or drag it there. If nothing fits, draw one from the boneyard. If that doesn't fit either, your turn ends and your train opens to everyone.",
      "To tidy your hand, drag dominoes into any order, and double-tap one to flip it."),
    part("Open and closed trains", "A green signal and number mean a train is open to everyone. Red means only its owner can play there. Playing on your own train closes it again."),
    part("The Mexican Train", "This green train belongs to nobody, so everyone can play on it once it opens."),
    part("Doubles", "Play a double and you go again to cover it. If you can't, the next player has to, and nobody can play anywhere else until it's covered."),
    part("Good to know", h("dl", {}, [["Boneyard", "The face-down dominoes left to draw from."], ["Stop", "One round. Each stop has a new engine, usually one lower than the last."], ["Blocked round", "Nobody can move and the boneyard is empty, so everyone scores what they hold."]].map(([t, d]) => [h("dt", {}, t), h("dd", {}, d)])),
      "House rules can change many of these. In a game, they're listed in the menu."),
    soundCredits(),
    h("div", { class: "foot" }, closeBtn("Got it")));
}

function topbar(title) {
  return h("nav", { class: "topbar" }, h("b", {}, title),
    h("div", { class: "row" },
      me.guest && h("button", { class: "btn small brass", onclick: () => authPage("register") }, "Save my results"),
      soloByChoice && h("button", { class: "btn small brass", onclick: () => location.reload() }, "Try the server again"),
      location.hash === "#/stats"
        ? h("button", { class: "btn small plain", onclick: () => go("#/") }, "Back to station")
        : h("button", { class: "btn small plain", onclick: () => go("#/stats") }, "Scores and history"),
      helpButton(),
      saved.get("tip") === "0" && installLink(),
      solo ? h("button", { class: "link", onclick: () => authPage() }, "Change name") : h("button", { class: "link", onclick: guard(async () => {
        const out = async () => { await api("logout", {}); signedOut(); };
        if (!me.guest) return out();
        ask("Sign out?", "You're a guest. Signing out loses access to your games and results.", "Sign out", out);
      }) }, "Sign out")));
}

async function newGame(big) {
  let rules = {};
  try { rules = JSON.parse(saved.get("rules")) || {}; } catch { /* first time */ }
  let r;
  try { r = await api("games", { rules, big, color: usualColor() }); } catch (e) {
    if (e.status !== 400 || !Object.keys(rules).length) throw e;
    saved.set("rules", null);
    r = await api("games", { rules: {}, big, color: usualColor() });
  }
  go((big ? "#/s/" : "#/g/") + r.code);
}

let homeGames = "";
const showsHome = () => me && !inviteCode() && !screenCode() && location.hash !== "#/stats";
const listKey = games => JSON.stringify(games.map(g => ({ ...g, at: 0 })));
function gameTickets(games) {
  const where = g => g.status === "lobby" ? "Boarding" : g.status === "finished" ? "Arrived" : `Stop ${g.round} of ${g.rounds}`;
  const enter = g => g.status === "finished" ? "See results" : g.status === "lobby" ? "Return to lobby" : g.yourTurn ? "Play" : "Return to game";
  return games.map(g => h("div", { class: "running" },
    h("button", { id: "game-" + g.code + (g.screen ? "-tv" : ""), class: "ticket", onclick: () => go((g.screen ? "#/s/" : "#/g/") + g.code) },
      h("span", { class: "grow" }, h("b", {}, g.yourTurn ? "Your turn! " : g.screen ? "Big screen: " : "", where(g)), h("br"), h("span", { class: "muted" }, g.players.join(", ") || "Nobody aboard yet")),
      h("span", { class: "stub" }, !solo && g.code, h("small", {}, enter(g) + " ›"))),
    g.canEnd && h("button", { class: "btn small plain", "aria-label": "End game " + g.code, onclick: () => askEnd(g.code, g.status === "lobby", () => { toast("Game ended"); homePage(); }) }, "End game")));
}
// Keep the tickets up to date while the station is on screen, without touching a half-typed code.
async function refreshHome() {
  if (document.hidden || overlay || !showsHome() || !$("#running")) return;
  let games;
  try { games = (await api("me")).games; } catch (e) { return; }
  const box = $("#running"), key = listKey(games);
  if (!box || overlay || key === homeGames || pressing()) return;
  homeGames = key;
  const focus = box.contains(document.activeElement) && document.activeElement.id;
  box.replaceChildren(...gameTickets(games));
  if (focus && document.getElementById(focus)) document.getElementById(focus).focus({ preventScroll: true });
}
setInterval(refreshHome, 4000);
document.addEventListener("visibilitychange", refreshHome);

async function homePage() {
  leaveFull();
  let games = [];
  try { games = (await api("me")).games; } catch (e) { if (e.status === 401) return signedOut(); toast("Can't reach the server"); }
  if (!showsHome()) return;                              // moved on meanwhile
  homeGames = listKey(games);
  const code = h("input", { id: "code", class: "code-input", maxlength: 5, autocomplete: "off", autocapitalize: "characters", required: true, "aria-label": "Invite code" });
  show(h("main", { class: "page" }, poster(), topbar("Hello, " + me.name),
    h("section", { id: "running", "aria-label": "Your games" }, gameTickets(games)),
    h("div", { class: "cols" },
      h("section", { class: "card" }, h("h2", {}, "Start a game"),
        h("p", {}, solo ? "Choose the house rules and how many computer players to take on." : "You'll get a code to share, choose the house rules, and can fill empty seats with computer players."),
        h("button", { class: "btn", onclick: guard(() => newGame(false)) }, "New game"),
        !solo && [h("h3", { style: "margin-top:16px" }, "Playing in one room?"),
        h("p", {}, "Put the trains on this TV or computer. Everyone joins from a phone, which shows only their own dominoes."),
        h("button", { class: "btn brass", onclick: guard(() => newGame(true)) }, "Big Screen game")]),
      solo ? h("section", { class: "card" }, h("h2", {}, "Playing with friends?"), h("p", {}, "Games with other people run on a computer at home. Scan the code on its screen, or open its address in your browser.")) : h("form", { class: "card", onsubmit: guard(async () => {
        const c = code.value.trim().toUpperCase();
        await api("games/" + c, { type: "join", color: usualColor() }).catch(e => { if (e.status !== 400 || !games.some(g => g.code === c)) throw e; });
        go("#/g/" + c);
      }) }, h("h2", {}, "Join a game"), h("label", { class: "field" }, "Invite code", code), h("button", { class: "btn brass" }, "Join")),
      saved.get("tip") !== "0" && installCard())));
}

async function statsPage(people = false) {
  let s;
  try { s = await api("stats" + (people ? "?people=1" : "")); } catch (e) { return e.status === 401 ? signedOut() : toast(e.status ? e.message : "Can't reach the server"); }
  if (location.hash !== "#/stats") return;
  const n = v => v.toFixed(1);
  show(h("main", { class: "page" }, topbar("Scores and history"),
    h("section", { class: "card", style: "margin-bottom:18px" }, h("h2", {}, solo ? "Your record" : "Overall standings"),
      !solo && h("div", { class: "rule" }, h("label", { for: "people" }, "Only count games between people", h("small", {}, "Leaves out games played only against the computer")),
        h("input", { id: "people", class: "switch", type: "checkbox", checked: people, onchange: e => statsPage(e.target.checked) })),
      s.leaderboard.length ? h("div", { class: "scroll" }, h("table", {},
        h("tr", {}, ["Player", "Games", "Won", "Win %", "Rounds won", "Points per round", "Best game"].map(t => h("th", { scope: "col" }, t))),
        s.leaderboard.map(p => h("tr", { class: p.you ? "you" : null }, h("td", {}, p.name), h("td", {}, p.games), h("td", {}, p.wins),
          h("td", {}, Math.round(100 * p.wins / p.games) + "%"), h("td", {}, `${p.roundsWon} of ${p.rounds}`), h("td", {}, n(p.points / Math.max(1, p.rounds))), h("td", {}, p.best)))))
        : h("p", {}, "No finished games yet. Low score wins, so get those tiles down."),
      me.guest && h("p", { class: "muted", style: "margin-top:12px" }, "Guests aren't listed here. Create an account to add your results.")),
    h("section", { class: "card" }, h("h2", {}, "Your games"),
      s.history.length ? s.history.map(g => h("details", {},
        h("summary", {}, h("b", {}, g.players.some(p => p.you && p.won) ? "Won" : "Lost to " + g.players.filter(p => p.won).map(p => p.name).join(" and ")),
          ` · ${new Date(g.at * 1000).toLocaleDateString()} · double-${g.maxPip} · ${plural(g.players[0].scores.length, "round")}`),
        scoreTable(g.players, i => g.players[i].you))) : h("p", {}, "Games you finish will show up here."))));
}

function scoreTable(players, isYou) {
  const rounds = players[0].scores.length;
  const rows = players.map((p, i) => [p, i]).sort((a, b) => a[0].total - b[0].total);
  return h("div", { class: "scroll" }, h("table", {},
    h("tr", {}, h("th", { scope: "col" }, "Player"), h("th", { scope: "col" }, "Total"), Array.from({ length: rounds }, (_, r) => h("th", { scope: "col" }, r + 1))),
    rows.map(([p, i]) => h("tr", { class: isYou(i) ? "you" : null }, h("td", {}, p.name), h("td", {}, h("b", {}, p.total)), p.scores.map(x => h("td", {}, x))))));
}

/* ---------- rules ---------- */
const RULES = [
  ["maxPip", "Domino set", "", [[6, "Double-6 (2–3 players)"], [9, "Double-9 (2–5)"], [12, "Double-12 (2–7)"], [15, "Double-15 (2–9)"]]],
  ["rounds", "Length", "", [[0, "Every double"], [1, "1 round"], [3, "3 rounds"], [5, "5 rounds"], [7, "7 rounds"], [10, "10 rounds"]]],
  ["firstDouble", "Starting double", "Each round moves on to the next lower double, and from the double blank back to the highest. Random never repeats one", r => [[-1, `Highest: double ${r.maxPip}`], [-2, "Random every round"], ...Array.from({ length: r.maxPip }, (_, n) => r.maxPip - 1 - n).map(d => [d, d ? "Double " + d : "Double blank"])]],
  ["mexicanOpens", "Mexican Train opens", "When anyone may start playing on it", [["start", "Right away, even in round 1"], ["lap", "After everyone's first turn"], ["round2", "From round 2 on"]]],
  ["splits", "Splits", "Where a covered double can take a second branch, forking the train in two", [["none", "Not allowed"], ["mexican", "Mexican Train only"], ["all", "Every train"]]],
  ["longFirstTurn", "Long first turn", "Lay as many tiles as you can when you start your own train"],
  ["ownTrainFirst", "Own train first", "You must start your own train before playing anywhere else"],
  ["coverDoubles", "Doubles must be covered", "Nobody can play elsewhere until an open double is covered"],
  ["chainDoubles", "Several doubles in one turn", "After a double you may play more doubles before covering"],
  ["finishOnDouble", "Can go out on a double", "Off: you have to cover your last double to win the round, unless the boneyard is empty"],
  ["mustPlay", "Must play if you can", "Off: you may draw instead, then pass, even with a playable tile"],
  ["drawUntil", "Draw until you can play", "Off: draw one tile, then pass"],
  ["showMoves", "Show available moves", "Highlights the dominoes in your hand that can be played"],
  ["autoArrange", "Auto-Arrange", "Adds a button that sorts your dominoes into the longest train you can make"],
  ["doubleBlank", "Double blank penalty", "Points if you're caught holding it", [[0, "None"], [25, "25 points"], [50, "50 points"]]],
  ["handSize", "Starting tiles", "", [[0, "Standard for the group"], [7, "7"], [9, "9"], [10, "10"], [11, "11"], [12, "12"], [13, "13"], [15, "15"], [17, "17"]]],
  ["clock", "Turn timer", "Limit each turn, or give everyone one chess-style clock for the whole game", [["none", "No limit"], ["turn", "Time per turn"], ["game", "Chess clock"]]],
  ["turnSeconds", "Time per turn", "When it runs out, the computer finishes that turn", [[15, "15 seconds"], [30, "30 seconds"], [60, "1 minute"], [90, "90 seconds"], [120, "2 minutes"]], r => r.clock === "turn"],
  ["gameMinutes", "Time per player", "Runs only on your turns, across all rounds. Once it's gone you get 10 seconds a turn", [[3, "3 minutes"], [5, "5 minutes"], [10, "10 minutes"], [15, "15 minutes"], [20, "20 minutes"], [30, "30 minutes"], [45, "45 minutes"]], r => r.clock === "game"],
];
let ruleChanges = Promise.resolve();
function rulesForm(rules, edit) {
  const change = (key, value) => {                       // one after another, each building on the last
    ruleChanges = ruleChanges.then(async () => {
      if (!G || G.status !== "lobby") return;
      const next = { ...G.rules, [key]: value };
      try { await act("rules", { rules: next }); saved.set("rules", JSON.stringify(next)); if (G) G.rules = next; } catch (e) { if (G) renderLobby(); toast(e.status ? e.message : "Can't reach the server"); }
    });
  };
  return RULES.filter(r => !r[4] || r[4](rules)).map(([key, label, help, options]) => {
    if (typeof options === "function") options = options(rules);
    const id = "rule-" + key, most = Math.floor(((rules.maxPip + 1) * (rules.maxPip + 2) / 2 - 1) / Math.max(1, G.players.length));
    if (key === "handSize" && rules.handSize > most) help = `This set only has enough for ${most} each with ${G.players.length} players`;
    const control = options
      ? edit ? h("select", { id, onchange: e => change(key, options[e.target.selectedIndex][0]) },
        options.map(([v, text]) => h("option", { selected: v === rules[key] }, text)))
        : h("b", { style: "text-align:right" }, (options.find(o => o[0] === rules[key]) || [0, rules[key]])[1])
      : edit ? h("input", { id, type: "checkbox", class: "switch", checked: rules[key], onchange: e => change(key, e.target.checked) })
        : h("b", {}, rules[key] ? "Yes" : "No");
    return h("div", { class: "rule" + (options && edit ? " pick" : "") }, h("label", { for: edit ? id : null }, label, help && h("small", {}, help)), control);
  });
}

/* ---------- joining and following a game ---------- */
async function leaveGame() {
  const code = G.code;
  polling.abort();                                       // or it would report that we are no longer in the game
  try { await act("leave"); } catch (e) { enterGame(code); throw e; }
  goHome();
}
async function enterGame(code) {
  const ctl = polling = new AbortController();
  let version = 0, first = true, wait = 1000, lost = false;
  while (!ctl.signal.aborted) {
    try {
      const state = await patiently(signal => api(`games/${code}?v=${version}${bigScreen ? "&screen=1" : ""}`, null, signal), ctl.signal);
      if (ctl.signal.aborted) return;
      const ends = state.secondsLeft == null ? 0 : Date.now() + state.secondsLeft * 1000;
      if (lost) { lost = false; toast("Connected again"); }
      wait = 1000;
      const news = state.version !== version;
      if (first || state.status === "lobby") await refreshInfo(!news);
      if (ctl.signal.aborted) return;
      if (news) {
        if (!first) await steady();
        if (ctl.signal.aborted) return;
        clockEnd = ends;
        version = state.version; receive(state);
      } else clockEnd = ends;
      first = false;
    } catch (e) {
      if (ctl.signal.aborted) return;
      if (e.status === 409 && first) {                   // arrived by invite link
        first = false;
        try { await api("games/" + code, { type: "join", color: usualColor() }); continue; } catch (e2) { e = e2; }
      }
      if (e.status === 401) return signedOut();
      if (e.status && e.status < 500) { toast(e.message); return goHome(); }
      lost = true;
      toast("Lost the connection. Trying again…", true);
      await new Promise(r => setTimeout(r, wait));
      wait = Math.min(wait * 1.6, 8000);
    }
  }
}

// A request the server answers within seconds. If a dropped connection leaves it hanging, give up and retry.
async function patiently(send, signal) {
  const one = new AbortController(), stop = () => one.abort();
  const timer = setTimeout(stop, 25000);
  signal.addEventListener("abort", stop);
  try { return await send(one.signal); } finally { clearTimeout(timer); signal.removeEventListener("abort", stop); }
}
// The address in invites can change while the lobby is open, for example when the PC joins the Wi-Fi.
async function refreshInfo(redraw) {
  if (solo) return;
  const was = info.inviteBase;
  try { info = await api("info"); } catch { return; }
  if (redraw && was !== info.inviteBase && G && G.status === "lobby") renderLobby();
}

// Say what just happened when a turn ends by itself, because the board has already moved on.
function explain(prev, added, wasMine, mine) {
  if (!prev || prev.round !== G.round || G.status !== "playing" || G.you < 0 || mine) return;
  const seen = prev.log.length ? G.log.lastIndexOf(prev.log[prev.log.length - 1]) : -1, lines = G.log.slice(seen + 1), name = G.players[G.you].name;
  if (wasMine && lines.some(t => t.startsWith(name + " ran out of time"))) return toast("Time's up, so the computer finished your turn");
  const passed = lines.some(t => t === `${name} can't play and passes.`);
  if (passed && wasMine && added.length === 1) toast(`You drew the ${lo(added[0])}|${hi(added[0])}. It doesn't fit, so your turn is over and your train is open.`);
  else if (passed && !added.length) toast("Nothing fits and the boneyard is empty, so your turn was skipped");
}

/* The order a player puts their tiles in survives a reload. */
const orders = () => { try { return new Map(JSON.parse(saved.get("orders"))); } catch { return new Map(); } };
function saveOrder() {
  if (!order.length) return;
  const all = orders();
  all.delete(G.code);
  all.set(G.code, [G.round, order.map(o => [o.t, o.flip ? 1 : 0, o.run ? 1 : 0])]);
  saved.set("orders", JSON.stringify([...all].slice(-10)));                        // the games played most recently
}
function savedOrder() {
  const [round, tiles] = orders().get(G.code) || [];
  return round === G.round ? tiles.map(([t, flip, run]) => ({ t, flip: !!flip, run: !!run })) : [];
}

// On the shared screen, an engine lets off steam for all to see and hear when its player has to draw.
const VENTING = 2500;
let drawnOn = -1;                                        // the last turn that steam was let off for
let vented = {};                                         // seat -> when
const venting = i => Date.now() - vented[i] < VENTING;

function receive(next) {
  const prev = G;
  G = next;
  for (const p of G.players) paintShop(p.color);
  if (G.canPass && !(prev && prev.canPass)) passSince = Date.now();
  // Keep the player's own tile order, adding new tiles at the end.
  const held = new Set(G.hand);
  const fresh = !prev || prev.round !== G.round || prev.status === "lobby";
  if (fresh) { hushTrain(); vented = {}; drawnOn = -1; yardScroll = {}; selected = null; allTrains = false; }
  order = (fresh ? savedOrder() : order).filter(o => held.has(o.t));
  const known = new Set(order.map(o => o.t));
  const added = G.hand.filter(t => !known.has(t));
  if (fresh) added.sort((a, b) => b - a);
  order.push(...added.map(t => ({ t, drawn: fresh ? 0 : Date.now() })));
  saveOrder();
  if (!held.has(selected)) selected = null;

  if (bigScreen && G.nextCode) return go("#/s/" + G.nextCode);          // follow everyone to the rematch
  const pocket = G.big && !bigScreen;
  if (G.status === "lobby") {
    const was = prev && prev.code === G.code && prev.players[prev.you], mine = G.players[G.you];
    if (was && mine && was.ready && !mine.ready && JSON.stringify(prev.rules) !== JSON.stringify(G.rules)) toast("The house rules changed, so say you're ready again");
    return renderLobby();
  }
  const mine = G.turn === G.you && G.status === "playing";
  const wasMine = prev && prev.turn === prev.you && prev.status === "playing";
  if (prev && prev.round === G.round && prev.status === "playing" && !pocket) {
    const played = JSON.stringify(prev.lastPlay) !== JSON.stringify(G.lastPlay), over = G.status !== "playing" || prev.turnNo !== G.turnNo;
    const drew = G.players.flatMap((p, i) => p.count > prev.players[i].count ? [i] : []);
    for (const i of drew) vented[i] = Date.now();
    if (drew.length) { hiss(); drawnOn = prev.turnNo; }
    // One tile left: whoever just played, or anyone else if several moves arrived together.
    if (G.status === "playing" && played && G.players.some((p, i) => p.count === 1 && (i === prev.turn || prev.players[i].count !== 1))) crossing();
    else if (over && !played && drawnOn === prev.turnNo) { /* drew and couldn't play: the steam says it all */ }
    else if (over) { if (drew.length) setTimeout(turnSound, 750); else turnSound(); } else if (played) clunk();
  }
  if (mine && !wasMine) { horn(G.you); buzz(); }
  if (mine && wasMine && added.length === 1 && !fresh && spots(added[0]).length) selected = added[0];      // offer the tile just drawn
  document.title = mine ? "● Your turn · Mexican Train" : "Mexican Train";
  const over = G.status !== "playing" && G.roundWinner != null;
  if (prev && prev.status === "playing" && G.status !== "playing" && $("#overlay .timetable")) showOverlay(null);          // out of date now
  const leaves = over && departure.key !== roundKey();
  if (leaves) departure = { key: roundKey(), at: prev && prev.status === "playing" ? Date.now() : 0, coupled: 0 };
  renderTable();
  if (leaves && departure.at && !pocket && !stillness.matches) {
    showTrack(G.roundWinner);
  }
  follow(prev);
  explain(prev, added, wasMine, mine);

  const key = G.round + G.status;
  if (G.status === "playing") {
    if (seenRound && seenRound !== key && $(".round-sheet")) showOverlay(null);
    seenRound = key;
  } else if (seenRound !== key) {
    seenRound = key;
    const code = G.code;
    setTimeout(() => showResults(code + key), !prev ? 0 : over && !stillness.matches ? timetable(G.trains[G.roundWinner].nodes).end + 300 : 1500);
  } else if (overlay === true && $(".round-sheet")) showOverlay(roundSheet());
}

// The results come up by themselves once, after any dialog that is already open.
let resultsDue = "", resultsSeen = "";
const resultsKey = () => G && G.status !== "playing" && G.status !== "lobby" ? G.code + G.round + G.status : "";
function showResults(key) {
  resultsDue = "";
  if (key !== resultsKey() || key === resultsSeen) return;
  if (overlay) resultsDue = key; else showOverlay(roundSheet());
}

/* ---------- lobby ---------- */
function inviteUrl() {
  const local = /^(localhost|127\.|\[::1\])/.test(location.hostname);
  return (info.publicUrl || local ? info.inviteBase : location.origin) + "/#/g/" + G.code;
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); } catch {           // plain http has no clipboard API
    const t = h("textarea", { style: "position:fixed;opacity:0" });
    t.value = text; document.body.append(t); t.select(); document.execCommand("copy"); t.remove();
  }
  toast("Invite copied");
}
// Anyone may take another name before the game starts.
function nameSheet() {
  const name = h("input", { id: "new-name", maxlength: 16, required: true, autocomplete: "off", value: G.players[G.you].name }), wrong = h("p", { class: "wrong", role: "alert" });
  showOverlay(sheet(h("h2", {}, "Change your name"), h("form", { onsubmit: guard(async () => {
    wrong.textContent = "";
    try { await act("name", { name: name.value }); } catch (e) {
      if (!e.status) throw e;
      wrong.textContent = e.message;
      return;
    }
    if (me.guest || solo) me = { ...me, name: name.value.trim().replace(/\s+/g, " ") };
    showOverlay(null);
  }) }, h("label", { class: "field" }, "Your name", name), wrong,
    !solo && !me.guest && h("p", { class: "muted" }, `This is for this game and its rematches. You still sign in as ${me.name}.`),
    h("div", { class: "foot" }, closeBtn("Never mind"), h("button", { class: "btn" }, "Save name")))));
  name.focus(); name.select();
}
let lobbyRules = "";
// Who a Big Screen game is still waiting for, before it starts and between rounds.
const unready = () => G.players.filter(p => !p.bot && !p.auto && !p.ready).map(p => p.name);
const listed = names => names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
function readyButton() {
  const mine = G.players[G.you], alone = G.players.length < 2, late = unready();
  if (mine.ready && !alone && !late.length) return [h("p", {}, "You're ready. Others can still join, or tap again to start."),
    h("button", { id: "ready", class: "btn", onclick: guard(() => act("ready")) }, "All aboard: start")];
  return [h("p", {}, alone ? "You need at least one more player." : mine.ready ? `You're ready. Waiting for ${listed(late)}.` : "The game starts once everyone is ready."),
    h("button", { id: "ready", class: "btn" + (mine.ready ? " plain" : ""), disabled: alone, onclick: guard(() => act("ready", { ready: !mine.ready })) }, mine.ready ? "Wait, I'm not ready" : "I'm ready")];
}
function renderLobby() {
  const open = document.activeElement, keep = open && open.matches(".rule select") && lobbyRules === JSON.stringify(G.rules);
  lobbyRules = JSON.stringify(G.rules);
  const host = G.isHost, pocket = G.big && !bigScreen, url = inviteUrl();
  const message = `Join my Mexican Train game! Code ${G.code}: ${url}`;
  const offline = /\/\/127\./.test(url), waitingFor = G.players[G.host], late = unready(), missing = waitingFor && !waitingFor.online;
  const page = h("main", { class: "page" },
    h("nav", { class: "topbar" }, h("b", {}, bigScreen ? "Scan the code to climb aboard" : solo ? "Getting up steam" : "Now boarding"),
      bigScreen ? h("div", { class: "row" }, document.fullscreenEnabled && h("button", { id: "screen-full", class: "btn small plain", onclick: toggleFull }, fullLabel()), h("button", { class: "btn small plain", onclick: () => go("#/") }, "Back to station"), host && h("button", { class: "btn small plain", onclick: () => askEnd(G.code, true, () => { toast("Game ended"); goHome(); }) }, "End game"))
        : h("div", { class: "row" }, helpButton(), h("button", { class: "btn small plain", onclick: guard(leaveGame) }, solo ? "Cancel" : "Leave"))),
    !pocket && !solo && h("section", { class: "ticket invite" + (bigScreen ? " poster-size" : "") },
      h("div", { class: "grow", style: "min-width:220px" }, h("div", { class: "muted" }, "Invite code"), h("div", { class: "bigcode" }, G.code),
        offline ? h("p", { class: "url" }, "This PC isn't on a network yet, so other devices can't join. Connect it to the Wi-Fi.") : h("p", { class: "url" }, url),
        h("div", { class: "row" },
          navigator.share && h("button", { class: "btn", onclick: () => navigator.share({ title: "Mexican Train", text: `Join my Mexican Train game! Code ${G.code}`, url }).catch(() => { }) }, "Send invite"),
          h("button", { class: "btn brass", onclick: () => copy(message) }, "Copy invite"))),
      !offline && h("div", { class: "qr", html: qrSvg(url) })),
    h("div", { class: "cols" },
      h("section", { class: "card" }, h("h2", {}, `Players (${G.players.length} of ${G.maxPlayers})`),
        h("ul", { class: "seats" }, G.players.map((p, i) => h("li", {}, art(locoArt(colorOf(i), i + 1)),
          h("span", { class: "grow" }, h("b", {}, p.name), h("br"), h("span", { class: "muted" }, [i === G.host && "Host", p.bot && "Computer", i === G.you && "You", !p.online && "Away"].filter(Boolean).join(", ") || (G.big ? "Aboard" : "Ready"))),
          G.big && !p.bot && h("span", { class: "lamp" + (p.ready ? " go" : "") }, p.ready ? "Ready" : "Not ready"),
          i === G.you && h("button", { id: "rename", class: "link", onclick: nameSheet }, "Change name"),
          host && !pocket && i !== G.you && h("button", { class: "link", onclick: guard(() => act("kick", { seat: i })) }, "Remove")))),
        !G.players.length && h("p", {}, "Nobody yet. Point a phone camera at the code, or open the address and pick a name."),
        !bigScreen && [h("p", { class: "muted" }, "Pick your train color and horn now: once the game starts, they stay."), h("h3", {}, "Your train color"), colorPicker(), h("h3", {}, "Your horn"), h("p", { class: "muted" }, "It sounds when your turn comes, and when you win. Tap to listen."), hornPicker()],
        pocket ? [h("p", {}, "The trains run on the big screen. This phone holds your dominoes."), readyButton()] : host ? h("div", { class: "row" },
          G.big && G.players.some(p => !p.bot) ? h("p", { class: "aboard" }, G.players.length < 2 ? "You need at least one more player." : late.length ? `The game starts once everyone is ready. Waiting for ${listed(late)}.` : `${G.players.find(p => !p.bot).name} is ready and can start the game. Others can still join.`) : h("button", { class: "btn", disabled: G.players.length < 2, onclick: guard(() => act("start")) }, "All aboard: start"),
          h("button", { class: "btn plain", disabled: G.players.length >= G.maxPlayers, onclick: guard(() => act("addBot")) }, "Add computer player"))
          : missing ? [h("p", {}, `${waitingFor.name}, the host, isn't here right now. You can wait, or start without them.`), h("button", { class: "btn", disabled: !G.canStart, onclick: guard(() => act("start")) }, "All aboard: start")]
          : h("p", {}, G.big ? "Waiting for everyone to climb aboard." : `Waiting for ${waitingFor.name} to start the game.`)),
      !pocket && h("section", { class: "card" }, h("h2", {}, "House rules"), rulesForm(G.rules, host))));
  // Someone joining must not close a menu the host has open, so then only the player list changes.
  if (keep && $(".cols > .card")) $(".cols > .card").replaceWith(page.querySelector(".cols > .card"));
  else show(page);
}

/* ---------- table ---------- */
const trainName = i => i === G.players.length ? "Mexican Train" : i === G.you ? "Your train" : G.players[i].name;
const spots = t => G.legal.filter(m => m[0] === t);
const playMove = m => guard(async () => { await act("play", { tile: m[0], train: m[1], node: m[2] }); if (selected === m[0]) selected = null; })();

function pickTile(t, keyboard) {
  if (aboutTile) hideToast();
  if (selected === t) {
    const moves = spots(t);
    if (keyboard && moves.length === 1) return playMove(moves[0]);       // not by tapping: a double-tap flips it
    selected = null;
  } else {
    selected = t;
    if (G.turn === G.you && G.status === "playing" && !spots(t).length) toast(G.doubles.length ? `The double ${doubleValue()} must be covered first` : "That tile has nowhere to go right now"), aboutTile = true;
  }
  renderTable();
  if (showSlots()) { clearTimeout(followed.timer); followed.next = false; followed.watch = null; }
}
// Bring the Play buttons for the selected tile into view.
function showSlots() {
  const first = $(".need button"), row = first && first.closest(".track");
  if (!row) return false;
  row.scrollIntoView({ block: "nearest" });
  [...row.querySelectorAll(".need button")].forEach(b => b.scrollIntoView({ block: "nearest", inline: "nearest" }));
  return true;
}
// Two quick taps in one spot turn the domino end for end. The first has already selected it, so undo that.
let lastTap = null;
const tapsAgain = e => lastTap && G && G.hand.includes(lastTap.t) && Date.now() - lastTap.at < 400 && Math.hypot(e.clientX - lastTap.x, e.clientY - lastTap.y) < 30;
function tapTile(e, t) {
  if (tapsAgain(e)) return flipTile();
  lastTap = { t, at: Date.now(), x: e.clientX, y: e.clientY, before: selected };
  press.fresh = false;                                   // set again by the next press
  pickTile(t);
}
function flipTile() {
  const o = order.find(x => x.t === lastTap.t);
  o.flip = !o.flip;
  order.forEach(x => { x.run = false; });
  selected = lastTap.before;
  lastTap = null;
  hideToast();
  saveOrder();
  turnOver(o);
}
// Turn the domino where it lies. Only once it has come to rest is it put down or raised, and the page redrawn.
const TURN = 260;
function turnOver(o) {
  const btn = document.getElementById("tile-" + o.t);
  if (!btn || stillness.matches) return renderTable();
  press.turning = Date.now() + TURN + 150;
  btn.classList.add("turning");
  btn.replaceChildren(handFace(o));
  btn.firstChild.firstChild.animate([{ rotate: "180deg" }, { rotate: "0deg" }], { duration: TURN, easing: "ease-in-out" });
  setTimeout(() => { if (btn.isConnected) btn.classList.toggle("sel", selected === o.t); }, TURN);
  setTimeout(() => { if (btn.isConnected && lifted == null) renderTable(); }, TURN + 140);
}
// Selecting can move the hand, putting some other button under the second tap. It must not be pressed.
addEventListener("click", e => {
  if (!e.detail || !tapsAgain(e) || e.target.closest("[data-tile]")) return;
  e.stopPropagation(); e.preventDefault();
  if (press.fresh) flipTile();                           // otherwise it is the first tap's own click, landing beside the raised tile
}, true);
const doubleValue = () => { const [t, n] = G.doubles[0]; return G.trains[t].nodes[n].out; };

function statusText() {
  const who = G.players[G.turn];
  if (G.status === "finished") return "End of the line";
  if (G.status === "roundEnd") return G.roundWinner == null ? "Round blocked" : `${G.roundWinner === G.you ? "You win" : G.players[G.roundWinner].name + " wins"} the round`;
  if (G.turn !== G.you && G.big && !bigScreen) return plural((G.you - G.turn + G.players.length) % G.players.length, "turn") + " till you play";
  if (G.turn !== G.you) return (bigScreen ? `All aboard: ${who.name}` : `${who.name} is playing`) + (G.doubles.length ? ` · cover the ${doubleValue()}` : "");
  if (G.doubles.length && (G.legal.length || !G.rules.showMoves)) return `Your turn: cover the double ${doubleValue()}`;
  if (allTrains) return "Your turn: go back to your dominoes";
  if (G.canStop) return "Keep going on your train, or stop here";
  if (selected != null && spots(selected).length) return G.big ? "Now choose a train" : "Now tap where it goes";
  if (G.canPass) return "Your turn: play or pass";
  if (!G.rules.showMoves) return G.boneyard ? "Your turn: play or draw" : "Your turn";
  if (G.legal.length) return "Your turn: pick a tile";
  return G.canDraw ? "Nothing fits: draw a tile" : "Your turn";
}

// Whether the doubles on a train may take a second branch.
const splits = i => G.rules.splits === "all" || G.rules.splits === "mexican" && i === G.players.length;
function trackRow(i) {
  const train = G.trains[i], mex = i === G.players.length, p = G.players[i];
  const open = mex ? G.mexicanOpen : train.open;          // open to the other players
  const moves = selected == null || G.big && !bigScreen ? [] : spots(selected).filter(m => m[1] === i);
  const kids = {};
  train.nodes.forEach((n, k) => (kids[n.parent] = kids[n.parent] || []).push(k));
  const split = splits(i);

  const need = (node, value) => {
    const move = moves.find(m => m[2] === node);
    return h("div", { class: "need on-rail" + (open ? " open" : "") }, move
      ? h("button", { onclick: e => { e.stopPropagation(); playMove(move); }, "aria-label": `Play on ${trainName(i)}` }, "Play")
      : h("span", { title: `Needs a ${value}` }, value));
  };
  const rowsOf = k => {
    for (; k != null; k = (kids[k] || [])[0]) {
      const next = kids[k] || [];
      if (split && dbl(train.nodes[k].tile) && next.length) return rowsOf(next[0]) + (next[1] == null ? 1 : rowsOf(next[1]));
    }
    return 1;
  };
  const railEnd = () => h("div", { class: "rail-end on-rail" });
  // Follow a chain, forking where a double has two branches (or could take a second).
  const chain = start => {
    const out = [];
    for (let k = start; k != null;) {
      const n = train.nodes[k], next = kids[k] || [], d = dbl(n.tile);
      const isNew = G.lastPlay && G.lastPlay[0] === i && G.lastPlay[1] === k;
      out.push(h("div", {
        class: "car on-rail" + (d ? " double" : "") + (isNew ? " new" : "") + (G.doubles.some(x => x[0] === i && x[1] === k) ? " open-double" : ""),
        "data-k": k, role: "img", "aria-label": `${n.in} ${n.out}`,
      }, art(carArt(n.in, n.out, numbers))));
      if (!next.length) { out.push(need(k, n.out), railEnd()); break; }
      if (split && d) {
        const below = next.length === 2 ? rowsOf(next[1]) : 1;            // how far up the siding climbs
        out.push(h("div", { class: "fork", style: `--k:${below}` }, h("i", { class: "siding", style: `background-image:url(fx-siding${Math.min(below, 9)}.webp)` }), h("div", { class: "branch" }, chain(next[0])),
          h("div", { class: "branch" }, h("div", { class: "lead on-rail" }), next.length === 2 ? chain(next[1]) : [need(k, n.out), railEnd()])));
        break;
      }
      k = next[0];
    }
    return out;
  };

  const away = p && !p.bot && !p.online && !p.auto;
  const leaving = departing(i);
  const row = h("section", {
    class: "track" + (leaving ? " departing" : "") + (i === G.turn && G.status === "playing" ? " active" : "") + (moves.length ? " can" : "") + (mex ? " mexican" : ""), "data-train": i,
    style: `--c:${mex ? MEXICAN_COLOR : colorOf(i)};${carPaint(mex ? MEXICAN_COLOR : colorOf(i), mex)}`,
    "aria-label": trainName(i), onclick: () => { if (moves.length === 1) playMove(moves[0]); },
  },
    h("div", { class: "plate" }, h("b", {}, trainName(i)),
      h("span", { class: "tag state" + (!mex && train.open ? " warn" : "") }, leaving ? "departing" : mex ? (open ? "open to all" : "not open yet") : train.open ? "open to all" : "closed"),
      h("span", { class: "grow" }),
      p && (p.count === 1 && G.status === "playing"
        ? h("span", { class: "crossing count" }, h("i"), "1 tile left", h("i"))
        : h("span", { class: "tag count" }, plural(p.count, "tile"))),
      p && p.bank != null && h("span", { class: "tag bank" + (p.bank < 30 ? " warn" : ""), "data-bank": i }, "⏱ " + mmss(p.bank)),
      p && p.auto && h("span", { class: "tag" }, "on autopilot"),
      away && (!bigScreen || G.isHost) && h("button", { class: "btn small brass away", onclick: e => { e.stopPropagation(); guard(() => act("autopilot", { seat: i }))(); } }, "Away: let computer play")),
    mex && G.boneyard > 0 && h("div", { class: "flags", role: "img", "aria-label": `${plural(G.boneyard, "tile")} left in the boneyard`, style: `--n:${G.boneyard}` }),
    h("div", { class: "line" }, art(signalArt(open || leaving), "post"), h("div", { class: "run" }, h("div", { class: "on-rail" }, art(locoArt(mex ? MEXICAN_COLOR : colorOf(i), G.engine, mex, venting(i) ? Date.now() - vented[i] : null, p && p.scores.length ? p.total : null))),
      kids[-1] ? chain(kids[-1][0]) : [need(-1, G.engine), railEnd()], h("div", { class: "land" }))),
    h("i", { class: "bumper left" }), h("i", { class: "bumper right" }));
  return row;
}

const ICONS = {
  share: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 15V3M8 6.500 12 2.500l4 4M8 10H5v11h14V10h-3"/></svg>',
  close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  add: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3.500" y="3.500" width="17" height="17" rx="4"/><path d="M12 8v8M8 12h8"/></svg>',
  dots: '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="12" cy="5" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="12" cy="19" r="2"/></svg>',
  full: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/></svg>',
  scores: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 4h16v16H4zM4 9h16M10 9v11"/></svg>',
  menu: '<svg viewBox="0 0 24 24" stroke="currentColor" stroke-width="2.5"><path d="M3 6h18M3 12h18M3 18h18"/></svg>',
};

const handFace = o => art(o.flip ? tileArt(hi(o.t), lo(o.t), false, numbers) : tileArt(lo(o.t), hi(o.t), false, numbers));
// The tile under the mouse, remembered so that it doesn't bob each time the page is redrawn.
// Phones pretend that a mouse stays where you last tapped, so only a real one counts, and not just after a touch.
let hovered = null, touchedAt = 0;
const realMouse = matchMedia("(any-hover:hover) and (any-pointer:fine)");
function hoverOver(e) {
  const b = e.pointerType === "mouse" && realMouse.matches && Date.now() - touchedAt > 1000 && e.target.closest && e.target.closest("[data-tile]");
  hovered = b ? +b.dataset.tile : null;
  document.querySelectorAll(".hand .hover").forEach(x => { if (x !== b) x.classList.remove("hover"); });
  if (b) b.classList.add("hover");
}
addEventListener("pointerover", hoverOver);
for (const type of ["pointerdown", "pointerup", "pointercancel"]) addEventListener(type, e => { if (e.pointerType !== "mouse") { touchedAt = Date.now(); hoverOver({}); } }, true);
document.documentElement.addEventListener("pointerleave", () => hoverOver({}));
// Whether the hand fits without scrolling, going by where tiles lie. One that is turning or raised sticks out for a moment.
function handFits(hand) {
  const first = hand.firstElementChild, last = hand.lastElementChild;
  if (!first) return true;
  const css = getComputedStyle(hand), below = parseFloat(getComputedStyle(last).marginBottom) || 0;
  return last.offsetTop + last.offsetHeight + below - first.offsetTop + parseFloat(css.paddingTop) + parseFloat(css.paddingBottom) <= hand.clientHeight + 1;
}
function handView(size) {
  const mine = G.turn === G.you && G.status === "playing", hints = G.rules.showMoves, playable = new Set(hints ? G.legal.map(m => m[0]) : []);
  return h("div", { class: "hand" + (mine ? " turn" : ""), style: `--h:${size}px`, "aria-label": "Your tiles" }, order.map(o =>
    h("button", {
      id: "tile-" + o.t, "data-tile": o.t, "aria-pressed": String(selected === o.t), "aria-label": `${lo(o.t)} ${hi(o.t)}${playable.has(o.t) ? ", playable" : ""}`,
      class: [selected === o.t && "sel", hints && mine && (playable.has(o.t) ? "ok" : "dud"), o.run && "linked", lifted === o.t && "lift", hovered === o.t && "hover", Date.now() - o.drawn < 2400 && "drawn"].filter(Boolean).join(" "),
      onclick: e => { if (e.detail === 0) pickTile(o.t, true); },                // keyboard; pointers go through startDrag
      onpointerdown: e => startDrag(e, o),
      style: `--since:${Date.now() - (o.drawn || 0)}ms`,
    }, handFace(o))));
}
let passSince = 0;                                       // Pass can appear right where Draw was, under a second tap
function turnButtons() {
  const mine = G.turn === G.you && G.status === "playing", hints = G.rules.showMoves;
  // Without hints, a missing Draw button would give away that something fits. Offer it; the server checks.
  const offerDraw = G.canDraw || (!hints && mine && G.boneyard > 0 && !G.canPass);
  return h("div", { class: "acts" }, G.big && !bigScreen && h("button", { id: "all-trains", class: "btn small plain", onclick: () => showTrains(true) }, "See all trains"),
        G.status !== "playing" && h("button", { class: "btn small", onclick: () => showOverlay(roundSheet()) }, "Show results"),
        offerDraw && h("button", { id: "draw", class: "btn " + (G.legal.length || !hints ? "plain" : ""), onclick: guard(() => act("draw")) }, "Draw"),
        G.canPass && h("button", { id: "pass", class: "btn brass", onclick: guard(async () => { if (Date.now() - passSince > 600) await act("pass"); }) }, G.canStop ? "Stop here" : "Pass"),
        G.rules.autoArrange && h("button", { id: "arrange", class: "btn small plain", onclick: arrange }, "Arrange"));
}

/* ---------- Big Screen games ---------- */
// The shared screen: choose the columns and scale that show every train as large as will fit.
let screenCols = 0, colsFor = "";                          // columns of trains on the big screen, and in which game
function fitScreen() {
  const yard = $(".yard"), rows = [...yard.children], H = yard.clientHeight, W = yard.clientWidth;
  const lay = (cols, s) => {
    yard.style.gridTemplateColumns = `repeat(${cols},minmax(0,1fr))`;
    yard.style.setProperty("--s", s + "px"); yard.style.setProperty("--u", s + "px");
    rows.forEach((r, i) => { r.style.gridColumn = r.classList.contains("departing") && i % cols ? "1/-1" : ""; });
    endTracks();
    const box = rows.map(r => r.getBoundingClientRect());
    return Math.max(...box.map(b => b.bottom)) - Math.min(...box.map(b => b.top)) + s * .5;
  };
  yard.classList.add("measuring");                       // where cars belong, not where they are mid roll
  yard.style.setProperty("--num", "calc(var(--s)*.58)");   // choose the size for the trains; fitNumbers() follows
  if (colsFor !== G.code) {                              // after a refresh, keep the layout everyone was looking at
    const [code, cols] = (saved.get("cols") || "").split(":");
    colsFor = G.code; if (code === G.code) screenCols = Number(cols) || 0;
  }
  let best = null;
  for (let cols = 1; cols <= Math.min(3, rows.length); cols++) {
    if (cols > 1 && W / cols < 380) break;
    let s = best ? best.high : 50;
    for (let n = 0, was = 0; n < 4 && Math.abs(s - was) > s * .01; n++) { was = s; s = Math.min(100, s * H / lay(cols, s)); }
    for (let tall; s > 10 && (tall = lay(cols, s)) > H;) s *= Math.min(.985, H / tall);
    // Shrink further for long trains, but not to nothing: past that the oldest cars roll off the left.
    const fits = Math.min(...rows.map(r => { const l = r.querySelector(".line"); return l.clientWidth / l.scrollWidth; }));
    const size = Math.floor(s * Math.max(.6, fits)), score = size * Math.min(1, fits / .6) * (cols === screenCols ? 1.15 : 1);
    if (!best || score > best.score) best = { cols, size, score, high: s };
  }
  if (screenCols !== best.cols) saved.set("cols", G.code + ":" + best.cols);
  screenCols = best.cols;
  lay(best.cols, best.size);
  // Everything fitted across, so make just enough room for the full-size numbers too.
  const across = () => Math.min(...rows.map(r => { const l = r.querySelector(".line"); return l.clientWidth / l.scrollWidth; }));
  if (across() < 1) return;
  yard.style.setProperty("--num", NUMBER * numberSize() + "px");
  for (let size = best.size, n = 0, a; n < 4 && (a = across()) < 1; n++) lay(best.cols, size = Math.max(best.size * .85, size * a * .995));
}
// A computer: one train per row, shrunk a little if that helps to show them all. Past that the yard scrolls.
const roomy = matchMedia("(min-width:1000px) and (min-height:481px)"), LEAST = .75;
function fitTable() {
  const yard = $(".yard"), lines = [...yard.querySelectorAll(".track:not(.departing) .line")];
  if (!roomy.matches) return;
  const full = parseFloat(getComputedStyle(yard).getPropertyValue("--s")), least = Math.ceil(full * LEAST);
  const fits = s => {
    yard.style.setProperty("--s", s + "px"); yard.style.setProperty("--u", s + "px");
    return yard.scrollHeight <= yard.clientHeight + 1 && lines.every(l => l.scrollWidth <= l.clientWidth + 1);
  };
  yard.classList.add("measuring");                       // where cars belong, not where they are mid roll
  let low = least, high = full;
  if (!fits(full) && fits(least)) {                      // the largest whole size at which everything shows
    while (high - low > 1) { const s = Math.floor((low + high) / 2); if (fits(s)) low = s; else high = s; }
    fits(low);
  }
  yard.classList.remove("measuring");
}
// The numbers a train can be continued with: usually one, more once it has split.
function endsOf(i) {
  const nodes = G.trains[i].nodes, kids = nodes.map((_, k) => nodes.filter(n => n.parent === k).length);
  const ends = nodes.filter((n, k) => !kids[k] || splits(i) && kids[k] === 1 && dbl(n.tile)).map(n => n.out);
  return nodes.length ? [...new Set(ends)] : [G.engine];
}
// The same places as node numbers, from the top track down.
function endsInOrder(i) {
  const nodes = G.trains[i].nodes, kids = k => nodes.flatMap((n, j) => n.parent === k ? [j] : []);
  const walk = k => { const next = kids(k); return !next.length ? [k] : [...next.flatMap(walk), ...(splits(i) && next.length === 1 && k >= 0 && dbl(nodes[k].tile) ? [k] : [])]; };
  return walk(-1);
}
const fadeChoices = () => { const c = $(".choices"); if (c) c.classList.toggle("more", c.scrollTop + c.clientHeight < c.scrollHeight - 4); };
/* The number each train needs and the tile counts keep one size, readable from across the room,
   however small the trains get. If any would touch something, all of that kind shrink until none do. */
const numberSize = () => Math.min(innerWidth, innerHeight);
function fitNumbers() {
  const yard = $(".yard"), s = parseFloat(yard.style.getPropertyValue("--s")), all = q => [...yard.querySelectorAll(q)];
  const lines = all(".track:not(.departing) .line"), long = lines.filter(l => l.scrollWidth > l.clientWidth);
  // Boxes of what is in view, row by row: only things in the same row, or the edges of the next, can meet.
  const boxes = els => {
    const views = new Map(lines.map(l => [l, l.getBoundingClientRect()]));
    return els.map(({ el, line }) => {
      const r = el.getBoundingClientRect(), v = views.get(line);
      return { el, l: v ? Math.max(r.left, v.left) : r.left, r: v ? Math.min(r.right, v.right) : r.right, t: r.top, b: r.bottom };
    }).filter(b => b.r - b.l > 1);
  };
  const find = q => all(q).map(el => ({ el, line: el.closest(".line") }));
  const touch = (a, b) => a.l < b.r - 1 && b.l < a.r - 1 && a.t < b.b - 1 && b.t < a.b - 1 && a.el !== b.el;
  const fit = (name, what, others, share, least) => {
    const most = Math.max(share * numberSize(), least), inside = find(what), around = find(what + "," + others);
    let allowed = 0;
    const fits = size => {
      yard.style.setProperty(name, size + "px");
      long.forEach(l => { l.scrollLeft = 1e6; });
      const near = boxes(around);
      const hits = boxes(inside).filter(a => near.some(b => touch(a, b))).length;
      if (size === least) allowed = hits;                // can't be helped, so no reason to shrink the rest
      return hits <= allowed;
    };
    if (fits(most)) return;
    fits(least);
    if (allowed && fits(most)) return;
    let low = least, high = most;                        // close in on the largest size that touches nothing
    for (let n = 0; n < 5; n++) { const size = (low + high) / 2; if (fits(size)) low = size; else high = size; }
    yard.style.setProperty(name, low + "px");
    long.forEach(l => { l.scrollLeft = 1e6; });
  };
  long.forEach(l => { l.scrollLeft = 1e6; });
  [...yard.children].forEach(lowerName);
  fit("--count", ".count", ".plate b, .plate .tag, .plate .btn, .car, .loco, .signal", COUNT, Math.max(11, s * .4));
  fit("--num", ".track:not(.departing) .need span", ".plate b, .plate .tag, .count, .plate .btn, .car, .loco, .signal", NUMBER, s * .3);
}
const NUMBER = .042, COUNT = .024;                       // of the screen's shorter side
let allTrains = false;                                  // a player's phone in a Big Screen game is showing the trains
const showTrains = on => { allTrains = on; renderTable(); };
// A player's phone: their dominoes, the number their own train needs, and which train to play on.
function renderPocket() {
  const mine = G.turn === G.you && G.status === "playing", moves = mine && selected != null ? spots(selected) : [];
  const now = G.players[G.turn], away = G.status === "playing" && !now.bot && !now.online && !now.auto && G.turn !== G.you;
  const list = $(".choices"), seen = list && list.dataset.tile === String(selected) ? list.scrollTop : 0;
  // Room for a button per place anyone could play now, whatever is picked, so that picking never moves the hand.
  const open = G.trains.flatMap((t, i) => i === G.you || (i === G.players.length ? G.mexicanOpen : t.open) ? endsInOrder(i) : []).length;
  const twin = m => moves.filter(x => x[1] === m[1] && endOf(x) === endOf(m));
  const branch = m => {                                  // the same train needs this number in two places
    const all = endsInOrder(m[1]).filter(k => twin(m).some(x => x[2] === k)), at = all.indexOf(m[2]);
    return all.length < 2 ? "" : all.length === 2 ? [", upper track", ", lower track"][at] : `, track ${at + 1} from the top`;
  };
  const endOf = m => m[2] < 0 ? G.engine : G.trains[m[1]].nodes[m[2]].out;
  show(h("main", { class: "table pocket" + (moves.length ? " picking" : "") },
    h("header", { class: "head" },
      h("span", { class: "fact" }, h("span", {}, "Stop "), h("b", {}, `${G.round + 1}/${G.rounds}`)),
      h("span", { class: "fact" }, h("span", {}, "Engine "), h("b", {}, G.engine)),
      h("span", { class: "fact" }, h("span", {}, "Boneyard "), h("b", {}, G.boneyard)),
      h("span", { class: "grow" }),
      !bigScreen && fullButton(),
      h("button", { class: "icon", id: "menu-btn", "aria-label": "Menu", html: ICONS.menu, onclick: () => showOverlay(menuSheet()) })),
    h("div", { class: "status" + (mine ? " mine" : ""), role: "status" }, h("span", {}, statusText()), h("span", { class: "clock" })),
    h("footer", { class: "platform" },
      G.status === "playing" && h("div", { class: "own", role: "img", "aria-label": `Your train needs a ${endsOf(G.you).join(" or a ")}`, style: `--c:${colorOf(G.you)}` },
        h("div", { class: "plate" }, h("b", {}, "Your train")), h("span", {}, "needs"), endsOf(G.you).map(v => h("div", { class: "need" + (G.trains[G.you].open ? " open" : "") }, h("span", {}, v)))),
      h("div", { class: "choices", "data-tile": selected, style: `--rows:${Math.ceil(open / 2)}`, onscroll: fadeChoices }, moves.length ? moves.map(m => h("button", { class: "choice", "data-train": m[1], style: `--c:${m[1] === G.players.length ? MEXICAN_COLOR : colorOf(m[1])}`, onclick: () => playMove(m) },
        trainName(m[1]), h("small", {}, `on the ${endOf(m)}${branch(m)}`)))
        : h("p", {}, G.status !== "playing" ? "" : mine ? "Tap a domino, then choose a train." : "Watch the big screen. You can drag your dominoes into order while you wait."),
        away && h("button", { class: "btn small brass", onclick: guard(() => act("autopilot", { seat: G.turn })) }, `${now.name} is away: let computer play`)),
      turnButtons(), handView(40))));
  $(".choices").scrollTop = seen;
  fadeChoices();
  const hand = $(".hand");                               // as large as will fit without scrolling
  for (let size = 92; size >= 26; size -= 2) {
    hand.style.setProperty("--h", size + "px");
    if (handFits(hand)) break;
  }
  hand.classList.toggle("full", !handFits(hand));
  restScroll();
  tickClock();
}

/* The ground and scenery belong to the strip that scrolls, so a long train takes its
   surroundings along. The ground lines up with the yard's, and its edges fade into it. */
// Where a line stops beside another train, rather than running off the screen, it ends at a bumper.
function endTracks() {
  const yard = $(".yard"), box = yard.getBoundingClientRect(), from = box.left, to = from + yard.clientWidth;
  for (const row of yard.children) {
    const at = row.getBoundingClientRect();
    row.classList.toggle("ends-left", at.left > from + 4);
    row.classList.toggle("ends-right", at.right < to - 4);
  }
}
// The raised tracks of a switch end at bumpers too, wherever they reach the end of the line.
function endSidings(row) {
  const old = [...row.querySelectorAll(".bumper.upper")], line = row.querySelector(".line").getBoundingClientRect(), at = row.getBoundingClientRect();
  const u = parseFloat(getComputedStyle(row.querySelector(".bumper")).getPropertyValue("--u"));
  for (const side of ["left", "right"]) {
    if (!row.classList.contains("ends-" + side)) continue;
    for (const track of row.querySelectorAll(".siding+.branch")) {
      const { left, right, bottom } = track.getBoundingClientRect();
      if (side === "left" ? left > line.left - u * .2 || right < line.left + u : left > line.right - u * .8) continue;
      const b = old.pop() || row.appendChild(h("i"));
      b.className = "bumper upper " + side;
      b.style.bottom = at.bottom - bottom - u * .15 + "px";
    }
  }
  old.forEach(b => b.remove());
}
/* A switch makes its row taller. The name comes down with the engine, to just above it as on any other
   train, unless a raised track has rolled in there: then it goes above that. */
function lowerName(row) {
  const plate = row.querySelector(".plate"), name = plate.querySelector("b"), state = plate.querySelector(".state"), flags = row.querySelector(".flags");
  let drop = 0;
  if (row.querySelector(".fork")) {
    const u = parseFloat(getComputedStyle(row.querySelector(".loco")).getPropertyValue("--u")), at = plate.getBoundingClientRect(), line = row.querySelector(".line").getBoundingClientRect();
    const left = at.left + name.offsetLeft - 8, right = at.left + state.offsetLeft + state.offsetWidth + 8, top = at.top + Math.min(name.offsetTop, state.offsetTop), high = at.bottom - top;
    const raised = [...row.querySelectorAll(".siding, .siding+.branch")].map(el => {
      const r = el.getBoundingClientRect(), siding = el.className === "siding";    // which only gets this high some way along
      return { l: Math.max(line.left, r.left + (siding ? u * 2.6 : 0)), r: Math.min(line.right, r.right), t: r.top, b: r.bottom };
    }).filter(r => r.l < right && r.r > left);
    const most = row.querySelector(".loco").getBoundingClientRect().top - u * .24 - at.bottom;
    for (let d = most; d > 1; d -= u * 2.75) if (!raised.some(r => top + d < r.b && top + d + high > r.t)) { drop = d; break; }
  }
  row.style.setProperty("--drop", drop + "px");
  if (flags) {                                           // a flag for each tile in the boneyard, from beside the name to past the edge
    flags.style.left = (drop ? name.offsetLeft : state.offsetLeft + state.offsetWidth + 8) + "px";
    flags.classList.toggle("more", flags.offsetLeft + flags.offsetWidth >= row.clientWidth - 1);
  }
}
document.addEventListener("scroll", e => {
  const row = e.target.classList && e.target.classList.contains("line") && e.target.querySelector(".fork") && e.target.closest(".track");
  if (row && !(glide && !glide.yard)) { endSidings(row); lowerName(row); requestAnimationFrame(() => row.classList.add("gliding")); }
}, { capture: true, passive: true });
/* Whose turn it is: dusk falls over the yard, except for the ground around that train. This finds how far its
   daylight reaches: halfway to the next row and column, or to the edge of the yard. The train before it is still fading. */
let daylight = { key: "", turn: -1, was: -1, at: 0 };
function dusk(ground) {
  const yard = $(".yard"), box = yard.getBoundingClientRect(), playing = G.status === "playing", key = `${G.code} ${G.round} ${G.turnNo}`;
  if (playing && key !== daylight.key) daylight = { key, turn: G.turn, was: daylight.turn, at: Date.now() };
  yard.classList.toggle("dusk", playing);
  const since = Date.now() - daylight.at, rows = [...yard.children].map(row => ({ row, i: +row.dataset.train, box: row.getBoundingClientRect() }));
  for (const { row, i, box: a } of rows) {
    const lit = playing && i === G.turn, fading = playing && !lit && i === daylight.was && since < 600;
    row.classList.toggle("sunset", fading);
    row.classList.toggle("sunrise", lit && since < 600);
    if (!lit && !fading) continue;
    const others = rows.filter(b => b.row !== row).map(b => b.box);     // any column: an empty space beside or below is nobody's
    const top = box.top - yard.scrollTop, half = gaps => gaps.length ? Math.min(...gaps) / 2 : null;
    const up = half(others.filter(b => b.bottom <= a.top + 1).map(b => a.top - b.bottom)), down = half(others.filter(b => b.top >= a.bottom - 1).map(b => b.top - a.bottom));
    const left = half(others.filter(b => b.right <= a.left + 1).map(b => a.left - b.right)), right = half(others.filter(b => b.left >= a.right - 1).map(b => b.left - a.right));
    const reach = { t: up ?? a.top - top, b: down ?? top + Math.max(yard.scrollHeight, yard.clientHeight) - a.bottom, l: left ?? a.left - box.left, r: right ?? box.left + yard.clientWidth - a.right };
    const set = (k, v) => row.style.setProperty("--" + k, v + "px");
    for (const k in reach) set("out-" + k, -reach[k]);
    set("fade-t", up == null ? 0 : 24); set("fade-b", down == null ? 0 : 24); set("fade-l", left == null ? 0 : 24); set("fade-r", right == null ? 0 : 24);
    set("sunx", (yard.clientWidth - ground) / 2 + box.left - a.left + reach.l); set("suny", top - a.top + reach.t);
    row.style.setProperty("--turned", since + "ms");
  }
}
const SCENERY = ["cactus", "depot", "agave", "tower"];
function landscape() {
  const yard = $(".yard"), box = yard.getBoundingClientRect(), ground = parseFloat(getComputedStyle(yard).backgroundSize.split(",").pop());      // the last layer: at dusk its shade comes first
  const rows = [...yard.children].map(row => {
    const line = row.querySelector(".line"), land = line.querySelector(".land"), at = row.getBoundingClientRect();
    const fork = row.querySelector(".fork");              // a siding needs the room, so no scenery from there on
    return { row, land, at, end: fork ? fork.getBoundingClientRect().left - at.left + line.scrollLeft : Infinity, foot: at.bottom - land.getBoundingClientRect().bottom, plate: row.querySelector(".plate").offsetHeight, long: line.scrollWidth > line.clientWidth + 1,
      left: land.getBoundingClientRect().left + line.scrollLeft, wide: land.offsetWidth };
  });
  rows.forEach(({ row, land, at, end, foot, plate, long, left, wide }, n) => {
    const set = (el, vars) => Object.entries(vars).forEach(([k, v]) => el.style.setProperty("--" + k, v + "px"));
    set(row, { plate, foot, left: box.left - at.left, right: at.right - box.left - yard.clientWidth, top: box.top - yard.scrollTop - at.top });
    set(land, { w: at.width, x: at.left - left, gx: (yard.clientWidth - ground) / 2 + box.left - left, gy: box.top - yard.scrollTop - at.top });
    row.classList.toggle("long", long);
    row.querySelectorAll(".bumper:not(.upper)").forEach(b => {          // its patch of ground lines up with the yard's too
      const wide = parseFloat(getComputedStyle(b, "::before").width) || 0, x = b.classList.contains("left") ? at.left : at.right - wide;
      set(b, { high: at.height, gx: (yard.clientWidth - ground) / 2 + box.left - x, gy: box.top - yard.scrollTop - at.top });
    });
    endSidings(row);
    lowerName(row);
    if (!n) dusk(ground);
    land.replaceChildren(...Array.from({ length: Math.ceil(wide / at.width) }, (_, k) => (k + 1) * at.width < end && h("i", { class: SCENERY[(n + k) % 4], style: `--k:${k}` })).filter(Boolean));
  });
}

function renderTable() {
  if (!G || G.status === "lobby") return;
  const peek = G.big && !bigScreen && allTrains;         // only for looking, so nothing here plays a tile
  if (G.big && !bigScreen && !peek) return renderPocket();
  const board = $(".yard"), top = board ? board.scrollTop : 0;
  const from = glideFrom();
  document.querySelectorAll(".track").forEach(t => {
    const l = t.querySelector(".line"), to = glide && glide.lines.find(q => q.line === l);
    yardScroll[t.dataset.train] = { n: +l.dataset.n, x: l.scrollLeft, end: to ? to.end : bigScreen || l.scrollLeft + l.clientWidth >= l.scrollWidth - 2 };
  });

  const mine = G.turn === G.you && G.status === "playing", n = G.players.length;
  // Your train, the Mexican Train, then everyone else in playing order.
  const rows = bigScreen ? [n, ...G.players.keys()] : [G.you, n, ...Array.from({ length: n - 1 }, (_, k) => (G.you + 1 + k) % n)];
  const width = innerWidth, count = order.length;
  const size = roomy.matches && innerHeight < 760 && count <= 24 ? 44 : width >= 560 ? (count > 24 ? 40 : count > 16 ? 48 : 56) : count > 24 ? 29 : count > 16 ? 33 : 38;
  show(h("main", { class: "table" + (bigScreen ? " screen" : peek ? " peek" : "") },
    h("header", { class: "head" },
      h("span", { class: "fact" }, h("span", {}, "Stop "), h("b", {}, `${G.round + 1}/${G.rounds}`)),
      h("span", { class: "fact" }, h("span", {}, "Engine "), h("b", {}, G.engine)),
      h("span", { class: "fact" }, h("span", {}, "Boneyard "), h("b", {}, G.boneyard)),
      bigScreen ? h("div", { class: "status", role: "status" }, h("span", {}, statusText()), h("span", { class: "clock" })) : h("span", { class: "grow" }),
      bigScreen && h("span", { class: "fact" }, h("span", {}, "Game "), h("b", {}, G.code)),
      bigScreen && document.fullscreenEnabled && h("button", { class: "icon", "aria-label": "Full screen", html: ICONS.full, onclick: toggleFull }),
      h("button", { class: "icon", id: "scores-btn", "aria-label": "Scores", html: ICONS.scores, onclick: () => showOverlay(G.status === "playing" ? scoresSheet() : roundSheet()) }),
      !bigScreen && fullButton(),
      h("button", { class: "icon", id: "menu-btn", "aria-label": "Menu", html: ICONS.menu, onclick: () => showOverlay(menuSheet()) })),
    !bigScreen && h("div", { class: "status" + (mine ? " mine" : ""), role: "status" }, h("span", {}, statusText()), h("span", { class: "clock" })),
    h("div", { class: "yard" }, rows.map(trackRow)),
    !bigScreen && h("footer", { class: "platform" },
      h("div", { class: "tools" },
        h("button", { id: "news", class: "news", title: "Show recent moves", onclick: () => showOverlay(logSheet()) }, G.log[G.log.length - 1] || ""),
        peek ? h("button", { id: "dominoes", class: "btn" + (mine ? "" : " brass"), onclick: () => showTrains(false) }, "My dominoes") : turnButtons()),
      !peek && handView(size))));

  const shelf = $(".platform"), tiles = $(".hand");
  if (tiles) {                                           // small phones: shrink the hand to fit, beside or under the trains
    const over = q => getComputedStyle(q).overflowY === "auto" && q.scrollHeight > q.clientHeight + 1;
    for (let u = size - 2; u >= 26 && (over(shelf) || !handFits(tiles)); u -= 2) tiles.style.setProperty("--h", u + "px");
    tiles.classList.toggle("full", !handFits(tiles));
    tiles.classList.toggle("scrolls", over(shelf));      // only then does a swipe up or down scroll rather than drag
    restScroll();
  }
  $(".yard").scrollTop = top;
  if (bigScreen) { fitScreen(); fitNumbers(); $(".yard").classList.remove("measuring"); } else { fitTable(); endTracks(); }
  landscape();
  glide = null;
  $(".yard").classList.add("measuring");                 // a car that is still rolling in makes its train look longer
  const lines = [...document.querySelectorAll(".track")].map(t => {
    const l = t.querySelector(".line"), old = yardScroll[t.dataset.train], len = G.trains[t.dataset.train].nodes.length;
    l.dataset.n = len;
    const stay = old && old.n === len && (departing(+t.dataset.train) || !bigScreen && !old.end);
    l.scrollLeft = stay ? old.x : l.scrollWidth;
    return { line: l, train: t.dataset.train, to: l.scrollLeft, end: !stay };
  });
  $(".yard").classList.remove("measuring");
  document.querySelectorAll(".vent").forEach(v => {     // an engine out of sight lets its steam drift in from the edge
    const line = v.closest(".line"), u = parseFloat(getComputedStyle(v).getPropertyValue("--u"));
    v.style.marginLeft = Math.max(0, line.getBoundingClientRect().left + u * 1.2 - v.getBoundingClientRect().left) + "px";
  });
  rollIn();
  startGlide(from, lines);
  driveOff();
  tickClock();
}
const mmss = s => { s = Math.max(0, Math.ceil(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
// Bring a train into view if any of its row is cut off by the edge of the yard.
let followed = { turn: "", play: "", at: 0 };
const WATCH = 800;                                       // time to see a tile land before moving on
function follow(prev) {
  if (G.status !== "playing") return;
  const turn = `${G.code} ${G.round} ${G.turnNo}`, play = G.code + G.round + JSON.stringify(G.lastPlay);
  const newTurn = turn !== followed.turn, played = prev && G.lastPlay && play !== followed.play;
  if (newTurn || played) followed = { turn, play, at: Date.now(), watch: played ? G.lastPlay[0] : null, next: newTurn };
  keepFollowing();
}
// Updates rebuild the table, which would stop a glide halfway, so this runs again after each one.
function keepFollowing() {
  if (!G || G.status !== "playing" || allTrains || pressing() || Date.now() - press.flung < 4000) return;     // someone looking around should not be moved
  clearTimeout(followed.timer);
  const since = Date.now() - followed.at, wait = followed.watch == null ? 0 : WATCH;
  if (since < wait) {
    showTrack(followed.watch);
    followed.timer = setTimeout(keepFollowing, wait - since);
  } else if (followed.next && since < wait + 900 && !(G.turn === G.you && showSlots())) showTrack(G.turn);
}
function showTrack(i) {
  const yard = $(".yard"), track = $(`.track[data-train="${i}"]`);
  if (!yard || !track) return;
  const y = yard.getBoundingClientRect(), t = track.getBoundingClientRect(), pad = 8;
  const above = t.top - y.top - pad, below = t.bottom - y.bottom + pad;
  // A row taller than the yard (a train with many branches) lines up at its top.
  const by = above < 0 ? above : below > 0 ? Math.min(below, above) : 0;
  if (Math.abs(by) > 1) yard.scrollBy({ top: by, behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
}

/* A longer train may need to move along, or every train to shrink a little. While the new car rolls in,
   they glide from where and how large they were just before the table was rebuilt. */
let glide = null, shownYard = "";                        // what the table on the page was drawn for
const yardKey = () => [G.code, G.round, bigScreen, allTrains, innerWidth, innerHeight].join();
// The pieces of each row that move or change size with the trains, and where they are on the page now.
function pieces(yard) {
  return Object.fromEntries([...yard.children].map(row => {
    const all = { line: row.querySelector(".line"), signal: row.querySelector(".line").firstElementChild, loco: row.querySelector(".loco") };
    row.querySelectorAll(".plate b, .state, .count, .flags, .bumper").forEach((el, n) => { all[el.matches(".flags") ? "flags" : el.className + el.tagName + (el.matches(".upper") ? n : "")] = el; });
    return [row.dataset.train, Object.fromEntries(Object.entries(all).map(([k, el]) => [k, { el, box: el.getBoundingClientRect() }]))];
  }));
}
function glideFrom() {
  const yard = $(".yard");
  return yard && { key: shownYard, rows: pieces(yard), x: Object.fromEntries([...yard.children].map(t => [t.dataset.train, t.querySelector(".line").scrollLeft])) };
}
function startGlide(from, lines) {
  const yard = $(".yard"), same = from && from.key === yardKey();
  shownYard = yardKey();
  if (!same || stillness.matches) return;
  const rows = pieces(yard), size = r => Object.values(r)[0].loco.box.width;
  const moved = Object.entries(rows).some(([k, r]) => from.rows[k] && Math.abs(from.rows[k].line.box.bottom - r.line.box.bottom) > 2);      // a new switch makes room for itself
  if (bigScreen && Math.abs(size(from.rows) - size(rows)) > .2 || roomy.matches && !bigScreen && (moved || Math.abs(size(from.rows) - size(rows)) > .2)) return resizeTrains(from.rows, rows);
  lines.forEach(q => { q.from = q.end ? from.x[q.train] ?? q.to : q.to; });
  if (lines.every(q => Math.abs(q.from - q.to) < 2)) return;
  glide = { yard, lines, at: performance.now() };
  glideFrame(glide);
}
function glideFrame(g) {
  if (g !== glide || !g.yard.isConnected) return;        // the table was rebuilt, and a new glide goes on from here
  const t = Math.min(1, (performance.now() - g.at) / ROLL_IN), part = t * t * (3 - 2 * t);
  for (const { line, from, to } of g.lines) if (from !== to) line.scrollLeft = from + (to - from) * part;
  if (t < 1) requestAnimationFrame(() => glideFrame(g)); else glide = null;
}
// Everything is already in its new place and size, and only looks as it was, so this is smooth on a TV too.
function resizeTrains(was, now) {
  const timing = { duration: ROLL_IN, easing: "cubic-bezier(.35,0,.25,1)" };
  const move = (el, origin, x, y, scale) => { el.style.transformOrigin = origin; return el.animate([{ translate: `${x}px ${y}px`, scale: String(scale) }, { translate: "0px 0px", scale: "1" }], timing); };
  let last = null;
  for (const [train, row] of Object.entries(now)) {
    const old = was[train];
    if (!old) continue;
    const dx = old.line.box.left - row.line.box.left, dy = old.line.box.bottom - row.line.box.bottom, zoom = old.loco.box.width / row.loco.box.width;
    last = move(row.line.el.parentElement, "0 0", dx, dy, 1);
    // Anything that moves is drawn as one layer, so a long train's own patches of ground would cover its rails
    // and barriers. They stay hidden until it stops: the yard's ground behind them looks the same.
    const bare = (el, pseudoElement) => el.animate({ opacity: [0, 0] }, { ...timing, pseudoElement });
    bare(row.line.el.querySelector(".land"), "::after");
    row.line.el.parentElement.querySelectorAll(".bumper").forEach(b => bare(b, "::before"));
    move(row.loco.el.closest(".run"), "0 100%", old.loco.box.left - row.loco.box.left - dx, 0, zoom);
    for (const [k, { el, box }] of Object.entries(row)) {
      if (k === "line" || k === "loco" || !old[k] || !box.width || !old[k].box.width) continue;
      const o = old[k].box, grow = o.height / box.height;
      const moving = move(el, "0 0", o.left - box.left - dx, o.top - box.top - dy, grow);
      // The string of flags ends where its row does, so its length changes separately from its size.
      // And the train's strip of ground, which is moving too, would otherwise be drawn over it.
      if (k === "flags") moving.effect.setKeyframes(Array.from({ length: 13 }, (_, n) => {
        const p = n / 12, left = 1 - p, scale = 1 + (grow - 1) * left;
        return { translate: `${(o.left - box.left - dx) * left}px ${(o.top - box.top - dy) * left}px`, scale: String(scale), zIndex: 1, width: (box.width + (o.width - box.width) * left) / scale + "px" };
      }));
    }
  }
  if (!last) return;
  const mine = glide = { lines: [] };
  last.onfinish = () => { if (glide === mine) { glide = null; landscape(); driveOff(); } };      // which both measure the trains
}
// Someone scrolling a train takes over.
for (const type of ["pointerdown", "wheel"]) addEventListener(type, e => { if (glide) glide.lines = glide.lines.filter(q => !q.line.contains(e.target)); }, { capture: true, passive: true });

// A new tile takes three quarters of a second to roll in. If the table is rebuilt meanwhile, carry on from the same spot.
const ROLL_IN = 750;
let landing = { key: "", at: 0 };
function rollIn() {
  const key = `${G.code} ${G.round} ${G.lastPlay}`, car = $(".car.new");
  if (key !== landing.key) landing = { key, at: Date.now() };
  if (!car) return;
  const since = Date.now() - landing.at;
  // On the parent, so the number badge that follows the tile keeps time with it.
  if (since < ROLL_IN) car.parentElement.style.setProperty("--since", since + "ms"); else car.classList.replace("new", "newest");
}

/* ---------- the winner's train leaves the station ---------- */
let departure = { key: "", at: 0, coupled: 0 };
const stillness = matchMedia("(prefers-reduced-motion:reduce)");
const roundKey = () => `${G.code} ${G.round}`;
const departing = i => G.status !== "playing" && G.roundWinner === i && departure.key === roundKey() && !stillness.matches;
const SETTLE = 900, PULL_TIME = 3600;                    // let the last tile land; the time to leave the screen

// The longest run of coupled cars behind the engine, as node numbers.
function longestCut(nodes) {
  const best = nodes.map((_, k) => [k]);
  let all = [];
  for (let k = nodes.length - 1; k >= 0; k--) {          // children always come after their parent
    const up = nodes[k].parent;
    if (up < 0) all = best[k];
    else if (best[k].length + 1 > best[up].length) best[up] = [up, ...best[k]];
  }
  return all;
}
// Points along a siding, from the start of the fork up to the level `climb` pixels higher.
function climbPoints(siding, climb) {
  const width = siding.getBoundingClientRect().width;
  // The same two arcs as switch() in artwork/kit.py: leave the main line, climb, level off.
  const u = parseFloat(getComputedStyle(siding).getPropertyValue("--s")), end = width / u - .6, top = 78 * Math.PI / 180;
  const bend = Array.from({ length: 11 }, (_, n) => [2.2 * Math.sin(top * n / 10) * u, 1.1 * (1 - Math.cos(top * n / 10)) * u]);
  return [...bend.map(([x, y]) => [.45 * u + x, y]), ...bend.reverse().map(([x, y]) => [end * u - x, climb - y])];
}
// The gaps in that string of cars are at the switches: true where a car stands clear of the one ahead.
const gapsIn = (nodes, cut) => cut.map(k => splits(G.roundWinner) && nodes[k].parent >= 0 && dbl(nodes[nodes[k].parent].tile));
// When each part of the departure happens, in ms. Phones without the trains use this too, to wait for the end.
function timetable(nodes) {
  const gaps = gapsIn(nodes, longestCut(nodes)).filter(Boolean).length, joint = Math.min(950, 4200 / Math.max(1, gaps));
  const pull = SETTLE + gaps * joint + (gaps ? 450 : 200);
  return { gaps, joint, pull, end: pull + PULL_TIME };
}
/* First the furthest cars roll up and couple to the next ones ahead, that longer string rolls up in
   turn, and so on to the engine. Then the whole train pulls away along the rails and off the screen. */
function driveOff() {
  const i = G.roundWinner;
  if (i == null || !departing(i)) return;
  const nodes = G.trains[i].nodes, cut = longestCut(nodes), gaps = gapsIn(nodes, cut);
  const line = $(`.track[data-train="${i}"] .line`), run = line.querySelector(".run");
  line.classList.add("measuring");                       // where cars belong, not where they are mid roll
  const left = run.getBoundingClientRect().left;
  const cars = cut.map(k => run.querySelector(`[data-k="${k}"]`));
  // The route from the far left to the last car, as [x, height] points.
  const route = [[-1e5, 0]];
  let height = 0;
  for (const car of cars) {
    const fork = car.parentElement.parentElement;
    if (!fork.classList.contains("fork") || car.previousElementSibling && car.previousElementSibling.classList.contains("car") || car.parentElement !== fork.querySelector(":scope > .branch")) continue;
    const [up, down] = fork.querySelectorAll(":scope > .branch"), siding = fork.querySelector(":scope > .siding");
    const climb = down.getBoundingClientRect().bottom - up.getBoundingClientRect().bottom, x = fork.getBoundingClientRect().left - left;
    route.push(...climbPoints(siding, climb).map(([px, py]) => [x + px, height + py]));
    height += climb;
  }
  route.push([1e5, height]);
  const dist = [0];
  for (let n = 1; n < route.length; n++) dist.push(dist[n - 1] + Math.hypot(route[n][0] - route[n - 1][0], route[n][1] - route[n - 1][1]));
  const along = (from, to, v) => {                       // both lists rise, so interpolate between neighbours
    let n = 1;
    while (n < route.length - 1 && from(n) < v) n++;
    const f = (v - from(n - 1)) / (from(n) - from(n - 1) || 1);
    return to(n - 1) + (to(n) - to(n - 1)) * f;
  };
  const X = n => route[n][0], Y = n => route[n][1], D = n => dist[n];
  const moving = [run.firstElementChild, ...cars].map(el => {
    const r = el.getBoundingClientRect(), x = r.left - left + r.width / 2, d = along(X, D, x);
    return { el, x, w: r.width, d, y: along(D, Y, d) };
  });
  line.classList.remove("measuring");
  // One joint per gap, furthest first: everything from `car` back rolls `by` pixels to close it.
  const joints = gaps.flatMap((gap, n) => gap ? [{ car: n + 1, by: moving[n + 1].d - moving[n].d - (moving[n].w + moving[n + 1].w) / 2 }] : []).reverse();
  const last = moving[moving.length - 1];
  const total = last.d + last.w - joints.reduce((sum, q) => sum + q.by, 0) - along(X, D, -run.offsetLeft - 20);
  departure.plan = { line, moving, joints, total, along, X, Y, D, times: timetable(nodes) };
  if (!departure.frame) departureFrame(); else placeTrain();
}
function departureFrame() {
  departure.frame = 0;
  if (!G || !departure.plan || !departure.plan.line.isConnected || !departing(G.roundWinner)) return;
  placeTrain();
  if (Date.now() - departure.at < departure.plan.times.end) departure.frame = requestAnimationFrame(departureFrame);
}
function placeTrain() {
  const { line, moving, joints, total, along, X, Y, D, times } = departure.plan, since = Date.now() - departure.at;
  const part = (from, length) => Math.max(0, Math.min(1, (since - from) / length));
  const pulled = part(times.pull, PULL_TIME) ** 2 * total;          // gathers speed
  const closed = joints.map((q, n) => { const t = part(SETTLE + n * times.joint, times.joint * .9); return t * t * (3 - 2 * t); });
  if (since < SETTLE) return;
  moving.forEach((c, n) => {
    const at = c.d - pulled - joints.reduce((sum, q, k) => sum + (n >= q.car ? q.by * closed[k] : 0), 0);
    c.el.style.transform = `translate(${(along(D, X, at) - c.x).toFixed(1)}px,${(c.y - along(D, Y, at)).toFixed(1)}px)`;
  });
  // Keep the action in view: each joint as it closes, then the engine.
  const now = joints.findIndex((q, n) => closed[n] < 1), focus = now < 0 ? 0 : Math.max(0, moving[joints[now].car - 1].x - line.clientWidth * .4);
  line.scrollLeft += Math.trunc((Math.min(focus, line.scrollWidth - line.clientWidth) - line.scrollLeft) * (since > times.pull ? 1 : .14));
  const coupled = closed.filter(t => t === 1).length;
  if (coupled > departure.coupled) clunk();
  if (since >= times.pull && !departure.blown && since < times.end) { departure.blown = true; horn(G.roundWinner); chugAway(PULL_TIME / 1000, (since - times.pull) / (PULL_TIME + FAR * 1000)); }
  departure.coupled = coupled;
}
function tickClock() {
  const c = $(".clock");
  if (!c || !clockEnd) return;
  if (G.rules.clock === "game" && !G.overtime && clockEnd <= Date.now()) {
    G.overtime = true; clockEnd += 10000;
    if ($(`[data-bank="${G.turn}"]`)) $(`[data-bank="${G.turn}"]`).textContent = "⏱ 0:00";
  }      // as the server does
  const left = Math.max(0, (clockEnd - Date.now()) / 1000);
  c.textContent = (G.overtime ? "overtime " : "") + mmss(left);
  const bank = !G.overtime && $(`[data-bank="${G.turn}"]`);
  if (bank) bank.textContent = "⏱ " + mmss(left);
  c.classList.toggle("low", left <= 10);
}
setInterval(tickClock, 500);

// Line up the longest train your hand can make, then the leftovers from heavy to light.
function arrange() {
  const nodes = G.trains[G.you].nodes;
  const start = nodes.length ? nodes[nodes.length - 1].out : G.engine;
  let best = [], budget = 60000;
  const walk = (v, rest, chain) => {
    if (chain.length > best.length) best = chain.slice();
    for (const t of rest) {
      if (!has(t, v) || budget-- < 0) continue;
      chain.push({ t, flip: hi(t) === v && !dbl(t), run: true });
      walk(lo(t) === v ? hi(t) : lo(t), rest.filter(x => x !== t), chain);
      chain.pop();
    }
  };
  walk(start, G.hand, []);
  const used = new Set(best.map(o => o.t));
  order = [...best, ...G.hand.filter(t => !used.has(t)).sort((a, b) => lo(b) + hi(b) - lo(a) - hi(a)).map(t => ({ t }))];
  saveOrder();
  renderTable();
}

/* Tap to select, double-tap to flip, drag onto a train to play, drag within the hand to reorder. */
// Move a tile to another place in the hand, with the ones between sliding along to make room.
function shiftTile(t, to) {
  const hand = $(".hand"), from = order.findIndex(o => o.t === t);
  if (from < 0 || to < 0 || to === from) return;
  order.splice(to, 0, ...order.splice(from, 1));
  const tiles = hand ? [...hand.children] : [], me = tiles[from];
  if (!me || !tiles[to]) return;
  const slide = to > from ? tiles.slice(from + 1, to + 1) : tiles.slice(to, from), was = slide.map(b => b.getBoundingClientRect());
  if (to > from) me.before(...slide); else me.after(...slide);           // the tile under the finger itself is never taken out of the page
  if (stillness.matches) return;
  slide.forEach((b, n) => {
    b.getAnimations().forEach(a => { if (a.id === "slide") a.cancel(); });
    const now = b.getBoundingClientRect();
    b.animate([{ translate: `${was[n].left - now.left}px ${was[n].top - now.top}px` }, { translate: "0 0" }], { duration: 170, easing: "ease-out", id: "slide" });
  });
}
// The place in the hand nearest to a point, or -1 away from the hand. Tiles are all one size, so places stay put as tiles move.
function placeAt(x, y) {
  const hand = $(".hand");
  if (!hand || !hand.children.length) return -1;
  const box = hand.getBoundingClientRect(), edge = 24;
  if (x < box.left - edge || x > box.right + edge || y < box.top - 4 || y > box.bottom + edge) return -1;
  const o = hand.offsetParent === hand.children[0].offsetParent ? { x: hand.offsetLeft, y: hand.offsetTop } : { x: 0, y: 0 };
  const px = x - box.left - hand.clientLeft + hand.scrollLeft + o.x, py = y - box.top - hand.clientTop + hand.scrollTop + o.y;
  let best = -1, near = Infinity;
  [...hand.children].forEach((b, n) => {
    const dx = b.offsetLeft + b.offsetWidth / 2 - px, dy = b.offsetTop + b.offsetHeight / 2 - py, d = dx * dx + dy * dy;
    if (d < near) { near = d; best = n; }
  });
  return best;
}
let lifted = null;                                       // the tile being dragged
function startDrag(e, item) {
  if (e.button) return;
  const btn = e.currentTarget, wide = btn.offsetWidth, face = btn.firstChild, x0 = e.clientX, y0 = e.clientY, id = e.pointerId;
  const home = order.findIndex(o => o.t === item.t);     // back to here when dragged off the hand
  let ghost = null, over = null;
  const at = ev => document.elementFromPoint(ev.clientX, ev.clientY);
  const move = ev => {
    if (ev.pointerId !== id) return;
    if (!ghost && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 9) return;
    if (!ghost) {
      ghost = h("div", { class: "ghost", style: `--h:${wide}px` }, face.cloneNode(true));
      document.body.append(ghost);
      lifted = item.t;
      const here = document.getElementById("tile-" + item.t);
      if (here) here.classList.add("lift");
    }
    ghost.style.left = ev.clientX + "px"; ghost.style.top = ev.clientY + "px";
    if (over) over.classList.remove("over");
    const el = at(ev);
    over = el && el.closest(".track");
    const place = over ? -1 : placeAt(ev.clientX, ev.clientY);
    shiftTile(item.t, place < 0 ? Math.min(home, order.length - 1) : place);
    if (over && spots(item.t).some(m => m[1] === +over.dataset.train)) over.classList.add("over");
  };
  const end = ev => {
    if (ev.pointerId !== id) return;
    removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", end);
    if (!ghost) { if (ev.type === "pointerup") tapTile(ev, item.t); return; }
    ghost.remove();
    lifted = null;
    if (ev.type === "pointerup" && G) {
      const el = at(ev), track = el && el.closest(".track");
      if (track) {
        const moves = spots(item.t).filter(m => m[1] === +track.dataset.train);
        if (moves.length === 1) return playMove(moves[0]).then(renderTable);
        if (moves.length) selected = item.t;                   // two branches: ask which
        else toast(G.turn === G.you ? "That tile can't go there" : "It's not your turn yet");
      } else if (order.findIndex(o => o.t === item.t) !== home) order.forEach(o => { o.run = false; });
    } else shiftTile(item.t, Math.min(home, order.length - 1));                      // interrupted
    if (G) saveOrder();
    renderTable();
  };
  addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", end);
}

/* ---------- letting go of a domino ---------- */
// With a domino selected, a tap on anything but a domino or a place to play it puts it back down.
const keepsPick = el => el.closest("[data-tile],.choice,.need button,.track.can,#overlay");
function letGo() {
  if (aboutTile) hideToast();
  selected = null;
  renderTable();
}
let tapFrom = null;
addEventListener("pointerdown", e => { tapFrom = e.isPrimary && !e.button ? { x: e.clientX, y: e.clientY, el: e.target } : null; }, true);
// Bare ground is watched by the pointer, as iPhones send no click for it. Buttons do their own job first.
addEventListener("pointerup", e => {
  const from = tapFrom;
  tapFrom = null;
  if (!from || selected == null || !G || overlay || Math.hypot(e.clientX - from.x, e.clientY - from.y) > 9 || tapsAgain(e)) return;
  if (!keepsPick(from.el) && !from.el.closest("button,a,input,select,label,summary")) letGo();
});
let pickBefore = null;                                   // drawing may select the new domino, which must stay up
addEventListener("click", () => { pickBefore = selected; }, true);
addEventListener("click", e => { if (selected != null && selected === pickBefore && G && e.target.closest("button") && !keepsPick(e.target)) letGo(); });

/* ---------- sheets ---------- */
const closeBtn = label => h("button", { id: "close", type: "button", class: "btn plain", onclick: () => showOverlay(null) }, label || "Close");
const scoresSheet = () => sheet(h("h2", { class: "timetable" }, "Timetable"), h("p", { class: "muted" }, "Points so far. Lowest total wins."), scoreTable(G.players, i => i === G.you), h("div", { class: "foot" }, closeBtn()));
const logSheet = () => sheet(h("h2", {}, "Recent moves"), h("ol", { class: "log", reversed: true }, G.log.slice().reverse().map(t => h("li", {}, t))), h("div", { class: "foot" }, closeBtn()));
function menuSheet() {
  const toggle = (id, label, on, set) => h("div", { class: "rule" }, h("label", { for: id }, label), h("input", { id, type: "checkbox", class: "switch", checked: on, onchange: e => set(e.target.checked) }));
  return sheet(h("h2", {}, solo ? "Your game" : "Game " + G.code),
    toggle("opt-num", "Show numbers instead of dots", numbers, v => { numbers = v; saved.set("numbers", v ? "1" : "0"); renderTable(); }),
    toggle("opt-snd", "Sounds", !muted, v => { muted = !v; saved.set("muted", v ? "0" : "1"); if (v) horn(G.you); else hushTrain(); }),
    canBuzz && !bigScreen && toggle("opt-buzz", "Vibrate on your turn", buzzes, v => { buzzes = v; saved.set("buzz", v ? "1" : "0"); if (v) buzz(); }),
    h("details", { class: "rules" }, h("summary", {}, "House rules in this game"), rulesForm(G.rules, false)),
    h("div", { class: "foot many" },
      helpButton("btn plain"),
      h("button", { class: "btn plain", onclick: () => go("#/") }, "Back to station"),
      G.status !== "finished" && !bigScreen && !solo && h("button", { class: "btn plain", onclick: () => ask("Leave the game?", "The computer will play for you until you come back.", "Leave game", async () => {
        await leaveGame();
      }, "Keep playing") }, "Leave game"),
      G.canEnd && h("button", { id: "end-game", class: "btn", onclick: () => askEnd(G.code, false, () => { toast("Game ended"); goHome(); }) }, "End game"),
      closeBtn("Keep playing")));
}
function roundSheet() {
  const done = G.status === "finished", me_ = G.players[G.you];
  const winners = G.winners.map(i => i === G.you ? "You" : G.players[i].name);
  const waiting = G.big ? unready() : G.players.filter(p => !p.bot && !p.auto && p.online && !p.ready).map(p => p.name);
  const gone = done || !G.big ? [] : G.players.flatMap((p, i) => p.bot || p.auto || p.online || p.ready ? [] : [i]);      // someone has to be able to move on
  const next = G.rules.firstDouble === -2 ? "a random double" : "double " + (G.engine + G.rules.maxPip) % (G.rules.maxPip + 1);
  const s = sheet(
    h("h2", {}, done ? `${winners.join(" and ")} ${winners.length > 1 || winners[0] === "You" ? "win" : "wins"} the game!` : statusText()),
    h("p", { class: "muted" }, done ? `The end of the line, after ${plural(G.rounds, "stop")}. Lowest total wins.` : `Stop ${G.round + 1} of ${G.rounds}. Next engine: ${next}.`),
    h("div", { class: "scroll" }, h("table", { class: "results" }, h("tr", {}, ["Player", "This round", "Total", "Left in hand"].map(t => h("th", { scope: "col" }, t))),
      G.players.map((p, i) => [p, i]).sort((a, b) => a[0].total - b[0].total).map(([p, i]) => h("tr", { class: i === G.you ? "you" : null },
        h("td", {}, p.name), h("td", {}, p.scores[p.scores.length - 1]), h("td", {}, h("b", {}, p.total)),
        h("td", { class: p.hand.length ? null : "none" }, h("div", { class: "left" }, p.hand.map(t => art(tileArt(lo(t), hi(t), true, numbers))))))))),
    G.rounds > 1 && G.round > 0 && h("details", {}, h("summary", {}, "All rounds"), scoreTable(G.players, i => i === G.you)),
    gone.length > 0 && h("div", { class: "gone" }, gone.map(i => h("button", { class: "btn small brass", onclick: guard(() => act("autopilot", { seat: i })) }, `${G.players[i].name} is away: let computer play`))),
    h("div", { class: "foot" }, closeBtn(G.big && !bigScreen ? "Close" : "See the table"),
      done && h("button", { id: "station", class: "btn plain", onclick: () => go("#/") }, "Back to station"),
      done && (!bigScreen || G.isHost) && h("button", { class: "btn", onclick: guard(async () => go((bigScreen ? "#/s/" : "#/g/") + (await act("rematch")).code)) }, G.nextCode ? "Join the rematch" : "Play again"),
      !done && bigScreen && h("span", { class: "muted", style: "margin:auto auto auto 0" }, waiting.length ? `Waiting for ${listed(waiting)} to be ready` : ""),
      !done && bigScreen && G.isHost && G.players.every(p => p.bot || p.auto) && h("button", { class: "btn", onclick: guard(() => act("ready")) }, "Next stop"),
      !done && !bigScreen && h("button", { id: "ready", class: "btn", disabled: me_.ready, onclick: guard(() => act("ready")) }, me_.ready ? `Waiting for ${listed(waiting) || "the others"}` : G.big ? "I'm ready" : "Next stop")));
  s.firstChild.classList.add("round-sheet");
  resultsSeen = resultsKey();
  return s;
}

/* ---------- start ---------- */
// Fetch the artwork early so nothing pops in.
const early = ["carflat10", "cartall10", "tile", "pips", "track", "ground", "planks", "stop", "clear", "puff", "loco10", "endleft", "endright"].map(n => { const i = new Image(); i.src = `fx-${n}.webp`; return i; });
const paintShop = c => { for (const n of ["carflat" + c, "cartall" + c]) if (!early.some(i => i.src.endsWith(`fx-${n}.webp`))) { const i = new Image(); i.src = `fx-${n}.webp`; early.push(i); } };
addEventListener("hashchange", () => route());
addEventListener("resize", () => { if (G && G.status !== "lobby") renderTable(); });
// Keep a copy of the page on this device. Browsers only allow it over https or on the PC itself.
if (navigator.serviceWorker && isSecureContext) navigator.serviceWorker.register("sw.js").catch(() => { });
let soloByChoice = false;
function playSolo(chosen) {
  solo = true;
  soloByChoice = Boolean(chosen);
  if (chosen) history.replaceState(null, "", "#/");      // a game on the server can't be reached from here
  Solo.load();
  me = Solo.user();
  route();
}
const isServer = r => r.app === "mexican-train";
(async () => {
  if (saved.get("static") === "1") {                     // published without a server: start at once, even offline
    api("info").then(r => { if (isServer(r)) { saved.set("static", null); location.reload(); } }).catch(() => { });
    return playSolo();
  }
  try {
    info = await api("info").catch(e => { if (e.status === 404) return {}; throw e; });
    if (!isServer(info)) { saved.set("static", "1"); return playSolo(); }
    if (token) me = (await api("me")).user;
  } catch (e) {
    if (e.status === 401) { token = null; saved.set("token", null); } else {
      show(h("main", { class: "page" }, poster(), h("section", { class: "card", style: "max-width:460px;margin:auto" }, h("h2", {}, "Can't reach the game server"),
        h("p", {}, "Check that the computer it runs on is switched on, and that you're on the same network. Meanwhile, you can play against the computer on this device."),
        h("div", { class: "row" }, h("button", { class: "btn", onclick: () => location.reload() }, "Try again"), h("button", { class: "btn brass", onclick: () => playSolo(true) }, "Play here")))));
      return;
    }
  }
  route();
})();
