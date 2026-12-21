"""Tests purs du contrat préférences fond modifiable.

Aucun disque/réseau/GUI : préférences simulées mutées un défaut à la fois,
chaque défaut doit être refusé (codes stables) ou retomber sur le repli bleu
royal. Lancer :
    python3 -m unittest yourcut.catalogue.fond_prefs_sim.tests.test_fond_prefs_sim
"""
import copy
import unittest
from dataclasses import replace

from yourcut.catalogue.fond_prefs_sim import (
    JSON_MAX_OCTETS,
    ROYAL_CLAIR,
    ROYAL_SOMBRE,
    SEUIL_AA,
    VOILE_MIN,
    AssetRef,
    BackgroundPrefs,
    ErreurFond,
    contraste_hex,
    deserialiser,
    depuis_dict,
    melanger,
    resoudre,
    serialiser,
    valider,
    vers_dict,
)

HASH = "a" * 64


def photo(**kw):
    base = dict(hash=HASH, largeur=1920, hauteur=1080, octets=2_000_000,
                licence="personnelle", couleur_moyenne="#334155")
    return AssetRef(**{**base, **kw})


def video(**kw):
    base = dict(hash="b" * 64, largeur=1920, hauteur=1080, octets=20_000_000,
                licence="cc0", couleur_moyenne="#1E3A8A", duree_s=12.0,
                fps=30.0, audio=False, boucle=True)
    return AssetRef(**{**base, **kw})


def prefs_photo(**kw):
    return BackgroundPrefs(kind="photo", asset=photo(), **kw)


def prefs_video(**kw):
    return BackgroundPrefs(kind="video", asset=video(), **kw)


class ContrasteTest(unittest.TestCase):
    def test_ancres_wcag_exactes(self):
        self.assertEqual(contraste_hex("#000000", "#FFFFFF"), 21.0)
        self.assertAlmostEqual(contraste_hex("#767676", "#FFFFFF"),
                               4.542224959605253, places=12)
        self.assertAlmostEqual(contraste_hex("#777777", "#FFFFFF"),
                               4.478089453577214, places=12)
        self.assertLess(contraste_hex("#777777", "#FFFFFF"), SEUIL_AA)

    def test_melange_et_refus(self):
        self.assertEqual(melanger("#000000", "#FFFFFF", 0.45), "#737373")
        self.assertEqual(melanger("#1D4ED8", "#FFFFFF", 0.0), "#1D4ED8")
        for mauvais in ("rouge", "#12345", "#1234567", None, 42):
            with self.assertRaises(ErreurFond):
                contraste_hex(mauvais, "#FFFFFF")


class VoileEtResolutionTest(unittest.TestCase):
    def test_voile_minimum_impose_meme_si_demande_zero(self):
        r = resoudre(BackgroundPrefs(kind="couleur", couleur="#000000",
                                     voile_demande=0.0))
        self.assertGreaterEqual(r.voile_alpha, VOILE_MIN)
        self.assertGreaterEqual(r.contraste, SEUIL_AA)
        self.assertFalse(r.repli)
        self.assertEqual(r.pointer_events, "none")

    def test_voile_releve_au_minimum_pour_photo_blanche_theme_sombre(self):
        # Photo moyenne blanche, texte clair : 0,45 ne suffit pas, la garde
        # relève par pas de 0,01 et s'arrête dès AA (pas de sur-voilage).
        p = BackgroundPrefs(kind="photo", theme="sombre",
                            asset=photo(couleur_moyenne="#FFFFFF"))
        r = resoudre(p)
        self.assertGreater(r.voile_alpha, VOILE_MIN)
        self.assertGreaterEqual(r.contraste, SEUIL_AA)
        alpha_avant = round(r.voile_alpha - 0.01, 2)
        ratio_avant = contraste_hex(
            r.texte, melanger("#FFFFFF", "#060A14", alpha_avant))
        self.assertLess(ratio_avant, SEUIL_AA)

    def test_toutes_couleurs_extremes_tiennent_aa(self):
        for theme in ("clair", "sombre"):
            for couleur in ("#000000", "#FFFFFF", "#FF0000", "#00FF00",
                            "#FFFF00", ROYAL_CLAIR, ROYAL_SOMBRE):
                r = resoudre(BackgroundPrefs(kind="couleur", theme=theme,
                                             couleur=couleur))
                self.assertGreaterEqual(r.contraste, SEUIL_AA, (theme, couleur))
                self.assertGreaterEqual(r.voile_alpha, VOILE_MIN)

    def test_repli_bleu_royal_sur_invalide(self):
        for theme, royal in (("clair", ROYAL_CLAIR), ("sombre", ROYAL_SOMBRE)):
            r = resoudre(BackgroundPrefs(kind="couleur", theme=theme,
                                         couleur="pas-une-couleur"))
            self.assertTrue(r.repli)
            self.assertEqual(r.couleur_fond, royal)
            self.assertGreaterEqual(r.contraste, SEUIL_AA)
        r = resoudre("nimporte quoi")
        self.assertTrue(r.repli)
        self.assertEqual(r.couleur_fond, ROYAL_CLAIR)

    def test_asset_absent_ou_licence_revoquee_repli(self):
        r = resoudre(prefs_photo(), hashes_disponibles=set())
        self.assertTrue(r.repli)
        self.assertIn("asset_absent_localement", r.raisons)
        r = resoudre(prefs_photo(), hashes_disponibles={HASH})
        self.assertFalse(r.repli)
        r = resoudre(prefs_photo(), licences_revoquees={"personnelle"})
        self.assertTrue(r.repli)
        self.assertIn("licence_revoquee", r.raisons)

    def test_reduced_motion_fige_video_et_trend(self):
        r = resoudre(prefs_video(), reduced_motion=True)
        self.assertFalse(r.animation)
        self.assertIn("reduced_motion_fige", r.raisons)
        self.assertTrue(resoudre(prefs_video()).animation)
        trend = BackgroundPrefs(kind="trend", couleur=ROYAL_CLAIR,
                                motif="orbes", tactile=True, intensite=0.8)
        self.assertTrue(resoudre(trend).animation)
        self.assertFalse(resoudre(trend, reduced_motion=True).animation)
        # Tactile ou non, le fond ne capte jamais le pointeur.
        self.assertEqual(resoudre(trend).pointer_events, "none")


