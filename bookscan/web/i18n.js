"use strict";
// UI translation. English texts are the keys; the German table below is the only translation.
// t(key, vars)    – UI text with {placeholders}
// tsrv(text)      – translate texts that come from the server (statuses, errors, hints) by exact match or pattern
// issueText(issue)– message + suggestion of a finding in the current language (templates keyed by issue code)
// setLang(l)      – switch language; app.js re-renders the open view afterwards (see applyLanguage)
let LANG = localStorage.getItem("lang") || ((navigator.language || "en").startsWith("de") ? "de" : "en");

const DE = {
  // navigation / header
  "Projects": "Projekte", "Scan": "Scannen", "Pages": "Seiten", "Check": "Prüfung", "Export": "Export", "Library": "Bibliothek", "Settings": "Einstellungen",
  "Choose a project first": "Erst ein Projekt wählen", "– choose project –": "– Projekt wählen –", "Switch project": "Projekt wechseln",
  "Language": "Sprache", "Turn the page. Done. Searchable.": "Umblättern. Fertig. Durchsuchbar.",
  // projects
  "Welcome – let's create your first book": "Willkommen – legen wir dein erstes Buch an", "New project": "Neues Projekt",
  "A project is one book. All captures, pages and PDFs live in one folder under ~/Scans.": "Ein Projekt ist ein Buch. Alle Aufnahmen, Seiten und PDFs liegen in einem Ordner unter ~/Scans.",
  "Title / name": "Titel / Name", "e.g. The Peasants' War": "z. B. Der Bauernkrieg", "Layout": "Layout", "Book open – double page": "Buch aufgeschlagen – Doppelseite",
  "Single sheets": "Einzelne Blätter", "Author": "Autor", "Year": "Jahr", "Create and start": "Anlegen und loslegen",
  "{n} pages · {c} captures": "{n} Seiten · {c} Aufnahmen", "double page": "Doppelseite", "single page": "Einzelseite", "last": "zuletzt",
  "Continue scanning": "Weiter scannen", "Please enter a name": "Bitte einen Namen eingeben",
  "Project created – put the book under the scanner and start": "Projekt angelegt – Buch unterlegen und Scan starten",
  // scan view
  "Camera starting …": "Kamera startet …", "No project chosen yet": "Noch kein Projekt gewählt", "Choose a project above or create a new one.": "Wähle oben ein Projekt oder lege ein neues an.",
  "To the projects": "Zu den Projekten", "Preview off": "Vorschau aus", "Book": "Buch", "Object": "Gegenstand", "Gutter": "Falz", "Objects": "Gegenstände",
  "Preview on/off": "Vorschau ein/aus", "Latest captures": "Letzte Aufnahmen", "pages": "Seiten", "Light: –": "Licht: –", "Start scan": "Scan starten", "Stop": "Beenden",
  "Pause": "Pause", "Full-screen monitor, readable from afar": "Vollbild-Monitor, aus der Ferne lesbar", "Monitor": "Monitor",
  "Auto: page turns are detected · Manual: only on button/space bar": "Auto: Umblättern wird erkannt · Manuell: nur auf Knopf/Leertaste", "Auto": "Auto", "Manual": "Manuell",
  "Capture": "Aufnahme", "Undo": "Zurück",
  "<b>Auto:</b> turn the page and hold still – the capture happens by itself. <b>Manual:</b> space bar or button.": "<b>Auto:</b> Seite umblättern, kurz stillhalten – die Aufnahme passiert von selbst. <b>Manuell:</b> Leertaste oder Knopf.",
  "Where does it continue?": "Wo geht es weiter?", "Append at the end": "Hinten anhängen", "Insert after …": "Einfügen nach …", "Replace page": "Seite ersetzen", "Page (position)": "Seite (Position)",
  "Camera not reachable – is the scanner plugged in?": "Kamera nicht erreichbar – ist der Scanner angesteckt?", "Scan is stopping …": "Scan wird beendet …",
  "{n} object(s) ({pct} %)": "{n} Gegenstand/-stände ({pct} %)", "Please say after which page to insert": "Bitte angeben, nach welcher Seite eingefügt wird",
  "Please say which page to replace": "Bitte angeben, welche Seite ersetzt wird", "Scan running – turn the page now": "Scan läuft – jetzt umblättern", "Scan could not start:": "Scan konnte nicht starten:",
  "Choose a project": "Projekt wählen", "Problem": "Problem", "Ready to continue scanning": "Bereit zum Weiterscannen", "Ready to scan": "Bereit zum Scannen",
  "Put the book under the scanner, check the light (traffic light on the right), then press ▶.": "Buch unter den Scanner legen, Licht prüfen (Ampel rechts), dann ▶ starten.",
  "Paused": "Pause", "Press “Resume” to continue.": "Mit „Weiter“ geht es los.", "Map / poster detected": "Karte / Poster erkannt",
  "Please shift the book a little (about a third) and capture again – both captures are stitched into one image.": "Bitte das Buch ein Stück verschieben (ca. ein Drittel) und noch einmal aufnehmen – beide Aufnahmen werden zu einem Bild zusammengesetzt.",
  "Now turn the page.": "Jetzt umblättern.", "Capture with the space bar": "Aufnahme per Leertaste", "Turn the page, then press the space bar or the button.": "Seite umblättern, dann Leertaste oder Knopf.",
  "Turn the page": "Seite umblättern", "Then hold still briefly – it is captured automatically.": "Dann kurz stillhalten – es wird automatisch aufgenommen.",
  "Glossy page": "Glanzseite", "Finish now": "Jetzt abschließen", "Move or turn the book a little and capture again – until every spot has been seen without glare.": "Buch etwas verschieben oder drehen und erneut aufnehmen – bis jede Stelle einmal ohne Glanz zu sehen war.", "(shot {n}, {pct} % still glaring)": "(Aufnahme {n}, noch {pct} % Glanz)", "Book cover": "Buchdeckel", "Cover: closed book, one capture · Glossy: shiny pages and posters": "Buchdeckel: geschlossenes Buch, eine Aufnahme · Glanz: glänzende Seiten und Poster", "Start the scan first": "Erst den Scan starten", "Reflections detected": "Spiegelung erkannt", "Please move the book or the lamp a little and capture again – the shiny spots are replaced.": "Buch oder Lampe etwas verschieben und noch einmal aufnehmen – die glänzenden Stellen werden ersetzt.", "left": "links", "right": "rechts", "Turning the page …": "Umblättern …", "Hold still …": "Halt still …", "Almost there.": "Gleich geht’s los.", "Capturing …": "Aufnahme …",
  "Skip (only one capture)": "Überspringen (nur eine Aufnahme)", "Resume": "Weiter", "(brightness {b})": "(Helligkeit {b})", "Light: measured as soon as the camera runs": "Licht: wird gemessen, sobald die Kamera läuft",
  "Turn to the spot in the book that comes next.": "Blättere im Buch zu der Stelle, die als Nächstes kommt.", "New pages go after the given position.": "Neue Seiten kommen nach der angegebenen Position.",
  "The capture of the given page is retaken (the old one stays in the archive).": "Die Aufnahme der angegebenen Seite wird neu gemacht (die alte bleibt im Archiv).",
  "Last scanned: <b>page {n}</b>": "Zuletzt gescannt: <b>Seite {n}</b>", "(printed {l})": "(gedruckt {l})", "No captures yet – put the book down and start.": "Noch keine Aufnahmen – leg das Buch auf und starte.",
  "<b>Scan finished</b> – {n} captures.": "<b>Scan beendet</b> – {n} Aufnahmen.", "Check now": "Jetzt prüfen", "View pages": "Seiten ansehen", "To the export": "Zum Export", "Check running …": "Prüfung läuft …",
  "Click or press Esc to close": "Klicken oder Esc zum Schließen", "The captures of this session appear here.": "Hier erscheinen die Aufnahmen dieser Sitzung.",
  // pages
  "No pages yet": "Noch keine Seiten", "Scan the first pages – they appear here.": "Scanne die ersten Seiten – sie erscheinen dann hier.", "To scanning": "Zum Scannen", "Pages ({n})": "Seiten ({n})",
  "Select pages to stitch several captures of a map/poster into one image": "Seiten auswählen, um mehrere Aufnahmen einer Karte/eines Posters zu einem Bild zusammenzusetzen",
  "Select": "Auswählen", "Stitch into one image": "Zu einem Bild zusammensetzen", "All": "Alle", "Flagged": "Auffällig", "Raw image": "Rohbild", "Page": "Seite",
  "Tip: drag a page onto another one to move it.": "Tipp: Eine Seite auf eine andere ziehen, um sie davor einzusortieren.", "p. {l}": "S. {l}",
  "Page {a} moved before page {b}": "Seite {a} vor Seite {b} verschoben", "Stitched – takes effect on the next export": "Zusammengesetzt – wirkt beim nächsten Export",
  "automatic": "automatisch", "normal page": "normale Seite", "Full page / poster": "Vollbild / Poster", "Double page (one image)": "Doppelseite (ein Bild)", "Page {n}": "Seite {n}", "Close": "Schließen",
  "Page (dewarped)": "Seite (entzerrt)", "Output (color)": "Ausgabe (Farbe)", "Analysis": "Analyse", "Compare": "Vergleich", "Findings": "Hinweise", "Actions": "Aktionen",
  "Printed page number": "Gedruckte Seitenzahl",
  "normal: text page · full page: full-bleed/poster, no border cleanup · double page: picture across both pages, not split at the gutter": "normal: Textseite · Vollbild: Vollbild/Poster, keine Randbereinigung · Doppelseite: Bild über beide Seiten, nicht am Falz geteilt",
  "Mode": "Modus", "Type": "Typ", "Apply": "Übernehmen", "Move to position": "Verschieben nach Pos.", "Move": "Verschieben", "Undo stitching": "Zusammensetzen aufheben", "Rescan": "Neu aufnehmen", "Delete": "Löschen",
  "Saved – takes effect on the next export": "Gespeichert – beim nächsten Export wirksam", "Move this page to the trash?": "Seite in den Papierkorb legen?",
  "Replacing page {n}: start the scan": "Ersetze Seite {n}: Scan starten", "Stitching undone": "Zusammensetzen aufgehoben",
  // findings
  "Check pages": "Seiten prüfen", "✓ No findings (or not checked yet – “Check pages”).": "✓ Keine Auffälligkeiten (oder noch nicht geprüft – „Seiten prüfen“).", "Pos.": "Pos.", "Suggestion": "Vorschlag", "Raw": "Roh",
  // export
  "Process only": "Nur verarbeiten", "Create PDFs (color · gray · b/w)": "PDFs erzeugen (Farbe · Grau · S/W)", "recompute everything": "alles neu berechnen", "Files": "Dateien",
  "Table of contents": "Inhaltsverzeichnis", "No table of contents found yet (needs an export with OCR).": "Noch kein Inhaltsverzeichnis gefunden (braucht einen Export mit OCR).", "{n} entries on {p} page(s), {k} linked": "{n} Einträge auf {p} Seite(n), {k} verlinkt", "Metadata (in all PDFs)": "Metadaten (in allen PDFs)", "Save": "Speichern", "Started": "Gestartet", "Saved": "Gespeichert", "Nothing exported yet.": "Noch nichts exportiert.",
  "Error: {e}": "Fehler: {e}", "done": "fertig", "No running task.": "Keine laufende Aufgabe.", "process": "Verarbeiten", "check": "Prüfen", "export": "Export",
  "title": "Titel", "author": "Autor", "year": "Jahr", "publisher": "Verlag", "isbn": "ISBN", "language": "Sprache", "keywords": "Schlagwörter",
  // library
  "Search the full text of all exported books …": "Volltext aller exportierten Bücher durchsuchen …", "Search": "Suchen", "Please enter at least 2 characters": "Bitte mindestens 2 Zeichen eingeben",
  "Project": "Projekt", "Context": "Kontext", "No hits. (Only exported projects are searchable.)": "Keine Treffer. (Durchsucht werden nur exportierte Projekte.)",
  // settings
  "Default mode": "Standard-Modus", "Captures per page (best counts)": "Aufnahmen je Seite (beste zählt)", "Calm time before capture (s)": "Ruhezeit vor Aufnahme (s)",
  "Motion above": "Bewegung ab", "Calm below": "Ruhe unter", "JPEG quality (raw)": "JPEG-Qualität (Roh)", "Maps/posters: ask for a second, shifted capture": "Karten/Poster: zweite, verschobene Aufnahme erbitten",
  "Check automatically when a scan ends": "Nach dem Scan automatisch prüfen", "Capture on a knock on the table (microphone)": "Aufnahme per Klopfen auf den Tisch (Mikrofon)", "Knock sensitivity (lower = more sensitive)": "Klopf-Empfindlichkeit (niedriger = empfindlicher)", "Sound": "Ton", "Speech output": "Sprachausgabe", "Output": "Ausgabe", "Color/gray dpi": "Farbe/Grau dpi", "B/w dpi": "S/W dpi", "Denoising (0 = off)": "Entrauschen (0 = aus)", "Sharpening": "Schärfen",
  "JPEG quality in PDF": "JPEG-Qualität PDF", "Imitate paper texture": "Papierstruktur nachbilden", "Keep paper tone": "Papierton erhalten", "Text": "Text", "OCR languages": "OCR-Sprachen",
  "PDF block size (pages)": "PDF-Blockgröße (Seiten)", "on": "an", "off": "aus", "Changes to the output take effect on the next export.": "Änderungen an der Ausgabe wirken beim nächsten Export.",
  // live
  "Scan error:": "Scan-Fehler:", "{k} finished": "{k} fertig", "Connection lost …": "Verbindung weg …", "● Scan running · {n} pages": "● Scan läuft · {n} Seiten", "Scan off": "Scan aus",
  "ready · {g} GB free": "bereit · {g} GB frei", "Tool missing": "Werkzeug fehlt",
};

