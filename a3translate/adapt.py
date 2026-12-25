"""Turn a Bambu designer's print settings into Adventurer 3 settings.

Start point is OrcaSlicer's official "Flashforge Adventurer 3 Series 0.4 Nozzle"
machine, "0.20mm Standard @Flashforge AD3" process and the matching Flashforge
filament profile.  The designer's choices are then laid on top, one rule per
setting:

  KEEP    printer-independent choices (walls, infill, supports, seams, brim...)
          copied as-is, after a sanity range check
  CAP     speeds, accelerations, jerk, flow: use the designer's value or the
          Adventurer 3 limit, whichever is lower
  MACHINE printer hardware (bed size, retraction, start G-code...): always the
          Adventurer 3's own value; the designer's Bambu value is ignored
  FILAMENT temperatures, fans, cooling: Adventurer 3 profile for that filament
          type, held inside the nozzle's limit
  DROP    things the Adventurer 3 can't do (AMS colours, prime tower, chamber
          heating, arc moves...)

Every decision becomes a row in the report.
"""
import copy
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILES = os.path.join(HERE, "profiles")

NOZZLE_MAX = {"standard": 240, "hightemp": 265}
BED_MAX = 100
BED_SIZE = 150.0
MAX_HEIGHT = 150.0

# ---------------------------------------------------------------- helpers

