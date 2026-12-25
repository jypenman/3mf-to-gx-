"""Read a Bambu Studio / OrcaSlicer / plain 3MF file.

Pulls out:
  * every printable object as a triangle mesh, already moved/rotated/scaled
    the way the designer placed it (build item transform x component transforms)
  * which plate each object sits on (Bambu "plates")
  * the designer's print settings (Metadata/project_settings.config)
  * per-object and per-part setting overrides (Metadata/model_settings.config)
  * extras the translator must warn about: painted colours, variable layer
    height, height-range modifiers, custom G-code per layer.

Standard library only, so it runs on a stock Mac.
"""
import json
import re
import zipfile
import xml.etree.ElementTree as ET

NS_CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
NS_PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
C = "{%s}" % NS_CORE
P = "{%s}" % NS_PROD

IDENTITY = (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)


def parse_transform(s):
    """3MF transform string -> 12-tuple (row-major 3x3 then translation row)."""
    if not s:
        return IDENTITY
    v = [float(x) for x in s.split()]
    if len(v) != 12:
        return IDENTITY
    return tuple(v)


def mul(a, b):
    """Combine transforms: apply a first, then b (3MF convention p' = p*M)."""
    m = [0.0] * 12
    for r in range(3):
        for c in range(3):
            m[r * 3 + c] = sum(a[r * 3 + k] * b[k * 3 + c] for k in range(3))
    for c in range(3):
        m[9 + c] = sum(a[9 + k] * b[k * 3 + c] for k in range(3)) + b[9 + c]
    return tuple(m)


def apply(m, v):
    x, y, z = v
    return (x * m[0] + y * m[3] + z * m[6] + m[9],
            x * m[1] + y * m[4] + z * m[7] + m[10],
            x * m[2] + y * m[5] + z * m[8] + m[11])


class Mesh:
    """A plain triangle list: verts [(x,y,z)], tris [(i,j,k)]."""

    def __init__(self, verts=None, tris=None):
        self.verts = verts or []
        self.tris = tris or []
        self.painted = 0  # triangles carrying multi-colour paint

    def transformed(self, m):
        out = Mesh([apply(m, v) for v in self.verts], list(self.tris))
        out.painted = self.painted
        # a mirroring transform flips triangle winding; flip it back
        det = (m[0] * (m[4] * m[8] - m[5] * m[7]) - m[1] * (m[3] * m[8] - m[5] * m[6])
               + m[2] * (m[3] * m[7] - m[4] * m[6]))
        if det < 0:
            out.tris = [(a, c, b) for a, b, c in out.tris]
        return out

    def extend(self, other):
        off = len(self.verts)
        self.verts.extend(other.verts)
        self.tris.extend((a + off, b + off, c + off) for a, b, c in other.tris)
        self.painted += other.painted

    def bbox(self):
        if not self.verts:
            return (0, 0, 0), (0, 0, 0)
        xs, ys, zs = zip(*self.verts)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    def translate(self, dx, dy, dz):
        self.verts = [(x + dx, y + dy, z + dz) for x, y, z in self.verts]

    def scale(self, s):
        self.verts = [(x * s, y * s, z * s) for x, y, z in self.verts]


class Part:
    def __init__(self, mesh, subtype="normal_part", name="", settings=None, extruder=None):
        self.mesh = mesh
        self.subtype = subtype  # normal_part, modifier_part, negative_part, support_blocker...
        self.name = name
        self.settings = settings or {}
        self.extruder = extruder


class PrintObject:
    def __init__(self, obj_id, name):
        self.id = obj_id
        self.name = name
        self.parts = []          # Part list, meshes in world (designer bed) coords
        self.settings = {}       # per-object overrides
        self.extruder = None
        self.plate = 1
        self.instances = 1

    def solid_mesh(self):
        m = Mesh()
        for p in self.parts:
            if p.subtype == "normal_part":
                m.extend(p.mesh)
        return m


class Project:
    def __init__(self):
        self.objects = []
        self.settings = {}       # designer's full process/filament/printer config
        self.plates = {}         # plate number -> {"name":..., "objects":[ids]}
        self.app = ""
        self.title = ""
        self.designer = ""
        self.warnings = []
        self.extras = {}         # variable layer height etc.
        self.thumbnails = {}     # name -> png bytes (designer's renders)
        self.source = ""

    # handy getters -------------------------------------------------------
    def setting(self, key, default=None):
        v = self.settings.get(key, default)
        if isinstance(v, list):
            return v[0] if v else default
        return v


