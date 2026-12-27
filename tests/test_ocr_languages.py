"""Round trip of text recognition per language: a known sentence is set with a font, read by Tesseract with the pack of the language, and
compared. It finds a missing or wrongly assigned pack without any photo of a book. Skipped where Tesseract or a suitable font is missing."""
import difflib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image, ImageDraw, ImageFont

from bookscan.core import languages as LG

SENTENCES = {                                     # a sentence with the typical letters of the language
    "en": "The quick brown fox jumps over the lazy dog.",
    "de": "Zwölf Boxkämpfer jagen Viktor quer über den großen Sylter Deich.",
    "es": "El veloz murciélago hindú comía feliz cardillo y kiwi.",
    "fr": "Portez ce vieux whisky au juge blond qui fume, à Noël, déjà.",
    "it": "Quel fez sghembo copre davanti, però già è più giù.",
    "nl": "Pa's wijze lynx bezag vroom het fikse aquaduct.",
    "hu": "Árvíztűrő tükörfúrógép, öt szép szál ezüstfenyő.",
    "tr": "Pijamalı hasta yağız şoföre çabucak güvendi.",
    "ru": "Съешь же ещё этих мягких французских булок, да выпей чаю.",
    "uk": "Чуєш їх, доцю, га? Кумедна ж ти, прощайся без ґольфів!",
    "el": "Ξεσκεπάζω την ψυχοφθόρα βδελυγμία.",
    "bg": "Ах, чудна българска земьо, полюшвай цъфтящи жита.",
    "ro": "Muzicologă în bej vând whisky și tequila, preț fix.",
    "fi": "Törkylempijävongahdus, pölkkyjä ja åkerihyppy.",
    "pl": "Pchnąć w tę łódź jeża lub osiem skrzyń fig, zażółć gęślą jaźń.",
    "cs": "Příliš žluťoučký kůň úpěl ďábelské ódy a pěl.",
    "sv": "Flygande bäckasiner söka hwila på mjuka tuvor, åt över ägg.",
    "da": "Quizdeltagerne spiste jordbær med fløde, mens cirkusklovnen Walther spillede på xylofon.",
    "pt-PT": "À noite, vovó Kowalsky vê o ímã cair no pé do pinguim queixoso e vovô põe açúcar no chá.",
}
FONTS = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf", "C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/dejavu/DejaVuSans.ttf", str(Path(__file__).resolve().parent.parent / "fonts" / "NotoSans-Regular.ttf")]
font = next((f for f in FONTS if Path(f).is_file()), None)
tess = shutil.which("tesseract")
if not tess or not font:
    print("SKIP no tesseract or no font")
    sys.exit(0)
have = set(subprocess.run([tess, "--list-langs"], capture_output=True, text=True).stdout.split())
bad = 0
for code, text in SENTENCES.items():
    pack = LG.tess_for(code)
    if pack not in have:
        print(f"SKIP {code}: pack {pack} not installed")
        continue
    img = Image.new("L", (2200, 160), 255)
    ImageDraw.Draw(img).text((30, 40), text, font=ImageFont.truetype(font, 56), fill=0)
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "line.png"
        img.save(f)
        got = subprocess.run([tess, str(f), "-", "-l", pack, "--psm", "7"], capture_output=True, text=True).stdout.strip()
    score = difflib.SequenceMatcher(None, text, got).ratio()
    good = score >= 0.93
    bad += 0 if good else 1
    print(("OK   " if good else "FAIL ") + f"{code} read with {pack}: {score:.2f}" + ("" if good else f"  got: {got!r}"))
sys.exit(1 if bad else 0)
