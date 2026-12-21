"""Tests purs de la garde thème clair/FR/identité.

Aucun accès disque/réseau/GUI : instantanés simulés mutés un défaut à la
fois, chaque mutation doit faire échouer le contrôle nommé (et lui seul
quand le défaut est local). Lancer :
    python3 -m unittest yourcut.catalogue.theme_clair_gate_sim.tests.test_theme_clair_gate_sim
"""
import copy
import math
import unittest

from yourcut.catalogue.theme_clair_gate_sim import (
    CONTRASTES_EXACTS,
    contraste_hex,
    enregistrer_choix,
    instantane_valide,
    relire_choix,
    valider_instantane,
)
from yourcut.catalogue.theme_clair_gate_sim.gate import SEUIL_AA, VOILE_ALPHA_MIN


def verdict_mute(mutation):
    instantane = instantane_valide()
    mutation(instantane)
    return valider_instantane(instantane)


class ContrastesExactsTest(unittest.TestCase):
    def test_fixtures_exactes(self):
        for (avant, fond), attendu in CONTRASTES_EXACTS.items():
            with self.subTest(avant=avant, fond=fond):
                self.assertAlmostEqual(
                    contraste_hex(avant, fond), attendu, delta=1e-9)

    def test_ancres_wcag_connues(self):
        self.assertEqual(contraste_hex("#000000", "#FFFFFF"), 21.0)
        self.assertEqual(contraste_hex("#1D4ED8", "#1D4ED8"), 1.0)
        self.assertGreaterEqual(contraste_hex("#767676", "#FFFFFF"), SEUIL_AA)
        self.assertLess(contraste_hex("#777777", "#FFFFFF"), SEUIL_AA)

    def test_symetrie(self):
        self.assertEqual(contraste_hex("#0F172A", "#F4F7FE"),
                         contraste_hex("#F4F7FE", "#0F172A"))


class InstantaneValideTest(unittest.TestCase):
    def test_conforme_passe_tous_les_controles(self):
        verdict = valider_instantane(instantane_valide())
        self.assertTrue(verdict.ok, verdict.raisons)
        self.assertEqual(
            [c.nom for c in verdict.controles],
            ["contrastes_aa", "voile_fond", "persistance_theme",
             "chaines_fr", "identite_visible", "moniteur_scopes"])

    def test_fixture_independante_entre_appels(self):
        a, b = instantane_valide(), instantane_valide()
        a["variantes"]["light"]["tokens"]["text.normal"] = "#FFFFFF"
        self.assertNotEqual(
            a["variantes"]["light"]["tokens"]["text.normal"],
            b["variantes"]["light"]["tokens"]["text.normal"])


class ContrastesAaTest(unittest.TestCase):
    def test_muted_du_skill_style_refuse_dans_les_deux_variantes(self):
        # --text-muted #64748B du skill style : 4,4375 clair, 3,8535 sombre.
        def mutation(i):
            i["variantes"]["light"]["tokens"]["text.faint"] = "#64748B"
            i["variantes"]["dark"]["tokens"]["text.faint"] = "#64748B"
        verdict = verdict_mute(mutation)
        self.assertFalse(verdict.controle("contrastes_aa").ok)
        self.assertEqual(len(verdict.controle("contrastes_aa").raisons), 2)

    def test_token_manquant_refuse(self):
        verdict = verdict_mute(
            lambda i: i["variantes"]["dark"]["tokens"].pop("accent.solid"))
        self.assertFalse(verdict.controle("contrastes_aa").ok)

    def test_hex_invalide_refuse_sans_exception(self):
        verdict = verdict_mute(
            lambda i: i["variantes"]["light"]["tokens"].update(
                {"text.normal": "bleu"}))
        self.assertFalse(verdict.ok)

    def test_variante_claire_sombre_deguisee_refusee(self):
        # Le bug Montage côté tokens : « light » porte les fonds sombres.
        def mutation(i):
            i["variantes"]["light"]["tokens"]["surface.background"] = "#060A14"
            i["variantes"]["light"]["tokens"]["surface.panel"] = "#0D1426"
            i["variantes"]["light"]["tokens"]["text.normal"] = "#F8FAFC"
            i["variantes"]["light"]["tokens"]["text.muted"] = "#CBD5E1"
            i["variantes"]["light"]["tokens"]["text.faint"] = "#A8B8CC"
            i["variantes"]["light"]["tokens"]["accent.text"] = "#BFDBFE"
        verdict = verdict_mute(mutation)
        self.assertFalse(verdict.controle("contrastes_aa").ok)
        self.assertTrue(any("fond non clair" in r
                            for r in verdict.controle("contrastes_aa").raisons))


