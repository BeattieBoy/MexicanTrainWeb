"use strict";
// Everything drawn on screen: domino cars, locomotives, signals, the poster scene.
const PIP_COLORS = ["", "#2f8fd0", "#2c8a55", "#cf3a2e", "#8a5a2c", "#21418f", "#c78f00", "#bd3f7c",
  "#128585", "#6b40a0", "#d9681a", "#4d7a1e", "#5d6670", "#981f4a", "#0d5c75", "#231f1e"];
const TRAIN_COLORS = ["#c8372d", "#2d6fb3", "#d98a1f", "#7a4aa3", "#1f8f86", "#b8477f", "#6d7f2a", "#8a5a3a", "#c9a20c", "#5d6a75"];
const COLOR_NAMES = ["Red", "Blue", "Orange", "Purple", "Teal", "Pink", "Olive", "Brown", "Yellow", "Gray"];
// The simple look's siding, stretched to fit: sleepers, then the rail on top.
const SIDING_SVG = ["#6b4a2f 7 5 7", "#cfd3d2 2 0"].map(s => { const [c, w, ...d] = s.split(" ");
  return `<svg viewBox="0 0 100 100" preserveAspectRatio="none"><path d="M0 100C60 100 40 0 100 0" fill="none" stroke="${c}" stroke-width="${w}" ${d[1] ? `stroke-dasharray="${d.join(" ")}"` : ""} vector-effect="non-scaling-stroke"/></svg>`; }).join("");
const MEXICAN_COLOR = "#1d7a46";

// How many pips sit in the left, middle and right columns.
const PIP_COLUMNS = ["000", "010", "101", "111", "202", "212", "303", "313", "323", "333", "424", "434", "444", "535", "545", "555"];

function pips(value) {
  const cols = [...PIP_COLUMNS[value]].map(Number), out = [];
  const lo = 16, hi = 84;
  cols.forEach((n, c) => {
    for (let i = 0; i < n; i++) {
      let y = n === 1 ? 50 : lo + (hi - lo) * i / (n - 1);
      if (value === 2 || value === 3) y = [84, 50, 16][c];      // the classic diagonal
      if (value === 8 && c === 1) y = i ? 67 : 33;
      if (value === 10 && c === 1) y = i ? 61 : 39;
      out.push([[22, 50, 78][c], y]);
    }
  });
  return out;
}

let fancy = false;          // set by app.js

// Fancy graphics: one half of a domino, cut from the sheet of rendered pips.
function halfArt(v, flat, second, numbers) {
  const cls = `half ${flat ? "flat" : "up"}${second ? " second" : ""}`;
  return numbers ? `<i class="${cls} num" style="color:${PIP_COLORS[v] || "#8b8371"}">${v}</i>`
    : `<i class="${cls}" style="--v:${v}"></i>`;
}
const carArt = (a, b, numbers) => halfArt(a, a !== b, false, numbers) + halfArt(b, a !== b, true, numbers);

function tileSvg(a, b, flat, numbers) {
  if (fancy) return `<span class="tile ftile ${flat ? "flat" : "up"}">${halfArt(a, flat, false, numbers)}${halfArt(b, flat, true, numbers)}</span>`;
  const r = v => v > 12 ? 6.5 : v > 9 ? 7.6 : 9;
  const half = (v, off) => numbers
    ? `<text x="${flat ? off + 50 : 50}" y="${(flat ? 0 : off) + 72}" text-anchor="middle" font-size="62" font-weight="800" fill="${PIP_COLORS[v] || "#8b8371"}">${v}</text>`
    : pips(v).map(([x, y]) => {
      const [px, py] = flat ? [y + off, x] : [x, y + off];
      return `<circle cx="${px}" cy="${py}" r="${r(v)}" fill="${PIP_COLORS[v]}"/>`;
    }).join("");
  const [w, h] = flat ? [200, 100] : [100, 200];
  return `<svg class="tile" viewBox="0 0 ${w} ${h}" aria-hidden="true"><rect x="2" y="2" width="${w - 4}" height="${h - 4}" rx="13" fill="#fbf4e1" stroke="#b8a67e" stroke-width="4"/>${flat ? '<path d="M100 14v72" stroke="#b8a67e" stroke-width="4"/>' : '<path d="M14 100h72" stroke="#b8a67e" stroke-width="4"/>'}${half(a, 0)}${half(b, 100)}</svg>`;
}