class RefusAssetTest(unittest.TestCase):
    def assert_refuse(self, prefs, code):
        v = valider(prefs)
        self.assertFalse(v.ok)
        self.assertIn(code, v.codes)
        self.assertTrue(resoudre(prefs).repli)  # fail-closed, pas d'exception

    def test_licence_absente_ou_inconnue(self):
        for licence in (None, "", "inconnue", "proprietaire", "CC0"):
            self.assert_refuse(
                BackgroundPrefs(kind="photo", asset=photo(licence=licence)),
                "licence_absente_ou_inconnue")

    def test_dimensions_excessives_photo_et_video(self):
        self.assert_refuse(BackgroundPrefs(
            kind="photo", asset=photo(largeur=8193, hauteur=10)),
            "dimensions_excessives")
        self.assert_refuse(BackgroundPrefs(  # chaque côté OK, pixels non
            kind="photo", asset=photo(largeur=8192, hauteur=8192)),
            "dimensions_excessives")
        self.assert_refuse(BackgroundPrefs(
            kind="video", asset=video(largeur=3841)), "dimensions_excessives")
        self.assert_refuse(BackgroundPrefs(
            kind="video", asset=video(hauteur=2161)), "dimensions_excessives")
        self.assert_refuse(BackgroundPrefs(
            kind="photo", asset=photo(octets=25 * 1024**2 + 1)),
            "fichier_trop_lourd")
        # Bornes exactes acceptées.
        self.assertTrue(valider(BackgroundPrefs(
            kind="photo", asset=photo(largeur=7680, hauteur=4320,
                                      octets=25 * 1024**2))).ok)
        self.assertTrue(valider(BackgroundPrefs(
            kind="video", asset=video(largeur=3840, hauteur=2160))).ok)

    def test_video_audio_boucle_duree_fps(self):
        for kw, code in (({"audio": True}, "video_avec_audio_ou_inconnu"),
                         ({"audio": None}, "video_avec_audio_ou_inconnu"),
                         ({"boucle": False}, "video_sans_boucle"),
                         ({"boucle": None}, "video_sans_boucle"),
                         ({"duree_s": 60.1}, "duree_hors_bornes"),
                         ({"duree_s": 0}, "duree_hors_bornes"),
                         ({"fps": 61}, "fps_hors_bornes"),
                         ({"fps": float("nan")}, "fps_hors_bornes")):
            self.assert_refuse(
                BackgroundPrefs(kind="video", asset=video(**kw)), code)
        self.assertTrue(valider(BackgroundPrefs(
            kind="video", asset=video(duree_s=60.0, fps=60.0))).ok)

    def test_hash_strict(self):
        for h in ("A" * 64, "a" * 63, "a" * 65, "g" * 64,
                  "/home/user/photo.jpg", "https://exemple.test/p.jpg",
                  "data:image/png;base64,AAAA", None, 123):
            self.assert_refuse(
                BackgroundPrefs(kind="photo", asset=photo(hash=h)),
                "hash_invalide")

    def test_types_pieges(self):
        # bool est un int en Python : refusé partout où un nombre est attendu.
        self.assert_refuse(BackgroundPrefs(
            kind="photo", asset=photo(largeur=True)), "dimensions_invalides")
        self.assert_refuse(BackgroundPrefs(
            kind="couleur", couleur="#123456", voile_demande=True),
            "voile_hors_bornes")
        for voile in (-0.1, 0.96, float("nan"), float("inf"), "0.5"):
            self.assert_refuse(BackgroundPrefs(
                kind="couleur", couleur="#123456", voile_demande=voile),
                "voile_hors_bornes")
        self.assert_refuse(BackgroundPrefs(kind="gif", couleur="#123456"),
                           "kind_inconnu")
        self.assert_refuse(BackgroundPrefs(kind="couleur", theme="auto",
                                           couleur="#123456"),
                           "theme_inconnu")
        self.assert_refuse(BackgroundPrefs(
            kind="trend", couleur=ROYAL_CLAIR, motif="neon"),
            "motif_inconnu")
        self.assert_refuse(BackgroundPrefs(
            kind="trend", couleur=ROYAL_CLAIR, motif="orbes",
            intensite=1.5), "intensite_hors_bornes")
        self.assert_refuse(BackgroundPrefs(
            kind="couleur", couleur="#123456", motif="orbes"),
            "champs_trend_sur_autre_fond")
        self.assert_refuse(replace(prefs_photo(), couleur="#123456"),
                           "couleur_sur_fond_asset")
        self.assert_refuse(BackgroundPrefs(kind="photo"), "asset_absent")
        self.assertFalse(valider(None).ok)
        self.assertFalse(valider({"kind": "couleur"}).ok)


