/* The living website's small script. It is the same file for every visitor and every site.
   It tells the site what was looked at (which page, which service cards), and puts in place what the site answers:
   a line of approved words, the main button, or published content in a different order. It writes words with
   textContent only, never as HTML, and it never reads or sends anything the visitor types. */
(function () {
  "use strict";
  var body = document.body;
  var url = body.getAttribute("data-live");
  if (!url || !window.fetch || !window.JSON) return;
  var page = body.getAttribute("data-page") || "home";
  var stamp = Number(body.getAttribute("data-t")) || 0;
  var key = body.getAttribute("data-k") || "";
  var query = new URLSearchParams(location.search);
  var byId = function (id) { return document.getElementById(id); };
  var all = function (selector) { return Array.prototype.slice.call(document.querySelectorAll(selector)); };

  function send(report, then) {
    report.v = 1; report.page = page; report.t = stamp; report.k = key;
    fetch(url, {
      method: "POST", credentials: "same-origin", keepalive: true,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(report)
    }).then(function (res) { return res.ok ? res.json() : null; })
      .then(function (answer) { if (answer && then) then(answer); })
      .catch(function () { /* the plain page is always a fine answer */ });
  }

  // ---- putting an answer in place

  function showLine(el, change) {
    if (!el) return;
    el.querySelector(".px-text").textContent = change.text || "";
    var go = el.querySelector(".px-go");
    if (change.button && change.href) { go.textContent = change.button; go.setAttribute("href", change.href); go.hidden = false; }
    else go.hidden = true;
    el.setAttribute("data-nudge", change.nudge); el.setAttribute("data-variant", change.variant || "");
    el.hidden = false;
  }

  function move(step) {
    var el = byId(step.el);
    if (!el || !el.parentNode) return;
    if (step.to === "first") { if (el.parentNode.firstElementChild !== el) el.parentNode.insertBefore(el, el.parentNode.firstElementChild); }
    else if (step.after) {
      var ref = byId(step.after);
      if (ref && ref.parentNode && ref.nextElementSibling !== el) ref.parentNode.insertBefore(el, ref.nextSibling);
    }
  }

  function apply(answer, onLoad) {
    if (!answer.live) return;
    var memory = byId("px-memory");
    if (memory) {
      memory.hidden = false;
      byId("px-notice").hidden = !answer.remembered;
      byId("px-forget").hidden = !answer.remembered;
      byId("px-remember").hidden = !!answer.remembered || !!answer.signal || !!answer.ask;
      if (answer.remembered) part("done").hidden = true;
      part("signal").hidden = !answer.signal;
      part("none").hidden = !!answer.remembered || !!answer.signal;
      if (!answer.remembered) part("list").hidden = true;
    }
    var ask = byId("px-ask"); if (ask) ask.hidden = !answer.ask;
    var changes = answer.changes || [], slots = {};
    changes.forEach(function (change) { slots[change.slot] = change; });
    var strip = byId("px-strip"), bar = byId("px-bar"), cta = byId("px-cta");
    if (strip) { if (slots.strip) showLine(strip, slots.strip); else strip.hidden = true; }
    if (bar) { if (slots.bar) showLine(bar, slots.bar); else bar.hidden = true; }
    if (cta) {
      if (!cta.hasAttribute("data-was")) {
        cta.setAttribute("data-was", cta.textContent); cta.setAttribute("data-was-href", cta.getAttribute("href"));
        cta.setAttribute("data-was-hidden", cta.hidden ? "1" : "");
      }
      if (slots.hero_button && slots.hero_button.button) {
        cta.textContent = slots.hero_button.button; cta.setAttribute("href", slots.hero_button.href);
        cta.setAttribute("data-nudge", slots.hero_button.nudge); cta.setAttribute("data-variant", slots.hero_button.variant || "");
        cta.hidden = false;
      } else {
        cta.textContent = cta.getAttribute("data-was"); cta.setAttribute("href", cta.getAttribute("data-was-href"));
        cta.removeAttribute("data-nudge"); cta.hidden = cta.getAttribute("data-was-hidden") === "1";
      }
    }
    all(".px-fact").forEach(function (el) {
      el.textContent = slots.contact ? slots.contact.text : ""; el.hidden = !slots.contact;
    });
    // Content only changes places when the page opens, never under someone who is reading it.
    if (onLoad) changes.forEach(function (change) { if (change.slot === "order") (change.moves || []).forEach(move); });
    var about = answer.about && query.get("about") === answer.about.key ? answer.about : null;
    all("form.contact").forEach(function (form) {
      var field = form.querySelector('input[name="about"]'), note = form.querySelector(".px-about");
      if (field) field.value = about ? about.key : "";
      if (note) { note.textContent = about ? about.note : ""; note.hidden = !about; }
    });
    if (answer.me) fillMemory(answer.me);
  }

  function part(name) { return document.querySelector('#px-memory [data-m="' + name + '"]'); }

  function day(iso) {
    try { return new Date(iso).toLocaleDateString(document.documentElement.lang || undefined, { year: "numeric", month: "long", day: "numeric" }); }
    catch (e) { return iso; }
  }

  function fillMemory(me) {
    part("pages").textContent = (me.pages || []).join(", ") || "–";
    part("offers").textContent = (me.offers || []).join(", ") || "–";
    part("visits").textContent = String(me.visits || 1);
    part("first").textContent = day(me.first);
    part("last").textContent = day(me.last);
    part("wrote").textContent = me.wrote ? day(me.wrote) : "";
    part("wrote").hidden = part("wrote-label").hidden = !me.wrote;
    part("list").hidden = false;
  }

  // ---- telling the site what was looked at

  // Three strengths: a card was on screen for a while (weak: cards in a row are all on screen together), the
  // pointer rested on one card (reading it), a card was clicked or tapped (the clearest).
  var told = {}, lists = { offers: [], read: [], clicked: [] }, timer = null;
  function flush() {
    timer = null;
    if (!lists.offers.length && !lists.read.length && !lists.clicked.length) return;
    var report = { do: "seen", offers: lists.offers, read: lists.read, clicked: lists.clicked };
    lists = { offers: [], read: [], clicked: [] };
    send(report, function (answer) { apply(answer, false); });
  }
  function note(kind, offer) {
    if (!offer || told[kind + ":" + offer]) return;
    told[kind + ":" + offer] = true;
    lists[kind].push(offer);
    if (timer) clearTimeout(timer);
    timer = setTimeout(flush, 700);
  }

  function watch() {
    var cards = all("[data-offer]");
    if (window.IntersectionObserver) {
      var waits = {};
      var observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          var offer = entry.target.getAttribute("data-offer");
          if (entry.isIntersecting && document.visibilityState !== "hidden") {
            if (!waits[offer]) waits[offer] = setTimeout(function () { note("offers", offer); }, 2500);
          } else if (waits[offer]) { clearTimeout(waits[offer]); waits[offer] = null; }
        });
      }, { threshold: 0.6 });
      cards.forEach(function (card) { observer.observe(card); });
    }
    cards.forEach(function (card) {
      var rest = null, offer = card.getAttribute("data-offer");
      card.addEventListener("pointerenter", function (event) {
        if (event.pointerType === "mouse" && !rest) rest = setTimeout(function () { note("read", offer); }, 1500);
      });
      card.addEventListener("pointerleave", function () { if (rest) { clearTimeout(rest); rest = null; } });
    });
    document.addEventListener("click", function (event) {
      var target = event.target;
      var card = target.closest ? target.closest("[data-offer]") : null;
      if (card) note("clicked", card.getAttribute("data-offer"));
      var go = target.closest ? target.closest("[data-nudge] .px-go, a[data-nudge]") : null;
      if (go) {
        var holder = go.hasAttribute("data-nudge") ? go : go.closest("[data-nudge]");
        send({ do: "act", what: "click", nudge: holder.getAttribute("data-nudge"), variant: holder.getAttribute("data-variant") || "" });
      }
      if (target.classList && target.classList.contains("px-x")) {
        var line = target.closest("[data-nudge]");
        if (line) {
          line.hidden = true;
          send({ do: "act", what: "hide", nudge: line.getAttribute("data-nudge"), variant: line.getAttribute("data-variant") || "" });
        }
      }
    });
    window.addEventListener("pagehide", function () { if (timer) { clearTimeout(timer); flush(); } });
  }

  function controls() {
    var yes = byId("px-yes"), no = byId("px-no"), forget = byId("px-forget"), memory = byId("px-memory");
    if (yes) yes.addEventListener("click", function () {
      send({ do: "consent", answer: "yes", about: query.get("about") || "" }, function (answer) { apply(answer, true); });
    });
    if (no) no.addEventListener("click", function () {
      byId("px-ask").hidden = true;
      send({ do: "consent", answer: "no" }, function (answer) { apply(answer, false); });
    });
    if (memory) memory.addEventListener("toggle", function () {
      if (memory.open) send({ do: "me" }, function (answer) { apply(answer, false); });
    });
    var remember = byId("px-remember");
    if (remember) remember.addEventListener("click", function () {
      send({ do: "consent", answer: "yes" }, function (answer) { apply(answer, true); });
    });
    if (forget) forget.addEventListener("click", function () {
      send({ do: "forget" }, function (answer) {
        apply(answer, false);
        part("done").hidden = false; part("none").hidden = true;
      });
    });
  }

  function start() {
    controls();
    watch();
    var source = {}, referrer = "";
    try { referrer = document.referrer ? new URL(document.referrer).host : ""; } catch (e) { referrer = ""; }
    if (referrer && referrer !== location.host) source.ref = referrer;
    ["utm_source", "utm_campaign", "pxc"].forEach(function (name) { if (query.get(name)) source[name] = query.get(name).slice(0, 60); });
    send({ do: "view", about: (query.get("about") || "").slice(0, 80), src: source }, function (answer) { apply(answer, true); });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
