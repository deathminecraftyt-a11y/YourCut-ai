"""Tests du prototype asset_import_sim — fixtures mémoire seulement."""
import hashlib
import inspect
import json
import math
import unittest

from yourcut.catalogue.asset_import_sim import sim
from yourcut.catalogue.asset_import_sim.sim import (
    AssetEnAttente, BornesImport, RegistreImportConfine, detecter_format,
)

MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64
MOV = b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 64
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
WAV = b"RIFF" + b"\x24\x00\x00\x00" + b"WAVE" + b"\x00" * 32
MP3 = b"ID3" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32

PROBE_MP4 = {"format": "mp4", "codec": "h264", "duration_s": 12.5,
             "width": 1920, "height": 1080, "sample_rate_hz": 48000}


def empreinte(contenu):
    return hashlib.sha256(contenu).hexdigest()


def registre_avec(contenu=MP4, probe=None, nom="clip.mp4",
                  asset_id="asset_clip_un", bornes=None, **kwargs):
    registre = RegistreImportConfine(bornes or BornesImport(max_bytes=4096))
    registre.deposer(AssetEnAttente(
        asset_id, contenu, dict(probe or PROBE_MP4), nom, **kwargs))
    return registre


def demande(contenu=MP4, asset_id="asset_clip_un", licence="cc0", **extra):
    base = {"asset_id": asset_id, "sha256": empreinte(contenu),
            "licence": licence}
    base.update(extra)
    return base


class TestImportNominal(unittest.TestCase):
    def test_import_mp4_enregistrement_maitre_sans_chemin(self):
        registre = registre_avec(licence_enregistree="cc0")
        resultat = registre.importer(demande())
        self.assertEqual((resultat.statut, resultat.code),
                         ("importe", "importe"))
        asset = resultat.asset
        self.assertEqual((asset.format, asset.codec, asset.type_media),
                         ("mp4", "h264", "video"))
        self.assertEqual((asset.largeur, asset.hauteur, asset.duree_s),
                         (1920, 1080, 12.5))
        self.assertEqual(asset.licence_provenance,
                         "declaree_par_demandeur_non_verifiee")
        serialise = json.dumps(resultat.to_dict())
        for interdit in ("clip.mp4", "path", "chemin", "/tmp"):
            self.assertNotIn(interdit, serialise)
        self.assertEqual(len(registre), 1)
        self.assertEqual(registre.etat("asset_clip_un")["statut"], "importe")

    def test_extension_trompeuse_magic_bytes_font_foi(self):
        registre = registre_avec(nom="clip.png")
        resultat = registre.importer(demande())
        self.assertEqual(resultat.statut, "importe")
        self.assertEqual(resultat.asset.format, "mp4")
        self.assertEqual(resultat.asset.avertissements,
                         ("extension_trompeuse",))

    def test_extension_inconnue_avertissement_pas_refus(self):
        resultat = registre_avec(nom="clip.xyz").importer(demande())
        self.assertEqual(resultat.asset.avertissements,
                         ("extension_non_reconnue",))

    def test_formats_admis(self):
        cas = [
            (MOV, {"format": "mov", "codec": "prores", "duration_s": 3,
                   "width": 1280, "height": 720}, "mov", "video"),
            (WEBM, {"format": "webm", "codec": "vp9", "duration_s": 3,
                    "width": 1280, "height": 720}, "webm", "video"),
            (WAV, {"format": "wav", "codec": "pcm_s16le", "duration_s": 3,
                   "sample_rate_hz": 44100}, "wav", "audio"),
            (MP3, {"format": "mp3", "codec": "mp3", "duration_s": 3,
                   "sample_rate_hz": 44100}, "mp3", "audio"),
            (PNG, {"format": "png", "codec": "png", "width": 800,
                   "height": 600}, "png", "image"),
            (JPEG, {"format": "jpeg", "codec": "mjpeg", "width": 800,
                    "height": 600}, "jpeg", "image"),
        ]
        for contenu, probe, fmt, type_media in cas:
            with self.subTest(fmt=fmt):
                registre = registre_avec(contenu, probe, f"media.{fmt}")
                resultat = registre.importer(demande(contenu))
                self.assertEqual(resultat.statut, "importe", resultat)
                self.assertEqual(
                    (resultat.asset.format, resultat.asset.type_media),
                    (fmt, type_media))

    def test_taille_exactement_au_plafond_acceptee(self):
        bornes = BornesImport(max_bytes=len(MP4))
        resultat = registre_avec(bornes=bornes).importer(demande())
        self.assertEqual(resultat.statut, "importe")

    def test_duree_exactement_au_plafond_acceptee(self):
        bornes = BornesImport(max_bytes=4096, max_duree_s=12.5)
        resultat = registre_avec(bornes=bornes).importer(demande())
        self.assertEqual(resultat.statut, "importe")


