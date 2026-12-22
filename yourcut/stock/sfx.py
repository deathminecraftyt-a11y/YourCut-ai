"""Section Effets sonores (SFX) : sources auditées seulement.

Verdicts des audits SFX du 2026-12-22 intégrés au catalogue :

- **Connectable en direct, gratuit sans clé** : Openverse, restreint
  aux sons d'origine **Freesound** (``source=freesound``) en
  **CC0/domaine public par défaut** ; CC BY seulement sur accord
  explicite (``allow_ccby``), crédit alors généré dans la preuve.
  L'API Freesound directe n'est **pas** branchée (clé requise et
  conditions API orientées non-commercial) : Freesound n'intervient
  que comme provenance relue par asset dans l'index Openverse.
- **Sélection CC0 à embarquer, non connectable en direct** :
  SoundKit (dépôt ``soundza/soundkit``) — seuls les sons du dépôt
  couverts par son ``LICENSE-AUDIO`` CC0 peuvent être intégrés,
  fichier par fichier, avec preuve complète par fichier
  (:func:`validate_soundkit_proof`) ; aucun script tiers exécuté,
  aucun fichier embarqué sans cette preuve. L'API Soundza, elle,
  reste BYOK et n'est jamais bundlée.
- **Packs optionnels au catalogue, non embarqués, non
  connectables** : Wyzowl SFX Kit (320 sons CC0), Kenney UI Audio
  (CC0), plinkfx (sons CC0, code MIT) et Meta Oculus Audio Pack
  (CC BY 4.0, opt-in avec crédit). Candidats audités, à embarquer
  seulement sur décision explicite, preuve par fichier à l'appui.
- **Moteurs externes optionnels, jamais liés au cœur** : Mirli
  (ex-Soundbox), moteur externe seulement, allowlist de modèles à
  usage commercial, modèles NC bloqués ; OpenShot (GPL), moteur
  séparé seulement, jamais lié.
- **BYOK, pas le cœur, aucun achat** : Lots of Sounds (API payante
  BYOK) et API Soundza (clé BYOK, jamais bundlée).
- **Refusés, non connectables** : ``arnofaure/free-sfx`` (licence
  contradictoire anti-vente, zip mort), MaterialFoundry (bloc de
  licences par fichier non garanties), ``fiehrfly`` et ``muses``
  (non identifiés). Les topics GitHub servent à la découverte
  seulement, jamais comme source.
- **À auditer, non connectables** : Wikimedia audio, Mixkit,
  Videvo, bibliothèque YouTube, Uppbeat, LaSonothèque, ElevenLabs
  SFX, Voicy, API Freesound directe.
- **Pixabay : en pause** (décision Nlox 2026-12-15), non connectable.

Garde-fous, appliqués côté client même si l'API a déjà filtré, et
**relus à la source avant tout téléchargement** : NC, ND, SA,
« Restricted » et licence inconnue toujours refusés dans cette
section (aucun ``allow_sa`` ici) ; provenance autre que Freesound
refusée ; aucun achat, aucune clé, aucun script tiers.

Preuve par asset : l'import passe par le dépôt confiné existant
(hash SHA-256, preuve ``rights`` source/URL/auteur/licence/crédit/
date persistée au registre puis au bundle), comme ``import_stock``.
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Optional

from yourcut.stock import clients
from yourcut.stock.clients import StockError

__all__ = [
    "SfxSource", "SFX_SOURCES", "sfx_catalogue", "connectable_sfx_sources",
    "search_sfx", "import_sfx", "SFX_PRESETS",
    "SOUNDKIT_PROOF_FIELDS", "validate_soundkit_proof",
]

# Statuts d'audit de la section SFX (audits du 2026-12-22). Invariant :
# seul AUDITEE_CONNECTABLE est connectable en direct ; tous les autres
# statuts se terminent par « non_connectable » (vérifié par les tests
# backend, PWA et Node).
AUDITEE_CONNECTABLE = "auditee_connectable"
SELECTION_CC0 = "selection_cc0_a_embarquer_non_connectable"
PACK_OPTIONNEL = "pack_optionnel_non_connectable"
MOTEUR_EXTERNE = "moteur_externe_optionnel_non_connectable"
MOTEUR_SEPARE_GPL = "moteur_separe_gpl_non_connectable"
BYOK = "byok_non_connectable"
REFUSE = "refuse_non_connectable"
DECOUVERTE = "decouverte_seulement_non_connectable"
A_AUDITER = "a_auditer_non_connectable"
PAUSE = "pause_non_connectable"

# Recherches types (termes EN : l'index Freesound est surtout EN).
SFX_PRESETS = ("whoosh", "pop", "impact", "riser", "notification",
               "click", "boom", "swoosh")


@dataclass(frozen=True)
class SfxSource:
    id: str
    nom: str
    audit: str              # auditee_connectable | a_auditer… | pause…
    connectable: bool
    licence_fr: str
    attribution_fr: str
    limites_fr: str
    plateformes_fr: str
    note_fr: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id, "nom": self.nom, "audit": self.audit,
            "connectable": self.connectable,
            "licence_fr": self.licence_fr,
            "attribution_fr": self.attribution_fr,
            "limites_fr": self.limites_fr,
            "plateformes_fr": self.plateformes_fr,
            "note_fr": self.note_fr,
        }


_AUDIT_NOTE = ("Audit licence SFX non terminé : source listée pour "
               "transparence, non connectable dans cette section "
               "(ni recherche ni import) tant que l'audit n'est pas "
               "consigné.")

SFX_SOURCES: tuple = (
    SfxSource(
        "openverse-freesound-cc0", "Freesound CC0 via Openverse",
        AUDITEE_CONNECTABLE, True,
        "CC0/domaine public par défaut ; CC BY seulement sur accord "
        "explicite avec crédit généré. NC/ND/SA/Restricted/inconnue "
        "refusés, licence relue par asset avant téléchargement.",
        "Aucune en CC0 ; obligatoire en CC BY (crédit dans la preuve)",
        "Gratuit sans clé (quotas anonymes Openverse, 429 possibles) ; "
        "aperçu HQ Freesound, pas l'original WAV.",
        "Toutes (selon la licence de l'asset)",
        "Seule source SFX auditée et connectable en direct à ce "
        "stade. Provenance Freesound vérifiée par asset "
        "(source=freesound)."),
    # --- Audit 2026-12-22 : sélection CC0 SoundKit (dépôt seul). ---
    SfxSource(
        "soundkit-cc0", "SoundKit CC0 (dépôt soundza/soundkit)",
        SELECTION_CC0, False,
        "CC0 1.0 pour les seuls sons du dépôt couverts par "
        "LICENSE-AUDIO ; le code du dépôt (MIT) et les sons "
        "téléchargés via l'API Soundza (licence Soundza, pas CC0) "
        "sont hors sélection.",
        "Aucune (CC0) ; provenance conservée dans la preuve",
        "Intégration sélective fichier par fichier, preuve "
        "complète par fichier exigée avant embarquement (source, "
        "commit épinglé, licence, auteur, date, hash SHA-256) ; "
        "aucun script tiers exécuté. Aucun fichier SoundKit "
        "embarqué dans ce lot : le contenu récupéré n'a pas passé "
        "le contrôle de sécurité d'exécution, donc rien n'en a "
        "été copié dans YourCut.",
        "Toutes (CC0, commercial inclus)",
        "Verdict audit 2026-12-22 : intégrer sélectivement le "
        "dépôt CC0 avec preuve par fichier ; pas de connexion "
        "directe, pas de bundle de l'API."),
    # --- Audit 2026-12-22 : packs optionnels, catalogue seul. ---
    SfxSource(
        "wyzowl-sfx-kit", "Wyzowl SFX Kit (320 sons CC0)",
        PACK_OPTIONNEL, False,
        "CC0 1.0 (320 effets WAV 48 kHz/24 bits, 67 Mo) : usage "
        "commercial sans crédit.",
        "Aucune (CC0)",
        "Pack optionnel au catalogue seulement : non embarqué "
        "(poids), non connectable ; embarquement éventuel sur "
        "décision explicite, preuve par fichier.",
        "Toutes (CC0)",
        "Verdict audit 2026-12-22 : candidat CC0 retenu en pack "
        "optionnel."),
    SfxSource(
        "kenney-ui-audio", "Kenney UI Audio (CC0)",
        PACK_OPTIONNEL, False,
        "CC0 1.0 (sons d'interface Kenney) : usage commercial "
        "sans crédit obligatoire.",
        "Aucune obligatoire (crédit Kenney apprécié)",
        "Pack optionnel au catalogue seulement : non embarqué, "
        "non connectable ; licence relue dans le pack avant tout "
        "embarquement, preuve par fichier.",
        "Toutes (CC0)",
        "Verdict audit 2026-12-22 : candidat CC0 retenu en pack "
        "optionnel."),
    SfxSource(
        "plinkfx", "plinkfx (sons CC0, code MIT)",
        PACK_OPTIONNEL, False,
        "Sons CC0 1.0 ; code du lecteur/CLI sous MIT (à ne pas "
        "confondre avec la licence des sons).",
        "Aucune pour les sons (CC0)",
        "Candidat au catalogue seulement : non embarqué, aucun "
        "code tiers intégré ni exécuté ; export WAV éventuel sur "
        "décision explicite, preuve par fichier.",
        "Toutes (sons CC0)",
        "Verdict audit 2026-12-22 : candidat CC0, pack optionnel."),
    SfxSource(
        "meta-oculus-audio-pack", "Meta Oculus Audio Pack (CC BY)",
        PACK_OPTIONNEL, False,
        "CC BY 4.0 : usage commercial autorisé avec crédit "
        "obligatoire exact.",
        "Obligatoire (opt-in explicite, crédit généré)",
        "Pack optionnel opt-in au catalogue seulement : non "
        "embarqué, non connectable ; jamais activé sans accord "
        "explicite ni sans le crédit dans la preuve.",
        "Toutes si crédit publié",
        "Verdict audit 2026-12-22 : candidat CC BY en opt-in "
        "seulement."),
    # --- Audit 2026-12-22 : moteurs externes / séparés. ---
    SfxSource(
        "mirli-soundbox", "Mirli (ex-Soundbox, moteur externe)",
        MOTEUR_EXTERNE, False,
        "Licence par modèle : seuls les modèles à usage "
        "commercial de l'allowlist sont admis ; modèles NC ou à "
        "licence non établie bloqués.",
        "Selon le modèle (allowlist seulement)",
        "Moteur externe optionnel seulement : jamais intégré au "
        "cœur, jamais bundlé ; génération locale par l'utilisateur "
        "avec preuve du modèle et de sa licence par son produit.",
        "Selon le modèle (NC bloqués)",
        "Verdict audit 2026-12-22 : moteur externe optionnel, "
        "allowlist commerciale, NC bloqués."),
    SfxSource(
        "openshot", "OpenShot (GPL, moteur séparé)",
        MOTEUR_SEPARE_GPL, False,
        "GPL : moteur séparé uniquement, jamais lié au code "
        "YourCut.",
        "Selon la GPL (moteur séparé)",
        "Aucune intégration ni liaison ; usage éventuel comme "
        "processus externe séparé seulement.",
        "Moteur séparé seulement",
        "Verdict audit 2026-12-22 : GPL = moteur séparé, jamais "
        "lié."),
    # --- Audit 2026-12-22 : BYOK, pas le cœur, aucun achat. ---
    SfxSource(
        "lotsofsounds", "Lots of Sounds (API BYOK payante)",
        BYOK, False,
        "Bibliothèque annoncée CC0, mais accès API complet "
        "payant : BYOK seulement, jamais le cœur gratuit.",
        "Aucune annoncée (CC0), preuve par asset si BYOK",
        "API payante (clé de l'utilisateur) : aucun achat par "
        "YourCut, non connectable dans cette section.",
        "Selon la licence de l'asset",
        "Verdict audit 2026-12-22 : BYOK payant, pas le cœur."),
    SfxSource(
        "soundza-api", "Soundza (API BYOK)",
        BYOK, False,
        "Licence Soundza pour les sons de l'API (pas CC0, à "
        "distinguer du dépôt SoundKit CC0).",
        "Selon la licence Soundza",
        "Clé BYOK de l'utilisateur seulement ; API jamais "
        "bundlée, aucun achat, non connectable ici.",
        "Selon la licence Soundza",
        "Verdict audit 2026-12-22 : API BYOK, ne pas bundler ; "
        "seul le dépôt SoundKit CC0 est en sélection."),
    # --- Audit 2026-12-22 : refusés. ---
    SfxSource(
        "arnofaure-free-sfx", "arnofaure/free-sfx (refusé)",
        REFUSE, False,
        "Licence contradictoire (anti-vente) : refusée, archive "
        "zip morte constatée à l'audit.",
        "Sans objet (refusé)",
        "Aucun téléchargement, aucun import, aucun lien.",
        "Aucune (refusé)",
        "Verdict audit 2026-12-22 : refuser — licence "
        "contradictoire anti-vente, zip mort."),
    SfxSource(
        "materialfoundry", "MaterialFoundry (refusé)",
        REFUSE, False,
        "Bloc de licences par fichier non garanties : refusé en "
        "bloc, aucune garantie par fichier.",
        "Sans objet (refusé)",
        "Aucun téléchargement, aucun import, aucun lien.",
        "Aucune (refusé)",
        "Verdict audit 2026-12-22 : refuser — licences par "
        "fichier non garanties."),
    SfxSource(
        "fiehrfly", "fiehrfly (non identifié, refusé)",
        REFUSE, False,
        "Source non identifiée à l'audit : licence inconnue, "
        "refusée.",
        "Sans objet (refusé)",
        "Aucun téléchargement, aucun import, aucun lien.",
        "Aucune (refusé)",
        "Verdict audit 2026-12-22 : non identifié, refuser."),
    SfxSource(
        "muses", "muses (non identifié, refusé)",
        REFUSE, False,
        "Source non identifiée à l'audit : licence inconnue, "
        "refusée.",
        "Sans objet (refusé)",
        "Aucun téléchargement, aucun import, aucun lien.",
        "Aucune (refusé)",
        "Verdict audit 2026-12-22 : non identifié, refuser."),
    SfxSource(
        "github-topics-sfx", "Topics GitHub SFX (découverte)",
        DECOUVERTE, False,
        "Aucune licence propre : un topic n'est pas une source "
        "et ne garantit rien.",
        "Sans objet (découverte seulement)",
        "Découverte seulement : chaque dépôt trouvé doit passer "
        "son propre audit avant tout usage.",
        "Aucune (découverte seulement)",
        "Verdict audit 2026-12-22 : topics = découverte "
        "seulement, jamais connectables."),
    SfxSource(
        "freesound-api", "Freesound (API directe)", A_AUDITER, False,
        "Licence par son (CC0/CC BY/CC BY-NC) ; conditions API "
        "orientées non-commercial.",
        "Selon le son", "Clé API requise, originaux via OAuth2.",
        "Toutes si licence OK", _AUDIT_NOTE),
    SfxSource(
        "wikimedia-commons-audio", "Wikimedia Commons (audio)",
        A_AUDITER, False,
        "Licence par fichier (domaine public/CC0/CC BY/SA/NC/ND).",
        "Selon le fichier", "Gratuit sans clé.",
        "Toutes (selon le fichier)",
        "Déjà branché en Ressources générales ; audit SFX dédié "
        "restant, donc non connectable dans cette section. "
        + _AUDIT_NOTE),
    SfxSource(
        "mixkit-sfx", "Mixkit (SFX)", A_AUDITER, False,
        "Free License seulement, assets Restricted écartés.",
        "Selon l'asset", "Gratuit manuel.", "Toutes (Free License)",
        _AUDIT_NOTE),
    SfxSource(
        "videvo-sfx", "Videvo (SFX)", A_AUDITER, False,
        "Par fichier : gratuit uniquement, premium/filigrane écartés.",
        "Selon le fichier", "Gratuit partiel.", "Toutes (selon fichier)",
        _AUDIT_NOTE),
    SfxSource(
        "youtube-audio-library-sfx", "Bibliothèque audio YouTube (SFX)",
        A_AUDITER, False,
        "Licence YouTube, certains titres avec attribution.",
        "Selon le titre", "Gratuit, compte YouTube Studio requis.",
        "YouTube uniquement", _AUDIT_NOTE),
    SfxSource(
        "uppbeat-sfx", "Uppbeat (SFX)", A_AUDITER, False,
        "Crédit exact obligatoire, pas de safelist en gratuit.",
        "Obligatoire, texte exact",
        "Très limité en gratuit ; payant = aucun achat sans accord.",
        "Selon la licence du titre", _AUDIT_NOTE),
    SfxSource(
        "lasonotheque", "LaSonothèque", A_AUDITER, False,
        "Licence par son à vérifier avant usage monétisé.",
        "Selon le son", "Gratuit.", "Toutes si licence OK",
        _AUDIT_NOTE),
    SfxSource(
        "elevenlabs-sfx", "ElevenLabs Sound Effects", A_AUDITER, False,
        "Droits commerciaux selon plan/compte : à vérifier sur le "
        "compte réel, ne pas présumer gratuit = commercial.",
        "Selon le plan", "Selon le plan ; aucun achat sans accord.",
        "Selon le plan", _AUDIT_NOTE),
    SfxSource(
        "voicy", "Voicy", A_AUDITER, False,
        "Gratuit non protégé (memes/extraits risqués) ; protection "
        "= Premium payante, aucun achat sans accord.",
        "Selon le son", "Gratuit risqué / Premium payant.",
        "Non garanti en gratuit", _AUDIT_NOTE),
    SfxSource(
        "pixabay-sfx", "Pixabay (SFX)", PAUSE, False,
        "Licence Pixabay (commercial sans crédit).",
        "Non obligatoire", "Gratuit avec clé.",
        "Toutes",
        "EN PAUSE : décision Nlox du 2026-12-15. Non connectable, "
        "aucune clé redéposée sans réouverture explicite."),
)


# Preuve par fichier exigée avant d'embarquer un son SoundKit CC0 :
# aucun fichier du dépôt n'entre dans YourCut sans ces champs, et la
# licence doit être exactement CC0-1.0 (l'API Soundza, non CC0, est
# exclue par construction).
SOUNDKIT_PROOF_FIELDS = (
    "fichier", "source", "source_url", "commit", "licence",
    "licence_url", "auteur", "date_recuperation", "sha256",
)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")


def validate_soundkit_proof(record) -> list:
    """Valide la preuve d'un fichier SoundKit à embarquer.

    Retourne la liste des problèmes (vide = preuve complète).
    Fail-closed : champ manquant, licence autre que CC0-1.0,
    hash/commit mal formés ou source autre que le dépôt SoundKit
    refusent l'embarquement. Aucun script tiers n'est exécuté :
    c'est un contrôle déclaratif sur la preuve consignée.
    """
    problems = []
    if not isinstance(record, dict):
        return ["preuve illisible (objet attendu)"]
    for field in SOUNDKIT_PROOF_FIELDS:
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"champ manquant : {field}")
    if problems:
        return problems
    if record["licence"].strip() != "CC0-1.0":
        problems.append(
            "licence autre que CC0-1.0 refusée (API Soundza non "
            "CC0 exclue)")
    if "soundza/soundkit" not in record["source"]:
        problems.append("source autre que le dépôt soundza/soundkit")
    if not record["source_url"].startswith("https://"):
        problems.append("source_url https exigée")
    if not _SHA256_RE.match(record["sha256"].strip().lower()):
        problems.append("sha256 mal formé (64 hexadécimaux)")
    if not _COMMIT_RE.match(record["commit"].strip().lower()):
        problems.append("commit épinglé mal formé")
    return problems


def sfx_catalogue() -> dict:
    return {
        "schema": "yourcut.sfx-catalogue/1",
        "note_fr": (
            "Section Effets sonores : seules les sources auditées "
            "sont connectables en direct — Freesound CC0 via "
            "Openverse (sans clé). Audits du 2026-12-22 : SoundKit "
            "CC0 en sélection à embarquer fichier par fichier avec "
            "preuve (aucun fichier embarqué dans ce lot) ; Wyzowl "
            "SFX Kit, Kenney UI, plinkfx et Meta Oculus (CC BY "
            "opt-in) en packs optionnels au catalogue ; Mirli en "
            "moteur externe optionnel (allowlist commerciale, NC "
            "bloqués), OpenShot GPL en moteur séparé jamais lié ; "
            "Lots of Sounds et API Soundza en BYOK (pas le cœur, "
            "aucun achat, API jamais bundlée) ; arnofaure/free-sfx, "
            "MaterialFoundry, fiehrfly et muses refusés ; topics "
            "GitHub en découverte seulement ; Pixabay en pause. "
            "Aucune plateforme ne garantit zéro réclamation : la "
            "preuve de licence par asset (source, URL, auteur, "
            "licence, crédit, date, hash SHA-256) est la "
            "protection réelle."),
        "presets": list(SFX_PRESETS),
        "sources": [s.to_dict() for s in SFX_SOURCES],
        "integration_soundkit": {
            "statut": "selection_cc0_a_embarquer",
            "fichiers_embarques": 0,
            "regle_fr": (
                "Seuls les sons du dépôt soundza/soundkit couverts "
                "par LICENSE-AUDIO (CC0 1.0) peuvent être "
                "embarqués, un par un, avec la preuve complète "
                "ci-dessous ; aucun script tiers exécuté, API "
                "Soundza (non CC0, BYOK) jamais bundlée. Aucun "
                "fichier embarqué dans ce lot : le contenu "
                "récupéré n'a pas passé le contrôle de sécurité "
                "d'exécution, rien n'en a été copié."),
            "champs_preuve_requis": list(SOUNDKIT_PROOF_FIELDS),
            "licence_exigee": "CC0-1.0",
        },
    }


def connectable_sfx_sources() -> list:
    return [s for s in SFX_SOURCES if s.connectable]


def _is_freesound(candidate: dict) -> bool:
    return (candidate.get("provenance") or "").strip().lower() \
        == "freesound"


def search_sfx(query: str, *, n: int = 12, allow_ccby: bool = False,
               max_duration_ms: Optional[int] = None,
               opener=None, timeout: float = 30.0) -> dict:
    """Recherche SFX Openverse restreinte Freesound CC0 (+CC BY opt-in).

    Le filtre API (``source=freesound``, ``license=cc0``) ne suffit
    pas : chaque résultat est reclassé côté client ; NC/ND/SA/
    Restricted/inconnue et provenance non-Freesound sont écartés
    avec motif, jamais importables en silence.
    """
    if not str(query or "").strip():
        raise StockError("invalid_argument",
                         "Recherche SFX vide : tapez un mot-clé.")
    licences = ["cc0", "pdm"] + (["by"] if allow_ccby else [])
    params = {
        "q": query, "license": ",".join(licences),
        "source": "freesound", "filter_dead": "true",
        "page_size": max(1, min(n, 50)),
    }
    url = ("https://api.openverse.org/v1/audios/?"
           + urllib.parse.urlencode(params))
    data = clients._get_json(opener or clients._default_opener,
                             url, timeout)
    candidates = [clients._openverse_candidate(
        item, "audio", allow_ccby=allow_ccby, allow_sa=False)
        for item in data.get("results") or []
        if isinstance(item, dict)]
    results, filtered = [], []
    for cand in candidates:
        reason = None
        if not _is_freesound(cand):
            reason = ("Provenance autre que Freesound "
                      f"({cand.get('provenance')!r}) : écarté de la "
                      "section SFX auditée.")
        elif not cand["licence"]["allowed"]:
            reason = cand["licence"]["reason_fr"]
        elif not cand["download_url"]:
            reason = "URL de téléchargement absente : écarté."
        elif max_duration_ms is not None \
                and isinstance(cand.get("duration_ms"), (int, float)) \
                and cand["duration_ms"] > max_duration_ms:
            reason = "Durée supérieure au plafond demandé : écarté."
        if reason:
            filtered.append({
                "title": cand["title"],
                "licence_raw": cand["licence"]["raw"],
                "provenance": cand.get("provenance"),
                "reason_fr": reason,
            })
        else:
            results.append({**cand, "kind": "sfx"})
    return {
        "schema": "yourcut.sfx-search/1",
        "source": "openverse-freesound-cc0",
        "query": query, "allow_ccby": allow_ccby,
        "total_reported": data.get("result_count"),
        "results": results, "filtered": filtered,
    }


def import_sfx(root, project_id: str, *, source_id: str,
               allow_ccby: bool = False, opener=None,
               download_opener=None, timeout: float = 30.0) -> dict:
    """Importe un SFX Freesound CC0 (ou CC BY opt-in) avec preuve.

    Relecture à la source avant téléchargement : provenance
    Freesound et licence claire exigées à nouveau (un asset passé
    NC/SA ou re-provenancé entre recherche et import est refusé
    avant tout téléchargement). Hash SHA-256 + preuve ``rights``
    via le dépôt confiné existant.
    """
    from yourcut.stock.service import import_stock
    result = import_stock(
        root, project_id, source="openverse", source_id=source_id,
        kind="audio", allow_ccby=allow_ccby, allow_sa=False,
        opener=opener, download_opener=download_opener,
        timeout=timeout, require_openverse_source="freesound")
    return {**result, "kind": "sfx",
            "sfx_source": "openverse-freesound-cc0"}
