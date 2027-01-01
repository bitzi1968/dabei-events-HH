// dabei · Kultur in Hamburg
// Reines Frontend ohne Build-Schritt. Profil, Bewertungen und Merkliste liegen im localStorage.

import { initKino, zeigeKino } from "./kino.js?v=1";

const CAT_LABEL = { musik: "Musik", buehne: "Bühne", vortrag: "Vortrag & Lesung", comedy: "Comedy", party: "Party", sport: "Sport", ausstellung: "Ausstellung" };
const SIZE_LABEL = { gross: "großes Haus", mittel: "Club", klein: "kleine Bühne" };
const DAYS = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
const ALL_TAGS = ["klassik", "oper", "ballett", "tanz", "jazz", "neue musik", "chor", "weltmusik", "rock", "metal", "punk",
  "indie", "pop", "singer-songwriter", "folk", "elektronisch", "hiphop", "soul/funk", "blues", "schlager", "musical",
  "theater", "kabarett", "comedy", "lesung", "vortrag", "diskussion", "wissenschaft", "politik", "kinder", "party", "festival",
  "malerei", "fotografie", "design", "skulptur", "gegenwartskunst", "geschichte"];
const STOP = new Set(("und oder der die das den dem des ein eine einer mit von für fur auf aus bei im in am an zu zum zur " +
  "the and of with feat live tour konzert abend special guest guests support plus vs hamburg 2025 2026 2027 2028").split(" "));
const PAGE = 150;

const STORE_KEY = "dabei.profile.v1";
const VISIT_KEY = "dabei.lastVisit";
const MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
let prevVisit = null;
try { prevVisit = localStorage.getItem(VISIT_KEY); localStorage.setItem(VISIT_KEY, new Date().toISOString()); } catch { /* egal */ }
const state = {
  data: null, venues: {}, range: "week", date: null, cat: "all", q: "", size: "", sort: "date",
  lastminute: false, shown: PAGE,
  exh: "running", // Ausstellungen: running | ending | soon
  profile: loadProfile(),
};

function loadProfile() {
  const base = { name: "Andreas", cats: {}, tags: {}, venues: {}, artists: "", block: "", learned: {}, ratings: {}, saved: {}, kinos: {} };
  try { return Object.assign(base, JSON.parse(localStorage.getItem(STORE_KEY) || "{}")); } catch { return base; }
}
function saveProfile() { localStorage.setItem(STORE_KEY, JSON.stringify(state.profile)); }

// ---------- Datum & Zeiträume ----------
const startOfDay = (d) => { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; };
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };

function rangeBounds() {
  const now = new Date();
  const today = startOfDay(now);
  const earliest = new Date(now.getTime() - 3 * 3600e3); // laufende Abende noch zeigen
  if (state.lastminute) return [earliest, addDays(today, 2)];
  switch (state.range) {
    case "today": return [earliest, addDays(today, 1)];
    case "week": { const dow = today.getDay(); const toSun = dow === 0 ? 0 : 7 - dow; return [earliest, addDays(today, toSun + 1)]; }
    case "weekend": {
      const dow = today.getDay();
      if (dow === 5 || dow === 6 || dow === 0) return [earliest, addDays(today, (7 - dow) % 7 + 1)];
      const fri = addDays(today, 5 - dow);
      return [fri, addDays(fri, 3)];
    }
    case "4weeks": return [earliest, addDays(today, 29)];
    case "long": return [addDays(today, 29), new Date(8640000000000000)];
    case "month": {
      const [y, m] = state.month.split("-").map(Number);
      const a = new Date(y, m - 1, 1), b = new Date(y, m, 1);
      return [a < earliest ? earliest : a, b];
    }
    case "all": return [earliest, new Date(8640000000000000)];
    case "date": { const d = startOfDay(new Date(state.date + "T00:00")); return [d < earliest ? earliest : d, addDays(d, 1)]; }
  }
  return [earliest, new Date(8640000000000000)];
}

// ---------- Ausstellungen (Laufzeit statt Termin) ----------
const ENDING_DAYS = 42;
const isExh = (ev) => ev.category === "ausstellung";
const exhRunning = (ev) => new Date(ev.start) <= new Date();
const daysLeft = (ev) => Math.round((startOfDay(ev.end) - startOfDay(new Date())) / 864e5);
const exhEnding = (ev) => !!ev.end && exhRunning(ev) && daysLeft(ev) <= ENDING_DAYS;
// Der Tag, auf den es ankommt: bei laufenden Ausstellungen das Ende, sonst der Beginn
const keyDate = (ev) => (isExh(ev) && ev.end && exhRunning(ev) ? ev.end : ev.start);
const openEnd = (ev) => isExh(ev) && !ev.end && exhRunning(ev); // läuft, Ende nicht bekannt
const byKeyDate = (a, b) => openEnd(a) - openEnd(b) || new Date(keyDate(a)) - new Date(keyDate(b));
const longDate = (d) => new Date(d).toLocaleDateString("de-DE", { day: "numeric", month: "long", year: "numeric" });
function exhMatches(ev) {
  if (ev.end && new Date(ev.end) < new Date()) return false;
  if (state.exh === "soon") return !exhRunning(ev);
  return state.exh === "ending" ? exhEnding(ev) : exhRunning(ev);
}

