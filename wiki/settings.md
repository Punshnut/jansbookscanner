# Settings

Per project; defaults in `bookscan/core/config.py`. `jbs set <p> <key> <value>` or the **Settings** view. Invalid values
are rejected.

| Key | Default | Effect |
|---|---|---|
| `camera_name` | ET13S | camera by name |
| `width`, `height` | 4608, 3456 | capture size (`0` = maximum) |
| `jpeg_quality` | 95 | raw image quality |
| `page_identity` | on | recognise pages by content: no duplicates, a better shot replaces an older one |
| `background`, `power_save`, `mute` | check, off, off | work while scanning (`off` = only at export), fewer workers, silence everything |
| `expected_pages` | 0 | printed length of the book (0 = unknown): the scan screen shows progress and time left |
| `layout` | double | `double` / `single` |
| `mode` | auto | `auto` / `manual` |
| `auto_shots`, `auto_shot_gap_s` | 3, 0.35 | best-of-N |
| `motion_on`, `motion_off`, `settle_s` | 6.0, 1.8, 0.8 | page-turn detection |
| `duplicate_thresh` | 3.0 | below this it is the same page |
| `shift_second_shot` | on | second capture for maps and posters |
| `glare_second_shot` | on | further captures against reflections |
| `auto_spine` | on | recognise a standing book as its spine |
| `knock_trigger`, `knock_ratio` | off, 6.0 | capture on a knock (needs ffmpeg) |
| `pedal_keys` | page_down, … | keys treated as pedal |
| `sound`, `speech` | on, off | feedback |
| `auto_check_after_scan` | on | check when a scan ends |
| `dpi`, `field_width_mm`, `focal_factor` | auto, 460, 0.85 | scale and dewarping |
| `keep_paper_tone`, `paper_texture` | off, on | paper appearance |
| `workers` | 0 | processes; 0 = by cores and memory |
| `out_dpi`, `bw_dpi` | 400, 600 | output resolution |
| `denoise`, `sharpen`, `jpeg_out` | 3, 0.6, 90 | output quality |
| `ocr_langs`, `pdf_chunk` | deu+eng, 25 | OCR and PDF blocks |

Environment: `JBS_HOME` (project folder instead of `~/Scans`), `JBS_FAKE_CAMERA` (image or folder).
