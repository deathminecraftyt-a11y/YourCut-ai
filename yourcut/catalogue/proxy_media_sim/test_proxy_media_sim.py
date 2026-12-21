"""Tests du prototype proxy_media_sim — fixtures mémoire seulement."""
import hashlib
import json
import unittest
from fractions import Fraction

from yourcut.catalogue.proxy_media_sim import sim
from yourcut.catalogue.proxy_media_sim.sim import (
    AssetOriginal, Clip, Proxy, RegistreProxy, fixtures,
)


def registre():
    r = RegistreProxy()
    for a in fixtures():
        r.deposer_original(a)
    return r


def demande(asset, preset="mobile_720", **extra):
    d = {"asset_id": asset.asset_id, "asset_sha256": asset.sha256,
         "preset": preset}
    d.update(extra)
    return d


UHD, VERTICAL, NTSC, PETIT = fixtures()


class TestCreationLieeHash(unittest.TestCase):
    def test_proxy_uhd_borne_mobile_lie_au_hash(self):
        r = registre()
        res = r.creer_proxy(demande(UHD))
        self.assertEqual((res.statut, res.code), ("ok", "proxy_cree"))
        p = res.proxy
        self.assertEqual((p.largeur, p.hauteur), (1280, 720))
        self.assertEqual(p.fps, Fraction(30))
        self.assertEqual((p.asset_id, p.asset_sha256, p.asset_version),
                         (UHD.asset_id, UHD.sha256, 1))
        self.assertEqual(p.duree_images_original, 3600)
        serialise = json.dumps(res.to_dict())
        for interdit in ("path", "chemin", "/tmp", ".mp4"):
            self.assertNotIn(interdit, serialise)

    def test_vertical_et_ntsc_et_sans_upscale(self):
        r = registre()
        p = r.creer_proxy(demande(VERTICAL, "mobile_360")).proxy
        self.assertEqual((p.largeur, p.hauteur, p.fps),
                         (360, 640, Fraction(30)))
        p = r.creer_proxy(demande(NTSC)).proxy
        self.assertEqual(p.fps, Fraction(30000, 1001))  # ratio entier 2
        p = r.creer_proxy(demande(PETIT, "mobile_720")).proxy
        self.assertEqual((p.largeur, p.hauteur), (640, 360))  # pas d'upscale

    def test_idempotent_et_deterministe(self):
        a = registre().creer_proxy(demande(UHD)).proxy
        b = registre().creer_proxy(demande(UHD)).proxy
        self.assertEqual(a, b)  # fixtures + id dérivé déterministes
        r = registre()
        r.creer_proxy(demande(UHD))
        r.creer_proxy(demande(UHD))
        self.assertEqual(len(r), 1)

    def test_custom_valide(self):
        res = registre().creer_proxy({
            "asset_id": UHD.asset_id, "asset_sha256": UHD.sha256,
            "largeur": 960, "hauteur": 540, "fps_num": 15, "fps_den": 1})
        self.assertEqual(res.statut, "ok")
        self.assertEqual(res.proxy.fps, Fraction(15))


