"""Tests du simulateur clôture managers v2 : synthétique + réel optionnel.

Lancement : ``python3 -m unittest
yourcut.catalogue.cloture_managers_v2.test_cloture_managers_v2``
Lecture du vrai catalogue (lecture seule, inventaire total) seulement si
``YOURCUT_CATALOGUE_REEL=1``. Aucun test n'écrit dans le catalogue.
"""

import ast
import copy
import hashlib
import json
import os
import unittest
from pathlib import Path

from yourcut.catalogue.queue_alignement import regenerer_queue
from yourcut.catalogue.renommage_rapports import planifier_renommage, simuler_renommage

from .simulateur import (
    ATTENTES_REELLES,
    AttentesCloture,
    ClotureRefuseeError,
    diagnostiquer_rollback,
    serialiser_manifeste,
    sha256_manifeste,
    simuler_cloture,
    simuler_rollback_complet,
    valider_manifeste,
)

NON_PADDES = list(ATTENTES_REELLES.non_paddes)
HORODATAGE = "20261221-163000-CET"


def sha(contenu):
    return hashlib.sha256(contenu).hexdigest()


def ligne(identifiant):
    return {
        "id": identifiant,
        "name": f"Fonction {identifiant}.",
        "domain": "1. Domaine",
        "status": "a_creer",
        "evidence": "preuve synthétique",
        "ai_tool": "yourcut.exemple",
        "next_action": "brancher et prouver",
        "created_files": [],
    }


def fixture():
    """Catalogue synthétique pleine taille : 150 rapports, 1320 ids, 20 noms
    non paddés (les mêmes numéros que le réel), queue périmée 88/62/0."""
    tailles = [9] * 120 + [8] * 30
    assert sum(tailles) == 1320
    slices, inventaire, prochain = [], {}, 1
    for agent, taille in enumerate(tailles, start=1):
        ids = list(range(prochain, prochain + taille))
        prochain += taille
        slices.append({
            "agent": agent,
            "skill": "evidence-based-completion",
            "features": [
                {"id": i, "name": f"Fonction {i}.", "domain": "1. Domaine"}
                for i in ids
            ],
        })
        nom = (f"agent-{agent}.json" if agent in NON_PADDES
               else f"agent-{agent:03d}.json")
        inventaire[nom] = json.dumps(
            [ligne(i) for i in ids], ensure_ascii=False).encode("utf-8")
    slices_octets = json.dumps(slices, ensure_ascii=False).encode("utf-8")
    managers = []
    for m in range(10):
        zone = list(range(m * 15 + 1, m * 15 + 16))
        done = [n for n in zone if n <= 88]
        missing = [n for n in zone if n > 88]
        managers.append({
            "manager": m + 1, "zone_agents": [zone[0], zone[-1]],
            "done": done, "missing_reassigned_next": missing,
            "invalid_to_fix": [],
            "next_task": ("audit qualité" if not missing
                          else "relancer agents manquants/invalides"),
        })
    queue_perimee = json.dumps({
        "managers": managers, "agents_done": 88,
        "agents_missing": 62, "agents_invalid": 0,
    }, ensure_ascii=False, indent=1).encode("utf-8")
    matrice = "# Matrice synthétique\n".encode("utf-8")
    plan = planifier_renommage(inventaire)
    assert plan.ok, plan.resume()["erreurs"]
    queue_attendue = regenerer_queue(
        simuler_renommage(inventaire, plan), slices).queue_sha256()
    attentes = AttentesCloture(
        queue_perimee_sha256=sha(queue_perimee),
        slices_sha256=sha(slices_octets),
        matrice_sha256=sha(matrice),
        queue_attendue_sha256=queue_attendue,
        hashes_sources_connus=tuple(
            (f"agent-{n}.json", sha(inventaire[f"agent-{n}.json"]))
            for n in NON_PADDES),
    )
    return inventaire, slices_octets, queue_perimee, matrice, attentes


def simuler(fx=None, **remplacements):
    inventaire, slices, queue, matrice, attentes = fx or fixture()
    args = dict(inventaire=inventaire, slices=slices, queue_actuelle=queue,
                matrice=matrice, attentes=attentes,
                horodatage_archive=HORODATAGE)
    args.update(remplacements)
    return simuler_cloture(**args)


def codes(resultat):
    return {e.code for e in resultat.erreurs}


def statuts(resultat):
    return {e["etape"]: e["statut"] for e in resultat.etapes}


