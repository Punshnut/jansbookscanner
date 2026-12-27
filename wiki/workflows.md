# One-off or long-running

jansbookscanner is meant for two ways of working. Both matter: what serves the long run stays out of the way of the first scan.

## One book or one huge document, once

Nothing to set up beyond the camera. Start `./jbs`, create a project, turn the pages, export.

- The scan view tells you what to do next, and says at once when a page was skipped.
- Before the book goes back, **Still open** (under *Book*) lists what can only be done while you still have it.
- A scan can stop and continue on another day.

Start here: [Quickstart](quickstart.md), then [Your first book](features.md#your-first-book).

## Many books, many days, large stacks

What helps today:

| | |
|---|---|
| **Projects** | One folder per book or batch; **Queue > Open in all books** shows what is open across all of them. |
| **Continue any time** | Sessions over days; finished work is kept, the database is backed up. |
| **Burst mode** | Quicker capture: many pictures, the best one counts ([scanning](scanning.md#burst-mode)). |
| **Export in one go** | **Queue > Open in all books** exports every book that is behind, one after the other. |
| **Work in the background** | Pages are straightened and read while you keep scanning. |
| **Hands stay on the paper** | Automatic capture, keys, pedal or remote, a full-screen monitor. |
| **Many documents in one go** | **New document** or a printed separator sheet: one PDF per document. |
| **Delivery and automation** | Folder, Paperless-ngx or Calibre targets, hooks after export, [command line](command-line.md) and [API](api.md). |
| **Traceable** | Checksums, `jbs provenance`, `jbs fsck`. |

## Receipts and bookkeeping

Loose sheets work with the `sheet` profile: one capture per page, searchable PDF, full text, delivery to a folder or Paperless-ngx.

Be aware of the limits:

- It was built and tried on books. How exact it is on A4 sheets and receipts has **not been measured**.
- Dates, amounts and senders are only suggested (for file names, from the first page): check them. There is no export for accounting software.
- It is **not certified** for legally compliant record keeping (in Germany: GoBD). Keep your originals unless you have checked what applies to you ([Legal notes](legal-notes.md)).

## Planned, not built yet

A guided first scan and a single "done" button; a queue that exports several books in a row; templates for the next book; an overview of all projects with bulk actions; a receipts profile with front and back sides, very long originals, suggested date, amount and sender, and CSV output; measurements with large batches.