def _read_mesh(obj_el):
    mesh_el = obj_el.find(C + "mesh")
    if mesh_el is None:
        return None
    verts = []
    vs = mesh_el.find(C + "vertices")
    if vs is not None:
        for v in vs.iter(C + "vertex"):
            verts.append((float(v.get("x")), float(v.get("y")), float(v.get("z"))))
    tris = []
    painted = 0
    ts = mesh_el.find(C + "triangles")
    if ts is not None:
        for t in ts.iter(C + "triangle"):
            tris.append((int(t.get("v1")), int(t.get("v2")), int(t.get("v3"))))
            # Bambu stores colour painting as paint_color, Orca/Prusa as slic3rpe:mmu_segmentation
            if t.get("paint_color") or any(k.endswith("mmu_segmentation") for k in t.keys()):
                painted += 1
    m = Mesh(verts, tris)
    m.painted = painted
    return m


def _load_model_file(z, path, cache):
    """Parse one .model part file into {object_id: element}."""
    path = path.lstrip("/")
    if path in cache:
        return cache[path]
    root = ET.fromstring(z.read(path))
    objs = {}
    res = root.find(C + "resources")
    if res is not None:
        for o in res.findall(C + "object"):
            objs[o.get("id")] = o
    cache[path] = (root, objs)
    return cache[path]


def _parse_config_xml(text):
    """Metadata/model_settings.config -> {object_id: {...}}, plates."""
    objs, plates = {}, {}
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return objs, plates
    for o in root.findall("object"):
        d = {"settings": {}, "parts": []}
        for md in o.findall("metadata"):
            k, v = md.get("key"), md.get("value")
            if k is None:
                continue
            if k == "name":
                d["name"] = v
            elif k == "extruder":
                d["extruder"] = v
            else:
                d["settings"][k] = v
        for p in o.findall("part"):
            pd = {"id": p.get("id"), "subtype": p.get("subtype", "normal_part"), "settings": {}}
            for md in p.findall("metadata"):
                k, v = md.get("key"), md.get("value")
                if k in ("name",):
                    pd["name"] = v
                elif k == "extruder":
                    pd["extruder"] = v
                elif k in ("matrix", "source_file", "source_object_id", "source_volume_id",
                           "source_offset_x", "source_offset_y", "source_offset_z") or k is None:
                    pass
                else:
                    pd["settings"][k] = v
            d["parts"].append(pd)
        objs[o.get("id")] = d
    for pl in root.findall("plate"):
        info = {"objects": [], "name": ""}
        num = None
        for md in pl.findall("metadata"):
            if md.get("key") == "plater_id":
                num = int(md.get("value"))
            elif md.get("key") == "plater_name":
                info["name"] = md.get("value") or ""
        for mi in pl.findall("model_instance"):
            for md in mi.findall("metadata"):
                if md.get("key") == "object_id":
                    info["objects"].append(md.get("value"))
        if num is not None:
            plates[num] = info
    return objs, plates


IGNORED_OBJ_KEYS = {"face_count", "printable", "matrix"}


