# Processing

`process` (or `export`) runs these stages. Results are cached by a hash of raw image, settings, overrides and code
version.

1. **Geometry** (per capture, in parallel): lamp profile; find the book; find the gutter at the notch of the book
   outline and refine it so that it crosses no print; detect text lines and page edges; fit a curvature model (weak
   pages borrow from neighbours); dewarp at full resolution; cut at the fold (two pages of print that come out clearly unequal in width make it look for a better fold); deskew and straighten the margins. Cleaning the outer margin never takes thinly set print with it, such as the page number column of a contents page. Every export makes sure of it: each word that was read on a page must still stand on the finished one. A page that lost some is drawn again with its margins left alone, and what is missing even then is listed as a finding with the words.
   A page edge ends where it breaks away steeply: a light sleeve against the corner is not taken for paper.
   The model is implemented in `imaging/geometry.py`.
2. **Light and shadow:** estimate the illumination without objects and pictures, remove gutter and hand shadows,
   white-balance to the paper. Picture areas are protected, and so are a grey
   band across the head of the page and the box with the chapter number that hangs from it.
3. **Objects:** detect clamps, weights, fingers by colour, darkness and shape; fill with paper colour and texture.
   Candidates entirely inside the page are never removed.
4. **Cleanup:** remove dark fragments outside text, header, page number and pictures; report larger ones.
5. **Layout:** one target layout for the whole book (left and right separately, smoothed), text block centred.
6. **Render:** colour (denoise, tones, upscale, sharpen), gray, and 600 dpi black/white with dithered pictures.

`debug/` holds an analysis overlay per capture and a flip book that makes jumping pages obvious.

## Never made twice, never out of date

There is no button to recompute everything, because none is needed. Before every export jbs looks at each kept result:

- **Still right?** A finished page counts only as long as the straightened page, its place, the settings and the image code are the ones it was made with. Whatever changed is made again, the rest is kept.
- **Complete?** Every kept picture and text file must have been written to its end. What a crash, a full disk or a lost connection left half-done is made again.
- **A few pages added** (a missing page, a retake): the type area of a book is placed by the median of all pages, so every added page moves it by hundredths of a millimetre. The other pages keep their common place, together and by no more than half a millimetre, instead of being made again. How the pages lie to each other does not change. With a larger difference the whole book is laid out and made anew.
- **The check** reads and judges the straightened pages and makes no finished pictures; that is the work of the export. Something dark at the edge of a finished page can only be reported once its picture exists.

On the command line `--force` still makes everything from the raw pictures (for comparing versions of the program).

## Small steps: pause, continue, redo, measure

Processing and export are many small steps: a capture straightened, a page rendered or read, a block of the PDF. Every finished step is kept.

- **Pause / Continue** (bar under the header): the job waits between two steps. **Cancel** ends it; the next start takes up where it stopped, also after closing the program.
- **Time left** comes from what each stage takes on this computer (measured in earlier runs and in this one). Steps already done turn out quicker, so it errs on the long side.
- **Redo a part:** `jbs redo <project> --pages 3,5-7 --from render` (or `--chapter 2`, from `geometry`, `render` or `ocr`), then export: only these are made again.
- **Where the time goes:** `jbs perf <project>`, or `GET /api/projects/{name}/perf`.
- **A fine record of the last export:** every export or processing run started from the web interface writes `cache/timeline.jsonl` (four rows a second: stage, units, percentage, time left, whether the camera was scanning, load, free memory) and replaces the record of the run before. `jbs timeline <project>` shows the time per stage, how far the promised end was from the real one, and jumps of the clock.
- **Chapters:** the PDFs are built in blocks that begin with the chapters, so a change in one chapter leaves the other blocks as they are.
- **Read once:** the second reading of a table or a picture and the LaTeX of a formula are remembered by the pixels that went in.

Pages are not split further for text recognition: reading a page paragraph by paragraph was measured slower and no better than reading it whole.

**Sideways tables.** A table printed sideways on an upright page used to be read as noise. A page that was read badly (average confidence below about 78 %) is read once more turned a quarter each way; where one turn finds clearly more words, those lines are added to the reading with their text angle, and the noise they replace is dropped. The invisible text layer of the PDF writes them rotated, so search and copy work. Measured on two sideways table pages of the Assembler book: confidence 43 % and 46 % became 90 % and 92 %. Pages that read well never pay for the extra passes.

