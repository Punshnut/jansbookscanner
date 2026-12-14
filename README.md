<div align="center">

# 📖 jansbookscanner

**Umblättern. Fertig. Durchsuchbar.**

Vom Buch unter der Kamera zum sauberen, durchsuchbaren PDF – komplett lokal, ohne Cloud.

![Status](https://img.shields.io/badge/Status-in%20Entwicklung-orange)
![Plattform](https://img.shields.io/badge/macOS-Apple%20Silicon-black?logo=apple)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![OCR](https://img.shields.io/badge/OCR-Tesseract%20deu%2Beng-blue)
![Lizenz](https://img.shields.io/badge/Lizenz-AGPL--3.0%20geplant-lightgrey)

[Schnellstart](#-schnellstart) · [Funktionen](#-funktionen) · [So funktioniert's](#-so-funktionierts) ·
[Befehle](#-befehle) · [Grenzen](#-grenzen-heute) · [Roadmap](roadmap.md) · [Doku](docs/README.md)

</div>

---

## 🚀 Schnellstart

Einmalig die [Voraussetzungen](prerequisites.md) installieren, dann:

```sh
./buch            # Weboberfläche öffnen (http://127.0.0.1:8765)
```

Buch unter den Scanner legen, ▶ drücken, umblättern. Danach **Export** – fertig.

Alternativ per Doppelklick auf `Scanner-starten.command`. Damit `buch` aus jedem Ordner geht:
`ln -s "$PWD/buch" ~/.local/bin/buch`

📘 Kurzanleitungen: [Deutsch](docs/quickstart-de.md) · [English](docs/quickstart-en.md)

## ✨ Funktionen

### 📷 Scannen
- **Auto-Modus:** erkennt das Umblättern, wartet auf Ruhe, nimmt die beste von mehreren Aufnahmen
- **Manuell** per Taste, Fußpedal mit Tastenkürzel oder (experimentell) Klopfen auf den Tisch
- **Licht-Assistent** mit Ampel und Tipps zur Lampe, Hinweise zur Buchlage
- Einfügen, Ersetzen, Umsortieren, Fortsetzen über Tage – Rohbilder bleiben immer unverändert

### 📐 Aus dem Foto wird eine Seite
- **Falzerkennung** am Umriss des aufgeschlagenen Buchs – auch mit Hand, Leerseite oder Karte
- **Entkrümmen** anhand von Textzeilen und Seitenkanten, buchweit ruhiges Layout, mittig gesetzt
- **Licht und Schatten** ausgleichen, Bilder schützen, optional Lampenprofil kalibrieren
- **Klammern, Gewichte, Finger** am Rand erkennen und herausrechnen
- Sonderseiten: Vollbild, Poster, Doppelseite als ein Blatt, Karten aus mehreren Aufnahmen
- **Buchdeckel** (geschlossenes Buch, geradegerichtet) und **Glanzseiten**: Spiegelungen werden erkannt und mit
  einer zweiten, leicht verschobenen Aufnahme ersetzt

### 🔎 Ergebnis
- **Drei PDFs** (Farbe, Graustufen, Schwarz/Weiß) mit Textebene und Metadaten
- Volltext als `.txt`/`.md` mit zusammengeführten Absätzen, **EPUB**, Qualitätsbericht
- **Seitenzahlen aus dem Zusammenhang:** Seiten ohne gedruckte Zahl zählen mit, verdeckte Ziffern und Lesefehler
  werden korrigiert
- **Inhaltsverzeichnis** wird zu Lesezeichen und klickbaren Links
- Bibliothek mit **Volltextsuche** über alle Bücher, Stapel-Export

### 🩺 Selbstprüfung
Jede Seite wird geprüft: abgeschnittener Falz, verdeckter Text, schlechtes Licht, unsichere Texterkennung,
fehlende oder **doppelt aufgenommene** Seiten – mit Angebot zum direkten Neuaufnehmen.

### 🖥️ Oberflächen
Weboberfläche (**DE/EN**, Live-Vorschau mit Overlay, Scan-Monitor, Vorher/Nachher-Vergleich) und
vollwertige Kommandozeile samt [JSON-API](api.md). Läuft nur auf `127.0.0.1`.

## ⚙️ So funktioniert's

```mermaid
flowchart LR
    A[📷 Aufnahme] --> B[Falz finden]
    B --> C[Entkrümmen]
    C --> D[Licht & Gegenstände]
    D --> E[Layout & Mitte]
    E --> F[OCR & Seitenzahlen]
    F --> G[📚 PDF · EPUB · Text]
```

Konzepte im Detail: [Entzerrung](dewarp.md) · [Datenmodell](datenmodell.md) · [Verarbeiten beim Scannen](hintergrund.md) (geplant)

## 📸 Unterstützte Scanner

| Gerät | Stand |
|---|---|
| **CZUR ET13S** (4608×3456) | ✅ entwickelt und getestet |
| Andere Scanner und Kameras, die sich als Webcam (UVC) melden | 🧪 experimentell: `./buch cameras`, dann Name setzen, `width`/`height` 0 |

## 🧰 Befehle

| Befehl | Zweck |
|---|---|
| `./buch` · `status` · `stop` | Oberfläche öffnen, anzeigen, beenden |
| `./buch menu` | Terminal-Menü |
| `./buch doctor` | Systemcheck: Kamera, Licht, OCR-Sprachen |
| `./buch new "<Titel>"` | Projekt anlegen (`--layout double/single`, `--author` …) |
| `./buch scan <p>` | Scannen (`--after 120` einfügen, `--replace 57` ersetzen, `--kind cover/glossy`) |
| `./buch export <p>` | PDFs, Volltext, EPUB, Bericht |
| `./buch check <p>` | Prüfen und auf Wunsch neu aufnehmen |
| `./buch search "<Text>"` | In allen Büchern suchen |

Alle Befehle: [docs/02-kommandozeile.md](docs/02-kommandozeile.md) oder `./buch --help`.

## 🗂️ Projektordner

```
~/Scans/<Projekt>/
  raw/       Rohaufnahmen (werden nie verändert)
  pages/     Seiten in Buchreihenfolge
  pdf/       PDFs, Volltext, EPUB, Bericht
  debug/     Kontrollbilder
  project.db
```

## 💡 Tipps für gute Scans

- Dunkle, matte Unterlage; eine **Schneidematte mit 1-cm-Raster** liefert zusätzlich den Maßstab
- Klammern möglichst **weit außen** ansetzen, damit die Seitenzahlen frei bleiben
- Auf die Licht-Ampel achten

## 🚧 Grenzen heute

- Gegenstände mitten im Text: was darunter liegt, ist verloren
- Karten und Ausklapper: Ränder noch nicht ganz sauber
- Bisher nur an einem Buch erprobt
- Das Pedal der ET13S sendet am Mac nichts
- Nur macOS

Alles Offene steht in der [Roadmap](roadmap.md).

## 🛠️ Entwicklung

```sh
.venv/bin/python -m tests.test_gutter     # ebenso: api, engine, gloss, objects, fragments, toc, text, i18n, audio
.venv/bin/python -m tests.synth TestBook 8   # synthetisches Buch, ohne Scanner
```

Mehr in [docs/10-entwicklung-tests.md](docs/10-entwicklung-tests.md).

## 📄 Lizenz

Derzeit ein **privates Projekt** ohne Lizenzdatei. Vorgesehen ist **AGPL-3.0**.