def load_profile(name):
    with open(os.path.join(PROFILES, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def first(v):
    if isinstance(v, list):
        for x in v:
            if x not in ("", None, "nil"):
                return x
        return v[0] if v else None
    return v


def num(v):
    v = first(v)
    if v is None:
        return None
    s = str(v).strip().rstrip("%")
    try:
        return float(s)
    except ValueError:
        return None


def fmt(x):
    if isinstance(x, float):
        return ("%.3f" % x).rstrip("0").rstrip(".")
    return str(x)


def like(template, value):
    """Store value in the same shape (list / str) the AD3 profile uses."""
    if isinstance(template, list):
        n = max(1, len(template))
        return [fmt(value)] * n
    return fmt(value)


# ---------------------------------------------------------------- rule tables
# label shown in the report, key
KEEP = [
    ("Layer height", "layer_height", (0.06, 0.32)),
    ("First layer height", "initial_layer_print_height", (0.12, 0.32)),
    ("Wall loops", "wall_loops", (1, 12)),
    ("Top solid layers", "top_shell_layers", (0, 30)),
    ("Bottom solid layers", "bottom_shell_layers", (0, 30)),
    ("Top shell thickness", "top_shell_thickness", None),
    ("Bottom shell thickness", "bottom_shell_thickness", None),
    ("Infill density", "sparse_infill_density", (0, 100)),
    ("Infill pattern", "sparse_infill_pattern", None),
    ("Top surface pattern", "top_surface_pattern", None),
    ("Bottom surface pattern", "bottom_surface_pattern", None),
    ("Solid infill pattern", "internal_solid_infill_pattern", None),
    ("Infill direction", "infill_direction", None),
    ("Infill/wall overlap", "infill_wall_overlap", None),
    ("Wall generator", "wall_generator", None),
    ("Wall order", "wall_sequence", None),
    ("Only one wall on top", "only_one_wall_top", None),
    ("Detect thin walls", "detect_thin_wall", None),
    ("Seam position", "seam_position", None),
    ("Supports on", "enable_support", None),
    ("Support type", "support_type", None),
    ("Support style", "support_style", None),
    ("Support angle", "support_threshold_angle", (0, 90)),
    ("Supports from plate only", "support_on_build_plate_only", None),
    ("Support top gap", "support_top_z_distance", None),
    ("Support bottom gap", "support_bottom_z_distance", None),
    ("Support XY gap", "support_object_xy_distance", None),
    ("Support interface layers (top)", "support_interface_top_layers", None),
    ("Support interface layers (bottom)", "support_interface_bottom_layers", None),
    ("Support interface spacing", "support_interface_spacing", None),
    ("Support base pattern", "support_base_pattern", None),
    ("Support base spacing", "support_base_pattern_spacing", None),
    ("Tree branch angle", "tree_support_branch_angle", None),
    ("Tree wall count", "tree_support_wall_count", None),
    ("Brim type", "brim_type", None),
    ("Brim width", "brim_width", (0, 20)),
    ("Brim gap", "brim_object_gap", None),
    ("Skirt loops", "skirt_loops", None),
    ("Raft layers", "raft_layers", (0, 10)),
    ("Ironing", "ironing_type", None),
    ("Ironing flow", "ironing_flow", None),
    ("Ironing spacing", "ironing_spacing", None),
    ("Fuzzy skin", "fuzzy_skin", None),
    ("Fuzzy skin thickness", "fuzzy_skin_thickness", None),
    ("Fuzzy skin point distance", "fuzzy_skin_point_distance", None),
    ("Bridge flow", "bridge_flow", None),
    ("Thick bridges", "thick_bridges", None),
    ("Hole size fix", "xy_hole_compensation", None),
    ("Outline size fix", "xy_contour_compensation", None),
    ("Line width", "line_width", (0.3, 0.6)),
    ("Outer wall line width", "outer_wall_line_width", (0.3, 0.6)),
    ("Inner wall line width", "inner_wall_line_width", (0.3, 0.6)),
    ("Infill line width", "sparse_infill_line_width", (0.3, 0.7)),
    ("Top surface line width", "top_surface_line_width", (0.3, 0.6)),
    ("First layer line width", "initial_layer_line_width", (0.3, 0.7)),
    ("Vertical shell thickness check", "ensure_vertical_shell_thickness", None),
    ("Small area infill threshold", "minimum_sparse_infill_area", None),
]

CAP = [
    ("Outer wall speed", "outer_wall_speed"),
    ("Inner wall speed", "inner_wall_speed"),
    ("Infill speed", "sparse_infill_speed"),
    ("Solid infill speed", "internal_solid_infill_speed"),
    ("Top surface speed", "top_surface_speed"),
    ("Gap fill speed", "gap_infill_speed"),
    ("Support speed", "support_speed"),
    ("Support interface speed", "support_interface_speed"),
    ("Bridge speed", "bridge_speed"),
    ("Internal bridge speed", "internal_bridge_speed"),
    ("Travel speed", "travel_speed"),
    ("First layer speed", "initial_layer_speed"),
    ("First layer infill speed", "initial_layer_infill_speed"),
    ("Ironing speed", "ironing_speed"),
    ("Default acceleration", "default_acceleration"),
    ("Outer wall acceleration", "outer_wall_acceleration"),
    ("Inner wall acceleration", "inner_wall_acceleration"),
    ("Top surface acceleration", "top_surface_acceleration"),
    ("Infill acceleration", "sparse_infill_acceleration"),
    ("Solid infill acceleration", "internal_solid_infill_acceleration"),
    ("Travel acceleration", "travel_acceleration"),
    ("First layer acceleration", "initial_layer_acceleration"),
    ("Bridge acceleration", "bridge_acceleration"),
]

# Adventurer 3 ceilings used when the AD3 profile has no value for a CAP key.
CAP_DEFAULT = {"speed": 60, "acceleration": 500}

MACHINE = [
    ("Bed size", "printable_area", "Adventurer 3 bed is 150 x 150 mm"),
    ("Max print height", "printable_height", "Adventurer 3 prints up to 150 mm tall"),
    ("Retraction length", "retraction_length", "Retraction is set by the extruder, not the model"),
    ("Retraction speed", "retraction_speed", "Retraction is set by the extruder, not the model"),
    ("Z hop", "z_hop", "Uses the Adventurer 3 profile"),
    ("Elephant foot fix", "elefant_foot_compensation", "Depends on the bed and first layer squish of your printer"),
    ("Start / end G-code", "machine_start_gcode", "Adventurer 3 needs its own homing and heat-up commands"),
    ("Machine speed limits", "machine_max_speed_x", "Adventurer 3 tops out at 150 mm/s"),
    ("Machine acceleration limits", "machine_max_acceleration_x", "Adventurer 3 tops out at 500 mm/s²"),
    ("Pressure advance", "pressure_advance", "Adventurer 3 firmware doesn't use it"),
    ("Arc moves (G2/G3)", "enable_arc_fitting", "Turned off: plain straight moves are safest on Adventurer 3 firmware"),
    ("Label objects for skipping", "gcode_label_objects", "Not supported by Adventurer 3"),
    ("Thumbnail size", "thumbnails", "Adventurer 3 screen shows an 80 x 60 picture"),
]

DROP = [
    ("Prime / wipe tower", "enable_prime_tower", "Only needed for multi-colour swaps; Adventurer 3 has one filament"),
    ("Flush volumes", "flush_volumes_matrix", "AMS colour purging, not used"),
    ("Chamber temperature", "chamber_temperatures", "Adventurer 3 chamber isn't heated"),
    ("Timelapse", "timelapse_type", "Bambu camera feature"),
    ("Bed plate type", "curr_bed_type", "Bambu plate types don't apply; you use the flex plate with glue stick"),
    ("Spiral Z hop / Bambu lift types", "z_hop_types", "Uses Adventurer 3's lift setting"),
    ("Auxiliary fan", "additional_cooling_fan_speed", "Bambu side fan"),
    ("Exhaust fan", "activate_air_filtration", "Bambu exhaust filter"),
]

FILAMENT_KEYS = [
    ("Nozzle temperature", "nozzle_temperature"),
    ("First layer nozzle temperature", "nozzle_temperature_initial_layer"),
    ("Bed temperature", "hot_plate_temp"),
    ("First layer bed temperature", "hot_plate_temp_initial_layer"),
    ("Max flow (mm³/s)", "filament_max_volumetric_speed"),
    ("Fan max speed", "fan_max_speed"),
    ("Fan min speed", "fan_min_speed"),
    ("Fan off for first layers", "close_fan_the_first_x_layers"),
    ("Min layer time", "slow_down_layer_time"),
    ("Flow ratio", "filament_flow_ratio"),
]

# ---------------------------------------------------------------- filament

def filament_kind(settings, used_index=0):
    """Return (profile key, readable name, warnings)."""
    types = settings.get("filament_type") or []
    ids = settings.get("filament_settings_id") or []
    if isinstance(types, str):
        types = [types]
    if isinstance(ids, str):
        ids = [ids]
    t = (types[used_index] if used_index < len(types) else (types[0] if types else "PLA")) or "PLA"
    fid = (ids[used_index] if used_index < len(ids) else (ids[0] if ids else "")) or ""
    T = t.upper()
    warn = []
    if "SILK" in fid.upper() or "SILK" in T:
        key = "SILK"
    elif T.startswith("PLA"):
        key = "PLA"
    elif T.startswith("PET") or T == "PCTG":
        key = "PETG"
    elif T in ("ABS", "ASA", "HIPS"):
        key = "ABS"
        if T != "ABS":
            warn.append("%s mapped to the ABS profile; check temperatures for your spool" % T)
    elif T.startswith("TPU") or T.startswith("TPE"):
        key = "PLA"
        warn.append("Designer used %s. Flexible filament is hard on the Adventurer 3; settings fall back to PLA, so print TPU only at low speed and check manually" % T)
    else:
        key = "PLA"
        warn.append("Designer used %s, which the Adventurer 3 can't print (needs over 265 °C or a hardened nozzle). Settings fall back to PLA" % T)
    if "-CF" in T or "CF" in fid.upper().split():
        warn.append("Carbon-fibre filament wears out brass nozzles quickly")
    return key, t, fid, warn


# ---------------------------------------------------------------- main entry

class Result:
    def __init__(self):
        self.process = {}
        self.machine = {}
        self.filament = {}
        self.rows = []       # dict(label, designer, ad3, status, why)
        self.warnings = []
        self.notes = []
        self.filament_key = "PLA"
        self.nozzle = "standard"

    def add(self, label, designer, ad3, status, why=""):
        self.rows.append({"label": label, "designer": designer, "ad3": ad3, "status": status, "why": why})

    def combined(self):
        d = {}
        d.update(self.machine)
        d.update(self.process)
        d.update(self.filament)
        return d


def _show(v):
    v = first(v)
    return "" if v is None else str(v)


def adapt(project, nozzle="auto", filament_override=None):
    s = project.settings
    r = Result()
    machine = load_profile("machine")
    process = load_profile("process")

    # which filament slot do most objects use?
    used = {}
    for o in project.objects:
        e = o.extruder or "1"
        used[e] = used.get(e, 0) + 1
        for p in o.parts:
            if p.extruder and p.subtype == "normal_part":
                used[p.extruder] = used.get(p.extruder, 0) + 1
    main_slot = int(max(used, key=used.get)) - 1 if used else 0
    if filament_override:
        key, ftype, fid, fwarn = filament_override.upper(), filament_override, filament_override, []
    else:
        key, ftype, fid, fwarn = filament_kind(s, main_slot)
    r.filament_key = key
    r.warnings.extend(fwarn)
    filament = load_profile("filament_" + key)

    # nozzle choice
    want_temp = num(filament.get("nozzle_temperature")) or 210
    if nozzle == "auto":
        nozzle = "hightemp" if want_temp > NOZZLE_MAX["standard"] else "standard"
    r.nozzle = nozzle
    tmax = NOZZLE_MAX[nozzle]

    # ---- KEEP
    for label, k, rng in KEEP:
        if k not in s:
            continue
        dv = first(s[k])
        base = process.get(k, machine.get(k))
        if dv in (None, ""):
            continue
        if rng and num(dv) is not None:
            n = num(dv)
            lo, hi = rng
            pct = str(dv).endswith("%")
            if n < lo or n > hi:
                newv = min(max(n, lo), hi)
                process[k] = like(base, "%s%%" % fmt(newv) if pct else newv) if base is not None else (fmt(newv) + ("%" if pct else ""))
                r.add(label, _show(dv), _show(process[k]), "changed", "Outside what a 0.4 mm Adventurer 3 nozzle can do")
                continue
        process[k] = like(base, dv) if isinstance(base, list) else dv
        same = base is not None and _show(base) == _show(dv)
        r.add(label, _show(dv), _show(process[k]), "kept", "Designer's choice" + (" (same as Adventurer 3 default)" if same else ""))

    # ---- CAP speeds & accelerations
    for label, k in CAP:
        ad3 = num(process.get(k))
        if ad3 is None:
            ad3 = CAP_DEFAULT["acceleration" if "acceleration" in k else "speed"]
        if "acceleration" in k:
            ad3 = min(ad3, 500)
        dv = num(s.get(k)) if k in s else None
        if dv is None or dv <= 0:
            process[k] = like(process.get(k, ""), ad3)
            continue
        if dv <= ad3:
            process[k] = like(process.get(k, ""), dv)
            r.add(label, fmt(dv), fmt(dv), "kept", "Designer slowed it down already; within Adventurer 3 limits")
        else:
            process[k] = like(process.get(k, ""), ad3)
            r.add(label, fmt(dv), fmt(ad3), "changed", "Bambu runs much faster; capped at the Adventurer 3 profile value")

    # overhang speeds are absolute in Orca; keep the AD3 profile's
    for k in ("overhang_1_4_speed", "overhang_2_4_speed", "overhang_3_4_speed", "overhang_4_4_speed"):
        if k in s and num(s[k]) is not None and num(process.get(k)) is not None:
            process[k] = like(process[k], min(num(s[k]), num(process[k])))

    # ---- MACHINE
    for label, k, why in MACHINE:
        dv = s.get(k)
        av = machine.get(k, process.get(k))
        if k == "enable_arc_fitting":
            process[k] = "0"
            av = "0"
        if k == "gcode_label_objects":
            process[k] = "0"
            av = "0"
        if dv is None and av is None:
            continue
        if k in ("machine_start_gcode",):
            r.add(label, "Bambu start code" if dv else "", "Adventurer 3 start code", "machine", why)
            continue
        if k == "printable_area":
            r.add(label, _area(dv), "150 x 150 mm", "machine", why)
            continue
        r.add(label, _show(dv), _show(av), "machine", why)

    # ---- FILAMENT
    for label, k in FILAMENT_KEYS:
        dv = s.get(k)
        av = filament.get(k)
        if av is None:
            continue
        if k.startswith("nozzle_temperature"):
            t = num(av)
            if t > tmax:
                filament[k] = like(av, tmax)
                r.add(label, _show(dv), fmt(tmax), "changed",
                      "Adventurer 3 %s profile wants %s °C but your %s nozzle tops out at %d °C"
                      % (key, fmt(t), "standard" if nozzle == "standard" else "high-temp", tmax))
                continue
        if k.startswith("hot_plate_temp") and num(av) and num(av) > BED_MAX:
            filament[k] = like(av, BED_MAX)
            av = filament[k]
        if k == "filament_max_volumetric_speed" and num(dv) and num(dv) < num(av):
            filament[k] = like(av, num(dv))
            r.add(label, _show(dv), _show(filament[k]), "kept", "Designer limited flow further")
            continue
        status = "kept" if _show(dv) == _show(av) else "changed"
        why = {
            "nozzle_temperature": "Adventurer 3 %s profile; Bambu runs hotter to keep up with faster printing" % key,
            "nozzle_temperature_initial_layer": "Adventurer 3 %s profile" % key,
            "hot_plate_temp": "Adventurer 3 %s profile for its flex plate" % key,
            "hot_plate_temp_initial_layer": "Adventurer 3 %s profile" % key,
            "filament_max_volumetric_speed": "Adventurer 3 hotend can melt about 12 mm³/s",
        }.get(k, "Adventurer 3 %s profile" % key)
        if status == "kept":
            why = "Same on both printers"
        r.add(label, _show(dv), _show(av), status, why)
    # Bambu stores bed temp per plate type
    if "hot_plate_temp" not in s:
        for bk in ("textured_plate_temp", "cool_plate_temp", "eng_plate_temp"):
            if bk in s:
                r.add("Bed temperature", "%s (%s)" % (_show(s[bk]), bk.split("_")[0]), _show(filament.get("hot_plate_temp")), "changed", "Adventurer 3 %s profile" % key)
                break

    # ---- DROP
    for label, k, why in DROP:
        if k in s:
            r.add(label, _show(s[k]), "off", "dropped", why)
    process["enable_prime_tower"] = "0"
    process["print_sequence"] = "by layer"
    if first(s.get("print_sequence")) == "by object":
        r.add("Print one object at a time", "by object", "by layer", "changed",
              "Adventurer 3 print head clearance is too small for object-by-object printing")

    # ---- multi-colour (ignore slot numbers beyond the filaments the project defines)
    nfil = len(s.get("filament_type") or []) if isinstance(s.get("filament_type"), list) else 1
    slots = sorted(x for x in used if not nfil or int(x) <= nfil) or ["1"]
    painted = sum(p.mesh.painted for o in project.objects for p in o.parts)
    colours = s.get("filament_colour") or []
    if len(slots) > 1 or painted:
        cs = []
        for sl in slots:
            i = int(sl) - 1
            cs.append(colours[i] if i < len(colours) else "slot %s" % sl)
        msg = "This model is set up for %d filament colours (%s)" % (max(len(slots), 1), ", ".join(cs))
        if painted:
            msg += " and has painted colour areas"
        msg += ". The Adventurer 3 has one nozzle, so everything prints in one filament."
        if len(slots) > 1:
            msg += " Use \"split by colour\" to get one file per colour, print each in its own filament and glue them."
        r.warnings.append(msg)
        r.add("Multi-colour (AMS)", "%d colours" % max(len(slots), 1), "1 colour", "dropped", "Single-nozzle printer")

    # ---- extras that only survive in the OrcaSlicer path
    ex = project.extras
    if ex.get("variable_layer_height"):
        r.notes.append("Designer used variable layer height. It's kept in the adapted 3MF (OrcaSlicer) but lost in the STL for FlashPrint.")
    if ex.get("height_range_modifiers"):
        r.notes.append("Designer changed settings at certain heights. Kept in the adapted 3MF, lost in the STL.")
    if ex.get("custom_gcode_per_layer"):
        r.notes.append("Designer added custom G-code at certain layers. Colour changes and pauses stay in the adapted 3MF (OrcaSlicer uses the Adventurer 3 pause command); raw G-code written for a Bambu bed is removed. The STL and PrusaSlicer route drop all of it.")

    # per-object overrides: clamp speeds, list them
    r.object_overrides = []
    for o in project.objects:
        if o.settings:
            clean, changed = clamp_overrides(o.settings, process)
            r.object_overrides.append((o.name, o.settings, clean, changed))
            o.settings = clean
        for p in o.parts:
            if p.settings:
                clean, changed = clamp_overrides(p.settings, process)
                if changed:
                    r.object_overrides.append((o.name + " / " + (p.name or p.subtype), p.settings, clean, changed))
                p.settings = clean

    # tidy final profile identity
    process["name"] = "Adapted from %s" % (first(s.get("print_settings_id")) or "designer settings")
    # empty list = compatible with any printer, so OrcaSlicer's CLI never refuses the pair
    for d in (process, filament):
        d["compatible_printers"] = []
        d["compatible_printers_condition"] = ""
    process["print_settings_id"] = process["name"]
    r.machine, r.process, r.filament = machine, process, filament
    r.designer_printer = first(s.get("printer_settings_id")) or first(s.get("printer_model")) or "unknown printer"
    r.designer_process = first(s.get("print_settings_id")) or ""
    r.designer_filament = fid or ftype
    return r


SPEEDISH = re.compile(r"(_speed|_acceleration|_jerk)$")


def clamp_overrides(over, process):
    """Clamp per-object/per-part speed overrides; values can be 'a,nil,b,nil' lists."""
    out, changed = {}, False
    for k, v in over.items():
        if SPEEDISH.search(k) and num(process.get(k)) is not None:
            cap = num(process.get(k))
            vals = str(v).split(",")
            nv = []
            for x in vals:
                try:
                    f = float(x)
                    if f > cap:
                        f, changed = cap, True
                    nv.append(fmt(f))
                except ValueError:
                    nv.append(x)
            out[k] = ",".join(nv)
        else:
            out[k] = v
    return out, changed


def _area(v):
    if not v:
        return ""
    pts = []
    for p in (v if isinstance(v, list) else str(v).split(",")):
        try:
            x, y = p.split("x")
            pts.append((float(x), float(y)))
        except ValueError:
            pass
    if not pts:
        return str(v)
    xs, ys = zip(*pts)
    return "%g x %g mm" % (max(xs) - min(xs), max(ys) - min(ys))
