"""Run a slicer to make the Adventurer 3 G-code.

Preferred: OrcaSlicer (free, Apple Silicon native, ships the official
Flashforge Adventurer 3 profile and reads Bambu 3MF files natively).
Fallback: PrusaSlicer (also free), fed the per-plate STL and a translated .ini.
If neither is installed, the app still writes the STL + settings sheet so
FlashPrint can be used.
"""
import glob
import json
import os
import shutil
import subprocess

ORCA_PATHS = [
    "/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer",
    os.path.expanduser("~/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer"),
    "orca-slicer", "OrcaSlicer",
]
PRUSA_PATHS = [
    "/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer",
    os.path.expanduser("~/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer"),
    "prusa-slicer", "PrusaSlicer",
]


def find(paths):
    for p in paths:
        if os.path.isabs(p) and os.access(p, os.X_OK):
            return p
        w = shutil.which(p)
        if w:
            return w
    return None


def available():
    return {"orca": find(ORCA_PATHS), "prusa": find(PRUSA_PATHS)}


# ---------------------------------------------------------------- OrcaSlicer

def slice_orca(exe, model_path, result, workdir, plate=0, timeout=900):
    """Slice with OrcaSlicer CLI. Returns list of gcode paths (one per plate)."""
    os.makedirs(workdir, exist_ok=True)
    m = os.path.join(workdir, "ad3_machine.json")
    p = os.path.join(workdir, "ad3_process.json")
    f = os.path.join(workdir, "ad3_filament.json")
    for path, d in ((m, result.machine), (p, result.process), (f, result.filament)):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
    out = os.path.join(workdir, "orca_out")
    os.makedirs(out, exist_ok=True)
    cmd = [exe, "--load-settings", "%s;%s" % (m, p), "--load-filaments", f,
           "--slice", str(plate), "--allow-newer-file", "--outputdir", out, model_path]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    log = proc.stdout[-4000:] + proc.stderr[-4000:]
    gcodes = sorted(glob.glob(os.path.join(out, "*.gcode")))
    return gcodes, log, proc.returncode


# ---------------------------------------------------------------- PrusaSlicer

INFILL = {"grid": "grid", "gyroid": "gyroid", "cubic": "cubic", "zig-zag": "rectilinear",
          "line": "line", "honeycomb": "honeycomb", "3dhoneycomb": "3dhoneycomb",
          "adaptivecube": "adaptivecubic", "triangles": "triangles", "tri-hexagon": "stars",
          "concentric": "concentric", "lightning": "lightning", "alignedrectilinear": "alignedrectilinear",
          "crosshatch": "gyroid", "supportcubic": "supportcubic", "hilbertcurve": "hilbertcurve",
          "archimedeanchords": "archimedeanchords", "octagramspiral": "octagramspiral",
          "rectilinear": "rectilinear"}
SURFACE = {"monotonic": "monotonic", "monotonicline": "monotoniclines", "zig-zag": "rectilinear",
           "concentric": "concentric", "alignedrectilinear": "alignedrectilinear",
           "hilbertcurve": "hilbertcurve", "archimedeanchords": "archimedeanchords",
           "octagramspiral": "octagramspiral", "rectilinear": "rectilinear"}
SEAM = {"back": "rear", "rear": "rear", "aligned": "aligned", "nearest": "nearest", "random": "random"}


def _g(d, k, default=None):
    v = d.get(k, default)
    if isinstance(v, list):
        v = v[0] if v else default
    if v in (None, "", "nil"):
        return default
    return v


