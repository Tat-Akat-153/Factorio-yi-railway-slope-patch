#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate sloped sprite sheets for other mods' rolling stock.

Reads the prototypes from a Factorio data dump, takes each vehicle's existing
flat (rotated) frames and warps them in image space to fake a pitch, then writes
the sloped sheets plus a Lua table that data-final-fixes.lua uses to attach them.

The warp is an approximation - the source mods only ship 2D sheets, so the true
3D rotation cannot be reproduced:

  heading N / S : vertical scale about the ground origin, factor
                  (K cos t +- ZF sin t) / K   (+ for N, - for S)
  heading E / W : horizontal scale by cos t plus a vertical shear of
                  ZF tan t along the length

Layout matches vanilla: 4 headings x 40 pitch steps (360 deg vehicles) or
2 headings x 40 steps (180 deg vehicles), 1.25 degrees per step.
"""
import json
import math
import os
import sys

from PIL import Image

K, ZF = 0.63, 0.72          # projection constants used by the renderer
STEP = 1.25                 # degrees between sloped frames
MAX_SHEET = 8192            # largest sprite sheet the engine loads
HERE = os.path.dirname(os.path.abspath(__file__))
GFX = os.path.join(HERE, "graphics")
MODS = os.path.join(os.environ.get("APPDATA", ""), "Factorio", "mods")

# "rolling stock" prototypes that never ride rails (cargo-ships)
SKIP = {"container-barge-engine", "cargo_ship_engine", "boat_engine",
        "container-flatbed", "container-barge", "cargo_ship", "boat", "oil_tanker"}


def resolve(fn):
    """__mod__/path -> real file, searching the mods folder and the game data."""
    if not fn.startswith("__"):
        return fn
    mod, rest = fn[2:].split("__/", 1)
    import glob as _g
    import zipfile
    for base in (MODS, os.path.join(os.environ.get("ProgramFiles(x86)", ""),
                                    "Steam", "steamapps", "common", "Factorio", "data")):
        if not base or not os.path.isdir(base):
            continue
        for d in _g.glob(os.path.join(base, mod)) + _g.glob(os.path.join(base, mod + "_*")):
            if os.path.isdir(d):
                p = os.path.join(d, rest)
                if os.path.exists(p):
                    return p
        for zp in _g.glob(os.path.join(base, mod + "*.zip")):
            try:
                z = zipfile.ZipFile(zp)
            except Exception:
                continue
            for n in z.namelist():
                if n == rest or n.endswith("/" + rest):
                    return ("zip", zp, n)
    return None


def load(fn):
    r = resolve(fn)
    if r is None:
        return None
    if isinstance(r, tuple):
        import io
        import zipfile
        return Image.open(io.BytesIO(zipfile.ZipFile(r[1]).read(r[2])))
    return Image.open(r)


def frames_of(layer):
    """Yield the flat frames of a sprite layer in index order."""
    files = layer.get("filenames") or ([layer["filename"]] if "filename" in layer else [])
    ll = layer.get("line_length", 1)
    lpf = layer.get("lines_per_file", 1)
    w, h = layer["width"], layer["height"]
    per = ll * lpf
    out = []
    for f in files:
        im = load(f)
        if im is None:
            return None
        im = im.convert("RGBA")
        n = per if len(files) > 1 else layer.get("direction_count", per)
        for k in range(n):
            c, r = k % ll, k // ll
            out.append(im.crop((c * w, r * h, (c + 1) * w, (r + 1) * h)))
        if len(out) >= layer.get("direction_count", per):
            break
    return out[:layer.get("direction_count", len(out))]


def warp(src, ox_s, oy_s, fw, fh, heading, th, ox_n=None, oy_n=None):
    """Warp one flat frame; returns an RGBA frame of size (fw, fh).

    `ox_s` / `oy_s` are the ground origin offsets from the source frame centre,
    `ox_n` / `oy_n` the same offsets inside the output frame (default: the source
    ones, i.e. the sprite keeps its shift).
    """
    sw, sh = src.size
    sx0, sy0 = sw / 2.0 + ox_s, sh / 2.0 + oy_s
    if ox_n is None:
        ox_n, oy_n = ox_s, oy_s
    ox_o, oy_o = fw / 2.0 + ox_n, fh / 2.0 + oy_n
    c, s = math.cos(th), math.sin(th)
    if heading in (0.0, 180.0):
        k = (K * c + (ZF * s if heading == 0.0 else -ZF * s)) / K
        k = max(0.2, k)
        data = (1.0, 0.0, sx0 - ox_o, 0.0, 1.0 / k, sy0 - oy_o / k)
    else:
        # A real rotation of the body in the image plane.  A shear keeps the
        # vertical edges vertical and turns the vehicle into a parallelogram;
        # pitching rotates the length axis and the height axis together, which
        # is what a vehicle on a ramp looks like (a slanted rectangle).
        al = math.atan2(ZF * s, c) * (1.0 if heading == 90.0 else -1.0)
        ca, sa = math.cos(al), math.sin(al)
        data = (ca, -sa, sx0 - ox_o * ca + oy_o * sa,
                sa, ca, sy0 - ox_o * sa - oy_o * ca)
    return src.transform((fw, fh), Image.AFFINE, data, resample=Image.BILINEAR)


def split_sheet(rows, fw, fh, cols=8):
    """File count and rows per file that keep every sheet file within 8192 px."""
    per_file = max(1, MAX_SHEET // fh)
    if per_file >= rows:
        return 1, rows
    for n in range(2, rows + 1):
        if rows % n == 0 and rows // n <= per_file:
            return n, rows // n
    return rows, 1


def required_frame(src, heads, layer, ox, oy):
    """Frame size and ground origin offset that hold every pitched frame.

    The warp keeps the ground origin fixed and the frame is cut to the union of
    all pitched frames (a rotation for E / W, a vertical scale for N / S), so the
    sloped sprite gets its own shift instead of the source one.
    """
    n = len(src)
    span = 180.0 if layer.get("back_equals_front") else 360.0
    x0 = y0 = 1e9
    x1 = y1 = -1e9
    for hd in heads:
        fi = int(round((hd % span) / span * n)) % n
        sw, sh = src[fi].size
        bb = src[fi].getbbox() or (0, 0, sw, sh)
        sx0, sy0 = sw / 2.0 + ox, sh / 2.0 + oy
        xs = (bb[0] - sx0, bb[2] - sx0)
        ys = (bb[1] - sy0, bb[3] - sy0)
        for k in range(40):
            th = math.radians((19.5 - k) * STEP)
            c, s = math.cos(th), math.sin(th)
            if hd in (0.0, 180.0):
                kk = max(0.2, (K * c + (ZF * s if hd == 0.0 else -ZF * s)) / K)
                px, py = xs, (ys[0] * kk, ys[1] * kk)
            else:
                al = math.atan2(ZF * s, c) * (1.0 if hd == 90.0 else -1.0)
                ca, sa = math.cos(al), math.sin(al)
                px = [ca * x + sa * y for x in xs for y in ys]
                py = [-sa * x + ca * y for x in xs for y in ys]
            x0, x1 = min(x0, min(px)), max(x1, max(px))
            y0, y1 = min(y0, min(py)), max(y1, max(py))
    fw = int(math.ceil(x1 - x0)) + 4
    fh = int(math.ceil(y1 - y0)) + 4
    fw += (8 - fw % 8) % 8
    fh += (8 - fh % 8) % 8
    return fw, fh, (2.0 - x0) - fw / 2.0, (2.0 - y0) - fh / 2.0


def build(proto_name, layers, back_equals_front, out_prefix):
    heads = [0.0, 90.0] if back_equals_front else [0.0, 90.0, 180.0, 270.0]
    rows = 10 if back_equals_front else 20
    info = []
    for li, layer in enumerate(layers):
        src = frames_of(layer)
        if not src:
            return None
        sh = layer.get("shift", [0, 0])
        ox, oy = -sh[0] * 64.0, -sh[1] * 64.0
        fw, fh, ox_n, oy_n = required_frame(src, heads, layer, ox, oy)
        files, rpf = split_sheet(rows, fw, fh)
        sheets = [Image.new("RGBA", (fw * 8, fh * rpf)) for _ in range(files)]
        per = 8 * rpf
        idx = 0
        for hd in heads:
            n = len(src)
            span = 180.0 if layer.get("back_equals_front") else 360.0
            fi = int(round((hd % span) / span * n)) % n
            for k in range(40):
                th = math.radians((19.5 - k) * STEP)
                fr = warp(src[fi], ox, oy, fw, fh, hd, th, ox_n, oy_n)
                f, j = divmod(idx, per)
                sheets[f].paste(fr, ((j % 8) * fw, (j // 8) * fh))
                idx += 1
        name = "%s_%d" % (out_prefix, li)
        for f, sheet in enumerate(sheets):
            suffix = "" if files == 1 else "_%d" % (f + 1)
            # half resolution and a 256 colour palette: the mod is 1.8 GB of
            # sheets otherwise, far past the upload limit.  At default zoom the
            # game shows the 2x sheets downsampled anyway, so this only costs
            # sharpness when zoomed in.
            sheet = sheet.resize((sheet.width // 2, sheet.height // 2), Image.LANCZOS)
            sheet.quantize(colors=256, method=Image.FASTOCTREE).save(
                os.path.join(GFX, name + suffix + ".png"), optimize=True)
        info.append({"file": name, "w": fw // 2, "h": fh // 2, "rows": rpf, "files": files,
                     "shift": (-ox_n / 64.0, -oy_n / 64.0),
                     "shadow": bool(layer.get("draw_as_shadow"))})
    return info


def main(dump_path):
    os.makedirs(GFX, exist_ok=True)
    d = json.load(open(dump_path, encoding="utf-8"))
    table = {}
    for typ in ("locomotive", "cargo-wagon", "fluid-wagon", "artillery-wagon"):
        for name, b in d.get(typ, {}).items():
            if name.startswith("cn_") or name in SKIP or name in ("locomotive", "cargo-wagon",
                                                  "fluid-wagon", "artillery-wagon"):
                continue
            pv = b.get("pictures")
            if not isinstance(pv, dict) or "sloped" in pv:
                continue
            rot = pv.get("rotated") or pv
            layers = rot.get("layers") or [rot]
            bef = bool(rot.get("back_equals_front"))
            info = build(name, layers, bef, name)
            if info:
                table[name] = {"type": typ, "layers": info, "bef": bef}
                print("%-28s %-14s %s" % (name, typ, [i["file"] for i in info]), flush=True)
    with open(os.path.join(HERE, "sloped_table.lua"), "w", encoding="utf-8") as f:
        f.write("-- generated by make_sloped.py, do not edit\nreturn {\n")
        for name, v in table.items():
            f.write('  ["%s"] = {type = "%s", bef = %s, layers = {\n'
                    % (name, v["type"], "true" if v["bef"] else "false"))
            for l in v["layers"]:
                f.write('    {file = "%s", w = %d, h = %d, rows = %d, files = %d, '
                        'scale = 1, shift = {%.6f, %.6f}, shadow = %s},\n'
                        % (l["file"], l["w"], l["h"], l["rows"], l["files"],
                           l["shift"][0], l["shift"][1],
                           "true" if l["shadow"] else "false"))
            f.write("  }},\n")
        f.write("}\n")
    print("vehicles:", len(table))


if __name__ == "__main__":
    main(sys.argv[1])
