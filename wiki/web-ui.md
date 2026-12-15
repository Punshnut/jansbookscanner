# Web UI

`jbs` opens **http://127.0.0.1:8765** (local only). The interface is available in English, German, Spanish and Irish; the  button opens a searchable language list.

- **Projects:** create and choose projects.
- **Scan:** live preview with overlay (book green, objects magenta, gutter orange), large status field, light
  indicator, auto/manual, page /  glossy /  cover, append / insert after / replace, latest captures, monitor mode.
  In auto mode the page already lying under the camera is captured at the start. Keys while scanning:
  **space** capture, **p** pause, **m** auto/manual, **u** undo.
- **Pages:** grid with page number, side and warnings. Detail view: raw image, page, analysis, before/after
  comparison; edit number, type and mode; move, delete, rescan. Drag and drop reorders. *Select* stitches several
  captures into one image.
- **Check:** findings with explanation, suggestion and links.
- **Export:** background job with progress, downloads, metadata, detected table of contents.
- **Library:** search across all exported books.
- **Settings:** per project.

Sound and speech come from the browser (`sound`, `speech`). Everything is also available through the [API](api.md).