class TestSimulationComplete(unittest.TestCase):
    def test_cloture_simulee_20_renommages_queue_150_0_0(self):
        fx = fixture()
        inventaire, slices, queue, matrice, attentes = fx
        avant = dict(inventaire)
        resultat = simuler(fx)
        self.assertTrue(resultat.ok, resultat.resume()["erreurs"])
        self.assertIs(resultat.exiger_valide(), resultat)
        self.assertEqual(statuts(resultat),
                         {e: "ok" for e in ("G1", "G2", "G3", "G4", "G5", "G6")})
        resume = resultat.resume()
        self.assertTrue(resume["dry_run"])
        self.assertFalse(resume["execute_reel"])
        self.assertEqual(resume["nb_renommages"], 20)
        self.assertEqual(
            [r["numero"] for r in resume["renommages"]],
            sorted(NON_PADDES))
        self.assertEqual(
            (resume["agents_done"], resume["agents_missing"],
             resume["agents_invalid"]), (150, 0, 0))
        self.assertEqual(resume["queue_simulee_sha256"],
                         attentes.queue_attendue_sha256)
        self.assertEqual(resume["archive_simulee_sha256"], sha(queue))
        self.assertEqual(
            resume["chemin_archive_simule"],
            "docs/catalogue/managers/archive/"
            "queue-2026-12-21-perimee-88-62-0-20261221-163000-CET.json")
        self.assertEqual(resume["manifeste_sha256"],
                         sha256_manifeste(resultat.manifeste))
        self.assertEqual(
            sha(serialiser_manifeste(resultat.manifeste)),
            resume["manifeste_sha256"])
        self.assertEqual(len(resultat.manifeste["hashes_avant"]), 150)
        self.assertEqual(len(resultat.manifeste["hashes_apres_attendus"]), 150)
        verif = resume["verification"]
        self.assertEqual(verif["compteurs_relus"], [150, 0, 0])
        self.assertTrue(verif["validateur_apres_ok"])
        self.assertEqual(
            (verif["validateur_nb_fichiers"], verif["validateur_nb_lignes"]),
            (150, 1320))
        self.assertTrue(verif["hashes_apres_egaux_manifeste"])
        self.assertTrue(verif["matrice_sha256_inchangee"])
        self.assertTrue(verif["rollback_simule_ok"])
        self.assertEqual(verif["diagnostic_post_phase"], "apres_g5")
        self.assertTrue(resume["rollback_simule"]["ok"])
        self.assertFalse(resume["rollback_simule"]["execute"])
        self.assertFalse(resume["diagnostic_post"]["execute"])
        json.dumps(resume)  # résumé sérialisable
        json.dumps(resultat.resume(inclure_manifeste=True))
        # Entrées non mutées, inventaire d'origine intact (dry-run).
        self.assertEqual(inventaire, avant)
        self.assertIn("agent-18.json", inventaire)
        self.assertNotIn("agent-018.json", inventaire)
        self.assertIn("agent-018.json", resultat.inventaire_apres)

    def test_deterministe_ordre_indifferent(self):
        fx = fixture()
        inverse = dict(reversed(list(fx[0].items())))
        a, b = simuler(fx), simuler(fx, inventaire=inverse)
        self.assertTrue(a.ok and b.ok)
        self.assertEqual(a.manifeste_sha256, b.manifeste_sha256)
        self.assertEqual(a.resume(), b.resume())

    def test_sans_horodatage_chemin_none_mais_archive_prouvee(self):
        resultat = simuler(horodatage_archive=None)
        self.assertTrue(resultat.ok, resultat.resume()["erreurs"])
        self.assertIsNone(resultat.chemin_archive)
        self.assertIsNotNone(resultat.archive_simulee)


