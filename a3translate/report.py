"""HTML report: what carried over, what changed and why, pictures of each plate."""
import base64
import html
import os

STATUS = {
    "changed": ("Changed for the Adventurer 3", "#b45309"),
    "machine": ("Printer hardware (always the Adventurer 3's own)", "#1d4ed8"),
    "dropped": ("Can't carry over", "#b91c1c"),
    "kept": ("Carried over from the designer", "#15803d"),
}


def _img(png, alt, w=None):
    style = ' style="max-width:%dpx;width:100%%"' % w if w else ""
    return '<img alt="%s" src="data:image/png;base64,%s"%s>' % (html.escape(alt), base64.b64encode(png).decode(), style)


def build(project, result, plates, files, previews, engine_note, sheet):
    e = html.escape
    title = project.title or os.path.splitext(os.path.basename(project.source))[0]
    rows_by = {k: [] for k in STATUS}
    for r in result.rows:
        rows_by.setdefault(r["status"], []).append(r)
    kept_same = [r for r in rows_by["kept"] if "same as Adventurer 3 default" in r["why"] or r["why"] == "Same on both printers"]
    kept_diff = [r for r in rows_by["kept"] if r not in kept_same]

    out = ['<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
           '<title>%s for Adventurer 3</title>' % e(title),
           '<meta name="claude:search" content="A print report from the 3MF to Adventurer 3 translator. It shows a Bambu Studio model '
           'adapted for a Flashforge Adventurer 3: pictures of each plate on the 150 mm bed, the files made, and tables of which print '
           'settings carried over, changed or were dropped, with reasons.">',
           "<style>:root{color-scheme:light}html{background:#fff}*{box-sizing:border-box;min-width:0}"
           "body{font:15px -apple-system,Helvetica,Arial,sans-serif;max-width:980px;margin:24px auto;padding:0 16px;color:#111;background:#fff;overflow-x:clip}"
           "img{max-width:100%;height:auto}code{overflow-wrap:anywhere}@media(max-width:600px){table{font-size:13px}}"
           "h1{font-size:24px}h2{font-size:18px;margin-top:28px}table{border-collapse:collapse;width:100%;margin:8px 0}"
           "td,th{border-bottom:1px solid #e5e7eb;padding:6px 8px;text-align:left;vertical-align:top}th{background:#f3f4f6}"
           ".warn{background:#fff7ed;border-left:4px solid #f97316;padding:8px 12px;margin:8px 0}"
           ".ok{background:#f0fdf4;border-left:4px solid #16a34a;padding:8px 12px;margin:8px 0}"
           ".plates{display:flex;flex-wrap:wrap;gap:16px}.plate{flex:1 1 280px;border:1px solid #e5e7eb;border-radius:8px;padding:10px}"
           ".pill{display:inline-block;padding:1px 8px;border-radius:10px;color:#fff;font-size:12px}"
           "code{background:#f3f4f6;padding:1px 4px;border-radius:4px}details summary{cursor:pointer;color:#374151}</style></head><body>"]
    out.append("<h1>%s &rarr; Adventurer 3</h1>" % e(title))
    out.append("<p>Designer set this up for <b>%s</b> with <b>%s</b> and <b>%s</b>. "
               "Adapted to the Adventurer 3 with <b>%s</b> filament settings and the <b>%s nozzle</b>.</p>"
               % (e(result.designer_printer), e(result.designer_process or "their own process"),
                  e(result.designer_filament or "?"), e(result.filament_key),
                  "standard (240 °C)" if result.nozzle == "standard" else "high-temp (265 °C)"))
    counts = {k: len(v) for k, v in rows_by.items()}
    out.append("<p>%d settings carried over (%d of them different from the Adventurer 3 defaults), %d changed, %d set by the printer, %d dropped.</p>"
               % (counts["kept"], len(kept_diff), counts["changed"], counts["machine"], counts["dropped"]))
    out.append('<p>%s</p>' % e(engine_note))
    for w in result.warnings:
        out.append('<div class="warn">%s</div>' % e(w))
    for n in result.notes:
        out.append('<div class="warn">%s</div>' % e(n))
    for pl in plates:
        for it, s in getattr(pl, "oversize", []):
            out.append('<div class="warn"><b>%s</b> is %.0f x %.0f x %.0f mm, bigger than the 150 mm Adventurer 3. '
                       "Scale it to %d%% to fit, or cut it into pieces. It was left out of the print files.</div>"
                       % (e(it.obj.name), it.w, it.d, it.h, int(s * 100)))
        if getattr(pl, "scaled", None):
            out.append('<div class="warn">%s was scaled to %d%% to fit the bed.</div>' % (e(pl.label), int(pl.scaled * 100)))

    # pictures
    out.append("<h2>On your bed</h2><div class=\"plates\">")
    for pl, png in previews:
        names = ", ".join(sorted({it.obj.name for it in pl.items}))
        out.append('<div class="plate"><b>%s</b>%s<br>%s<br><small>%s</small></div>'
                   % (e(pl.label), " (rearranged to fit)" if pl.packed else "", _img(png, pl.label, 420), e(names)))
    out.append("</div>")
    if project.thumbnails:
        k = sorted(project.thumbnails)[0]
        out.append("<details><summary>Designer's own picture</summary>%s</details>" % _img(project.thumbnails[k], "designer picture", 300))

    # files
    out.append("<h2>Files made</h2><table><tr><th>File</th><th>What it's for</th></tr>")
    for path, what in files:
        out.append("<tr><td><code>%s</code></td><td>%s</td></tr>" % (e(os.path.basename(path)), e(what)))
    out.append("</table>")

    # settings tables
    def table(rows):
        t = ["<table><tr><th>Setting</th><th>Designer (Bambu)</th><th>Adventurer 3</th><th>Why</th></tr>"]
        for r in rows:
            t.append("<tr><td>%s</td><td>%s</td><td><b>%s</b></td><td>%s</td></tr>" % (e(r["label"]), e(r["designer"]), e(r["ad3"]), e(r["why"])))
        t.append("</table>")
        return "".join(t)
    for key in ("changed", "dropped", "machine"):
        if rows_by.get(key):
            label, col = STATUS[key]
            out.append('<h2><span class="pill" style="background:%s">%d</span> %s</h2>' % (col, len(rows_by[key]), label))
            out.append(table(rows_by[key]))
    out.append('<h2><span class="pill" style="background:#15803d">%d</span> Carried over from the designer</h2>' % len(kept_diff))
    out.append(table(kept_diff))
    out.append("<details><summary>%d more settings that are the same on both printers</summary>%s</details>" % (len(kept_same), table(kept_same)))
    if result.object_overrides:
        out.append("<h2>Per-object settings from the designer</h2><table><tr><th>Object</th><th>Designer</th><th>Adventurer 3</th></tr>")
        for name, before, after, changed in result.object_overrides:
            out.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                e(name), e(", ".join("%s=%s" % kv for kv in before.items())), e(", ".join("%s=%s" % kv for kv in after.items()))))
        out.append("</table><p>These stay in the adapted 3MF for OrcaSlicer. The STL files can't hold them.</p>")

    out.append("<h2>If you slice in FlashPrint instead</h2><p>Open the STL, switch to Expert mode and use:</p><table>")
    for k, v in sheet:
        out.append("<tr><td>%s</td><td><b>%s</b></td></tr>" % (e(k), e(str(v))))
    out.append("</table>")
    out.append("<p><small>Adventurer 3 base settings come from OrcaSlicer's official Flashforge profile. Made by 3MF to Adventurer 3.</small></p>")
    out.append("</body></html>")
    return "\n".join(out)
