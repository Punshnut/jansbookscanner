# Translations

One JSON file per language; the file name is the language code (`de.json`, `fr.json`, …).

1. Copy `en.json` to `<code>.json`.
2. Set `_meta.name` (the language in its own words), `_meta.speech` (for spoken page numbers, e.g. `fr-FR`) and add
   yourself to `_meta.authors`.
3. Translate the **values**, never the keys. Keep placeholders such as `{n}`, `{pct:.0f}` or `$1` exactly as they are.
4. Tidy and check: `./jbs lang tidy` writes the file in the canonical order (sections fixed, texts sorted by their English key), `./jbs lang check` (how many texts are missing or not in English) and `python -m tests.test_i18n` (needs `node`).
5. Reload the web UI - the language appears in the menu. Then open a pull request.

For a right-to-left script add `"dir": "rtl"` to `_meta` (the layout has not been tried with one yet).

Missing entries are shown in English, so a partial translation already works.

| Section | Contents |
|---|---|
| `ui` | texts of the interface |
| `server`, `patterns` | status and error messages of the server (`patterns` have variable parts `$1`) |
| `words` | words inserted into patterns (left, right, colour names) |
| `issues` | findings of the checks: `[problem, suggestion]` |
| `reasons`, `parts` | building blocks of some findings |
