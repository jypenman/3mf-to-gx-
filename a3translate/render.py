"""Tiny software renderer (standard library only).

Draws a shaded 3/4 view of the Adventurer 3 bed with the parts on it.
Used for the 80 x 60 picture inside the .gx file (shown on the printer
screen) and for the bigger preview pictures in the report.
"""
import math
import struct
import zlib


def _proj(az=35.0, el=30.0):
    a, e = math.radians(az), math.radians(el)
    ca, sa, ce, se = math.cos(a), math.sin(a), math.cos(e), math.sin(e)

    def f(x, y, z):
        # rotate around Z, then tilt
        x1 = x * ca - y * sa
        y1 = x * sa + y * ca
        sx = x1
        sy = y1 * se + z * ce
        depth = y1 * ce - z * se
        return sx, sy, depth
    return f


def render(mesh, w, h, bed=150.0, bg=(235, 238, 242), part=(255, 140, 40), show_bed=True, max_tris=400000):
    """Return an RGB bytearray (top row first)."""
    P = _proj()
    img = bytearray(bg * (w * h))
    zbuf = [1e30] * (w * h)
    half = bed / 2
    verts_p = [P(*v) for v in mesh.verts] if mesh.verts else []
    top = max([v[2] for v in mesh.verts] + [15.0]) if mesh.verts else 15.0
    corners = [P(x, y, z) for x in (-half, half) for y in (-half, half) for z in (0, top)]
    pts = corners + verts_p
    minx, maxx = min(p[0] for p in pts), max(p[0] for p in pts)
    miny, maxy = min(p[1] for p in pts), max(p[1] for p in pts)
    if not show_bed and verts_p:
        minx, maxx = min(p[0] for p in verts_p), max(p[0] for p in verts_p)
        miny, maxy = min(p[1] for p in verts_p), max(p[1] for p in verts_p)
    sc = min((w - 4) / max(maxx - minx, 1e-6), (h - 4) / max(maxy - miny, 1e-6))
    ox = (w - (maxx - minx) * sc) / 2 - minx * sc
    oy = (h - (maxy - miny) * sc) / 2 + maxy * sc

    def to_px(p):
        return p[0] * sc + ox, oy - p[1] * sc, p[2]

    def tri(a, b, c, col):
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = a, b, c
        xmin, xmax = max(int(min(x0, x1, x2)), 0), min(int(max(x0, x1, x2)) + 1, w - 1)
        ymin, ymax = max(int(min(y0, y1, y2)), 0), min(int(max(y0, y1, y2)) + 1, h - 1)
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            if 0 <= int(x0) < w and 0 <= int(y0) < h:
                i = int(y0) * w + int(x0)
                if z0 < zbuf[i]:
                    zbuf[i] = z0
                    img[i * 3:i * 3 + 3] = bytes(col)
            return
        for py in range(ymin, ymax + 1):
            for px in range(xmin, xmax + 1):
                fx, fy = px + 0.5, py + 0.5
                l0 = ((y1 - y2) * (fx - x2) + (x2 - x1) * (fy - y2)) / den
                l1 = ((y2 - y0) * (fx - x2) + (x0 - x2) * (fy - y2)) / den
                l2 = 1 - l0 - l1
                if l0 < -0.01 or l1 < -0.01 or l2 < -0.01:
                    continue
                z = l0 * z0 + l1 * z1 + l2 * z2
                i = py * w + px
                if z < zbuf[i]:
                    zbuf[i] = z
                    img[i * 3:i * 3 + 3] = bytes(col)

    if show_bed:
        bc = (200, 205, 212)
        b = [to_px(P(x, y, 0)) for x, y in ((-half, -half), (half, -half), (half, half), (-half, half))]
        tri(b[0], b[1], b[2], bc)
        tri(b[0], b[2], b[3], bc)
        # grid lines every 25 mm
        for g in range(-75, 76, 25):
            for s in range(0, 151, 2):
                for (x, y) in ((g, -75 + s), (-75 + s, g)):
                    px, py, pz = to_px(P(x, y, 0))
                    if 0 <= int(px) < w and 0 <= int(py) < h:
                        i = int(py) * w + int(px)
                        zbuf[i] = pz
                        img[i * 3:i * 3 + 3] = bytes((170, 176, 186))
        # push bed slightly back so parts on it win the depth test
        zbuf = [z + 0.5 if z < 1e29 else z for z in zbuf]

    light = (-0.4, -0.5, 0.77)
    ln = math.sqrt(sum(c * c for c in light))
    light = tuple(c / ln for c in light)
    tris = mesh.tris
    step = max(1, len(tris) // max_tris)
    V = mesh.verts
    px_cache = [to_px(p) for p in verts_p]
    for t in tris[::step]:
        a, b, c = t
        va, vb, vc = V[a], V[b], V[c]
        ux, uy, uz = vb[0] - va[0], vb[1] - va[1], vb[2] - va[2]
        wx, wy, wz = vc[0] - va[0], vc[1] - va[1], vc[2] - va[2]
        nx, ny, nz = uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx
        nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        d = abs(nx * light[0] + ny * light[1] + nz * light[2]) / nl
        k = 0.35 + 0.65 * d
        col = tuple(min(255, int(ch * k)) for ch in part)
        tri(px_cache[a], px_cache[b], px_cache[c], col)
    return img


def to_bmp(rgb, w, h):
    """24-bit bottom-up BMP, as FlashForge expects (80x60 -> 14454 bytes)."""
    row = w * 3
    pad = (4 - row % 4) % 4
    data = bytearray()
    for y in range(h - 1, -1, -1):
        line = rgb[y * row:(y + 1) * row]
        for x in range(w):
            r, g, b = line[x * 3:x * 3 + 3]
            data += bytes((b, g, r))
        data += b"\0" * pad
    size = 54 + len(data)
    hdr = b"BM" + struct.pack("<IHHI", size, 0, 0, 54)
    dib = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(data), 3779, 3779, 0, 0)
    return hdr + dib + bytes(data)


def to_png(rgb, w, h):
    raw = b"".join(b"\0" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
