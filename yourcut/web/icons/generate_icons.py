"""Génère les icônes PWA + l'ICO Windows depuis le master Y Nova Cut.

Master unique : ``assets/logo/yourcut-logo-noir-blanc.svg`` (Y étoilé blanc
sur noir, viewBox 512). Ce script redessine exactement sa géométrie avec
Pillow, en suréchantillonnage x4 pour l'anticrénelage — aucun asset tiers,
aucun autre dessin (l'ancien Y timeline bleu royal a été retiré : une seule
identité partout). À relancer si le master change :

    python3 yourcut/web/icons/generate_icons.py

Produit, dans ce dossier :
- icon-192.png / icon-512.png : master tel quel (coins arrondis, alpha) ;
- icon-maskable-192.png / icon-maskable-512.png : plein cadre noir opaque,
  signe réduit à 79 % autour du centre pour tenir dans la zone sûre
  maskable (cercle central de 80 % du côté), pointe d'étoile incluse ;
- apple-touch-icon.png (180 px) : même plein cadre opaque réduit, iOS
  appliquant son propre masque (un SVG y est ignoré).

Produit aussi ``assets/logo/yourcut.ico`` : 9 tailles Windows
(16/20/24/32/40/48/64/128/256), entrées PNG (Windows Vista+), pour
l'installeur WiX — le favicon.ico 16/32/48 reste le favicon navigateur.
Chrome/Android exige les PNG 192/512 pour proposer l'installation PWA.
"""

import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SS = 4  # suréchantillonnage
SIZE = 512 * SS
WHITE = (255, 255, 255, 255)
BLACK = (0, 0, 0, 255)
MASKABLE_SCALE = 0.79  # signe dans la zone sûre (cercle central 80 %)
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

# Géométrie du master (viewBox 512) :
#   Y    : M92 92h104l60 104 60-104h104L306 268v152H206V268L92 92z
#   coupe: bande diagonale du masque, M64 318 448 196v52L64 370z (Y seul)
#   étoile: M414 52l14 42 42 14-42 14-14 42-14-42-42-14 42-14z
Y_POINTS = [(92, 92), (196, 92), (256, 196), (316, 92), (420, 92),
            (306, 268), (306, 420), (206, 420), (206, 268)]
CUT_POINTS = [(64, 318), (448, 196), (448, 248), (64, 370)]
SPARK_POINTS = [(414, 52), (428, 94), (470, 108), (428, 122), (414, 164),
                (400, 122), (358, 108), (400, 94)]


def _points(points, scale=1.0):
    """Coordonnées master -> canvas suréchantillonné, échelle au centre."""
    return [((256 + (x - 256) * scale) * SS,
             (256 + (y - 256) * scale) * SS) for x, y in points]


def _sign(scale=1.0):
    """Le signe blanc seul (Y coupé + étoile), fond transparent."""
    # Y via masque : plein, puis la bande de coupe en noir dans le masque.
    mask = Image.new("L", (SIZE, SIZE), 0)
    draw = ImageDraw.Draw(mask)
    draw.polygon(_points(Y_POINTS, scale), fill=255)
    draw.polygon(_points(CUT_POINTS, scale), fill=0)
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    img.paste(Image.new("RGBA", (SIZE, SIZE), WHITE), (0, 0), mask)
    ImageDraw.Draw(img).polygon(_points(SPARK_POINTS, scale), fill=WHITE)
    return img


def _artwork(maskable):
    """icon.svg (maskable=False) ou icon-maskable.svg, en 512*SS px."""
    if maskable:
        # Plein cadre opaque : le masque système rogne les bords, le signe
        # réduit à 79 % reste dans la zone sûre.
        img = Image.new("RGBA", (SIZE, SIZE), BLACK)
        img.alpha_composite(_sign(MASKABLE_SCALE))
        return img
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle(
        [0, 0, SIZE, SIZE], radius=112 * SS, fill=BLACK)
    img.alpha_composite(_sign())
    return img


def _save(img, name, size, opaque=False):
    out = img.resize((size, size), Image.LANCZOS)
    if opaque:
        # RGB sans canal alpha : opacité prouvable dès l'en-tête IHDR.
        out = out.convert("RGB")
    out.save(HERE / name, optimize=True)
    print(f"{name}: {size}x{size}")


def _save_ico(img):
    """assets/logo/yourcut.ico : 9 entrées PNG (16..256), coins alpha."""
    entries = []
    for size in ICO_SIZES:
        buf = io.BytesIO()
        img.resize((size, size), Image.LANCZOS).save(buf, format="PNG",
                                                      optimize=True)
        entries.append((size, buf.getvalue()))
    header = struct.pack("<HHH", 0, 1, len(entries))  # réservé, ICO, nb
    offset = len(header) + 16 * len(entries)
    directory, payload = b"", b""
    for size, png in entries:
        # 256 se code 0 dans l'octet largeur/hauteur du répertoire ICO.
        directory += struct.pack("<BBBBHHII", size % 256, size % 256,
                                 0, 0, 1, 32, len(png), offset)
        payload += png
        offset += len(png)
    path = REPO / "assets/logo/yourcut.ico"
    path.write_bytes(header + directory + payload)
    print(f"assets/logo/yourcut.ico: {len(entries)} tailles "
          f"{'/'.join(str(s) for s in ICO_SIZES)}")


def main():
    icon = _artwork(maskable=False)
    _save(icon, "icon-192.png", 192)
    _save(icon, "icon-512.png", 512)
    maskable = _artwork(maskable=True)
    _save(maskable, "icon-maskable-192.png", 192, opaque=True)
    _save(maskable, "icon-maskable-512.png", 512, opaque=True)
    # iOS applique son propre masque : plein cadre opaque, sans coins alpha.
    _save(maskable, "apple-touch-icon.png", 180, opaque=True)
    _save_ico(icon)


if __name__ == "__main__":
    main()
