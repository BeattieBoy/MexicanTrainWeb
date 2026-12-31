"use strict";
// The dominoes, locomotives and signals, put together from the rendered artwork (fx-*.webp).
const PIP_COLORS = ["", "#2f8fd0", "#2c8a55", "#cf3a2e", "#8a5a2c", "#21418f", "#c78f00", "#bd3f7c",
  "#128585", "#6b40a0", "#d9681a", "#4d7a1e", "#5d6670", "#981f4a", "#0d5c75", "#231f1e"];
const TRAIN_COLORS = ["#c8372d", "#2d6fb3", "#d98a1f", "#7a4aa3", "#1f8f86", "#b8477f", "#6d7f2a", "#8a5a3a", "#c9a20c", "#5d6a75"];
const COLOR_NAMES = ["Red", "Blue", "Orange", "Purple", "Teal", "Pink", "Olive", "Brown", "Yellow", "Gray"];
const MEXICAN_COLOR = "#1d7a46";

// One half of a domino, cut from the sheet of rendered pips.
function halfArt(v, flat, second, numbers) {
  const cls = `half ${flat ? "flat" : "up"}${second ? " second" : ""}`;
  return numbers ? `<i class="${cls} num" style="color:${PIP_COLORS[v] || "#8b8371"}">${v}</i>`
    : `<i class="${cls}" style="--v:${v}"></i>`;
}
const carArt = (a, b, numbers) => halfArt(a, a !== b, false, numbers) + halfArt(b, a !== b, true, numbers);

const tileArt = (a, b, flat, numbers) => `<span class="tile ftile ${flat ? "flat" : "up"}">${halfArt(a, flat, false, numbers)}${halfArt(b, flat, true, numbers)}</span>`;

// The pictures of a train's cars, painted to match its locomotive (see artwork/paint.py).
const carPaint = (color, mexican) => { const n = mexican ? 10 : TRAIN_COLORS.indexOf(color); return `--car:url(fx-carflat${n}.webp);--tall:url(fx-cartall${n}.webp)`; };
// Steam from the cylinders, low down by the front wheels: [when, how far along, how far up, size]
const STEAM = Array.from({ length: 18 }, (_, k) => { const r = n => (Math.sin(k * 12.9898 + n * 78.233) * 43758.5453 % 1 + 1) % 1; return [k * 44, (k % 5 < 3 ? -1 : 1) * (.1 + 1.5 * r(1)), -.15 - 1.05 * r(2), 1 + .8 * r(3)]; });
const ventArt = since => `<i class="vent">${STEAM.map(([at, x, y, size]) => `<i style="--at:${at - since}ms;--x:${x.toFixed(2)};--y:${y.toFixed(2)};--z:${size.toFixed(2)}"></i>`).join("")}</i>`;
const locoArt = (color, plate, mexican, since, score) => `<span class="loco floco" style="background-image:url(fx-loco${mexican ? 10 : TRAIN_COLORS.indexOf(color)}.webp)"><i class="puff"></i><i class="puff"></i><i class="puff"></i><b>${plate}</b>${score == null ? "" : `<b class="score" role="img" aria-label="${plural(score, "point")} so far">${score}</b>`}${since == null ? "" : ventArt(since)}</span>`;

// A railway semaphore, as tall as a locomotive: arm level is stop, arm dropped is clear.
const signalArt = open => `<span class="signal fsignal ${open ? "clear" : "stop"}"></span>`;
