// Kino-Sektion: Was läuft wann wo? Umschaltbar nach Film oder nach Kino.
// Daten: data/kino.json, Vorstellung = [Film, Kino, Start "JJJJ-MM-TTThh:mm", Fassung, Zusatz, Link, ausverkauft]

const TAGE = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
const ZEITEN = [
  { id: "all", label: "Alle Zeiten", hint: "ganzer Tag", von: "00:00", bis: "24:00" },
  { id: "17", label: "17 Uhr", hint: "16:00 bis 18:29", von: "16:00", bis: "18:30" },
  { id: "20", label: "20 Uhr", hint: "18:30 bis 21:14", von: "18:30", bis: "21:15" },
  { id: "22", label: "22 Uhr", hint: "ab 21:15", von: "21:15", bis: "24:00" },
];
const TEASER_KINOS = 4;
const STORE = "dabei.kino.v1";

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const tag = (n) => { const d = new Date(); d.setHours(12, 0, 0, 0); d.setDate(d.getDate() + n); return d; };
const vonIso = (s) => new Date(s + "T12:00");
const norm = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ß/g, "ss");

let daten = null, laden = null, profil = null, speichern = () => {};
let wahl = { tag: "0", datum: null, zeit: "all", ansicht: "film", fassung: "", q: "", nurFav: false };
const offen = new Set();

function favoriten() { return (profil().kinos ||= {}); }

function laufzeit() {
  return fetch("data/kino.json", { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }).then((d) => {
    d.film = Object.fromEntries(d.films.map((f) => [f.id, f]));
    d.kino = Object.fromEntries(d.cinemas.map((c) => [c.id, c]));
    daten = d;
  });
}

/** Die gewählten Tage als Liste von ISO-Daten. Ist schon Wochenende, zählen die restlichen Tage. */
function tage() {
  if (wahl.tag === "we") {
    const w = new Date().getDay();
    const ab = w === 0 ? 0 : w >= 5 ? 0 : 5 - w;
    const anzahl = w === 0 ? 1 : w === 6 ? 2 : 3;
    return Array.from({ length: anzahl }, (_, i) => iso(tag(ab + i)));
  }
  return [wahl.tag === "datum" ? wahl.datum : iso(tag(Number(wahl.tag)))];
}

