"""Generate original synthetic teaching photos with Pillow.

Run with a Python environment that has Pillow and numpy:
    python tools/generate_sample_photos.py
These are *illustrations* of the inspection scenarios, not photographs from a
factory, a real customer order or a quality standard. Model recognition on them
is not a measure of production accuracy.
"""
from __future__ import annotations
import argparse, json, math, random
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

W, H = 900, 1080
S = 2  # render scale

def font(size: int, bold: bool = False):
    for p in ([r"/mnt/c/Windows/Fonts/msyhbd.ttc" if bold else r"/mnt/c/Windows/Fonts/msyh.ttc",
               r"/mnt/c/Windows/Fonts/simsun.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]):
        try:
            return ImageFont.truetype(p, size * S)
        except OSError:
            continue
    return ImageFont.load_default(size=size * S)

def pts(p):
    return [(int(x * S), int(y * S)) for x, y in p]

def L(size, color=(0, 0, 0, 0)):
    return Image.new("RGBA", (size[0] * S, size[1] * S), color)

def line(draw, p, fill, width=1, joint="curve"):
    draw.line(pts(p), fill=fill, width=max(1, int(round(width * S))), joint=joint)

def polygon(layer, p, fill):
    ImageDraw.Draw(layer).polygon(pts(p), fill=fill)

def stitched(draw, p, fill, width=1.6, dash=7, gap=4):
    # Dashes along polyline; intentionally subtle like real seam stitches.
    for a, b in zip(p[:-1], p[1:]):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length == 0:
            continue
        n = max(1, int(length // (dash + gap)))
        for i in range(n):
            t0 = i * (dash + gap) / length
            t1 = min(1, (i * (dash + gap) + dash) / length)
            if t1 <= t0:
                continue
            q0 = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
            q1 = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
            line(draw, [q0, q1], fill, width)

def mirrored(points):
    return [(W - x, y) for x, y in points]

def fabric_texture(size, seed, color=(158, 190, 208)):
    rng = np.random.default_rng(seed)
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    # Fine blue chambray-style vertical slub stripes and micro weave noise.
    stripes = 2.4 * np.sin(xx * 2 * np.pi / 5.0) + 1.2 * np.sin(xx * 0.7)
    grain = rng.normal(0, 2.0, (h, w))
    weave = 1.0 * np.sin(yy * 1.23 + xx * .56)
    vign = 7 * np.sin(np.linspace(0, math.pi * 1.3, w))[None, :] + 5 * np.sin(np.linspace(0, math.pi, h))[:, None]
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    for i, base in enumerate(color):
        v = base + stripes + grain + weave + vign * (.7 if i == 2 else 1)
        arr[:, :, i] = np.clip(v, 0, 255).astype(np.uint8)
    arr[:, :, 3] = 255
    return Image.fromarray(arr, "RGBA")

def masked_fabric(mask, seed, color=(158, 190, 208), texture=None):
    tex = texture if texture is not None else fabric_texture((mask.width, mask.height), seed, color)
    layer = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    layer.paste(tex, (0, 0))
    layer.putalpha(mask)
    return layer, tex

def stitch_polys(draw_poly):
    pass

def draw_button(layer, cx, cy, r, broken=False, missing=False):
    d = ImageDraw.Draw(layer)
    if missing:
        return
    # rim shadow, slightly domed pearlescent ivory button
    d.ellipse(pts([(cx - r - 2, cy - r - 1), (cx + r + 2, cy + r + 3)]), fill=(52, 64, 67, 80))
    d.ellipse(pts([(cx - r, cy - r), (cx + r, cy + r)]), fill=(221, 218, 199, 255), outline=(132, 130, 113, 255), width=2)
    d.ellipse(pts([(cx - r + 4, cy - r + 3), (cx + r - 4, cy + r - 4)]), fill=(239, 235, 215, 255), outline=(185, 179, 154, 255), width=1)
    if broken:
        # Obvious jagged crack with missing wedge, unlike normal highlights.
        poly = [(cx - 3, cy - r + 2), (cx + 3, cy - r + 5), (cx + 7, cy - r + 14), (cx + r - 2, cy - 7),
                (cx + r - 7, cy - 1), (cx + 4, cy + 4), (cx + 1, cy + r - 3), (cx - 5, cy + r - 9),
                (cx - 2, cy + 2), (cx - 8, cy - 3), (cx - r + 5, cy - 8), (cx - r + 12, cy - 6), (cx - 8, cy - r + 9)]
        d.polygon(pts(poly), fill=(62, 73, 77, 255))
        line(d, [(cx - 8, cy - r + 9), (cx - 2, cy + 2), (cx + 1, cy + r - 3)], (94, 102, 99, 255), 1)
    else:
        for dx, dy in [(-r * .28, -r * .25), (r * .28, -r * .25), (-r * .28, r * .25), (r * .28, r * .25)]:
            d.ellipse(pts([(cx + dx - 2.1, cy + dy - 2.1), (cx + dx + 2.1, cy + dy + 2.1)]), fill=(102, 104, 96, 255))
            d.ellipse(pts([(cx + dx - 1.4, cy + dy - 1.4), (cx + dx + .5, cy + dy + .5)]), fill=(233, 228, 207, 255))
    # Arc highlight only, not an anomaly.
    line(d, [(cx - r * .64, cy - r * .45), (cx - r * .25, cy - r * .71), (cx + r * .22, cy - r * .7)], (255, 253, 238, 120), 2)

def make_shirt(view: str, defect: str | None = None, seed: int = 21, messy_texture: bool = False, garment: str = "A") -> Image.Image:
    """Render one synthetic teaching shirt. ``garment`` is printed on the inner
    neck label of the back view as ``SH-101-<garment>`` so that same-garment
    checking can be exercised against a visible physical identifier; different
    garments also use different seeds so their cloth texture differs."""
    random.seed(seed)
    bg = Image.new("RGBA", (W * S, H * S), (224, 219, 208, 255))
    # Tabletop: soft daylight, subtle paper/tablecloth texture; no text clutter.
    rng = np.random.default_rng(100 + seed)
    noise = rng.normal(0, 1.15, (H * S, W * S, 1))
    arr = np.array(bg.convert("RGB")).astype(float)
    yy, xx = np.mgrid[0:H * S, 0:W * S]
    light = 12 * (1 - xx / (W * S)) + 7 * (1 - yy / (H * S))
    arr += light[:, :, None] + noise
    bg = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB").convert("RGBA")

    if view == "front":
        body = [(334, 212), (374, 202), (447, 224), (453, 224), (526, 202), (566, 212), (622, 239),
                (665, 446), (675, 518), (668, 593), (637, 608), (625, 589), (627, 887), (614, 913),
                (474, 924), (426, 924), (286, 913), (273, 887), (275, 589), (263, 608), (232, 593),
                (225, 518), (235, 446), (278, 239)]
        left_sleeve = [(335, 212), (293, 225), (258, 250), (221, 322), (186, 404), (145, 520), (100, 634),
                       (94, 663), (111, 713), (122, 722), (201, 691), (222, 677), (247, 566), (278, 441), (312, 298)]
        right_sleeve = mirrored(left_sleeve)
    else:
        body = [(326, 217), (365, 203), (452, 185), (538, 203), (574, 217), (624, 237), (662, 445),
                (675, 520), (668, 598), (636, 612), (625, 594), (629, 885), (616, 912), (467, 926),
                (428, 926), (284, 912), (271, 885), (275, 594), (264, 612), (232, 598), (225, 520),
                (238, 445), (276, 237)]
        left_sleeve = [(327, 217), (293, 227), (255, 251), (220, 324), (183, 409), (144, 524), (99, 640),
                       (94, 668), (112, 716), (126, 724), (203, 691), (222, 678), (250, 565), (279, 441), (312, 300)]
        right_sleeve = mirrored(left_sleeve)

    all_shapes = [body, left_sleeve, right_sleeve]
    # Soft, layered drop shadow below whole garment, as a flat lay.
    mask_full = Image.new("L", (W * S, H * S), 0)
    md = ImageDraw.Draw(mask_full)
    for shape in all_shapes:
        md.polygon(pts(shape), fill=255)
    shadow = Image.new("RGBA", bg.size, (42, 44, 43, 0))
    shadow.putalpha(mask_full.filter(ImageFilter.GaussianBlur(16 * S)).point(lambda v: int(v * .23)))
    shifted = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    shifted.alpha_composite(shadow, (10 * S, 15 * S))
    bg.alpha_composite(shifted)
    bg.alpha_composite(shadow, (4 * S, 8 * S))

    # One continuous cloth texture, clipped by each garment piece.
    full_mask = Image.new("L", (W * S, H * S), 0)
    fd = ImageDraw.Draw(full_mask)
    for shape in all_shapes:
        fd.polygon(pts(shape), fill=255)
    if messy_texture:
        tex = fabric_texture(bg.size, seed, (156, 189, 208))
        r = np.asarray(tex).astype(float)
        r[:, :, :3] = r[:, :, :3] * .55 + (np.random.default_rng(4242).random((H * S, W * S, 1)) * 140) * .45
        tex = Image.fromarray(np.clip(r, 0, 255).astype("uint8"), "RGBA")
    else:
        tex = fabric_texture(bg.size, seed, (158, 190, 208))
    cloth = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    cloth.paste(tex, (0, 0)); cloth.putalpha(full_mask)
    bg.alpha_composite(cloth)

    # Soft volume folds. Keep them low-contrast so they read as fabric, not marks.
    shade = Image.new("RGBA", bg.size, (0, 0, 0, 0)); sd = ImageDraw.Draw(shade)
    def curved_fold(poly, fill, blur):
        l = L((W, H)); ImageDraw.Draw(l).polygon(pts(poly), fill=fill)
        l = l.filter(ImageFilter.GaussianBlur(blur * S))
        # only paint inside garment silhouette
        a = l.getchannel("A"); a = Image.composite(a, Image.new("L", bg.size, 0), full_mask); l.putalpha(a)
        shade.alpha_composite(l)
    for sign in (-1, 1):
        # side drape shadows along seams
        curved_fold([(450 + sign * 145, 248), (450 + sign * 163, 505), (450 + sign * 149, 902),
                     (450 + sign * 182, 898), (450 + sign * 181, 500), (450 + sign * 158, 255)],
                    (31, 66, 91, 23), 9)
        curved_fold([(450 + sign * 125, 266), (450 + sign * 140, 540), (450 + sign * 130, 888),
                     (450 + sign * 112, 888), (450 + sign * 123, 537), (450 + sign * 111, 265)],
                    (245, 251, 249, 26), 13)
    if view == "front":
        curved_fold([(289, 309), (326, 287), (318, 338), (244, 663), (196, 697), (229, 558)], (40, 78, 99, 23), 8)
        curved_fold([(611, 309), (574, 287), (582, 338), (656, 663), (704, 697), (671, 558)], (40, 78, 99, 23), 8)
        curved_fold([(310, 303), (345, 285), (293, 537), (230, 673), (204, 690), (262, 528)], (246, 250, 244, 32), 6)
        curved_fold([(590, 303), (555, 285), (607, 537), (670, 673), (696, 690), (638, 528)], (246, 250, 244, 32), 6)
    bg.alpha_composite(shade)

    ink = Image.new("RGBA", bg.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ink)
    dark = (72, 108, 130, 135); light = (218, 233, 237, 120)
    # Piece boundaries and stitching (subtle, but present on photographs of garments).
    if view == "front":
        line(d, [(326, 216), (286, 240), (249, 430), (233, 593)], dark, 1.7)
        line(d, [(574, 216), (614, 240), (651, 430), (667, 593)], dark, 1.7)
        line(d, [(334, 302), (313, 395), (279, 548), (254, 673)], dark, 1.6)
        line(d, [(566, 302), (587, 395), (621, 548), (646, 673)], dark, 1.6)
        # scalloped sleeve edge line
        line(d, [(99, 645), (135, 629), (172, 616), (195, 622), (209, 674)], dark, 1.6)
        line(d, [(801, 645), (765, 629), (728, 616), (705, 622), (691, 674)], dark, 1.6)
        line(d, [(111, 711), (138, 699), (161, 686), (195, 674)], light, 1.6)
        line(d, [(789, 711), (762, 699), (739, 686), (705, 674)], light, 1.6)
        stitched(d, [(112, 704), (198, 674)], light, 1.3, 5, 3.5)
        stitched(d, [(788, 704), (702, 674)], light, 1.3, 5, 3.5)
        # Sleeve cuff placket small parallel stitches
        line(d, [(154, 677), (169, 586)], dark, 1.5)
        line(d, [(746, 677), (731, 586)], dark, 1.5)
    else:
        # Back yoke and its twin rows of topstitching
        line(d, [(318, 296), (368, 302), (450, 313), (532, 302), (582, 296)], dark, 1.7)
        stitched(d, [(320, 302), (368, 308), (450, 319), (532, 308), (580, 302)], light, 1.25, 6, 3.5)
        stitched(d, [(322, 308), (368, 314), (450, 325), (532, 314), (578, 308)], light, 1.0, 4, 3)
        line(d, [(326, 217), (286, 239), (249, 430), (232, 598)], dark, 1.7)
        line(d, [(574, 217), (614, 239), (651, 430), (668, 598)], dark, 1.7)
        line(d, [(331, 301), (309, 405), (280, 548), (252, 676)], dark, 1.7)
        line(d, [(569, 301), (591, 405), (620, 548), (648, 676)], dark, 1.7)
        # back box pleat and stitches
        line(d, [(448, 332), (448, 915)], dark, 1.7)
        line(d, [(454, 332), (452, 915)], light, 1.3)
        line(d, [(439, 330), (437, 913)], dark, 1.45)
        line(d, [(464, 330), (467, 912)], dark, 1.4)
        stitched(d, [(444, 324), (441, 909)], light, 1.1, 5, 3.3)
        stitched(d, [(459, 324), (460, 909)], light, 1.1, 5, 3.3)
        line(d, [(101, 644), (139, 629), (177, 616), (198, 622), (211, 674)], dark, 1.6)
        line(d, [(799, 644), (761, 629), (723, 616), (702, 622), (689, 674)], dark, 1.6)
        line(d, [(112, 711), (138, 699), (161, 686), (195, 674)], light, 1.6)
        line(d, [(788, 711), (762, 699), (739, 686), (705, 674)], light, 1.6)
        stitched(d, [(112, 704), (198, 674)], light, 1.3, 5, 3.5)
        stitched(d, [(788, 704), (702, 674)], light, 1.3, 5, 3.5)
    # Hem turned edge with fine topstitch
    line(d, [(273, 886), (288, 910), (425, 920), (475, 920), (612, 910), (631, 882)], dark, 1.6)
    line(d, [(280, 883), (292, 904), (426, 913), (474, 913), (610, 903), (622, 881)], light, 1.35)
    stitched(d, [(282, 879), (294, 900), (426, 909), (474, 909), (609, 899), (620, 877)], light, 1.1, 5, 3.1)

    # Collar layers
    if view == "front":
        # inner neck back stand curved seam
        line(d, [(367, 204), (399, 223), (450, 230), (502, 223), (533, 204)], dark, 2)
        line(d, [(372, 222), (413, 243), (449, 247), (487, 243), (530, 222)], light, 1.2)
    else:
        line(d, [(363, 203), (409, 189), (451, 184), (498, 189), (541, 203)], dark, 2)
        # inside neck label, sewn on the back yoke, only for back view
        label = Image.new("RGBA", bg.size, (0, 0, 0, 0)); ld = ImageDraw.Draw(label)
        ld.rounded_rectangle(pts([(399, 230), (501, 281)]), radius=4 * S, fill=(240, 236, 218, 243), outline=(158, 155, 131, 165), width=1 * S)
        ld.text((412 * S, 238 * S), f"SH-101-{garment}", font=font(15, True), fill=(45, 52, 45, 255))
        ld.text((412 * S, 261 * S), "DEMO SAMPLE", font=font(8, False), fill=(93, 102, 92, 255))
        ink.alpha_composite(label)
        for xx in (402, 498):
            line(d, [(xx, 235), (xx, 276)], (249, 247, 233, 190), 1.6)
    # Keep seam lines inside the garment silhouette so no stray strokes mimic defects.
    ink.putalpha(ImageChops.multiply(ink.getchannel("A"), full_mask))
    bg.alpha_composite(ink)

    # Collar as separate shaped pieces with soft edge shading and topstitching.
    collar = L((W, H)); cd = ImageDraw.Draw(collar)
    if view == "front":
        left = [(360, 200), (402, 216), (448, 229), (437, 272), (397, 302), (360, 279), (330, 252), (338, 226)]
        right = mirrored(left)
        for p in (left, right):
            cd.polygon(pts(p), fill=(171, 200, 216, 255), outline=(88, 123, 145, 200))
        # Slight brightness offset on folded collar leaf.
        cd.line(pts([(338, 229), (360, 207), (397, 220), (433, 235), (420, 270), (393, 291), (361, 272), (343, 246)]), fill=(229, 241, 243, 180), width=3 * S)
        cd.line(pts(mirrored([(338, 229), (360, 207), (397, 220), (433, 235), (420, 270), (393, 291), (361, 272), (343, 246)])), fill=(229, 241, 243, 180), width=3 * S)
        stitched(cd, [(346, 253), (364, 276), (396, 295), (427, 269), (440, 241)], (226, 237, 238, 195), 1.1, 5, 3)
        stitched(cd, mirrored([(346, 253), (364, 276), (396, 295), (427, 269), (440, 241)]), (226, 237, 238, 195), 1.1, 5, 3)
        # small dark collar seam (not a hole)
        cd.line(pts([(401, 217), (431, 231)]), fill=(98, 130, 149, 170), width=int(1.8 * S))
        cd.line(pts(mirrored([(401, 217), (431, 231)])), fill=(98, 130, 149, 170), width=int(1.8 * S))
    else:
        stand = [(361, 203), (374, 197), (408, 187), (450, 181), (493, 187), (526, 197), (539, 203), (520, 222), (488, 234), (450, 238), (412, 234), (381, 223)]
        cd.polygon(pts(stand), fill=(169, 199, 216, 255), outline=(84, 119, 140, 210))
        line(cd, [(369, 205), (409, 194), (450, 189), (491, 194), (531, 205)], (224, 238, 240, 185), 2 * S)
        stitched(cd, [(381, 220), (413, 230), (450, 233), (488, 230), (519, 220)], (222, 235, 238, 165), 1.15, 5, 3)
        cd.line(pts([(409, 192), (410, 229)]), fill=(95, 127, 146, 170), width=int(1.6 * S))
        cd.line(pts([(491, 192), (490, 229)]), fill=(95, 127, 146, 170), width=int(1.6 * S))
    # Clip any collar fills to just inside the shirt silhouette is not needed; coordinates lie on it.
    bg.alpha_composite(collar)

    details = L((W, H)); dd = ImageDraw.Draw(details)
    if view == "front":
        placket = [(440, 235), (462, 235), (466, 905), (438, 905)]
        dd.polygon(pts(placket), fill=(181, 206, 220, 224), outline=(95, 131, 151, 150), width=2 * S)
        # left and right topstitch lines
        line(dd, [(445, 248), (443, 899)], (229, 240, 243, 175), 1.5)
        stitched(dd, [(449, 264), (447, 900)], (215, 232, 239, 170), 1.05, 5.3, 3)
        stitched(dd, [(459, 264), (461, 900)], (101, 135, 153, 160), 1.15, 4.2, 3.4)
        line(dd, [(461, 251), (463, 898)], (230, 243, 247, 145), 1.45)
        # buttonhole bars at each button: small, vertically aligned, subtly shaded
        buttons_y = [289, 371, 454, 537, 620, 704, 791, 863]
        for i, y in enumerate(buttons_y):
            dd.rounded_rectangle(pts([(448, y - 9), (455, y + 9)]), radius=7, fill=(96, 130, 148, 195))
            dd.rounded_rectangle(pts([(449, y - 7), (455, y + 8)]), radius=3 * S, fill=(121, 153, 171, 160))
            # Every position has a button except the explicit missing-button teaching sample.
            if defect == "missing_button" and i == 3:
                continue
            draw_button(details, 452, y, 11.2, broken=(defect == "broken_button" and i == 4))
        # Tiny woven side tag on left side seam (not a defect).
        dd.rounded_rectangle(pts([(282, 864), (306, 877)]), radius=3 * S, fill=(232, 225, 199, 255), outline=(112, 118, 105, 150), width=1 * S)
        for j in range(3):
            line(dd, [(286, 867 + j * 2.6), (301, 867 + j * 2.6)], (91, 111, 106, 190), .8)
    bg.alpha_composite(details)

    # Optional teaching anomalies applied on a separate layer inside the garment.
    if defect in {"stain_major", "stain_slight"}:
        marks = Image.new("RGBA", bg.size, (0, 0, 0, 0)); mdraw = ImageDraw.Draw(marks)
        rr = random.Random(121)
        if view == "front" and defect == "stain_major":
            # Obvious, concentrated dark coffee-coloured spill on the main front chest.
            cx, cy = 540, 408
            for i in range(13):
                ang = i * 2.3998; rad = rr.uniform(3, 25)
                x, y = cx + math.cos(ang) * rad, cy + math.sin(ang) * rad * .78
                w = rr.uniform(18, 39); h = rr.uniform(14, 26)
                mdraw.ellipse(pts([(x - w / 2, y - h / 2), (x + w / 2, y + h / 2)]), fill=(84 + i % 3 * 8, 55 + i % 3 * 6, 34, rr.randint(115, 180)))
            # A few satellite splashes, irregular edges, darker absorbed centre.
            for x, y, r in [(500, 390, 6), (577, 410, 7), (552, 442, 4), (583, 429, 3.5), (521, 447, 2.8), (595, 397, 2.6)]:
                mdraw.ellipse(pts([(x - r, y - r * .85), (x + r, y + r * .85)]), fill=(84, 54, 34, 140))
            mdraw.ellipse(pts([(cx - 21, cy - 15), (cx + 22, cy + 14)]), fill=(52, 35, 26, 185))
            marks = marks.filter(ImageFilter.GaussianBlur(.9 * S))
            # Blend with underlying weave using multiply-like alpha so texture still shows.
            a = marks.getchannel("A"); a = Image.composite(a, Image.new("L", bg.size, 0), full_mask); marks.putalpha(a)
            bg.alpha_composite(marks)
        elif view == "back" and defect == "stain_slight":
            # One small, pale, slightly warm mark near the back hem; subordinate detail.
            for i in range(7):
                x = 573 + rr.uniform(-7, 7); y = 853 + rr.uniform(-4, 4)
                w = rr.uniform(5, 10); h = rr.uniform(3, 6)
                mdraw.ellipse(pts([(x - w / 2, y - h / 2), (x + w / 2, y + h / 2)]), fill=(151, 128, 91, rr.randint(42, 65)))
            marks = marks.filter(ImageFilter.GaussianBlur(.8 * S))
            a = marks.getchannel("A"); a = Image.composite(a, Image.new("L", bg.size, 0), full_mask); marks.putalpha(a)
            bg.alpha_composite(marks)
    elif defect == "loose_thread":
        # Visible light-coloured thread curling outside left cuff; no surrounding rupture.
        tl = L((W, H)); td = ImageDraw.Draw(tl)
        path = [(98, 672), (91, 681), (83, 688), (80, 698), (86, 704), (94, 703), (98, 710), (93, 718), (84, 722)]
        line(td, path, (219, 215, 194, 255), 2.7)
        line(td, path, (249, 241, 220, 170), 1.0)
        line(td, [(98, 672), (103, 677), (96, 682)], (233, 230, 215, 245), 2.0)
        tl = tl.filter(ImageFilter.GaussianBlur(.3 * S))
        bg.alpha_composite(tl)
    elif defect == "tear":
        # A clear ragged opening on the lower back with frayed edges and visible table beneath.
        tl = L((W, H)); td = ImageDraw.Draw(tl)
        center = (361, 779)
        points = []
        rr = random.Random(77)
        for i in range(42):
            ang = i * 2 * math.pi / 42
            rad = 27 + 9 * math.sin(3 * ang + .5) + rr.uniform(-4, 4)
            points.append((center[0] + math.cos(ang) * rad * .64, center[1] + math.sin(ang) * rad * 1.08))
        td.polygon(pts(points), fill=(74, 70, 59, 255))
        # glimpse of table under torn fabric and lighter shadow on lower edge
        inner = [(x * .82 + center[0] * .18, y * .85 + center[1] * .15 + 2) for x, y in points]
        td.polygon(pts(inner), fill=(163, 153, 135, 255))
        # raw frayed edge with short fiber-like threads around opening
        for i in range(0, len(points), 2):
            x, y = points[i]
            dx, dy = x - center[0], y - center[1]
            ln = rr.uniform(5, 13)
            q = (x + dx * .075 + rr.uniform(-4, 4), y + dy * .085 + rr.uniform(-3, 3))
            line(td, [(x, y), ((x + q[0]) / 2 + rr.uniform(-2, 2), (y + q[1]) / 2 + rr.uniform(-2, 2)), q], (107, 149, 174, 255), rr.uniform(1, 2.2))
        bg.alpha_composite(tl)

    # Finally add subtle photographic softness and vignette; image stays readable.
    bg = bg.filter(ImageFilter.GaussianBlur(.26 * S))
    arr = np.asarray(bg.convert("RGB")).astype(float)
    yy, xx = np.mgrid[0:H * S, 0:W * S]
    r2 = ((xx - W * S * .5) / (W * S * .75)) ** 2 + ((yy - H * S * .45) / (H * S * .82)) ** 2
    arr *= (1 - np.clip(r2 * .075, 0, .12))[:, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB").resize((W, H), Image.Resampling.LANCZOS)


SAMPLES = [
    {"id": "a-front", "file": "shirt_a_front_clean.png", "view": "front", "mime": "image/png", "case": "a", "garment_id": "A", "title": "样衣 A · 正面全貌", "hint": "先核对本案卷绑定样衣 A（内领标 SH-101-A）；基础款衬衫平铺正面，请观察是否有列明异常。"},
    {"id": "a-back", "file": "shirt_a_back_clean.png", "view": "back", "mime": "image/png", "case": "a", "garment_id": "A", "title": "样衣 A · 背面全貌", "hint": "与 A 正面配对的背面，内领标 SH-101-A，可见后育克。"},
    {"id": "b-front", "file": "shirt_b_front_stain.png", "view": "front", "mime": "image/png", "case": "b", "garment_id": "B", "title": "样衣 B · 正面全貌", "hint": "内领标 SH-101-B。前胸有可见深色污渍。先补证，不急着下结论。"},
    {"id": "b-back", "file": "shirt_b_back_clean.png", "view": "back", "mime": "image/png", "case": "b", "garment_id": "B", "title": "样衣 B · 背面全貌", "hint": "与 B 正面配对的背面，内领标 SH-101-B，用于完成同件取证。"},
    {"id": "t-back", "file": "shirt_t_back_minor.png", "view": "back", "mime": "image/png", "case": "t", "garment_id": "T", "title": "样衣 T · 背面全貌", "hint": "内领标 SH-101-T。后片下摆附近有一处较淡的小印迹；需补一张正面。"},
    {"id": "t-front", "file": "shirt_t_front_clean.png", "view": "front", "mime": "image/png", "case": "t", "garment_id": "T", "title": "样衣 T · 正面全貌", "hint": "与 T 背面配对的正面图，表面未见明显异常。"},
    {"id": "c-front", "file": "shirt_c_front_thread.png", "view": "front", "mime": "image/png", "case": "c", "garment_id": "C", "title": "样衣 C · 正面全貌", "hint": "内领标 SH-101-C 在背面；正面左袖口外露可见浮线；补背面后应用规则观察。"},
    {"id": "c-back", "file": "shirt_c_back_clean.png", "view": "back", "mime": "image/png", "case": "c", "garment_id": "C", "title": "样衣 C · 背面全貌", "hint": "与 C 正面配对的背面，内领标 SH-101-C，用于完成取证。"},
    {"id": "r-back", "file": "shirt_r_back_tear.png", "view": "back", "mime": "image/png", "case": "r", "garment_id": "R", "title": "样衣 R · 背面全貌", "hint": "内领标 SH-101-R。后片左下可见撕裂开口；先取证，再核对建议。"},
    {"id": "r-front", "file": "shirt_r_front_clean.png", "view": "front", "mime": "image/png", "case": "r", "garment_id": "R", "title": "样衣 R · 正面全貌", "hint": "与 R 背面配对的正面图。"},
    {"id": "d-front", "file": "shirt_d_front_missing_button.png", "view": "front", "mime": "image/png", "case": "d", "garment_id": "D", "title": "样衣 D · 正面全貌（缺扣）", "hint": "内领标 SH-101-D 在背面。前门襟有一处应有纽扣的位置未见纽扣。"},
    {"id": "d-back", "file": "shirt_d_back_clean.png", "view": "back", "mime": "image/png", "case": "d", "garment_id": "D", "title": "样衣 D · 背面全貌", "hint": "与 D 正面配对的背面图，内领标 SH-101-D。"},
    {"id": "x-blur-front", "file": "shirt_x_front_blurry.png", "view": "front", "mime": "image/png", "case": "x", "garment_id": "X", "title": "质量示例 · 正面失焦", "hint": "内领标 SH-101-X 在背面。明显失焦的教学照片，不应计入有效或作为缺陷判定依据。"},
    {"id": "x-back", "file": "shirt_x_back_clean.png", "view": "back", "mime": "image/png", "case": "x", "garment_id": "X", "title": "样衣 X · 背面全貌", "hint": "内领标 SH-101-X。背面清楚，但正面仍需清晰重拍。"}
]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "samples")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    cache = {}
    # Each physical teaching sample gets its own garment id, seed and label.
    garment_seeds = {"A": 21, "B": 22, "T": 23, "C": 24, "R": 25, "D": 26, "X": 27}
    def render(view, defect, garment="A"):
        seed = garment_seeds[garment]
        key = (view, defect, garment)
        if key not in cache:
            cache[key] = make_shirt(view, defect, seed, garment=garment)
        return cache[key]

    jobs = {
        "shirt_a_front_clean.png": ("front", None, "A"), "shirt_a_back_clean.png": ("back", None, "A"),
        "shirt_b_front_stain.png": ("front", "stain_major", "B"), "shirt_b_back_clean.png": ("back", None, "B"),
        "shirt_t_back_minor.png": ("back", "stain_slight", "T"), "shirt_t_front_clean.png": ("front", None, "T"),
        "shirt_c_front_thread.png": ("front", "loose_thread", "C"), "shirt_c_back_clean.png": ("back", None, "C"),
        "shirt_r_back_tear.png": ("back", "tear", "R"), "shirt_r_front_clean.png": ("front", None, "R"),
        "shirt_d_front_missing_button.png": ("front", "missing_button", "D"), "shirt_d_back_clean.png": ("back", None, "D"),
        "shirt_x_back_clean.png": ("back", None, "X"),
    }
    for name, (view, defect, garment) in jobs.items():
        img = render(view, defect, garment)
        img.save(args.out / name, "PNG", optimize=True)
        print("rendered", name, img.size)
    blur = render("front", None, "X").filter(ImageFilter.GaussianBlur(8.0))
    # Add slight motion blur direction to make the quality example unmistakable.
    blur = blur.filter(ImageFilter.BoxBlur(1.2))
    blur.save(args.out / "shirt_x_front_blurry.png", "PNG", optimize=True)
    print("rendered shirt_x_front_blurry.png", blur.size)
    (args.out / "samples.json").write_text(json.dumps(SAMPLES, ensure_ascii=False, indent=2), encoding="utf-8")

if __name__ == "__main__":
    main()
