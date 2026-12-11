# jansbookscanner

> **„Umblättern. Fertig. Durchsuchbar.“**

Buchscanner-Workflow für den **CZUR ET13S** auf macOS: scannen (Auto oder Pedal/Taste), Rohbilder sichern,
Seiten entkrümmen, ausrichten, Licht und Schatten korrigieren, dann **3 durchsuchbare PDFs** (Farbe, Graustufen,
Schwarz/Weiß) mit OCR (Deutsch + Englisch) erzeugen.

Installation: siehe [prerequisites.md](prerequisites.md). Konzepte: [dewarp.md](dewarp.md), [datenmodell.md](datenmodell.md).
Stand und Planung: [roadmap.md](roadmap.md).

## Weboberfläche (empfohlen)

```sh
./bookscan-run ui          # oder Doppelklick auf Scanner-starten.command → http://127.0.0.1:8765
```
Ansichten: **Projekte** · **Scannen** (Live-Vorschau, großer Seitenzähler, Licht-Ampel, Auto/Manuell, Einfügen/Ersetzen)
· **Seiten** (Raster, Detailansicht mit Rohbild/Seite/Analyse, Seitenzahl/Typ ändern, verschieben, löschen, neu aufnehmen)
· **Prüfung** · **Export** (Fortschritt, Download der PDFs, Metadaten) · **Einstellungen**.
Alles läuft über eine lokale JSON-API, siehe [api.md](api.md).

## Schnellstart

```sh
./bookscan-run doctor                      # alles bereit? Kamera, Licht, OCR-Sprachen
./bookscan-run                             # interaktives Menü (Projekt wählen/anlegen, scannen, exportieren)
```

Oder direkt:

```sh
./bookscan-run new "Der Bauernkrieg" --author "Christian Pantle" --layout double
./bookscan-run scan Der_Bauernkrieg        # Vorschaufenster öffnet sich – einfach umblättern
./bookscan-run export Der_Bauernkrieg      # PDFs, Volltext, Qualitätsbericht
```

Ergebnisse liegen in `~/Scans/<Projekt>/pdf/`.

## Beim Scannen

| Taste | Wirkung |
|---|---|
| Leertaste / Enter / Pedal | Aufnahme sofort |
| `M` | Modus wechseln: **Auto** (Umblättern erkennen, Ruhe abwarten, beste von 3 Aufnahmen) ↔ **Manuell** |
| `P` | Pause / weiter |
| `U` | letzte Aufnahme verwerfen |
| `R` | letzte Aufnahme neu machen |
| `Q` / Esc | Ende |

Das Vorschaufenster zeigt den Seitenzähler, den Status („Umblättern …“, „Halt still …“, „✓ Seite 42“),
eine Licht-Ampel mit Tipps zur Lampe (an / heller / dunkler / Glanz) und Hinweise zur Buchlage.

## Befehle

| Befehl | Zweck |
|---|---|
| `doctor` | Systemcheck |
| `probe-pedal` | zeigt, welche Taste das Fußpedal sendet |
| `new <name>` | Projekt anlegen (`--layout double/single`, `--author`, `--year`, `--isbn` …) |
| `list` / `info <p>` | Projekte / Projektdetails |
| `scan <p>` | scannen; `--nach 120` einfügen, `--ersetze 57` ersetzen, `--mode manual` |
| `process <p>` | nur Bildverarbeitung (inkrementell, `--force` = alles neu) |
| `export <p>` | PDFs + OCR + Volltext + Bericht (`--variants farbe,grau`) |
| `check <p>` | Prüfung aller Seiten (Falz, Gegenstände, Licht, Seitenzahlen) – mit Angebot zum sofortigen Neuaufnehmen |
| `pages <p>` | Seitenliste mit erkannten Seitenzahlen und Seitentypen |
| `label <p> <pos> <zahl>` | Seitenzahl von Hand setzen (`auto` = automatisch) |
| `type <p> <pos> <typ>` | Seitentyp überschreiben (text, image, blank, chapter, mixed, auto) |
| `move` / `delete` / `restore` | umsortieren, Papierkorb, wiederherstellen |
| `meta <p> --title …` | Metadaten für alle PDFs |
| `set <p> <key> <wert>` | Einstellung ändern, z. B. `set Buch auto_shots 2` |
| `calibrate <p> --level 2` | Lampenprofil mit weißem Blatt aufnehmen |

## Projektordner

```
~/Scans/<Projekt>/
  raw/s00/s000123_20261211-153012.jpg   Rohaufnahmen (unverändert, Scanreihenfolge)
  seiten/0120_S98_s000123_L.jpg          Buchreihenfolge mit Seitenzahl (Hardlinks)
  pdf/<Projekt>_farbe|grau|sw.pdf        Ergebnis, durchsuchbar
  pdf/<Projekt>_volltext.md, _bericht.md Volltext, Qualitätsbericht
  debug/                                 Kontrollbilder, Daumenkino, Überlagerung
  project.db / project.json              Projektdaten
```

## Selbstprüfung

Nach jedem Scan, bei `export` und mit `check` wird jede Seite geprüft. Probleme erscheinen als Tabelle mit Position,
Seitenzahl, Scan-Nummer, Erklärung und Vorschlag – im Bericht (`pdf/<Projekt>_bericht.md`) mit Links auf Rohbild und
Analysebild. Danach fragt das Programm, ob die Seite sofort neu aufgenommen werden soll
(`scan <p> --ersetze <Pos>`). Geprüft wird u. a.:

- **Falz/Seitentrennung:** Es werden mehrere Falz-Varianten ausprobiert; zerschneidet die Trennlinie Text, wird
  automatisch die beste Variante gewählt und gemeldet. Bleibt es schlecht, gibt es einen Fehler.
- **Gegenstände:** verdeckter Anteil, besonders Gegenstände mitten auf dem Text.
- Buchlage (gedreht, angeschnitten), Zeilen nicht gerade, abweichende Seitengröße, Glanz, ungleichmäßiges Licht,
  unsichere Texterkennung, **fehlende/doppelte Seiten** anhand der gedruckten Seitenzahlen.

## Papierstruktur

Wo Gegenstände entfernt wurden, wird die Papierfarbe aus der Umgebung fortgesetzt und die Papierstruktur
(Fasern, Körnung) aus echten Papierstellen nachgebildet. Abschalten: `./bookscan-run set <p> paper_texture false`.

## Tipps für gute Scans

- **Unterlage:** dunkel und matt ist ideal. Eine Schneidematte mit 1-cm-Raster ist sogar ein Vorteil: das Programm
  liest daraus den Maßstab (echte Seitengröße im PDF), egal wie hoch der Scanner eingestellt ist.
- **Beschwerer:** möglichst auf den Rand oder in die Ecken legen. Sie werden automatisch herausgerechnet, aber Text
  darunter kann nicht wiederhergestellt werden.
- **Licht:** auf die Ampel achten; bei Glanz die Lampe eine Stufe dunkler.

## Test ohne Scanner

```sh
.venv/bin/python -m tests.synth Testbuch 8   # synthetisches Buch mit Wölbung, Versatz, Lampenkegeln
./bookscan-run export Testbuch
```
