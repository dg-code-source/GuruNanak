(function () {
  "use strict";

  const THEME_KEY = "st_theme";
  const PREFS_KEY = "gn_prefs_v1";
  const LAST_CH_KEY = "gn_last_chapter";

  const state = {
    meta: null,
    glossary: null,
    glossaryPromise: null,
    searchIndex: null,
    searchPromise: null,
    chapterCache: new Map(),
    currentView: "home",
    currentChapterId: null,
    prefs: Object.assign(
      { inlineGloss: true, manmohan: true, citations: false, scale: 1 },
      readJson(PREFS_KEY, {})
    ),
    glSort: "freq",
    glLimit: 120,
  };

  function readJson(k, fallback) {
    try {
      const v = localStorage.getItem(k);
      return v ? JSON.parse(v) : fallback;
    } catch (_) {
      return fallback;
    }
  }

  function writeJson(k, v) {
    try {
      localStorage.setItem(k, JSON.stringify(v));
    } catch (_) {}
  }

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        if (k === "class") node.className = v;
        else if (k === "text") node.textContent = v;
        else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
        else node.setAttribute(k, v === true ? "" : String(v));
      }
    }
    if (children) {
      for (const c of Array.isArray(children) ? children : [children]) {
        if (c === null || c === undefined || c === false) continue;
        node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
      }
    }
    return node;
  }

  /* Theme & display prefs */
  function applyTheme(t) {
    const valid = ["light", "sepia", "dark"].includes(t) ? t : "light";
    document.documentElement.setAttribute("data-theme", valid);
    try { localStorage.setItem(THEME_KEY, valid); } catch (_) {}
    document.querySelectorAll("[data-set-theme]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-set-theme") === valid);
    });
  }

  function applyPrefs() {
    document.body.classList.toggle("hide-inline-gloss", !state.prefs.inlineGloss);
    document.body.classList.toggle("hide-manmohan", !state.prefs.manmohan);
    document.body.classList.toggle("show-citations", !!state.prefs.citations);
    const sc = Math.max(0.85, Math.min(1.4, Number(state.prefs.scale) || 1));
    state.prefs.scale = Math.round(sc * 100) / 100;
    document.documentElement.style.setProperty("--read-scale", String(state.prefs.scale));
    const fv = document.getElementById("font-val");
    if (fv) fv.textContent = Math.round(state.prefs.scale * 100) + "%";
    const ig = document.getElementById("opt-inline-gloss");
    const mm = document.getElementById("opt-manmohan");
    const ct = document.getElementById("opt-citations");
    if (ig) ig.checked = !!state.prefs.inlineGloss;
    if (mm) mm.checked = !!state.prefs.manmohan;
    if (ct) ct.checked = !!state.prefs.citations;
    writeJson(PREFS_KEY, state.prefs);
  }

  /* Data loaders */
  async function loadMeta() {
    if (state.meta) return state.meta;
    const res = await fetch("site_data/chapters.json");
    if (!res.ok) throw new Error("Failed to load chapters.json");
    state.meta = await res.json();
    return state.meta;
  }

  async function loadGlossary() {
    if (state.glossary) return state.glossary;
    if (!state.glossaryPromise) {
      state.glossaryPromise = fetch("site_data/glossary.json")
        .then((r) => {
          if (!r.ok) throw new Error("Failed to load glossary.json");
          return r.json();
        })
        .then((d) => {
          state.glossary = d;
          return d;
        });
    }
    return state.glossaryPromise;
  }

  async function loadSearch() {
    if (state.searchIndex) return state.searchIndex;
    if (!state.searchPromise) {
      state.searchPromise = fetch("site_data/search.json")
        .then((r) => {
          if (!r.ok) throw new Error("Failed to load search.json");
          return r.json();
        })
        .then((d) => {
          state.searchIndex = d;
          return d;
        });
    }
    return state.searchPromise;
  }

  async function loadChapter(id) {
    if (state.chapterCache.has(id)) return state.chapterCache.get(id);
    const res = await fetch(`site_data/ch/${encodeURIComponent(id)}.json`);
    if (!res.ok) throw new Error(`Chapter not found: ${id}`);
    const data = await res.json();
    state.chapterCache.set(id, data);
    return data;
  }

  /* Sidebar */
  function buildSidebar(filterText) {
    const nav = document.getElementById("chapter-nav");
    if (!nav || !state.meta) return;
    nav.textContent = "";
    const q = (filterText || "").trim().toLowerCase();
    let curSec = null;
    for (const ch of state.meta.chapters) {
      if (q && !ch.title.toLowerCase().includes(q) && !ch.section_title.toLowerCase().includes(q)) {
        continue;
      }
      if (ch.section !== curSec) {
        curSec = ch.section;
        nav.appendChild(el("div", { class: "nav-sec-label", text: ch.section_title }));
      }
      const label = shortChapterLabel(ch);
      const a = el(
        "a",
        {
          href: `#${ch.id}`,
          class: "nav-item" + (state.currentView === "chapter" && state.currentChapterId === ch.id ? " active" : ""),
          onclick: () => closeMobileSidebar(),
        },
        [
          el("span", { text: label }),
          ch.hymns > 0 ? el("span", { class: "nav-badge", text: String(ch.hymns) }) : null,
        ]
      );
      nav.appendChild(a);
    }
  }

  function shortChapterLabel(ch) {
    if (ch.section === "life" && ch.title.includes("— ")) return ch.title.split("— ")[1];
    if (ch.section === "intro" && ch.title.includes("— ")) return ch.title.split("— ")[1];
    if (ch.section === "hymns_by_rag" && ch.title.includes("— ")) return ch.title.split("— ")[1];
    return ch.title;
  }

  function isMobile() {
    return window.matchMedia("(max-width: 900px)").matches;
  }

  function toggleSidebar() {
    if (isMobile()) {
      const open = document.body.classList.toggle("sidebar-open");
      document.getElementById("btn-sidebar").setAttribute("aria-expanded", String(open));
      const bd = document.getElementById("sidebar-backdrop");
      if (bd) bd.hidden = !open;
    } else {
      const collapsed = document.body.classList.toggle("sidebar-collapsed");
      document.getElementById("btn-sidebar").setAttribute("aria-expanded", String(!collapsed));
    }
  }

  function closeMobileSidebar() {
    document.body.classList.remove("sidebar-open");
    const bd = document.getElementById("sidebar-backdrop");
    if (bd) bd.hidden = true;
  }

  /* Word popover */
  async function showWordPopover(gid, anchorEl) {
    const gl = await loadGlossary();
    const row = gl[gid];
    if (!row) return;
    const pop = document.getElementById("word-popover");
    document.getElementById("wp-dev").textContent = row[0];
    document.getElementById("wp-roman").textContent = row[1] || "";
    document.getElementById("wp-en").textContent = row[3];
    document.getElementById("wp-hi").textContent = row[4];
    document.getElementById("wp-freq").textContent = `Appears ${row[2]} time${row[2] === 1 ? "" : "s"} in Vol. 1 sure matches`;
    pop.hidden = false;

    const r = anchorEl.getBoundingClientRect();
    const pw = Math.min(310, window.innerWidth - 24);
    const left = Math.max(12, Math.min(r.left, window.innerWidth - pw - 12));
    const below = r.bottom + 8;
    const ph = pop.offsetHeight || 150;
    const top = below + ph > window.innerHeight - 12 ? Math.max(12, r.top - ph - 8) : below;
    pop.style.left = left + "px";
    pop.style.top = top + "px";
  }

  function hideWordPopover() {
    const pop = document.getElementById("word-popover");
    if (pop) pop.hidden = true;
  }

  /* Views */
  function setActiveNavLinks() {
    document.querySelectorAll("[data-view-link]").forEach((a) => {
      a.classList.toggle("active", a.getAttribute("data-view-link") === state.currentView);
    });
    document.querySelectorAll(".nav-item").forEach((a) => {
      const target = a.getAttribute("href").slice(1);
      a.classList.toggle("active", state.currentView === "chapter" && target === state.currentChapterId);
    });
  }

  function renderHome() {
    state.currentView = "home";
    state.currentChapterId = null;
    setActiveNavLinks();
    hideWordPopover();
    document.title = "The Sikh Religion, Vol. 1 — Guru Nanak · Max Arthur Macauliffe";

    const st = state.meta.stats;
    const lastId = readJson(LAST_CH_KEY, null);
    const lastCh = lastId ? state.meta.chapters.find((c) => c.id === lastId) : null;
    const lifeCh1 = state.meta.chapters.find((c) => c.id.includes("life_ch01"));
    const japji = state.meta.chapters.find((c) => c.id.includes("japji"));

    const root = document.getElementById("view-container");
    root.textContent = "";

    const actions = [
      el("a", { href: `#${state.meta.chapters[0].id}`, class: "btn-primary", text: "Start Reading →" }),
      lastCh ? el("a", { href: `#${lastCh.id}`, class: "btn", text: `Resume: ${shortChapterLabel(lastCh)}` }) : null,
      lifeCh1 ? el("a", { href: `#${lifeCh1.id}`, class: "btn", text: "Life of Guru Nanak" }) : null,
      japji ? el("a", { href: `#${japji.id}`, class: "btn", text: "Japji" }) : null,
      el("a", { href: "#glossary", class: "btn", text: "Browse Glossary" }),
    ];

    root.appendChild(
      el("section", { class: "hero" }, [
        el("span", { class: "hero-eyebrow", text: "Contemplative Digital Library" }),
        el("h1", { text: "The Sikh Religion, Vol. 1 — Guru Nanak" }),
        el("div", { class: "hero-hi", text: "सिख धर्म, भाग १ — गुरु नानक" }),
        el("p", { class: "hero-author", text: "by Max Arthur Macauliffe (1909)" }),
        el("p", {
          class: "hero-desc",
          text: "Macauliffe’s classic English volume linked to Guru Granth Sahib originals — with phonetic Devanagari, clickable word-by-word English & Hindi meanings, and modern English translations.",
        }),
        el("div", { class: "stat-row" }, [
          el("span", { class: "stat-chip" }, [el("strong", { text: String(st.chapters) }), " chapters"]),
          el("span", { class: "stat-chip" }, [el("strong", { text: st.hymns.toLocaleString() }), " unified hymns"]),
          el("span", { class: "stat-chip" }, [el("strong", { text: st.sure_items.toLocaleString() }), " sure-linked lines"]),
          el("span", { class: "stat-chip" }, [el("strong", { text: st.glossary_words.toLocaleString() }), " glossary words"]),
        ]),
        el("div", { class: "hero-actions" }, actions),
      ])
    );

    // Group chapters by section
    const groups = [];
    const seen = new Map();
    for (const ch of state.meta.chapters) {
      if (!seen.has(ch.section)) {
        const g = { section: ch.section, title: ch.section_title, items: [] };
        seen.set(ch.section, g);
        groups.push(g);
      }
      seen.get(ch.section).items.push(ch);
    }

    for (const g of groups) {
      const grid = el("div", { class: "ch-grid" });
      for (const ch of g.items) {
        grid.appendChild(
          el("a", { href: `#${ch.id}`, class: "ch-link" }, [
            el("span", { text: shortChapterLabel(ch) }),
            ch.hymns > 0
              ? el("small", { text: `${ch.hymns} hymn block${ch.hymns === 1 ? "" : "s"}` })
              : el("small", { text: "Text" }),
          ])
        );
      }
      root.appendChild(
        el("section", { class: "section-card" }, [
          el("h2", { text: g.title }),
          grid,
        ])
      );
    }
    window.scrollTo({ top: 0 });
  }

  async function renderChapter(id, highlightBlockIdx) {
    state.currentView = "chapter";
    state.currentChapterId = id;
    setActiveNavLinks();
    hideWordPopover();
    writeJson(LAST_CH_KEY, id);

    const root = document.getElementById("view-container");
    root.textContent = "";
    root.appendChild(el("p", { class: "loading", text: "Loading chapter…" }));

    try {
      const [ch, gl] = await Promise.all([loadChapter(id), loadGlossary()]);
      if (state.currentChapterId !== id || state.currentView !== "chapter") return;
      document.title = `${ch.title} · The Sikh Religion, Vol. 1`;
      root.textContent = "";

      const metaParts = [];
      if (ch.hymns > 0) metaParts.push(`${ch.hymns} unified hymn block${ch.hymns === 1 ? "" : "s"}`);
      if (ch.sure > 0) metaParts.push(`${ch.sure} linked lines`);
      metaParts.push("Click any Devanagari word for its English & Hindi meaning");

      root.appendChild(
        el("header", { class: "ch-header" }, [
          el("div", { class: "ch-eyebrow", text: ch.section_title }),
          el("h1", { class: "ch-title", text: ch.title }),
          el("div", { class: "ch-meta", text: metaParts.join(" · ") }),
        ])
      );

      let highlightEl = null;
      ch.blocks.forEach((b, bi) => {
        if (b.t === "s") {
          root.appendChild(el("h2", { class: "rag-heading", text: b.x }));
        } else if (b.t === "p") {
          if (b.src && b.src.label) {
            const kind = b.src.kind === "ext" ? "ext" : b.src.kind === "note" ? "note" : "other";
            const badgeText = b.src.ref ? `${b.src.label} · ${b.src.ref}` : b.src.label;
            root.appendChild(
              el("div", { class: `sourced-block sourced-${kind}` }, [
                el("div", { class: "source-badge", text: badgeText }),
                el("p", { class: "prose", text: b.x }),
              ])
            );
          } else {
            root.appendChild(el("p", { class: "prose", text: b.x }));
          }
        } else if (b.t === "h") {
          const card = buildHymnCard(b, gl, bi);
          if (highlightBlockIdx !== null && bi === highlightBlockIdx) {
            card.classList.add("highlight");
            highlightEl = card;
          }
          root.appendChild(card);
        }
      });

      // Prev / Next pager
      const idx = state.meta.chapters.findIndex((c) => c.id === id);
      const pager = el("nav", { class: "pager", "aria-label": "Chapter navigation" });
      if (idx > 0) {
        const prev = state.meta.chapters[idx - 1];
        pager.appendChild(
          el("a", { href: `#${prev.id}`, class: "prev" }, [
            el("small", { text: "← Previous" }),
            el("strong", { text: shortChapterLabel(prev) }),
          ])
        );
      }
      if (idx >= 0 && idx + 1 < state.meta.chapters.length) {
        const nxt = state.meta.chapters[idx + 1];
        pager.appendChild(
          el("a", { href: `#${nxt.id}`, class: "next" }, [
            el("small", { text: "Next →" }),
            el("strong", { text: shortChapterLabel(nxt) }),
          ])
        );
      }
      root.appendChild(pager);

      // Update active sidebar item visibility
      const activeNav = document.querySelector(".nav-item.active");
      if (activeNav) activeNav.scrollIntoView({ block: "nearest" });

      if (highlightEl) {
        highlightEl.scrollIntoView({ behavior: "smooth", block: "center" });
        setTimeout(() => highlightEl.classList.remove("highlight"), 2800);
      } else {
        window.scrollTo({ top: 0 });
      }
    } catch (err) {
      root.textContent = "";
      root.appendChild(el("p", { class: "loading", text: String(err.message || err) }));
    }
  }

  function buildHymnCard(b, gl, bi) {
    const engDiv = el("div", { class: "hymn-eng" });
    for (const line of b.eng) {
      engDiv.appendChild(el("p", { text: line }));
    }

    const devP = el("div", { class: "hymn-dev" });
    b.tok.forEach(([tok, gid], i) => {
      if (i > 0) devP.appendChild(document.createTextNode(" "));
      if (gid >= 0 && gl[gid]) {
        devP.appendChild(
          el("span", {
            class: "g-word",
            tabindex: "0",
            role: "button",
            "aria-label": `${tok}: ${gl[gid][3]} (${gl[gid][4]})`,
            text: tok,
            onclick: (ev) => {
              ev.stopPropagation();
              showWordPopover(gid, ev.currentTarget);
            },
            onkeydown: (ev) => {
              if (ev.key === "Enter" || ev.key === " ") {
                ev.preventDefault();
                showWordPopover(gid, ev.currentTarget);
              }
            },
          })
        );
      } else {
        devP.appendChild(document.createTextNode(tok));
      }
    });

    const glossDiv = el("div", { class: "hymn-gloss" });
    if (b.g && b.g.length) {
      glossDiv.appendChild(el("span", { class: "gloss-lbl", text: "Word meanings:" }));
      b.g.forEach((gid, i) => {
        const row = gl[gid];
        if (!row) return;
        if (i > 0) glossDiv.appendChild(el("span", { class: "gloss-sep", text: "·" }));
        glossDiv.appendChild(
          el(
            "span",
            {
              class: "gloss-chip",
              onclick: (ev) => {
                ev.stopPropagation();
                showWordPopover(gid, ev.currentTarget);
              },
            },
            [
              el("strong", { text: row[0] }),
              " ",
              el("span", { text: row[3] }),
              " ",
              el("span", { class: "hi", text: `(${row[4]})` }),
            ]
          )
        );
      });
    }

    const srcChildren = [devP, b.g && b.g.length ? glossDiv : null];
    if (b.kh) srcChildren.push(el("p", { class: "hymn-kh", text: b.kh }));
    if (b.mm) {
      srcChildren.push(
        el("p", { class: "hymn-mm" }, [
          b.mm + " ",
          el("span", { class: "mm-tag", text: "(Manmohan Singh)" }),
        ])
      );
    }
    if (b.meta) {
      srcChildren.push(
        el("div", {
          class: "hymn-citation",
          text: `Ang ${b.meta.ang} · ${b.meta.rag} · ${b.meta.writer} · Shabad ${b.meta.shabad} · ${b.meta.lines}`,
        })
      );
    }

    return el("article", { class: "hymn-card", "data-block": String(bi) }, [
      engDiv,
      el("div", { class: "hymn-source" }, srcChildren),
    ]);
  }

  async function renderSearch() {
    state.currentView = "search";
    state.currentChapterId = null;
    setActiveNavLinks();
    hideWordPopover();
    document.title = "Search · The Sikh Religion, Vol. 1";

    const root = document.getElementById("view-container");
    root.textContent = "";
    const input = el("input", {
      type: "search",
      class: "search-input",
      placeholder: "Search English, Devanagari, Raag, or Ang (e.g. drowning, बलिहारी, 662)…",
      "aria-label": "Search hymns and chapters",
    });
    const countEl = el("div", { class: "result-count", text: "Loading search index…" });
    const resultsEl = el("div");

    root.appendChild(
      el("div", { class: "tool-head" }, [
        el("h1", { text: "Search Archive" }),
        el("div", { class: "tool-bar" }, [input]),
        countEl,
      ])
    );
    root.appendChild(resultsEl);

    const idx = await loadSearch();
    const chMap = new Map(state.meta.chapters.map((c) => [c.id, c]));

    function runSearch() {
      const q = input.value.trim().toLowerCase();
      resultsEl.textContent = "";
      if (!q) {
        countEl.textContent = `${idx.length} unified hymn blocks and ${state.meta.chapters.length} chapters indexed. Type to search.`;
        return;
      }
      const chHits = state.meta.chapters.filter(
        (c) => c.title.toLowerCase().includes(q) || c.section_title.toLowerCase().includes(q)
      );
      const hymnHits = idx.filter(
        (h) =>
          h.e.toLowerCase().includes(q) ||
          h.d.toLowerCase().includes(q) ||
          h.k.toLowerCase().includes(q) ||
          (h.r && h.r.toLowerCase().includes(q)) ||
          String(h.a) === q
      );
      countEl.textContent = `${chHits.length} chapter match${chHits.length === 1 ? "" : "es"}, ${hymnHits.length} hymn match${hymnHits.length === 1 ? "" : "es"}` + (hymnHits.length > 80 ? " (showing first 80)" : "");
      for (const c of chHits.slice(0, 12)) {
        resultsEl.appendChild(
          el("a", { href: `#${c.id}`, class: "search-card" }, [
            el("div", { class: "sc-meta", text: `Chapter · ${c.section_title}` }),
            el("div", { class: "sc-eng", text: c.title }),
          ])
        );
      }
      for (const h of hymnHits.slice(0, 80)) {
        const ch = chMap.get(h.c);
        resultsEl.appendChild(
          el("a", { href: `#${h.c}?b=${h.b}`, class: "search-card" }, [
            el("div", { class: "sc-meta", text: `${ch ? ch.title : h.c} · Ang ${h.a} · ${h.r}` }),
            el("div", { class: "sc-dev", text: h.d }),
            el("div", { class: "sc-eng", text: h.e || h.k }),
          ])
        );
      }
    }

    input.addEventListener("input", runSearch);
    runSearch();
    input.focus();
  }

  async function renderGlossary() {
    state.currentView = "glossary";
    state.currentChapterId = null;
    setActiveNavLinks();
    hideWordPopover();
    document.title = "Glossary · The Sikh Religion, Vol. 1";

    const root = document.getElementById("view-container");
    root.textContent = "";
    const input = el("input", {
      type: "search",
      class: "search-input",
      placeholder: "Filter 7,360 words by Devanagari, Roman, English, or Hindi…",
      "aria-label": "Filter glossary",
    });
    const sortFreq = el("button", { type: "button", class: "btn btn-sm active", text: "By frequency" });
    const sortAlpha = el("button", { type: "button", class: "btn btn-sm", text: "A–Z (Roman)" });
    const countEl = el("div", { class: "result-count", text: "Loading glossary…" });
    const tbody = el("tbody");
    const table = el("table", { class: "gl-table" }, [
      el("thead", null, [
        el("tr", null, [
          el("th", { text: "Word" }),
          el("th", { text: "English" }),
          el("th", { text: "हिन्दी" }),
          el("th", { text: "Count" }),
        ]),
      ]),
      tbody,
    ]);
    const moreWrap = el("div", { class: "load-more-wrap" });

    root.appendChild(
      el("div", { class: "tool-head" }, [
        el("h1", { text: "Gurbani Word Glossary" }),
        el("div", { class: "tool-bar" }, [input, sortFreq, sortAlpha]),
        countEl,
      ])
    );
    root.appendChild(table);
    root.appendChild(moreWrap);

    const gl = await loadGlossary();
    let currentFiltered = gl;

    function drawRows() {
      tbody.textContent = "";
      moreWrap.textContent = "";
      const slice = currentFiltered.slice(0, state.glLimit);
      for (const r of slice) {
        tbody.appendChild(
          el("tr", null, [
            el("td", null, [el("div", { class: "gl-word", text: r[0] }), el("div", { class: "gl-rom", text: r[1] })]),
            el("td", { text: r[3] }),
            el("td", { class: "hi", text: r[4] }),
            el("td", { text: String(r[2]) }),
          ])
        );
      }
      if (currentFiltered.length > state.glLimit) {
        moreWrap.appendChild(
          el("button", {
            type: "button",
            class: "btn",
            text: `Show more (${currentFiltered.length - state.glLimit} remaining)`,
            onclick: () => {
              state.glLimit += 150;
              drawRows();
            },
          })
        );
      }
    }

    function applyFilter() {
      const q = input.value.trim().toLowerCase();
      let arr = q
        ? gl.filter(
            (r) =>
              r[0].toLowerCase().includes(q) ||
              r[1].toLowerCase().includes(q) ||
              r[3].toLowerCase().includes(q) ||
              r[4].toLowerCase().includes(q)
          )
        : gl.slice();
      if (state.glSort === "alpha") {
        arr.sort((a, b) => a[1].localeCompare(b[1]));
      }
      currentFiltered = arr;
      state.glLimit = 120;
      countEl.textContent = `${arr.length.toLocaleString()} of ${gl.length.toLocaleString()} Gurbani word forms`;
      drawRows();
    }

    sortFreq.addEventListener("click", () => {
      state.glSort = "freq";
      sortFreq.classList.add("active");
      sortAlpha.classList.remove("active");
      applyFilter();
    });
    sortAlpha.addEventListener("click", () => {
      state.glSort = "alpha";
      sortAlpha.classList.add("active");
      sortFreq.classList.remove("active");
      applyFilter();
    });
    input.addEventListener("input", applyFilter);
    applyFilter();
  }

  /* Routing */
  function route() {
    const raw = (location.hash || "").replace(/^#/, "");
    if (!raw || raw === "home") {
      renderHome();
      return;
    }
    if (raw === "search") {
      renderSearch();
      return;
    }
    if (raw === "glossary") {
      renderGlossary();
      return;
    }
    const [idPart, qPart] = raw.split("?");
    let bIdx = null;
    if (qPart) {
      const sp = new URLSearchParams(qPart);
      if (sp.has("b")) bIdx = Number(sp.get("b"));
    }
    if (state.meta.chapters.some((c) => c.id === idPart)) {
      renderChapter(idPart, Number.isFinite(bIdx) ? bIdx : null);
    } else {
      renderHome();
    }
  }

  /* Wiring */
  async function init() {
    applyTheme(localStorage.getItem(THEME_KEY) || "light");
    applyPrefs();

    document.querySelectorAll("[data-set-theme]").forEach((b) => {
      b.addEventListener("click", () => applyTheme(b.getAttribute("data-set-theme")));
    });
    document.getElementById("btn-sidebar").addEventListener("click", toggleSidebar);
    document.getElementById("btn-sidebar-close").addEventListener("click", closeMobileSidebar);
    document.getElementById("sidebar-backdrop").addEventListener("click", closeMobileSidebar);

    const dispBtn = document.getElementById("btn-display");
    const dispPanel = document.getElementById("display-panel");
    dispBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const show = dispPanel.hidden;
      dispPanel.hidden = !show;
      dispBtn.setAttribute("aria-expanded", String(show));
    });
    dispPanel.addEventListener("click", (ev) => ev.stopPropagation());

    document.getElementById("opt-inline-gloss").addEventListener("change", (ev) => {
      state.prefs.inlineGloss = ev.target.checked;
      applyPrefs();
    });
    document.getElementById("opt-manmohan").addEventListener("change", (ev) => {
      state.prefs.manmohan = ev.target.checked;
      applyPrefs();
    });
    document.getElementById("opt-citations").addEventListener("change", (ev) => {
      state.prefs.citations = ev.target.checked;
      applyPrefs();
    });
    document.getElementById("font-dec").addEventListener("click", () => {
      state.prefs.scale -= 0.1;
      applyPrefs();
    });
    document.getElementById("font-inc").addEventListener("click", () => {
      state.prefs.scale += 0.1;
      applyPrefs();
    });
    document.getElementById("wp-close").addEventListener("click", hideWordPopover);
    document.getElementById("chapter-filter").addEventListener("input", (ev) => {
      buildSidebar(ev.target.value);
    });

    document.addEventListener("click", (ev) => {
      if (!dispPanel.hidden) {
        dispPanel.hidden = true;
        dispBtn.setAttribute("aria-expanded", "false");
      }
      const pop = document.getElementById("word-popover");
      if (pop && !pop.hidden && !pop.contains(ev.target)) {
        hideWordPopover();
      }
    });

    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        hideWordPopover();
        closeMobileSidebar();
        dispPanel.hidden = true;
        dispBtn.setAttribute("aria-expanded", "false");
        return;
      }
      const tag = (ev.target && ev.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if (ev.key === "/") {
        ev.preventDefault();
        location.hash = "#search";
      } else if (state.currentView === "chapter" && state.meta) {
        const idx = state.meta.chapters.findIndex((c) => c.id === state.currentChapterId);
        if (ev.key === "ArrowLeft" && idx > 0) {
          location.hash = `#${state.meta.chapters[idx - 1].id}`;
        } else if (ev.key === "ArrowRight" && idx >= 0 && idx + 1 < state.meta.chapters.length) {
          location.hash = `#${state.meta.chapters[idx + 1].id}`;
        }
      }
    });

    try {
      await loadMeta();
      buildSidebar("");
      window.addEventListener("hashchange", route);
      route();
      // Warm glossary in background for instant word clicks
      loadGlossary().catch(() => {});
    } catch (err) {
      const root = document.getElementById("view-container");
      root.textContent = "";
      root.appendChild(el("p", { class: "loading", text: `Failed to initialize reader: ${err.message}` }));
    }
  }

  init();
})();