class PersistanceChoixSeulTest(unittest.TestCase):
    def test_aller_retour_tous_kinds(self):
        cas = [
            BackgroundPrefs(kind="couleur", couleur="#123abc",
                            voile_demande=0.6),
            prefs_photo(theme="sombre"),
            prefs_video(),
            BackgroundPrefs(kind="trend", theme="sombre",
                            couleur=ROYAL_SOMBRE, motif="particules",
                            tactile=True, intensite=0.25),
        ]
        for prefs in cas:
            relu = deserialiser(serialiser(prefs))
            self.assertEqual(vers_dict(relu), vers_dict(prefs))
            self.assertLessEqual(len(serialiser(prefs).encode()),
                                 JSON_MAX_OCTETS)

    def test_aucune_donnee_asset_persistee(self):
        d = vers_dict(prefs_video())
        texte = serialiser(prefs_video())
        for interdit in ("chemin", "url", "nom", "data", "/", "\\"):
            self.assertNotIn(interdit, texte)
        self.assertEqual(set(d), {"schema", "kind", "theme", "voile", "asset"})
        self.assertEqual(d["asset"]["hash"], "b" * 64)

    def test_cles_inconnues_et_schema_refuses(self):
        d = vers_dict(prefs_photo())
        for mutation in (
                lambda x: x.update(chemin="/etc/passwd"),
                lambda x: x.update(url="https://exemple.test/p.jpg"),
                lambda x: x["asset"].update(nom="photo.jpg"),
                lambda x: x.update(schema=2),
                lambda x: x.update(schema=True),
                lambda x: x.pop("schema")):
            copie = copy.deepcopy(d)
            mutation(copie)
            with self.assertRaises(ErreurFond):
                depuis_dict(copie)

    def test_json_invalide_ou_trop_gros(self):
        for texte in ("", "{pas du json", "[]", "42", None, 42,
                      "x" * (JSON_MAX_OCTETS + 1)):
            with self.assertRaises(ErreurFond):
                deserialiser(texte)

    def test_persister_invalide_refuse(self):
        with self.assertRaises(ErreurFond):
            serialiser(BackgroundPrefs(kind="photo",
                                       asset=photo(licence=None)))

    def test_dict_mute_licence_retiree_refuse_a_la_relecture(self):
        d = vers_dict(prefs_photo())
        d["asset"]["licence"] = None
        with self.assertRaises(ErreurFond) as ctx:
            depuis_dict(d)
        self.assertIn("licence_absente_ou_inconnue", ctx.exception.codes)


if __name__ == "__main__":
    unittest.main()
