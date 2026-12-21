"""Tests tmp seulement : aucun geste réel dépôt, horloge injectée."""
import hashlib
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

from yourcut.catalogue.gel_reservation_sim import (
    DOSSIER_RESERVATION, PHRASE_LIBERATION_ORPHELINE, GelRefuse, etat,
    liberer_orpheline, reserver, scanner_arbre,
)

ZONES = ("docs-catalogue", "plans")


class Horloge:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def avancer(self, secondes):
        self.t += secondes


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gel-reservation-sim-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.horloge = Horloge()
        (self.tmp / "docs-catalogue/agents").mkdir(parents=True)
        (self.tmp / "plans").mkdir()
        for n in range(1, 6):
            (self.tmp / f"docs-catalogue/agents/agent-{n:03d}.json") \
                .write_text(json.dumps({"id": n}), encoding="utf-8")
        (self.tmp / "docs-catalogue/INDEX.md").write_text("# index v1\n")
        (self.tmp / "plans/plan-cloture.md").write_text("plan v1\n")
        (self.tmp / "plans/qa-cloture.md").write_text("qa v1\n")

    def reserver(self, executeur="agent-1", duree=3600.0):
        return reserver(self.tmp, executeur, ZONES, duree,
                        delai_min_ab=60.0, horloge=self.horloge)

    def confirmer(self, r):
        self.horloge.avancer(61)
        return r.confirmer_gel()

    def empreinte_dossier_reservation(self):
        dossier = self.tmp / DOSSIER_RESERVATION
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(dossier.iterdir()) if p.is_file()}


class TestCycleComplet(Base):
    def test_a_b_c_d_puis_liberation_succes_et_preuves(self):
        r = self.reserver()
        self.assertEqual(r.manifeste_a.compte, 11)  # 8 fichiers + 3 dossiers
        self.assertEqual(etat(self.tmp, self.horloge()).statut, "active")
        # Écriture refusée avant confirmation B.
        with self.assertRaises(GelRefuse):
            r.autoriser_ecriture(r.jeton, "docs-catalogue/INDEX.md")
        b = self.confirmer(r)
        self.assertEqual(r.manifeste_a.diff(b), ())
        self.assertEqual(r.manifeste_a.hash_arbre, b.hash_arbre)
        r.autoriser_ecriture(r.jeton, "docs-catalogue/INDEX.md")
        with self.assertRaises(GelRefuse):       # hors zones gelées
            r.autoriser_ecriture(r.jeton, "ailleurs/x.md")
        with self.assertRaises(GelRefuse):       # mauvais jeton
            r.autoriser_ecriture("0" * 64, "docs-catalogue/INDEX.md")
        # Travail simulé : seul INDEX.md change, annoncé d'avance.
        (self.tmp / "docs-catalogue/INDEX.md").write_text("# index v2\n")
        c = r.poser_manifeste_c(frozenset({"docs-catalogue/INDEX.md"}))
        self.assertNotEqual(b.hash_arbre, c.hash_arbre)
        d = r.poser_manifeste_d()
        self.assertEqual(c.diff(d), ())
        preuves = r.liberer_succes(r.jeton)
        self.assertEqual(etat(self.tmp, self.horloge()).statut, "libre")
        noms = sorted(p.name for p in preuves.iterdir())
        self.assertEqual(noms, ["journal.log", "liberation.json",
                                "manifeste-A.json", "manifeste-B.json",
                                "manifeste-C.json", "manifeste-D.json",
                                "proprietaire.json"])
        journal = (preuves / "journal.log").read_text(encoding="utf-8")
        for marque in ("RESERVATION", "MANIFESTE A", "MANIFESTE B",
                       "GEL CONFIRME", "MANIFESTE C", "MANIFESTE D",
                       "LIBERATION succes"):
            self.assertIn(marque, journal)
        # Le jeton en clair n'est nulle part sur disque.
        for p in preuves.iterdir():
            self.assertNotIn(r.jeton, p.read_text(encoding="utf-8"))
        # Une nouvelle prise explicite redevient possible.
        r2 = self.reserver(executeur="agent-2")
        r2.liberer_abandon(r2.jeton, "test terminé")

    def test_delai_a_b_trop_court_refuse_sans_manifeste_b(self):
        r = self.reserver()
        self.horloge.avancer(59)
        with self.assertRaises(GelRefuse) as ctx:
            r.confirmer_gel()
        self.assertIn("délai A->B", str(ctx.exception))
        self.assertFalse((r.dossier / "manifeste-B.json").exists())
        self.horloge.avancer(2)
        r.confirmer_gel()   # 61 s : accepté


