"""Contrat simulé d'identification de langue IA — logique pure.

Prototype catalogue YourCut : l'hôte *déclare* des segments (texte ou
audio) et des candidats langue avec scores rationnels exacts ; ce module
applique seulement un seuil et une marge déterministes et propose un
routage (transcription / traduction / revue humaine). Il ne lit aucun
fichier, n'analyse aucun média, ne détecte réellement aucune langue et
n'identifie ni locuteur ni personne. Toute confiance est donc
« déclaré non vérifié ».

Choix fail-closed :
- langues en liste fermée documentée (``LANGUES_AUTORISEES``), codes
  exacts, aucune normalisation silencieuse (``FR``, ``fr_be`` refusés ;
  ``auto``/``und``/``inconnu`` refusés — « indéterminé » est un état
  calculé, jamais une entrée) ; variantes régionales seulement celles
  listées, jamais fusionnées avec leur langue de base ;
- scores, seuil et marge en rationnels exacts
  ``{"numerateur": int, "denominateur": int}`` : flottants et booléens
  déguisés en nombres refusés pour toute décision ;
- si les scores sont des probabilités non exhaustives, la masse non
  déclarée (``1 - somme``) concurrence le premier candidat pour la
  marge : on ne retient pas une langue battue par l'inconnu ;
- segment mixte (≥ 2 candidats au seuil) signalé sans forcer une
  langue unique, sauf politique explicite contraire de l'hôte ;
- sortie = proposition seulement, jamais exécutée ; aucun texte
  inventé (le contenu des segments n'est même pas accepté en entrée,
  seulement leurs bornes déclarées), aucun segment supprimé.
"""

from __future__ import annotations

import json
import re
from fractions import Fraction
from typing import Any, Mapping, Optional

__all__ = [
    "ContractError",
    "proposer_identification_langue",
    "LANGUES_AUTORISEES",
    "SCRIPTS_AUTORISES",
    "POLITIQUES_MIXTES",
    "POLITIQUES_AGREGAT",
    "ROUTAGES_PROPOSES",
    "MAX_SEGMENTS",
    "MAX_CANDIDATS_PAR_SEGMENT",
    "MAX_JSON_OCTETS",
    "MAX_AVERTISSEMENTS",
]

MAX_SEGMENTS = 2_000
MAX_CANDIDATS_PAR_SEGMENT = 16
MAX_JSON_OCTETS = 1_000_000
MAX_AVERTISSEMENTS = 32
MAX_DUREE_MS = 24 * 60 * 60 * 1000
MAX_LONGUEUR_TEXTE = 10_000_000
_MAX_DENOMINATEUR = 1_000_000

# Liste fermée des langues. Toute variante régionale acceptée est
# explicitement ici ; rien n'est déduit ni normalisé.
LANGUES_AUTORISEES = frozenset({
    "ar", "de", "el", "en", "en-GB", "en-US", "es", "fa", "fr",
    "fr-BE", "fr-CA", "fr-FR", "he", "hi", "it", "ja", "ko", "nl",
    "nl-BE", "pl", "pt", "pt-BR", "ru", "th", "tr", "uk", "ur",
    "zh-Hans", "zh-Hant",
})
_LANGUES_INTERDITES = frozenset({
    "auto", "und", "unknown", "inconnu", "indetermine", "indéterminé",
    "mul", "zxx", "mis",
})

