"""The mirror of the terminal: the ring keeps the newest text, answers "since", and the tee leaves the real stream alone."""
import io

from bookscan.core import termlog as TL


class Tty(io.StringIO):
    def isatty(self):
        return True


def main():
    r = TL.Ring(limit=20)
    for w in ("aaaa", "bbbb", "cccc"):
        r.add(w)
    a = r.since(0)
    assert a["text"] == "aaaabbbbcccc" and a["seq"] == 3 and not a["reset"]
    assert r.since(2)["text"] == "cccc" and r.since(3)["text"] == ""
    for w in ("dddd", "eeee", "ffff"):
        r.add(w)                                              # 24 characters: the oldest chunk is gone
    b = r.since(0)
    assert b["reset"] and b["text"] == "bbbbccccddddeeeeffff", b
    assert not r.since(2)["reset"] and r.since(2)["text"] == "ccccddddeeeeffff"
    real = Tty()
    ring = TL.Ring()
    t = TL.Tee(real, ring)
    t.write("hello\n")
    t.writelines(["a", "b"])
    assert real.getvalue() == "hello\nab" and ring.since(0)["text"] == "hello\nab"
    assert t.isatty() is True                                 # colour and progress bars stay on in a terminal
    with TL.terminal_only():
        t.write("only here\n")
    assert "only here" in real.getvalue() and "only here" not in ring.since(0)["text"]
    ring.add("")                                              # nothing: no new number
    assert ring.seq == 3
    print("termlog ok")


if __name__ == "__main__":
    main()
