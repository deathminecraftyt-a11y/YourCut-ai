"""Simulateur de clôture managers v2 — logique pure, dry-run intégral.

Voir ``docs/catalogue/cloture-managers-v2.md``. Ce module compose les
trois prototypes purs existants (``renommage_rapports``,
``queue_alignement``, ``validateur_matrice``) selon les portes G1–G6 des
plans de clôture corrigés (``plan-cloture-managers.md``,
``plan-corrections-cloture-managers.md``,
``plan-corrections-qa-cloture.md``), **en mémoire uniquement** :

- manifeste de hash construit puis validé contre des ancres extérieures
  (P1-R1 : schéma exact, 20 numéros mesurés, hash constants
  queue/slices/matrice, hash connus des 20 sources) ;
- 20 renommages simulés, jamais exécutés ;
- queue 150/0/0 régénérée en mémoire, hash des octets simulés asserté,
  re-hash complet des 150 rapports avant la « écriture » simulée
  (P1-R2 : le hash de queue seul ne voit pas un contenu muté) ;
- vérification post-clôture simulée (relecture des octets simulés,
  validateur ``ok=True``, idempotence, non-régression des entrées) ;
- rollback **diagnostique et non destructeur** : classification de
  l'état observé et plan d'actions ordonné, rien n'est exécuté ;
  le rollback complet est en plus prouvé en mémoire (retour exact aux
  hash d'origine, queue périmée restaurée depuis l'archive simulée).

Aucune E/S : l'appelant fournit inventaire, slices, queue actuelle et
matrice en mémoire. Tout écart par rapport aux ancres attendues est un
refus fail-closed : la simulation s'arrête à la porte fautive, les
portes suivantes sont marquées ``non_simulee`` et aucune queue simulée
partielle n'est produite.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Mapping, Optional, Tuple

from yourcut.catalogue.queue_alignement import regenerer_queue
from yourcut.catalogue.renommage_rapports import (
    planifier_renommage,
    simuler_renommage,
    verifier_apres,
)
from yourcut.catalogue.validateur_matrice import valider_catalogue

__all__ = [
    "ATTENTES_REELLES",
    "AttentesCloture",
    "ClotureRefuseeError",
    "DiagnosticRollback",
    "ErreurCloture",
    "ResultatCloture",
    "ResultatRollbackSimule",
    "diagnostiquer_rollback",
    "serialiser_manifeste",
    "sha256_manifeste",
    "simuler_cloture",
    "simuler_rollback_complet",
    "valider_manifeste",
]

# Les 20 numéros non paddés mesurés le 2026-12-21 (plans de clôture).
NON_PADDES_REELS = (
    18, 22, 43, 44, 45, 51, 55, 63, 86, 87,
    88, 89, 90, 91, 92, 93, 95, 97, 98, 99,
)

# SHA-256 mesurés des 20 sources non paddées (renommage-rapports.md,
# revérifiés le 2026-12-21). Ancre extérieure : une mutation de l'un de
# ces contenus avant G1 est refusée, pas absorbée dans le manifeste.
HASHES_SOURCES_CONNUS = (
    ("agent-18.json", "fdb0b360d3d582aa48ea9d0ebfbf4728bf836df3130a17474350de6f376ccb83"),
    ("agent-22.json", "a46191c39e9a94266c9a9268461be32cf2712281b0c51e8010fab871f3626cd7"),
    ("agent-43.json", "8c14a1ae3b2b0ff6949aa1a9a7eb8bad0841f3f6b4d49262cb74a53c765aab86"),
    ("agent-44.json", "aa98d11dc26be5d4cf974cecdcf8c293b721d2827513554fbc781976cdf97b45"),
    ("agent-45.json", "372356a2eef45b590482a2113ae5a949bc7febd71d8fca0615e4a6f70a9037d7"),
    ("agent-51.json", "1a8facb4a567f45f93b4fe4a047b0ccf14d811be5743dbe192affe518b6e11d0"),
    ("agent-55.json", "e7081e3718a09734d2f9ece389bccfe3da2e6bbde995acf7bb6378f43dba43a6"),
    ("agent-63.json", "ece0036bd1b60e1ecb1eaba09179cb55ca55626d9c80d51ccc6fb5cea38721b4"),
    ("agent-86.json", "dfa0e5c63ac5e7223fb342c97770c6ddea93b0d424b6d7bf2e29b5090d25f72d"),
    ("agent-87.json", "f6bca853cba6d0b4e68d2c907708c948e342cef7c7ae089256e05bd8cd09215b"),
    ("agent-88.json", "631fc9e24e02631eb244f8010ee90b92fcca7256c4bf6be033dd90ed1de46301"),
    ("agent-89.json", "d040c7f2b254b6acadbe6c73929802456f8414163a941afc09d999b810d216ff"),
    ("agent-90.json", "f6d469023d4a309d6eb75c521a69800f3d6cd08b15b64452d1cf155ab76b757a"),
    ("agent-91.json", "9eb382814a88e542a2488c317c4a8bc4b598db40a70450f00bd323899f8db38d"),
    ("agent-92.json", "b14a796722adca5640d31a634ca92ac7db7ba3f17b152541dbaa1dfe56b2875b"),
    ("agent-93.json", "f9552ad4f59e6e5b528aec89e5710361c349bc9f6f05b64138481f54bb23a3f7"),
    ("agent-95.json", "2d4732d17258684f6410578ad7d775f965b434af920a6d5c80ab18de468fc45a"),
    ("agent-97.json", "af5d0ca1df9f598d7e740655879f3693068a0779393172a53fe30450090fa1bd"),
    ("agent-98.json", "a6b74ee341eec1926bca25bdeca5b2045293411c45c5b3afa8ba1781e393242f"),
    ("agent-99.json", "b8b9978aebbc0b1d3c412464a70964d0904dea1256f57bbedb20abbb8be0084d"),
)

_SHA_RE = re.compile(r"[0-9a-f]{64}")
_HORODATAGE_RE = re.compile(r"(\d{4})(\d{2})(\d{2})-(\d{6})-(CET|CEST)")
_CLES_MANIFESTE = {
    "hashes_avant", "hashes_apres_attendus", "renommages",
    "queue_avant_sha256", "slices_sha256", "matrice_sha256",
}
_ETAPES = ("G1", "G2", "G3", "G4", "G5", "G6")


@dataclass(frozen=True)
class AttentesCloture:
    """Ancres extérieures de l'état attendu. Défauts = état réel mesuré.

    Un état différent (queue/slices/matrice mutés, autres numéros non
    paddés, contenu d'une des 20 sources muté) est refusé. Les hash des
    130 rapports déjà canoniques ne sont pas ancrés ici : ils le
    deviennent par le manifeste G1 et son SHA consigné au journal
    (plan-corrections-qa-cloture §2) ; le simulateur les fige dans le
    manifeste et les re-vérifie à chaque porte simulée.
    """

    non_paddes: Tuple[int, ...] = NON_PADDES_REELS
    queue_perimee_sha256: str = (
        "142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7"
    )
    slices_sha256: str = (
        "c3d3b1dc99fda2f88e87f41e5e25a69404070f42de4aa3d0f7f84c0f5f0887f4"
    )
    matrice_sha256: str = (
        "822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521"
    )
    queue_attendue_sha256: str = (
        "0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385"
    )
    compteurs_queue_perimee: Tuple[int, int, int] = (88, 62, 0)
    compteurs_queue_attendue: Tuple[int, int, int] = (150, 0, 0)
    nb_fichiers: int = 150
    nb_lignes: int = 1320
    hashes_sources_connus: Tuple[Tuple[str, str], ...] = HASHES_SOURCES_CONNUS

    @property
    def nb_renommages(self) -> int:
        return len(self.non_paddes)

    @property
    def nb_inchanges(self) -> int:
        return self.nb_fichiers - len(self.non_paddes)


ATTENTES_REELLES = AttentesCloture()


@dataclass(frozen=True)
class ErreurCloture:
    code: str
    etape: str
    message: str
    fichier: Optional[str] = None

    def resume(self) -> dict:
        return {
            "code": self.code,
            "etape": self.etape,
            "message": self.message,
            "fichier": self.fichier,
        }


class ClotureRefuseeError(ValueError):
    """Levée par ``ResultatCloture.exiger_valide`` ; porte le résultat."""

    def __init__(self, resultat: "ResultatCloture") -> None:
        self.resultat = resultat
        codes = ", ".join(sorted({e.code for e in resultat.erreurs}))
        super().__init__(f"clôture simulée refusée ({codes})")


@dataclass(frozen=True)
class DiagnosticRollback:
    """Classification non destructive d'un état observé + actions à faire.

    ``actions`` décrit l'ordre imposé par les plans corrigés ; chaque
    action porte ``executee=False`` : ce diagnostic n'exécute rien.
    """

    phase: str
    etat_cible_defaut: str
    paires_en_cible: int
    paires_en_source: int
    paires_incoherentes: Tuple[str, ...]
    queue_sha256: Optional[str]
    archive_conforme: Optional[bool]
    actions: Tuple[dict, ...]
    erreurs: Tuple[ErreurCloture, ...] = ()

    @property
    def ok(self) -> bool:
        """Vrai si l'état est classé sans incohérence (pas « clôture faite »)."""
        return not self.erreurs and not self.paires_incoherentes

    def resume(self) -> dict:
        return {
            "phase": self.phase,
            "etat_cible_defaut": self.etat_cible_defaut,
            "paires_en_cible": self.paires_en_cible,
            "paires_en_source": self.paires_en_source,
            "paires_incoherentes": list(self.paires_incoherentes),
            "queue_sha256": self.queue_sha256,
            "archive_conforme": self.archive_conforme,
            "actions": [dict(a) for a in self.actions],
            "erreurs": [e.resume() for e in self.erreurs],
            "destructif": False,
            "execute": False,
        }


@dataclass(frozen=True)
class ResultatRollbackSimule:
    """Preuve mémoire du rollback complet : retour exact à l'avant."""

    erreurs: Tuple[ErreurCloture, ...]
    inventaire_retour: Optional[dict] = None
    queue_restauree: Optional[bytes] = None

    @property
    def ok(self) -> bool:
        return not self.erreurs

    def resume(self) -> dict:
        return {
            "ok": self.ok,
            "nb_fichiers_retour": (
                None if self.inventaire_retour is None
                else len(self.inventaire_retour)
            ),
            "queue_restauree_sha256": (
                None if self.queue_restauree is None
                else _sha256(self.queue_restauree)
            ),
            "erreurs": [e.resume() for e in self.erreurs],
            "destructif": False,
            "execute": False,
        }


@dataclass(frozen=True)
class ResultatCloture:
    erreurs: Tuple[ErreurCloture, ...]
    etapes: Tuple[dict, ...]
    manifeste: Optional[dict] = None
    manifeste_sha256: Optional[str] = None
    inventaire_apres: Optional[dict] = None
    archive_simulee: Optional[bytes] = None
    chemin_archive: Optional[str] = None
    queue_simulee: Optional[dict] = None
    queue_simulee_octets: Optional[bytes] = None
    verification: dict = field(default_factory=dict)
    rollback_simule: Optional[ResultatRollbackSimule] = None
    diagnostic_post: Optional[DiagnosticRollback] = None

    @property
    def ok(self) -> bool:
        return not self.erreurs

    def exiger_valide(self) -> "ResultatCloture":
        if self.erreurs:
            raise ClotureRefuseeError(self)
        return self

    def resume(self, *, inclure_manifeste: bool = False) -> dict:
        queue = self.queue_simulee or {}
        resume = {
            "ok": self.ok,
            "dry_run": True,
            "execute_reel": False,
            "etapes": [dict(e) for e in self.etapes],
            "manifeste_sha256": self.manifeste_sha256,
            "nb_renommages": (
                None if self.manifeste is None
                else len(self.manifeste.get("renommages", []))
            ),
            "renommages": (
                [] if self.manifeste is None
                else [dict(r) for r in self.manifeste.get("renommages", [])]
            ),
            "chemin_archive_simule": self.chemin_archive,
            "archive_simulee_sha256": (
                None if self.archive_simulee is None
                else _sha256(self.archive_simulee)
            ),
            "agents_done": queue.get("agents_done"),
            "agents_missing": queue.get("agents_missing"),
            "agents_invalid": queue.get("agents_invalid"),
            "queue_simulee_sha256": (
                None if self.queue_simulee_octets is None
                else _sha256(self.queue_simulee_octets)
            ),
            "verification": dict(self.verification),
            "rollback_simule": (
                None if self.rollback_simule is None
                else self.rollback_simule.resume()
            ),
            "diagnostic_post": (
                None if self.diagnostic_post is None
                else self.diagnostic_post.resume()
            ),
            "erreurs": [e.resume() for e in self.erreurs],
        }
        if inclure_manifeste:
            resume["manifeste"] = self.manifeste
        return resume


def _sha256(contenu: bytes) -> str:
    return hashlib.sha256(contenu).hexdigest()


def serialiser_manifeste(manifeste: Mapping) -> bytes:
    """Sérialisation canonique du manifeste (celle du plan G1 corrigé)."""
    return json.dumps(
        manifeste, ensure_ascii=False, indent=1, sort_keys=True
    ).encode("utf-8")


def sha256_manifeste(manifeste: Mapping) -> str:
    return _sha256(serialiser_manifeste(manifeste))


def _erreur(code, etape, message, fichier=None):
    return ErreurCloture(code=code, etape=etape, message=message, fichier=fichier)


def _hashes(inventaire: Mapping) -> dict:
    return {nom: _sha256(contenu) for nom, contenu in sorted(inventaire.items())}


def _decoder_textes(inventaire, etape, erreurs):
    """Décodage UTF-8 gardé, fichier nommé (plan-corrections-qa §2)."""
    textes = {}
    for nom, contenu in sorted(inventaire.items()):
        try:
            textes[nom] = contenu.decode("utf-8")
        except UnicodeDecodeError:
            erreurs.append(_erreur(
                "rapport_non_utf8", etape,
                f"rapport non-UTF-8 : {nom} — arrêt", nom))
    return textes


def valider_manifeste(manifeste, attentes: AttentesCloture = ATTENTES_REELLES,
                      *, sha_attendu: Optional[str] = None,
                      etape: str = "G1") -> Tuple[ErreurCloture, ...]:
    """Valide un manifeste contre schéma exact + ancres extérieures (P1-R1).

    Ne fait jamais confiance au seul manifeste : les 20 numéros, les
    formes canoniques ``agent-N.json`` -> ``agent-NNN.json`` (ni ``/``,
    ni ``..`` possibles), les hash constants et, si fourni, le SHA
    consigné au journal doivent tous concorder.
    """
    erreurs = []

    def refus(code, message, fichier=None):
        erreurs.append(_erreur(code, etape, message, fichier))

    if not isinstance(manifeste, Mapping):
        return (_erreur("manifeste_forme_invalide", etape,
                        f"manifeste attendu en mapping, reçu "
                        f"{type(manifeste).__name__}"),)
    if sha_attendu is not None:
        if not (isinstance(sha_attendu, str) and _SHA_RE.fullmatch(sha_attendu)):
            refus("manifeste_sha_non_rempli",
                  "SHA du manifeste absent ou mal formé : arrêt, ne pas "
                  "reprendre sur un manifeste non ancré")
        else:
            try:
                reel = sha256_manifeste(manifeste)
            except (TypeError, ValueError):
                reel = None
            if reel != sha_attendu:
                refus("manifeste_sha_different",
                      "manifeste différent du SHA consigné en G1 : arrêt")
    if set(manifeste) != _CLES_MANIFESTE:
        refus("manifeste_schema_invalide",
              f"clés du manifeste {sorted(map(str, manifeste))} != "
              f"{sorted(_CLES_MANIFESTE)}")
        return tuple(erreurs)
    if manifeste["queue_avant_sha256"] != attentes.queue_perimee_sha256:
        refus("ancre_queue_differente",
              "queue_avant_sha256 du manifeste != ancre queue périmée")
    if manifeste["slices_sha256"] != attentes.slices_sha256:
        refus("ancre_slices_differente",
              "slices_sha256 du manifeste != ancre slices")
    if manifeste["matrice_sha256"] != attentes.matrice_sha256:
        refus("ancre_matrice_differente",
              "matrice_sha256 du manifeste != ancre matrice")

    paires = manifeste["renommages"]
    if not isinstance(paires, (list, tuple)):
        refus("manifeste_schema_invalide", "renommages doit être une liste")
        return tuple(erreurs)
    if len(paires) != attentes.nb_renommages:
        refus("manifeste_nb_renommages",
              f"{len(paires)} paires, {attentes.nb_renommages} attendues")
    sources, cibles, numeros = [], [], []
    for r in paires:
        if not isinstance(r, Mapping) or set(r) != {
                "source", "cible", "numero", "sha256"}:
            refus("manifeste_paire_invalide", f"paire mal formée : {r!r}")
            continue
        n = r["numero"]
        if type(n) is not int or n not in attentes.non_paddes:
            refus("manifeste_numero_inattendu",
                  f"numéro {n!r} hors des {attentes.nb_renommages} mesurés",
                  r.get("source") if isinstance(r.get("source"), str) else None)
            continue
        if r["source"] != f"agent-{n}.json":
            refus("manifeste_source_non_canonique",
                  f"source {r['source']!r} != agent-{n}.json", str(r["source"]))
        if r["cible"] != f"agent-{n:03d}.json":
            refus("manifeste_cible_non_canonique",
                  f"cible {r['cible']!r} != agent-{n:03d}.json", str(r["cible"]))
        if not (isinstance(r["sha256"], str)
                and _SHA_RE.fullmatch(r["sha256"])):
            refus("manifeste_hash_mal_forme",
                  f"sha256 mal formé pour {r['source']}", str(r["source"]))
        sources.append(r["source"])
        cibles.append(r["cible"])
        numeros.append(n)
    if len(set(sources)) != len(sources) or len(set(cibles)) != len(cibles):
        refus("manifeste_doublon_paire", "source ou cible en double")
    if set(sources) & set(cibles):
        refus("manifeste_source_egale_cible", "une source est aussi une cible")
    if sorted(numeros) != sorted(attentes.non_paddes):
        refus("manifeste_numeros_differents",
              f"numéros {sorted(numeros)} != {sorted(attentes.non_paddes)}")
    connus = dict(attentes.hashes_sources_connus)
    for r in paires:
        if isinstance(r, Mapping) and r.get("source") in connus:
            if r.get("sha256") != connus[r["source"]]:
                refus("ancre_source_differente",
                      f"contenu de {r['source']} différent du hash mesuré",
                      r["source"])

    avant, apres = manifeste["hashes_avant"], manifeste["hashes_apres_attendus"]
    if not isinstance(avant, Mapping) or not isinstance(apres, Mapping):
        refus("manifeste_schema_invalide", "hashes_avant/apres doivent être des mappings")
        return tuple(erreurs)
    canoniques = {f"agent-{n:03d}.json"
                  for n in range(1, attentes.nb_fichiers + 1)}
    if set(apres) != canoniques:
        refus("manifeste_apres_non_canonique",
              "hashes_apres_attendus != les 150 noms canoniques")
    if len(avant) != attentes.nb_fichiers or \
            set(avant) != (canoniques - set(cibles)) | set(sources):
        refus("manifeste_avant_incoherent",
              "hashes_avant != 130 canoniques + 20 sources")
    for nom, h in list(avant.items()) + list(apres.items()):
        if not (isinstance(h, str) and _SHA_RE.fullmatch(h)):
            refus("manifeste_hash_mal_forme", f"hash mal formé : {nom}", str(nom))
    for r in paires:
        if isinstance(r, Mapping) and r.get("source") in avant \
                and r.get("cible") in apres:
            if not (avant[r["source"]] == apres[r["cible"]] == r.get("sha256")):
                refus("manifeste_paire_incoherente",
                      f"hash source/cible/paire incohérents pour {r['source']}",
                      str(r["source"]))
    for nom in canoniques - set(cibles):
        if nom in avant and nom in apres and avant[nom] != apres[nom]:
            refus("manifeste_inchange_mute",
                  f"rapport inchangé {nom} avec deux hash différents", nom)
    return tuple(erreurs)


def _valider_attentes(attentes, erreurs):
    if not isinstance(attentes, AttentesCloture):
        erreurs.append(_erreur("attentes_invalides", "G1",
                               "attentes doit être un AttentesCloture"))
        return False
    ok = True
    if len(set(attentes.non_paddes)) != len(attentes.non_paddes) or any(
            type(n) is not int or not 1 <= n <= attentes.nb_fichiers
            for n in attentes.non_paddes):
        erreurs.append(_erreur("attentes_invalides", "G1",
                               "non_paddes : numéros uniques dans la plage"))
        ok = False
    for champ in ("queue_perimee_sha256", "slices_sha256", "matrice_sha256",
                  "queue_attendue_sha256"):
        valeur = getattr(attentes, champ)
        if not (isinstance(valeur, str) and _SHA_RE.fullmatch(valeur)):
            erreurs.append(_erreur("attentes_invalides", "G1",
                                   f"{champ} mal formé"))
            ok = False
    return ok


def _etapes_trace(faites: dict) -> Tuple[dict, ...]:
    """Trace G1–G6 : ok / refus / non_simulee, jamais d'omission."""
    trace, bloque = [], False
    for etape in _ETAPES:
        if bloque:
            trace.append({"etape": etape, "statut": "non_simulee"})
        elif etape in faites:
            statut = faites[etape]
            trace.append({"etape": etape, "statut": statut})
            bloque = statut == "refus"
        else:
            trace.append({"etape": etape, "statut": "non_simulee"})
            bloque = True
    return tuple(trace)


def _compteurs_queue(queue_bytes):
    """(compteurs, queue_dict) ou (None, None) si illisible/mal formée."""
    try:
        queue = json.loads(queue_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, None
    if not isinstance(queue, dict):
        return None, None
    compteurs = tuple(queue.get(c) for c in
                      ("agents_done", "agents_missing", "agents_invalid"))
    if any(type(c) is not int for c in compteurs):
        return None, queue
    return compteurs, queue


def _verifier_structure_queue(queue, attentes, etape, erreurs):
    """10 managers × 15 done, union 1–150, next_task audit (porte G5/G6)."""
    managers = queue.get("managers") if isinstance(queue, dict) else None
    if not isinstance(managers, list) or len(managers) != 10:
        erreurs.append(_erreur("queue_structure_invalide", etape,
                               "10 managers attendus"))
        return
    union = []
    for i, m in enumerate(managers):
        debut = i * 15 + 1
        attendu = {
            "manager": i + 1,
            "zone_agents": [debut, debut + 14],
            "done": list(range(debut, debut + 15)),
            "missing_reassigned_next": [],
            "invalid_to_fix": [],
            "next_task": "audit qualité",
        }
        if m != attendu:
            erreurs.append(_erreur(
                "queue_structure_invalide", etape,
                f"manager {i + 1} différent de l'attendu : {m!r}"))
        if isinstance(m, dict) and isinstance(m.get("done"), list):
            union.extend(m["done"])
    if sorted(union) != list(range(1, attentes.nb_fichiers + 1)):
        erreurs.append(_erreur("queue_union_invalide", etape,
                               "union des done != 1–150 sans doublon"))


def simuler_cloture(inventaire, slices, queue_actuelle, matrice, *,
                    attentes: AttentesCloture = ATTENTES_REELLES,
                    horodatage_archive: Optional[str] = None) -> ResultatCloture:
    """Simule la clôture complète G1–G6, dry-run, refus si état différent.

    ``inventaire`` : ``{nom: octets}`` des 150 rapports (inventaire
    total, parasites inclus : tout nom inattendu refuse).
    ``slices`` : octets (ou texte) de ``slices-150.json``.
    ``queue_actuelle`` / ``matrice`` : octets exacts des fichiers, pour
    le hash d'ancre. ``horodatage_archive`` : ``AAAAMMJJ-HHMMSS-CET|CEST``
    (Europe/Brussels) pour le chemin d'archive simulé ; sans lui le
    chemin reste ``None`` et seule la copie simulée est prouvée.
    """
    erreurs: list = []
    faites: dict = {}

    def refus(etape, **partiel):
        faites[etape] = "refus"
        return ResultatCloture(
            erreurs=tuple(erreurs), etapes=_etapes_trace(faites), **partiel)

    # ---- G1 : formes, ancres, manifeste, plan, validateur « avant » ----
    if not _valider_attentes(attentes, erreurs):
        return refus("G1")
    if not isinstance(inventaire, Mapping):
        erreurs.append(_erreur("inventaire_forme_invalide", "G1",
                               f"inventaire attendu en mapping nom -> octets, "
                               f"reçu {type(inventaire).__name__}"))
        return refus("G1")
    inventaire = dict(inventaire)
    for nom, contenu in inventaire.items():
        if not isinstance(nom, str):
            erreurs.append(_erreur("inventaire_nom_invalide", "G1",
                                   f"nom non-texte : {nom!r}"))
        elif not isinstance(contenu, bytes):
            erreurs.append(_erreur(
                "inventaire_contenu_non_octets", "G1",
                f"contenu de {nom} : octets attendus, reçu "
                f"{type(contenu).__name__}", nom))
    if len(inventaire) != attentes.nb_fichiers:
        erreurs.append(_erreur(
            "inventaire_nb_fichiers", "G1",
            f"{len(inventaire)} entrées, {attentes.nb_fichiers} attendues "
            f"(inventaire total, parasites compris)"))
    if isinstance(slices, str):
        slices_octets = slices.encode("utf-8")
    elif isinstance(slices, bytes):
        slices_octets = slices
    else:
        erreurs.append(_erreur("slices_forme_invalide", "G1",
                               "slices : octets ou texte attendus"))
        slices_octets = b""
    for nom, valeur in (("queue_actuelle", queue_actuelle),
                        ("matrice", matrice)):
        if not isinstance(valeur, bytes):
            erreurs.append(_erreur(f"{nom}_forme_invalide", "G1",
                                   f"{nom} : octets exacts attendus"))
    if erreurs:
        return refus("G1")

    # Ancres extérieures : tout état différent refuse ici, avant manifeste.
    if _sha256(queue_actuelle) != attentes.queue_perimee_sha256:
        erreurs.append(_erreur(
            "etat_different_queue", "G1",
            f"queue actuelle {_sha256(queue_actuelle)} != ancre périmée "
            f"{attentes.queue_perimee_sha256} : quelqu'un a régénéré ou "
            f"modifié entre-temps, re-mesurer et mettre les plans à jour"))
    if _sha256(slices_octets) != attentes.slices_sha256:
        erreurs.append(_erreur("etat_different_slices", "G1",
                               "slices différent de l'ancre mesurée"))
    if _sha256(matrice) != attentes.matrice_sha256:
        erreurs.append(_erreur(
            "etat_different_matrice", "G1",
            "MATRICE-1320.md différente de l'ancre (build_matrix lancé ?)"))
    connus = dict(attentes.hashes_sources_connus)
    for nom, attendu in connus.items():
        if nom in inventaire and _sha256(inventaire[nom]) != attendu:
            erreurs.append(_erreur(
                "etat_different_source", "G1",
                f"contenu de {nom} différent du hash mesuré", nom))

    plan = planifier_renommage(inventaire)
    for e in plan.erreurs:
        erreurs.append(_erreur(f"plan_{e.code}", "G1", e.message, e.fichier))
    if plan.ok:
        numeros = tuple(sorted(r.numero for r in plan.renommages))
        if numeros != tuple(sorted(attentes.non_paddes)):
            erreurs.append(_erreur(
                "etat_different_non_paddes", "G1",
                f"non paddés {list(numeros)} != mesurés "
                f"{sorted(attentes.non_paddes)}"))
        if len(plan.inchanges) != attentes.nb_inchanges:
            erreurs.append(_erreur(
                "etat_different_inchanges", "G1",
                f"{len(plan.inchanges)} inchangés, "
                f"{attentes.nb_inchanges} attendus"))

    manifeste = manifeste_sha = None
    if plan.ok:
        manifeste = {
            "hashes_avant": dict(plan.hashes_avant),
            "hashes_apres_attendus": dict(plan.hashes_apres_simules),
            "renommages": [r.resume() for r in plan.renommages],
            "queue_avant_sha256": _sha256(queue_actuelle),
            "slices_sha256": _sha256(slices_octets),
            "matrice_sha256": _sha256(matrice),
        }
        manifeste_sha = sha256_manifeste(manifeste)
        erreurs.extend(valider_manifeste(
            manifeste, attentes, sha_attendu=manifeste_sha, etape="G1"))

    textes_avant = _decoder_textes(inventaire, "G1", erreurs)
    if len(textes_avant) == len(inventaire):
        try:
            slices_texte = slices_octets.decode("utf-8")
        except UnicodeDecodeError:
            erreurs.append(_erreur("slices_non_utf8", "G1",
                                   "slices-150.json non-UTF-8"))
            slices_texte = None
        if slices_texte is not None:
            avant = valider_catalogue(textes_avant, slices_texte,
                                      nb_agents_attendu=attentes.nb_fichiers,
                                      id_max=attentes.nb_lignes)
            codes = sorted(e.code for e in avant.erreurs)
            if avant.ok or codes != ["nom_non_padde"] * attentes.nb_renommages \
                    or avant.nb_fichiers != attentes.nb_fichiers \
                    or avant.nb_lignes != attentes.nb_lignes:
                erreurs.append(_erreur(
                    "validateur_avant_inattendu", "G1",
                    f"validateur avant : ok={avant.ok}, "
                    f"{avant.nb_fichiers} fichiers, {avant.nb_lignes} lignes, "
                    f"codes={codes} ; attendu ok=False, "
                    f"{attentes.nb_renommages} nom_non_padde, "
                    f"{attentes.nb_fichiers}/{attentes.nb_lignes}"))
    if erreurs:
        return refus("G1", manifeste=manifeste, manifeste_sha256=manifeste_sha)
    faites["G1"] = "ok"

    # ---- G2 : renommage simulé (aucun geste réel) ----
    inventaire_apres = simuler_renommage(inventaire, plan)
    for r in plan.renommages:
        if r.source in inventaire_apres:
            erreurs.append(_erreur("simulation_source_presente", "G2",
                                   f"source encore présente : {r.source}",
                                   r.source))
        if _sha256(inventaire_apres.get(r.cible, b"")) != r.sha256:
            erreurs.append(_erreur("simulation_cible_hash_faux", "G2",
                                   f"cible {r.cible} sans le hash de sa source",
                                   r.cible))
    for nom in plan.inchanges:
        if inventaire_apres.get(nom) != inventaire[nom]:
            erreurs.append(_erreur("simulation_inchange_mute", "G2",
                                   f"inchangé muté : {nom}", nom))
    if erreurs:
        return refus("G2", manifeste=manifeste, manifeste_sha256=manifeste_sha)
    faites["G2"] = "ok"

    # ---- G3 : vérification post-renommage simulée ----
    verification_apres = verifier_apres(inventaire, inventaire_apres, plan)
    for e in verification_apres.erreurs:
        erreurs.append(_erreur(f"verification_{e.code}", "G3",
                               e.message, e.fichier))
    if _hashes(inventaire_apres) != manifeste["hashes_apres_attendus"]:
        erreurs.append(_erreur(
            "hashes_apres_differents_manifeste", "G3",
            "dict de hash simulé après != hashes_apres_attendus du manifeste"))
    textes_apres = _decoder_textes(inventaire_apres, "G3", erreurs)
    rapport_apres = None
    if len(textes_apres) == len(inventaire_apres):
        rapport_apres = valider_catalogue(
            textes_apres, slices_texte,
            nb_agents_attendu=attentes.nb_fichiers,
            id_max=attentes.nb_lignes)
        if not rapport_apres.ok or rapport_apres.erreurs \
                or rapport_apres.nb_fichiers != attentes.nb_fichiers \
                or rapport_apres.nb_lignes != attentes.nb_lignes:
            erreurs.append(_erreur(
                "validateur_apres_refus", "G3",
                f"validateur après simulé : ok={rapport_apres.ok}, "
                f"{rapport_apres.nb_fichiers} fichiers, "
                f"{rapport_apres.nb_lignes} lignes, "
                f"{len(rapport_apres.erreurs)} erreur(s)"))
    if erreurs:
        return refus("G3", manifeste=manifeste, manifeste_sha256=manifeste_sha,
                     inventaire_apres=inventaire_apres)
    faites["G3"] = "ok"

    # ---- G4 : archivage simulé de la queue périmée ----
    compteurs_perimee, queue_perimee = _compteurs_queue(queue_actuelle)
    managers_perimee = (queue_perimee or {}).get("managers")
    if not isinstance(managers_perimee, list) or len(managers_perimee) != 10 \
            or any(not isinstance(mgr, dict) for mgr in managers_perimee) \
            or sum(len(mgr.get("done") or []) for mgr in managers_perimee) \
            != attentes.compteurs_queue_perimee[0] \
            or sum(len(mgr.get("missing_reassigned_next") or [])
                   for mgr in managers_perimee) \
            != attentes.compteurs_queue_perimee[1] \
            or sum(len(mgr.get("invalid_to_fix") or [])
                   for mgr in managers_perimee) \
            != attentes.compteurs_queue_perimee[2]:
        erreurs.append(_erreur(
            "queue_perimee_structure_differente", "G4",
            "managers de la queue périmée incohérents avec ses compteurs"))
    if compteurs_perimee != attentes.compteurs_queue_perimee:
        erreurs.append(_erreur(
            "queue_perimee_compteurs_differents", "G4",
            f"compteurs queue actuelle {compteurs_perimee} != "
            f"{attentes.compteurs_queue_perimee}"))
    chemin_archive = None
    if horodatage_archive is not None:
        m = _HORODATAGE_RE.fullmatch(horodatage_archive) \
            if isinstance(horodatage_archive, str) else None
        heure = m.group(4) if m else ""
        if m is None or not (1 <= int(m.group(2)) <= 12
                             and 1 <= int(m.group(3)) <= 31
                             and int(heure[:2]) <= 23
                             and int(heure[2:4]) <= 59
                             and int(heure[4:]) <= 59):
            erreurs.append(_erreur(
                "horodatage_archive_invalide", "G4",
                "horodatage attendu AAAAMMJJ-HHMMSS-CET|CEST "
                "(Europe/Brussels), jamais deviné"))
        else:
            jour = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            compteurs = "-".join(str(c)
                                 for c in attentes.compteurs_queue_perimee)
            chemin_archive = (
                f"docs/catalogue/managers/archive/"
                f"queue-{jour}-perimee-{compteurs}-{horodatage_archive}.json")
    archive_simulee = bytes(queue_actuelle)
    if _sha256(archive_simulee) != attentes.queue_perimee_sha256:
        erreurs.append(_erreur("archive_simulee_hash_faux", "G4",
                               "copie d'archive simulée != queue périmée"))
    if erreurs:
        return refus("G4", manifeste=manifeste, manifeste_sha256=manifeste_sha,
                     inventaire_apres=inventaire_apres)
    faites["G4"] = "ok"

    # ---- G5 : régénération simulée, gardée avant « écriture » (P1-R1/R2) ----
    erreurs.extend(valider_manifeste(
        manifeste, attentes, sha_attendu=manifeste_sha, etape="G5"))
    if _hashes(inventaire_apres) != manifeste["hashes_apres_attendus"]:
        erreurs.append(_erreur(
            "contenu_bouge_depuis_g3", "G5",
            "re-hash complet : un contenu a bougé depuis G3, rien d'écrit"))
    if _sha256(slices_octets) != manifeste["slices_sha256"]:
        erreurs.append(_erreur("slices_bouge_depuis_g1", "G5",
                               "slices bougé depuis le manifeste"))
    if _sha256(matrice) != manifeste["matrice_sha256"]:
        erreurs.append(_erreur("matrice_bougee_depuis_g1", "G5",
                               "matrice bougée depuis le manifeste"))
    if _sha256(queue_actuelle) != attentes.queue_perimee_sha256:
        erreurs.append(_erreur("queue_en_place_differente_archive", "G5",
                               "queue en place != queue archivée en G4"))
    try:
        tranches = json.loads(slices_texte)
    except ValueError:
        tranches = None
        erreurs.append(_erreur("slices_json_illisible", "G5",
                               "slices-150.json illisible en JSON"))
    queue_simulee = queue_octets = None
    if tranches is not None and not erreurs:
        resultat_queue = regenerer_queue(inventaire_apres, tranches)
        for e in resultat_queue.erreurs:
            erreurs.append(_erreur(f"queue_{e.code}", "G5",
                                   e.message, e.fichier))
        if resultat_queue.ok:
            queue_simulee = resultat_queue.queue
            # P1-1 : ok ne suffit pas, complétude + hash avant écriture.
            compteurs = (queue_simulee["agents_done"],
                         queue_simulee["agents_missing"],
                         queue_simulee["agents_invalid"])
            if compteurs != attentes.compteurs_queue_attendue:
                erreurs.append(_erreur(
                    "queue_compteurs_incomplets", "G5",
                    f"compteurs simulés {compteurs} != "
                    f"{attentes.compteurs_queue_attendue}"))
            queue_octets = json.dumps(
                queue_simulee, ensure_ascii=False, indent=1).encode("utf-8")
            if resultat_queue.queue_sha256() != attentes.queue_attendue_sha256 \
                    or _sha256(queue_octets) != attentes.queue_attendue_sha256:
                erreurs.append(_erreur(
                    "queue_hash_different_attendu", "G5",
                    f"hash queue simulée {_sha256(queue_octets)} != attendu "
                    f"{attentes.queue_attendue_sha256} : ne rien écrire, "
                    f"expliquer l'écart"))
            _verifier_structure_queue(queue_simulee, attentes, "G5", erreurs)
            # Idempotence en mémoire.
            bis = regenerer_queue(inventaire_apres, tranches)
            if not bis.ok or bis.queue_sha256() != resultat_queue.queue_sha256():
                erreurs.append(_erreur("queue_non_idempotente", "G5",
                                       "seconde régénération différente"))
    if erreurs:
        return refus("G5", manifeste=manifeste, manifeste_sha256=manifeste_sha,
                     inventaire_apres=inventaire_apres,
                     archive_simulee=archive_simulee,
                     chemin_archive=chemin_archive)
    faites["G5"] = "ok"

    # ---- G6 : vérification post simulée + rollback prouvé en mémoire ----
    verification = {}
    compteurs_relus, queue_relue = _compteurs_queue(queue_octets)
    verification["compteurs_relus"] = (
        list(compteurs_relus) if compteurs_relus else None)
    verification["queue_sha256_relu"] = _sha256(queue_octets)
    verification["validateur_apres_ok"] = bool(rapport_apres.ok)
    verification["validateur_nb_fichiers"] = rapport_apres.nb_fichiers
    verification["validateur_nb_lignes"] = rapport_apres.nb_lignes
    verification["hashes_apres_egaux_manifeste"] = (
        _hashes(inventaire_apres) == manifeste["hashes_apres_attendus"])
    verification["slices_sha256"] = _sha256(slices_octets)
    verification["matrice_sha256_inchangee"] = (
        _sha256(matrice) == attentes.matrice_sha256)
    verification["archive_sha256"] = _sha256(archive_simulee)
    verification["idempotence_queue"] = True
    if compteurs_relus != attentes.compteurs_queue_attendue:
        erreurs.append(_erreur("verification_compteurs", "G6",
                               f"compteurs relus {compteurs_relus}"))
    if queue_relue is not None:
        _verifier_structure_queue(queue_relue, attentes, "G6", erreurs)
    if not verification["hashes_apres_egaux_manifeste"]:
        erreurs.append(_erreur("verification_hashes", "G6",
                               "hash après != manifeste"))
    if not verification["matrice_sha256_inchangee"]:
        erreurs.append(_erreur("verification_matrice", "G6",
                               "matrice mutée pendant la simulation"))

    rollback = simuler_rollback_complet(
        inventaire_apres, archive_simulee, manifeste, attentes=attentes)
    verification["rollback_simule_ok"] = rollback.ok
    erreurs.extend(rollback.erreurs)
    diagnostic = diagnostiquer_rollback(
        inventaire_apres, queue_octets, manifeste,
        archive=archive_simulee, attentes=attentes)
    verification["diagnostic_post_phase"] = diagnostic.phase
    if diagnostic.phase != "apres_g5":
        erreurs.append(_erreur(
            "diagnostic_post_inattendu", "G6",
            f"phase diagnostiquée {diagnostic.phase} != apres_g5"))
    if erreurs:
        return refus("G6", manifeste=manifeste, manifeste_sha256=manifeste_sha,
                     inventaire_apres=inventaire_apres,
                     archive_simulee=archive_simulee,
                     chemin_archive=chemin_archive,
                     queue_simulee=queue_simulee,
                     queue_simulee_octets=queue_octets,
                     verification=verification, rollback_simule=rollback,
                     diagnostic_post=diagnostic)
    faites["G6"] = "ok"
    return ResultatCloture(
        erreurs=(), etapes=_etapes_trace(faites), manifeste=manifeste,
        manifeste_sha256=manifeste_sha, inventaire_apres=inventaire_apres,
        archive_simulee=archive_simulee, chemin_archive=chemin_archive,
        queue_simulee=queue_simulee, queue_simulee_octets=queue_octets,
        verification=verification, rollback_simule=rollback,
        diagnostic_post=diagnostic)


def simuler_rollback_complet(inventaire_apres, archive, manifeste, *,
                             attentes: AttentesCloture = ATTENTES_REELLES
                             ) -> ResultatRollbackSimule:
    """Prouve en mémoire le retour exact à l'avant, sans rien détruire.

    Refuse si l'inventaire « après » ne porte pas exactement les hash du
    manifeste (permutation comprise) ou si l'archive n'est pas la queue
    périmée ancrée.
    """
    erreurs = list(valider_manifeste(manifeste, attentes, etape="rollback"))
    if not isinstance(inventaire_apres, Mapping) or any(
            not isinstance(n, str) or not isinstance(c, bytes)
            for n, c in inventaire_apres.items()):
        erreurs.append(_erreur("rollback_inventaire_invalide", "rollback",
                               "inventaire après : mapping nom -> octets"))
        return ResultatRollbackSimule(erreurs=tuple(erreurs))
    if not isinstance(archive, bytes) \
            or _sha256(archive) != attentes.queue_perimee_sha256:
        erreurs.append(_erreur(
            "rollback_archive_non_conforme", "rollback",
            "archive != queue périmée ancrée : restauration refusée"))
    if erreurs:
        return ResultatRollbackSimule(erreurs=tuple(erreurs))
    if _hashes(inventaire_apres) != manifeste["hashes_apres_attendus"]:
        erreurs.append(_erreur(
            "rollback_hashes_apres_differents", "rollback",
            "inventaire après différent du manifeste : état inconnu, "
            "préserver les preuves, ne pas forcer l'inverse"))
        return ResultatRollbackSimule(erreurs=tuple(erreurs))
    retour = dict(inventaire_apres)
    for r in manifeste["renommages"]:
        contenu = retour.pop(r["cible"])
        if _sha256(contenu) != r["sha256"]:
            erreurs.append(_erreur("rollback_hash_cible_faux", "rollback",
                                   f"hash faux : {r['cible']}", r["cible"]))
        retour[r["source"]] = contenu
    if _hashes(retour) != manifeste["hashes_avant"]:
        erreurs.append(_erreur(
            "rollback_retour_non_exact", "rollback",
            "retour simulé != hashes_avant du manifeste"))
        return ResultatRollbackSimule(erreurs=tuple(erreurs))
    return ResultatRollbackSimule(
        erreurs=(), inventaire_retour=retour, queue_restauree=bytes(archive))


def _action(ordre, texte, precondition):
    return {"ordre": ordre, "action": texte, "precondition": precondition,
            "destructif": False, "executee": False}


def diagnostiquer_rollback(inventaire_observe, queue_observee, manifeste, *,
                           archive=None,
                           attentes: AttentesCloture = ATTENTES_REELLES,
                           sha_manifeste_attendu: Optional[str] = None
                           ) -> DiagnosticRollback:
    """Classe un état observé et ordonne le rollback, sans rien exécuter.

    ``queue_observee`` : octets de la queue en place, ou ``None`` si
    absente. Principe des plans corrigés : préserver la preuve avant de
    restaurer, état cible nommé, défaut d'abandon = rollback complet,
    hybride seulement nommé et assumé.
    """
    erreurs = list(valider_manifeste(
        manifeste, attentes, sha_attendu=sha_manifeste_attendu,
        etape="rollback"))
    queue_sha = (_sha256(queue_observee)
                 if isinstance(queue_observee, bytes) else None)
    archive_conforme = (
        None if archive is None
        else isinstance(archive, bytes)
        and _sha256(archive) == attentes.queue_perimee_sha256)
    if erreurs or not isinstance(inventaire_observe, Mapping):
        if not isinstance(inventaire_observe, Mapping):
            erreurs.append(_erreur("diagnostic_inventaire_invalide", "rollback",
                                   "inventaire observé : mapping nom -> octets"))
        return DiagnosticRollback(
            phase="manifeste_ou_inventaire_invalide",
            etat_cible_defaut="aucun geste : arrêt et rapport",
            paires_en_cible=0, paires_en_source=0, paires_incoherentes=(),
            queue_sha256=queue_sha, archive_conforme=archive_conforme,
            actions=(_action(
                1, "arrêt : manifeste non ancré ou inventaire illisible, "
                   "préserver les preuves et rapporter",
                "aucune reprise automatique"),),
            erreurs=tuple(erreurs))

    hashes = {}
    for nom, contenu in inventaire_observe.items():
        if isinstance(nom, str) and isinstance(contenu, bytes):
            hashes[nom] = _sha256(contenu)
        else:
            erreurs.append(_erreur("diagnostic_entree_invalide", "rollback",
                                   f"entrée illisible : {nom!r}"))
    en_cible = en_source = 0
    incoherentes = []
    for r in manifeste["renommages"]:
        s, d = r["source"] in hashes, r["cible"] in hashes
        if s and not d and hashes[r["source"]] == r["sha256"]:
            en_source += 1
        elif d and not s and hashes[r["cible"]] == r["sha256"]:
            en_cible += 1
        elif s and d and hashes[r["source"]] == hashes[r["cible"]] == r["sha256"]:
            incoherentes.append(
                f"{r['source']}+{r['cible']} : les deux présents, même hash "
                f"(crash entre link et unlink ? vérifier l'inode sur disque "
                f"avant tout unlink)")
        else:
            incoherentes.append(
                f"{r['source']}->{r['cible']} : état incohérent "
                f"(source={'oui' if s else 'non'}, cible={'oui' if d else 'non'}, "
                f"hash conforme non prouvé)")
    # Les 130 inchangés doivent aussi porter leur hash du manifeste.
    cibles = {r["cible"] for r in manifeste["renommages"]}
    noms_attendus = set(manifeste["hashes_avant"]) | cibles
    for nom in sorted(set(hashes) - noms_attendus):
        incoherentes.append(f"{nom} : fichier parasite hors manifeste")
    for nom, attendu in manifeste["hashes_avant"].items():
        if nom in cibles or nom in {r["source"]
                                    for r in manifeste["renommages"]}:
            continue
        if hashes.get(nom) != attendu:
            incoherentes.append(f"{nom} : inchangé absent ou hash différent")
    nb = attentes.nb_renommages
    queue_perimee = queue_sha == attentes.queue_perimee_sha256
    queue_attendue = queue_sha == attentes.queue_attendue_sha256

    if incoherentes or erreurs:
        phase, cible = "inconnu_refus", "aucun geste automatique : arrêt"
        actions = (
            _action(1, "arrêt : préserver inventaire, queue et archive tels "
                       "quels (copies hashées), rapporter l'écart exact",
                    "ne jamais forcer une paire incohérente"),
            _action(2, "identifier la cause racine avant toute reprise",
                    "décision du coordinateur"),
        )
    elif en_source == nb and queue_perimee:
        phase = "avant_g2_ou_rollback_complet_fait"
        cible = "état d'origine (20 sources, queue périmée)"
        actions = (
            _action(1, "aucun geste catalogue : abandon ou clôture à lancer "
                       "depuis G0", "entrée de libération au journal"),
        )
    elif en_cible == nb and queue_perimee:
        phase = "apres_g2_avant_g5_hybride"
        cible = ("choix nommé : reprise G4/G5, ou rollback complet "
                 "(inverse des 20) ; hybride jamais présenté comme stable")
        actions = (
            _action(1, "nommer l'état « hybride, clôture non faite » au journal",
                    "décision du coordinateur : reprise ou abandon"),
            _action(2, "si abandon : renommage inverse paire par paire "
                       "(link cible->source + unlink cible, re-hash par paire)",
                    "chaque cible au hash du manifeste"),
            _action(3, "si reprise : G4 archivage puis G5 gardée",
                    "manifeste ancré revalidé"),
        )
    elif en_cible == nb and queue_attendue:
        phase = "apres_g5"
        cible = ("si échec G6 et abandon : rollback complet ; sinon "
                 "clôture à vérifier en G6")
        actions = (
            _action(1, "en cas d'échec G6 : préserver la queue fautive "
                       "(mv -n gardé vers queue-echec-<horodatage>.json, "
                       "assertions d'existence des deux côtés)",
                    "cible d'archive de la fautive absente"),
            _action(2, "restaurer la queue périmée depuis l'archive G4 par "
                       "temporaire exclusif + fsync + os.replace, hash relu "
                       "142778b5… (jamais de copie directe)",
                    "archive conforme et queue.json absente"),
            _action(3, "restaurer tests/INDEX depuis les copies avant-G6 si "
                       "le bloc 2 a eu lieu ; rapport renommé annulé ou "
                       "marqué « clôture défaite »",
                    "copies re-hashées contre le journal"),
            _action(4, "rollback complet par défaut : inverse des 20 paires "
                       "(link + unlink, re-hash), retour exact aux hash "
                       "d'origine", "décision d'abandon nommée"),
            _action(5, "entrée de libération des zones au journal, état "
                       "final nommé", "artefacts .cache listés"),
        )
    elif en_cible == nb and queue_observee is None and archive_conforme:
        phase = "restauration_interrompue"
        cible = "queue périmée restaurée, puis état cible décidé"
        actions = (
            _action(1, "relancer la restauration atomique depuis l'archive "
                       "G4 (temporaire exclusif + fsync + os.replace)",
                    "queue.json absente, archive conforme"),
            _action(2, "re-hash de la queue restaurée = ancre périmée",
                    "avant tout autre geste"),
        )
    elif 0 < en_cible < nb and queue_perimee:
        phase = "g2_partiel"
        cible = "reprise en avant préférée, ou inverse des paires faites"
        actions = (
            _action(1, f"reprise en avant : relancer le geste link+unlink "
                       f"pour les {nb - en_cible} paires restantes, re-hash "
                       f"de chaque source juste avant son geste",
                    "manifeste ancré, aucune cible préexistante"),
            _action(2, "ou inverse paire par paire des paires déjà en cible",
                    "hash conforme par paire, sinon arrêt"),
        )
    else:
        phase, cible = "inconnu_refus", "aucun geste automatique : arrêt"
        actions = (
            _action(1, f"arrêt : combinaison non prévue (cibles {en_cible}/{nb}, "
                       f"sources {en_source}/{nb}, queue {queue_sha}) ; "
                       f"préserver les preuves et rapporter",
                    "identifier la cause racine avant reprise"),
        )
    return DiagnosticRollback(
        phase=phase, etat_cible_defaut=cible, paires_en_cible=en_cible,
        paires_en_source=en_source, paires_incoherentes=tuple(incoherentes),
        queue_sha256=queue_sha, archive_conforme=archive_conforme,
        actions=actions, erreurs=tuple(erreurs))