**Photographed twice.** At export, pages that were photographed twice in a row (also without a readable page number: front matter, blank-looking pages, drawings) are made once: the sharper shot stays at the place, the other goes to the bin and comes back with `jbs repair --undo`. The match is by content (the same features at consistent places, over 30 %; different pages stay below 10 %), the two shots lie within eight captures and show the same parts; a shot of an unfolded flap is not a second shot. Setting `drop_duplicates` (on by default; with repair mode *ask* the doubles only wait for your question). While scanning, a hand-taken shot that shows pages already in the book says so at once; it is kept, the export decides.

**Where a page lies on its sheet.** Many books print a thin line under the running head. It is the same line on every page, so jbs holds the book by it: its length gives the size of the type (a thick book comes nearer to the camera while it is turned), its ends the column and its height the height, left and right alike. The sheet is as high as the paper of the book.

- **Size.** Many lines are found only in part, and dirt or a mat can widen the print. What counts is the value on which the lines and the print of the neighbouring pages agree; the height of the paper is asked only in books where it proves right.
- **Height.** Straightening makes some pages a few percent too tall or too low. The distance from the line to the page number, the height of the paper and the spacing of the lines tell by how much, and the page gets that height back. Readings that contradict each other change nothing. The invisible text of the PDF follows.
- **Books without such a line** are placed by their text blocks as before, with left and right brought to one height. A page is never enlarged past the usual width of the column.
- **Print beyond the sheet** is reported from the words that were read, so dirt beside a page raises no alarm.

**What the book lacks and the bin has.** Every check and every export looks through the bin: a shot that fills a gap in the page numbers, or shows a page no other shot shows, comes back into its place. A page photographed while it was being turned gives way to a shot of it lying flat. A sheet much wider than the pages is treated as one that folds out, the shot of it folded in as the flap. Each shot comes back once; if you put it into the bin again, it stays there.

**Covers from several poor shots.** Photograph a cover as often as you like, askew, with the lamp in the varnish, partly outside the picture: jbs recognises that a closed book lies there, cuts every shot out along the book and makes one picture of all shots of the same side. The shot that shows the whole cover, lying square, gives the frame; where the lamp washed it out, the print comes from the others, also from one held up at a slant. A hand holding the book by its edge does not count against a shot. A dark cover that melts into a dark mat gets its height from the shape of the book. The side with a barcode is the back, the one with the title the front; without either, a cover taken after the last page is the back. What you set by hand stays, and the shots that were used up are in the bin of the book.

**Equal precision.** The program holds every page and every chapter to the same standard. The quality report has a section *Equal precision*: per chapter (from the table of contents, else blocks of 25 pages) how surely the text was read, how far the type area's top lies from its usual place, how exactly the lines were straightened and how many findings there are per page; a stretch that stands out is named. A printed head band (grey bar with the running head) never counts as text, so the type area starts at the first line of the body whether or not the page edge cuts into the band (Cryptography chapters 9 to 13 used to sit 12 mm higher than the rest; the top of the type area now varies by 0.3 mm instead of 1.6 mm).

For programs: `POST /api/jobs/{id}/pause` and `/resume`; `POST /api/projects/{name}/jobs` accepts `"redo": {"pages": "3-5", "from": "ocr"}` (or `"chapter": 2`).

## No AI in the pictures

jbs does not run page pictures through AI. No picture is generated, redrawn, completed or upscaled by a neural network, and none is sent to a service. Straightening, light, contrast, sharpness, clean-up and the filling behind fingers are ordinary calculations with fixed rules (OpenCV): the same photograph with the same settings and the same version gives the same page.

The text recognition is a separate matter. Tesseract, which runs on your computer, uses a trained recogniser to read letters. It writes only the invisible text layer and the text files and changes nothing in the picture. An optional formula reader, which you install or connect yourself, likewise returns only text; if you connect one by its address, it gets the cut-outs of the formulas.

Words set anew in the page editor are built from letters of the same page or from a shipped font, and only where you ask for it. For pages without clean-up and without edits see [unaltered photo scan](export.md#unaltered-photo-scan).
