"""Simulateur dry-run de la correction des statuts ``disponible_prouvee_ia``.

Source normative : ``docs/catalogue/plan-correction-statuts.md`` (23 -> 16 :
7 rétrogradations + 2 renommages ``ai_tool``), verdicts de
``docs/catalogue/qa-prouvees-ia.md``. Voir
``docs/catalogue/statuts-correction-sim.md``.

Logique pure, aucune E/S : l'appelant fournit les textes JSON bruts des
rapports agents (``{nom: texte}``) et, en option, le texte de
``slices-150.json``. Le simulateur retourne les textes corrigés **en
mémoire seulement** — il ne peut ni écrire un JSON, ni régénérer
``MATRICE-1320.md``. Appliquer le lot reste la décision du coordinateur.

Fail-closed (plan §2.2) : si un ``status``/``ai_tool`` ciblé ne vaut plus
exactement la valeur « avant » du plan (arbre en mouvement, lot déjà
appliqué, doublon, fichier inattendu…), la simulation refuse en bloc :
``ok=False``, aucun texte corrigé, toutes les erreurs nommées. On ne
simule jamais par-dessus un état inconnu.

Préservation du format (plan §2.3) : les 6 fichiers touchés sont
resérialisés en ``indent=2``, ``ensure_ascii=False``, avec présence/absence
du saut de ligne final d'origine — format vérifié byte-pour-byte identique
à l'original sur les 6 fichiers réels avant correction. Les autres
fichiers sont rendus tels quels (même objet texte). Le diff simulé ne
contient donc que les lignes des champs corrigés.

Golden matrice : si les tranches sont fournies, le builder v2
(``yourcut.catalogue.matrix_builder_v2``) est appelé en mémoire avant et
après correction, avec renommage canonique ``agent-NNN.json`` en mémoire
seulement (les 20 noms non paddés actuels, plan §0.4 / matrix-builder-v2).
Le Markdown « après » est le golden attendu du lot ; son SHA256 est
rapporté, jamais écrit sur disque ici.

Rollback : :func:`rollback` rend les textes d'origine exacts, et
:func:`appliquer_inverse` prouve qu'on peut aussi revenir en arrière en
réappliquant les valeurs « avant » du diff sur les textes corrigés
(byte-pour-byte sur les 6 fichiers, au format ci-dessus).
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from typing import Mapping, Optional

from yourcut.catalogue.matrix_builder_v2 import construire_matrice

STATUT_PROUVEE = "disponible_prouvee_ia"

# Les 16 ids qui restent en disponible_prouvee_ia après le lot (plan §1).
IDS_PROUVEES_APRES = (1, 2, 11, 25, 31, 35, 74, 88, 116, 121, 135, 136, 137, 138, 139, 585)

# Totaux attendus du catalogue réel après le lot (plan §1/§4.1).
TOTAUX_APRES = {
    "disponible_prouvee_ia": 16,
    "codee_non_prouvee": 854,
    "a_creer": 316,
    "materiel_cloud_licence": 52,
    "moteur_separe": 82,
}
TOTAUX_AVANT = {
    "disponible_prouvee_ia": 23,
    "codee_non_prouvee": 850,
    "a_creer": 316,
    "materiel_cloud_licence": 52,
    "moteur_separe": 79,
}

_SUFFIXE_EXPORT = (
    " ; QA 2026-12-21 (qa-prouvees-ia.md) : rétrogradé moteur_separe, "
    "outil d'export IA inexistant, render_create _NOT_WIRED"
)


@dataclass(frozen=True)
class Correction:
    """Une des 9 corrections du plan §3, valeurs « avant » gelées."""

    id: int
    fichier: str
    genre: str  # "retrogradation" | "renommage"
    status_avant: str
    status_apres: Optional[str]  # None = statut inchangé (renommages)
    ai_tool_avant: str
    ai_tool_apres: Optional[str]  # None = ai_tool inchangé (id 819)
    evidence_suffixe: Optional[str]  # None = evidence inchangée (ids 2, 74)
    next_action_apres: str


CORRECTIONS = (
    # §3.3 renommage — id 2, statut inchangé.
    Correction(
        id=2,
        fichier="agent-001.json",
        genre="renommage",
        status_avant=STATUT_PROUVEE,
        status_apres=None,
        ai_tool_avant="yourcut.project_open (alias propose de yourcut.project_get)",
        ai_tool_apres="yourcut.project_get",
        evidence_suffixe=None,
        next_action_apres="QA UI ouverture (lecture IA prouvée via project_get/project_list)",
    ),
    # §3.1 rétrogradations -> codee_non_prouvee.
    Correction(
        id=73,
        fichier="agent-009.json",
        genre="retrogradation",
        status_avant=STATUT_PROUVEE,
        status_apres="codee_non_prouvee",
        ai_tool_avant="yourcut.asset_probe",
        ai_tool_apres="yourcut.asset_probe (lecture stockée ; détection non branchée)",
        evidence_suffixe=(
            " ; QA 2026-12-21 (qa-prouvees-ia.md) : rétrogradé, aucune détection "
            "déclenchable par l'IA sur fichier nouveau (asset_import _NOT_WIRED, "
            "asset_probe relit le stocké)"
        ),
        next_action_apres=(
            "Brancher l'import/sniff en MCP (asset_import hors _NOT_WIRED) + test IA "
            "sur fichier à extension trompeuse, alors re-promouvoir"
        ),
    ),
    # §3.3 renommage — id 74, statut inchangé.
    Correction(
        id=74,
        fichier="agent-009.json",
        genre="renommage",
        status_avant=STATUT_PROUVEE,
        status_apres=None,
        ai_tool_avant="yourcut.media_missing_report",
        ai_tool_apres="yourcut.qa_report",
        evidence_suffixe=None,
        next_action_apres=(
            "Optionnel : rapport dédié media_missing_report si l'IA doit éviter "
            "qa_report complet (statut tenu par qa_report)"
        ),
    ),
    Correction(
        id=528,
        fichier="agent-060.json",
        genre="retrogradation",
        status_avant=STATUT_PROUVEE,
        status_apres="codee_non_prouvee",
        ai_tool_avant="yourcut.audio.normalize",
        ai_tool_apres="yourcut.audio.normalize (proposé, inexistant)",
        evidence_suffixe=(
            " ; QA 2026-12-21 : rétrogradé, yourcut.audio.normalize inexistant, "
            "aucun outil IA branché"
        ),
        next_action_apres=(
            "Brancher un outil IA de normalisation (preset fermé + approbation) + "
            "test bout en bout sur asset réel mesuré avant/après, alors re-promouvoir"
        ),
    ),
    Correction(
        id=553,
        fichier="agent-63.json",
        genre="retrogradation",
        status_avant=STATUT_PROUVEE,
        status_apres="codee_non_prouvee",
        ai_tool_avant="yourcut.qa_report (existant); yourcut.audio_loudness_read (propose temps reel)",
        ai_tool_apres="yourcut.audio_loudness_read (proposé, inexistant)",
        evidence_suffixe=(
            " ; QA 2026-12-21 : rétrogradé, qa_report ne mesure pas, "
            "analyze.py non branché MCP"
        ),
        next_action_apres=(
            "Brancher qa/analyze.py derrière un outil IA + test mesurant un LUFS "
            "via cet outil, alors re-promouvoir"
        ),
    ),
    # §3.2 rétrogradations -> moteur_separe (fichier unique agent-88.json).
    Correction(
        id=771,
        fichier="agent-88.json",
        genre="retrogradation",
        status_avant=STATUT_PROUVEE,
        status_apres="moteur_separe",
        ai_tool_avant="yourcut.export_h264",
        ai_tool_apres="yourcut.export_h264 (proposé, inexistant)",
        evidence_suffixe=_SUFFIXE_EXPORT,
        next_action_apres=(
            "Brancher render/export en MCP (preset fermé libx264 + approbation) + "
            "encodage prouvé via l'outil, ffprobe à l'appui, alors re-promouvoir"
        ),
    ),
    Correction(
        id=772,
        fichier="agent-88.json",
        genre="retrogradation",
        status_avant=STATUT_PROUVEE,
        status_apres="moteur_separe",
        ai_tool_avant="yourcut.export_hevc",
        ai_tool_apres="yourcut.export_hevc (proposé, inexistant)",
        evidence_suffixe=_SUFFIXE_EXPORT,
        next_action_apres=(
            "Brancher render/export en MCP (preset fermé libx265/hvc1 + approbation) + "
            "encodage prouvé via l'outil, ffprobe à l'appui, alors re-promouvoir ; "
            "note brevets HEVC dans l'UI d'export"
        ),
    ),
    Correction(
        id=773,
        fichier="agent-88.json",
        genre="retrogradation",
        status_avant=STATUT_PROUVEE,
        status_apres="moteur_separe",
        ai_tool_avant="yourcut.export_av1",
        ai_tool_apres="yourcut.export_av1 (proposé, inexistant)",
        evidence_suffixe=_SUFFIXE_EXPORT,
        next_action_apres=(
            "Brancher render/export en MCP (preset fermé libsvtav1 + approbation) + "
            "encodage prouvé via l'outil, ffprobe à l'appui, alors re-promouvoir ; "
            "mesurer temps d'encodage long format, proposer preset rapide par défaut "
            "sur mobile"
        ),
    ),
    Correction(
        id=819,
        fichier="agent-094.json",
        genre="retrogradation",
        status_avant=STATUT_PROUVEE,
        status_apres="codee_non_prouvee",
        ai_tool_avant="yourcut.project_create (width=1920,height=1080)",
        ai_tool_apres=None,
        evidence_suffixe=" ; QA 2026-12-21 : rétrogradé, aucun appel IA 1920x1080 asserté",
        next_action_apres=(
            "Test trivial : project_create(width=1920,height=1080) via MCP + "
            "project_get assertant settings 16:9, alors re-promouvoir"
        ),
    ),
)

FICHIERS_TOUCHES = tuple(sorted({c.fichier for c in CORRECTIONS}))
_RE_NOM_AGENT = re.compile(r"^agent-(\d+)\.json$")


@dataclass(frozen=True)
class ErreurSimulation:
    code: str
    message: str
    fichier: Optional[str] = None
    id: Optional[int] = None
    champ: Optional[str] = None

    def vers_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "fichier": self.fichier,
            "id": self.id,
            "champ": self.champ,
        }


@dataclass(frozen=True)
class Changement:
    fichier: str
    id: int
    champ: str
    avant: str
    apres: str

    def vers_dict(self) -> dict:
        return {
            "fichier": self.fichier,
            "id": self.id,
            "champ": self.champ,
            "avant": self.avant,
            "apres": self.apres,
        }


@dataclass(frozen=True)
class GoldenMatrice:
    """Résumé du Markdown builder v2 (le texte complet reste en mémoire)."""

    markdown: str
    sha256: str
    octets: int
    lignes: int
    statuts: dict

    def resume(self) -> dict:
        return {
            "sha256": self.sha256,
            "octets": self.octets,
            "lignes": self.lignes,
            "statuts": {k: self.statuts[k] for k in sorted(self.statuts)},
        }


@dataclass(frozen=True)
class ResultatSimulation:
    ok: bool
    erreurs: tuple
    # Textes corrigés (tous les fichiers ; seuls les 6 touchés diffèrent).
    # None si refus : jamais de correction partielle.
    fichiers_corriges: Optional[dict]
    fichiers_originaux: dict
    changements: tuple
    diff_unifie: str  # diff simulé des 6 JSON, "" si refus
    totaux_avant: dict
    totaux_apres: dict
    ids_prouvees_avant: tuple
    ids_prouvees_apres: tuple
    golden_avant: Optional[GoldenMatrice]
    golden_apres: Optional[GoldenMatrice]

    def resume(self) -> dict:
        """Dict sérialisable JSON, déterministe (sans les textes complets)."""
        return {
            "ok": self.ok,
            "erreurs": [e.vers_dict() for e in self.erreurs],
            "fichiers_touches": list(FICHIERS_TOUCHES) if self.ok else [],
            "nb_changements": len(self.changements),
            "changements": [c.vers_dict() for c in self.changements],
            "totaux_avant": {k: self.totaux_avant[k] for k in sorted(self.totaux_avant)},
            "totaux_apres": {k: self.totaux_apres[k] for k in sorted(self.totaux_apres)},
            "ids_prouvees_avant": list(self.ids_prouvees_avant),
            "ids_prouvees_apres": list(self.ids_prouvees_apres),
            "golden_avant": self.golden_avant.resume() if self.golden_avant else None,
            "golden_apres": self.golden_apres.resume() if self.golden_apres else None,
            "sha256_originaux": {
                nom: _sha256(texte)
                for nom, texte in sorted(self.fichiers_originaux.items())
                if nom in FICHIERS_TOUCHES
            },
            "sha256_corriges": (
                {
                    nom: _sha256(self.fichiers_corriges[nom])
                    for nom in FICHIERS_TOUCHES
                }
                if self.fichiers_corriges is not None
                else None
            ),
        }


def _sha256(texte: str) -> str:
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def _serialiser(lignes: list, texte_original: str) -> str:
    """Resérialise au format d'origine des rapports (voir docstring)."""
    texte = json.dumps(lignes, ensure_ascii=False, indent=2)
    if texte_original.endswith("\n"):
        texte += "\n"
    return texte