// ---------- Geschmack ----------
const words = (s) => (s || "").toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "")
  .split(/[^a-z0-9äöüß]+/).filter((w) => w.length > 3 && !STOP.has(w) && !/^\d+$/.test(w));
const keywordList = (s) => (s || "").split(/[,\n;]+/).map((x) => x.trim().toLowerCase()).filter(Boolean);

function eventText(ev) {
  return [ev.title, ev.subtitle, ev.description, (ev.performers || []).join(" ")].join(" ").toLowerCase();
}

function score(ev) {
  const p = state.profile;
  const text = eventText(ev);
  let s = 0;
  const why = [];
  for (const k of keywordList(p.block)) if (text.includes(k)) return { s: -100, why: ["blockiert: " + k] };
  const rating = p.ratings[ev.id];
  if (rating === -1) return { s: -100, why: ["abgelehnt"] };
  if (rating === 1) { s += 6; why.push("von dir gemocht"); }
  s += 3 * (p.cats[ev.category] || 0);
  for (const t of ev.tags) {
    const v = p.tags[t] || 0;
    if (v) { s += 2.5 * v; if (v > 0) why.push(t); }
    s += 0.7 * (p.learned["tag:" + t] || 0);
  }
  const vp = p.venues[ev.venue] || 0;
  if (vp) { s += 2 * vp; if (vp > 0) why.push(state.venues[ev.venue]?.name || ev.venue); }
  s += 0.5 * (p.learned["venue:" + ev.venue] || 0);
  s += 0.4 * (p.learned["cat:" + ev.category] || 0);
  for (const k of keywordList(p.artists)) if (text.includes(k)) { s += 5; why.push(k); }
  for (const w of new Set(words(ev.title))) s += 0.6 * (p.learned["word:" + w] || 0);
  return { s, why };
}

function learn(ev, delta) {
  const L = state.profile.learned;
  const bump = (k, d) => { L[k] = Math.max(-5, Math.min(8, (L[k] || 0) + d)); if (L[k] === 0) delete L[k]; };
  ev.tags.forEach((t) => bump("tag:" + t, delta));
  bump("venue:" + ev.venue, delta);
  bump("cat:" + ev.category, delta * 0.5);
  new Set(words(ev.title)).forEach((w) => bump("word:" + w, delta));
}

function rate(ev, value) {
  const p = state.profile;
  const old = p.ratings[ev.id] || 0;
  if (old) learn(ev, -old); // alte Bewertung zurücknehmen
  if (old === value) delete p.ratings[ev.id];
  else { p.ratings[ev.id] = value; learn(ev, value); }
  saveProfile();
  render();
}

const isFav = (id) => (state.profile.venues[id] || 0) > 0;
function toggleFav(id) {
  if (isFav(id)) delete state.profile.venues[id]; else state.profile.venues[id] = 1;
  saveProfile();
  render();
  if (document.getElementById("view-sources").classList.contains("active")) renderSources();
}

function toggleSave(ev) {
  const s = state.profile.saved;
  if (s[ev.id]) delete s[ev.id]; else s[ev.id] = ev;
  saveProfile();
  render();
}

// ---------- Highlights, Neuheiten, Vorverkauf ----------
const BIG_VENUE = /arena|halle|stadion|stadtpark|park|elbphilharmonie|laeisz|oper/i;
function highlight(ev) {
  const venue = state.venues[ev.venue] || {};
  let h = 0;
  if (venue.size === "gross") h += 3;
  if (!venue.size && BIG_VENUE.test(venue.name || "")) h += 3;
  if (/premiere|uraufführung|weltpremiere|einzige|exklusiv|jubiläum|abschiedstour|farewell/i.test(ev.title + " " + (ev.description || ""))) h += 2;
  if (ev.sold_out) h += 1.5;
  if (ev.image) h += 0.5;
  const price = parseFloat((ev.price || "").replace(/[^0-9,]/g, "").replace(",", "."));
  if (price >= 60) h += 1.5;
  if (isFav(ev.venue)) h += 2;
  const sc = score(ev).s;
  if (sc <= -100) return -100;
  return h + 0.6 * sc;
}
function isNew(ev, days = 30) {
  const base = state.data.baseline || "";
  if (!ev.first_seen || ev.first_seen <= base) return false;
  return (Date.now() - new Date(ev.first_seen + "T00:00")) / 864e5 <= days;
}
const isNewSinceVisit = (ev) => isNew(ev) && (!prevVisit || ev.first_seen >= prevVisit.slice(0, 10));
function onsaleInfo(ev) {
  const now = Date.now();
  const pre = ev.presale && new Date(ev.presale) > now ? new Date(ev.presale) : null;
  const pub = ev.onsale && new Date(ev.onsale) > now ? new Date(ev.onsale) : null;
  const fmt = (d) => d.toLocaleDateString("de-DE", { day: "numeric", month: "numeric" }) + (d.getHours() ? `, ${d.getHours()} Uhr` : "");
  if (pre) return { soon: pre, text: `Vorverkauf ab ${fmt(pre)} (Presale)` };
  if (pub) return { soon: pub, text: `Vorverkauf ab ${fmt(pub)}` };
  return null;
}
const upcoming = () => state.data.events.filter((e) => openEnd(e) && !e.cancelled || new Date(e.end || e.start) >= new Date(Date.now() - 3 * 3600e3) && !e.cancelled);