class TestRefusEtatDifferent(unittest.TestCase):
    def test_attentes_reelles_refusent_etat_synthetique(self):
        resultat = simuler(attentes=ATTENTES_REELLES)
        self.assertFalse(resultat.ok)
        self.assertIn("etat_different_queue", codes(resultat))
        self.assertIn("etat_different_slices", codes(resultat))
        self.assertIn("etat_different_matrice", codes(resultat))
        self.assertIsNone(resultat.queue_simulee)
        self.assertEqual(statuts(resultat)["G1"], "refus")
        self.assertEqual(statuts(resultat)["G2"], "non_simulee")
        self.assertEqual(statuts(resultat)["G6"], "non_simulee")
        with self.assertRaises(ClotureRefuseeError):
            resultat.exiger_valide()

    def test_queue_un_octet_different_refus_g1(self):
        fx = fixture()
        resultat = simuler(fx, queue_actuelle=fx[2] + b"\n")
        self.assertFalse(resultat.ok)
        self.assertIn("etat_different_queue", codes(resultat))
        self.assertIsNone(resultat.queue_simulee_octets)

    def test_slices_et_matrice_mutes_refus(self):
        fx = fixture()
        self.assertIn("etat_different_slices",
                      codes(simuler(fx, slices=fx[1] + b" ")))
        self.assertIn("etat_different_matrice",
                      codes(simuler(fx, matrice=fx[3] + "mutée\n".encode())))

    def test_contenu_source_mute_ids_inchanges_refus(self):
        # P1-R2 avant G1 : un \n ajouté à agent-18 (ids inchangés, queue
        # simulée identique) est vu par l'ancre hash de la source.
        fx = fixture()
        inventaire = dict(fx[0])
        inventaire["agent-18.json"] += b"\n"
        resultat = simuler(fx, inventaire=inventaire)
        self.assertFalse(resultat.ok)
        self.assertIn("etat_different_source", codes(resultat))
        self.assertIn("ancre_source_differente", codes(resultat))

    def test_rapport_manquant_parasite_et_non_octets(self):
        fx = fixture()
        inventaire = dict(fx[0])
        del inventaire["agent-001.json"]
        resultat = simuler(fx, inventaire=inventaire)
        self.assertFalse(resultat.ok)
        self.assertIn("inventaire_nb_fichiers", codes(resultat))

        inventaire = dict(fx[0])
        inventaire["parasite.txt"] = b"x"
        resultat = simuler(fx, inventaire=inventaire)
        self.assertFalse(resultat.ok)
        self.assertIn("inventaire_nb_fichiers", codes(resultat))

        inventaire = dict(fx[0])
        inventaire["agent-001.json"] = inventaire["agent-001.json"].decode()
        resultat = simuler(fx, inventaire=inventaire)
        self.assertIn("inventaire_contenu_non_octets", codes(resultat))

    def test_deja_canonique_refus(self):
        # État déjà renommé : ce n'est plus l'état attendu de la clôture.
        fx = fixture()
        plan = planifier_renommage(fx[0])
        resultat = simuler(fx, inventaire=simuler_renommage(fx[0], plan))
        self.assertFalse(resultat.ok)
        self.assertIn("etat_different_non_paddes", codes(resultat))

    def test_compteurs_perimee_differents_refus_g4(self):
        fx = fixture()
        queue = json.loads(fx[2])
        queue["agents_done"], queue["agents_missing"] = 89, 61
        queue_octets = json.dumps(
            queue, ensure_ascii=False, indent=1).encode("utf-8")
        attentes = AttentesCloture(
            **{**fx[4].__dict__, "queue_perimee_sha256": sha(queue_octets)})
        resultat = simuler(fx, queue_actuelle=queue_octets, attentes=attentes)
        self.assertFalse(resultat.ok)
        self.assertIn("queue_perimee_compteurs_differents", codes(resultat))
        self.assertEqual(statuts(resultat)["G3"], "ok")
        self.assertEqual(statuts(resultat)["G4"], "refus")
        self.assertEqual(statuts(resultat)["G5"], "non_simulee")
        self.assertIsNone(resultat.queue_simulee)

    def test_horodatage_invalide_refus_g4(self):
        for mauvais in ("2026-12-21", "20261321-163000-CET",
                        "20261221-256000-CET", 42, ""):
            resultat = simuler(horodatage_archive=mauvais)
            self.assertFalse(resultat.ok, mauvais)
            self.assertIn("horodatage_archive_invalide", codes(resultat))
            self.assertIsNone(resultat.queue_simulee)

    def test_queue_attendue_hash_faux_refus_g5_sans_queue_partielle(self):
        fx = fixture()
        attentes = AttentesCloture(
            **{**fx[4].__dict__, "queue_attendue_sha256": "0" * 64})
        resultat = simuler(fx, attentes=attentes)
        self.assertFalse(resultat.ok)
        self.assertIn("queue_hash_different_attendu", codes(resultat))
        self.assertEqual(statuts(resultat)["G5"], "refus")

    def test_entrees_absurdes_sans_crash(self):
        for args in (
            dict(inventaire=None), dict(inventaire=[("agent-001.json", b"[]")]),
            dict(slices=42), dict(queue_actuelle="texte"),
            dict(matrice=None), dict(attentes="reelles"),
        ):
            resultat = simuler(**args)
            self.assertFalse(resultat.ok, args)
            self.assertTrue(resultat.erreurs)
            json.dumps(resultat.resume())