function jetzt() { // laufende Vorstellungen bleiben 15 Minuten sichtbar (Werbung)
  const d = new Date(Date.now() - 15 * 60e3);
  return `${iso(d)}T${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function treffer(mitZeit = true) {
  const t = new Set(tage()), z = ZEITEN.find((x) => x.id === wahl.zeit), ab = jetzt(), q = norm(wahl.q.trim()), fav = favoriten();
  return daten.shows.filter(([f, k, start, fassung]) => {
    if (!t.has(start.slice(0, 10)) || start < ab) return false;
    const uhr = start.slice(11);
    if (mitZeit && (uhr < z.von || uhr >= z.bis)) return false;
    if (wahl.fassung === "de" && fassung) return false;
    if (wahl.fassung === "ov" && !fassung) return false;
    if (wahl.nurFav && !fav[k]) return false;
    const c = daten.kino[k];
    return !q || norm(`${daten.film[f].title} ${c.name} ${c.district}`).includes(q);
  });
}

const gruppe = (liste, i) => { const m = new Map(); for (const x of liste) { if (!m.has(x[i])) m.set(x[i], []); m.get(x[i]).push(x); } return m; };
const nachKinoname = (a, b) => (favoriten()[b] ? 1 : 0) - (favoriten()[a] ? 1 : 0) || daten.kino[a].name.localeCompare(daten.kino[b].name, "de");

function zeitKnopf([, , start, fassung, zusatz, link, aus]) {
  const a = el(link ? "a" : "span", "kz" + (aus ? " aus" : ""));
  if (link) { a.href = link; a.target = "_blank"; a.rel = "noopener"; }
  a.append(el("b", "", start.slice(11)));
  const info = [fassung, zusatz].filter(Boolean).join(" · ");
  if (info) a.append(el("span", "", info));
  if (aus) a.title = "ausverkauft";
  return a;
}

/** Uhrzeiten, bei mehreren Tagen mit dem Wochentag davor. */
function zeiten(shows, mehrere) {
  const box = el("div", "kzeiten");
  for (const [d, liste] of gruppe(shows.map((s) => [...s, s[2].slice(0, 10)]), 7)) {
    const zeile = el("div", "kzeile");
    if (mehrere) zeile.append(el("span", "ktag", TAGE[vonIso(d).getDay()]));
    const chips = el("div", "kchips");
    liste.forEach((s) => chips.append(zeitKnopf(s)));
    zeile.append(chips);
    box.append(zeile);
  }
  return box;
}

function stern(id) {
  const b = el("button", "fav" + (favoriten()[id] ? " on" : ""), favoriten()[id] ? "★" : "☆");
  b.title = "Lieblingskino"; b.setAttribute("aria-label", `${daten.kino[id].name} als Lieblingskino`); b.setAttribute("aria-pressed", String(!!favoriten()[id]));
  b.onclick = () => { if (favoriten()[id]) delete favoriten()[id]; else favoriten()[id] = 1; speichern(); render(); };
  return b;
}

const filmInfo = (f) => [f.min ? `${f.min} Min.` : "", f.fsk != null ? `FSK ${f.fsk}` : ""].filter(Boolean).join(" · ");

const note = (n) => n.toFixed(1).replace(".", ",");
const OHNE_TRAILER = /sneak|quiz|met opera|^rbo /i;

/** Bewertungen (von 5) und Links zu Kritik und Trailer. */
function filmExtras(f) {
  const i = f.info || {}, box = el("div", "kextra");
  const wert = (name, n, titel) => { const w = el("span", "kwert"); w.title = titel; w.append(el("b", "", `★ ${note(n)}`), ` ${name}`); box.append(w); };
  if (i.fs) wert("Filmstarts", i.fs, `Redaktion von Filmstarts: ${note(i.fs)} von 5`);
  if (i.zu) wert("Publikum", i.zu, `${i.zun} Zuschauerwertungen auf Filmstarts: ${note(i.zu)} von 5`);
  const link = (text, url, was) => { const a = el("a", "", text); a.href = url; a.target = "_blank"; a.rel = "noopener"; a.setAttribute("aria-label", `${was} zu ${f.title}`); box.append(a); };
  if (i.kritik) link("Kritik", i.kritik, "Kritik");
  else if (i.zu) link("Publikumskritiken", i.url.replace(".html", "/userkritiken/"), "Publikumskritiken");
  if (i.trailer) link("Trailer", i.trailer, "Trailer");
  else if (!OHNE_TRAILER.test(f.title)) link("Trailer suchen", `https://www.youtube.com/results?search_query=${encodeURIComponent(`${f.title} Trailer`)}`, "Trailer bei YouTube suchen");
  return box;
}

function filmKarte(id, shows, mehrere) {
  const f = daten.film[id], karte = el("article", "card kkarte"), kinos = [...gruppe(shows, 1)].sort((a, b) => nachKinoname(a[0], b[0]));
  const kopf = el("header");
  kopf.append(el("h3", "", f.title), el("p", "kinfo", [filmInfo(f), kinos.length === 1 ? "1 Kino" : `${kinos.length} Kinos`].filter(Boolean).join(" · ")));
  kopf.append(filmExtras(f));
  karte.append(kopf);
  const alle = offen.has(id) || kinos.length <= TEASER_KINOS + 1;
  for (const [k, liste] of alle ? kinos : kinos.slice(0, TEASER_KINOS)) {
    const reihe = el("div", "kreihe"), name = el("div", "kname");
    name.append(stern(k), el("b", "", daten.kino[k].short || daten.kino[k].name), el("span", "", daten.kino[k].district));
    reihe.append(name, zeiten(liste, mehrere));
    karte.append(reihe);
  }
  if (!alle) {
    const mehr = el("button", "kmehr", `${kinos.length - TEASER_KINOS} weitere Kinos zeigen`);
    mehr.onclick = () => { offen.add(id); render(); };
    karte.append(mehr);
  }
  return karte;
}