// ---------- Restkarten ----------
const ABENDKASSE = { buehne: "Theater geben oft ab etwa einer Stunde vor Beginn zurückgegebene Karten an der Abendkasse ab.",
  musik: "Bei Konzerten öffnet die Abendkasse meist mit dem Einlass, sofern es Restkarten gibt.",
  sport: "Bei Heimspielen gibt es oft eine offizielle Ticketbörse des Vereins.",
  comedy: "Kleine Bühnen halten häufig Restkarten für die Abendkasse zurück." };
function resaleOptions(ev) {
  const venue = state.venues[ev.venue] || {};
  const q = encodeURIComponent(ev.title.slice(0, 80));
  const opts = [];
  if (venue.resale) opts.push({ label: `Ticketbörse von ${venue.name}`, href: venue.resale, note: "Offizieller Weiterverkauf, Originalpreis" });
  opts.push({ label: "Abendkasse", href: venue.url, note: ABENDKASSE[ev.category] || "Am Veranstaltungstag direkt beim Veranstalter nachfragen." });
  if (["musik", "party", "comedy", "sport"].includes(ev.category))
    opts.push({ label: "TicketSwap", href: `https://www.ticketswap.de/search?query=${q}`, note: "Fan-zu-Fan, Preis gedeckelt" });
  opts.push({ label: "fanSALE", href: "https://www.fansale.de/", note: "Offizieller Zweitmarkt von Eventim" });
  return opts;
}

function openWanted(ev) {
  const venue = state.venues[ev.venue] || {};
  document.getElementById("sheet-ev").textContent = `${ev.title} · ${venue.name || ""} · ${fmtDate(ev).day} ${fmtDate(ev).date}`;
  const ul = document.getElementById("sheet-list"); ul.replaceChildren();
  for (const o of resaleOptions(ev)) {
    const li = document.createElement("li");
    const a = document.createElement("a"); a.href = o.href; a.target = "_blank"; a.rel = "noopener"; a.textContent = o.label;
    const n = document.createElement("span"); n.textContent = o.note;
    li.append(a, n); ul.append(li);
  }
  document.getElementById("sheet").hidden = false;
}

let toastTimer;
function toast(text, undo) {
  const t = document.getElementById("toast");
  document.getElementById("toast-text").textContent = text;
  document.getElementById("toast-undo").onclick = () => { undo(); t.hidden = true; };
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 5000);
}

// ---------- Filtern & Rendern ----------
function filtered() {
  const [from, to] = rangeBounds();
  const q = state.q.trim().toLowerCase();
  const out = [];
  const exhMode = state.cat === "ausstellung";
  // In der Terminliste stören monatelange Laufzeiten. Dort erscheinen Ausstellungen nur, wenn man gezielt sucht.
  const withExh = !state.lastminute && (q || state.size === "fav" || state.onlyNew);
  for (const ev of state.data.events) {
    const start = new Date(ev.start);
    const end = ev.end ? new Date(ev.end) : null;
    const inRange = exhMode ? isExh(ev) && exhMatches(ev)
      : isExh(ev) ? withExh && start < to && (state.range === "long" ? start >= from : !end || end >= from)
      : (start >= from && start < to) || (end && start < to && end >= from && (end - start) < 45 * 864e5 && state.range !== "long");
    if (!inRange) continue;
    if (state.cat !== "all" && ev.category !== state.cat) continue;
    const venue = state.venues[ev.venue] || {};
    if (state.size === "fav") { if (!isFav(ev.venue)) continue; }
    else if (state.size && venue.size !== state.size) continue;
    if (q && !(eventText(ev) + " " + (venue.name || "").toLowerCase() + " " + ev.tags.join(" ")).includes(q)) continue;
    const sc = score(ev);
    if (sc.s <= -100) continue;
    if (state.onlyNew && !isNew(ev)) continue;
    if (state.lastminute && (ev.sold_out || ev.cancelled)) continue;
    out.push({ ev, sc });
  }
  if (exhMode) out.sort((a, b) => byKeyDate(a.ev, b.ev));
  else out.sort((a, b) => isExh(a.ev) - isExh(b.ev)); // Ausstellungen hinter die Termine
  if (state.sort === "match") {
    // Zeitnahe Termine leicht bevorzugen, damit "Passt zu mir" nicht nur Langfristiges zeigt
    const now = Date.now();
    out.sort((a, b) => {
      const days = (ev) => openEnd(ev) ? 365 : (new Date(keyDate(ev)) - now) / 864e5;
      const da = days(a.ev), db = days(b.ev);
      return (b.sc.s - 0.02 * db) - (a.sc.s - 0.02 * da) || a.ev.start.localeCompare(b.ev.start);
    });
  }
  return out;
}

