"""3MF to Adventurer 3: command line and the pipeline the Mac app calls.

    python3 -m a3translate.cli model.3mf [--nozzle auto|standard|hightemp]
        [--filament PLA|PETG|ABS|SILK] [--scale-oversize] [--split-colors]
        [--engine auto|orca|prusa|none] [--out DIR] [--json] [--open]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "a3translate"

from a3translate import threemf, adapt, layout, outputs, render, report, slicers  # noqa: E402

VERSION = "1.0"


def safe(name):
    name = re.sub(r"[^\w\- .()]+", "_", name).strip() or "model"
    return name[:80]


def inspect(path):
    """Quick look for the app's questions (filament, nozzle, oversize, colours)."""
    pj = threemf.load(path)
    r = adapt.adapt(pj)
    pls = layout.plan(pj)
    over = [{"name": it.obj.name, "size": [round(it.w), round(it.d), round(it.h)], "scale": int(s * 100)}
            for pl in pls for it, s in pl.oversize]
    ft = pj.settings.get("filament_type")
    nfil = len(ft) if isinstance(ft, list) and ft else 99
    slots = sorted(x for x in ({(o.extruder or "1") for o in pj.objects} |
                               {p.extruder for o in pj.objects for p in o.parts if p.extruder})
                   if not str(x).isdigit() or int(x) <= nfil) or ["1"]
    return {"title": pj.title or os.path.splitext(os.path.basename(path))[0],
            "designer_printer": r.designer_printer, "filament": r.filament_key,
            "designer_filament": r.designer_filament,
            "needs_hightemp": (adapt.num(r.filament.get("nozzle_temperature")) or 0) > 240 or r.nozzle == "hightemp",
            "oversize": over, "colour_slots": len(slots), "objects": len(pj.objects),
            "plates": len(pls), "warnings": r.warnings, "engines": slicers.available()}


