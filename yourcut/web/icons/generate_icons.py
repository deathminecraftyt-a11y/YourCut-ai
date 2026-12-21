"""Génère les icônes PNG PWA depuis la géométrie des SVG maison.

Pourquoi : Chrome/Android exige des PNG 192/512 px pour proposer
l'installation d'une PWA (les icônes SVG seules ne suffisent pas), et iOS
ignore un apple-touch-icon en SVG. Aucun asset tiers : ce script redessine
exactement `icon.svg` / `icon-maskable.svg` (mêmes coordonnées, même
dégradé bleu royal) avec Pillow, en suréchantillonnage x4 pour
l'anticrénelage. À relancer si les SVG changent :

    python3 yourcut/web/icons/generate_icons.py

Produit : icon-192.png, icon-512.png, icon-maskable-192.png,
icon-maskable-512.png, apple-touch-icon.png (180 px, plein cadre opaque
pour le masque iOS).
"""

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
SS = 4  # suréchantillonnage
SIZE = 512 * SS
WHITE = (255, 255, 255, 255)
DARK = (0x0B, 0x12, 0x22, 255)
ROYAL = (0x1D, 0x4E, 0xD8, 255)
# Dégradé des SVG : 0 -> #1e40af, 0.55 -> #1d4ed8, 1 -> #3b82f6 (diagonal).
STOPS = [(0.0, (0x1E, 0x40, 0xAF)), (0.55, (0x1D, 0x4E, 0xD8)),
         (1.0, (0x3B, 0x82, 0xF6))]


def _lerp(a, b, t):
    return round(a + (b - a) * t)


def _gradient():
    """Dégradé diagonal (x+y)/2 colorisé par LUT, sans numpy."""
    vertical = Image.linear_gradient("L").resize((SIZE, SIZE))
    horizontal = vertical.transpose(Image.ROTATE_90)
    t = Image.blend(horizontal, vertical, 0.5)  # t = (x + y) / 2
    channels = []
    for channel in range(3):
        lut = []
        for value in range(256):
            pos = value / 255
            for (p0, c0), (p1, c1) in zip(STOPS, STOPS[1:]):
                if p0 <= pos <= p1:
                    lut.append(_lerp(c0[channel], c1[channel],
                                     (pos - p0) / (p1 - p0)))
                    break
        channels.append(t.point(lut))
    return Image.merge("RGB", channels).convert("RGBA")


def _scaled(points):
    return [(x * SS, y * SS) for x, y in points]


def _rounded(draw, box, radius, **kwargs):
    draw.rounded_rectangle([v * SS for v in box], radius=radius * SS,
                           **kwargs)


def _artwork(maskable):
    """Redessine icon.svg (maskable=False) ou icon-maskable.svg."""
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    gradient = _gradient()
    if maskable:
        img.paste(gradient, (0, 0))
        y_points = [(150, 138), (256, 252), (362, 138), (316, 138),
                    (256, 206), (196, 138)]
        stem, bar, fill_w = (234, 252, 278, 338), (136, 368, 376, 398), 140
        knob, knob_r, stroke = (276, 383), 23, 9
    else:
        draw = ImageDraw.Draw(img)
        _rounded(draw, (0, 0, 512, 512), 112, fill=DARK)
        mask = Image.new("L", (SIZE, SIZE), 0)
        _rounded(ImageDraw.Draw(mask), (24, 24, 488, 488), 96, fill=255)
        img.paste(gradient, (0, 0), mask)
        y_points = [(128, 116), (256, 252), (384, 116), (330, 116),
                    (256, 198), (182, 116)]
        stem, bar, fill_w = (232, 252, 280, 348), (112, 384, 400, 418), 168
        knob, knob_r, stroke = (280, 401), 26, 10

    draw = ImageDraw.Draw(img)
    draw.polygon(_scaled(y_points), fill=WHITE)
    _rounded(draw, stem, 10, fill=WHITE)
    # Piste de timeline : fond blanc 35 % puis progression pleine.
    overlay = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    _rounded(ImageDraw.Draw(overlay), bar, (bar[3] - bar[1]) / 2,
             fill=(255, 255, 255, round(0.35 * 255)))
    img.alpha_composite(overlay)
    draw = ImageDraw.Draw(img)
    _rounded(draw, (bar[0], bar[1], bar[0] + fill_w, bar[3]),
             (bar[3] - bar[1]) / 2, fill=WHITE)
    # Bouton de lecture : trait SVG centré sur le rayon -> boîte élargie.
    outer = knob_r + stroke / 2
    draw.ellipse([(knob[0] - outer) * SS, (knob[1] - outer) * SS,
                  (knob[0] + outer) * SS, (knob[1] + outer) * SS],
                 fill=WHITE, outline=ROYAL, width=stroke * SS)
    return img


def _save(img, name, size):
    out = img.resize((size, size), Image.LANCZOS)
    out.save(HERE / name, optimize=True)
    print(f"{name}: {size}x{size}")


def main():
    icon = _artwork(maskable=False)
    _save(icon, "icon-192.png", 192)
    _save(icon, "icon-512.png", 512)
    maskable = _artwork(maskable=True)
    _save(maskable, "icon-maskable-192.png", 192)
    _save(maskable, "icon-maskable-512.png", 512)
    # iOS applique son propre masque : plein cadre opaque, sans coins alpha.
    _save(maskable, "apple-touch-icon.png", 180)


if __name__ == "__main__":
    main()