class TestRefus(unittest.TestCase):
    def assertRefus(self, res, code):
        self.assertEqual((res.statut, res.code), ("refuse", code))

    def test_hash_divergent_et_invalide_et_asset_inconnu(self):
        r = registre()
        autre = hashlib.sha256(b"autre").hexdigest()
        self.assertRefus(r.creer_proxy(demande(UHD, asset_sha256=autre)),
                         "hash_divergent")
        self.assertRefus(r.creer_proxy(demande(UHD, asset_sha256="XYZ")),
                         "hash_invalide")
        self.assertRefus(r.creer_proxy(demande(
            UHD, asset_id="asset_absent_un")), "asset_inconnu")

    def test_chemin_libre_refuse_nommement(self):
        r = registre()
        for cle in ("path", "chemin", "proxy_path", "output_path", "url",
                    "ffmpeg_args"):
            self.assertRefus(r.creer_proxy(demande(UHD, **{cle: "/tmp/x"})),
                             "chemin_libre_interdit")
        clip = Clip("clip_1", UHD.asset_id, 0, 60, 0)
        self.assertRefus(r.resoudre_clip(clip, "/tmp/proxy.mp4"),
                         "chemin_libre_interdit")
        self.assertRefus(r.resoudre_clip(clip, "auto"), "source_inconnue")

    def test_entrees_hostiles_sans_exception(self):
        r = registre()
        for mauvaise in (None, [], "x", 42, {1: "x"},
                         demande(UHD, preset=["mobile_720"]),
                         demande(UHD, preset=None),
                         demande(UHD, qualite=23),
                         {"asset_id": UHD.asset_id}):
            res = r.creer_proxy(mauvaise)
            self.assertEqual(res.statut, "refuse", mauvaise)
        self.assertRefus(r.creer_proxy(demande(UHD, preset="mobile_4k")),
                         "preset_inconnu")

    def test_resolution_bornee(self):
        r = registre()
        base = {"asset_id": UHD.asset_id, "asset_sha256": UHD.sha256,
                "fps_num": 30, "fps_den": 1}
        cas = [
            ({"largeur": 1920, "hauteur": 1080}, "resolution_hors_bornes"),
            ({"largeur": 1280, "hauteur": 1280}, "resolution_hors_bornes"),
            ({"largeur": 1279, "hauteur": 720}, "resolution_impaire"),
            ({"largeur": True, "hauteur": 720}, "resolution_invalide"),
            ({"largeur": "1280", "hauteur": 720}, "resolution_invalide"),
            ({"largeur": 1280, "hauteur": 540}, "ratio_non_preserve"),
            ({"largeur": 10 ** 9, "hauteur": 720},
             "resolution_hors_bornes"),
        ]
        for geo, code in cas:
            self.assertRefus(r.creer_proxy({**base, **geo}), code)

    def test_upscale_refuse(self):
        res = registre().creer_proxy({
            "asset_id": PETIT.asset_id, "asset_sha256": PETIT.sha256,
            "largeur": 1280, "hauteur": 720, "fps_num": 24, "fps_den": 1})
        self.assertRefus(res, "upscale_interdit")

    def test_fps_borne_et_ratio_entier(self):
        r = registre()
        base = {"asset_id": UHD.asset_id, "asset_sha256": UHD.sha256,
                "largeur": 1280, "hauteur": 720}
        cas = [
            ({"fps_num": 60, "fps_den": 1}, "fps_hors_bornes"),
            ({"fps_num": 5, "fps_den": 1}, "fps_hors_bornes"),
            ({"fps_num": 25, "fps_den": 1}, "fps_ratio_non_entier"),
            ({"fps_num": 30.0, "fps_den": 1}, "fps_invalide"),
            ({"fps_num": 30, "fps_den": 0}, "fps_invalide"),
            ({"fps_num": True, "fps_den": 1}, "fps_invalide"),
        ]
        for fps, code in cas:
            self.assertRefus(r.creer_proxy({**base, **fps}), code)

    def test_type_sans_proxy(self):
        r = RegistreProxy()
        audio = AssetOriginal("asset_audio_un", "a" * 64, 2, 2,
                              Fraction(1), 60, type_media="audio")
        r.deposer_original(audio)
        self.assertRefus(r.creer_proxy(demande(audio)),
                         "type_media_sans_proxy")


class TestBasculeSansPerte(unittest.TestCase):
    def test_proxy_original_meme_identite_timeline(self):
        r = registre()
        r.creer_proxy(demande(UHD))
        clip = Clip("clip_intro", UHD.asset_id, 120, 900, 480)
        proxy = r.resoudre_clip(clip, "proxy").clip
        original = r.resoudre_clip(clip, "original").clip
        self.assertEqual(proxy.identite_timeline(),
                         original.identite_timeline())
        self.assertEqual(proxy.identite_timeline(),
                         ("clip_intro", UHD.asset_id, 120, 900, 480))
        self.assertEqual((proxy.source, proxy.largeur, proxy.fps),
                         ("proxy", 1280, Fraction(30)))
        self.assertEqual((original.source, original.proxy_id,
                          original.largeur, original.fps),
                         ("original", None, 3840, Fraction(60)))
        # Aller-retour : aucun déplacement de temps.
        self.assertEqual(r.resoudre_clip(clip, "proxy").clip, proxy)

    def test_proxy_absent_mais_original_ok(self):
        r = registre()
        clip = Clip("clip_1", UHD.asset_id, 0, 60, 0)
        self.assertEqual(r.resoudre_clip(clip, "proxy").code,
                         "proxy_absent")
        self.assertEqual(r.resoudre_clip(clip, "original").statut, "ok")

    def test_clip_hors_limites(self):
        r = registre()
        r.creer_proxy(demande(UHD))
        for clip in (Clip("c", UHD.asset_id, -1, 60, 0),
                     Clip("c", UHD.asset_id, 60, 60, 0),
                     Clip("c", UHD.asset_id, 0, 3601, 0),
                     Clip("c", UHD.asset_id, 0, 60, -1),
                     Clip("c", UHD.asset_id, True, 60, 0),
                     Clip("", UHD.asset_id, 0, 60, 0)):
            self.assertEqual(r.resoudre_clip(clip, "proxy").statut,
                             "refuse", clip)


