#!/usr/bin/env python3
"""Recomptage honnête de la matrice 1323 (lecture seule).

Croise MATRICE-1320.md (lignes + en-tête Totaux) avec les sources
agents/agent-*.json (même ordre de chargement que build_matrix.py :
glob trié, dernière occurrence d'un id gagne), détecte les lignes
`disponible_prouvee_ia` auto-contradictoires. Décision D1 tranchée par
Nlox le 2026-12-23 : 22:49 CET « 555, le plus strict » (annexe 14 +
compositing geq 5 requalifiées codee_non_prouvee) et 22:50 CET « 1323,
avec les 3 Lottie ajoutées » (1321/1322 codee_non_prouvee, 1323 a_creer,
aucune promue). Matrice honnête : 555/1323, harnais local, promotion
seulement après déploiement + retest Claude indépendant. Groupes
historiques détectés :

- groupe 23  : déclencheurs A (« avant tout statut disponible_prouvee_ia »),
               B (« alors disponible_prouvee_ia ») dans la prochaine action,
               C (« _NOT_WIRED ») dans la preuve — requalification technique L5 ;
- annexe 14  : « puis disponible_prouvee_ia » / « avant disponible_prouvee_ia »
               (même motif, décision D1) ;
- compositing 5 : ids 321/322/323/328/329 promus sur motifs geq mono-clip
               (agent-14 cycle 2, décision D1).

La détection se fait sur les cellules MD affichées (preuve/prochaine action
tronquées à l'affichage), comme l'audit agent-05 cycle 2. Une détection sur
le texte JSON complet est aussi rapportée à titre d'information.

Sortie JSON sur stdout. Code retour 0 si MD et JSON sont réconciliés
(mêmes statuts par id, en-tête = lignes), 2 sinon. N'écrit rien.
"""
import collections
import json
import pathlib
import re
import sys

CAT = pathlib.Path(__file__).resolve().parent
PROUVEE = "disponible_prouvee_ia"
CODEE = "codee_non_prouvee"
COMPOSITING = [321, 322, 323, 328, 329]


def charger_json():
    entries, source, doublons = {}, {}, []
    for p in sorted((CAT / "agents").glob("agent-*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        rows = data if isinstance(data, list) else data.get(
            "features", data.get("entries", []))
        for r in rows:
            fid = int(r["id"])
            if fid in entries:
                doublons.append({"id": fid, "ecrase": source[fid],
                                 "gagne": p.name})
            entries[fid] = r
            source[fid] = p.name
    return entries, source, doublons


def charger_md():
    lignes, totaux_entete = {}, {}
    for ln in (CAT / "MATRICE-1320.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^- (\w+) : (\d+)$", ln)
        if m:
            totaux_entete[m.group(1)] = int(m.group(2))
            continue
        if re.match(r"^\| \d+ \|", ln):
            c = [x.strip() for x in ln.split("|")]
            # c = ['', id, fonctionnalité, statut, outil, preuve, action, agent, '']
            lignes[int(c[1])] = {"statut": c[3], "outil": c[4],
                                 "preuve": c[5], "prochaine_action": c[6]}
    return lignes, totaux_entete


def groupes(rows):
    """rows: id -> dict(statut, preuve, prochaine_action)."""
    g = {"A_avant_tout_statut": [], "B_alors_disponible": [],
         "C_preuve_NOT_WIRED": [], "D_annexe_puis_ou_avant": []}
    for fid in sorted(rows):
        r = rows[fid]
        if r["statut"] != PROUVEE:
            continue
        act, preuve = r["prochaine_action"], r["preuve"]
        if "avant tout statut disponible_prouvee_ia" in act:
            g["A_avant_tout_statut"].append(fid)
        elif "alors disponible_prouvee_ia" in act:
            g["B_alors_disponible"].append(fid)
        elif "_NOT_WIRED" in preuve:
            g["C_preuve_NOT_WIRED"].append(fid)
        elif ("puis disponible_prouvee_ia" in act
              or "avant disponible_prouvee_ia" in act):
            g["D_annexe_puis_ou_avant"].append(fid)
    return g


def main():
    entries, source, doublons = charger_json()
    md, entete = charger_md()
    comptes_md = dict(sorted(collections.Counter(
        r["statut"] for r in md.values()).items()))
    comptes_json = dict(sorted(collections.Counter(
        str(r.get("status", "inconnu")) for r in entries.values()).items()))
    divergences = sorted(
        fid for fid in md
        if fid not in entries or md[fid]["statut"] != entries[fid].get("status"))
    g_md = groupes(md)
    g_json = groupes({fid: {"statut": str(r.get("status", "")),
                            "preuve": str(r.get("evidence", "")),
                            "prochaine_action": str(r.get("next_action", ""))}
                      for fid, r in entries.items()})
    ids23 = sorted(g_md["A_avant_tout_statut"] + g_md["B_alors_disponible"]
                   + g_md["C_preuve_NOT_WIRED"])
    annexe = g_md["D_annexe_puis_ou_avant"]
    compositing = [i for i in COMPOSITING
                   if md.get(i, {}).get("statut") == PROUVEE]
    actuel = comptes_md.get(PROUVEE, 0)
    codee = comptes_md.get(CODEE, 0)

    def scenario(n_retraits):
        return {PROUVEE: actuel - n_retraits, CODEE: codee + n_retraits,
                "total": sum(comptes_md.values())}

    resultat = {
        "lignes_md": len(md),
        "entrees_json": len(entries),
        "comptes_md": comptes_md,
        "comptes_json": comptes_json,
        "entete_totaux_md": entete,
        "entete_conforme_aux_lignes": entete == comptes_md,
        "divergences_statut_md_json": divergences,
        "doublons_json_ecrases": doublons,
        "groupe_23_restant": {"ids": ids23, "detail": g_md,
                              "sources_json": {str(i): source.get(i)
                                               for i in ids23}},
        "annexe_14_restante": annexe,
        "compositing_5_restant": compositing,
        "detection_texte_json_complet_info": {
            k: v for k, v in g_json.items()},
        "comptes_selon_D1": {
            "affiche_actuel": scenario(0),
            "apres_requalification_23": scenario(len(ids23)),
            "apres_23_plus_annexe_14": scenario(len(ids23) + len(annexe)),
            "apres_23_14_compositing_5": scenario(
                len(ids23) + len(annexe) + len(compositing)),
        },
    }
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
    reconcilie = (not divergences and entete == comptes_md
                  and comptes_md == comptes_json and len(md) == 1323)
    return 0 if reconcilie else 2


if __name__ == "__main__":
    sys.exit(main())