function fmtDate(ev) {
  const d = new Date(keyDate(ev));
  if (openEnd(ev)) return { day: "Ende", date: "offen", time: "" };
  if (isExh(ev)) {
    const year = d.getFullYear();
    return { day: exhRunning(ev) ? "bis" : "ab", date: `${d.getDate()}.${d.getMonth() + 1}.`, time: year === new Date().getFullYear() ? "" : String(year) };
  }
  return {
    day: DAYS[d.getDay()],
    date: `${d.getDate()}.${d.getMonth() + 1}.`,
    time: ev.has_time ? d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) : "",
  };
}

function eventCard(ev, sc) {
  const node = document.getElementById("tpl-event").content.firstElementChild.cloneNode(true);
  const venue = state.venues[ev.venue] || { name: ev.venue };
  const f = fmtDate(ev);
  node.querySelector(".day").textContent = f.day;
  node.querySelector(".date").textContent = f.date;
  node.querySelector(".time").textContent = f.time;
  node.querySelector(".cat").textContent = CAT_LABEL[ev.category] || ev.category;
  node.querySelector(".venue").textContent = venue.name;
  node.querySelector(".district").textContent = venue.district || "";
  const fav = node.querySelector(".fav");
  fav.textContent = isFav(ev.venue) ? "★" : "☆";
  fav.classList.toggle("on", isFav(ev.venue));
  fav.onclick = () => toggleFav(ev.venue);
  const flags = node.querySelector(".flags");
  if (ev.cancelled) flags.insertAdjacentHTML("beforeend", '<span class="cancel">abgesagt</span>');
  if (ev.sold_out) flags.insertAdjacentHTML("beforeend", '<span class="sold">ausverkauft</span>');
  if (isExh(ev) && exhEnding(ev)) {
    const n = daysLeft(ev), x = document.createElement("span");
    x.className = "ending"; x.textContent = n <= 0 ? "letzter Tag" : n === 1 ? "noch 1 Tag" : `noch ${n} Tage`; flags.append(x);
  }
  if (venue.size === "klein" && !isExh(ev)) flags.insertAdjacentHTML("beforeend", '<span class="small">kleine Bühne</span>');
  if (isNew(ev)) flags.insertAdjacentHTML("beforeend", '<span class="new">neu</span>');
  const os = onsaleInfo(ev);
  if (os) { const x = document.createElement("span"); x.className = "onsale"; x.textContent = os.text; flags.append(x); }
  const a = node.querySelector(".title a");
  a.textContent = ev.title;
  a.href = ev.url;
  node.querySelector(".desc").textContent = ev.subtitle || (!isExh(ev) ? ev.description || ""
    : ev.start_known === false ? `Läuft bis ${longDate(ev.end)}` : ev.end ? `${longDate(ev.start)} bis ${longDate(ev.end)}` : `Ab ${longDate(ev.start)}, Ende offen`);
  const tags = node.querySelector(".tags");
  ev.tags.slice(0, 5).forEach((t) => { const s = document.createElement("span"); s.textContent = t; tags.append(s); });
  if (ev.price) { const s = document.createElement("span"); s.textContent = ev.price; tags.append(s); }

  const r = state.profile.ratings[ev.id];
  const like = node.querySelector(".like"), dislike = node.querySelector(".dislike"), save = node.querySelector(".save");
  like.classList.toggle("on", r === 1);
  dislike.classList.toggle("on", r === -1);
  save.classList.toggle("on", !!state.profile.saved[ev.id]);
  save.textContent = state.profile.saved[ev.id] ? "Gemerkt" : "Merken";
  like.onclick = () => rate(ev, 1);
  dislike.onclick = () => {
    const was = state.profile.ratings[ev.id] === -1;
    rate(ev, -1);
    if (!was) toast("Ausgeblendet. Die App merkt sich das für ähnliche Vorschläge.", () => rate(ev, -1));
  };
  save.onclick = () => toggleSave(ev);
  const tix = node.querySelector(".tickets");
  tix.href = ev.ticket_url || ev.url;
  if (isExh(ev) && !ev.ticket_url) tix.textContent = "Ansehen";
  if (ev.sold_out) {
    tix.hidden = true;
    const w = node.querySelector(".wanted");
    w.hidden = false;
    w.onclick = () => openWanted(ev);
  }
  if (sc) {
    if (sc.s >= 4) node.querySelector(".match").textContent = "passt gut" + (sc.why.length ? ": " + sc.why.slice(0, 2).join(", ") : "");
    else if (sc.s >= 2) node.querySelector(".match").textContent = "könnte passen";
  }
  return node;
}

