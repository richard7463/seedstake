// Shared behaviour for the marketing pages: language, header menus, table of contents.
// Language is shared with the app and the docs through localStorage "seedstake.lang".
(() => {
  const root = document.documentElement;
  const KEY = "seedstake.lang";
  let lang = root.dataset.lang || "en";

  function applyLang() {
    root.dataset.lang = lang;
    root.lang = lang === "zh" ? "zh-CN" : "en";
    document.querySelectorAll("[data-zh]").forEach((e) => {
      if (e.dataset.en === undefined) e.dataset.en = e.textContent;
      e.textContent = lang === "zh" ? e.dataset.zh : e.dataset.en;
    });
    document.querySelectorAll("[data-zh-html]").forEach((e) => {
      if (e.dataset.enHtml === undefined) e.dataset.enHtml = e.innerHTML;
      e.innerHTML = lang === "zh" ? e.dataset.zhHtml : e.dataset.enHtml;
    });
    const t = lang === "zh" ? root.dataset.titleZh : root.dataset.titleEn;
    if (t) document.title = t;
    document.querySelectorAll("[data-lang-toggle]").forEach((b) => b.setAttribute("aria-label", lang === "zh" ? "Switch to English" : "切换到中文"));
    dispatchEvent(new CustomEvent("langchange", { detail: lang }));
    buildToc();
  }
  window.seedstakeLang = () => lang;

  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-lang-toggle]");
    if (t) {
      lang = lang === "zh" ? "en" : "zh";
      try { localStorage.setItem(KEY, lang); } catch {}
      applyLang();
    }
  });

  // ---------- header
  const sh = document.getElementById("sh");
  const onScroll = () => sh && sh.classList.toggle("scrolled", scrollY > 8);
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();
  const dds = [...document.querySelectorAll(".dd")];
  const desktop = () => matchMedia("(min-width:981px)").matches;
  function closeAll(except) {
    dds.forEach((d) => { if (d !== except) { d.classList.remove("open"); d.querySelector(".dd-b").setAttribute("aria-expanded", "false"); } });
  }
  dds.forEach((d) => {
    const b = d.querySelector(".dd-b");
    let timer;
    b.addEventListener("click", () => {
      const open = !d.classList.contains("open");
      closeAll(d);
      d.classList.toggle("open", open);
      b.setAttribute("aria-expanded", String(open));
    });
    d.addEventListener("mouseenter", () => { if (!desktop()) return; clearTimeout(timer); closeAll(d); d.classList.add("open"); b.setAttribute("aria-expanded", "true"); });
    d.addEventListener("mouseleave", () => { if (!desktop()) return; timer = setTimeout(() => { d.classList.remove("open"); b.setAttribute("aria-expanded", "false"); }, 120); });
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".dd")) closeAll(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { closeAll(); document.body.classList.remove("menu-open"); }
  });
  const menu = document.getElementById("shMenu");
  if (menu) menu.addEventListener("click", () => {
    const open = !document.body.classList.contains("menu-open");
    document.body.classList.toggle("menu-open", open);
    menu.setAttribute("aria-expanded", String(open));
  });
  document.querySelectorAll(".sh-nav a").forEach((a) => a.addEventListener("click", () => document.body.classList.remove("menu-open")));

  // ---------- table of contents for content pages (built from the visible language)
  let spy;
  function buildToc() {
    const toc = document.getElementById("toc");
    if (!toc) return;
    const art = [...document.querySelectorAll(".prose")].find((p) => p.offsetParent !== null);
    if (!art) return;
    const hs = [...art.querySelectorAll("h2[id]")];
    toc.innerHTML = `<b>${lang === "zh" ? "本页内容" : "On this page"}</b>` + hs.map((h) => { const c = h.cloneNode(true); c.querySelectorAll(".chip").forEach((x) => x.remove()); return `<a href="#${h.id}">${c.textContent.trim()}</a>`; }).join("");
    if (spy) spy.disconnect();
    const links = [...toc.querySelectorAll("a")];
    spy = new IntersectionObserver((es) => {
      es.forEach((en) => {
        if (en.isIntersecting) links.forEach((l) => l.classList.toggle("on", l.getAttribute("href") === "#" + en.target.id));
      });
    }, { rootMargin: "-90px 0px -70% 0px" });
    hs.forEach((h) => spy.observe(h));
  }

  // anchors: the Chinese copy of a heading has the same id plus "-zh"
  function followHash() {
    const h = decodeURIComponent(location.hash.slice(1));
    if (!h || h.startsWith("/")) return;
    const base = h.replace(/-zh$/, "");
    const el = document.getElementById(lang === "zh" ? base + "-zh" : base) || document.getElementById(h);
    if (el && el.offsetParent !== null) el.scrollIntoView();
  }
  addEventListener("hashchange", followHash);

  applyLang();
  if (location.hash) requestAnimationFrame(followHash);
})();