function kinoKarte(id, shows, mehrere) {
  const c = daten.kino[id], karte = el("article", "card kkarte"), kopf = el("header"), h = el("h3");
  const a = el("a", "", c.name); a.href = c.url; a.target = "_blank"; a.rel = "noopener";
  h.append(stern(id), a);
  kopf.append(h, el("p", "kinfo", `${c.district} · ${c.address}`));
  karte.append(kopf);
  const filme = [...gruppe(shows, 0)].sort((x, y) => daten.film[x[0]].title.localeCompare(daten.film[y[0]].title, "de"));
  for (const [f, liste] of filme) {
    const reihe = el("div", "kreihe"), name = el("div", "kname");
    name.append(el("b", "", daten.film[f].title), el("span", "", filmInfo(daten.film[f])), filmExtras(daten.film[f]));
    reihe.append(name, zeiten(liste, mehrere));
    karte.append(reihe);
  }
  return karte;
}

/** Kinos, deren Programm für die gewählten Tage noch nicht vorliegt. */
function fehlende(t) {
  const letzter = t[t.length - 1];
  return daten.cinemas.filter((c) => !c.rare && (!c.until || c.until < letzter));
}

function hinweis(t) {
  const box = $("kino-hinweis"), f = fehlende(t);
  box.replaceChildren();
  box.hidden = !f.length;
  if (!f.length) return;
  const viele = f.length > daten.cinemas.length / 4;
  box.append(el("p", "", viele
    ? "Für diesen Zeitraum haben viele Kinos ihr Programm noch nicht veröffentlicht. Die neue Kinowoche beginnt donnerstags und steht meist ab Montag oder Dienstag fest. Direkt nachsehen:"
    : `${t.length > 1 ? "Noch nicht für alle diese Tage" : "Für diesen Tag noch nicht"} eingelesen, direkt beim Kino nachsehen:`));
  const links = el("p", "klinks");
  f.forEach((c) => { const a = el("a", "", c.short || c.name); a.href = c.url; a.target = "_blank"; a.rel = "noopener"; links.append(a); });
  box.append(links);
}

function leiste() {
  const box = $("kino-tage");
  const knopf = (wert, text) => {
    const b = el("button", wahl.tag === wert ? "on" : "", text); b.dataset.tag = wert; b.setAttribute("aria-pressed", String(wahl.tag === wert));
    b.onclick = () => { wahl.tag = wert; $("kino-datum").value = ""; offen.clear(); render(); };
    return b;
  };
  box.querySelectorAll("button").forEach((b) => b.remove());
  const datum = box.querySelector(".chip-date");
  datum.before(knopf("0", "Heute"), knopf("1", "Morgen"), knopf("we", "Wochenende"));
  datum.classList.toggle("on", wahl.tag === "datum");
  for (let i = 2; i < 8; i++) { const d = tag(i); box.append(knopf(String(i), `${TAGE[d.getDay()]} ${d.getDate()}.${d.getMonth() + 1}.`)); }

  const z = $("kino-zeiten"); z.replaceChildren();
  const ohneZeit = treffer(false);
  for (const x of ZEITEN) {
    const n = ohneZeit.filter((s) => s[2].slice(11) >= x.von && s[2].slice(11) < x.bis).length;
    const b = el("button", wahl.zeit === x.id ? "on" : ""); b.setAttribute("aria-pressed", String(wahl.zeit === x.id));
    b.append(el("b", "", x.label), el("span", "", x.hint)); b.classList.toggle("leer", !n);
    b.onclick = () => { wahl.zeit = x.id; offen.clear(); render(); };
    z.append(b);
  }
  document.querySelectorAll("#kino-ansicht button").forEach((b) => { const an = b.dataset.ansicht === wahl.ansicht; b.classList.toggle("on", an); b.setAttribute("aria-pressed", String(an)); });
  $("kino-fassung").value = wahl.fassung;
  $("kino-fav").checked = wahl.nurFav;
  if ($("kino-q").value !== wahl.q) $("kino-q").value = wahl.q;
}