function locoSvg(color, plate, mexican) {
  if (fancy) return `<span class="loco floco" style="background-image:url(fx-loco${mexican ? 10 : TRAIN_COLORS.indexOf(color)}.webp)"><i class="puff"></i><i class="puff"></i><i class="puff"></i><b>${plate}</b></span>`;
  const trim = mexican ? '<path d="M24 24h50v5H24z" fill="#f5e8cb"/><path d="M24 39h50v5H24z" fill="#c8372d"/>' : '<path d="M24 40h50v2.5H24z" fill="#e2a83e"/>';
  const wheel = (x, y, r) => `<g><circle cx="${x}" cy="${y}" r="${r}" fill="#201d1b" stroke="#cbbd9a" stroke-width="2.4"/><path d="M${x - r + 2} ${y}h${2 * r - 4}M${x} ${y - r + 2}v${2 * r - 4}" stroke="#cbbd9a" stroke-width="1.6"/></g>`;
  return `<svg class="loco" viewBox="0 -22 122 86" aria-hidden="true">
<g class="smoke" fill="#e9e2d0"><circle cx="31" cy="0" r="6"/><circle cx="38" cy="-6" r="8"/><circle cx="50" cy="-11" r="9"/></g>
<path d="M1 60 15 42v18z" fill="#e2a83e"/><path d="M12 46h100v6H12z" fill="#201d1b"/>
<rect x="14" y="22" width="64" height="24" rx="5" fill="${color}"/>${trim}<rect x="11" y="20" width="13" height="28" rx="4" fill="#201d1b"/><circle cx="12" cy="27" r="4" fill="#ffe9a8"/>
<path d="M27 21 23 6h16l-4 15z" fill="#201d1b"/><rect x="52" y="13" width="13" height="11" rx="5" fill="#e2a83e"/>
<rect x="74" y="8" width="35" height="42" fill="${color}"/><rect x="69" y="3" width="45" height="7" rx="2" fill="#201d1b"/>
<rect x="79" y="14" width="25" height="19" rx="2" fill="#f5e8cb"/><text x="91.500" y="29.500" text-anchor="middle" font-size="16" font-weight="800" fill="#201d1b">${plate}</text>
<path d="M109 48h13" stroke="#201d1b" stroke-width="4"/>${wheel(30, 56, 7)}${wheel(54, 53, 10)}${wheel(78, 53, 10)}${wheel(101, 56, 7)}<path d="M54 56h26" stroke="#e2a83e" stroke-width="3" stroke-linecap="round"/></svg>`;
}

// A railway semaphore, as tall as a locomotive: arm level is stop, arm dropped is clear.
function signalSvg(open) {
  if (fancy) return `<span class="signal fsignal ${open ? "clear" : "stop"}"></span>`;
  const arm = open ? "#3fae6a" : "#d8453a", lamp = open ? "#8df0b2" : "#ff9a8f";
  return `<svg class="signal" viewBox="0 0 40 64" aria-hidden="true"><path d="M10 6v54" stroke="#cbbd9a" stroke-width="4"/><path d="M10 1l3 5H7z" fill="#e2a83e"/><path d="M2 58h16v5H2z" fill="#201d1b"/><path d="M6 30h8M6 38h8M6 46h8" stroke="#8f8468" stroke-width="2"/><g transform="rotate(${open ? 42 : 0} 10 14)"><path d="M10 8.500h28l-3 5.500 3 5.500H10z" fill="${arm}"/><path d="M28 8.500v11" stroke="#fff" stroke-width="4"/></g><circle cx="10" cy="14" r="6" fill="#201d1b"/><circle cx="10" cy="14" r="4" fill="${lamp}"/></svg>`;
}

function sceneSvg() {
  const cactus = (x, y, s) => `<g transform="translate(${x} ${y}) scale(${s})" stroke="#0e2724" stroke-width="9" stroke-linecap="round" fill="none"><path d="M0 0v-58M0-22h-16v-17M0-14h16v-20"/></g>`;
  return `<svg class="scene" viewBox="0 0 800 260" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
<path fill="#e9b45a" d="M0 0h800v260H0z"/><path fill="#efc67c" d="M0 0h800v95H0z"/><path fill="#f5d9a0" d="M0 0h800v45H0z"/>
<circle cx="590" cy="120" r="62" fill="#c8372d"/>
<path transform="translate(0 72) scale(1 .62)" d="M0 165l90-62h70l50 48 80-78h90l70 80 60-34h90l80 66 120-40v115H0z" fill="#a9553a"/>
<path d="M0 205c130-60 250-20 380-34s270-46 420 10v79H0z" fill="#2a5a4d"/>
<path d="M0 232c180-26 420-20 800-6v34H0z" fill="#14312d"/>${cactus(70, 226, .9)}${cactus(735, 222, 1.1)}${cactus(690, 226, .55)}</svg>`;
}
