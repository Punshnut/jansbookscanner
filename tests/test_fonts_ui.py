"""Interface fonts: the fetch script finds files in an archive wherever they lie, and the server hands out only the known font files."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_fonts as FF  # noqa: E402


def main():
    names = ["Inter-4.0/", "Inter-4.0/InterVariable.ttf", "__MACOSX/InterVariable.ttf", "extras/ttf/Inter-Regular.ttf", "LICENSE.txt"]
    assert FF.pick(names, "InterVariable.ttf") == "Inter-4.0/InterVariable.ttf"
    assert FF.pick(names, "LICENSE.txt") == "LICENSE.txt" and FF.pick(names, "Nope.ttf") is None
    assert set(FF.UI) == {"inter", "source"} and all(f["url"].startswith("https://") for f in FF.UI.values())
    src = (Path(__file__).resolve().parents[1] / "bookscan" / "app" / "server.py").read_text()
    rx = re.search(r're\.fullmatch\(r"(\(LibertinusSerif[^"]+)", name\)', src).group(1)
    for ok in ("LibertinusSerif-Bold.ttf", "ui/InterVariable.ttf", "ui/SourceSans3VF-Italic.ttf"):
        assert re.fullmatch(rx, ok), ok
    for bad in ("ui/../server.py", "ui/Other.ttf", "OFL.txt", "../x.ttf", "ui/InterVariable.ttf.py"):
        assert not re.fullmatch(rx, bad), bad
    print("interface fonts ok")


if __name__ == "__main__":
    main()
