"""Fixtures déterministes du QC cadence (déclarations figées, aucun média)."""
from __future__ import annotations


def _r(num: int, den: int = 1) -> dict:
    return {"numerateur": num, "denominateur": den}


def declaration_conforme() -> dict:
    """24000/1001 fps exact, 240 images sur 1001/100 s : conforme."""
    return {
        "version": 1,
        "duree_totale": _r(1001, 100),
        "fps_cible": _r(24000, 1001),
        "segments": [{
            "id": "plan-001",
            "debut": _r(0),
            "fin": _r(1001, 100),
            "fps_declare": _r(24000, 1001),
            "images_declarees": 240,
            "images_dupliquees": 0,
            "images_perdues": 0,
        }],
    }


def declaration_a_revoir() -> dict:
    """Changement de cadence + quelques dupliquées/perdues compensées."""
    return {
        "version": 1,
        "duree_totale": _r(20),
        "fps_cible": _r(25),
        "segments": [
            {
                "id": "plan-001", "debut": _r(0), "fin": _r(10),
                "fps_declare": _r(25),
                "images_declarees": 252, "images_dupliquees": 5,
                "images_perdues": 3,
            },
            {
                "id": "plan-002", "debut": _r(10), "fin": _r(20),
                "fps_declare": _r(50),
                "images_declarees": 500, "images_dupliquees": 0,
                "images_perdues": 0,
            },
        ],
    }


def declaration_non_conforme() -> dict:
    """Fps loin de la cible, trou de couverture, pertes massives."""
    return {
        "version": 1,
        "duree_totale": _r(30),
        "fps_cible": _r(24000, 1001),
        "segments": [{
            "id": "plan-001", "debut": _r(0), "fin": _r(10),
            "fps_declare": _r(30),
            "images_declarees": 300, "images_dupliquees": 60,
            "images_perdues": 60,
        }],
    }
