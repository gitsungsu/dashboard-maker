// Crisp 16x16 inline SVG icon set (zero external deps, zero emojis).
const DM_ICON_PATHS = {
  studio: '<rect x="2" y="2" width="5" height="5" rx="1"/><rect x="9" y="2" width="5" height="5" rx="1"/><rect x="2" y="9" width="5" height="5" rx="1"/><rect x="9" y="9" width="5" height="5" rx="1"/>',
  audit: '<path d="M8 2l5 2v4c0 3.2-2.2 5.4-5 6.2C5.2 13.4 3 11.2 3 8V4l5-2z"/><path d="M5.8 8.2l1.6 1.6 3-3.2"/>',
  check: '<path d="M3 8.5l3.2 3.2L13 4.8"/>',
  warn: '<path d="M8 2.5L14 13H2L8 2.5z"/><path d="M8 6.5v3"/><path d="M8 11.3v.1"/>',
  desktop: '<rect x="2" y="3" width="12" height="8" rx="1"/><path d="M5.5 13h5M8 11v2"/>',
  tablet: '<rect x="3.5" y="2" width="9" height="12" rx="1.2"/><path d="M7.5 12h1"/>',
  mobile: '<rect x="4.5" y="2" width="7" height="12" rx="1.2"/><path d="M7.5 12h1"/>',
  sun: '<circle cx="8" cy="8" r="2.8"/><path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M12.6 3.4l-1.1 1.1M4.5 11.5l-1.1 1.1"/>',
  moon: '<path d="M12.8 9.8A5.2 5.2 0 1 1 6.2 3.2a4.2 4.2 0 0 0 6.6 6.6z"/>',
  auto: '<circle cx="8" cy="8" r="5.5"/><path d="M8 2.5v11"/>',
  grid: '<rect x="2" y="2" width="12" height="12" rx="1"/><path d="M6 2v12M10 2v12"/>',
  undo: '<path d="M4 6h5.5a3.5 3.5 0 0 1 0 7H6"/><path d="M6.5 3.5L4 6l2.5 2.5"/>',
  redo: '<path d="M12 6H6.5a3.5 3.5 0 0 0 0 7H10"/><path d="M9.5 3.5L12 6l-2.5 2.5"/>',
  plus: '<path d="M8 3v10M3 8h10"/>',
  mix: '<path d="M2 5h4l4 6h4"/><path d="M2 11h4l1.2-1.8M11 5h3"/><path d="M12 3l2 2-2 2M12 9l2 2-2 2"/>',
  spec: '<path d="M4 2h5.5L12 4.5V14H4V2z"/><path d="M9.5 2v2.5H12M6 8h4M6 10.8h4"/>',
  search: '<circle cx="7" cy="7" r="4"/><path d="M10.2 10.2L13.5 13.5"/>',
  copy: '<rect x="5" y="5" width="8" height="8" rx="1"/><path d="M3 10V3.5A.5.5 0 0 1 3.5 3H10"/>',
  trash: '<path d="M3 4.5h10M6 4.5V3h4v1.5M5 4.5l.5 8.5h5L11 4.5"/>',
  memo: '<path d="M3 3h10v7.5H7.5L4 13.5v-3H3V3z"/>',
  data: '<ellipse cx="8" cy="4" rx="5" ry="2"/><path d="M3 4v4c0 1.1 2.2 2 5 2s5-.9 5-2V4M3 8v4c0 1.1 2.2 2 5 2s5-.9 5-2V8"/>',
  style: '<path d="M8 2a6 6 0 1 0 0 12 1.8 1.8 0 0 0 0-3.6h-.6A1.6 1.6 0 0 1 7.4 7.2H12A4 4 0 0 0 8 2z"/><circle cx="5.2" cy="6.2" r=".7"/><circle cx="8" cy="4.8" r=".7"/>',
  layers: '<path d="M8 2.5l6 3-6 3-6-3 6-3z"/><path d="M2 8.2l6 3 6-3M2 11.2l6 3 6-3"/>',
  left: '<path d="M10 3.5L5.5 8 10 12.5"/>',
  right: '<path d="M6 3.5L10.5 8 6 12.5"/>',
  up: '<path d="M3.5 10L8 5.5l4.5 4.5"/>',
  down: '<path d="M3.5 6L8 10.5 12.5 6"/>',
  download: '<path d="M8 2.5v8M5 7.5l3 3 3-3M3 13h10"/>',
  fix: '<path d="M10.5 2.5l3 3-7.5 7.5H3v-3l7.5-7.5z"/>',
  close: '<path d="M4 4l8 8M12 4l-8 8"/>',
  spark: '<path d="M8 2l1.2 3.8L13 7l-3.8 1.2L8 12l-1.2-3.8L3 7l3.8-1.2L8 2z"/>',
};

function createIcon(name, size = 14) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.6");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("ico");
  svg.innerHTML = DM_ICON_PATHS[name] || DM_ICON_PATHS.studio;
  return svg;
}
