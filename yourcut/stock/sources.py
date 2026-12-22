"""Catalogue typé des sources d'assets libres (ressources §4.1).

Chaque source déclare : types d'assets, licence, attribution, limites
gratuit/payant, plateformes couvertes, accès (API sans clé / clé via
coffre / manuel) et statut. Seules les sources ``api_sans_cle``
actives sont branchées en recherche/import automatiques
(Openverse, Wikimedia Commons — priorité §4.4). Les autres sont
documentées pour le garde-fou : une source en pause (Pixabay,
décision Nlox 2026-12-15) ou à clés en pause (Pexels) ne doit jamais
être utilisée en douce, et aucune clé ne transite par le chat/code.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

__all__ = ["StockSource", "SOURCES", "source_by_id", "active_api_sources"]


@dataclass(frozen=True)
class StockSource:
    id: str
    nom: str
    kinds: tuple            # sous-ensemble de ("video", "audio", "image")
    licence: str
    attribution: str
    limites: str
    plateformes: str
    acces: str              # api_sans_cle | cle_coffre | manuel
    statut: str             # active | pause | cles_en_pause | manuelle
    note_fr: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id, "nom": self.nom, "kinds": list(self.kinds),
            "licence": self.licence, "attribution": self.attribution,
            "limites": self.limites, "plateformes": self.plateformes,
            "acces": self.acces, "statut": self.statut,
            "note_fr": self.note_fr,
        }


SOURCES: tuple = (
    StockSource(
        "openverse", "Openverse", ("image", "audio"),
        "CC0 par défaut (CC BY seulement sur accord, crédit généré)",
        "Aucune en CC0 ; obligatoire en CC BY",
        "Gratuit sans clé, quotas anonymes (429 possibles)",
        "Toutes", "api_sans_cle", "active",
        "Indexe Freesound/Jamendo/Flickr… ; pas de vidéo. Licence "
        "revérifiée par asset à l'import."),
    StockSource(
        "wikimedia", "Wikimedia Commons", ("video", "image", "audio"),
        "Licence par fichier (domaine public/CC0/CC BY gardés ; "
        "SA/NC/ND écartés)",
        "Selon fichier ; générée dans la preuve",
        "Gratuit sans clé ; recherche parfois saturée (erreur typée)",
        "Toutes", "api_sans_cle", "active",
        "NASA/agences fédérales US = domaine public, bon B-roll. "
        "Licence lue dans extmetadata, revérifiée à l'import."),
    StockSource(
        "pixabay", "Pixabay", ("video", "image", "audio"),
        "Licence Pixabay (commercial, sans crédit, pas de "
        "redistribution du fichier seul)",
        "Non obligatoire",
        "Gratuit avec clé",
        "Toutes", "cle_coffre", "pause",
        "EN PAUSE : décision Nlox du 2026-12-15 (clé coffre refusée). "
        "Ne pas redéposer de clé ni relancer sans réouverture "
        "explicite."),
    StockSource(
        "pexels", "Pexels", ("video", "image"),
        "Licence Pexels (commercial, sans crédit)",
        "Non obligatoire",
        "Gratuit avec clé ; émission de nouvelles clés en pause "
        "(constaté déc. 2026)",
        "Toutes", "cle_coffre", "cles_en_pause",
        "Ne pas bloquer l'intégration dessus."),
    StockSource(
        "mixkit", "Mixkit", ("video", "audio"),
        "Free License seulement (Restricted écarté)",
        "Selon asset",
        "Gratuit manuel",
        "Toutes", "manuel", "manuelle"),
    StockSource(
        "videvo", "Videvo", ("video",),
        "Par fichier : gratuit uniquement, attribution à vérifier, "
        "premium/filigrane écartés",
        "Selon fichier",
        "Gratuit partiel",
        "Toutes", "manuel", "manuelle"),
    StockSource(
        "coverr", "Coverr", ("video",),
        "Licence Coverr (B-roll)",
        "Non obligatoire",
        "Gratuit manuel",
        "Toutes", "manuel", "manuelle"),
    StockSource(
        "youtube-audio-library", "Bibliothèque audio YouTube",
        ("audio",),
        "Licence YouTube ; certains titres avec attribution",
        "Selon titre",
        "Gratuit",
        "YouTube uniquement (pas TikTok/Instagram)",
        "manuel", "manuelle"),
    StockSource(
        "tiktok-cml", "TikTok Commercial Music Library", ("audio",),
        "Licence TikTok commerciale",
        "Selon titre",
        "Gratuit",
        "TikTok uniquement",
        "manuel", "manuelle"),
    StockSource(
        "uppbeat", "Uppbeat (gratuit)", ("audio",),
        "Crédit exact obligatoire dans chaque description ; pas de "
        "safelist en gratuit, claims possibles",
        "Obligatoire, texte exact",
        "Très limité : 3 téléchargements puis +1/mois ; payant = "
        "safelist (aucun achat sans accord)",
        "Selon licence du titre", "manuel", "manuelle"),
    StockSource(
        "ncs", "NCS (NoCopyrightSounds)", ("audio",),
        "Utilisable créateurs indépendants avec crédit exact",
        "Obligatoire, texte exact",
        "Gratuit",
        "Selon conditions NCS", "manuel", "manuelle"),
    StockSource(
        "auboutdufil-unminus", "Auboutdufil / Unminus", ("audio",),
        "Licence par morceau à vérifier avant usage monétisé",
        "Selon morceau",
        "Gratuit",
        "Toutes si licence OK", "manuel", "manuelle"),
    StockSource(
        "lasonotheque", "LaSonothèque", ("audio",),
        "Licence par son à vérifier avant usage monétisé",
        "Selon son",
        "Gratuit",
        "Toutes si licence OK", "manuel", "manuelle"),
    StockSource(
        "elevenlabs-sfx", "ElevenLabs Sound Effects", ("audio",),
        "Droits commerciaux selon plan/compte : à vérifier sur le "
        "compte réel, ne pas présumer gratuit = commercial",
        "Selon plan",
        "Selon plan",
        "Selon plan", "manuel", "manuelle"),
    StockSource(
        "voicy", "Voicy", ("audio",),
        "Gratuit = risque (memes/extraits non garantis) ; offre "
        "protégée = Premium payante (aucun achat sans accord)",
        "Selon offre",
        "Gratuit risqué / Premium payant",
        "Chaînes liées (Premium)", "manuel", "manuelle"),
)


def source_by_id(source_id: str) -> Optional[StockSource]:
    for source in SOURCES:
        if source.id == source_id:
            return source
    return None


def active_api_sources(kind: Optional[str] = None) -> list:
    """Sources branchées en recherche/import automatiques."""
    return [s for s in SOURCES
            if s.acces == "api_sans_cle" and s.statut == "active"
            and (kind is None or kind in s.kinds)]