# Écritures déclarables (codes type ISO 15924) et compatibilité
# déclarative par langue : un script incompatible avec le candidat de
# tête déclenche un avertissement et un routage revue humaine, jamais
# un changement silencieux de décision.
SCRIPTS_AUTORISES = frozenset({
    "Arab", "Cyrl", "Deva", "Grek", "Hang", "Hans", "Hant", "Hebr",
    "Hira", "Jpan", "Kana", "Latn", "Thai",
})
_SCRIPTS_PAR_LANGUE = {
    "ar": {"Arab"}, "de": {"Latn"}, "el": {"Grek"}, "en": {"Latn"},
    "en-GB": {"Latn"}, "en-US": {"Latn"}, "es": {"Latn"},
    "fa": {"Arab"}, "fr": {"Latn"}, "fr-BE": {"Latn"},
    "fr-CA": {"Latn"}, "fr-FR": {"Latn"}, "he": {"Hebr"},
    "hi": {"Deva"}, "it": {"Latn"}, "ja": {"Jpan", "Hira", "Kana"},
    "ko": {"Hang"}, "nl": {"Latn"}, "nl-BE": {"Latn"},
    "pl": {"Latn"}, "pt": {"Latn"}, "pt-BR": {"Latn"},
    "ru": {"Cyrl"}, "th": {"Thai"}, "tr": {"Latn"}, "uk": {"Cyrl"},
    "ur": {"Arab"}, "zh-Hans": {"Hans"}, "zh-Hant": {"Hant"},
}

TYPES_SCORES = frozenset({"probabilites", "scores_non_normalises"})
POLITIQUES_MIXTES = frozenset({
    "signaler_sans_forcer", "retenir_si_marge_satisfaite",
    "refuser_demande",
})
POLITIQUES_AGREGAT = frozenset({
    "aucun", "proportions_par_segment", "proportions_ponderees",
})
ROUTAGES_PROPOSES = frozenset({
    "transcription", "traduction", "revue_humaine",
    "conserver_sans_traduction",
})

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
_SEGMENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_MODELE_NOM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_VERSION = re.compile(
    r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_LICENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]{0,63}$")

# Clés refusées nommément où qu'elles apparaissent : identité /
# biométrie (hors périmètre, jamais) et chemins / URL (aucun fichier).
_CLES_IDENTITE = frozenset({
    "speaker", "locuteur", "personne", "person", "identite",
    "biometrie", "biometric", "voiceprint", "empreinte_vocale",
    # « nom » est volontairement absent : c'est la clé légitime de
    # modele.nom, bornée par regex ; un nom de personne n'a aucune
    # clé où se loger dans la forme exacte.
    "visage", "face", "prenom", "email", "telephone",
})
_CLES_CHEMIN = frozenset({
    "path", "chemin", "fichier", "file", "url", "uri", "href",
    "dossier", "repertoire",
})


