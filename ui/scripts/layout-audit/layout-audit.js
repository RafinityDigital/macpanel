// Audit tata letak: cari saudara yang bertumpuk dan teks yang meluber. Dipanggil lewat js(); mengembalikan daftar temuan.
(() => {
  const vis = (el) => {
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
  const root = document.querySelector(".app") || document.body;
  // 1) saudara bertumpuk
  for (const parent of root.querySelectorAll("*")) {
    if (parent.closest("svg,.sr,.scrim") || parent.tagName === "TABLE") continue;
    const kids = [...parent.children].filter((k) => vis(k) && getComputedStyle(k).position !== "absolute" && getComputedStyle(k).position !== "fixed" && !k.classList.contains("sr"));
    if (kids.length < 2 || kids.length > 60) continue;
    const rs = kids.map((k) => k.getBoundingClientRect());
    for (let i = 0; i < kids.length; i++)
      for (let j = i + 1; j < kids.length; j++) {
        const a = rs[i], b = rs[j];
        const w = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (w > 2 && h > 2) out.push(`TUMPUK ${name(kids[i])} x ${name(kids[j])} (${Math.round(w)}x${Math.round(h)})`);
      }
  }
  // 2) isi meluber keluar dari kotaknya
  for (const el of root.querySelectorAll("p,span,dt,dd,strong,h1,h2,h3,a,button,li,label,td,th,div")) {
    if (!vis(el) || skipScroll(el)) continue;
    if (el.scrollWidth > el.clientWidth + 2 && el.clientWidth > 0) {
      const s = getComputedStyle(el);
      if (s.textOverflow === "ellipsis") continue;
      out.push(`LUBER ${name(el)} (${el.scrollWidth}>${el.clientWidth})`);
    }
  }
  // 3) halaman melebar ke samping
  if (document.documentElement.scrollWidth > innerWidth + 1) out.push(`HALAMAN-LEBAR ${document.documentElement.scrollWidth}>${innerWidth}`);
  // 4) teks satu kata terlalu sempit: label yang terlipat jadi >2 baris dalam kotak < 70px
  // baris teks nyata (Range.getClientRects), bukan tinggi kotak: tombol 44 px bukan berarti dua baris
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
  for (const el of root.querySelectorAll("dt,dd,.kpi-h,.btn,.chip,th,.small")) {
    if (!vis(el)) continue;
    const words = (el.innerText || "").trim().split(/\s+/).length;
    const n = lines(el);
    const lim = el.matches(".btn,.chip,th,dt,.kpi-h") ? 1 : 3;
    if (n > lim && (el.matches(".btn,.chip,th") || words <= 3)) out.push(`TERLIPAT ${name(el)} (${n} baris, ${Math.round(el.getBoundingClientRect().width)}px)`);
  }
  return [...new Set(out)].slice(0, 40);
})()
