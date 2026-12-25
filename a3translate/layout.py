"""Fit the designer's plates onto the 150 x 150 x 150 mm Adventurer 3 bed.

Each Bambu plate becomes one or more Adventurer 3 plates:
  * if the plate's objects fit together as the designer laid them out, keep it
  * otherwise repack the objects (simple shelf packing, 5 mm gaps)
  * an object bigger than the bed on its own goes on its own plate and is
    flagged, with the scale that would make it fit
Coordinates: Adventurer 3 bed is centred on (0, 0), like OrcaSlicer's profile.
"""
from .threemf import Mesh

BED = 150.0
HEIGHT = 150.0
MARGIN = 3.0      # keep clear of the bed edge
GAP = 5.0         # between objects (room for a brim)


class Item:
    def __init__(self, obj):
        self.obj = obj
        lo, hi = obj.solid_mesh().bbox()
        self.lo, self.hi = lo, hi
        self.w, self.d, self.h = hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
        self.dx = self.dy = self.dz = 0.0   # move applied for the AD3 bed

    @property
    def too_big(self):
        usable = BED - 2 * MARGIN
        return (self.w > usable or self.d > usable) and (self.d > usable or self.w > usable), self.h > HEIGHT

    def fit_scale(self):
        usable = BED - 2 * MARGIN
        s = min(usable / max(self.w, 1e-6), usable / max(self.d, 1e-6), HEIGHT / max(self.h, 1e-6), 1.0)
        # allow rotating 90 degrees? footprint check uses the larger side either way
        return s


class Plate:
    def __init__(self, source_plate, label):
        self.source_plate = source_plate
        self.label = label
        self.items = []
        self.oversize = []   # (item, scale_needed)
        self.packed = False

    def mesh(self, solid_only=True):
        m = Mesh()
        for it in self.items:
            for p in it.obj.parts:
                if solid_only and p.subtype != "normal_part":
                    continue
                pm = Mesh(list(p.mesh.verts), list(p.mesh.tris))
                pm.translate(it.dx, it.dy, it.dz)
                m.extend(pm)
        return m


def _fits(items):
    lo = [min(i.lo[k] for i in items) for k in range(3)]
    hi = [max(i.hi[k] for i in items) for k in range(3)]
    return (hi[0] - lo[0] <= BED - 2 * MARGIN and hi[1] - lo[1] <= BED - 2 * MARGIN
            and max(i.h for i in items) <= HEIGHT), lo, hi


def _overlap(items):
    """True if any two footprints overlap (e.g. an assembled preview layout)."""
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if (a.lo[0] < b.hi[0] - 0.5 and b.lo[0] < a.hi[0] - 0.5 and
                    a.lo[1] < b.hi[1] - 0.5 and b.lo[1] < a.hi[1] - 0.5):
                return True
    return False


def _shelf_pack(items):
    """Pack items into as few beds as needed. Returns list of lists of items (positions set)."""
    usable = BED - 2 * MARGIN
    order = sorted(items, key=lambda i: (-i.d, -i.w))
    beds = []
    cur, x, y, shelf_d = [], 0.0, 0.0, 0.0
    for it in order:
        if x + it.w > usable + 1e-6:          # new shelf
            x, y, shelf_d = 0.0, y + shelf_d + GAP, 0.0
        if y + it.d > usable + 1e-6:          # new bed
            beds.append(cur)
            cur, x, y, shelf_d = [], 0.0, 0.0, 0.0
        it.dx = (-usable / 2 + x) - it.lo[0]
        it.dy = (usable / 2 - y - it.d) - it.lo[1]   # fill from the back
        it.dz = -it.lo[2]
        cur.append(it)
        x += it.w + GAP
        shelf_d = max(shelf_d, it.d)
    if cur:
        beds.append(cur)
    # centre each bed's content
    for bed in beds:
        lo = [min(i.lo[k] + (i.dx, i.dy, i.dz)[k] for i in bed) for k in range(2)]
        hi = [max(i.hi[k] + (i.dx, i.dy, i.dz)[k] for i in bed) for k in range(2)]
        cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
        for i in bed:
            i.dx -= cx
            i.dy -= cy
    return beds


def plan(project, scale_oversize=False):
    """Return list of Plate objects ready for the Adventurer 3."""
    plates = []
    by_plate = {}
    for o in project.objects:
        by_plate.setdefault(o.plate, []).append(o)
    for num in sorted(by_plate):
        items = [Item(o) for o in by_plate[num]]
        normal, big = [], []
        for it in items:
            usable = BED - 2 * MARGIN
            if max(it.w, it.d) > usable and not (it.w <= usable and it.d <= usable):
                big.append(it)
            elif it.h > HEIGHT:
                big.append(it)
            else:
                normal.append(it)
        if normal:
            ok, lo, hi = _fits(normal)
            if ok and not _overlap(normal):
                pl = Plate(num, "Plate %d" % num)
                cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
                for it in normal:
                    it.dx, it.dy, it.dz = -cx, -cy, -it.lo[2]
                pl.items = normal
                plates.append(pl)
            else:
                beds = _shelf_pack(normal)
                for k, bed in enumerate(beds):
                    pl = Plate(num, "Plate %d%s" % (num, "" if len(beds) == 1 else chr(ord("a") + k)))
                    pl.items = bed
                    pl.packed = True
                    plates.append(pl)
        for it in big:
            s = it.fit_scale()
            pl = Plate(num, "Plate %d - %s" % (num, it.obj.name))
            if scale_oversize:
                for p in it.obj.parts:
                    p.mesh.scale(s)
                it2 = Item(it.obj)
                it2.dx = -(it2.lo[0] + it2.hi[0]) / 2
                it2.dy = -(it2.lo[1] + it2.hi[1]) / 2
                it2.dz = -it2.lo[2]
                pl.items = [it2]
                pl.scaled = s
            else:
                it.dx = -(it.lo[0] + it.hi[0]) / 2
                it.dy = -(it.lo[1] + it.hi[1]) / 2
                it.dz = -it.lo[2]
                pl.items = [it]
                pl.oversize.append((it, s))
            plates.append(pl)
    return plates
