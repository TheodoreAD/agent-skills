"""Whether a picture has a light ground. The desk is dark, always, and shows none that has.

A PNG and the first frame of a GIF can be looked into with what Python brings along. `why_not` therefore
refuses every other kind where somebody hands a picture in, and `desk.js` measures by the same rule whatever
reaches the page. `first_frame` is what the page shows of a film that was stopped.
"""

import struct
import zlib
from pathlib import Path
from typing import NamedTuple

LIGHT = 200  # of 255: from here on a point of the picture is light
MOST_LIGHT = 0.25  # the share of light points from which the ground counts as light
PAGE = 16  # how bright the page is, which shows through a transparent point
SAMPLES = 200  # points looked at along the shorter side
PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".bmp")
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}  # by the colour type of a PNG
GREY, PALETTE, GREY_ALPHA = 0, 3, 4
GIF_EXTRA, GIF_FRAME, GIF_END = 0x21, 0x2C, 0x3B  # what a part of a GIF begins with
GIF_CONTROL = 0xF9  # the extra that names the transparent colour
MOST_CODES = 4096


class UnreadableError(ValueError):
    """The file is no picture that can be looked into here."""


class _Png(NamedTuple):
    width: int
    height: int
    depth: int
    colour: int
    palette: bytes
    clear: bytes  # how solid each colour of the palette is
    data: bytes


def why_not(file: Path) -> str:
    """Why this picture may not be handed in, with the way out, or ""."""
    if file.suffix.lower() not in PICTURES:
        return ""  # a text or a page
    try:
        share = light_share(file)
    except UnreadableError as exc:
        return (
            f"{file.name} {exc}, so nobody can tell whether its ground is dark: save it as a plain PNG, a moving "
            "one as an animated PNG (Pillow: save('x.png', save_all=True, append_images=frames[1:]))"
        )
    return too_light(file.name, share)


def first_frame(content: bytes) -> bytes | None:
    """A GIF of the first frame alone. None for anything that is no film: another kind, one frame, or cut off."""
    if content[:6] not in (b"GIF87a", b"GIF89a"):
        return None
    try:
        at = 13 + _colours(content[10])
        ends = 0
        while content[at] != GIF_END:
            if content[at] == GIF_FRAME:
                if ends:
                    return content[:ends] + bytes([GIF_END])
                at += 11 + _colours(content[at + 9])  # the frame's place, its colours, and the size of its codes
                ends = at = _after_blocks(content, at)
            elif content[at] == GIF_EXTRA:
                at = _after_blocks(content, at + 2)
            else:
                return None
    except IndexError:
        return None
    return None


def _colours(flags: int) -> int:
    """The length of the colour table that a GIF's flags announce."""
    return 3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0


def _after_blocks(content: bytes, at: int) -> int:
    while content[at]:
        at += content[at] + 1
    return at + 1


def too_light(name: str, share: float) -> str:
    if share < MOST_LIGHT:
        return ""
    return (
        f"{name} has a light ground ({share:.0%} of it is light), and the desk is dark: "
        "draw it again with light lines and letters on a dark ground, such as #16181d"
    )