class VoileFondTest(unittest.TestCase):
    def test_borne_exacte_045_acceptee(self):
        instantane = instantane_valide()
        for variante in instantane["variantes"].values():
            self.assertEqual(variante["voile"][3], VOILE_ALPHA_MIN)
        self.assertTrue(valider_instantane(instantane)
                        .controle("voile_fond").ok)

    def test_sous_la_borne_refuse(self):
        verdict = verdict_mute(
            lambda i: i["variantes"]["light"].update(
                {"voile": [255, 255, 255, 0.4499]}))
        self.assertFalse(verdict.controle("voile_fond").ok)

    def test_voile_absent_ou_nan_ou_booleen_refuse(self):
        for voile in ([255, 255, 255, 0.0], [255, 255, 255, math.nan],
                      [255, 255, 255, True], [255, 255, 255, 1.5], None):
            with self.subTest(voile=voile):
                verdict = verdict_mute(
                    lambda i, v=voile: i["variantes"]["dark"].update({"voile": v}))
                self.assertFalse(verdict.controle("voile_fond").ok)

    def test_verre_trop_translucide_echoue_sur_fond_pire_cas(self):
        # Voile à la borne mais surface verre quasi invisible : le texte
        # secondaire sombre ne tient plus AA sur fond noir personnalisé.
        verdict = verdict_mute(
            lambda i: i["variantes"]["light"].update(
                {"surface_verre": [255, 255, 255, 0.05]}))
        self.assertFalse(verdict.controle("voile_fond").ok)


    def test_voile_mauvaise_couleur_refuse_malgre_alpha(self):
        # Alpha à la borne mais voile noir en clair : la composition pire
        # cas fait échouer le texte secondaire (2,79:1 sur fond noir).
        verdict = verdict_mute(
            lambda i: i["variantes"]["light"].update({"voile": [0, 0, 0, 0.45]}))
        self.assertFalse(verdict.controle("voile_fond").ok)


class PersistanceTest(unittest.TestCase):
    def test_aller_retour_redemarrage_simule(self):
        for choix in ("light", "dark", "system"):
            magasin = {}
            enregistrer_choix(choix, magasin)
            magasin_apres_redemarrage = copy.deepcopy(magasin)
            self.assertEqual(relire_choix(magasin_apres_redemarrage), choix)

    def test_choix_invalide_non_enregistrable(self):
        with self.assertRaises(ValueError):
            enregistrer_choix("clair", {})

    def test_magasin_corrompu_ou_inconnu_relu_none(self):
        self.assertIsNone(relire_choix({"yourcut.theme": "{pas du json"}))
        self.assertIsNone(relire_choix({"yourcut.theme": '{"theme": "clair"}'}))
        self.assertIsNone(relire_choix({}))
        self.assertIsNone(relire_choix(None))

    def test_persiste_mais_non_applique_refuse(self):
        # Exactement le bug Montage prouvé : light persisté, rendu sombre.
        verdict = verdict_mute(
            lambda i: i["persistance"].update({"applique": "dark"}))
        self.assertFalse(verdict.controle("persistance_theme").ok)

    def test_deux_sources_divergentes_refusees(self):
        verdict = verdict_mute(
            lambda i: i["persistance"].update({"store": "dark"}))
        self.assertFalse(verdict.controle("persistance_theme").ok)
        self.assertTrue(any("deux sources" in r for r in
                            verdict.controle("persistance_theme").raisons))

    def test_magasin_vide_refuse(self):
        verdict = verdict_mute(
            lambda i: i["persistance"].update({"magasin": {}}))
        self.assertFalse(verdict.controle("persistance_theme").ok)

    def test_system_applique_clair_ou_sombre_accepte(self):
        def mutation(i):
            magasin = {}
            enregistrer_choix("system", magasin)
            i["persistance"].update({
                "choix": "system", "applique": "dark",
                "pref": "system", "store": "system", "magasin": magasin})
        self.assertTrue(verdict_mute(mutation)
                        .controle("persistance_theme").ok)