class TestManifesteAncre(unittest.TestCase):
    def setUp(self):
        self.fx = fixture()
        self.resultat = simuler(self.fx)
        assert self.resultat.ok
        self.manifeste = copy.deepcopy(self.resultat.manifeste)
        self.attentes = self.fx[4]

    def valider(self, manifeste, **kw):
        return valider_manifeste(manifeste, self.attentes, **kw)

    def test_manifeste_valide_et_sha(self):
        self.assertEqual(self.valider(
            self.manifeste, sha_attendu=self.resultat.manifeste_sha256), ())

    def test_sha_non_rempli_ou_different(self):
        for mauvais in ("<sha consigné>", "0" * 64):
            erreurs = self.valider(self.manifeste, sha_attendu=mauvais)
            self.assertTrue(erreurs, mauvais)

    def test_paire_tronquee_et_chemin_refuses(self):
        tronque = copy.deepcopy(self.manifeste)
        tronque["renommages"] = tronque["renommages"][:19]
        self.assertIn("manifeste_nb_renommages",
                      {e.code for e in self.valider(tronque)})
        chemin = copy.deepcopy(self.manifeste)
        chemin["renommages"][0]["source"] = "../../managers/queue.json"
        codes_ = {e.code for e in self.valider(chemin)}
        self.assertIn("manifeste_source_non_canonique", codes_)

    def test_permutation_hashes_apres_refusee(self):
        permute = copy.deepcopy(self.manifeste)
        apres = permute["hashes_apres_attendus"]
        apres["agent-018.json"], apres["agent-022.json"] = (
            apres["agent-022.json"], apres["agent-018.json"])
        self.assertIn("manifeste_paire_incoherente",
                      {e.code for e in self.valider(permute)})

    def test_ancre_constante_fausse_refusee(self):
        faux = copy.deepcopy(self.manifeste)
        faux["queue_avant_sha256"] = "0" * 64
        self.assertIn("ancre_queue_differente",
                      {e.code for e in self.valider(faux)})


class TestRollbackDiagnostic(unittest.TestCase):
    def setUp(self):
        self.fx = fixture()
        self.inventaire, _, self.queue, _, self.attentes = self.fx
        self.resultat = simuler(self.fx)
        assert self.resultat.ok
        self.manifeste = self.resultat.manifeste
        self.apres = self.resultat.inventaire_apres

    def diagnostiquer(self, inventaire, queue, **kw):
        return diagnostiquer_rollback(
            inventaire, queue, self.manifeste,
            attentes=self.attentes, **kw)

    def test_phases_avant_hybride_apres_g5(self):
        avant = self.diagnostiquer(self.inventaire, self.queue)
        self.assertEqual(avant.phase, "avant_g2_ou_rollback_complet_fait")
        self.assertTrue(avant.ok)
        hybride = self.diagnostiquer(self.apres, self.queue)
        self.assertEqual(hybride.phase, "apres_g2_avant_g5_hybride")
        self.assertIn("hybride", hybride.etat_cible_defaut)
        apres = self.diagnostiquer(
            self.apres, self.resultat.queue_simulee_octets,
            archive=self.resultat.archive_simulee)
        self.assertEqual(apres.phase, "apres_g5")
        self.assertTrue(apres.archive_conforme)
        # Ordre imposé : préserver la fautive avant de restaurer.
        actions = [a["action"] for a in apres.resume()["actions"]]
        self.assertIn("préserver la queue fautive", actions[0])
        self.assertIn("restaurer la queue périmée", actions[1])
        self.assertTrue(all(not a["executee"] and not a["destructif"]
                            for a in apres.resume()["actions"]))

    def test_g2_partiel(self):
        partiel = dict(self.inventaire)
        for r in self.manifeste["renommages"][:7]:
            partiel[r["cible"]] = partiel.pop(r["source"])
        diagnostic = self.diagnostiquer(partiel, self.queue)
        self.assertEqual(diagnostic.phase, "g2_partiel")
        self.assertEqual(diagnostic.paires_en_cible, 7)
        self.assertEqual(diagnostic.paires_en_source, 13)

    def test_restauration_interrompue(self):
        diagnostic = self.diagnostiquer(
            self.apres, None, archive=self.resultat.archive_simulee)
        self.assertEqual(diagnostic.phase, "restauration_interrompue")

    def test_etat_inconnu_refus_sans_forcage(self):
        mute = dict(self.apres)
        mute["agent-018.json"] += b"\n"  # contenu muté après manifeste
        diagnostic = self.diagnostiquer(
            mute, self.resultat.queue_simulee_octets)
        self.assertEqual(diagnostic.phase, "inconnu_refus")
        self.assertFalse(diagnostic.ok)
        self.assertTrue(diagnostic.paires_incoherentes)
        les_deux = dict(self.apres)
        les_deux["agent-18.json"] = les_deux["agent-018.json"]
        diagnostic = self.diagnostiquer(les_deux, self.queue)
        self.assertEqual(diagnostic.phase, "inconnu_refus")
        self.assertIn("inode", diagnostic.paires_incoherentes[0])
        queue_autre = self.diagnostiquer(self.apres, b"{}")
        self.assertEqual(queue_autre.phase, "inconnu_refus")
        parasite = dict(self.apres)
        parasite["parasite.txt"] = b"x"
        diagnostic = self.diagnostiquer(
            parasite, self.resultat.queue_simulee_octets)
        self.assertEqual(diagnostic.phase, "inconnu_refus")
        self.assertIn("parasite", diagnostic.paires_incoherentes[0])

    def test_rollback_complet_simule_retour_exact(self):
        rollback = simuler_rollback_complet(
            self.apres, self.resultat.archive_simulee, self.manifeste,
            attentes=self.attentes)
        self.assertTrue(rollback.ok, rollback.resume())
        self.assertEqual(rollback.inventaire_retour, self.inventaire)
        self.assertEqual(rollback.queue_restauree, self.queue)

    def test_rollback_simule_refuse_archive_fausse_et_permutation(self):
        faux = simuler_rollback_complet(
            self.apres, b"pas la queue", self.manifeste,
            attentes=self.attentes)
        self.assertFalse(faux.ok)
        permute = dict(self.apres)
        permute["agent-018.json"], permute["agent-022.json"] = (
            permute["agent-022.json"], permute["agent-018.json"])
        refuse = simuler_rollback_complet(
            permute, self.resultat.archive_simulee, self.manifeste,
            attentes=self.attentes)
        self.assertFalse(refuse.ok)
        self.assertIsNone(refuse.inventaire_retour)