def load(path):
    pj = Project()
    pj.source = path
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        cache = {}
        root, top_objs = _load_model_file(z, "3D/3dmodel.model", cache)
        for md in root.findall(C + "metadata"):
            n = md.get("name", "")
            if n == "Application":
                pj.app = (md.text or "").strip()
            elif n == "Title":
                pj.title = (md.text or "").strip()
            elif n == "Designer":
                pj.designer = (md.text or "").strip()

        # ---- settings -------------------------------------------------------
        if "Metadata/project_settings.config" in names:
            raw = z.read("Metadata/project_settings.config").decode("utf-8", "replace")
            try:
                pj.settings = json.loads(raw) if raw.strip().startswith("{") else {}
            except json.JSONDecodeError:
                pj.settings = {}
            if not pj.settings and raw.strip():
                # older PrusaSlicer-style "; key = value" config
                for line in raw.splitlines():
                    m = re.match(r";?\s*([\w\-]+)\s*=\s*(.*)$", line)
                    if m:
                        pj.settings[m.group(1)] = m.group(2)
        elif "Metadata/Slic3r_PE.config" in names:
            for line in z.read("Metadata/Slic3r_PE.config").decode("utf-8", "replace").splitlines():
                m = re.match(r";\s*([\w\-]+)\s*=\s*(.*)$", line)
                if m:
                    pj.settings[m.group(1)] = m.group(2)
            pj.extras["prusa_config"] = True

        obj_cfg, plates = {}, {}
        for cfg_name in ("Metadata/model_settings.config", "Metadata/Slic3r_PE_model.config"):
            if cfg_name in names:
                obj_cfg, plates = _parse_config_xml(z.read(cfg_name))
                break

        for extra, label in (("Metadata/layer_heights_profile.txt", "variable_layer_height"),
                             ("Metadata/Slic3r_PE_layer_heights_profile.txt", "variable_layer_height"),
                             ("Metadata/layer_config_ranges.xml", "height_range_modifiers"),
                             ("Metadata/custom_gcode_per_layer.xml", "custom_gcode_per_layer")):
            if extra in names and z.read(extra).strip():
                pj.extras[label] = True
        for n in names:
            if re.match(r"Metadata/plate_\d+\.png$", n) or n == "Metadata/thumbnail.png":
                pj.thumbnails[n.split("/")[-1]] = z.read(n)

        # ---- geometry ------------------------------------------------------
        def build_obj(o_el, file_objs, model_path, m):
            """Yield (mesh, component_index) for an object element, recursing components."""
            mesh = _read_mesh(o_el)
            if mesh is not None:
                yield mesh.transformed(m)
                return
            comps = o_el.find(C + "components")
            if comps is None:
                return
            for comp in comps.findall(C + "component"):
                cm = mul(parse_transform(comp.get("transform")), m)
                cpath = comp.get(P + "path")
                if cpath:
                    _, fobjs = _load_model_file(z, cpath, cache)
                    child = fobjs.get(comp.get("objectid"))
                    if child is not None:
                        yield from build_obj(child, fobjs, cpath, cm)
                else:
                    child = file_objs.get(comp.get("objectid"))
                    if child is not None:
                        yield from build_obj(child, file_objs, model_path, cm)

        build = root.find(C + "build")
        items = build.findall(C + "item") if build is not None else []
        seen = {}
        for it in items:
            if it.get("printable", "1") == "0":
                continue
            oid = it.get("objectid")
            o_el = top_objs.get(oid)
            if o_el is None:
                continue
            m = parse_transform(it.get("transform"))
            cfg = obj_cfg.get(oid, {})
            name = cfg.get("name") or o_el.get("name") or ("Object %s" % oid)
            if oid in seen:  # second instance of the same object
                seen[oid].instances += 1
            po = PrintObject(oid, name)
            po.settings = {k: v for k, v in cfg.get("settings", {}).items() if k not in IGNORED_OBJ_KEYS}
            po.extruder = cfg.get("extruder")
            part_cfgs = cfg.get("parts", [])
            meshes = list(build_obj(o_el, top_objs, "3D/3dmodel.model", m))
            for i, mesh in enumerate(meshes):
                pc = part_cfgs[i] if i < len(part_cfgs) else {}
                po.parts.append(Part(mesh, pc.get("subtype", "normal_part"), pc.get("name", ""),
                                     pc.get("settings", {}), pc.get("extruder")))
            if not po.parts:
                continue
            for num, info in plates.items():
                if oid in info["objects"]:
                    po.plate = num
                    break
            seen.setdefault(oid, po)
            pj.objects.append(po)

        if plates:
            pj.plates = plates
        else:
            pj.plates = {1: {"objects": [o.id for o in pj.objects], "name": ""}}
    return pj


def summary(pj):
    """Short dict for the report."""
    out = []
    for o in pj.objects:
        lo, hi = o.solid_mesh().bbox()
        out.append({
            "name": o.name, "plate": o.plate,
            "size": tuple(round(hi[i] - lo[i], 1) for i in range(3)),
            "parts": len([p for p in o.parts if p.subtype == "normal_part"]),
            "modifiers": len([p for p in o.parts if p.subtype != "normal_part"]),
            "overrides": dict(o.settings),
            "painted": sum(p.mesh.painted for p in o.parts),
            "extruder": o.extruder,
            "triangles": sum(len(p.mesh.tris) for p in o.parts),
        })
    return out