function renderDiscover() {
  const list = document.getElementById("list");
  list.replaceChildren();
  const items = filtered();
  const venuesWithHits = new Set(items.map((i) => i.ev.venue)).size;
  document.getElementById("summary").textContent = (state.onlyNew ? "Neu angekündigt · " : "") +
    (state.cat === "ausstellung" ? `${items.length} ${items.length === 1 ? "Ausstellung" : "Ausstellungen"} an ${venuesWithHits} ${venuesWithHits === 1 ? "Ort" : "Orten"}`
      : `${items.length} Veranstaltungen an ${venuesWithHits} Orten`) + (state.data.generated ? ` · Stand ${new Date(state.data.generated).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })}` : "");
  if (!items.length && state.cat === "ausstellung") {
    list.innerHTML = '<div class="empty"></div>';
    list.firstChild.textContent = { soon: "Gerade sind keine kommenden Ausstellungen eingetragen.",
      ending: "In den nächsten sechs Wochen endet keine passende Ausstellung." }[state.exh] || "Keine passende Ausstellung gefunden.";
    return;
  }
  if (!items.length) {
    list.innerHTML = '<div class="empty">Nichts gefunden. Probier einen anderen Zeitraum oder eine andere Kategorie.</div>';
    return;
  }
  const frag = document.createDocumentFragment();
  let lastDay = null;
  items.slice(0, state.shown).forEach(({ ev, sc }) => {
    const card = eventCard(ev, sc);
    const day = ev.start.slice(0, 10);
    // doppelter Abstand zum Vortag (nur bei Sortierung nach Datum sinnvoll)
    if (state.sort === "date" && lastDay && day !== lastDay && !isExh(ev)) card.classList.add("new-day");
    lastDay = day;
    frag.append(card);
  });
  list.append(frag);
  if (items.length > state.shown) {
    const more = document.createElement("button");
    more.className = "btn ghost"; more.textContent = `Weitere ${Math.min(PAGE, items.length - state.shown)} anzeigen`;
    more.onclick = () => { state.shown += PAGE; renderDiscover(); };
    list.append(more);
  }
}

function renderSaved() {
  const saved = Object.values(state.profile.saved).sort(byKeyDate);
  const badge = document.getElementById("saved-count");
  badge.hidden = !saved.length; badge.textContent = saved.length;
  const list = document.getElementById("saved-list");
  list.replaceChildren();
  if (!saved.length) { list.innerHTML = '<div class="empty">Noch nichts gemerkt. Tippe „Merken“ bei einer Veranstaltung.</div>'; return; }
  let lastDay = null;
  saved.forEach((ev) => {
    const card = eventCard(ev, score(ev));
    const day = keyDate(ev).slice(0, 10);
    if (lastDay && day !== lastDay) card.classList.add("new-day");
    lastDay = day;
    list.append(card);
  });
}

function triChips(container, entries, store) {
  container.replaceChildren();
  for (const [key, label] of entries) {
    const b = document.createElement("button");
    const v = store[key] || 0;
    b.textContent = label;
    if (v > 0) b.className = "like"; else if (v < 0) b.className = "dislike";
    b.onclick = () => {
      const next = v === 0 ? 1 : v === 1 ? -1 : 0;
      if (next) store[key] = next; else delete store[key];
      saveProfile(); renderProfile();
    };
    container.append(b);
  }
}

function renderProfile() {
  const p = state.profile;
  triChips(document.getElementById("pref-cats"), Object.entries(CAT_LABEL), p.cats);
  triChips(document.getElementById("pref-tags"), ALL_TAGS.map((t) => [t, t]), p.tags);
  const vs = Object.values(state.venues).sort((a, b) => a.name.localeCompare(b.name, "de"));
  triChips(document.getElementById("pref-venues"), vs.map((v) => [v.id, v.name]), p.venues);
  document.getElementById("pref-name").value = p.name || "";
  document.getElementById("pref-artists").value = p.artists;
  document.getElementById("pref-block").value = p.block;
  const learned = Object.entries(p.learned).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).slice(0, 40);
  const box = document.getElementById("learned");
  box.replaceChildren();
  if (!learned.length) box.innerHTML = '<span>Noch nichts. Bewerte ein paar Veranstaltungen mit 👍 oder 👎.</span>';
  for (const [k, v] of learned) {
    const [kind, name] = k.split(":");
    const s = document.createElement("span");
    s.className = v > 0 ? "pos" : "neg";
    s.textContent = `${v > 0 ? "+" : ""}${Math.round(v * 10) / 10} ${kind === "venue" ? state.venues[name]?.name || name : name}`;
    box.append(s);
  }
}

