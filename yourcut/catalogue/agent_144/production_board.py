"""Agent 144 — logique pure (non branchée) : tableau de bord et gestion
des productions, idées, scripts, storyboards, scènes, plans, personnages
(ids 1259-1267, domaine 29).

État réel du dépôt, sans survente :
- Tableau de bord : grille web lecture seule sur données démo statiques
  (yourcut/web/demo-projects.json, app.js filterProjects) + lecture MCP
  yourcut.project_list/project_get (yourcut/core/read_tools.py). Aucune
  agrégation réelle branchée à l'UI, aucun statut de production dans le
  bundle (yourcut/core/bundle.py new_project : pas de champ status).
- Scènes : moteur de détection codé (yourcut/engines/scenes/, PySceneDetect
  sidecar + repli ffmpeg) — ce n'est pas une gestion éditoriale de scènes.
- Plans : clips de timeline lisibles (read_tools timeline_get) — pas
  d'entité « plan » éditoriale.
- Idées, scripts, storyboards, personnages : aucune entité dans yourcut/
  (grep hors catalogue) ; storyboard seulement en docs d'audit/parité.

Ce module est la spécification fermée à brancher : énumérations closes,
fail-closed sur statut/transition/référence inconnus, aucune publication.
QA (skill in-this-town-qa-video) : une production ne passe « terminee »
qu'avec visionnage intégral prouvé, audio présent, aucun plan noir
involontaire, format vérifié ; le non-vérifié reste listé, jamais masqué.
Style UI visé (skill quantum-royal-glass-style) : bleu royal translucide
#1D4ED8 clair / #3B82F6 sombre, WCAG AA+, aucune mascotte ni néon.
"""
from __future__ import annotations

PRODUCTION_STATUSES = ("idee", "en_cours", "terminee", "archivee")
# Transitions autorisées ; terminee exige la porte QA (voir ci-dessous),
# archivee est terminale sauf réouverture explicite vers en_cours.
TRANSITIONS = {
    "idee": ("en_cours", "archivee"),
    "en_cours": ("terminee", "archivee"),
    "terminee": ("en_cours", "archivee"),
    "archivee": ("en_cours",),
}
ENTITY_KINDS = ("idee", "script", "storyboard", "scene", "plan", "personnage")
QA_REQUIRED = ("visionnage_integral", "audio_present",
               "aucun_plan_noir_involontaire", "format_verifie")


def _check_status(status):
    if status not in PRODUCTION_STATUSES:
        raise ValueError(f"statut inconnu: {status!r} (fail-closed)")
    return status


def validate_transition(current, target, qa=None):
    """Valide un changement de statut de production.

    qa : dict de preuves booléennes ; obligatoire et complet pour
    passer à « terminee » (skill QA : regarder la vidéo entière,
    pas seulement des captures). Retourne le statut cible.
    """
    _check_status(current)
    _check_status(target)
    if target not in TRANSITIONS[current]:
        raise ValueError(f"transition interdite: {current} -> {target}")
    if target == "terminee":
        qa = qa or {}
        missing = [k for k in QA_REQUIRED if qa.get(k) is not True]
        if missing:
            raise ValueError(
                "porte QA incomplète, non-vérifié: " + ", ".join(missing))
    return target


def dashboard(productions):
    """Agrège le tableau de bord (1259) depuis des productions typées.

    productions : itérable de dicts {id, titre, statut, entites?}.
    Fail-closed : id dupliqué ou statut inconnu = erreur, jamais ignoré.
    """
    counts = {s: 0 for s in PRODUCTION_STATUSES}
    entity_counts = {k: 0 for k in ENTITY_KINDS}
    seen = set()
    for prod in productions or []:
        pid = prod.get("id")
        if not pid or pid in seen:
            raise ValueError(f"id de production invalide/dupliqué: {pid!r}")
        seen.add(pid)
        counts[_check_status(prod.get("statut"))] += 1
        for kind, items in (prod.get("entites") or {}).items():
            if kind not in ENTITY_KINDS:
                raise ValueError(f"entité inconnue: {kind!r} (fail-closed)")
            entity_counts[kind] += len(items or [])
    return {
        "total": len(seen),
        "par_statut": counts,
        "en_cours": counts["en_cours"],
        "terminees": counts["terminee"],
        "entites": entity_counts,
        "style": {"accent_clair": "#1D4ED8", "accent_sombre": "#3B82F6",
                  "glass": True, "wcag": "AA+"},
    }


def filter_productions(productions, statut):
    """Liste les productions d'un statut (1260 en cours / 1261 terminées)."""
    _check_status(statut)
    out = []
    for prod in productions or []:
        _check_status(prod.get("statut"))
        if prod["statut"] == statut:
            out.append(prod)
    return out


def validate_hierarchy(entites):
    """Valide la hiérarchie éditoriale d'une production (1262-1267).

    entites : dict kind -> liste de dicts avec id ; un storyboard
    référence scene_id/plan_id/personnage_ids, un plan référence
    scene_id et personnage_ids, une scène référence script_id.
    Toute référence pendante = erreur (fail-closed). Les plans d'une
    même scène, s'ils portent debut_s/fin_s, ne doivent pas se chevaucher.
    Retourne les compteurs par entité.
    """
    entites = entites or {}
    for kind in entites:
        if kind not in ENTITY_KINDS:
            raise ValueError(f"entité inconnue: {kind!r} (fail-closed)")
    ids = {}
    for kind in ENTITY_KINDS:
        items = entites.get(kind) or []
        kind_ids = [it.get("id") for it in items]
        if any(not i for i in kind_ids) or len(set(kind_ids)) != len(kind_ids):
            raise ValueError(f"ids {kind} invalides/dupliqués")
        ids[kind] = set(kind_ids)

    def ref(kind, value, owner):
        if value is not None and value not in ids[kind]:
            raise ValueError(f"{owner}: référence {kind} pendante {value!r}")

    for scene in entites.get("scene") or []:
        ref("script", scene.get("script_id"), f"scene {scene['id']}")
    plans_par_scene = {}
    for plan in entites.get("plan") or []:
        ref("scene", plan.get("scene_id"), f"plan {plan['id']}")
        for pid in plan.get("personnage_ids") or []:
            ref("personnage", pid, f"plan {plan['id']}")
        debut, fin = plan.get("debut_s"), plan.get("fin_s")
        if (debut is None) != (fin is None):
            raise ValueError(f"plan {plan['id']}: debut_s/fin_s incomplets")
        if debut is not None:
            if not (0 <= debut < fin):
                raise ValueError(f"plan {plan['id']}: bornes invalides")
            plans_par_scene.setdefault(plan.get("scene_id"), []).append(
                (debut, fin, plan["id"]))
    for scene_id, spans in plans_par_scene.items():
        spans.sort()
        for (_, fin, pid), (debut2, _, pid2) in zip(spans, spans[1:]):
            if debut2 < fin:
                raise ValueError(
                    f"plans chevauchants scène {scene_id}: {pid}/{pid2}")
    for board in entites.get("storyboard") or []:
        ref("scene", board.get("scene_id"), f"storyboard {board['id']}")
        ref("plan", board.get("plan_id"), f"storyboard {board['id']}")
        for pid in board.get("personnage_ids") or []:
            ref("personnage", pid, f"storyboard {board['id']}")
    return {kind: len(ids[kind]) for kind in ENTITY_KINDS}