def _nom_canonique(nom: str) -> Optional[str]:
    m = _RE_NOM_AGENT.match(nom)
    if not m:
        return None
    return f"agent-{int(m.group(1)):03d}.json"


def _golden(fichiers: Mapping, tranches_texte: str, erreurs: list, etiquette: str):
    """Builder v2 en mémoire, renommage canonique en mémoire seulement."""
    canoniques = {}
    for nom, texte in fichiers.items():
        canonique = _nom_canonique(nom)
        if canonique is None:
            erreurs.append(
                ErreurSimulation(
                    "nom_invalide",
                    f"{etiquette} : nom de rapport non reconnu {nom!r}",
                    fichier=nom,
                )
            )
            continue
        if canonique in canoniques:
            erreurs.append(
                ErreurSimulation(
                    "collision_renommage",
                    f"{etiquette} : {nom!r} entre en collision avec un autre "
                    f"fichier après renommage canonique {canonique!r}",
                    fichier=nom,
                )
            )
            continue
        canoniques[canonique] = texte
    if erreurs:
        return None
    resultat = construire_matrice(canoniques, tranches_texte)
    if not resultat.ok or resultat.markdown is None:
        for e in resultat.erreurs:
            erreurs.append(
                ErreurSimulation(
                    "builder_v2_" + e.code,
                    f"{etiquette} : {e.message}",
                    fichier=e.fichier,
                    id=e.id,
                    champ=e.champ,
                )
            )
        return None
    markdown = resultat.markdown
    return GoldenMatrice(
        markdown=markdown,
        sha256=_sha256(markdown),
        octets=len(markdown.encode("utf-8")),
        lignes=markdown.count("\n") + (0 if markdown.endswith("\n") else 1),
        statuts=dict(resultat.statuts),
    )