async function renderSources() {
  const box = document.getElementById("sources");
  let status = null;
  try { status = await (await fetch("data/status.json", { cache: "no-cache" })).json(); } catch { /* noch keine Daten */ }
  const byVenue = Object.fromEntries((status?.venues || []).map((s) => [s.venue, s]));
  document.getElementById("sources-info").textContent =
    `${Object.keys(state.venues).length} Orte werden täglich abgefragt` + (status ? `, zuletzt ${new Date(status.generated).toLocaleString("de-DE")}.` : ".");
  box.replaceChildren();
  for (const v of Object.values(state.venues).sort((a, b) => a.name.localeCompare(b.name, "de"))) {
    const s = byVenue[v.id];
    const row = document.createElement("div");
    row.className = "card src" + (!s || !s.count ? " bad" : "");
    row.innerHTML = `<button class="star" title="Lieblingsort"></button><div><a class="n" target="_blank" rel="noopener"></a><div class="m"></div></div><div class="m"></div><div class="n"></div>`;
    const star = row.querySelector(".star");
    star.textContent = isFav(v.id) ? "★" : "☆";
    star.classList.toggle("on", isFav(v.id));
    star.onclick = () => toggleFav(v.id);
    const a = row.querySelector("a"); a.href = v.url; a.textContent = v.name;
    row.querySelector(".m").textContent = `${(v.categories || []).includes("ausstellung") ? "Museum & Ausstellungen" : SIZE_LABEL[v.size] || ""} · ${v.district || ""}`;
    row.children[2].textContent = s ? (s.error ? "Fehler" : s.kept_previous ? "alte Daten" : s.count ? "aktiv" : "noch kein Parser") : "–";
    row.children[3].textContent = s ? s.count : "–";
    box.append(row);
  }
}

function render() {
  renderDiscover();
  renderSaved();
  if (document.getElementById("view-home").classList.contains("active")) renderHome();
  if (document.getElementById("view-profile").classList.contains("active")) renderProfile();
}

// ---------- Startseite ----------
function miniRow(ev) {
  const li = document.createElement("li");
  const d = new Date(ev.start);
  const t = document.createElement("span"); t.className = "t";
  t.textContent = ev.has_time ? d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) : DAYS[d.getDay()];
  const body = document.createElement("a"); body.href = ev.url; body.target = "_blank"; body.rel = "noopener";
  const b = document.createElement("b"); b.textContent = ev.title;
  const v = document.createElement("span"); v.textContent = (state.venues[ev.venue] || {}).name || "";
  body.append(b, v); li.append(t, body);
  return li;
}

function topBy(list, n, fn) {
  return list.map((e) => [fn(e), e]).filter(([s]) => s > -100).sort((a, b) => b[0] - a[0]).slice(0, n).map(([, e]) => e);
}

function inRange(ev, [a, b]) { const s = new Date(ev.start); return s >= a && s < b; }

let surprisePool = [];
function renderSurprise() {
  const box = document.getElementById("surprise");
  box.replaceChildren();
  if (!surprisePool.length) {
    const [a] = rangeFor("4weeks");
    const evs = upcoming().filter((e) => !isExh(e) && new Date(e.start) >= a && new Date(e.start) < addDays(new Date(), 29));
    surprisePool = topBy(evs, 25, (e) => score(e).s + highlight(e) * 0.3 + Math.random() * 3);
  }
  const ev = surprisePool.shift();
  if (ev) box.append(eventCard(ev, score(ev)));
  else box.innerHTML = '<p class="sub">Noch keine Daten.</p>';
}

function rangeFor(r) {
  const keep = [state.range, state.lastminute];
  state.range = r; state.lastminute = false;
  const x = rangeBounds();
  [state.range, state.lastminute] = keep;
  return x;
}

function fillMini(id, events, emptyText, withBuy = false) {
  const ol = document.getElementById(id); ol.replaceChildren();
  for (const e of events) {
    const li = miniRow(e);
    const d = new Date(keyDate(e)), today = new Date();
    if (isExh(e)) li.querySelector(".t").textContent = `${fmtDate(e).day} ${fmtDate(e).date}`;
    else if (d.toDateString() !== today.toDateString()) {
      li.querySelector(".t").textContent = d.toDateString() === addDays(today, 1).toDateString() ? "morgen"
        : `${DAYS[d.getDay()]} ${d.getDate()}.${d.getMonth() + 1}.`;
    }
    if (withBuy) {
      const a = document.createElement("a"); a.className = "buy"; a.href = e.ticket_url || e.url; a.target = "_blank"; a.rel = "noopener"; a.textContent = "Tickets";
      li.append(a);
    }
    ol.append(li);
  }
  if (!events.length) ol.innerHTML = `<li class="empty-mini"></li>`, ol.firstChild.textContent = emptyText;
}

function pickTop(list, n, fn) {
  const seen = new Set();
  return topBy(list, n * 6, fn).filter((e) => !seen.has(e.title) && seen.add(e.title)).slice(0, n);
}