class ContractError(ValueError):
    """Refus du contrat, avec code stable pour les tests et l'UI."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> ContractError:
    return ContractError(code, message)


def _scan_cles_interdites(data: Any, profondeur: int = 0) -> None:
    if profondeur > 12:
        raise _fail("payload_trop_profond", "payload: imbrication excessive")
    if isinstance(data, Mapping):
        for key, value in data.items():
            if not isinstance(key, str):
                raise _fail("payload_keys", "payload: clés chaînes attendues")
            lowered = key.lower()
            if lowered in _CLES_IDENTITE:
                raise _fail(
                    "champ_identite_interdit",
                    f"{key}: identification de personne hors périmètre",
                )
            if lowered in _CLES_CHEMIN:
                raise _fail(
                    "champ_chemin_interdit",
                    f"{key}: aucun chemin ni URL, asset_id opaque seulement",
                )
            _scan_cles_interdites(value, profondeur + 1)
    elif isinstance(data, list):
        for item in data:
            _scan_cles_interdites(item, profondeur + 1)


def _exact_keys(data: Mapping[str, Any], expected: set, where: str) -> None:
    keys = set(data.keys())
    if keys != expected:
        raise _fail(
            "champ_inconnu_ou_manquant",
            f"{where}: clés {sorted(expected)} attendues, "
            f"reçu {sorted(map(str, keys))}",
        )


def _label(value: Any, pattern: re.Pattern, code: str, field: str) -> str:
    if isinstance(value, str) and any(c in value for c in "/\\:"):
        raise _fail(
            "chemin_ou_url_interdit",
            f"{field}: chemin/URL interdit, identifiant opaque attendu",
        )
    if not isinstance(value, str) or not pattern.match(value):
        raise _fail(code, f"{field}: format invalide")
    return value


def _entier(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail(
            "entier_exact_attendu",
            f"{field}: entier exact attendu (booléen/flottant refusés)",
        )
    return value


def _rationnel(value: Any, field: str) -> Fraction:
    """Rationnel exact borné dans [0, 1] ; flottants refusés."""
    if isinstance(value, bool) or isinstance(value, float):
        raise _fail(
            "flottant_ambigu_refuse",
            f"{field}: rationnel exact attendu, pas de flottant/booléen",
        )
    if not isinstance(value, Mapping):
        raise _fail(
            "rationnel_attendu",
            f"{field}: objet numerateur/denominateur attendu",
        )
    _exact_keys(value, {"numerateur", "denominateur"}, field)
    numerateur = _entier(value["numerateur"], f"{field}.numerateur")
    denominateur = _entier(value["denominateur"], f"{field}.denominateur")
    if not 1 <= denominateur <= _MAX_DENOMINATEUR:
        raise _fail("rationnel_hors_bornes", f"{field}: dénominateur borné")
    if not 0 <= numerateur <= denominateur:
        raise _fail("score_hors_bornes", f"{field}: hors [0, 1]")
    return Fraction(numerateur, denominateur)


def _fraction_dict(value: Fraction) -> dict:
    return {"numerateur": value.numerator, "denominateur": value.denominator}


def _langue(value: Any, field: str) -> str:
    if isinstance(value, str) and value.lower() in _LANGUES_INTERDITES:
        raise _fail(
            "langue_interdite",
            f"{field}: {value!r} refusé ; l'indéterminé est calculé, "
            "jamais déclaré",
        )
    if not isinstance(value, str) or value not in LANGUES_AUTORISEES:
        raise _fail(
            "langue_hors_liste",
            f"{field}: code exact de la liste fermée attendu "
            "(aucune normalisation silencieuse)",
        )
    return value


def _langue_optionnelle(value: Any, field: str) -> Optional[str]:
    return None if value is None else _langue(value, field)


def _choix(value: Any, autorises: frozenset, code: str, field: str) -> str:
    if not isinstance(value, str) or value not in autorises:
        raise _fail(code, f"{field}: valeur fermée {sorted(autorises)}")
    return value


def _modele(value: Any) -> Optional[dict]:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise _fail("modele_type", "modele: objet ou null attendu")
    _exact_keys(
        value,
        {"nom", "version", "sha256", "licence_code", "licence_poids"},
        "modele",
    )
    nom = _label(value["nom"], _MODELE_NOM, "modele_nom", "modele.nom")
    if ".." in nom:
        raise _fail("chemin_ou_url_interdit", "modele.nom: '..' interdit")
    version = value["version"]
    if not isinstance(version, str) or not _VERSION.match(version):
        raise _fail(
            "modele_version_non_epinglee",
            "modele.version: version exacte x.y.z attendue",
        )
    sha = value["sha256"]
    if not isinstance(sha, str) or not _SHA256.match(sha):
        raise _fail(
            "modele_sha256_invalide",
            "modele.sha256: 64 hexadécimaux minuscules attendus",
        )
    licences = {}
    for field in ("licence_code", "licence_poids"):
        licence = value[field]
        if (
            not isinstance(licence, str)
            or not _LICENCE.match(licence)
            or licence.lower() in {"unknown", "inconnue", "none"}
        ):
            raise _fail(
                "modele_licence_non_declaree",
                f"modele.{field}: licence déclarée requise",
            )
        licences[field] = licence
    return {
        "nom": nom, "version": version, "sha256": sha,
        "licence_code": licences["licence_code"],
        "licence_poids": licences["licence_poids"],
        "verification": "declare_non_verifie",
    }


def _segments(
    value: Any, duree_ms: Optional[int], longueur_texte: Optional[int]
) -> list:
    if isinstance(value, (str, bytes)) or not isinstance(value, list):
        raise _fail("segments_type", "segments: liste attendue")
    if not value:
        raise _fail("segments_vides", "segments: au moins un segment")
    if len(value) > MAX_SEGMENTS:
        raise _fail("segments_trop_nombreux", f"segments: > {MAX_SEGMENTS}")
    segments = []
    ids_vus = set()
    bornes_par_type: dict = {"audio": [], "texte": []}
    for raw in value:
        if not isinstance(raw, Mapping):
            raise _fail("segment_type", "segment: objet attendu")
        _exact_keys(
            raw,
            {"segment_id", "type_segment", "debut", "fin",
             "script_declare", "candidats"},
            "segment",
        )
        segment_id = _label(
            raw["segment_id"], _SEGMENT_ID, "segment_id_invalide",
            "segment_id",
        )
        if segment_id in ids_vus:
            raise _fail("segment_duplique", f"segment_id dupliqué: {segment_id}")
        ids_vus.add(segment_id)
        type_segment = _choix(
            raw["type_segment"], frozenset({"audio", "texte"}),
            "type_segment_invalide", "type_segment",
        )
        debut = _entier(raw["debut"], "debut")
        fin = _entier(raw["fin"], "fin")
        if debut < 0 or fin <= debut:
            raise _fail("bornes_segment_invalides", "0 <= debut < fin requis")
        borne_max = duree_ms if type_segment == "audio" else longueur_texte
        if borne_max is None:
            raise _fail(
                "borne_asset_manquante",
                f"segment {type_segment}: borne asset déclarée requise "
                "(duree_ms ou longueur_texte_caracteres)",
            )
        if fin > borne_max:
            raise _fail(
                "segment_hors_bornes",
                "segment au-delà de la borne déclarée de l'asset",
            )
        script = raw["script_declare"]
        if script is not None and (
            not isinstance(script, str) or script not in SCRIPTS_AUTORISES
        ):
            raise _fail(
                "script_hors_liste",
                "script_declare: code de la liste fermée ou null",
            )
        candidats = _candidats(raw["candidats"])
        bornes_par_type[type_segment].append((debut, fin, segment_id))
        segments.append({
            "segment_id": segment_id,
            "type_segment": type_segment,
            "debut": debut,
            "fin": fin,
            "script_declare": script,
            "candidats": candidats,
        })
    for type_segment, bornes in bornes_par_type.items():
        bornes.sort()
        for (_, fin_prec, _), (debut, _, segment_id) in zip(
            bornes, bornes[1:]
        ):
            if debut < fin_prec:
                raise _fail(
                    "segments_chevauchants",
                    f"segments {type_segment} chevauchants ou dupliqués "
                    f"(dont {segment_id})",
                )
    return segments


def _candidats(value: Any) -> list:
    if isinstance(value, (str, bytes)) or not isinstance(value, list):
        raise _fail("candidats_type", "candidats: liste attendue")
    if not value:
        raise _fail("candidats_vides", "candidats: au moins un candidat")
    if len(value) > MAX_CANDIDATS_PAR_SEGMENT:
        raise _fail(
            "candidats_trop_nombreux",
            f"candidats: > {MAX_CANDIDATS_PAR_SEGMENT} par segment",
        )
    candidats = []
    langues_vues = set()
    for raw in value:
        if not isinstance(raw, Mapping):
            raise _fail("candidat_type", "candidat: objet attendu")
        _exact_keys(raw, {"langue", "score"}, "candidat")
        langue = _langue(raw["langue"], "candidat.langue")
        if langue in langues_vues:
            raise _fail("candidat_duplique", f"langue dupliquée: {langue}")
        langues_vues.add(langue)
        candidats.append({
            "langue": langue,
            "score": _rationnel(raw["score"], "candidat.score"),
        })
    # Tri déterministe : score décroissant, code croissant à égalité
    # (l'égalité en tête reste indéterminée, jamais tranchée par le tri).
    candidats.sort(key=lambda c: (-c["score"], c["langue"]))
    return candidats


def proposer_identification_langue(demande: Mapping[str, Any]) -> dict:
    """Propose une langue par segment déclaré ; n'exécute rien.

    Lève ``ContractError`` (code stable) sur toute entrée hors contrat :
    aucun résultat partiel n'est produit dans ce cas. Ne mute pas
    ``demande`` et est idempotente (même entrée, même sortie).
    """
    if not isinstance(demande, Mapping):
        raise _fail("payload_type", "demande: objet attendu")
    try:
        taille = len(json.dumps(demande, ensure_ascii=False).encode("utf-8"))
    except RecursionError:
        raise _fail("payload_trop_profond", "demande: imbrication excessive")
    except (TypeError, ValueError):
        raise _fail("payload_non_json", "demande: forme JSON requise")
    if taille > MAX_JSON_OCTETS:
        raise _fail(
            "payload_trop_grand", f"demande: > {MAX_JSON_OCTETS} octets JSON"
        )
    _scan_cles_interdites(demande)
    _exact_keys(
        demande,
        {"asset_id", "duree_ms", "longueur_texte_caracteres", "modele",
         "type_scores", "candidats_exhaustifs", "seuil_confiance",
         "marge_minimale", "politique_mixte", "politique_agregat",
         "langue_attendue", "langue_cible", "segments"},
        "demande",
    )
    asset_id = _label(
        demande["asset_id"], _ASSET_ID, "asset_id_invalide", "asset_id"
    )
    duree_ms = demande["duree_ms"]
    if duree_ms is not None:
        duree_ms = _entier(duree_ms, "duree_ms")
        if not 1 <= duree_ms <= MAX_DUREE_MS:
            raise _fail("duree_hors_bornes", "duree_ms hors bornes simulées")
    longueur_texte = demande["longueur_texte_caracteres"]
    if longueur_texte is not None:
        longueur_texte = _entier(
            longueur_texte, "longueur_texte_caracteres"
        )
        if not 1 <= longueur_texte <= MAX_LONGUEUR_TEXTE:
            raise _fail(
                "longueur_texte_hors_bornes",
                "longueur_texte_caracteres hors bornes simulées",
            )
    modele = _modele(demande["modele"])
    type_scores = _choix(
        demande["type_scores"], TYPES_SCORES,
        "type_scores_invalide", "type_scores",
    )
    exhaustifs = demande["candidats_exhaustifs"]
    if not isinstance(exhaustifs, bool):
        raise _fail(
            "candidats_exhaustifs_type",
            "candidats_exhaustifs: booléen strict attendu",
        )
    if exhaustifs and type_scores != "probabilites":
        raise _fail(
            "combinaison_incoherente",
            "candidats_exhaustifs n'a de sens qu'avec des probabilités",
        )
    seuil = _rationnel(demande["seuil_confiance"], "seuil_confiance")
    if seuil <= 0:
        raise _fail(
            "seuil_hors_bornes",
            "seuil_confiance: strictement positif requis (fail-closed)",
        )
    marge = _rationnel(demande["marge_minimale"], "marge_minimale")
    if marge >= 1:
        raise _fail("marge_hors_bornes", "marge_minimale: < 1 requis")
    politique_mixte = _choix(
        demande["politique_mixte"], POLITIQUES_MIXTES,
        "politique_mixte_invalide", "politique_mixte",
    )
    politique_agregat = _choix(
        demande["politique_agregat"], POLITIQUES_AGREGAT,
        "politique_agregat_invalide", "politique_agregat",
    )
    langue_attendue = _langue_optionnelle(
        demande["langue_attendue"], "langue_attendue"
    )
    langue_cible = _langue_optionnelle(demande["langue_cible"], "langue_cible")
    segments = _segments(demande["segments"], duree_ms, longueur_texte)

    avertissements: list = []

    def avertir(code: str, segment_id: Optional[str] = None) -> None:
        avertissements.append({"code": code, "segment_id": segment_id})

    if modele is None:
        avertir("modele_absent_scores_declares_par_hote")
    if type_scores == "scores_non_normalises":
        avertir("scores_non_probabilistes")
    types_presents = {s["type_segment"] for s in segments}
    if duree_ms is not None and "audio" not in types_presents:
        avertir("borne_duree_sans_segment_audio")
    if longueur_texte is not None and "texte" not in types_presents:
        avertir("borne_texte_sans_segment_texte")
    if langue_cible is not None and "texte" not in types_presents:
        avertir("langue_cible_sans_segment_texte")

    resultats = []
    for segment in segments:
        candidats = segment["candidats"]
        somme = sum((c["score"] for c in candidats), Fraction(0))
        masse_non_declaree: Optional[Fraction] = None
        if type_scores == "probabilites":
            if somme > 1:
                raise _fail(
                    "probabilites_somme_incoherente",
                    "somme des probabilités > 1 sur un segment",
                )
            if exhaustifs and somme != 1:
                raise _fail(
                    "probabilites_somme_incoherente",
                    "candidats exhaustifs : somme exactement 1 requise",
                )
            masse_non_declaree = Fraction(1) - somme
        premier = candidats[0]
        deuxieme_score = (
            candidats[1]["score"] if len(candidats) > 1 else Fraction(0)
        )
        concurrent = deuxieme_score
        if masse_non_declaree is not None and not exhaustifs:
            concurrent = max(concurrent, masse_non_declaree)
        mixte = sum(1 for c in candidats if c["score"] >= seuil) >= 2
        if mixte and politique_mixte == "refuser_demande":
            raise _fail(
                "segment_mixte_refuse",
                f"segment {segment['segment_id']} mixte refusé par "
                "la politique déclarée (aucun résultat partiel)",
            )
        ecart = premier["score"] - concurrent
        raisons = []
        if premier["score"] < seuil:
            raisons.append("seuil_non_atteint")
        if premier["score"] == concurrent and concurrent > 0:
            raisons.append("egalite_en_tete")
        elif ecart < marge:
            raisons.append("marge_insuffisante")
        if (
            masse_non_declaree is not None
            and not exhaustifs
            and masse_non_declaree > deuxieme_score
            # Stricte : à écart exactement égal à la marge, la marge
            # est satisfaite et la masse ne bloque pas.
            and masse_non_declaree > premier["score"] - marge
            and masse_non_declaree > 0
        ):
            raisons.append("masse_non_declaree_concurrente")
        if mixte and politique_mixte == "signaler_sans_forcer":
            raisons.append("mixte_sans_forcer")
        retenue = not raisons
        langue_retenue = premier["langue"] if retenue else None

        script = segment["script_declare"]
        script_incompatible = (
            script is not None
            and script not in _SCRIPTS_PAR_LANGUE[premier["langue"]]
        )
        if mixte:
            avertir("segment_mixte", segment["segment_id"])
        if not retenue:
            avertir("segment_indetermine", segment["segment_id"])
        if script_incompatible:
            avertir(
                "script_incompatible_avec_candidat_principal",
                segment["segment_id"],
            )
        if retenue and langue_attendue is not None \
                and langue_retenue != langue_attendue:
            avertir("ecart_langue_attendue", segment["segment_id"])
        bases = {c["langue"].split("-")[0] for c in candidats}
        if len(bases) < len(candidats):
            avertir(
                "variantes_concurrentes_non_fusionnees",
                segment["segment_id"],
            )
        if masse_non_declaree is not None and masse_non_declaree > 0:
            avertir("masse_non_declaree", segment["segment_id"])

        if not retenue or script_incompatible:
            routage = "revue_humaine"
        elif segment["type_segment"] == "audio":
            routage = "transcription"
        elif langue_cible is not None and langue_retenue != langue_cible:
            routage = "traduction"
        else:
            routage = "conserver_sans_traduction"

        resultats.append({
            "segment_id": segment["segment_id"],
            "type_segment": segment["type_segment"],
            "debut": segment["debut"],
            "fin": segment["fin"],
            "unite": "ms" if segment["type_segment"] == "audio"
                     else "caracteres",
            "script_declare": script,
            "statut": "retenue" if retenue else "indetermine",
            "langue_retenue": langue_retenue,
            "mixte": mixte,
            "raisons_indetermination": raisons,
            "candidats_tries": [
                {"langue": c["langue"], "score": _fraction_dict(c["score"])}
                for c in candidats
            ],
            "masse_non_declaree": (
                _fraction_dict(masse_non_declaree)
                if masse_non_declaree is not None else None
            ),
            "ecart_premier_concurrent": _fraction_dict(ecart),
            "routage_propose": routage,
        })

    agregat = _agregat(resultats, politique_agregat)
    comptes_routage = {r: 0 for r in sorted(ROUTAGES_PROPOSES)}
    for resultat in resultats:
        comptes_routage[resultat["routage_propose"]] += 1
    if comptes_routage["revue_humaine"]:
        routage_global = "revue_humaine"
    elif comptes_routage["traduction"]:
        routage_global = "traduction"
    elif comptes_routage["transcription"]:
        routage_global = "transcription"
    else:
        routage_global = "conserver_sans_traduction"

    total_avertissements = len(avertissements)
    return {
        "schema": "yourcut.language_id_sim.v1",
        "statut": "proposition_seulement",
        "execution": "aucune",
        "confiance": "declare_non_verifie",
        "asset_id": asset_id,
        "modele": modele,
        "politique": {
            "type_scores": type_scores,
            "candidats_exhaustifs": exhaustifs,
            "seuil_confiance": _fraction_dict(seuil),
            "marge_minimale": _fraction_dict(marge),
            "politique_mixte": politique_mixte,
            "politique_agregat": politique_agregat,
            "langue_attendue": langue_attendue,
            "langue_cible": langue_cible,
        },
        "segments": resultats,
        "agregat": agregat,
        "routage_global_propose": routage_global,
        "comptes_routage": comptes_routage,
        "totaux": {
            "segments": len(resultats),
            "retenus": sum(1 for r in resultats if r["statut"] == "retenue"),
            "indetermines": sum(
                1 for r in resultats if r["statut"] == "indetermine"
            ),
            "mixtes": sum(1 for r in resultats if r["mixte"]),
        },
        "avertissements": avertissements[:MAX_AVERTISSEMENTS],
        "avertissements_total": total_avertissements,
        "avertissements_tronques": total_avertissements > MAX_AVERTISSEMENTS,
    }


def _categories(resultats: list, poids: Any) -> dict:
    """Proportions exactes par langue retenue + indéterminé (somme 1)."""
    totaux: dict = {}
    total = Fraction(0)
    for resultat in resultats:
        categorie = resultat["langue_retenue"] or "indetermine"
        valeur = Fraction(poids(resultat))
        totaux[categorie] = totaux.get(categorie, Fraction(0)) + valeur
        total += valeur
    ordre = sorted(c for c in totaux if c != "indetermine")
    if "indetermine" in totaux:
        ordre.append("indetermine")
    return {
        "total": int(total),
        "categories": {
            categorie: {
                "poids": int(totaux[categorie]),
                "proportion": _fraction_dict(totaux[categorie] / total),
            }
            for categorie in ordre
        },
    }


def _agregat(resultats: list, politique: str) -> Optional[dict]:
    if politique == "aucun":
        return None
    if politique == "proportions_par_segment":
        return {
            "politique": politique,
            "ensemble": _categories(resultats, lambda r: 1),
        }
    # Pondéré : par type de segment, jamais en mélangeant ms et
    # caractères dans un même dénominateur.
    par_type = {}
    for type_segment in ("audio", "texte"):
        sous = [r for r in resultats if r["type_segment"] == type_segment]
        if sous:
            par_type[type_segment] = _categories(
                sous, lambda r: r["fin"] - r["debut"]
            )
    return {"politique": politique, "par_type_segment": par_type}
