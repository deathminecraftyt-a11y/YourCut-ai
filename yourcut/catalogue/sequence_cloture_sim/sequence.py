"""Prototype pur « séquence clôture+normalisation » — machine à états simulée.

Modélise, en logique pure (aucun accès disque, réseau, git ni horloge
réelle : le temps est un entier logique fourni par l'appelant), l'ordre
coordonné du checkpoint de consolidation 2026-12-21 §4 :

    gel → sauvegarde → clôture → normalisation → sécurité →
    branchement → release → MCP → Short

Règles simulées, fail-closed (tout refus laisse l'état inchangé) :

- Chaque porte exige une *preuve* dont le hash lie : l'étape, le hash de
  la preuve précédente (chaîne), l'arbre avant/après déclarés, les
  preuves d'étape (clés exigées, valeurs vraies/déclarées), l'émission
  et l'expiration. Saut d'étape, rejeu, ordre inverse : refusés.
- Preuve périmée refusée : expirée, émise dans le futur, ou émise avant
  la preuve précédente (horloge non monotone).
- Arbre bougé refusé : l'arbre courant présenté à la porte doit égaler
  l'arbre « après » déclaré par la preuve précédente (pour le gel :
  l'arbre initial). Une étape peut changer l'arbre, mais seulement vers
  l'état « après » qu'elle déclare dans sa propre preuve.
- Décisions P0 : les champs de décision exigés doivent être déclarés ;
  ``en_attente``/absent = refus. La machine ne tranche rien à la place
  de Nlox, elle refuse seulement d'avancer sans déclaration.
- Rollback par étape, strictement LIFO : seule la dernière étape
  franchie peut être défaite, en présentant son hash exact ; l'arbre
  attendu redevient son arbre « avant ». La preuve défaite reste
  interdite de rejeu : re-franchir exige une preuve nouvelle.
- Journal sans secret : seuls type d'événement, étape, motif, hash de
  preuve et *noms* de clés sont journalisés, jamais les valeurs. Toute
  clé évoquant un secret (token, secret, password, credential, clé…)
  est refusée à la porte, avant tout journal.
- Hash canonique : JSON trié, séparateurs fixes ; les flottants sont
  refusés dans les preuves (règle flottants/hash du checkpoint §4.4).

Ceci ne prouve rien sur l'exécution réelle coordonnée : ni gel effectif,
ni sauvegarde, ni push, ni branchement. Voir
``docs/catalogue/sequence-cloture-sim.md``.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

ETAPES = (
    "gel",
    "sauvegarde",
    "cloture",
    "normalisation",
    "securite",
    "branchement",
    "release",
    "mcp",
    "short",
)

# Preuves exigées par porte (checkpoint §4). Valeur True obligatoire pour
# les booléens ; chaîne non vide et != "en_attente" pour les décisions.
PREUVES_REQUISES: dict[str, tuple[str, ...]] = {
    "gel": ("ecritures_arretees", "manifeste_regenere",
            "decision_p0_1", "decision_p0_7", "decision_p0_9"),
    "sauvegarde": ("instantane_scanne", "push_verifie_remote",
                   "ignores_classes_avec_verdict",
                   "restauration_prouvee_projection"),
    "cloture": ("statuts_honnetes_appliques", "index_regenere",
                "supersessions_portees", "journal_ecriture_v3",
                "relecteur_distinct_auteur", "compteurs_recomptes"),
    "normalisation": ("ai_tool_renommes_noms_geles",
                      "alias_non_exposes_mcp", "anti_doublon_matrice_vert",
                      "regle_flottants_hash", "ordre_canonique_couleur",
                      "migration_asset_id_rollback_ou_refus"),
    "securite": ("portes_cli_mcp_fermees", "approbation_signee_anti_rejeu",
                 "oauth_preregistre_revocation_prouvee",
                 "consentement_voix_v3_ou_clonage_ferme",
                 "test_agent_loop_vert"),
    "branchement": ("bout_en_bout_local_par_lot", "refus_types_un_par_un",
                    "compteur_compare_ligne_gelee"),
    "release": ("ffmpeg_epingle_notices", "listing_chaque_artefact",
                "hash_chaque_artefact_verifie"),
    "mcp": ("yourcut_dans_mcp_unique", "recompte_tools_list_reel"),
    "short": ("mcp_fini_et_prouve",),
}

GENESE = "0" * 64
_RE_HASH = re.compile(r"[0-9a-f]{64}\Z")
_RE_SECRET = re.compile(
    r"(secret|token|password|passwd|credential|api[_-]?key|private|"
    r"mot[_-]?de[_-]?passe|jeton)", re.IGNORECASE)
AGE_MAX_DEFAUT = 3600  # secondes logiques entre émission et porte


class PorteRefusee(Exception):
    """Refus typé d'une porte ou d'un rollback ; état inchangé."""

    def __init__(self, motif: str, message: str):
        super().__init__(f"[{motif}] {message}")
        self.motif = motif


def _canonique(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _hash_canonique(obj) -> str:
    return hashlib.sha256(_canonique(obj)).hexdigest()


@dataclass(frozen=True)
class Preuve:
    etape: str
    hash_precedente: str
    arbre_avant: str
    arbre_apres: str
    elements: tuple  # tuple trié de (clé, valeur) — bool/int/str courts
    emise_a: int
    expire_a: int

    @property
    def hash(self) -> str:
        return _hash_canonique({
            "etape": self.etape,
            "hash_precedente": self.hash_precedente,
            "arbre_avant": self.arbre_avant,
            "arbre_apres": self.arbre_apres,
            "elements": dict(self.elements),
            "emise_a": self.emise_a,
            "expire_a": self.expire_a,
        })


def fabriquer_preuve(etape, hash_precedente, arbre_avant, arbre_apres,
                     elements: dict, emise_a: int, expire_a: int) -> Preuve:
    """Construit une preuve (côté émetteur simulé ; la porte re-vérifie)."""
    return Preuve(etape=etape, hash_precedente=hash_precedente,
                  arbre_avant=arbre_avant, arbre_apres=arbre_apres,
                  elements=tuple(sorted(elements.items())),
                  emise_a=emise_a, expire_a=expire_a)


@dataclass
class MachineSequence:
    arbre_initial: str
    age_max: int = AGE_MAX_DEFAUT
    _preuves: list = field(default_factory=list)
    _hashes_vus: set = field(default_factory=set)  # anti-rejeu, même après rollback
    journal: list = field(default_factory=list)

    def __post_init__(self):
        if not _RE_HASH.match(self.arbre_initial or ""):
            raise PorteRefusee("ARBRE_INVALIDE",
                               "arbre_initial doit être un sha256 hex minuscule")
        if not isinstance(self.age_max, int) or self.age_max <= 0:
            raise PorteRefusee("AGE_INVALIDE", "age_max doit être un entier > 0")

    # -- état observable -------------------------------------------------
    @property
    def etape_attendue(self):
        i = len(self._preuves)
        return ETAPES[i] if i < len(ETAPES) else None

    @property
    def terminee(self) -> bool:
        return len(self._preuves) == len(ETAPES)

    @property
    def hash_derniere(self) -> str:
        return self._preuves[-1].hash if self._preuves else GENESE

    @property
    def arbre_attendu(self) -> str:
        return self._preuves[-1].arbre_apres if self._preuves else self.arbre_initial

    @property
    def preuves(self) -> tuple:
        return tuple(self._preuves)

    def _journaliser(self, type_evt, etape, motif, hash_preuve, cles=()):
        # Jamais de valeur d'élément : noms de clés et hashes seulement.
        self.journal.append({
            "seq": len(self.journal),
            "type": type_evt,
            "etape": etape,
            "motif": motif,
            "hash_preuve": hash_preuve,
            "cles": sorted(cles),
        })

    def _refuser(self, motif, etape, hash_preuve, message):
        self._journaliser("refus", etape, motif, hash_preuve)
        raise PorteRefusee(motif, message)

    # -- porte -----------------------------------------------------------
    def franchir(self, preuve: Preuve, arbre_courant: str, maintenant: int) -> str:
        """Franchit la porte attendue si la preuve est complète et fraîche.

        Retourne le hash de la preuve acceptée. Tout refus lève
        PorteRefusee et laisse l'état strictement inchangé.
        """
        h = preuve.hash
        attendue = self.etape_attendue
        if attendue is None:
            self._refuser("SEQUENCE_TERMINEE", preuve.etape, h,
                          "séquence déjà terminée (Short franchi)")
        if preuve.etape not in ETAPES:
            self._refuser("ETAPE_INCONNUE", preuve.etape, h,
                          f"étape inconnue : {preuve.etape!r}")
        if preuve.etape != attendue:
            motif = ("REJEU_ETAPE" if ETAPES.index(preuve.etape) < len(self._preuves)
                     else "SAUT_ETAPE")
            self._refuser(motif, preuve.etape, h,
                          f"porte attendue {attendue!r}, reçue {preuve.etape!r}")
        if h in self._hashes_vus:
            self._refuser("REJEU_PREUVE", preuve.etape, h,
                          "preuve déjà présentée (même après rollback)")
        if preuve.hash_precedente != self.hash_derniere:
            self._refuser("CHAINE_ROMPUE", preuve.etape, h,
                          "hash_precedente != hash de la preuve précédente")
        for nom, arbre in (("arbre_avant", preuve.arbre_avant),
                           ("arbre_apres", preuve.arbre_apres),
                           ("arbre_courant", arbre_courant)):
            if not _RE_HASH.match(arbre or ""):
                self._refuser("ARBRE_INVALIDE", preuve.etape, h,
                              f"{nom} n'est pas un sha256 hex minuscule")
        if preuve.arbre_avant != self.arbre_attendu or arbre_courant != self.arbre_attendu:
            self._refuser("ARBRE_BOUGE", preuve.etape, h,
                          "arbre courant/avant != arbre après de la preuve précédente")
        if preuve.etape == "gel" and preuve.arbre_apres != preuve.arbre_avant:
            self._refuser("ARBRE_BOUGE", preuve.etape, h,
                          "le gel ne doit pas modifier l'arbre")
        # Fraîcheur : pas du futur, pas expirée, monotone, âge borné.
        if not all(isinstance(t, int) and not isinstance(t, bool)
                   for t in (preuve.emise_a, preuve.expire_a, maintenant)):
            self._refuser("HORODATAGE_INVALIDE", preuve.etape, h,
                          "horodatages entiers logiques exigés")
        if preuve.emise_a > maintenant:
            self._refuser("PREUVE_FUTURE", preuve.etape, h,
                          "preuve émise dans le futur")
        if maintenant > preuve.expire_a or preuve.expire_a - preuve.emise_a > self.age_max \
                or preuve.expire_a < preuve.emise_a:
            self._refuser("PREUVE_PERIMEE", preuve.etape, h,
                          "preuve expirée ou fenêtre de validité invalide/trop longue")
        if self._preuves and preuve.emise_a < self._preuves[-1].emise_a:
            self._refuser("PREUVE_PERIMEE", preuve.etape, h,
                          "émission antérieure à la preuve précédente")
        # Éléments : types bornés, aucun secret, aucun flottant.
        elements = dict(preuve.elements)
        if len(elements) != len(preuve.elements):
            self._refuser("PREUVE_INCOMPLETE", preuve.etape, h, "clés dupliquées")
        for cle, valeur in elements.items():
            if not isinstance(cle, str) or _RE_SECRET.search(cle):
                # Ni valeur, ni nom de clé, ni hash de la preuve (un hash
                # d'élément à faible entropie se brute-force) au journal.
                self._refuser("SECRET_INTERDIT", preuve.etape, None,
                              "clé évoquant un secret refusée, rien journalisé")
            if isinstance(valeur, float) or not isinstance(valeur, (bool, int, str)) \
                    or (isinstance(valeur, str) and len(valeur) > 128):
                self._refuser("ELEMENT_INVALIDE", preuve.etape, h,
                              f"élément {cle!r} : bool/int/str court exigé, flottant refusé")
        for requise in PREUVES_REQUISES[preuve.etape]:
            if requise not in elements:
                self._refuser("PREUVE_INCOMPLETE", preuve.etape, h,
                              f"preuve requise absente : {requise}")
            valeur = elements[requise]
            if requise.startswith("decision_"):
                if not isinstance(valeur, str) or not valeur.strip() \
                        or valeur.strip().lower() == "en_attente":
                    self._refuser("DECISION_MANQUANTE", preuve.etape, h,
                                  f"{requise} non déclarée (en attente = fermé)")
            elif valeur is not True:
                self._refuser("PREUVE_INCOMPLETE", preuve.etape, h,
                              f"preuve requise non vraie : {requise}")
        self._preuves.append(preuve)
        self._hashes_vus.add(h)
        self._journaliser("porte_franchie", preuve.etape, None, h,
                          cles=elements.keys())
        return h

    # -- rollback ----------------------------------------------------------
    def rollback(self, etape: str, hash_preuve: str) -> str:
        """Défait la dernière étape franchie (LIFO strict, hash exact).

        Retourne l'arbre attendu restauré (arbre « avant » de l'étape).
        La preuve défaite reste interdite de rejeu.
        """
        if not self._preuves:
            self._refuser("ROLLBACK_VIDE", etape, hash_preuve,
                          "aucune étape franchie à défaire")
        derniere = self._preuves[-1]
        if etape != derniere.etape:
            self._refuser("ROLLBACK_NON_LIFO", etape, hash_preuve,
                          f"seule la dernière étape {derniere.etape!r} peut être défaite")
        if hash_preuve != derniere.hash:
            self._refuser("ROLLBACK_HASH_INEXACT", etape, hash_preuve,
                          "hash présenté != hash de la preuve à défaire")
        self._preuves.pop()
        self._journaliser("rollback", etape, None, hash_preuve)
        return self.arbre_attendu


def verifier_chaine(preuves, arbre_initial: str) -> bool:
    """Re-vérifie hors machine une chaîne de preuves exportée.

    Ordre exact depuis le gel, liaison par hash, continuité d'arbre,
    éléments requis présents. Toute altération d'un élément change le
    hash et rompt la liaison suivante. Ne vérifie ni fraîcheur ni
    vérité des éléments : c'est un contrôle d'intégrité, pas de réalité.
    """
    if not _RE_HASH.match(arbre_initial or "") or len(preuves) > len(ETAPES):
        return False
    precedent, arbre = GENESE, arbre_initial
    for i, p in enumerate(preuves):
        if p.etape != ETAPES[i] or p.hash_precedente != precedent \
                or p.arbre_avant != arbre:
            return False
        elements = dict(p.elements)
        for r in PREUVES_REQUISES[p.etape]:
            if r not in elements:
                return False
            v = elements[r]
            if r.startswith("decision_"):
                if not isinstance(v, str) or not v.strip() \
                        or v.strip().lower() == "en_attente":
                    return False
            elif v is not True:
                return False
        precedent, arbre = p.hash, p.arbre_apres
    return True
