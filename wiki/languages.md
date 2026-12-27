# Languages

jbs has three kinds of language support. They are independent: a book in any language can be scanned and read with any interface language.

| Kind | What it is | Where |
|---|---|---|
| Interface | the texts of the program | `bookscan/web/lang/<code>.json` |
| Text recognition (OCR) | Tesseract language data per book (`ocr_langs`) | `jbs preflight`, `jbs orient` recommend packs by the book's language and script |
| Headings | words that start an index, bibliography or list of figures | `bookscan/text/headings.json` |

## Interface languages

| Language | Status |
|---|---|
| English, Deutsch, Español, Irish | ready |
| Français, Italiano, Nederlands, Português (Portugal), Polski, Čeština, Svenska, Dansk, Suomi, Magyar, Română, Türkçe, Русский, Українська, Ελληνικά, Български | beta (complete, not yet read through by a native speaker) |
| Português (Brasil), Español (México) | beta, only the texts that differ from Português (Portugal) and Español; the rest comes from there |

Marked **beta** in the language menu means: complete or nearly, but not read through by a native speaker yet. Missing texts fall back to English.

The interface fetches only the language you choose (and its base), never all of them.

## Adding a language

`./jbs lang new fr --name "Français" --speech fr-FR` writes the file; translate the values, never the keys; `./jbs lang check` shows what is missing, which placeholders differ and which short texts run much longer than in English. Close variants can hold only their differences: `./jbs lang new pt-BR --name "Português (Brasil)" --base pt-PT`; `./jbs lang show pt-BR` lists what is own and what is inherited, `./jbs lang fork pt-BR` makes it independent. Details: `bookscan/web/lang/README.md`.

## Order of the next languages

Latin-script languages of Europe first (Polish, Czech, Swedish, Danish, then Finnish, Hungarian, Romanian, Turkish, and so on), then Cyrillic and Greek, right-to-left scripts, East Asia, South Asia and Africa. Every language needs the interface file, the Tesseract pack, the heading words and a check by someone who reads it.

## Text recognition

The packages carry the Tesseract data for German, English, Spanish, Irish, French, Italian, Dutch, Portuguese, Polish, Czech, Swedish and Danish; with the source folder or Homebrew the data of your own Tesseract is used (`jbs doctor` says what is missing). Other languages are loaded one at a time on a click in Components (or `jbs langdata get <pack>`) from the project's GitHub page; the *fulloffline* packages carry all of them. jbs never fetches language data by itself. `jbs preflight` warns when the language of the book is not among `ocr_langs`, and `jbs orient` recommends packs for Fraktur, Greek, Cyrillic, Hebrew and other scripts.