// Server-originated texts: exact matches first, then patterns ([regex, German template with $1…])
const DE_SRV = {
  "Ready – turn the page": "Bereit – umblättern", "Ready – space bar / key": "Bereit – Leertaste/Taste", "Paused": "Pause", "Resumed – turn the page": "Weiter – umblättern",
  "Turning the page …": "Umblättern …", "Hold still …": "Halt still …", "Capturing …": "Aufnahme …", "Capturing the first page …": "Erste Seite wird aufgenommen …", "left": "links", "right": "rechts", "No book detected": "Kein Buch erkannt", "Last capture discarded": "Letzte Aufnahme verworfen",
  "Starting camera …": "Starte Kamera …", "Stopped": "Beendet", "Camera not available": "Kamera nicht verfügbar", "Same page – please turn the page": "Gleiche Seite – bitte umblättern",
  "Motion – waiting for calm": "Bewegung – warte auf Ruhe", "Second capture skipped": "Zweitaufnahme übersprungen", "Checking reflections …": "Prüfe Spiegelungen …", "✓ Enough captures – the reflections are gone": "✓ Genug Aufnahmen – die Spiegelungen sind weg", "Stopping here – some reflections remain (change the lamp or the angle)": "Ich höre hier auf – etwas Glanz bleibt (Lampe oder Winkel ändern)", "Good – move the book once more": "Gut – noch einmal verschieben", "Hardly any change – move or turn the book further": "Kaum Unterschied – Buch weiter verschieben oder drehen", "Reflections detected – please move the book slightly and capture again": "Spiegelung erkannt – Buch etwas verschieben und erneut aufnehmen", "✓ Second capture – reflections will be removed": "✓ Zweite Aufnahme – Spiegelungen werden entfernt",
  "Map/poster detected – please shift the book slightly and capture again": "Karte/Poster erkannt – bitte Buch leicht verschieben und noch einmal aufnehmen",
  "💡 Switch the lamp on": "💡 Lampe einschalten", "💡 Raise the lamp brightness": "💡 Lampe heller stellen", "💡 Lower the lamp brightness (overexposed)": "💡 Lampe dunkler stellen (überstrahlt)",
  "✨ Glare/reflections – lower the lamp or tilt the book slightly": "✨ Glanz/Reflexe – Lampe dunkler oder Buch leicht kippen", "Light OK ✓": "Licht ok ✓", "Light ok ✓": "Licht ok ✓",
  "📖 No book detected": "📖 Kein Buch erkannt", "📖 Book fills the frame – maybe too large / too close": "📖 Buch füllt das Bild – evtl. zu groß/zu nah",
  "queued": "wartet", "starting …": "starte …", "Dewarping pages": "Seiten entzerren", "Weak pages with neighbour model": "Schwache Seiten mit Nachbar-Modell",
  "Rendering pages (3 variants)": "Seiten setzen (3 Varianten)", "OCR": "Texterkennung", "Invalid project name": "Ungültiger Projektname", "Scan not found": "Scan nicht gefunden",
  "Raw image not readable": "Rohbild nicht lesbar", "Image not found": "Bild nicht gefunden", "Invalid JSON": "Ungültiges JSON", "local access only": "nur lokal", "not found": "nicht gefunden",
  "Unknown task": "Unbekannte Aufgabe", "Name missing": "Name fehlt", "Invalid type": "Ungültiger Typ", "File not found": "Datei nicht gefunden", "No scan active": "Kein Scan aktiv",
  "Projects are not deleted via the API (remove the folder manually)": "Projekte werden nicht über die API gelöscht (Ordner manuell entfernen)",
  "Unknown endpoint": "Unbekannter Endpunkt", "Unknown page action": "Unbekannte Seitenaktion", "Unknown image kind": "Unbekannte Bildart", "Unknown scan action": "Unbekannte Scan-Aktion",
};
const DE_RE = [
  [/^✓ Page (\d+)–(\d+)$/, "✓ Seite $1–$2"], [/^✓ Page (\d+)$/, "✓ Seite $1"],
  [/^✓ Second capture – pages (\d+) \+ (\d+) will be stitched$/, "✓ Zweitaufnahme – Seiten $1 + $2 werden zusammengesetzt"],
  [/^📖 Move the book slightly to the (.+)$/, (m, d) => "📖 Buch etwas nach " + d.split(" / ").map((x) => ({ left: "links", right: "rechts", top: "oben", bottom: "unten" }[x] || x)).join(" / ") + " schieben"],
  [/^📐 Straighten the book \((.+)\)$/, "📐 Buch gerader legen ($1)"],
  [/^PDF (color|gray|bw)$/, (m, v) => "PDF " + ({ color: "Farbe", gray: "Grau", bw: "S/W" }[v])], [/^OCR \((.+)\)$/, "Texterkennung ($1)"],
  [/^A scan is already running \(project: (.+)\)\. Stop it first\.$/, "Es läuft bereits ein Scan (Projekt: $1). Erst beenden."],
  [/^Cannot insert after page (\d+) – the project has (\d+) pages \(0 = at the very front\)\.$/, "Einfügen nach Seite $1 geht nicht – das Projekt hat $2 Seiten (0 = ganz vorne)."],
  [/^Page (\d+) does not exist – the project has (\d+) pages\.$/, "Seite $1 gibt es nicht – das Projekt hat $2 Seiten."],
  [/^Position (\d+) does not exist \(1\.\.(\d+)\)$/, "Position $1 gibt es nicht (1..$2)"],
  [/^Camera not available: (.+)$/, "Kamera nicht verfügbar: $1"], [/^No project found: (.+)$/, "Kein Projekt gefunden: $1"],
  [/^Give at least two different pages\.$/, "Mindestens zwei verschiedene Seiten angeben."],
];
// Finding templates by code: [message, suggestion]; same placeholders as verify.TEXT (`{pct:.0f}` style supported)
const ISSUE_DE = {
  no_page: ["Seite konnte nicht erkannt werden (kein Buch/zu wenig Papier im Bild).", "neu aufnehmen"],
  gutter_wrong: ["Seitentrennung unsicher: Text wird am Falz zerschnitten ({pct:.0f} % der Zeilen betroffen{tried_de}).", "Buch gerade/mittig legen und neu aufnehmen, Falz sichtbar lassen"],
  gutter_tight: ["Falz knapp: Text reicht sehr nah an den Schnitt ({pct:.0f} %){better_de}.", "Seitenbild prüfen; ggf. neu aufnehmen"],
  gutter_corrected: ["Falz zunächst falsch erkannt, automatisch korrigiert (Variante „{variant}“).", ""],
  object_on_text: ["Gegenstand verdeckt {pct:.0f} % der Seite (Text darunter fehlt).", "Beschwerer an den Rand legen und neu aufnehmen"],
  strongly_rotated: ["Buch stark gedreht ({deg:.0f}°).", "gerader legen"],
  few_lines: ["Nur {n} Textzeilen erkannt – Entzerrung geschätzt.", "prüfen"],
  wavy_lines: ["Zeilen nach Entzerrung nicht ganz gerade (Restfehler {rms:.1f} px).", "Buch flacher drücken / neu aufnehmen"],
  size_deviates: ["Seitengröße weicht von den anderen ab ({w}×{h} statt ≈{ref_w:.0f}×{ref_h:.0f}).", "Rand/Ecken prüfen"],
  fragments_removed: ["{n} Störfragment(e) außerhalb von Text/Bild entfernt ({area:.2f} % der Seite).", "Seitenbild prüfen, falls dort etwas fehlen könnte"],
  fragments_left: ["{n} größere(s) Fragment(e) außerhalb von Text/Bild nicht entfernt ({area:.1f} % der Seite) – Gegenstand oder Randschatten?", "Seite prüfen; ist es Inhalt (Poster/Foto), Modus „Vollbild“ setzen, sonst neu aufnehmen"],
  spread_possible: ["Das Bild läuft bis zum Falz – vermutlich eine Doppelseite/Ausklappseite.", "Modus „Doppelseite“ setzen (Seiten → Detail → Modus), damit sie nicht am Falz geteilt wird"],
  spread_auto: ["Doppelseite automatisch als ein breites Bild behandelt.", "bei Fehlalarm Modus „normale Seite“ setzen"],
  stitch_failed: ["Die Aufnahmen konnten nicht zusammengesetzt werden (zu wenig Überlappung?) – nur die erste wird verwendet.", "zweite Aufnahme mit ca. 30 % Überlappung neu machen"],
  stitched: ["Aus {n} Aufnahmen zusammengesetzt.", ""],
  fullbleed_auto: ["Vollbild automatisch erkannt ({reason_de}): keine Randbereinigung.", "bei Fehlalarm Modus „normale Seite“ setzen"],
  glare: ["Glanz/Reflexe auf {pct:.1f} % der Seite.", "Lampe dunkler oder Buch leicht kippen"],
  uneven_light: ["Beleuchtung nach Korrektur ungleichmäßig ({pct:.1f} %).", "Licht prüfen"],
  cropped: ["Buch reicht bis an den Bildrand: {sides_de}.", "Buch weiter in die Bildmitte schieben"],
  ocr_uncertain: ["Texterkennung unsicher ({pct:.0f} %).", "schärfer/heller neu aufnehmen"],
  folio_duplicate: ["Seitenzahl {v} kommt doppelt vor.", "Aufnahme prüfen"],
  page_missing: ["Zwischen Seite {a} und {b} fehlen {gap} Seite(n).", "fehlende Seite nachscannen: scan --after {pos}"],
  crooked: ["Der Textrand läuft schräg – Zeilen können verzerrt oder abgeschnitten sein.", "Seite glätten und neu aufnehmen"],
  double_capture: ["Derselbe Text wie auf Seite {other} – vermutlich doppelt aufgenommen.", "eine der beiden löschen"],
  folio_jump: ["Zwischen Seite {a} und {b} stimmt die Reihenfolge nicht.", "Reihenfolge prüfen"],
  folio_backwards: ["Seitenzahl springt rückwärts ({a} → {b}).", "Reihenfolge prüfen"],
};
const REASON_DE = {
  "coloured page runs up to the gutter": "bunte Seite läuft bis zum Falz", "colour-printed full-bleed page": "bunt bedruckte Vollbildseite",
  "picture reaches the borders": "Bild reicht bis an die Ränder", "content reaches several borders": "Inhalt reicht bis an mehrere Ränder", "picture runs up to the gutter": "Bild läuft bis zum Falz",
};
const SIDES_DE = { left: "links", right: "rechts", top: "oben", bottom: "unten" };