function render() {
  if (!daten) return;
  try { localStorage.setItem(STORE, JSON.stringify({ ansicht: wahl.ansicht, fassung: wahl.fassung })); } catch { /* egal */ }
  const t = tage(), mehrere = t.length > 1, shows = treffer(), liste = $("kino-liste");
  leiste();
  const tagName = (d) => vonIso(d).toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
  const filme = gruppe(shows, 0), kinos = gruppe(shows, 1);
  $("kino-summary").textContent = (mehrere ? `${tagName(t[0])} bis ${tagName(t[t.length - 1])}` : tagName(t[0])) +
    `: ${filme.size} ${filme.size === 1 ? "Film" : "Filme"} in ${kinos.size} ${kinos.size === 1 ? "Kino" : "Kinos"}`;
  liste.replaceChildren();
  hinweis(t);
  if (!shows.length) {
    liste.append(el("div", "empty", wahl.nurFav && !Object.keys(favoriten()).length
      ? "Noch keine Lieblingskinos. Tippe bei einem Kino auf den Stern."
      : wahl.tag === "0" && !wahl.q ? "Heute läuft in dieser Auswahl nichts mehr. Probier eine andere Uhrzeit oder morgen." : "Nichts gefunden. Probier eine andere Uhrzeit oder einen anderen Tag."));
    return;
  }
  const frag = document.createDocumentFragment();
  if (wahl.ansicht === "film") {
    // Was in den meisten Kinos läuft, steht oben
    [...filme].map(([f, s]) => [f, s, new Set(s.map((x) => x[1])).size])
      .sort((a, b) => b[2] - a[2] || b[1].length - a[1].length || daten.film[a[0]].title.localeCompare(daten.film[b[0]].title, "de"))
      .forEach(([f, s]) => frag.append(filmKarte(f, s, mehrere)));
  } else {
    [...kinos].sort((a, b) => nachKinoname(a[0], b[0])).forEach(([k, s]) => frag.append(kinoKarte(k, s, mehrere)));
  }
  liste.append(frag);
}

/** Öffnet die Sektion, optional mit Vorauswahl wie { tag: "0", zeit: "20" }. */
export async function zeigeKino(vorwahl) {
  if (vorwahl) { wahl = { ...wahl, tag: "0", zeit: "all", q: "", nurFav: false, ...vorwahl }; offen.clear(); }
  if (!daten) {
    $("kino-summary").textContent = "Kinoprogramm wird geladen …";
    try { await (laden ||= laufzeit()); } catch { laden = null; $("kino-summary").textContent = "Das Kinoprogramm konnte nicht geladen werden. Bitte später noch einmal versuchen."; return; }
  }
  render();
  const stand = new Date(daten.generated).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" });
  const nurHeute = daten.cinemas.filter((c) => c.today_only).map((c) => c.short || c.name);
  $("kino-stand").textContent = `Stand ${stand}, ${daten.cinemas.length} Kinos. Tippe auf eine Uhrzeit für Karten und Infos. Ohne Kürzel läuft der Film auf Deutsch, OmU heißt Original mit deutschen Untertiteln, OV Originalfassung. Bewertungen von 0,5 bis 5 Sternen, Kritiken und Trailer stammen von Filmstarts.` +
    (nurHeute.length ? ` Nur das Tagesprogramm gibt es von: ${nurHeute.join(", ")}.` : "");
}

export function initKino(getProfil, saveProfil) {
  profil = getProfil; speichern = saveProfil;
  try { Object.assign(wahl, JSON.parse(localStorage.getItem(STORE) || "{}")); } catch { /* Standard */ }
  document.querySelectorAll("#kino-ansicht button").forEach((b) => b.onclick = () => { wahl.ansicht = b.dataset.ansicht; render(); });
  $("kino-datum").onchange = (e) => { if (e.target.value) { wahl.tag = "datum"; wahl.datum = e.target.value; offen.clear(); render(); } };
  $("kino-fassung").onchange = (e) => { wahl.fassung = e.target.value; render(); };
  $("kino-fav").onchange = (e) => { wahl.nurFav = e.target.checked; render(); };
  let t;
  $("kino-q").oninput = (e) => { clearTimeout(t); t = setTimeout(() => { wahl.q = e.target.value; render(); }, 150); };
}
