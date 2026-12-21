() => {
  const found = new Map();
  const part = el => el?.closest('[data-part-id]')?.dataset.partId || null;
  const report = (rule, el) => {
    const id = part(el);
    found.set(JSON.stringify([rule, id]), [rule, id]);
  };
  const visible = el => {
    const style = getComputedStyle(el);
    // A closed details element can still return rectangles for its hidden table.
    return (!el.checkVisibility || el.checkVisibility()) && style.visibility === 'visible' && style.opacity !== '0'
      && Boolean(el.getClientRects().length);
  };
  const root = document.documentElement;
  if (root.scrollWidth > innerWidth + 1) {
    const outside = Array.from(document.body.querySelectorAll('*')).filter(el => {
      const rect = el.getBoundingClientRect();
      if (!rect.width || rect.right <= innerWidth + 1) return false;
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        if (/auto|scroll|hidden|clip/.test(getComputedStyle(p).overflowX)) return false;
      }
      return true;
    });
    if (outside.length) outside.forEach(el => report('overflow', el));
    else report('overflow');
  }
  for (const el of document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button]')) {
    if (!visible(el)) continue;
    const {width, height} = el.getBoundingClientRect();
    if (Math.min(width, height) < 23.99) report('touch', el);
  }
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d', {willReadFrequently: true});
  const samples = new Map();
  function rgba(value) {
    if (samples.has(value)) return samples.get(value);
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillStyle = '#000';
    ctx.fillStyle = value;
    ctx.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
    const pixel = [r, g, b, a / 255];
    samples.set(value, pixel);
    return pixel;
  }
  const paint = ([r,g,b,a], bg) => [r,g,b].map((v,i) => a*v + (1-a)*bg[i]);
  const luminance = rgb => rgb.map(v => v / 255).reduce(
    (sum, v, i) => sum + [0.2126,0.7152,0.0722][i] *
      (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4), 0);
  function checkContrast(el, ancestry) {
    const get = getComputedStyle(el);
    const bg = ancestry.slice().reverse().reduce(
      (base, node) => paint(rgba(getComputedStyle(node).backgroundColor), base),
      matchMedia('(prefers-color-scheme: dark)').matches ? [18,18,18] : [255,255,255]);
    const ink = rgba(el instanceof SVGElement ? get.fill : get.color);
    if (!ink[3]) return;
    const shade = luminance(bg), type = luminance(paint(ink, bg));
    const size = parseFloat(get.fontSize);
    const min = size >= 24 || (size >= 18.66 && parseInt(get.fontWeight) >= 700) ? 3 : 4.5;
    if ((Math.max(shade,type)+.05)/(Math.min(shade,type)+.05) < min - .01) report('contrast', el);
  }
  const labelElements = new Map();
  const labels = Object.create(null);
  for (const el of document.querySelectorAll('[data-field=unit],[data-field=asof]')) {
    const id = part(el);
    if (id === null) continue;
    const fields = labels[id] ??= {};
    fields[el.dataset.field] = '';
    const elements = labelElements.get(id) ?? {};
    elements[el.dataset.field] = el;
    labelElements.set(id, elements);
  }

  const text = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const el = node.parentElement;
    if (!node.textContent.trim() || el.closest('script,style,template,svg title,svg desc') || !visible(el)) continue;
    const ancestry = [];
    for (let parent = el; parent; parent = parent.parentElement) ancestry.push(parent);
    if (ancestry.some(a => getComputedStyle(a).opacity === '0')) continue;
    if (el instanceof SVGElement && !el.closest('text')) continue;
    const id = part(el);
    const field = el.closest('[data-field=unit],[data-field=asof]');
    if (field && labelElements.get(id)?.[field.dataset.field] === field) {
      labels[id][field.dataset.field] += node.textContent;
    }
    if (id !== null && /[가-힣]/.test(node.textContent) && getComputedStyle(el).wordBreak !== 'keep-all') {
      report('keep-all', el);
    }
    checkContrast(el, ancestry);
    const range = new Range();
    range.setStart(node, node.textContent.search(/\S/));
    range.setEnd(node, node.textContent.trimEnd().length);
    for (const rect of range.getClientRects()) {
      if (rect.width < 1 || rect.height < 1) continue;
      let scrolledOut = false;
      for (const parent of ancestry) {
        if (parent instanceof SVGElement) continue;
        const style = getComputedStyle(parent);
        const box = parent.getBoundingClientRect();
        const x = rect.right > box.left + parent.clientWidth + 2 || rect.left < box.left - 2;
        const y = rect.bottom > box.top + parent.clientHeight + 3 || rect.top < box.top - 3;
        if ((x && /hidden|clip/.test(style.overflowX)) || (y && /hidden|clip/.test(style.overflowY))) {
          report('clip', el);
        }
        if ((x && /scroll|auto/.test(style.overflowX)) || (y && /scroll|auto/.test(style.overflowY))) scrolledOut = true;
      }
      if (!scrolledOut) text.push({el, rect});
    }
  }
  text.sort((a,b) => a.rect.top - b.rect.top);
  for (let i = 0; i < text.length; i++) {
    const a = text[i];
    for (let j = i + 1; j < text.length && text[j].rect.top < a.rect.bottom - 2; j++) {
      const b = text[j];
      if (a.el === b.el) continue;
      const width = Math.min(a.rect.right,b.rect.right) - Math.max(a.rect.left,b.rect.left);
      const height = Math.min(a.rect.bottom,b.rect.bottom) - b.rect.top;
      if (width >= 4 && height >= Math.min(a.rect.height,b.rect.height)*.55) {
        const direct = [a.el, b.el].filter(el =>
          el.closest('[data-part-id]')?.dataset.userChoice === 'true');
        (direct.length ? direct : [a.el, b.el]).forEach(el => report('overlap', el));
      }
    }
  }
  for (const el of document.querySelectorAll('label, h1, h2, h3, p, span, button, small')) {
    if (!visible(el) || el.children.length) continue;
    const style = getComputedStyle(el);
    if (parseFloat(style.letterSpacing) > 0 &&
        (/^[A-Z][A-Z0-9 &\-]{2,}$/.test(el.textContent.trim()) || style.textTransform === 'uppercase')) report('uppercase', el);
  }
  for (const el of document.querySelectorAll('main, [data-part-id]')) {
    if (getComputedStyle(el).wordBreak !== 'keep-all') report('keep-all', el);
  }
  return [[...found.values()], labels];
}