class ChainesFrTest(unittest.TestCase):
    def test_cle_manquante_refusee(self):
        verdict = verdict_mute(lambda i: i["i18n"]["fr"].pop("theme.light"))
        self.assertFalse(verdict.controle("chaines_fr").ok)

    def test_chaine_vide_ou_blanche_refusee(self):
        for valeur in ("", "   ", None, 42):
            with self.subTest(valeur=valeur):
                verdict = verdict_mute(
                    lambda i, v=valeur: i["i18n"]["fr"].update({"menu.file": v}))
                self.assertFalse(verdict.controle("chaines_fr").ok)

    def test_non_traduit_refuse_sauf_invariante(self):
        verdict = verdict_mute(
            lambda i: i["i18n"]["fr"].update({"menu.file": "File"}))
        self.assertFalse(verdict.controle("chaines_fr").ok)
        # app.name identique EN/FR est déclaré invariant : déjà dans la fixture.
        self.assertTrue(valider_instantane(instantane_valide())
                        .controle("chaines_fr").ok)

    def test_non_traduit_casse_et_espaces_refuse(self):
        verdict = verdict_mute(
            lambda i: i["i18n"]["fr"].update({"menu.file": " file "}))
        self.assertFalse(verdict.controle("chaines_fr").ok)

    def test_placeholder_perdu_refuse(self):
        verdict = verdict_mute(
            lambda i: i["i18n"]["fr"].update({"export.done": "Export terminé"}))
        self.assertFalse(verdict.controle("chaines_fr").ok)

    def test_source_en_manquante_refusee(self):
        verdict = verdict_mute(lambda i: i["i18n"]["en"].pop("menu.edit"))
        self.assertFalse(verdict.controle("chaines_fr").ok)

    def test_aucune_cle_requise_refusee(self):
        verdict = verdict_mute(
            lambda i: i["i18n"].update({"cles_requises": []}))
        self.assertFalse(verdict.controle("chaines_fr").ok)


class IdentiteVisibleTest(unittest.TestCase):
    def test_branding_craft_discord_refuse(self):
        for texte in ("FilmCraft 0.21.1", "EffectCraft", "SoundCraft",
                      "Rejoignez notre Discord", "discord.gg/exemple",
                      "github.com/storytold/filmcraft",
                      "Projet sans titre.fcproj", "Craft settings"):
            with self.subTest(texte=texte):
                verdict = verdict_mute(
                    lambda i, t=texte: i["chaines_visibles"].append(
                        {"contexte": "ui", "texte": t}))
                self.assertFalse(verdict.controle("identite_visible").ok)

    def test_casse_mixte_detectee(self):
        verdict = verdict_mute(
            lambda i: i["chaines_visibles"].append("FILMCRAFT"))
        self.assertFalse(verdict.controle("identite_visible").ok)

    def test_attribution_craft_toleree_discord_jamais(self):
        verdict = verdict_mute(
            lambda i: i["chaines_visibles"].append(
                {"contexte": "attribution",
                 "texte": "Basé sur FilmCraft, licence Apache-2.0"}))
        self.assertTrue(verdict.controle("identite_visible").ok)
        verdict = verdict_mute(
            lambda i: i["chaines_visibles"].append(
                {"contexte": "attribution",
                 "texte": "Communauté Discord du projet amont"}))
        self.assertFalse(verdict.controle("identite_visible").ok)

    def test_flux_vide_refuse(self):
        verdict = verdict_mute(lambda i: i.update({"chaines_visibles": []}))
        self.assertFalse(verdict.controle("identite_visible").ok)


class MoniteurScopesTest(unittest.TestCase):
    def test_translucide_refuse(self):
        verdict = verdict_mute(
            lambda i: i["variantes"]["light"]["surfaces_neutres"]["moniteur"]
            .update({"alpha": 0.9}))
        self.assertFalse(verdict.controle("moniteur_scopes").ok)

    def test_teinte_bleue_verre_refusee(self):
        # #0B1222 = surface.canvas sombre du thème : bleutée, pas neutre.
        verdict = verdict_mute(
            lambda i: i["variantes"]["dark"]["surfaces_neutres"]["scopes"]
            .update({"couleur": "#0B1222"}))
        self.assertFalse(verdict.controle("moniteur_scopes").ok)

    def test_fond_clair_refuse(self):
        verdict = verdict_mute(
            lambda i: i["variantes"]["light"]["surfaces_neutres"]["moniteur"]
            .update({"couleur": "#E8EFFC"}))
        self.assertFalse(verdict.controle("moniteur_scopes").ok)

    def test_alpha_booleen_refuse(self):
        # True == 1 en Python : ne doit pas passer pour opaque prouvé.
        verdict = verdict_mute(
            lambda i: i["variantes"]["light"]["surfaces_neutres"]["scopes"]
            .update({"alpha": True}))
        self.assertFalse(verdict.controle("moniteur_scopes").ok)


class FailClosedTest(unittest.TestCase):
    def test_entrees_malformees_sans_exception(self):
        for entree in (None, 42, "clair", [], {},
                       {"variantes": {"light": None}},
                       {"persistance": "light", "i18n": [], "chaines_visibles": 7}):
            with self.subTest(entree=repr(entree)):
                verdict = valider_instantane(entree)
                self.assertFalse(verdict.ok)
                self.assertEqual(len(verdict.controles), 6)


if __name__ == "__main__":
    unittest.main()