class TestPurete(unittest.TestCase):
    def test_aucune_es_dans_le_simulateur(self):
        source = Path(__file__).with_name("simulateur.py").read_text(
            encoding="utf-8")
        arbre = ast.parse(source)
        imports = set()
        for noeud in ast.walk(arbre):
            if isinstance(noeud, ast.Import):
                imports.update(a.name.split(".")[0] for a in noeud.names)
            elif isinstance(noeud, ast.ImportFrom) and noeud.module:
                imports.add(noeud.module.split(".")[0])
            elif isinstance(noeud, ast.Call) and isinstance(
                    noeud.func, ast.Name):
                self.assertNotIn(noeud.func.id,
                                 {"open", "eval", "exec", "__import__"})
        self.assertLessEqual(
            imports,
            {"__future__", "hashlib", "json", "re", "dataclasses",
             "typing", "yourcut"})


@unittest.skipUnless(os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
                     "mesure réelle : YOURCUT_CATALOGUE_REEL=1")
class TestCatalogueReel(unittest.TestCase):
    def test_mesure_reelle_lecture_seule(self):
        racine = Path(__file__).resolve().parents[3]
        cat = racine / "docs" / "catalogue"
        entrees = sorted((cat / "agents").iterdir())
        self.assertEqual(len(entrees), 150)
        self.assertTrue(all(p.is_file() and not p.is_symlink()
                            for p in entrees))
        noms_avant = [p.name for p in entrees]
        inventaire = {p.name: p.read_bytes() for p in entrees}
        slices = (cat / "slices-150.json").read_bytes()
        queue = (cat / "managers" / "queue.json").read_bytes()
        matrice = (cat / "MATRICE-1320.md").read_bytes()
        resultat = simuler_cloture(
            inventaire, slices, queue, matrice,
            horodatage_archive=HORODATAGE)
        self.assertTrue(resultat.ok, resultat.resume()["erreurs"])
        resume = resultat.resume()
        self.assertEqual(resume["nb_renommages"], 20)
        self.assertEqual(
            (resume["agents_done"], resume["agents_missing"],
             resume["agents_invalid"]), (150, 0, 0))
        self.assertEqual(
            resume["queue_simulee_sha256"],
            "0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385")
        self.assertEqual(
            resume["archive_simulee_sha256"],
            "142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7")
        # Rien n'a bougé sur disque : ni noms, ni queue, ni archive créée.
        self.assertEqual([p.name for p in sorted((cat / "agents").iterdir())],
                         noms_avant)
        self.assertEqual(sha((cat / "managers" / "queue.json").read_bytes()),
                         sha(queue))
        self.assertFalse((cat / "managers" / "archive").exists())


if __name__ == "__main__":
    unittest.main()
