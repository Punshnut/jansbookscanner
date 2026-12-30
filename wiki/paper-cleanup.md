# Paper clean-up

A good scanner, good light and a high resolution show **more** of a page than the eye sees in an ordinary reading lamp: stains, a yellowish tint, shadows, a tide line, the pale
glow around every letter. jbs can even these out in the finished pages. The paper stays paper: its fibres and grain are kept, and so is every letter. The raw pictures are never touched.

You choose the strength in **Export > Paper** or in the settings (*Paper clean-up*), or on the command line with `--paper-clean`:

| Level | What it does | For |
|---|---|---|
| Off | nothing: the pages come out as the camera and the tone correction made them | archive copies, "true to the original" |
| Gentle (default; `light` on the command line) | evens out shading, tint and the print of the other side that shows through (little to nothing of it is left), removes the light halos around the print | reading and sharing |
| Normal | the paper has one tone all over, in the margins and between the lines: nothing of the other side is left, in grey or in colour | thin paper, most books |
| Strong | also clears faint marks close to the letters | dirty or very blotchy originals |

The *Archive* preset is always off. Colour, grey and black and white pages get the same treatment; the black and white version gains most from the quieter background (a cleaner threshold, fewer specks).

## Why you see more flaws with better equipment (an idea from photography)

- **Dynamic range and resolution.** A sensor records differences the eye does not separate in the moment. The eye averages over area and time, a picture does not.
- **Micro contrast.** Sharpening and strong tone curves magnify small differences. A stain that was 2 % of brightness in the book becomes 6 to 10 % after the black point is set: visible.
- **Raking light.** Light from the side shows every fold, wave and fibre. A flat lamp hides them, good light "models" the paper.
- **Light times paper.** Every picture is the paper and its print multiplied by the light. Light, tint and stains work like a slowly changing veil over the page.

## How jbs does it (frequency separation, as in portrait retouching)

Retouchers split a picture into the *coarse tones* (colour, shadow, gradients) and the *fine texture* (pores, fibres), and smooth only the coarse tones. jbs does the same with the page:

1. It finds the print and a safety margin around it, and protects pictures and coloured marks (stamps, pencil).
2. From the paper far away from any print it estimates the **veil**: the light, the tint and the stains.
3. It leads the veil toward an even paper tone, as far as the level says. What is printed in a pale tone is design, not a stain, and stays: a tinted box, the fields of a table with the white lines between them, a grey line below the running head. jbs knows a box by its four sharp sides and the empty, evenly filled border inside them; the shade under a paragraph and lines that show through have neither.
4. It puts the fine texture of the paper back on, and keeps every pixel of the print as it was.
5. A pale pixel next to a letter that is only an echo of the sharpening (a light halo, a faint dark ring) becomes paper; a faint hairline of a letter stays.

It works on the finished page pictures at export, so changing the level only renews the page pictures, not the straightening or the text recognition. The quality report says which level was used.

A page whose own print came out pale (a blurred shot, small grey letters) is noticed when the finished page is compared with the words that were read, and is drawn so that its print stays. In black and white such print is made as dark as the rest of the page.

Dark pictures get their own black: in a plot or a screen shot with pale lines on black, the ground of the picture is the black point, so that the fine lines stay visible. This does not depend on the level.