class TestDeduplicationEtConflits(unittest.TestCase):
    def test_reimport_identique_idempotent(self):
        registre = registre_avec()
        registre.importer(demande())
        resultat = registre.importer(demande())
        self.assertEqual((resultat.statut, resultat.code),
                         ("deduplique", "deja_present"))
        self.assertEqual(len(registre), 1)

    def test_meme_hash_autre_id_deduplique_canonique(self):
        registre = registre_avec()
        registre.importer(demande())
        registre.deposer(AssetEnAttente(
            "asset_clip_deux", MP4, dict(PROBE_MP4), "copie.mp4"))
        resultat = registre.importer(demande(asset_id="asset_clip_deux"))
        self.assertEqual((resultat.statut, resultat.code),
                         ("deduplique", "doublon_hash"))
        self.assertEqual(resultat.asset.asset_id, "asset_clip_un")
        self.assertEqual(len(registre), 1)

    def test_meme_hash_licence_differente_refuse(self):
        registre = registre_avec()
        registre.importer(demande(licence="cc0"))
        registre.deposer(AssetEnAttente(
            "asset_clip_deux", MP4, dict(PROBE_MP4), "copie.mp4"))
        resultat = registre.importer(
            demande(asset_id="asset_clip_deux", licence="domaine_public"))
        self.assertEqual((resultat.statut, resultat.code),
                         ("refuse", "conflit_licence"))
        self.assertEqual(len(registre), 1)

    def test_meme_id_autre_hash_refuse_id_stable(self):
        registre = registre_avec()
        registre.importer(demande())
        autre = MP4 + b"\x01"
        registre.deposer(AssetEnAttente(
            "asset_clip_un", autre, dict(PROBE_MP4), "clip.mp4"))
        resultat = registre.importer(demande(autre))
        self.assertEqual(resultat.code, "conflit_asset_id")
        self.assertEqual(registre.obtenir("asset_clip_un").sha256,
                         empreinte(MP4))

    def test_meme_id_meme_hash_licence_changee_refuse(self):
        registre = registre_avec()
        registre.importer(demande(licence="cc0"))
        resultat = registre.importer(demande(licence="utilisateur_propre"))
        self.assertEqual(resultat.code, "conflit_licence")


class TestMediaManquantHonnete(unittest.TestCase):
    def test_manquant_rapport_sans_fabrication(self):
        registre = RegistreImportConfine()
        resultat = registre.importer(demande(asset_id="asset_absent_un"))
        self.assertEqual((resultat.statut, resultat.code),
                         ("media_manquant", "media_manquant"))
        self.assertIsNone(resultat.asset)
        self.assertEqual(len(registre), 0)
        etat = registre.etat("asset_absent_un")
        self.assertEqual(etat, {"asset_id": "asset_absent_un",
                                "statut": "media_manquant"})

    def test_en_attente_non_importe_sans_probe_exposee(self):
        registre = registre_avec()
        self.assertEqual(registre.etat("asset_clip_un"),
                         {"asset_id": "asset_clip_un",
                          "statut": "en_attente_non_importe"})

    def test_etat_asset_id_invalide(self):
        self.assertEqual(RegistreImportConfine().etat("../etc/passwd"),
                         {"asset_id": None, "statut": "asset_id_invalide"})


