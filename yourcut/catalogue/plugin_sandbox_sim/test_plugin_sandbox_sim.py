"""Tests du prototype pur « sandbox plugins/effets tiers ».

Aucun code tiers n'est exécuté : les signatures, hash et approbations
sont des fixtures, le vérificateur est un double de test de l'hôte.
"""

from __future__ import annotations

import dataclasses
import math
import pathlib
import unittest

from yourcut.catalogue.plugin_sandbox_sim import contract
from yourcut.catalogue.plugin_sandbox_sim.contract import (
    MAINTENANT_FIXTURE,
    FichierPaquet,
    LimitesRessources,
    ManifestePlugin,
    Parametre,
    PolitiqueInstallation,
    RefusSandbox,
    SignataireConfiance,
    approbation_fixture,
    comparer_mise_a_jour,
    demande_fixture,
    evaluer_installation,
    evaluer_invocation,
    manifeste_fixture,
    registre_fixture,
    verificateur_fixture,
)


def _remplacer(manifeste: ManifestePlugin, **changements) -> ManifestePlugin:
    return dataclasses.replace(manifeste, **changements)


class InstallationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.manifeste = manifeste_fixture()
        self.registre = registre_fixture()
        self.verificateur = verificateur_fixture(self.manifeste)

    def evaluer(self, demande, politique=None, verificateur="fixture"):
        return evaluer_installation(
            demande, self.registre, politique,
            self.verificateur if verificateur == "fixture" else verificateur)

    def test_installation_humaine_autorisee_simulee_rien_execute(self):
        decision = self.evaluer(demande_fixture(self.manifeste))
        self.assertEqual(decision.statut, "autorisee_simulee")
        self.assertEqual(decision.codes, ())
        self.assertFalse(decision.installe)
        self.assertFalse(decision.execute)

    def test_installation_ia_interdite_par_defaut_meme_approuvee(self):
        decision = self.evaluer(demande_fixture(self.manifeste, "ia"))
        self.assertEqual(decision.statut, "refusee")
        self.assertIn("installation_ia_interdite_par_defaut", decision.codes)

    def test_installation_ia_opt_in_et_approbation_humaine(self):
        politique = PolitiqueInstallation(autoriser_installation_ia=True)
        decision = self.evaluer(demande_fixture(self.manifeste, "ia"),
                                politique)
        self.assertEqual(decision.statut, "autorisee_simulee")

    def test_installation_ia_opt_in_sans_approbation_refusee(self):
        demande = demande_fixture(self.manifeste, "ia")
        demande["approbation"] = None
        politique = PolitiqueInstallation(autoriser_installation_ia=True)
        decision = self.evaluer(demande, politique)
        self.assertIn("approbation_humaine_absente", decision.codes)

    def test_installation_automatique_systeme_refusee(self):
        politique = PolitiqueInstallation(autoriser_installation_ia=True)
        decision = self.evaluer(demande_fixture(self.manifeste, "systeme"),
                                politique)
        self.assertIn("installation_automatique_interdite", decision.codes)

    def test_sans_verificateur_hote_signature_non_verifiee(self):
        decision = self.evaluer(demande_fixture(self.manifeste),
                                verificateur=None)
        self.assertIn("signature_non_verifiee", decision.codes)

    def test_verificateur_faux_ou_truthy_ou_levant_refuse(self):
        for verificateur in (lambda m, s, k: False,
                             lambda m, s, k: 1,
                             lambda m, s, k: (_ for _ in ()).throw(RuntimeError)):
            decision = self.evaluer(demande_fixture(self.manifeste),
                                    verificateur=verificateur)
            self.assertEqual(decision.statut, "refusee")
        decision = self.evaluer(demande_fixture(self.manifeste),
                                verificateur=lambda m, s, k: 1)
        self.assertIn("signature_invalide", decision.codes)

    def test_signature_alteree_empreinte_ou_hash(self):
        for cle, code in (("empreinte_manifeste",
                           "empreinte_manifeste_differente"),
                          ("sha256_paquet", "hash_paquet_signe_different"),
                          ("algorithme", "algorithme_signature_refuse"),
                          ("key_id", "key_id_different"),
                          ("signataire_id", "signataire_non_declare")):
            demande = demande_fixture(self.manifeste)
            demande["signature"] = dict(demande["signature"],
                                        **{cle: "altéré"})
            decision = self.evaluer(demande)
            self.assertIn(code, decision.codes, cle)

    def test_signature_format_et_cles_libres(self):
        demande = demande_fixture(self.manifeste)
        demande["signature"] = dict(demande["signature"],
                                    signature_hex="AB" * 64)  # majuscules
        self.assertIn("signature_format_invalide",
                      self.evaluer(demande).codes)
        demande = demande_fixture(self.manifeste)
        demande["url_telechargement"] = "https://exemple.invalid/x.wasm"
        self.assertIn("demande_cle_libre", self.evaluer(demande).codes)

    def test_signataire_revoque_expire_paquet_revoque(self):
        from yourcut.catalogue.plugin_sandbox_sim.contract import (
            RegistreConfiance)
        revoque = RegistreConfiance()
        revoque.declarer_signataire(SignataireConfiance(
            "editeur-fixture", "cle-fixture-1", statut="revoque",
            expire_a=MAINTENANT_FIXTURE + 86_400))
        decision = evaluer_installation(
            demande_fixture(self.manifeste), revoque, None, self.verificateur)
        self.assertIn("signataire_revoque", decision.codes)

        expire = RegistreConfiance()
        expire.declarer_signataire(SignataireConfiance(
            "editeur-fixture", "cle-fixture-1",
            expire_a=MAINTENANT_FIXTURE + 60))  # borne exclusive
        decision = evaluer_installation(
            demande_fixture(self.manifeste), expire, None, self.verificateur)
        self.assertIn("signataire_expire", decision.codes)

        self.registre.revoquer_paquet(self.manifeste.sha256_paquet)
        decision = self.evaluer(demande_fixture(self.manifeste))
        self.assertIn("paquet_revoque", decision.codes)

    def test_approbation_exacte_exigee(self):
        base = approbation_fixture(self.manifeste)
        cas = [
            (dataclasses.replace(base, approbateur_type="ia"),
             "approbateur_non_humain"),
            (dataclasses.replace(base, sha256_paquet="b" * 64),
             "approbation_hash_different"),
            (dataclasses.replace(base, version_epinglee="9.9.9"),
             "approbation_version_differente"),
            (dataclasses.replace(
                base, capacites=base.capacites + ("cache_temporaire_borne",)),
             "approbation_capacites_differentes"),
            (dataclasses.replace(base, expire_a=MAINTENANT_FIXTURE + 60),
             "approbation_expiree"),
            (dataclasses.replace(base, emis_a=MAINTENANT_FIXTURE + 120,
                                 expire_a=MAINTENANT_FIXTURE + 720),
             "approbation_future"),
            (dataclasses.replace(base, expire_a=MAINTENANT_FIXTURE + 86_400),
             "approbation_duree_excessive"),
        ]
        for approbation, code in cas:
            demande = demande_fixture(self.manifeste)
            demande["approbation"] = approbation
            self.assertIn(code, self.evaluer(demande).codes, code)

    def test_approbation_rejouee_refusee_nonce_pas_consomme_si_refus(self):
        demande = demande_fixture(self.manifeste, "ia")  # refusée par défaut
        self.assertEqual(self.evaluer(demande).statut, "refusee")
        # Le nonce n'a pas été consommé par le refus : l'humain peut l'utiliser.
        demande_humaine = demande_fixture(self.manifeste, "humain")
        self.assertEqual(self.evaluer(demande_humaine).statut,
                         "autorisee_simulee")
        # Rejeu du même nonce : refusé.
        rejouee = demande_fixture(self.manifeste, "humain")
        self.assertIn("approbation_rejouee", self.evaluer(rejouee).codes)

    def test_api_hote_et_maintenant_invalides(self):
        demande = demande_fixture(self.manifeste)
        demande["api_hote"] = 99
        self.assertIn("api_hote_incompatible", self.evaluer(demande).codes)
        demande = demande_fixture(self.manifeste)
        demande["maintenant"] = True
        self.assertIn("maintenant_invalide", self.evaluer(demande).codes)

    def test_politique_garde_fous_non_desactivables(self):
        with self.assertRaises(RefusSandbox):
            PolitiqueInstallation(exiger_signature=False)
        with self.assertRaises(RefusSandbox):
            PolitiqueInstallation(exiger_approbation_humaine=False)


class ManifesteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.manifeste = manifeste_fixture()

    def refus(self, code, **changements):
        with self.assertRaises(RefusSandbox) as ctx:
            _remplacer(self.manifeste, **changements)
        self.assertEqual(ctx.exception.code, code)

    def test_licence_inconnue_ou_proprietaire_refusee(self):
        for licence in ("proprietary", "LicenseRef-Custom", "MIT-0", "",
                        "Apache 2.0"):
            self.refus("licence_inconnue", licence_spdx=licence)

    def test_licence_notice_sources_obligatoires(self):
        self.refus("licence_ou_notice_absente", licence_texte_inclus=False)
        self.refus("licence_ou_notice_absente", notice_incluse=False)
        self.refus("sources_copyleft_absentes", licence_spdx="MPL-2.0")

    def test_copyleft_fort_processus_separe_seulement(self):
        self.refus("copyleft_fort_non_separe", licence_spdx="GPL-3.0-only",
                   sources_incluses=True)
        ok = _remplacer(self.manifeste, licence_spdx="GPL-3.0-only",
                        sources_incluses=True,
                        mode_execution="processus_separe_sandbox")
        self.assertEqual(ok.licence_spdx, "GPL-3.0-only")

    def test_capacites_interdites_ou_inconnues(self):
        for capacite in ("reseau", "fichier_libre", "processus", "shell",
                         "secret", "installation", "mise_a_jour_auto"):
            self.refus("capacite_interdite",
                       capacites=self.manifeste.capacites + (capacite,))
        self.refus("capacite_inconnue",
                   capacites=self.manifeste.capacites + ("telepathie",))
        self.refus("capacite_dupliquee",
                   capacites=self.manifeste.capacites + ("journal_borne",))

    def test_reseau_ou_fichier_libre_dans_manifeste(self):
        self.refus("reseau_ou_fichier_libre_interdit", reseau=True)
        self.refus("reseau_ou_fichier_libre_interdit",
                   acces_fichier_libre=True)

    def test_version_format_mode_point_entree(self):
        for version in ("latest", "1.2", ">=1.0.0", "1.x", "*"):
            self.refus("version_non_epinglee", version_epinglee=version)
        self.refus("format_paquet_refuse", format_paquet="natif")
        self.refus("mode_execution_refuse", mode_execution="dans_processus")
        self.refus("mode_execution_incoherent",
                   mode_execution="sandbox_declaratif")
        self.refus("point_entree_invalide", point_entree="../evil")
        self.refus("plugin_id_invalide", plugin_id="Flou Tiers!")

    def test_fichiers_natifs_scripts_traversal_liens(self):
        for nom in ("evil.so", "evil.dll", "evil.py", "evil.sh",
                    "../evil.wasm", "sous/dossier.wasm"):
            with self.assertRaises(RefusSandbox, msg=nom):
                FichierPaquet(nom, "a" * 64, 10)
        with self.assertRaises(RefusSandbox) as ctx:
            FichierPaquet("lien.wasm", "a" * 64, 10, type_fichier="symlink")
        self.assertEqual(ctx.exception.code, "fichier_type_refuse")
        with self.assertRaises(RefusSandbox):
            FichierPaquet("x.wasm", "0" * 64, 10)  # placeholder

    def test_dependances_et_listes_mutables_refusees(self):
        self.refus("dependances_refusees_v1", dependances=("lib-tiers",))
        self.refus("capacites_invalides",
                   capacites=list(self.manifeste.capacites))
        self.refus("fichiers_invalides",
                   fichiers=list(self.manifeste.fichiers))

    def test_limites_non_finies_ou_excessives(self):
        for changements in ({"cpu_ms_par_appel": math.nan},
                            {"memoire_mio": math.inf},
                            {"timeout_ms": True},
                            {"cpu_ms_par_appel": 10**9},
                            {"sortie_max_octets": 0}):
            valeurs = dict(cpu_ms_par_appel=100, memoire_mio=64,
                           timeout_ms=2_000, sortie_max_octets=1024)
            valeurs.update(changements)
            with self.assertRaises(RefusSandbox, msg=str(changements)):
                LimitesRessources(**valeurs)

    def test_coherence_journal_cache_effet(self):
        self.refus("journal_incoherent",
                   limites=dataclasses.replace(self.manifeste.limites,
                                               journal_max_octets=0))
        self.refus("effet_sans_sortie",
                   capacites=("lire_frame_entree", "parametres_types"))
        self.refus("parametres_sans_capacite",
                   capacites=("lire_frame_entree", "ecrire_frame_sortie",
                              "journal_borne"))

    def test_empreinte_deterministe_et_sensible_aux_capacites(self):
        self.assertEqual(self.manifeste.empreinte(),
                         manifeste_fixture().empreinte())
        autre = _remplacer(
            self.manifeste,
            capacites=self.manifeste.capacites + ("cache_temporaire_borne",),
            limites=dataclasses.replace(self.manifeste.limites,
                                        cache_max_octets=1024))
        self.assertNotEqual(self.manifeste.empreinte(), autre.empreinte())

    def test_mise_a_jour_escalades_signalees(self):
        nouveau = _remplacer(
            self.manifeste, version_epinglee="1.3.0",
            capacites=self.manifeste.capacites + ("cache_temporaire_borne",),
            limites=dataclasses.replace(self.manifeste.limites,
                                        cache_max_octets=1024,
                                        memoire_mio=128))
        codes = comparer_mise_a_jour(self.manifeste, nouveau)
        self.assertIn("capacites_ajoutees_reapprobation_requise", codes)
        self.assertIn("limites_relevees_reapprobation_requise", codes)
        retrograde = _remplacer(self.manifeste, version_epinglee="1.2.3")
        self.assertIn("mise_a_jour_non_croissante",
                      comparer_mise_a_jour(self.manifeste, retrograde))


class InvocationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.manifeste = manifeste_fixture()
        self.demande = {
            "plugin_id": self.manifeste.plugin_id,
            "point_entree": self.manifeste.point_entree,
            "parametres": {"rayon": 8.0, "qualite": "final",
                           "teinte": (255, 0, 0, 128)},
            "asset_ids": ("asset_" + "a" * 16,),
            "output_id": "output_" + "b" * 16,
            "timeout_ms": 1_000,
            "memoire_mio": 32,
        }

    def test_plan_simule_sans_reseau_fichier_shell(self):
        plan = evaluer_invocation(self.manifeste, self.demande)
        self.assertFalse(plan.execute)
        self.assertFalse(plan.reseau)
        self.assertFalse(plan.acces_fichier_libre)
        self.assertFalse(plan.shell)
        self.assertEqual(dict(plan.environnement), {})
        self.assertEqual(plan.parametres["rayon"], 8.0)

    def test_cles_libres_url_chemin_commande_refusees(self):
        for cle in ("url", "chemin", "reseau", "commande", "env"):
            demande = dict(self.demande, **{cle: "x"})
            with self.assertRaises(RefusSandbox) as ctx:
                evaluer_invocation(self.manifeste, demande)
            self.assertEqual(ctx.exception.code, "demande_cle_libre", cle)

    def test_parametres_bornes_types_enum_couleur(self):
        cas = [
            ({"rayon": 999.0}, "parametre_hors_bornes"),
            ({"rayon": math.nan}, "parametre_non_fini"),
            ({"rayon": "8"}, "parametre_type_invalide"),
            ({"rayon": 8.0, "qualite": "ultra"}, "parametre_enum_refuse"),
            ({"rayon": 8.0, "teinte": (255, 0, 0)}, "parametre_couleur_invalide"),
            ({"rayon": 8.0, "teinte": [255, 0, 0, 255]},
             "parametre_couleur_invalide"),
            ({}, "parametre_requis_absent"),
            ({"rayon": 8.0, "inconnu": 1}, "parametre_libre"),
        ]
        for parametres, code in cas:
            demande = dict(self.demande, parametres=parametres)
            with self.assertRaises(RefusSandbox) as ctx:
                evaluer_invocation(self.manifeste, demande)
            self.assertEqual(ctx.exception.code, code, parametres)

    def test_chemin_brut_au_lieu_asset_id_refuse(self):
        for asset in ("/home/user/clip.mp4", "../clip.mp4",
                      "file:///etc/passwd", "https://exemple.invalid/x"):
            demande = dict(self.demande, asset_ids=(asset,))
            with self.assertRaises(RefusSandbox) as ctx:
                evaluer_invocation(self.manifeste, demande)
            self.assertEqual(ctx.exception.code, "asset_id_invalide", asset)
        demande = dict(self.demande, output_id="/tmp/sortie.mp4")
        with self.assertRaises(RefusSandbox) as ctx:
            evaluer_invocation(self.manifeste, demande)
        self.assertEqual(ctx.exception.code, "output_id_invalide")

    def test_limites_invocation_plafonnees_par_manifeste(self):
        for cle, valeur, code in (("timeout_ms", 999_999,
                                   "timeout_hors_limites"),
                                  ("timeout_ms", math.nan,
                                   "timeout_hors_limites"),
                                  ("memoire_mio", 999, "memoire_hors_limites")):
            demande = dict(self.demande, **{cle: valeur})
            with self.assertRaises(RefusSandbox) as ctx:
                evaluer_invocation(self.manifeste, demande)
            self.assertEqual(ctx.exception.code, code, cle)

    def test_entrees_non_hashables_refus_propre_sans_typeerror(self):
        # Passe critique : une liste là où un str est attendu doit donner
        # un RefusSandbox, jamais un TypeError fuyant.
        m = self.manifeste
        for changements in ({"capacites": ([],)}, {"genre": []},
                            {"licence_spdx": []}, {"format_paquet": []},
                            {"mode_execution": []}):
            with self.assertRaises(RefusSandbox, msg=str(changements)):
                _remplacer(m, **changements)
        with self.assertRaises(RefusSandbox):
            Parametre("xx", "enum", choix=([],))
        demande = dict(self.demande, asset_ids=([],))
        with self.assertRaises(RefusSandbox) as ctx:
            evaluer_invocation(m, demande)
        self.assertEqual(ctx.exception.code, "asset_id_invalide")

    def test_aucun_lancement_dans_le_module(self):
        source = pathlib.Path(contract.__file__).read_text(encoding="utf-8")
        for interdit in ("subprocess", "socket", "urllib", "os.system",
                         "Popen", "shell=True", "eval(", "exec(",
                         "__import__", "import os", "import sys",
                         "open("):
            self.assertNotIn(interdit, source, interdit)


if __name__ == "__main__":
    unittest.main()
