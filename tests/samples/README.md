# Sample texts and generated sample pages

One short passage and one generated "scan" per interface language (20 languages). Nothing here comes from a real book or a real photo: the texts
were written for jbs, the pictures are rendered and then degraded (paper tone, a small turn, shading, noise, blur) with a fixed random seed.

- `texts.py`: the passages. Add a language there when one is added to the program.
- `make_samples.py`: makes `pages/<code>.jpg` and `pages/<code>.txt` (`--force` makes all again). The pages are kept, so they do not have to be made again.
- `compare_samples.py`: reads every page with Tesseract and compares it with the text; `baseline.json` holds the scores of the last accepted run
  (`--accept` takes the current run). Use it before and after a change to compare algorithms.
