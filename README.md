# 3MF to Adventurer 3

Drag a Bambu Studio / MakerWorld `.3mf` onto the app. It reads the designer's
print settings, adapts them for the Flashforge Adventurer 3, and writes:

| File | What it's for |
|---|---|
| `<model>_AD3_<plate>.gx` | Ready to print on the Adventurer 3 (FlashForge xgcode with screen picture) |
| `<model>_AD3_<plate>.stl` | The plate laid out for the 150 mm bed (open in FlashPrint if you prefer) |
| `<model>_AD3.3mf` | The project with Adventurer 3 settings, for OrcaSlicer (keeps per-object settings) |
| `<model>_AD3_report.html` | What carried over, what changed and why, pictures, FlashPrint settings sheet |

The Mac app puts `.gx` and `.stl` in iCloud `3D Prints Share/Parts` and the
report + 3MF in `Parts/Translator reports/<model>/`.

## How settings are adapted
* **Kept**: walls, top/bottom layers, infill density and pattern, supports, seam, brim, ironing, fuzzy skin, line widths, layer height (range-checked).
* **Capped**: every speed and acceleration uses the designer's value or the Adventurer 3 profile value, whichever is lower.
* **Printer**: bed size, retraction, start/end G-code, machine limits always come from OrcaSlicer's official Adventurer 3 profile.
* **Filament**: temperatures, fans and flow come from the Adventurer 3 profile for that filament type, held under the nozzle limit (240 °C standard, 265 °C high-temp).
* **Dropped**: AMS multi-colour, prime tower, chamber heat, Bambu plate types, arc moves.
* Parts bigger than the bed are flagged with the scale that fits (or scaled on request); plates that don't fit are repacked.
* Multi-colour models can be split into one file per colour.

## Slicing engine
Uses OrcaSlicer if it's in /Applications (best: native Bambu 3MF support and the
official Adventurer 3 profile), otherwise PrusaSlicer, otherwise it stops at
STL + settings sheet.

## Command line
```
cd 3mf-translator
python3 -m a3translate.cli model.3mf [--nozzle auto|standard|hightemp] [--filament PLA|PETG|ABS|SILK]
    [--scale-oversize] [--split-colors] [--engine auto|orca|prusa|none] [--out DIR] [--print-dir DIR]
python3 -m unittest discover -s tests
```

## Build the Mac app
`bash mac/build_app.sh` (needs macOS; uses osacompile). Python is the macOS
system `/usr/bin/python3`; no packages to install.

Adventurer 3 base profiles are flattened from OrcaSlicer's `resources/profiles/Flashforge`
(AGPL-3.0). `.gx` format per ronoaldo/FlashforgeFinderIntegration and maugier/rust-xgcode.

## Licence notes
The Adventurer 3 profiles in `a3translate/profiles/` are flattened from OrcaSlicer's
Flashforge vendor profiles (AGPL-3.0). Test samples in `tests/samples/` are built from
OrcaSlicer / Bambu Studio calibration and demo models.
