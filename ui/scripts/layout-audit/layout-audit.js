// Layout audit: finds overlapping siblings and overflowing text. Called through js(); returns the list of findings.
(() => {
  const vis = (el) => {
    if (el.checkVisibility && !el.checkVisibility()) return false; // the content of a closed <details> still has a box
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none" && s.opacity !== "0";
  };
  const name = (el) => {
    let s = el.tagName.toLowerCase();
    if (el.className && typeof el.className === "string") s += "." + el.className.trim().split(/\s+/).slice(0, 2).join(".");
    const txt = (el.innerText || el.getAttribute("aria-label") || "").trim().replace(/\s+/g, " ").slice(0, 28);
    return txt ? `${s} "${txt}"` : s;
  };
  const skipScroll = (el) => {
    const s = getComputedStyle(el);
    return /auto|scroll|hidden|clip/.test(s.overflowX) || el.closest("pre,code,.tbl-wrap,svg,.sr,[aria-hidden=true],.scrim,.proc-pop");
  };
  const out = [];
  // The real screen width: on a phone (meta viewport) the layout viewport grows along with content that is too wide, so innerWidth can be > the screen.
  const VW = Math.min(innerWidth, screen.width || innerWidth);
  const root = document.querySelector(".app") || document.body;
  // Inline text that wraps has one box per line; its outer box is as wide as the paragraph and "covers" its siblings although it does not.
  const boxes = (el) => (getComputedStyle(el).display === "inline" ? [...el.getClientRects()] : [el.getBoundingClientRect()]);
  // 1) overlapping siblings
  for (const parent of root.querySelectorAll("*")) {
    if (parent.closest("svg,.sr,.scrim") || parent.tagName === "TABLE") continue;
    const kids = [...parent.children].filter((k) => vis(k) && getComputedStyle(k).position !== "absolute" && getComputedStyle(k).position !== "fixed" && !k.classList.contains("sr"));
    if (kids.length < 2 || kids.length > 60) continue;
    const rs = kids.map(boxes);
    for (let i = 0; i < kids.length; i++)
      for (let j = i + 1; j < kids.length; j++)
        for (const a of rs[i])
          for (const b of rs[j]) {
            const w = Math.min(a.right, b.right) - Math.max(a.left, b.left);
            const h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
            if (w > 2 && h > 2) out.push(`OVERLAP ${name(kids[i])} x ${name(kids[j])} (${Math.round(w)}x${Math.round(h)})`);
          }
  }
  // 2) content that overflows its box
  for (const el of root.querySelectorAll("p,span,dt,dd,strong,h1,h2,h3,a,button,li,label,td,th,div")) {
    if (!vis(el) || skipScroll(el)) continue;
    // Wider than their box on purpose: the touch area of a switch (::before, 4 px) and tables that reach the edge of the card (card padding, 24 px).
    const allow = el.querySelector(".tbl-wrap") ? 24 : el.matches(".switch") || el.querySelector(".switch") ? 4 : 2;
    if (el.scrollWidth > el.clientWidth + allow && el.clientWidth > 0) {
      const s = getComputedStyle(el);
      if (s.textOverflow === "ellipsis") continue;
      out.push(`OVERFLOW ${name(el)} (${el.scrollWidth}>${el.clientWidth})`);
    }
  }
  // 3) a page that grows sideways
  const pageW = Math.max(document.documentElement.scrollWidth, innerWidth);
  if (pageW > VW + 1) out.push(`PAGE-WIDE ${pageW}>${VW}`);
  // 4) a single word that is squeezed: a label that wraps to >2 lines in a box < 70px
  // real lines of text (Range.getClientRects), not the height of the box: a 44 px button does not mean two lines
  const lines = (el) => {
    const tops = new Set();
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      if (!n.textContent.trim() || n.parentElement.closest(".sr,[aria-hidden=true]")) continue;
      const rg = document.createRange();
      rg.selectNodeContents(n);
      for (const r of rg.getClientRects()) if (r.width > 1) tops.add(Math.round(r.top / 4));
    }
    return tops.size;
  };
  for (const el of root.querySelectorAll("dt,dd,.kpi-h,.btn,.chip,thead th,.small")) {
    if (!vis(el)) continue;
    const words = (el.innerText || "").trim().split(/\s+/).length;
    const n = lines(el);
    const lim = el.matches(".btn,.chip,th,dt,.kpi-h") ? 1 : 3;
    if (n > lim && (el.matches(".btn,.chip,th") || words <= 3)) out.push(`SQUEEZED ${name(el)} (${n} lines, ${Math.round(el.getBoundingClientRect().width)}px)`);
  }
  // 5) elements outside the screen (e.g. a cut-off button in the top bar); body overflow-x:hidden hides them from `PAGE-WIDE`
  const fixedPop = ".proc-pop,.pmenu-pop,.scrim,.side,.tray,.sr,[aria-hidden=true]";
  let offN = 0;
  for (const el of document.querySelectorAll("header *, .main *")) {
    if (!vis(el) || el.closest(fixedPop)) continue;
    let p = el.parentElement, scrolled = false;
    while (p && p !== document.body) {
      if (/auto|scroll|hidden|clip/.test(getComputedStyle(p).overflowX)) { scrolled = true; break; }
      p = p.parentElement;
    }
    if (scrolled) continue;
    const r = el.getBoundingClientRect();
    if ((r.right > VW + 1 || r.left < -1) && offN++ < 8) out.push(`OFF-SCREEN ${name(el)} (${Math.round(r.left)}..${Math.round(r.right)} of ${VW})`);
  }
  // 6) stacked tables (.tbl-stack on a phone): the content of a row must line up with the content of the card (same left/right padding). The text of an article
  //    is narrower than its card on purpose, so there the article counts.
  for (const tr of document.querySelectorAll(".tbl-stack tbody tr")) {
    if (!vis(tr) || getComputedStyle(tr).display === "table-row") continue;
    const card = tr.closest(".fold-body, .docs-body, .card, .modal-body");
    if (!card) continue;
    const cr = card.getBoundingClientRect(), cs = getComputedStyle(card);
    const inL = cr.left + parseFloat(cs.borderLeftWidth) + parseFloat(cs.paddingLeft);
    const inR = cr.right - parseFloat(cs.borderRightWidth) - parseFloat(cs.paddingRight);
    const kids = [...tr.children].filter(vis).map((k) => k.getBoundingClientRect());
    if (!kids.length) continue;
    const l = Math.min(...kids.map((k) => k.left)), r = Math.max(...kids.map((k) => k.right));
    const tl = tr.getBoundingClientRect();
    if (Math.abs(l - inL) > 2 || r > inR + 2 || Math.abs(tl.right - inR) > 2) out.push(`INSET ${name(tr)} (content ${Math.round(l)}..${Math.round(r)}, row ..${Math.round(tl.right)}, card ${Math.round(inL)}..${Math.round(inR)})`);
  }
  // 7) data-label labels must use the UI font (not mono) even when the cell is .mono
  for (const td of document.querySelectorAll("td[data-label]")) {
    if (!vis(td)) continue;
    const b = getComputedStyle(td, "::before");
    if (b.content && b.content !== "none" && b.content !== "normal" && /mono|menlo|courier/i.test(b.fontFamily)) out.push(`LABEL-MONO ${name(td)} (${b.fontFamily.slice(0, 30)})`);
  }
  // 8) touch screens: :hover rules that are active without (hover:hover) become "sticky" after a tap on iOS
  if (matchMedia("(hover: none)").matches) {
    const sticky = [];
    const scan = (rules, active) => {
      for (const r of rules) {
        if (r instanceof CSSMediaRule) scan(r.cssRules, active && matchMedia(r.conditionText).matches);
        else if (r instanceof CSSSupportsRule) scan(r.cssRules, active);
        else if (active && r.selectorText && /:hover/.test(r.selectorText)) sticky.push(r.selectorText);
      }
    };
    for (const ss of document.styleSheets) { try { scan(ss.cssRules, true); } catch { /* cross-origin */ } }
    if (sticky.length) out.push(`STICKY-HOVER ${sticky.length} active :hover rules, e.g. ${sticky.slice(0, 3).join(" | ")}`);
    // touch targets < 44 px and inputs < 16 px (Safari zooms the page on focus)
    const small = [...root.querySelectorAll("button, .btn, [role=tab], select, input:not([type=checkbox]):not([type=radio]):not([type=color]):not([type=hidden])")]
      .filter((e) => vis(e) && !e.closest(".sr,[aria-hidden=true]") && e.getBoundingClientRect().height < 43.5 && !e.classList.contains("switch") && !e.closest("label"));
    // links that stand on their own; a link in the middle of a sentence is as tall as its line on purpose
    const alone = [...document.querySelectorAll(".side a[href], header a[href], .main a[href], .proc-pop a[href]")].filter((e) => {
      if (!vis(e) || e.closest(".sr,[aria-hidden=true]") || e.getBoundingClientRect().height >= 43.5) return false;
      const around = (e.parentElement.innerText || "").trim().length - (e.innerText || "").trim().length;
      return getComputedStyle(e).display !== "inline" || around <= 3;
    });
    for (const e of [...small.slice(0, 8), ...alone.slice(0, 8)]) out.push(`SMALL-TARGET ${name(e)} (${Math.round(e.getBoundingClientRect().height)}px)`);
    const zoom = [...document.querySelectorAll("input, select, textarea")].filter((e) => vis(e) && !/checkbox|radio|color|range|hidden/.test(e.type) && parseFloat(getComputedStyle(e).fontSize) < 16);
    if (zoom.length) out.push(`INPUT-ZOOM ${zoom.length} fields < 16px, e.g. ${name(zoom[0])} (${getComputedStyle(zoom[0]).fontSize})`);
  }
  return [...new Set(out)].slice(0, 60);
})()