/** str.format-like interpolation: {name} and {name:.Nf}. */
function fmt(tpl, vars = {}) {
  return String(tpl).replace(/\{(\w+)(?::\.(\d)f)?\}/g, (m, k, d) => (k in vars ? (d !== undefined ? Number(vars[k]).toFixed(Number(d)) : vars[k]) : m));
}
function t(key, vars) { return fmt(LANG === "de" && DE[key] !== undefined ? DE[key] : key, vars); }
function tsrv(text) {
  if (LANG !== "de" || !text) return text;
  if (DE_SRV[text]) return DE_SRV[text];
  for (const [re, rep] of DE_RE) if (re.test(text)) return text.replace(re, rep);
  return text;
}
function issueText(i) {
  if (LANG !== "de" || !ISSUE_DE[i.code]) return { message: i.message, action: i.action };
  const p = { ...i.params };
  p.tried_de = p.tried > 1 ? `, ${p.tried} Falz-Varianten probiert` : "";
  p.better_de = p.better_txt ? `; automatisch bessere Variante gewählt (${p.variant})` : "";
  p.reason_de = REASON_DE[p.reason] || p.reason;
  p.sides_de = (p.sides || "").split(", ").map((x) => SIDES_DE[x] || x).join(", ");
  const [m, a] = ISSUE_DE[i.code];
  return { message: fmt(m, p), action: fmt(a, p) };
}
function setLang(l) { LANG = l === "de" ? "de" : "en"; localStorage.setItem("lang", LANG); document.documentElement.lang = LANG; }
/** Translate static HTML: [data-i18n] sets the text, [data-i18n-title] the title attribute. */
function applyStaticI18n() {
  document.documentElement.lang = LANG;
  document.querySelectorAll("[data-i18n]").forEach((n) => { n.textContent = t(n.dataset.i18n); });
  document.querySelectorAll("[data-i18n-title]").forEach((n) => { n.title = t(n.dataset.i18nTitle); });
}