class TestPriseAtomique(Base):
    def test_deuxieme_prise_refusee_nommmant_occupant(self):
        r = self.reserver()
        with self.assertRaises(GelRefuse) as ctx:
            self.reserver(executeur="agent-2")
        self.assertIn("agent-1", str(ctx.exception))
        self.assertIn("aucune reprise automatique", str(ctx.exception))
        r.liberer_abandon(r.jeton, "fin")

    def test_course_mkdir_un_seul_gagnant(self):
        resultats, verrou = [], threading.Lock()

        def tenter(n):
            try:
                r = self.reserver(executeur=f"agent-{n}")
                issue = ("gagne", r)
            except GelRefuse:
                issue = ("refuse", None)
            with verrou:
                resultats.append(issue)

        fils = [threading.Thread(target=tenter, args=(n,)) for n in range(8)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        gagnants = [r for statut, r in resultats if statut == "gagne"]
        self.assertEqual(len(gagnants), 1)
        self.assertEqual(len(resultats), 8)
        gagnants[0].liberer_abandon(gagnants[0].jeton, "fin de course")


class TestArbreChange(Base):
    def test_modification_entre_a_et_b_refuse_et_conserve(self):
        r = self.reserver()
        (self.tmp / "plans/plan-cloture.md").write_text("plan v2 pirate\n")
        self.horloge.avancer(61)
        with self.assertRaises(GelRefuse) as ctx:
            r.confirmer_gel()
        self.assertIn("contenu modifie: plans/plan-cloture.md",
                      str(ctx.exception))
        # Réservation conservée, pas de libération automatique.
        courant = etat(self.tmp, self.horloge())
        self.assertEqual(courant.statut, "active")
        self.assertEqual(courant.etat_interne, "refuse_arbre_change")
        with self.assertRaises(GelRefuse):
            self.reserver(executeur="agent-2")
        # Sortie explicite au jeton, avec motif.
        preuves = r.liberer_abandon(r.jeton, "arbre bougé, re-gel requis")
        liberation = json.loads(
            (preuves / "liberation.json").read_text(encoding="utf-8"))
        self.assertEqual(liberation["type"], "abandon")

    def test_ajout_suppression_renommage_mode_detectes(self):
        cas = {
            "ajout": lambda: (self.tmp / "docs-catalogue/nouveau.md")
                .write_text("x"),
            "suppression": lambda: (self.tmp / "plans/qa-cloture.md").unlink(),
            "renommage": lambda: (self.tmp / "plans/qa-cloture.md")
                .rename(self.tmp / "plans/qa-renommee.md"),
            "mode": lambda: os.chmod(self.tmp / "plans/qa-cloture.md", 0o600),
        }
        for nom, geste in cas.items():
            with self.subTest(cas=nom):
                r = self.reserver()
                self.confirmer(r)
                geste()
                with self.assertRaises(GelRefuse):
                    r.verifier_inchange()
                r.liberer_abandon(r.jeton, f"cas {nom}")
                # Remet l'arbre d'origine pour le cas suivant.
                for p in (self.tmp / "docs-catalogue/nouveau.md",
                          self.tmp / "plans/qa-renommee.md"):
                    if p.exists():
                        p.unlink()
                (self.tmp / "plans/qa-cloture.md").write_text("qa v1\n")
                os.chmod(self.tmp / "plans/qa-cloture.md", 0o644)

    def test_symlink_dans_arbre_refuse_au_scan_et_entre_a_b(self):
        (self.tmp / "docs-catalogue/lien.md").symlink_to("INDEX.md")
        with self.assertRaises(GelRefuse) as ctx:
            self.reserver()
        self.assertIn("symlink refusé", str(ctx.exception))
        # Pré-scan : aucune orpheline créée par ce refus.
        self.assertEqual(etat(self.tmp, self.horloge()).statut, "libre")
        (self.tmp / "docs-catalogue/lien.md").unlink()
        r = self.reserver()
        (self.tmp / "docs-catalogue/lien.md").symlink_to("INDEX.md")
        self.horloge.avancer(61)
        with self.assertRaises(GelRefuse):
            r.confirmer_gel()
        r.liberer_abandon(r.jeton, "symlink apparu")

    def test_changement_inattendu_au_manifeste_c_refuse(self):
        r = self.reserver()
        self.confirmer(r)
        (self.tmp / "docs-catalogue/INDEX.md").write_text("# index v2\n")
        (self.tmp / "plans/qa-cloture.md").write_text("qa v2 non annoncée\n")
        with self.assertRaises(GelRefuse) as ctx:
            r.poser_manifeste_c(frozenset({"docs-catalogue/INDEX.md"}))
        self.assertIn("plans/qa-cloture.md", str(ctx.exception))
        self.assertNotIn("INDEX.md", str(ctx.exception).split("diagnostic :")[1])
        r.liberer_abandon(r.jeton, "changement inattendu")

    def test_arrive_entre_c_et_d_refuse(self):
        r = self.reserver()
        self.confirmer(r)
        (self.tmp / "docs-catalogue/INDEX.md").write_text("# index v2\n")
        r.poser_manifeste_c(frozenset({"docs-catalogue/INDEX.md"}))
        (self.tmp / "docs-catalogue/arrive-tard.md").write_text("orphelin\n")
        with self.assertRaises(GelRefuse) as ctx:
            r.poser_manifeste_d()
        self.assertIn("ajout: docs-catalogue/arrive-tard.md",
                      str(ctx.exception))
        with self.assertRaises(GelRefuse):   # succès impossible sans D
            r.liberer_succes(r.jeton)
        r.liberer_abandon(r.jeton, "arrivé entre C et D")

    def test_dossier_vide_ajoute_detecte_et_ecriture_apres_c_refusee(self):
        r = self.reserver()
        self.confirmer(r)
        (self.tmp / "docs-catalogue/INDEX.md").write_text("# index v2\n")
        r.poser_manifeste_c(frozenset({"docs-catalogue/INDEX.md"}))
        with self.assertRaises(GelRefuse):   # après C : plus d'écriture
            r.autoriser_ecriture(r.jeton, "docs-catalogue/INDEX.md")
        (self.tmp / "docs-catalogue/dossier-vide").mkdir()
        with self.assertRaises(GelRefuse) as ctx:
            r.poser_manifeste_d()
        self.assertIn("ajout: docs-catalogue/dossier-vide/", str(ctx.exception))
        r.liberer_abandon(r.jeton, "dossier vide arrivé")

    def test_changement_apres_d_bloque_liberation_succes(self):
        r = self.reserver()
        self.confirmer(r)
        (self.tmp / "docs-catalogue/INDEX.md").write_text("# index v2\n")
        r.poser_manifeste_c(frozenset({"docs-catalogue/INDEX.md"}))
        r.poser_manifeste_d()
        (self.tmp / "plans/qa-cloture.md").write_text("qa v2 après D\n")
        with self.assertRaises(GelRefuse) as ctx:
            r.liberer_succes(r.jeton)
        self.assertIn("plans/qa-cloture.md", str(ctx.exception))
        self.assertEqual(etat(self.tmp, self.horloge()).statut, "active")
        r.liberer_abandon(r.jeton, "bougé après D, re-gel requis")

    def test_manifeste_altere_refuse_a_la_relecture(self):
        r = self.reserver()
        chemin = r.dossier / "manifeste-A.json"
        data = json.loads(chemin.read_text(encoding="utf-8"))
        data["entrees"][0]["sha256"] = "0" * 64
        chemin.write_text(json.dumps(data), encoding="utf-8")
        self.horloge.avancer(61)
        with self.assertRaises(GelRefuse) as ctx:
            r.confirmer_gel()
        self.assertIn("altéré", str(ctx.exception))
        r.liberer_abandon(r.jeton, "manifeste altéré")


class TestExpirationOrpheline(Base):
    def test_expiree_jamais_auto_puis_decision_coordinateur(self):
        r = self.reserver(duree=120.0)
        self.confirmer(r)                    # t+61, expire à t+120
        self.horloge.avancer(120)            # t+181 : expirée
        avant = self.empreinte_dossier_reservation()
        courant = etat(self.tmp, self.horloge())
        self.assertEqual(courant.statut, "expiree_orpheline")
        # Lire l'état et tenter une prise ne modifient rien.
        with self.assertRaises(GelRefuse) as ctx:
            self.reserver(executeur="agent-2")
        self.assertIn("expiree_orpheline", str(ctx.exception))
        self.assertEqual(self.empreinte_dossier_reservation(), avant)
        # Même le propriétaire au jeton ne prolonge/libère plus.
        with self.assertRaises(GelRefuse):
            r.prolonger(r.jeton, 3600.0)
        with self.assertRaises(GelRefuse):
            r.liberer_abandon(r.jeton, "trop tard")
        self.assertEqual(self.empreinte_dossier_reservation(), avant)
        # Décision coordinateur : phrase exacte + nom + motif exigés.
        for kwargs in ({"confirmation": "oui"},
                       {"coordinateur": "", "confirmation":
                        PHRASE_LIBERATION_ORPHELINE},
                       {"motif": "", "confirmation":
                        PHRASE_LIBERATION_ORPHELINE}):
            appel = {"coordinateur": "coordinateur", "motif": "crash agent-1",
                     "confirmation": PHRASE_LIBERATION_ORPHELINE}
            appel.update(kwargs)
            with self.assertRaises(GelRefuse):
                liberer_orpheline(self.tmp, horloge=self.horloge, **appel)
        self.assertEqual(self.empreinte_dossier_reservation(), avant)
        preuves = liberer_orpheline(
            self.tmp, "coordinateur", "crash agent-1, arbre re-vérifié",
            PHRASE_LIBERATION_ORPHELINE, horloge=self.horloge)
        liberation = json.loads(
            (preuves / "liberation.json").read_text(encoding="utf-8"))
        self.assertEqual(liberation["type"],
                         "liberation_orpheline_coordinateur")
        self.assertEqual(liberation["executeur_avant"], "agent-1")
        self.assertEqual(etat(self.tmp, self.horloge()).statut, "libre")
        r2 = self.reserver(executeur="agent-2")   # re-gel explicite
        r2.liberer_abandon(r2.jeton, "fin")

    def test_prolongation_avant_expiration_au_jeton(self):
        r = self.reserver(duree=120.0)
        with self.assertRaises(GelRefuse):
            r.prolonger("f" * 64, 3600.0)
        self.horloge.avancer(100)
        nouvel = r.prolonger(r.jeton, 3600.0)
        self.assertEqual(nouvel, self.horloge() + 3600.0)
        self.horloge.avancer(100)            # au-delà de l'ancienne échéance
        self.assertEqual(etat(self.tmp, self.horloge()).statut, "active")
        r.liberer_abandon(r.jeton, "fin")

    def test_orpheline_active_non_liberable_par_coordinateur(self):
        r = self.reserver()
        with self.assertRaises(GelRefuse) as ctx:
            liberer_orpheline(self.tmp, "coordinateur", "impatience",
                              PHRASE_LIBERATION_ORPHELINE,
                              horloge=self.horloge)
        self.assertIn("encore active", str(ctx.exception))
        r.liberer_abandon(r.jeton, "fin")

    def test_incomplete_crash_entre_mkdir_et_proprietaire(self):
        dossier = self.tmp / DOSSIER_RESERVATION
        dossier.mkdir()                      # crash simulé juste après mkdir
        self.assertEqual(etat(self.tmp, self.horloge()).statut,
                         "incomplete_orpheline")
        with self.assertRaises(GelRefuse):
            self.reserver()
        # Trop jeune (grâce) : le coordinateur ne peut pas encore libérer,
        # un gagnant pourrait être en train d'écrire son propriétaire.
        # mtime réel vs horloge injectée : on vieillit le dossier à la main.
        vieux = self.horloge() - 60
        os.utime(dossier, (vieux, vieux))
        with self.assertRaises(GelRefuse) as ctx:
            liberer_orpheline(self.tmp, "coordinateur", "crash",
                              PHRASE_LIBERATION_ORPHELINE,
                              horloge=self.horloge)
        self.assertIn("grâce", str(ctx.exception))
        vieux = self.horloge() - 3600
        os.utime(dossier, (vieux, vieux))
        preuves = liberer_orpheline(
            self.tmp, "coordinateur", "crash confirmé, aucun processus",
            PHRASE_LIBERATION_ORPHELINE, horloge=self.horloge)
        self.assertTrue((preuves / "liberation.json").exists())
        self.assertEqual(etat(self.tmp, self.horloge()).statut, "libre")


class TestGardes(Base):
    def test_racine_hors_tmp_refusee_sans_geste(self):
        with self.assertRaises(GelRefuse):
            reserver(Path.home(), "agent-1", ZONES, 3600.0,
                     horloge=self.horloge)
        with self.assertRaises(GelRefuse):
            scanner_arbre(Path(tempfile.gettempdir()), ZONES, "scan",
                          self.horloge())

    def test_racine_symlink_refusee(self):
        lien = Path(tempfile.mkdtemp(prefix="gel-lien-"))
        self.addCleanup(shutil.rmtree, lien, ignore_errors=True)
        cible = lien / "lien-racine"
        cible.symlink_to(self.tmp, target_is_directory=True)
        with self.assertRaises(GelRefuse):
            reserver(cible, "agent-1", ZONES, 3600.0, horloge=self.horloge)

    def test_zones_invalides_refusees(self):
        for zones in ((), ("../dehors",), ("/absolu",), (".",),
                      (DOSSIER_RESERVATION,), ("docs-catalogue",
                                                "docs-catalogue/agents"),
                      ("absente",)):
            with self.subTest(zones=zones):
                with self.assertRaises(GelRefuse):
                    reserver(self.tmp, "agent-1", zones, 3600.0,
                             horloge=self.horloge)
        self.assertEqual(etat(self.tmp, self.horloge()).statut, "libre")

    def test_mauvais_jeton_ne_libere_pas(self):
        r = self.reserver()
        with self.assertRaises(GelRefuse):
            r.liberer_abandon("a" * 64, "vol")
        self.assertEqual(etat(self.tmp, self.horloge()).statut, "active")
        r.liberer_abandon(r.jeton, "fin")


if __name__ == "__main__":
    unittest.main()
