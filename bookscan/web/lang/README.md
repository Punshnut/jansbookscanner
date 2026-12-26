# Translations

One JSON file per language; the file name is the language code (`de.json`, `fr.json`, …).

1. Start the file with `./jbs lang new <code> --name "Français" --speech fr-FR` (a copy of `en.json`), or `--copy-from <code>` to start from a close language. Or copy `en.json` to `<code>.json` by hand.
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

## Languages with a base

A close variant (Brazilian Portuguese next to Portuguese, Mexican Spanish next to Spanish) does not need a full copy: `./jbs lang new pt-BR --name "Português (Brasil)" --base pt-PT` writes a file that holds only `_meta` (with `"base": "pt-PT"`). Put into it only the texts that differ; every other text comes from the base, and what neither has stays English. A correction in the base reaches the variant by itself.

- `./jbs lang show pt-BR` lists the whole table with the mark `own`, `inherited` or `missing`, to read a language through in one piece.
- `./jbs lang check` counts own and inherited texts separately.
- `./jbs lang fork pt-BR` makes the file independent (the inherited texts are written into it and the base is let go) once it differs in many places.

The interface fetches only the language that is chosen (and its base), never all of them.

`./jbs lang check` also lists texts whose placeholders differ from the English ones, and short texts that run much longer than in English.