def translate(path, out_dir=None, nozzle="auto", filament=None, scale_oversize=False,
              split_colors=False, engine="auto", log=print, print_dir=None):
    t0 = time.time()
    pj = threemf.load(path)
    log("Read %s: %d objects, %d settings from %s" % (os.path.basename(path), len(pj.objects), len(pj.settings), pj.app or "unknown app"))
    res = adapt.adapt(pj, nozzle=nozzle, filament_override=filament)
    plates = layout.plan(pj, scale_oversize=scale_oversize)
    base = safe(pj.title or os.path.splitext(os.path.basename(path))[0])
    if out_dir is None:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(path)), base + " - Adventurer 3")
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, ".work")
    os.makedirs(work, exist_ok=True)
    pdir = print_dir or out_dir
    os.makedirs(pdir, exist_ok=True)
    files, previews = [], []

    # oversize objects are left out of print files (unless scaled)
    exclude = [it.obj.id for pl in plates for it, s in pl.oversize]
    printable = [pl for pl in plates if not pl.oversize]

    # split by colour: each colour's parts laid flat on their own plate(s), to print and glue
    if split_colors:
        split, slots = [], {}
        for pl in printable:
            for it in pl.items:
                for p in it.obj.parts:
                    if p.subtype == "normal_part":
                        slots.setdefault(p.extruder or it.obj.extruder or "1", []).append((it.obj, p))
        if len(slots) <= 1:
            split = printable
        else:
            for sl in sorted(slots, key=lambda x: int(x) if str(x).isdigit() else 99):
                items = []
                for obj, p in slots[sl]:
                    po = threemf.PrintObject(obj.id, "%s (%s)" % (obj.name, p.name or "part"))
                    po.parts = [p]
                    po.extruder = sl
                    items.append(layout.Item(po))
                beds = layout._shelf_pack(items)
                for k, bed in enumerate(beds):
                    np = layout.Plate(0, "Colour %s%s" % (sl, "" if len(beds) == 1 else " plate %d" % (k + 1)))
                    np.items = bed
                    np.packed = True
                    split.append(np)
        printable = split

    def plate_mesh(pl):
        return pl.mesh()

    # adapted 3MF (keeps per-object settings, modifiers, painted supports etc.)
    a3mf = os.path.join(out_dir, base + "_AD3.3mf")
    outputs.write_adapted_3mf(pj, [pl for pl in plates if not pl.oversize], res, a3mf, exclude)
    files.append((a3mf, "Adapted project: open in OrcaSlicer with everything set for the Adventurer 3"))

    meshes = []
    for i, pl in enumerate(printable, start=1):
        m = plate_mesh(pl)
        tag = safe(pl.label.replace(" ", "_"))
        stl = os.path.join(pdir, "%s_AD3_%s.stl" % (base, tag))
        outputs.write_stl(m, stl, base)
        files.append((stl, "%s placed for the Adventurer 3 bed (open in FlashPrint, or any slicer)" % pl.label))
        rgb = render.render(m, 420, 300)
        previews.append((pl, render.to_png(rgb, 420, 300)))
        meshes.append((pl, m, stl, tag))
    for pl in plates:
        if pl.oversize:
            m = pl.mesh()
            rgb = render.render(m, 420, 300)
            previews.append((pl, render.to_png(rgb, 420, 300)))

    # slicing
    eng = slicers.available()
    chosen = None
    if engine in ("auto", "orca") and eng["orca"]:
        chosen = "orca"
    elif engine in ("auto", "prusa") and eng["prusa"]:
        chosen = "prusa"
    gx_made = []
    engine_note = ""
    if chosen == "orca":
        orca_ok = False
        if not split_colors:
            log("Slicing the adapted 3MF with OrcaSlicer...")
            gcodes, olog, rc = slicers.slice_orca(eng["orca"], a3mf, res, os.path.join(work, "orca_3mf"))
            with open(os.path.join(work, "orca_3mf.log"), "w") as fh:
                fh.write(olog)
            if gcodes and len(gcodes) == len(meshes):
                made = [_wrap(g, m, pdir, base, tag, files, pl, res) for (pl, m, stl, tag), g in zip(meshes, gcodes)]
                if all(made):
                    gx_made.extend(made)
                    orca_ok = True
                else:
                    res.warnings.pop()   # the STL route below gets its own check
                engine_note = ("Sliced with OrcaSlicer from the adapted 3MF: official Adventurer 3 profile, the designer's "
                               "settings, and their per-object settings and modifiers.")
        if not orca_ok:
            log("Slicing each plate's STL with OrcaSlicer...")
            for pl, m, stl, tag in meshes:
                gcodes, olog, rc = slicers.slice_orca(eng["orca"], stl, res, os.path.join(work, "orca_" + tag))
                with open(os.path.join(work, "orca_%s.log" % tag), "w") as fh:
                    fh.write(olog)
                if gcodes:
                    gx_made.append(_wrap(gcodes[0], m, pdir, base, tag, files, pl, res))
            if gx_made:
                engine_note = ("Sliced with OrcaSlicer using its official Adventurer 3 profile plus the designer's settings. "
                               "Per-object settings stay in the adapted 3MF only.")
            elif eng["prusa"]:
                chosen = "prusa"
                engine_note = "OrcaSlicer couldn't slice this one (logs in .work). "
    if chosen == "prusa":
        log("Slicing with PrusaSlicer...")
        for pl, m, stl, tag in meshes:
            g = os.path.join(work, tag + ".gcode")
            ok, plog = slicers.slice_prusa(eng["prusa"], stl, res, work, g)
            with open(os.path.join(work, tag + "_prusa.log"), "w") as fh:
                fh.write(plog)
            if ok:
                gx_made.append(_wrap(g, m, pdir, base, tag, files, pl, res))
            else:
                log("PrusaSlicer failed on %s" % pl.label)
        engine_note += ("Sliced with PrusaSlicer using a translated Adventurer 3 profile. "
                        "Per-object settings and modifiers only apply in OrcaSlicer.")
    gx_made = [g for g in gx_made if g]
    if not gx_made:
        engine_note += (" No slicer found, so no .gx was made. Open the STL in FlashPrint with the settings below, "
                        "or install OrcaSlicer (free) and run this again.") if not chosen else " No .gx was made."

    sheet = outputs.flashprint_sheet(res)
    html = report.build(pj, res, plates if not split_colors else printable, files, previews, engine_note.strip(), sheet)
    rep = os.path.join(out_dir, base + "_AD3_report.html")
    with open(rep, "w", encoding="utf-8") as fh:
        fh.write(html)
    # save the adapted profiles for reuse
    for name, d in (("machine", res.machine), ("process", res.process), ("filament", res.filament)):
        with open(os.path.join(work, "ad3_%s.json" % name), "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
    log("Done in %.1fs: %d .gx, %d STL, report %s" % (time.time() - t0, len(gx_made), len(meshes), os.path.basename(rep)))
    return {"out_dir": out_dir, "print_dir": pdir, "report": rep, "gx": gx_made, "stl": [s for _, _, s, _ in meshes],
            "adapted_3mf": a3mf, "warnings": res.warnings, "engine": chosen, "rows": res.rows}


def _wrap(gcode_path, mesh, out_dir, base, tag, files, pl, result=None):
    with open(gcode_path, "rb") as fh:
        g = fh.read()
    thumb = render.render(mesh, 80, 60)
    gx, st = outputs.make_gx(g, thumb, result)
    bad, worst = outputs.gcode_out_of_bed(gx)
    if bad:
        msg = ("%s: no .gx was written, because the sliced G-code moves the nozzle %.0f mm from the bed centre "
               "(the Adventurer 3 bed ends at 75 mm). Check the STL in FlashPrint instead." % (pl.label, worst))
        if result is not None:
            result.warnings.append(msg)
        return None
    path = os.path.join(out_dir, "%s_AD3_%s.gx" % (base, tag))
    with open(path, "wb") as fh:
        fh.write(gx)
    mins = st["time"] // 60
    files.append((path, "%s ready to print on the Adventurer 3 (about %dh %02dm, %.1f m of filament)"
                  % (pl.label, mins // 60, mins % 60, st["filament_mm"] / 1000)))
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description="Adapt a Bambu Studio / MakerWorld 3MF for the Flashforge Adventurer 3")
    ap.add_argument("input")
    ap.add_argument("--out")
    ap.add_argument("--nozzle", default="auto", choices=["auto", "standard", "hightemp"])
    ap.add_argument("--filament", choices=["PLA", "PETG", "ABS", "SILK"])
    ap.add_argument("--scale-oversize", action="store_true")
    ap.add_argument("--split-colors", action="store_true")
    ap.add_argument("--engine", default="auto", choices=["auto", "orca", "prusa", "none"])
    ap.add_argument("--inspect", action="store_true", help="print a JSON summary and stop")
    ap.add_argument("--inspect-lines", action="store_true", help="summary as key=value lines (for the Mac app)")
    ap.add_argument("--print-dir", help="put the .gx and .stl files here (report and 3MF stay in --out)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--open", action="store_true", help="open the report when done (Mac)")
    ap.add_argument("--version", action="version", version=VERSION)
    a = ap.parse_args(argv)
    if a.inspect:
        print(json.dumps(inspect(a.input)))
        return 0
    if a.inspect_lines:
        info = inspect(a.input)
        print("title=%s" % safe(info["title"]))
        print("filament=%s" % info["filament"])
        print("needs_hightemp=%d" % int(info["needs_hightemp"]))
        print("colour_slots=%d" % info["colour_slots"])
        print("oversize_count=%d" % len(info["oversize"]))
        print("oversize=%s" % "; ".join("%s is %dx%dx%d mm (fits at %d%%)" % (o["name"], o["size"][0], o["size"][1], o["size"][2], o["scale"]) for o in info["oversize"]))
        print("engine=%s" % ("OrcaSlicer" if info["engines"]["orca"] else "PrusaSlicer" if info["engines"]["prusa"] else "none"))
        print("designer_printer=%s" % info["designer_printer"])
        return 0
    res = translate(a.input, a.out, a.nozzle, a.filament, a.scale_oversize, a.split_colors, a.engine,
                    log=(lambda *x: None) if a.json else print, print_dir=a.print_dir)
    if a.json:
        res = {k: v for k, v in res.items() if k != "rows"}
        print(json.dumps(res))
    if a.open and sys.platform == "darwin":
        subprocess.run(["open", res["report"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