class TestRefusDemande(unittest.TestCase):
    def assert_refus(self, brut, code):
        resultat = registre_avec().importer(brut)
        self.assertEqual((resultat.statut, resultat.code), ("refuse", code),
                         resultat)
        return resultat

    def test_chemin_libre_champs(self):
        for champ in ("path", "file_path", "chemin", "url", "uri",
                      "filename", "source_path"):
            with self.subTest(champ=champ):
                self.assert_refus(demande(**{champ: "/tmp/clip.mp4"}),
                                  "chemin_libre_interdit")

    def test_asset_id_chemin_traversee_absolu_lecteur(self):
        for asset_id in ("../asset_clip", "/tmp/asset_clip",
                         "asset_clip/../secret", "C:\\asset_clip",
                         "~/asset_clip", "asset_clip\\secret"):
            with self.subTest(asset_id=asset_id):
                self.assert_refus(demande(asset_id=asset_id),
                                  "chemin_libre_interdit")

    def test_asset_id_hors_format(self):
        for asset_id in ("clip", "asset_", "asset_a", "asset_ab", "asset_A",
                         "asset clip",
                         "asset_clip\n", "asset_clïp", "asset_" + "a" * 100,
                         42, None):
            with self.subTest(asset_id=repr(asset_id)):
                self.assert_refus(demande(asset_id=asset_id),
                                  "asset_id_invalide")

    def test_hash_invalide(self):
        for h in ("0" * 63, "0" * 65, "g" * 64, empreinte(MP4).upper(),
                  empreinte(MP4) + "\n", "", 123, None):
            with self.subTest(h=repr(h)):
                brut = demande()
                brut["sha256"] = h
                self.assert_refus(brut, "hash_invalide")

    def test_champ_inconnu_et_manquant_et_non_objet(self):
        self.assert_refus(demande(extra="x"), "champ_inconnu")
        brut = demande()
        del brut["licence"]
        self.assert_refus(brut, "champ_manquant")
        for brut in (None, "asset_clip_un", [demande()], 42):
            self.assert_refus(brut, "demande_invalide")

    def test_licence_inconnue_ou_libre_refusee(self):
        for licence in ("inconnue", "autre", "CC0", "libre", "", None, 1):
            with self.subTest(licence=repr(licence)):
                self.assert_refus(demande(licence=licence),
                                  "licence_invalide")

    def test_attribution_requise_cc_by(self):
        self.assert_refus(demande(licence="cc_by"), "attribution_manquante")
        self.assert_refus(demande(licence="cc_by_sa"),
                          "attribution_manquante")
        resultat = registre_avec().importer(
            demande(licence="cc_by", attribution="  Studio Exemple  "))
        self.assertEqual(resultat.statut, "importe")
        self.assertEqual(resultat.asset.attribution, "Studio Exemple")

    def test_attribution_invalide(self):
        for attribution in ("", "   ", "x" * 201, "ligne\ninjectee", 42):
            with self.subTest(attribution=repr(attribution)[:30]):
                self.assert_refus(
                    demande(licence="cc_by", attribution=attribution),
                    "attribution_invalide")


