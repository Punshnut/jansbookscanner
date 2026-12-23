# Processing

`process` (or `export`) runs these stages. Results are cached by a hash of raw image, settings, overrides and code
version.

1. **Geometry** (per capture, in parallel): lamp profile; find the book; find the gutter at the notch of the book
   outline and refine it so that it crosses no print; detect text lines and page edges; fit a curvature model (weak
   pages borrow from neighbours); dewarp at full resolution; cut at the fold; deskew and straighten the margins.
   The model is implemented in `imaging/geometry.py`.
2. **Light and shadow:** estimate the illumination without objects and pictures, remove gutter and hand shadows,
   white-balance to the paper. Picture areas are protected.
3. **Objects:** detect clamps, weights, fingers by colour, darkness and shape; fill with paper colour and texture.
   Candidates entirely inside the page are never removed.
4. **Cleanup:** remove dark fragments outside text, header, page number and pictures; report larger ones.
5. **Layout:** one target layout for the whole book (left and right separately, smoothed), text block centred.
6. **Render:** colour (denoise, tones, upscale, sharpen), gray, and 600 dpi black/white with dithered pictures.

`debug/` holds an analysis overlay per capture and a flip book that makes jumping pages obvious.

## Small steps: pause, continue, redo, measure

Processing and export are many small steps: a capture straightened, a page rendered or read, a block of the PDF. Every finished step is kept.

- **Pause / Continue** (bar under the header): the job waits between two steps. **Cancel** ends it; the next start takes up where it stopped, also after closing the program.
- **Time left** comes from what each stage takes on this computer (measured in earlier runs and in this one). Steps already done turn out quicker, so it errs on the long side.
- **Redo a part:** `jbs redo <project> --pages 3,5-7 --from render` (or `--chapter 2`, from `geometry`, `render` or `ocr`), then export: only these are made again.
- **Where the time goes:** `jbs perf <project>`, or `GET /api/projects/{name}/perf`.
- **Chapters:** the PDFs are built in blocks that begin with the chapters, so a change in one chapter leaves the other blocks as they are.
- **Read once:** the second reading of a table or a picture and the LaTeX of a formula are remembered by the pixels that went in.

Pages are not split further for text recognition: reading a page paragraph by paragraph was measured slower and no better than reading it whole.

**Sideways tables.** A table printed sideways on an upright page used to be read as noise. A page that was read badly (average confidence below about 78 %) is read once more turned a quarter each way; where one turn finds clearly more words, those lines are added to the reading with their text angle, and the noise they replace is dropped. The invisible text layer of the PDF writes them rotated, so search and copy work. Measured on two sideways table pages of the Assembler book: confidence 43 % and 46 % became 90 % and 92 %. Pages that read well never pay for the extra passes.

For programs: `POST /api/jobs/{id}/pause` and `/resume`; `POST /api/projects/{name}/jobs` accepts `"redo": {"pages": "3-5", "from": "ocr"}` (or `"chapter": 2`).