class TestPerimeEtDivergent(unittest.TestCase):
    def test_remplacement_original_proxy_perime(self):
        r = registre()
        r.creer_proxy(demande(UHD))
        clip = Clip("clip_1", UHD.asset_id, 0, 60, 0)
        v2 = AssetOriginal(UHD.asset_id,
                           hashlib.sha256(b"fixture:v2").hexdigest(),
                           3840, 2160, Fraction(60), 3600, version=2)
        r.deposer_original(v2)
        res = r.resoudre_clip(clip, "proxy")
        self.assertEqual((res.statut, res.code),
                         ("refuse", "proxy_perime"))
        # L'original reste résoluble, l'ancien hash est divergent,
        # et régénérer sur v2 débloque la bascule.
        self.assertEqual(r.resoudre_clip(clip, "original").statut, "ok")
        self.assertEqual(r.creer_proxy(demande(UHD)).code, "hash_divergent")
        self.assertEqual(r.creer_proxy(demande(v2)).statut, "ok")
        self.assertEqual(r.resoudre_clip(clip, "proxy").statut, "ok")

    def test_proxy_altere_meme_version_hash_divergent(self):
        r = registre()
        r.deposer_proxy_fixture(Proxy(
            "proxy_altere", UHD.asset_id, "b" * 64, 1, 1280, 720,
            Fraction(30), 3600))
        res = r.resoudre_clip(Clip("clip_1", UHD.asset_id, 0, 60, 0),
                              "proxy")
        self.assertEqual((res.statut, res.code),
                         ("refuse", "hash_divergent"))


class TestEstimation(unittest.TestCase):
    def test_intervalle_borne_et_monotone(self):
        r = registre()
        petit = r.estimer(demande(UHD, "mobile_360")).estimation
        grand = r.estimer(demande(UHD, "mobile_720")).estimation
        for bas, haut in (petit, grand):
            self.assertLess(0, bas)
            self.assertLess(bas, haut)
        self.assertLess(petit[1], grand[1])
        # 60 s en 720p30 : ordre de grandeur documenté, pas une promesse.
        self.assertTrue(5_000_000 < grand[0] < grand[1] < 60_000_000)

    def test_estimation_meme_refus_que_creation(self):
        r = registre()
        self.assertEqual(r.estimer(demande(UHD, path="/tmp/x")).code,
                         "chemin_libre_interdit")
        self.assertEqual(
            r.estimer(demande(UHD, asset_sha256="c" * 64)).code,
            "hash_divergent")

    def test_bornes_contrat(self):
        self.assertEqual(sim.PROXY_MAX_PIXELS, 921600)
        self.assertEqual(sim.PROXY_MAX_FPS, Fraction(30))
        self.assertEqual(set(sim.PRESETS),
                         {"mobile_360", "mobile_540", "mobile_720"})


class TestPasseCritique(unittest.TestCase):
    """Trous trouvés par la passe adversariale, corrigés avec preuve."""

    def test_plusieurs_proxies_ambigu_sans_id_explicite(self):
        r = registre()
        r.creer_proxy(demande(UHD, "mobile_360"))
        grand = r.creer_proxy(demande(UHD, "mobile_720")).proxy
        clip = Clip("clip_1", UHD.asset_id, 0, 60, 0)
        self.assertEqual(r.resoudre_clip(clip, "proxy").code,
                         "proxy_ambigu")
        res = r.resoudre_clip(clip, "proxy", proxy_id=grand.proxy_id)
        self.assertEqual((res.statut, res.clip.largeur), ("ok", 1280))
        self.assertEqual(
            r.resoudre_clip(clip, "proxy",
                            proxy_id="proxy_absent").code, "proxy_inconnu")
        self.assertEqual(
            r.resoudre_clip(clip, "proxy",
                            proxy_id="/tmp/x.mp4").code,
            "chemin_libre_interdit")

    def test_fixture_proxy_hors_bornes_impossible(self):
        for geo in ((7680, 4320, Fraction(30)), (1280, 720, Fraction(60)),
                    (1279, 720, Fraction(30))):
            with self.assertRaises(ValueError):
                Proxy("proxy_x", UHD.asset_id, UHD.sha256, 1,
                      geo[0], geo[1], geo[2], 3600)

    def test_proxy_incoherent_duree(self):
        r = registre()
        r.deposer_proxy_fixture(Proxy(
            "proxy_court", UHD.asset_id, UHD.sha256, 1, 1280, 720,
            Fraction(30), 100))  # durée != original, même hash/version
        res = r.resoudre_clip(Clip("clip_1", UHD.asset_id, 0, 60, 0),
                              "proxy")
        self.assertEqual(res.code, "proxy_incoherent")

    def test_clip_id_chemin_et_entiers_geants_refuses(self):
        r = registre()
        r.creer_proxy(demande(UHD))
        for clip in (Clip("../../etc/passwd", UHD.asset_id, 0, 60, 0),
                     Clip("clip_1", UHD.asset_id, 0, 60, 10 ** 30),
                     Clip("clip_1", UHD.asset_id, 0, 10 ** 30, 0)):
            self.assertEqual(r.resoudre_clip(clip, "proxy").statut,
                             "refuse", clip)


if __name__ == "__main__":
    unittest.main()