class TestRefusConfinementEtContenu(unittest.TestCase):
    def assert_refus_registre(self, registre, brut, code):
        resultat = registre.importer(brut)
        self.assertEqual((resultat.statut, resultat.code), ("refuse", code),
                         resultat)
        self.assertEqual(len(registre), 0)
        return resultat

    def test_symlink_refuse(self):
        registre = registre_avec(est_lien_symbolique=True)
        self.assert_refus_registre(registre, demande(),
                                   "lien_symbolique_interdit")

    def test_hors_racine_refuse(self):
        registre = registre_avec(resolu_dans_racine=False)
        self.assert_refus_registre(registre, demande(),
                                   "hors_racine_confinee")

    def test_nom_interne_traversee(self):
        for nom in ("../clip.mp4", "sous/clip.mp4", "sous\\clip.mp4",
                    "/tmp/clip.mp4", "C:clip.mp4", "..", ".", "",
                    "clip\x00.mp4", "x" * 256, "CON", "nul.mp4", "com1.wav",
                    "clip.mp4 ", "clip.mp4."):
            with self.subTest(nom=repr(nom)[:30]):
                registre = registre_avec(nom=nom)
                self.assert_refus_registre(registre, demande(),
                                           "traversee_chemin")

    def test_drapeaux_non_booleens(self):
        registre = registre_avec(est_lien_symbolique="non")
        self.assert_refus_registre(registre, demande(), "entree_invalide")

    def test_contenu_non_octets(self):
        for contenu in ("texte", bytearray(MP4), None, 42):
            with self.subTest(type=type(contenu).__name__):
                registre = RegistreImportConfine()
                registre.deposer(AssetEnAttente(
                    "asset_clip_un", contenu, dict(PROBE_MP4), "clip.mp4"))
                brut = demande()
                brut["sha256"] = "0" * 64
                self.assert_refus_registre(registre, brut, "entree_invalide")

    def test_media_vide_et_taille_excessive(self):
        registre = registre_avec(b"", nom="clip.mp4")
        self.assert_refus_registre(registre, demande(b""), "media_vide")
        bornes = BornesImport(max_bytes=len(MP4) - 1)
        registre = registre_avec(bornes=bornes)
        self.assert_refus_registre(registre, demande(), "taille_excessive")

    def test_taille_declaree_incoherente_ou_bool(self):
        registre = registre_avec(taille_declaree=len(MP4) + 1)
        self.assert_refus_registre(registre, demande(), "taille_incoherente")
        registre = registre_avec(taille_declaree=True)
        self.assert_refus_registre(registre, demande(), "entree_invalide")

    def test_hash_incoherent(self):
        registre = registre_avec()
        brut = demande()
        brut["sha256"] = "0" * 64
        self.assert_refus_registre(registre, brut, "hash_incoherent")

    def test_format_inconnu_malgre_extension(self):
        contenu = b"pas un media du tout, juste du texte......"
        registre = registre_avec(contenu, nom="clip.mp4")
        self.assert_refus_registre(registre, demande(contenu),
                                   "format_inconnu")

    def test_marque_ftyp_inconnue_et_riff_non_wave(self):
        for contenu in (b"\x00\x00\x00\x18ftypxxxx" + b"\x00" * 32,
                        b"RIFF" + b"\x00" * 4 + b"AVI " + b"\x00" * 32,
                        b"\x89PNG", b""):
            with self.subTest(debut=contenu[:12]):
                self.assertIsNone(detecter_format(contenu))

    def test_licence_enregistree_incoherente(self):
        registre = registre_avec(licence_enregistree="cc_by")
        self.assert_refus_registre(
            registre, demande(licence="cc0"), "licence_incoherente")
        registre = registre_avec(licence_enregistree="inconnue")
        self.assert_refus_registre(registre, demande(), "entree_invalide")