def simuler_correction(
    fichiers: Mapping,
    tranches_texte: Optional[str] = None,
    *,
    totaux_apres_attendus: Optional[Mapping] = TOTAUX_APRES,
    ids_prouvees_apres_attendus: Optional[tuple] = IDS_PROUVEES_APRES,
) -> ResultatSimulation:
    """Simule le lot complet en mémoire ; refuse en bloc au moindre écart.

    ``fichiers`` : ``{nom: texte JSON brut}`` de tous les rapports agents.
    ``tranches_texte`` : texte de ``slices-150.json`` ; si fourni, le
    golden builder v2 avant/après est calculé et doit réussir.
    Les attendus par défaut sont ceux du catalogue réel (plan §1) ; les
    fixtures synthétiques passent ``None`` ou leurs propres attendus.
    """
    erreurs: list = []
    originaux = dict(fichiers) if isinstance(fichiers, Mapping) else {}
    if not isinstance(fichiers, Mapping) or not originaux:
        erreurs.append(
            ErreurSimulation("entree_invalide", "fichiers : mapping non vide attendu")
        )
        return _refus(erreurs, originaux)

    # Parsing de tous les rapports (comptage par parsing, jamais par grep).
    lignes_par_fichier: dict = {}
    for nom in sorted(originaux):
        texte = originaux[nom]
        if not isinstance(texte, str):
            erreurs.append(
                ErreurSimulation("texte_invalide", f"{nom} : texte str attendu", fichier=nom)
            )
            continue
        try:
            lignes = json.loads(texte)
        except (ValueError, RecursionError) as exc:
            erreurs.append(
                ErreurSimulation("json_invalide", f"{nom} : {exc}", fichier=nom)
            )
            continue
        if not isinstance(lignes, list) or not all(isinstance(x, dict) for x in lignes):
            erreurs.append(
                ErreurSimulation(
                    "forme_invalide", f"{nom} : liste d'objets attendue", fichier=nom
                )
            )
            continue
        lignes_par_fichier[nom] = lignes
    if erreurs:
        return _refus(erreurs, originaux)

    # Localisation des 9 cibles + préconditions « avant » du plan §2.2.
    occurrences: dict = {}
    for nom, lignes in lignes_par_fichier.items():
        for ligne in lignes:
            if type(ligne.get("id")) is int:
                occurrences.setdefault(ligne["id"], []).append((nom, ligne))
    for correction in CORRECTIONS:
        trouvees = occurrences.get(correction.id, [])
        if len(trouvees) != 1:
            erreurs.append(
                ErreurSimulation(
                    "cible_absente_ou_double",
                    f"id {correction.id} : {len(trouvees)} occurrence(s), 1 attendue",
                    fichier=correction.fichier,
                    id=correction.id,
                )
            )
            continue
        nom, ligne = trouvees[0]
        if nom != correction.fichier:
            erreurs.append(
                ErreurSimulation(
                    "fichier_inattendu",
                    f"id {correction.id} dans {nom}, plan attend {correction.fichier}",
                    fichier=nom,
                    id=correction.id,
                )
            )
        if ligne.get("status") != correction.status_avant:
            erreurs.append(
                ErreurSimulation(
                    "status_avant_inattendu",
                    f"id {correction.id} : status {ligne.get('status')!r}, plan attend "
                    f"{correction.status_avant!r} — s'arrêter et re-valider (plan §2.2)",
                    fichier=nom,
                    id=correction.id,
                    champ="status",
                )
            )
        if ligne.get("ai_tool") != correction.ai_tool_avant:
            erreurs.append(
                ErreurSimulation(
                    "ai_tool_avant_inattendu",
                    f"id {correction.id} : ai_tool {ligne.get('ai_tool')!r}, plan attend "
                    f"{correction.ai_tool_avant!r} — s'arrêter et re-valider (plan §2.2)",
                    fichier=nom,
                    id=correction.id,
                    champ="ai_tool",
                )
            )
        for champ in ("evidence", "next_action"):
            if not isinstance(ligne.get(champ), str) or not ligne[champ]:
                erreurs.append(
                    ErreurSimulation(
                        "champ_invalide",
                        f"id {correction.id} : {champ} texte non vide attendu",
                        fichier=nom,
                        id=correction.id,
                        champ=champ,
                    )
                )
    if erreurs:
        return _refus(erreurs, originaux, lignes_par_fichier)

    # Application en mémoire, par id, champs du plan §3 uniquement.
    changements: list = []
    corrigees = {nom: [dict(ligne) for ligne in lignes] for nom, lignes in lignes_par_fichier.items()}
    par_id = {
        ligne["id"]: (nom, ligne)
        for nom, lignes in corrigees.items()
        for ligne in lignes
        if type(ligne.get("id")) is int
    }
    for correction in CORRECTIONS:
        nom, ligne = par_id[correction.id]

        def _changer(champ: str, apres: str) -> None:
            avant = ligne[champ]
            if avant != apres:
                ligne[champ] = apres
                changements.append(Changement(nom, correction.id, champ, avant, apres))

        if correction.status_apres is not None:
            _changer("status", correction.status_apres)
        if correction.ai_tool_apres is not None:
            _changer("ai_tool", correction.ai_tool_apres)
        if correction.evidence_suffixe is not None:
            _changer("evidence", ligne["evidence"] + correction.evidence_suffixe)
        _changer("next_action", correction.next_action_apres)
    changements.sort(key=lambda c: (c.fichier, c.id, c.champ))

    fichiers_corriges = dict(originaux)
    for nom in FICHIERS_TOUCHES:
        fichiers_corriges[nom] = _serialiser(corrigees[nom], originaux[nom])

    # Garde-fous : seuls les 6 fichiers diffèrent ; aucun autre champ bougé.
    for nom in originaux:
        if nom not in FICHIERS_TOUCHES and fichiers_corriges[nom] is not originaux[nom]:
            erreurs.append(
                ErreurSimulation("fichier_hors_lot", f"{nom} modifié hors lot", fichier=nom)
            )
    champs_autorises = {(c.fichier, c.id, champ) for c in CORRECTIONS for champ in ("status", "ai_tool", "evidence", "next_action")}
    for changement in changements:
        if (changement.fichier, changement.id, changement.champ) not in champs_autorises:
            erreurs.append(
                ErreurSimulation(
                    "changement_hors_plan",
                    f"{changement.fichier} id {changement.id} champ {changement.champ}",
                    fichier=changement.fichier,
                    id=changement.id,
                    champ=changement.champ,
                )
            )

    totaux_avant, ids_avant = _compter(lignes_par_fichier)
    totaux_apres, ids_apres = _compter(corrigees)
    if totaux_apres_attendus is not None and totaux_apres != dict(totaux_apres_attendus):
        erreurs.append(
            ErreurSimulation(
                "totaux_apres_inattendus",
                f"totaux après {totaux_apres}, attendus {dict(totaux_apres_attendus)}",
            )
        )
    if ids_prouvees_apres_attendus is not None and ids_apres != tuple(ids_prouvees_apres_attendus):
        erreurs.append(
            ErreurSimulation(
                "ids_prouvees_apres_inattendus",
                f"ids prouvées après {list(ids_apres)}, attendus "
                f"{list(ids_prouvees_apres_attendus)}",
            )
        )

    golden_avant = golden_apres = None
    if tranches_texte is not None and not erreurs:
        golden_avant = _golden(originaux, tranches_texte, erreurs, "golden avant")
        if not erreurs:
            golden_apres = _golden(fichiers_corriges, tranches_texte, erreurs, "golden après")
        if golden_apres is not None and totaux_apres_attendus is not None:
            if golden_apres.statuts != dict(totaux_apres_attendus):
                erreurs.append(
                    ErreurSimulation(
                        "golden_statuts_inattendus",
                        f"statuts golden après {golden_apres.statuts}, attendus "
                        f"{dict(totaux_apres_attendus)}",
                    )
                )

    if erreurs:
        return _refus(erreurs, originaux, lignes_par_fichier)

    diff = "".join(
        "".join(
            difflib.unified_diff(
                originaux[nom].splitlines(keepends=True),
                fichiers_corriges[nom].splitlines(keepends=True),
                fromfile=f"a/docs/catalogue/agents/{nom}",
                tofile=f"b/docs/catalogue/agents/{nom}",
            )
        )
        for nom in FICHIERS_TOUCHES
    )
    return ResultatSimulation(
        ok=True,
        erreurs=(),
        fichiers_corriges=fichiers_corriges,
        fichiers_originaux=originaux,
        changements=tuple(changements),
        diff_unifie=diff,
        totaux_avant=totaux_avant,
        totaux_apres=totaux_apres,
        ids_prouvees_avant=ids_avant,
        ids_prouvees_apres=ids_apres,
        golden_avant=golden_avant,
        golden_apres=golden_apres,
    )


