# Fonts for the reflowed PDF

jbs sets the reflowed PDF (`<name>_reflow.pdf`) in **Libertinus** (Serif for the text, Sans for small print and margins) by the
Libertinus Project Authors, <https://github.com/alerque/libertinus>.

- **Licence of the fonts:** SIL Open Font License 1.1 (`OFL.txt` in this folder). The OFL allows the fonts to be bundled, embedded and
  redistributed with software as long as they are not sold by themselves and the copyright notice and the licence travel with them. The program
  stays under the AGPL-3.0-or-later; the fonts are data files with their own free licence. Reserved font names ("Linux Libertine",
  "Biolinum", "STIX Fonts") are not used for anything modified here: the files are unchanged copies of the release.
- **Embedded in PDFs:** the OFL allows embedding fonts in documents; the PDFs made with them are not covered by the font licence.
- **No fonts from Google** and no fonts without a free licence are used.
- **Where the files come from:** `python3 scripts/fetch_fonts.py` downloads the release (`SOURCES.txt` records the address and the SHA-256) and
  copies the static TTF files and the licence texts here. `python3 scripts/fetch_fonts.py --check` says what is there.
- **Your own font:** a folder `fonts/` inside your Scans folder, with a `LibertinusSerif-Regular.ttf` style set, is used before these
  (setting `reflow_font`, see `wiki/export.md`).
