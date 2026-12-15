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