def _compter(lignes_par_fichier: Mapping):
    compteur: Counter = Counter()
    ids_prouvees = []
    for lignes in lignes_par_fichier.values():
        for ligne in lignes:
            compteur[ligne.get("status")] += 1
            if ligne.get("status") == STATUT_PROUVEE and type(ligne.get("id")) is int:
                ids_prouvees.append(ligne["id"])
    return dict(compteur), tuple(sorted(ids_prouvees))


def _refus(erreurs, originaux, lignes_par_fichier=None) -> ResultatSimulation:
    totaux, ids = _compter(lignes_par_fichier) if lignes_par_fichier else ({}, ())
    return ResultatSimulation(
        ok=False,
        erreurs=tuple(sorted(erreurs, key=lambda e: (e.fichier or "", e.id or -1, e.code, e.message))),
        fichiers_corriges=None,
        fichiers_originaux=dict(originaux),
        changements=(),
        diff_unifie="",
        totaux_avant=totaux,
        totaux_apres={},
        ids_prouvees_avant=ids,
        ids_prouvees_apres=(),
        golden_avant=None,
        golden_apres=None,
    )


def rollback(resultat: ResultatSimulation) -> dict:
    """Rollback du dry-run : rend les textes d'origine, byte-pour-byte.

    Rien n'ayant été écrit, c'est aussi la preuve que la simulation est
    sans effet de bord : l'état « après rollback » est l'état d'entrée.
    """
    return dict(resultat.fichiers_originaux)


def appliquer_inverse(resultat: ResultatSimulation) -> dict:
    """Revenir en arrière depuis les textes corrigés, via le diff seul.

    Réapplique chaque valeur « avant » par (fichier, id, champ) puis
    resérialise au format d'origine. Sur le catalogue réel, le résultat
    est byte-pour-byte égal aux originaux (prouvé par les tests) : le lot
    est donc réversible sans snapshot, comme l'exige le plan §5.4.
    Lève ``ValueError`` si la simulation a refusé (rien à inverser).
    """
    if not resultat.ok or resultat.fichiers_corriges is None:
        raise ValueError("simulation refusée : aucun rollback inverse à appliquer")
    restaures = dict(resultat.fichiers_corriges)
    for nom in FICHIERS_TOUCHES:
        lignes = json.loads(restaures[nom])
        par_id = {ligne["id"]: ligne for ligne in lignes if type(ligne.get("id")) is int}
        for changement in resultat.changements:
            if changement.fichier == nom:
                par_id[changement.id][changement.champ] = changement.avant
        restaures[nom] = _serialiser(lignes, resultat.fichiers_originaux[nom])
    return restaures