function renderHome() {
  const name = (state.profile.name || "").trim();
  document.getElementById("hero-hi").textContent = name ? `Hallo ${name},` : "Hallo,";
  const all = upcoming();
  const up = all.filter((e) => !isExh(e));
  const today = up.filter((e) => inRange(e, rangeFor("today")));
  const weekend = up.filter((e) => inRange(e, rangeFor("weekend")));
  const fresh = all.filter((e) => isNew(e));
  document.getElementById("hero-stats").textContent =
    `Heute ${today.length} Veranstaltungen in ${state.data.city || "Hamburg"}` + (fresh.length ? ` · ${fresh.length} neu angekündigt` : "");
  const taste = (e) => score(e).s + highlight(e) * 0.4;
  const tonight = today.filter((e) => !e.has_time || new Date(e.start).getHours() >= 17 || new Date(e.start) > new Date());
  fillMini("tonight-list", pickTop(tonight, 3, taste).sort((a, b) => a.start.localeCompare(b.start)), "Heute ist nichts mehr eingetragen.");
  const soonAvail = up.filter((e) => inRange(e, [new Date(Date.now() - 3600e3), addDays(startOfDay(new Date()), 2)]) && !e.sold_out && (e.ticket_url || e.price));
  fillMini("tickets-list", pickTop(soonAvail, 3, taste).sort((a, b) => a.start.localeCompare(b.start)), "Gerade keine freien Karten mit Ticket-Link bekannt.", true);
  fillMini("weekend-list", pickTop(weekend, 3, taste).sort((a, b) => a.start.localeCompare(b.start)), "Fürs Wochenende ist noch nichts eingetragen.");
  const ending = all.filter((e) => isExh(e) && exhEnding(e) && score(e).s > -100).sort(byKeyDate).slice(0, 3);
  document.getElementById("tile-ending").hidden = !ending.length;
  fillMini("ending-list", ending, "");
  fillMini("new-list", pickTop(fresh, 3, highlight), "Ab dem nächsten täglichen Abruf erscheinen hier neue Ankündigungen.");
  if (!document.getElementById("surprise").children.length) renderSurprise();
}

function setCat(cat, exh = "running") {
  state.cat = cat;
  const exhMode = cat === "ausstellung";
  if (exhMode) { state.exh = exh; state.lastminute = false; document.getElementById("lastminute").checked = false; }
  document.querySelectorAll("#cat-chips button").forEach((x) => x.classList.toggle("on", x.dataset.cat === cat));
  document.querySelectorAll("#exh-chips button").forEach((x) => x.classList.toggle("on", x.dataset.exh === state.exh));
  document.getElementById("exh-chips").hidden = !exhMode;
  document.querySelector('#exh-chips [data-exh="soon"]').hidden = !state.data?.events.some((e) => isExh(e) && !exhRunning(e));
  // gewählte Kategorie in den sichtbaren Bereich der Leiste holen
  requestAnimationFrame(() => {
    const row = document.getElementById("cat-chips"), on = row.querySelector(".on");
    if (on) row.scrollLeft = on.offsetLeft - row.offsetLeft - (row.clientWidth - on.offsetWidth) / 2;
  });
  document.getElementById("range-chips").hidden = exhMode;
  document.getElementById("lastminute").closest(".row").hidden = exhMode;
}

function syncRangeChips() {
  document.querySelectorAll("#range-chips button").forEach((x) => x.classList.toggle("on", x.dataset.range === state.range));
  document.getElementById("date-pick").parentElement.classList.toggle("on", state.range === "date");
}

function renderAbout() {
  const g = state.data.generated ? new Date(state.data.generated).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" }) : "–";
  document.getElementById("about-stand").textContent =
    `${state.data.events.length} Veranstaltungen aus ${Object.keys(state.venues).length} Quellen · zuletzt aktualisiert ${g}`;
}

function show(view) {
  document.getElementById("menu").hidden = true;
  document.getElementById("menu-btn").setAttribute("aria-expanded", "false");
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x.dataset.view === view));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + view));
  if (view === "home") renderHome();
  if (view === "about") renderAbout();
  if (view === "profile") renderProfile();
  if (view === "sources") renderSources();
  if (view === "saved") renderSaved();
  if (view === "kino") zeigeKino();
  window.scrollTo(0, 0);
}

function go(target) {
  state.lastminute = target === "lastminute";
  document.getElementById("lastminute").checked = state.lastminute;
  state.onlyNew = target === "new";
  setCat(target === "ending" ? "ausstellung" : "all", "ending");
  state.range = { today: "today", lastminute: "today", weekend: "weekend", all: "4weeks", new: "all" }[target] || "week";
  state.sort = "date"; document.getElementById("sort").value = "date";
  syncRangeChips();
  state.shown = PAGE;
  show("discover");
  renderDiscover();
}

