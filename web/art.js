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

const locoArt = (color, plate, mexican) => `<span class="loco floco" style="background-image:url(fx-loco${mexican ? 10 : TRAIN_COLORS.indexOf(color)}.webp)"><i class="puff"></i><i class="puff"></i><i class="puff"></i><b>${plate}</b></span>`;

// A railway semaphore, as tall as a locomotive: arm level is stop, arm dropped is clear.
const signalArt = open => `<span class="signal fsignal ${open ? "clear" : "stop"}"></span>`;
