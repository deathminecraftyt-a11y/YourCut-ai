"""Schéma des ajouts communautaires YourCut — données, jamais du code.

Un ajout communautaire est un document déclaratif validé :
effet visuel, effet audio, transition, modèle, preset ou
fonctionnalité (composition d'outils typés ``yourcut.*`` existants).
Aucun code arbitraire n'est accepté ni exécuté : clés de code,
URLs, HTML, chemins et secrets sont refusés à la validation,
avant toute publication. Publication directe publique (décision
Nlox 2026-12-21) ; un admin peut supprimer après coup, côté
serveur uniquement (rôle confirmé par le serveur, jamais local).

Implémentation canonique dans ``yourcut.communaute`` (ex-
``yourcut/community/schema.py``, doublon tranché le 2026-12-21) ;
l'identifiant de schéma ``yourcut.community/1`` est conservé tel
quel : il est déjà porté par les données, la CLI et le web.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

SCHEMA = "yourcut.community/1"
TYPES = ("effet_visuel", "effet_audio", "transition", "modele",
         "preset", "fonctionnalite")
LICENCES = ("CC0-1.0", "CC-BY-4.0", "MIT", "Apache-2.0",
            "yourcut-community")
MENTION = "Basé sur YourCut AI by Quantum, créé par Nlox"
MAX_TAILLE = 64 * 1024
MAX_PARAMS = 64
MAX_ETAPES = 20

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
_COULEUR = re.compile(r"^#[0-9a-fA-F]{6}$")
_OUTIL = re.compile(r"^yourcut\.[a-z][a-z0-9_]*$")
_CLES_INTERDITES = frozenset({
    "code", "script", "shell", "command", "commande", "exec",
    "eval", "url", "href", "html", "wasm", "binary", "binaire",
    "path", "chemin", "file", "fichier", "token", "secret",
    "password", "mot_de_passe", "api_key", "private_key",
})
_SECRETS = [re.compile(p) for p in (
    r"ghp_[A-Za-z0-9]{20,}", r"github_pat_[A-Za-z0-9_]{20,}",
    r"sk-[A-Za-z0-9]{20,}", r"AKIA[0-9A-Z]{16}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"(?i)bearer\s+[A-Za-z0-9._-]{20,}",
    r"xox[baprs]-[A-Za-z0-9-]{10,}",
    r"(?i)(api[_-]?key|password|secret)\s*[:=]\s*\S+",
)]
_DANGEREUX = ("<script", "javascript:", "data:text/html", "$(", "`")


class AjoutInvalide(ValueError):
    """Refus de validation (message sûr, sans la valeur fautive)."""


def _scan(valeur, chemin="ajout"):
    if isinstance(valeur, dict):
        for cle, sous in valeur.items():
            if not isinstance(cle, str) or cle.lower() in _CLES_INTERDITES:
                raise AjoutInvalide(f"{chemin}: clé interdite {cle!r}")
            _scan(sous, f"{chemin}.{cle}")
    elif isinstance(valeur, list):
        if len(valeur) > 128:
            raise AjoutInvalide(f"{chemin}: liste trop longue")
        for i, sous in enumerate(valeur):
            _scan(sous, f"{chemin}[{i}]")
    elif isinstance(valeur, str):
        if len(valeur) > 2000:
            raise AjoutInvalide(f"{chemin}: texte trop long")
        bas = valeur.lower()
        if any(m in bas for m in _DANGEREUX):
            raise AjoutInvalide(f"{chemin}: contenu actif interdit")
        if any(p.search(valeur) for p in _SECRETS):
            raise AjoutInvalide(f"{chemin}: secret détecté, refusé")
    elif isinstance(valeur, float) and not math.isfinite(valeur):
        # NaN/±Inf : comparaisons toujours fausses (bornes contournées)
        # et JSON invalide en sortie (hash/magasin illisibles ailleurs).
        raise AjoutInvalide(f"{chemin}: nombre non fini refusé")
    elif not isinstance(valeur, (int, float, bool)) or valeur is None:
        raise AjoutInvalide(f"{chemin}: type non déclaratif refusé")


def _texte(item, cle, mini, maxi):
    v = item.get(cle)
    if not isinstance(v, str) or not (mini <= len(v.strip()) <= maxi):
        raise AjoutInvalide(f"{cle}: texte de {mini} à {maxi} caractères")
    return v.strip()


def _parametres(payload):
    params = payload.get("parametres", {})
    if not isinstance(params, dict) or len(params) > MAX_PARAMS:
        raise AjoutInvalide("parametres: objet de 64 paramètres max")
    for nom, spec in params.items():
        if not re.match(r"^[a-z][a-z0-9_]{0,40}$", nom) \
                or not isinstance(spec, dict):
            raise AjoutInvalide(f"parametres.{nom}: spécification invalide")
        genre = spec.get("genre")
        valeur = spec.get("valeur")
        if genre == "nombre":
            if not isinstance(valeur, (int, float)) \
                    or isinstance(valeur, bool):
                raise AjoutInvalide(f"parametres.{nom}: nombre requis")
            for borne in ("min", "max"):
                if borne in spec and (not isinstance(
                        spec[borne], (int, float))
                        or isinstance(spec[borne], bool)):
                    raise AjoutInvalide(f"parametres.{nom}.{borne} invalide")
            if "min" in spec and valeur < spec["min"] or \
                    "max" in spec and valeur > spec["max"]:
                raise AjoutInvalide(f"parametres.{nom}: hors bornes")
        elif genre == "booleen":
            if not isinstance(valeur, bool):
                raise AjoutInvalide(f"parametres.{nom}: booléen requis")
        elif genre == "choix":
            choix = spec.get("choix")
            if not isinstance(choix, list) or not choix \
                    or valeur not in choix:
                raise AjoutInvalide(f"parametres.{nom}: choix invalide")
        elif genre == "couleur":
            if not isinstance(valeur, str) or not _COULEUR.match(valeur):
                raise AjoutInvalide(f"parametres.{nom}: couleur #rrggbb")
        elif genre == "texte":
            if not isinstance(valeur, str) or len(valeur) > 200:
                raise AjoutInvalide(f"parametres.{nom}: texte ≤200")
        else:
            raise AjoutInvalide(f"parametres.{nom}: genre inconnu {genre!r}")
    return params


def valider(item) -> dict:
    """Valide et normalise un ajout ; lève AjoutInvalide sinon."""
    if not isinstance(item, dict):
        raise AjoutInvalide("ajout: objet JSON requis")
    brut = json.dumps(item, ensure_ascii=False)
    if len(brut.encode()) > MAX_TAILLE:
        raise AjoutInvalide("ajout: 64 Kio maximum")
    _scan(item)
    if item.get("schema") != SCHEMA:
        raise AjoutInvalide(f"schema: {SCHEMA} requis")
    if not isinstance(item.get("id"), str) or not _SLUG.match(item["id"]):
        raise AjoutInvalide("id: slug [a-z0-9-] de 3 à 64 caractères")
    if item.get("type") not in TYPES:
        raise AjoutInvalide(f"type: un de {', '.join(TYPES)}")
    if not isinstance(item.get("version"), str) \
            or not _SEMVER.match(item["version"]):
        raise AjoutInvalide("version: semver x.y.z requis")
    if item.get("licence") not in LICENCES:
        raise AjoutInvalide(f"licence: une de {', '.join(LICENCES)}")
    auteur = item.get("auteur")
    if not isinstance(auteur, dict):
        raise AjoutInvalide("auteur: objet requis")
    _texte(auteur, "nom_affiche", 1, 60)
    if not isinstance(auteur.get("compte_id"), str) \
            or not re.match(r"^[A-Za-z0-9._-]{3,80}$",
                            auteur["compte_id"]):
        raise AjoutInvalide("auteur.compte_id: identifiant Quantum requis")
    payload = item.get("payload")
    if not isinstance(payload, dict):
        raise AjoutInvalide("payload: objet déclaratif requis")
    _parametres(payload)
    if item["type"] == "fonctionnalite":
        etapes = payload.get("etapes")
        if not isinstance(etapes, list) or not (1 <= len(etapes) <= MAX_ETAPES):
            raise AjoutInvalide("payload.etapes: 1 à 20 étapes typées")
        from yourcut.mcp.guard import is_raw_dispatch_name
        for etape in etapes:
            outil = etape.get("outil") if isinstance(etape, dict) else None
            if not isinstance(outil, str) or not _OUTIL.match(outil) \
                    or is_raw_dispatch_name(outil):
                raise AjoutInvalide(
                    "payload.etapes: outils typés yourcut.* seulement, "
                    "jamais de dispatch brut (approbation humaine "
                    "inchangée à l'exécution)")
    elif "etapes" in payload:
        raise AjoutInvalide("payload.etapes: réservé aux fonctionnalités")
    # statut/publie_le sont posés par le magasin, hors contenu approuvé.
    propre = {k: v for k, v in item.items()
              if k not in ("statut", "publie_le")}
    propre["titre"] = _texte(item, "titre", 3, 80)
    propre["description"] = _texte(item, "description", 0, 500)
    propre["mention"] = MENTION
    return propre


def empreinte(item) -> str:
    """Hash du contenu exact (plan_preview → approbation par hash)."""
    canonique = json.dumps(valider(item), ensure_ascii=False,
                           sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonique.encode()).hexdigest()


def apercu(item) -> dict:
    """plan_preview : contenu exact validé + hash à approuver."""
    propre = valider(item)
    return {"plan_hash": empreinte(propre), "ajout": propre,
            "effet": "publication publique directe après approbation "
                     "du hash exact ; suppression admin possible après"}