class TestRefusProbeBornee(unittest.TestCase):
    def assert_refus_probe(self, probe, code, contenu=MP4, nom="clip.mp4"):
        registre = registre_avec(contenu, probe, nom)
        resultat = registre.importer(demande(contenu))
        self.assertEqual((resultat.statut, resultat.code), ("refuse", code),
                         resultat)
        self.assertEqual(len(registre), 0)

    def test_probe_format_contredit_magic_bytes(self):
        self.assert_refus_probe({**PROBE_MP4, "format": "webm"},
                                "probe_incoherente")
        self.assert_refus_probe({"codec": "h264"}, "probe_incoherente")

    def test_probe_champ_inconnu_ou_non_objet(self):
        self.assert_refus_probe({**PROBE_MP4, "path": "/tmp/x"},
                                "probe_invalide")
        for probe in (None, "mp4", [("format", "mp4")]):
            registre = RegistreImportConfine()
            registre.deposer(AssetEnAttente(
                "asset_clip_un", MP4, probe, "clip.mp4"))
            self.assertEqual(registre.importer(demande()).code,
                             "probe_invalide")

    def test_codec_hors_liste_fermee(self):
        for codec in ("vp9", "inconnu", "", None, 264):
            with self.subTest(codec=repr(codec)):
                self.assert_refus_probe({**PROBE_MP4, "codec": codec},
                                        "codec_non_supporte")

    def test_duree_bornee(self):
        for duree in (0, -1, math.inf, math.nan, True, "12", None,
                      4 * 3600 + 0.1):
            with self.subTest(duree=repr(duree)):
                probe = dict(PROBE_MP4)
                if duree is None:
                    del probe["duration_s"]
                else:
                    probe["duration_s"] = duree
                self.assert_refus_probe(probe, "duree_invalide")

    def test_dimensions_bornees(self):
        for cle, valeur in (("width", 0), ("width", -1920),
                            ("width", 16385), ("height", 1080.0),
                            ("height", True), ("width", "1920")):
            with self.subTest(cle=cle, valeur=repr(valeur)):
                self.assert_refus_probe({**PROBE_MP4, cle: valeur},
                                        "dimensions_invalides")
        probe = dict(PROBE_MP4)
        del probe["height"]
        self.assert_refus_probe(probe, "dimensions_invalides")

    def test_frequence_bornee(self):
        for frequence in (0, 7999, 192001, 48000.0, True, "48000"):
            with self.subTest(frequence=repr(frequence)):
                self.assert_refus_probe(
                    {**PROBE_MP4, "sample_rate_hz": frequence},
                    "frequence_invalide")

    def test_matrice_type_media(self):
        # Audio avec dimensions, image avec durée : incohérent.
        self.assert_refus_probe(
            {"format": "wav", "codec": "pcm_s16le", "duration_s": 3,
             "sample_rate_hz": 44100, "width": 10},
            "probe_incoherente", WAV, "son.wav")
        self.assert_refus_probe(
            {"format": "png", "codec": "png", "width": 10, "height": 10,
             "duration_s": 1},
            "probe_incoherente", PNG, "image.png")
        # Audio sans fréquence requise.
        self.assert_refus_probe(
            {"format": "wav", "codec": "pcm_s16le", "duration_s": 3},
            "frequence_invalide", WAV, "son.wav")


class TestBornesEtPurete(unittest.TestCase):
    def test_bornes_invalides_erreur_programmation(self):
        for kwargs in ({"max_bytes": 0}, {"max_bytes": True},
                       {"max_duree_s": math.inf}, {"max_duree_s": -1},
                       {"max_dimension": 1.5}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    BornesImport(**kwargs)

    def test_depot_hote_invalide_ou_doublon(self):
        registre = registre_avec()
        with self.assertRaises(ValueError):
            registre.deposer(AssetEnAttente(
                "asset_clip_un", MP4, dict(PROBE_MP4), "clip.mp4"))
        with self.assertRaises(ValueError):
            registre.deposer(AssetEnAttente(
                "../secret", MP4, dict(PROBE_MP4), "clip.mp4"))

    def test_aucun_acces_systeme_dans_le_prototype(self):
        source = inspect.getsource(sim)
        for interdit in ("import os", "import sys", "subprocess",
                         "pathlib", "socket", "urllib", "open("):
            self.assertNotIn(interdit, source)

    def test_rapport_dedup_ne_fuit_pas_le_nom_interne(self):
        registre = registre_avec(nom="secret-interne.mp4")
        resultat = registre.importer(demande())
        self.assertNotIn("secret-interne",
                         json.dumps(resultat.to_dict()))


if __name__ == "__main__":
    unittest.main()