def prusa_ini(result):
    c = result.combined()
    g = lambda k, dflt=None: _g(c, k, dflt)
    sup = str(g("enable_support", "0")) == "1"
    st = str(g("support_type", "normal(auto)"))
    brim = g("brim_type", "no_brim")
    start = g("machine_start_gcode", "")
    start = (start.replace("[bed_temperature_initial_layer]", "[first_layer_bed_temperature]")
                  .replace("[nozzle_temperature_initial_layer]", "[first_layer_temperature]"))
    start = "\n".join(l for l in start.split("\n") if "[pressure_advance]" not in l)
    ironing = g("ironing_type", "no ironing")
    ini = {
        # printer
        "bed_shape": "-75x-75,75x-75,75x75,-75x75",
        "max_print_height": "150",
        "nozzle_diameter": "0.4",
        "gcode_flavor": "marlin",
        "use_relative_e_distances": "0",
        "start_gcode": start.replace("\n", "\\n"),
        "end_gcode": g("machine_end_gcode", "").replace("\n", "\\n"),
        "retract_length": g("retraction_length", "5"),
        "retract_speed": g("retraction_speed", "25"),
        "deretract_speed": g("deretraction_speed", "25"),
        "retract_lift": g("z_hop", "0.4"),
        "retract_before_travel": g("retraction_minimum_travel", "1"),
        "machine_max_feedrate_x": "150", "machine_max_feedrate_y": "150", "machine_max_feedrate_z": "20",
        "machine_max_feedrate_e": "30",
        "machine_max_acceleration_x": "500", "machine_max_acceleration_y": "500",
        "machine_max_acceleration_extruding": "500", "machine_max_acceleration_retracting": "500",
        "machine_max_acceleration_travel": "500", "machine_max_jerk_x": "8", "machine_max_jerk_y": "8",
        "machine_limits_usage": "time_estimate_only",
        "thumbnails": "",
        "binary_gcode": "0",
        "gcode_label_objects": "disabled",
        "arc_fitting": "disabled",
        # layers & shells
        "layer_height": g("layer_height", "0.2"),
        "first_layer_height": g("initial_layer_print_height", "0.2"),
        "perimeters": g("wall_loops", "2"),
        "top_solid_layers": g("top_shell_layers", "4"),
        "bottom_solid_layers": g("bottom_shell_layers", "3"),
        "top_solid_min_thickness": g("top_shell_thickness", "0"),
        "bottom_solid_min_thickness": g("bottom_shell_thickness", "0"),
        "fill_density": g("sparse_infill_density", "15%"),
        "fill_pattern": INFILL.get(g("sparse_infill_pattern", "grid"), "grid"),
        "top_fill_pattern": SURFACE.get(g("top_surface_pattern", "monotonic"), "monotonic"),
        "bottom_fill_pattern": SURFACE.get(g("bottom_surface_pattern", "monotonic"), "monotonic"),
        "fill_angle": g("infill_direction", "45"),
        "infill_overlap": g("infill_wall_overlap", "15%"),
        "perimeter_generator": "arachne" if g("wall_generator") == "arachne" else "classic",
        "external_perimeters_first": "1" if g("wall_sequence") == "outer wall/inner wall" else "0",
        "thin_walls": g("detect_thin_wall", "0"),
        "seam_position": SEAM.get(g("seam_position", "aligned"), "aligned"),
        "elefant_foot_compensation": g("elefant_foot_compensation", "0.15"),
        "xy_size_compensation": g("xy_contour_compensation", "0"),
        "extrusion_width": g("line_width", "0.4"),
        "external_perimeter_extrusion_width": g("outer_wall_line_width", "0.4"),
        "perimeter_extrusion_width": g("inner_wall_line_width", "0.4"),
        "infill_extrusion_width": g("sparse_infill_line_width", "0.4"),
        "solid_infill_extrusion_width": g("internal_solid_infill_line_width", "0.4"),
        "top_infill_extrusion_width": g("top_surface_line_width", "0.4"),
        "first_layer_extrusion_width": g("initial_layer_line_width", "0.4"),
        "support_material_extrusion_width": g("support_line_width", "0.4"),
        # supports
        "support_material": "1" if sup else "0",
        "support_material_auto": "1" if "auto" in st else "0",
        "support_material_style": "organic" if st.startswith("tree") else "grid",
        "support_material_threshold": g("support_threshold_angle", "30"),
        "support_material_buildplate_only": g("support_on_build_plate_only", "0"),
        "support_material_contact_distance": g("support_top_z_distance", "0.2"),
        "support_material_bottom_contact_distance": g("support_bottom_z_distance", "0.2"),
        "support_material_xy_spacing": g("support_object_xy_distance", "0.35"),
        "support_material_interface_layers": g("support_interface_top_layers", "2"),
        "support_material_bottom_interface_layers": g("support_interface_bottom_layers", "2"),
        "support_material_spacing": g("support_base_pattern_spacing", "2.5"),
        "support_material_interface_spacing": g("support_interface_spacing", "0.5"),
        "raft_layers": g("raft_layers", "0"),
        "brim_type": {"no_brim": "no_brim", "outer_only": "outer_only", "inner_only": "inner_only",
                      "outer_and_inner": "outer_and_inner", "auto_brim": "outer_only", "brim_ears": "outer_only"}.get(brim, "no_brim"),
        "brim_width": "0" if brim == "no_brim" else g("brim_width", "5"),
        "brim_separation": g("brim_object_gap", "0.1"),
        "skirts": g("skirt_loops", "0"),
        "ironing": "0" if ironing in ("no ironing", "none", None) else "1",
        "ironing_type": {"top": "top", "topmost": "topmost", "solid": "solid"}.get(ironing, "top"),
        "ironing_flowrate": g("ironing_flow", "10%"),
        "ironing_spacing": g("ironing_spacing", "0.15"),
        "ironing_speed": g("ironing_speed", "15"),
        "fuzzy_skin": {"none": "none", "external": "external", "all": "all", "allwalls": "all"}.get(g("fuzzy_skin", "none"), "none"),
        "fuzzy_skin_thickness": g("fuzzy_skin_thickness", "0.3"),
        "fuzzy_skin_point_dist": g("fuzzy_skin_point_distance", "0.8"),
        "bridge_flow_ratio": g("bridge_flow", "1"),
        "thick_bridges": g("thick_bridges", "0"),
        # speeds
        "external_perimeter_speed": g("outer_wall_speed", "30"),
        "perimeter_speed": g("inner_wall_speed", "40"),
        "small_perimeter_speed": g("outer_wall_speed", "30"),
        "infill_speed": g("sparse_infill_speed", "60"),
        "solid_infill_speed": g("internal_solid_infill_speed", "30"),
        "top_solid_infill_speed": g("top_surface_speed", "30"),
        "gap_fill_speed": g("gap_infill_speed", "30"),
        "support_material_speed": g("support_speed", "40"),
        "support_material_interface_speed": g("support_interface_speed", "30"),
        "bridge_speed": g("bridge_speed", "25"),
        "travel_speed": g("travel_speed", "80"),
        "first_layer_speed": g("initial_layer_speed", "10"),
        "first_layer_speed_over_raft": g("initial_layer_speed", "10"),
        "max_volumetric_speed": g("filament_max_volumetric_speed", "12"),
        "default_acceleration": "0",
        "perimeter_acceleration": "0",
        "infill_acceleration": "0",
        "travel_acceleration": "0",
        "first_layer_acceleration": "0",
        "bridge_acceleration": "0",
        # filament
        "filament_diameter": "1.75",
        "filament_type": g("filament_type", "PLA"),
        "temperature": g("nozzle_temperature", "210"),
        "first_layer_temperature": g("nozzle_temperature_initial_layer", "210"),
        "bed_temperature": g("hot_plate_temp", "50"),
        "first_layer_bed_temperature": g("hot_plate_temp_initial_layer", g("hot_plate_temp", "50")),
        "extrusion_multiplier": g("filament_flow_ratio", "1"),
        "cooling": "1",
        "fan_always_on": "1",
        "min_fan_speed": g("fan_min_speed", "100"),
        "max_fan_speed": g("fan_max_speed", "100"),
        "disable_fan_first_layers": g("close_fan_the_first_x_layers", "1"),
        "slowdown_below_layer_time": g("slow_down_layer_time", "6"),
        "min_print_speed": g("slow_down_min_speed", "10"),
        "wipe_tower": "0",
        "complete_objects": "0",
    }
    return "".join("%s = %s\n" % (k, v) for k, v in ini.items())


def slice_prusa(exe, stl_path, result, workdir, out_gcode, timeout=900):
    os.makedirs(workdir, exist_ok=True)
    ini = os.path.join(workdir, "ad3_prusaslicer.ini")
    with open(ini, "w", encoding="utf-8") as fh:
        fh.write(prusa_ini(result))
    cmd = [exe, "--export-gcode", "--load", ini, "--center", "0,0", "--dont-arrange",
           "--output", out_gcode, stl_path]
    env = dict(os.environ)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    log = proc.stdout[-4000:] + proc.stderr[-4000:]
    ok = proc.returncode == 0 and os.path.exists(out_gcode)
    return ok, log
