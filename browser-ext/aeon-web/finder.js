// Injected before every find/click/hover/fill/wait (background.js withFinder).
// Runs in the extension's isolated world, so pages' CSP and globals don't
// matter, and window.__aeonFind stays visible to the next executeScript call.
// Scores visible elements by how well what they SAY matches the query
// (aria-label, title, alt, placeholder, then text), prefers clickable ones and
// the tightest element carrying the text.
window.__aeonFind = function (query, opts) {
  opts = opts || {};
  const norm = s => (s || "").replace(/\s+/g, " ").trim().toLowerCase();
  const q = norm(query);
  const INTERACTIVE = 'a,button,[role=button],[role=link],[role=menuitem],[role=menuitemcheckbox],' +
    '[role=tab],[role=option],[role=checkbox],[role=switch],[role=radio],input,select,textarea,' +
    'summary,label,[onclick],[tabindex]:not([tabindex="-1"])';
  const all = [];
  const walk = (root) => {
    const els = root.querySelectorAll("*");
    for (const el of els) {
      all.push(el);
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(document);
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const st = getComputedStyle(el);
    if (st.visibility === "hidden" || st.display === "none" || Number(st.opacity) === 0) return false;
    return true;
  };
  const labelOf = (el) => {
    const a = el.getAttribute("aria-label") || el.getAttribute("title") || el.getAttribute("alt") ||
              el.getAttribute("placeholder") || "";
    let t = "";
    if (el.tagName === "INPUT" && /^(button|submit|reset)$/i.test(el.type)) t = el.value;
    else t = (el.innerText || el.textContent || "");
    return {aria: norm(a), text: norm(t).slice(0, 300)};
  };
  const hits = [];
  for (const el of all) {
    const {aria, text} = labelOf(el);
    if (!(aria.includes(q) || text.includes(q))) continue;   // cheap test first
    if (!visible(el)) continue;
    let score = 0, said = "";
    for (const s of [aria, text]) {
      if (!s) continue;
      let sc = 0;
      if (s === q) sc = 100;
      else if (s.startsWith(q) && s.length <= q.length + 25) sc = 60;
      else if (opts.loose !== false && s.includes(q) && s.length <= q.length + 40) sc = 30;
      if (sc > score) { score = sc; said = s; }
    }
    if (!score) continue;
    const inter = el.matches(INTERACTIVE) || !!el.closest(INTERACTIVE);
    if (inter) score += 20;
    if (getComputedStyle(el).cursor === "pointer") score += 10;
    // The tightest element carrying the text, not its whole container.
    score -= Math.min(20, (text.length - q.length) / 5);
    const r = el.getBoundingClientRect();
    hits.push({el, score, said, inter,
               x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2),
               w: Math.round(r.width), h: Math.round(r.height)});
  }
  // Drop ancestors of a better hit with the same text (a menu wraps its item).
  hits.sort((a, b) => b.score - a.score);
  const keep = [];
  for (const h of hits) {
    if (keep.some(k => h.el.contains(k.el) && k.said === h.said)) continue;
    keep.push(h);
  }
  return keep;
};