def light_share(file: Path) -> float:
    content = file.read_bytes()
    if content[:6] in (b"GIF87a", b"GIF89a"):
        return _gif_share(content)
    png = _parsed(content)
    step = max(1, min(png.width, png.height) // SAMPLES)
    light = seen = 0
    for number, row in enumerate(_rows(png)):
        if number % step:
            continue
        for x in range(0, png.width, step):
            light += _brightness(png, row, x) >= LIGHT
            seen += 1
    return light / seen


def _gif_share(content: bytes) -> float:
    """The share of light points in the first frame."""
    try:
        at, table, clear = 13 + _colours(content[10]), content[13 : 13 + _colours(content[10])], -1
        while content[at] == GIF_EXTRA:
            if content[at + 1] == GIF_CONTROL and content[at + 3] & 1:
                clear = content[at + 6]
            at = _after_blocks(content, at + 2)
        if content[at] != GIF_FRAME:
            raise UnreadableError("is a GIF without a picture")
        width, height, flags = struct.unpack("<HHB", content[at + 5 : at + 10])
        if own := _colours(flags):
            table = content[at + 10 : at + 10 + own]
        at += 10 + own
        codes, size, at = bytearray(), content[at], at + 1
        while content[at]:
            codes += content[at + 1 : at + 1 + content[at]]
            at += content[at] + 1
        points = _unpacked(codes, size, width * height)
        if not points or len(points) < width * height:
            raise UnreadableError("is a broken GIF")
        brightness = [
            PAGE if index == clear else _weighed(table[3 * index : 3 * index + 3]) for index in range(len(table) // 3)
        ]
        step = max(1, min(width, height) // SAMPLES)
        # An interlaced one has its rows in another order, which changes no share.
        seen = [points[y * width + x] for y in range(0, height, step) for x in range(0, width, step)]
        return sum(brightness[index] >= LIGHT for index in seen) / len(seen)
    except (IndexError, struct.error) as exc:
        raise UnreadableError("is a broken GIF") from exc


def _unpacked(data: bytes | bytearray, size: int, most: int) -> bytearray:
    """A GIF's points from its codes (LZW), at most about `most` of them."""
    clear, end = 1 << size, (1 << size) + 1
    first = [bytes([i & 255]) for i in range(clear)] + [b"", b""]
    table, width, before = first[:], size + 1, b""
    out, bits, held = bytearray(), 0, 0
    for byte in data:
        bits |= byte << held
        held += 8
        while held >= width:
            code = bits & ((1 << width) - 1)
            bits, held = bits >> width, held - width
            if code == end or len(out) >= most:
                return out
            if code == clear:
                table, width, before = first[:], size + 1, b""
                continue
            entry = before + before[:1] if before and code == len(table) else table[code]
            if before and len(table) < MOST_CODES:
                table.append(before + entry[:1])
                if len(table) == 1 << width and width < MOST_CODES.bit_length() - 1:
                    width += 1
            out += entry
            before = entry
    return out


def _weighed(colour: bytes) -> float:
    """0 to 255, as the eye weighs red, green and blue."""
    return 0.299 * colour[0] + 0.587 * colour[1] + 0.114 * colour[2]


def _parsed(content: bytes) -> _Png:
    if content[:8] != b"\x89PNG\r\n\x1a\n":
        raise UnreadableError("is no PNG")
    parts: dict[bytes, bytes] = {}
    at = 8
    while at + 8 <= len(content):
        size, kind = struct.unpack(">I4s", content[at : at + 8])
        parts[kind] = parts.get(kind, b"") + content[at + 8 : at + 8 + size]
        at += size + 12
    try:
        width, height, depth, colour, _, _, interlaced = struct.unpack(">IIBBBBB", parts[b"IHDR"])
        data = zlib.decompress(parts[b"IDAT"])
    except (KeyError, struct.error, zlib.error) as exc:
        raise UnreadableError("is a broken PNG") from exc
    if interlaced:
        raise UnreadableError("is an interlaced PNG")
    if colour not in CHANNELS or not width or not height:
        raise UnreadableError("is a broken PNG")
    png = _Png(width, height, depth, colour, parts.get(b"PLTE", b""), parts.get(b"tRNS", b""), data)
    if len(data) < (_line(png) + 1) * height:
        raise UnreadableError("is a broken PNG")
    return png


def _line(png: _Png) -> int:
    return (png.width * png.depth * CHANNELS[png.colour] + 7) // 8


def _rows(png: _Png):
    """Each row's bytes. A PNG stores what differs from the row above and the point to the left."""
    line = _line(png)
    back = max(1, png.depth * CHANNELS[png.colour] // 8)
    above = bytearray(line)
    for number in range(png.height):
        start = number * (line + 1)
        row = bytearray(png.data[start + 1 : start + 1 + line])
        _undo(png.data[start], row, above, back)
        yield row
        above = row


def _undo(kind: int, row: bytearray, above: bytearray, back: int) -> None:
    if kind == 1:
        for i in range(back, len(row)):
            row[i] = (row[i] + row[i - back]) & 255
    elif kind == 2:
        row[:] = bytes([(a + b) & 255 for a, b in zip(row, above, strict=True)])
    elif kind == 3:
        for i in range(len(row)):
            left = row[i - back] if i >= back else 0
            row[i] = (row[i] + (left + above[i]) // 2) & 255
    elif kind == 4:
        for i in range(len(row)):
            left, corner = (row[i - back], above[i - back]) if i >= back else (0, 0)
            up = above[i]
            to_left, to_up, to_corner = abs(up - corner), abs(left - corner), abs(left + up - 2 * corner)
            nearer = up if to_up <= to_corner else corner
            near = left if to_left <= to_up and to_left <= to_corner else nearer
            row[i] = (row[i] + near) & 255


def _brightness(png: _Png, row: bytearray, x: int) -> float:
    """0 to 255, as the eye weighs the colours, on the page's dark ground."""
    count, solid = CHANNELS[png.colour], 255
    if png.depth < 8:
        bits = x * png.depth
        value = row[bits // 8] >> (8 - png.depth - bits % 8) & ((1 << png.depth) - 1)
        point = [value if png.colour == PALETTE else value * 255 // ((1 << png.depth) - 1)]
    else:
        wide = png.depth // 8  # of 16 bits the upper 8 are enough
        point = [row[(x * count + i) * wide] for i in range(count)]
    if png.colour == PALETTE:
        index = point[0]
        solid = png.clear[index] if index < len(png.clear) else 255
        point = list(png.palette[3 * index : 3 * index + 3]) or [255]
    elif png.colour == GREY_ALPHA or count == 4:
        solid = point.pop()
    bright = point[0] if len(point) == 1 else _weighed(bytes(point[:3]))
    return (bright * solid + PAGE * (255 - solid)) / 255