// ---------- Bedienelemente ----------
function bind() {
  document.querySelectorAll(".tab").forEach((t) => t.onclick = () => show(t.dataset.view));
  document.querySelectorAll("[data-go]").forEach((b) => b.onclick = () => go(b.dataset.go));
  document.querySelectorAll("[data-cat-go]").forEach((b) => b.onclick = () => {
    setCat(b.dataset.catGo); state.range = "4weeks"; state.shown = PAGE; state.onlyNew = false; state.lastminute = false;
    document.getElementById("lastminute").checked = false;
    syncRangeChips(); show("discover"); renderDiscover();
  });
  initKino(() => state.profile, saveProfile);
  document.querySelectorAll("[data-kino]").forEach((b) => b.onclick = () => {
    show("kino"); zeigeKino({ tag: b.dataset.kino, zeit: b.dataset.zeit || "all" });
  });
  document.getElementById("shuffle").onclick = renderSurprise;
  const menu = document.getElementById("menu"), menuBtn = document.getElementById("menu-btn");
  menuBtn.onclick = (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; menuBtn.setAttribute("aria-expanded", String(!menu.hidden)); };
  menu.querySelectorAll("button").forEach((b) => b.onclick = () => show(b.dataset.view));
  document.addEventListener("click", (e) => { if (!menu.hidden && !menu.contains(e.target)) menu.hidden = true; });
  document.getElementById("sheet-close").onclick = () => { document.getElementById("sheet").hidden = true; };
  document.getElementById("sheet").onclick = (e) => { if (e.target.id === "sheet") e.target.hidden = true; };
  document.getElementById("pref-name").onchange = (e) => { state.profile.name = e.target.value.trim(); saveProfile(); };
  const rangeChips = document.querySelectorAll("#range-chips button");
  const datePick = document.getElementById("date-pick");
  rangeChips.forEach((b) => b.onclick = () => {
    state.range = b.dataset.range; state.shown = PAGE; datePick.value = ""; state.onlyNew = false;
    rangeChips.forEach((x) => x.classList.toggle("on", x === b));
    datePick.parentElement.classList.remove("on");
    renderDiscover();
  });
  datePick.onchange = () => {
    if (!datePick.value) return;
    state.range = "date"; state.date = datePick.value; state.shown = PAGE;
    rangeChips.forEach((x) => x.classList.remove("on"));
    datePick.parentElement.classList.add("on");
    renderDiscover();
  };
  document.querySelectorAll("#cat-chips button").forEach((b) => b.onclick = () => {
    setCat(b.dataset.cat); state.shown = PAGE; state.onlyNew = false;
    renderDiscover();
  });
  document.querySelectorAll("#exh-chips button").forEach((b) => b.onclick = () => {
    setCat("ausstellung", b.dataset.exh); state.shown = PAGE;
    renderDiscover();
  });
  let t;
  document.getElementById("q").oninput = (e) => { clearTimeout(t); t = setTimeout(() => { state.q = e.target.value; state.shown = PAGE; renderDiscover(); }, 150); };
  document.getElementById("size").onchange = (e) => { state.size = e.target.value; renderDiscover(); };
  document.getElementById("sort").onchange = (e) => { state.sort = e.target.value; renderDiscover(); };
  document.getElementById("lastminute").onchange = (e) => { state.lastminute = e.target.checked; renderDiscover(); };
  document.getElementById("pref-artists").onchange = (e) => { state.profile.artists = e.target.value; saveProfile(); renderDiscover(); };
  document.getElementById("pref-block").onchange = (e) => { state.profile.block = e.target.value; saveProfile(); renderDiscover(); };
  document.getElementById("export").onclick = () => {
    const blob = new Blob([JSON.stringify(state.profile, null, 2)], { type: "application/json" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "dabei-profil.json"; a.click();
  };
  document.getElementById("import").onchange = async (e) => {
    const file = e.target.files[0]; if (!file) return;
    try { state.profile = Object.assign(loadProfile(), JSON.parse(await file.text())); saveProfile(); render(); renderProfile(); }
    catch { alert("Datei konnte nicht gelesen werden."); }
  };
  document.getElementById("reset").onclick = () => {
    if (!confirm("Profil, Bewertungen und Merkliste wirklich löschen?")) return;
    localStorage.removeItem(STORE_KEY); state.profile = loadProfile(); render(); renderProfile();
  };
}

function hideSplash(started) {
  const splash = document.getElementById("splash");
  if (!splash) return;
  const wait = Math.max(0, 1800 - (Date.now() - started));
  setTimeout(() => { splash.classList.add("gone"); setTimeout(() => splash.remove(), 600); }, wait);
}

async function init() {
  const started = Date.now();
  bind();
  try {
    const res = await fetch("data/events.json", { cache: "no-cache" });
    state.data = await res.json();
  } catch {
    state.data = { events: [], venues: [] };
    document.getElementById("summary").textContent = "Noch keine Daten. Der tägliche Abruf hat noch nicht stattgefunden.";
  }
  state.venues = Object.fromEntries((state.data.venues || []).map((v) => [v.id, v]));
  document.getElementById("city").textContent = state.data.city || "Hamburg";
  // Merkliste mit aktuellen Daten auffrischen und Vergangenes entfernen
  const cutoff = Date.now() - 6 * 3600e3;
  const byId = Object.fromEntries(state.data.events.map((e) => [e.id, e]));
  for (const id of Object.keys(state.profile.saved)) {
    if (byId[id]) state.profile.saved[id] = byId[id];
    else if (new Date(state.profile.saved[id].end || state.profile.saved[id].start) < cutoff) delete state.profile.saved[id];
  }
  saveProfile();
  render();
  hideSplash(started);
}

init();
