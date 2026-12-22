"""A small QR code writer (byte mode, error correction M, versions 1 to 9: up to 180 characters), enough for an address.
No package needed. `matrix(text)` gives the modules as rows of booleans, `svg(text)` a picture of it."""
from __future__ import annotations

# (data codewords, error correction codewords per block, blocks in group 1, data per block in group 1, blocks in group 2, data per block in group 2)
M_TABLE = {1: (16, 10, 1, 16, 0, 0), 2: (28, 16, 1, 28, 0, 0), 3: (44, 26, 1, 44, 0, 0), 4: (64, 18, 2, 32, 0, 0), 5: (86, 24, 2, 43, 0, 0),
           6: (108, 16, 4, 27, 0, 0), 7: (124, 18, 4, 31, 0, 0), 8: (154, 22, 2, 38, 2, 39), 9: (182, 22, 3, 36, 2, 37)}
ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46]}

_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i], _LOG[_x] = _x, _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a: int, b: int) -> int:
    return 0 if not a or not b else _EXP[_LOG[a] + _LOG[b]]


def _rs(data: list[int], n: int) -> list[int]:
    gen = [1]
    for i in range(n):
        nxt = [0] * (len(gen) + 1)
        for j, c in enumerate(gen):
            nxt[j] ^= c
            nxt[j + 1] ^= _mul(c, _EXP[i])
        gen = nxt
    rem = [0] * n
    for byte in data:
        f = byte ^ rem[0]
        rem = rem[1:] + [0]
        for i in range(n):
            rem[i] ^= _mul(gen[i + 1], f)
    return rem


def _bits(text: str, version: int) -> list[int]:
    raw = text.encode("utf-8")
    out: list[int] = []

    def put(value: int, n: int):
        out.extend((value >> (n - 1 - i)) & 1 for i in range(n))
    put(0b0100, 4)
    put(len(raw), 8 if version < 10 else 16)
    for b in raw:
        put(b, 8)
    cap = M_TABLE[version][0] * 8
    put(0, min(4, cap - len(out)))
    while len(out) % 8:
        out.append(0)
    pad = [0xEC, 0x11]
    i = 0
    while len(out) < cap:
        put(pad[i % 2], 8)
        i += 1
    return out


def _codewords(text: str, version: int) -> list[int]:
    bits = _bits(text, version)
    data = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    _, ecn, g1, d1, g2, d2 = M_TABLE[version]
    blocks, pos = [], 0
    for count, size in ((g1, d1), (g2, d2)):
        for _ in range(count):
            blocks.append(data[pos:pos + size])
            pos += size
    ecs = [_rs(b, ecn) for b in blocks]
    out = []
    for i in range(max(len(b) for b in blocks)):
        out += [b[i] for b in blocks if i < len(b)]
    for i in range(ecn):
        out += [e[i] for e in ecs]
    return out


def _format_bits(mask: int) -> int:
    data = (0b00 << 3) | mask                      # error correction M is 00
    rem = data << 10
    for i in range(14, 9, -1):
        if rem >> i & 1:
            rem ^= 0x537 << (i - 10)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version: int) -> int:
    rem = version << 12
    for i in range(17, 11, -1):
        if rem >> i & 1:
            rem ^= 0x1F25 << (i - 12)
    return (version << 12) | rem


def _build(version: int, words: list[int], mask: int) -> list[list[bool]]:
    n = 17 + 4 * version
    m = [[False] * n for _ in range(n)]
    fixed = [[False] * n for _ in range(n)]

    def setm(x, y, v, fix=True):
        m[y][x] = v
        if fix:
            fixed[y][x] = True
    for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):                      # finder patterns with their separators
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < n and 0 <= y < n:
                    d = max(abs(dx), abs(dy))
                    setm(x, y, d not in (2, 4))
    for i in range(8, n - 8):                                            # timing
        setm(i, 6, i % 2 == 0)
        setm(6, i, i % 2 == 0)
    pts = ALIGN[version]
    for ay in pts:
        for ax in pts:
            if (ax, ay) in ((6, 6), (6, pts[-1]), (pts[-1], 6)) and len(pts) > 1 and not (ax == pts[-1] and ay == pts[-1]):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    setm(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
    setm(8, n - 8, True)                                                 # the dark module
    f = _format_bits(mask)
    for i in range(15):
        bit = bool(f >> i & 1)
        if i < 6:
            setm(8, i, bit)
        elif i < 8:
            setm(8, i + 1, bit)
        else:
            setm(8, n - 15 + i, bit)
        if i < 8:
            setm(n - 1 - i, 8, bit)
        elif i < 9:
            setm(15 - i, 8, bit)
        else:
            setm(15 - i - 1, 8, bit)
    if version >= 7:
        v = _version_bits(version)
        for i in range(18):
            bit = bool(v >> i & 1)
            setm(n - 11 + i % 3, i // 3, bit)
            setm(i // 3, n - 11 + i % 3, bit)
    bits = [w >> (7 - i) & 1 for w in words for i in range(8)]
    k, up, x = 0, True, n - 1
    while x > 0:
        if x == 6:
            x -= 1
        for step in range(n):
            y = n - 1 - step if up else step
            for xx in (x, x - 1):
                if fixed[y][xx]:
                    continue
                bit = bool(bits[k]) if k < len(bits) else False
                k += 1
                if [(xx + y) % 2 == 0, y % 2 == 0, xx % 3 == 0, (xx + y) % 3 == 0, (y // 2 + xx // 3) % 2 == 0,
                    (xx * y) % 2 + (xx * y) % 3 == 0, ((xx * y) % 2 + (xx * y) % 3) % 2 == 0, ((xx + y) % 2 + (xx * y) % 3) % 2 == 0][mask]:
                    bit = not bit
                m[y][xx] = bit
        up = not up
        x -= 2
    return m


def _penalty(m: list[list[bool]]) -> int:
    n, score = len(m), 0
    for grid in (m, [list(r) for r in zip(*m)]):
        for row in grid:
            run = 1
            for i in range(1, n):
                if row[i] == row[i - 1]:
                    run += 1
                else:
                    score += run - 2 if run >= 5 else 0
                    run = 1
            score += run - 2 if run >= 5 else 0
    for y in range(n - 1):
        for x in range(n - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                score += 3
    dark = sum(map(sum, m))
    return score + abs(dark * 100 // (n * n) - 50) // 5 * 10


def matrix(text: str) -> list[list[bool]]:
    size = len(text.encode("utf-8"))
    version = next((v for v in M_TABLE if size + 2 <= M_TABLE[v][0]), None)
    if version is None:
        raise ValueError("The text is too long for this small QR writer")
    words = _codewords(text, version)
    return min((_build(version, words, mask) for mask in range(8)), key=_penalty)


def svg(text: str, quiet: int = 3) -> str:
    m = matrix(text)
    n = len(m) + 2 * quiet
    cells = "".join(f"M{x + quiet},{y + quiet}h1v1h-1z" for y, row in enumerate(m) for x, d in enumerate(row) if d)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges"><rect width="{n}" height="{n}" fill="#fff"/>'
            f'<path d="{cells}" fill="#000"/></svg>')
