"""Tests registre assets t25 : asset_id opaque, import approuvé copié par
hash, type sondé par contenu, limites, aucun chemin exposé.
Lancer : python3 -m unittest yourcut.core.tests.test_assets -v"""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from yourcut.core.assets import (
    AssetError, AssetRegistry, ImportApproval, sniff_content)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64
M4A = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 64
WAV = b"RIFF\x40\x00\x00\x00WAVEfmt " + b"\x00" * 32
ELF = b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 64
VTT = b"WEBVTT\n\n00:00.000 --> 00:01.000\nBonjour\n"
SRT = b"1\n00:00:00,000 --> 00:00:01,000\nBonjour\n"
CUBE = b'TITLE "x"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n'
PRESET = b'{"name": "shorts", "width": 1080}'


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "projet.yourcut"
        self.reg = AssetRegistry(self.root)
        self.user = ImportApproval.by_user()

    def write(self, name, data):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def import_png(self, name="photo.png", data=PNG, **kw):
        return self.reg.import_asset(
            self.write(name, data), project_id="yc_projet1",
            approval=self.user, **kw)

    # -- import nominal, copie par hash, opacité --------------------------
    def test_import_copie_par_hash_et_id_opaque(self):
        asset = self.import_png("rush plage (1).png")
        digest = hashlib.sha256(PNG).hexdigest()
        self.assertRegex(asset.asset_id, r"^asset_[A-Za-z0-9_-]{32,64}$")
        self.assertEqual((asset.kind, asset.format, asset.sha256, asset.size),
                         ("image", "png", digest, len(PNG)))
        self.assertEqual(asset.display_name, "rush plage (1).png")
        stored = self.reg.resolve_for_engine(asset.asset_id,
                                             project_id="yc_projet1")
        self.assertEqual(stored.name, f"{digest}.png")   # jamais le nom source
        self.assertEqual(stored.read_bytes(), PNG)
        # modifier la source après import ne change pas la copie
        self.write("rush plage (1).png", PNG + b"X")
        self.assertEqual(stored.read_bytes(), PNG)

    def test_aucun_chemin_expose(self):
        secret_dir = self.base / "dossier-prive"
        asset = self.reg.import_asset(
            self.write("dossier-prive/photo.png", PNG),
            project_id="yc_projet1", approval=self.user)
        public = json.dumps(asset.to_public_dict())
        for leaked in (str(self.base), str(self.root), "dossier-prive",
                       "assets/", "stored_name", "registry"):
            self.assertNotIn(leaked, public)
            self.assertNotIn(leaked, repr(asset))
            self.assertNotIn(leaked, repr(self.reg))
        # le fichier registre lui-même ne contient pas le chemin source
        registry_text = (self.root / "registry.json").read_text()
        self.assertNotIn(str(self.base), registry_text)
        self.assertNotIn("dossier-prive", registry_text)
        self.assertNotIn(str(secret_dir), registry_text)

    def test_display_name_traversal_neutralise(self):
        asset = self.import_png(display_name="../../etc/passwd")
        self.assertEqual(asset.display_name, "passwd")
        asset2 = self.reg.import_asset(
            self.write("b.png", PNG + b"2"), project_id="yc_projet1",
            approval=self.user, display_name="..\\..\\evil\x00.png")
        self.assertNotIn("/", asset2.display_name)
        self.assertNotIn("\\", asset2.display_name)
        self.assertNotIn("\x00", asset2.display_name)

    def test_persistance_et_dedup(self):
        a1 = self.import_png()
        a2 = self.import_png("copie.png")              # même contenu/projet
        self.assertEqual(a1.asset_id, a2.asset_id)
        other = self.reg.import_asset(                 # autre projet : id neuf
            self.write("c.png", PNG), project_id="yc_projet2",
            approval=self.user)
        self.assertNotEqual(a1.asset_id, other.asset_id)
        reopened = AssetRegistry(self.root)
        self.assertEqual(reopened.get(a1.asset_id, project_id="yc_projet1"),
                         a1)
        self.assertEqual(len(reopened.list_assets(project_id="yc_projet1")), 1)

    # -- approbation --------------------------------------------------------
    def test_import_sans_approbation_refuse(self):
        src = self.write("photo.png", PNG)
        for bad in (None, True, "user", {"approved_by": "user"}):
            with self.assertRaises(AssetError) as ctx:
                self.reg.import_asset(src, project_id="yc_projet1",
                                      approval=bad)
            self.assertEqual(ctx.exception.code, "not_approved")
        with self.assertRaises(AssetError):
            ImportApproval("ai")                       # plan sans hash
        with self.assertRaises(AssetError):
            ImportApproval.by_plan("pas-un-hash", "0" * 64)
        self.assertEqual(self.reg.list_assets(project_id="yc_projet1"), ())

    def test_approbation_plan_liee_au_hash(self):
        src = self.write("photo.png", PNG)
        digest = hashlib.sha256(PNG).hexdigest()
        ok = ImportApproval.by_plan("a" * 64, digest)
        asset = self.reg.import_asset(src, project_id="yc_projet1",
                                      approval=ok)
        self.assertEqual(asset.imported_by, "ai-plan:" + "a" * 64)
        with self.assertRaises(AssetError) as ctx:
            self.reg.import_asset(
                self.write("autre.png", PNG + b"9"), project_id="yc_projet1",
                approval=ImportApproval.by_plan("a" * 64, digest))
        self.assertEqual(ctx.exception.code, "hash_mismatch")

    # -- type sondé par contenu ---------------------------------------------
    def test_extension_mensongere_ignoree(self):
        asset = self.import_png("video.mp4")           # PNG nommé .mp4
        self.assertEqual((asset.kind, asset.format), ("image", "png"))
        stored = self.reg.resolve_for_engine(asset.asset_id,
                                             project_id="yc_projet1")
        self.assertTrue(stored.name.endswith(".png"))

    def test_executables_et_archives_refuses(self):
        payloads = [ELF, b"MZ\x90\x00" + b"\x00" * 64,
                    b"#!/bin/sh\nrm -rf /\n", b"PK\x03\x04" + b"\x00" * 64,
                    b"\x1f\x8b" + b"\x00" * 64,
                    b"\xca\xfe\xba\xbe" + b"\x00" * 64]
        for i, data in enumerate(payloads):
            with self.assertRaises(AssetError) as ctx:
                self.reg.import_asset(
                    self.write(f"piege{i}.mp4", data),
                    project_id="yc_projet1", approval=self.user, kind="video")
            self.assertEqual(ctx.exception.code, "unsupported_type")
        self.assertEqual(self.reg.list_assets(project_id="yc_projet1"), ())

    def test_kind_declare_doit_concorder(self):
        with self.assertRaises(AssetError) as ctx:
            self.import_png(kind="video")
        self.assertEqual(ctx.exception.code, "kind_mismatch")
        video = self.reg.import_asset(self.write("rush.bin", MP4),
                                      project_id="yc_projet1",
                                      approval=self.user, kind="video")
        self.assertEqual(video.format, "mp4")
        audio = self.reg.import_asset(self.write("voix.mp4", M4A),
                                      project_id="yc_projet1",
                                      approval=self.user)
        self.assertEqual((audio.kind, audio.format), ("audio", "m4a"))

    def test_formats_texte_par_contenu(self):
        cases = [(VTT, "captions", "webvtt"), (SRT, "captions", "srt"),
                 (CUBE, "lut", "cube")]
        for i, (data, kind, fmt) in enumerate(cases):
            asset = self.reg.import_asset(
                self.write(f"f{i}.bin", data), project_id="yc_projet1",
                approval=self.user)
            self.assertEqual((asset.kind, asset.format), (kind, fmt))
        preset = self.reg.import_asset(
            self.write("p.txt", PRESET), project_id="yc_projet1",
            approval=self.user, kind="preset")
        self.assertEqual(preset.format, "json")
        with self.assertRaises(AssetError):            # JSON ambigu sans kind
            self.reg.import_asset(self.write("p2.json", PRESET + b" "),
                                  project_id="yc_projet1", approval=self.user)
        with self.assertRaises(AssetError):            # JSON non-objet / cassé
            self.reg.import_asset(self.write("p3.json", b"[1,2,3]"),
                                  project_id="yc_projet1", approval=self.user,
                                  kind="preset")
        with self.assertRaises(AssetError):            # texte libre hors liste
            self.reg.import_asset(self.write("note.txt", b"bonjour le monde\n"),
                                  project_id="yc_projet1", approval=self.user)

    def test_sniff_unitaire(self):
        self.assertEqual(sniff_content(WAV).format, "wav")
        self.assertIsNone(sniff_content(ELF))
        self.assertIsNone(sniff_content(b"\x00\x01\x02\x03" * 8))
        self.assertIsNone(sniff_content(b"ab"))        # trop court

    # -- limites --------------------------------------------------------------
    def test_limite_taille_par_kind(self):
        reg = AssetRegistry(self.base / "petit.yourcut",
                            limits={"image": len(PNG)})
        reg.import_asset(self.write("ok.png", PNG), project_id="yc_p",
                         approval=self.user)
        with self.assertRaises(AssetError) as ctx:
            reg.import_asset(self.write("gros.png", PNG + b"X"),
                             project_id="yc_p", approval=self.user)
        self.assertEqual(ctx.exception.code, "too_large")
        # aucun temporaire abandonné après refus
        leftovers = [p.name for p in (self.base / "petit.yourcut" / "assets")
                     .iterdir() if p.name.startswith(".tmp-")]
        self.assertEqual(leftovers, [])
        with self.assertRaises(AssetError):            # limite absurde refusée
            AssetRegistry(self.base / "x.yourcut", limits={"image": 10**15})

    def test_quota_projet(self):
        reg = AssetRegistry(self.base / "quota.yourcut",
                            max_total_bytes_per_project=len(PNG) + 10)
        reg.import_asset(self.write("a.png", PNG), project_id="yc_p",
                         approval=self.user)
        with self.assertRaises(AssetError) as ctx:
            reg.import_asset(self.write("b.png", PNG + b"12345678901"),
                             project_id="yc_p", approval=self.user)
        self.assertEqual(ctx.exception.code, "quota_exceeded")

    def test_vide_repertoire_lien_absent_refuses(self):
        cases = [self.write("vide.png", b""),
                 self.base,                            # répertoire
                 self.base / "absent.png"]
        link = self.base / "lien.png"
        try:
            link.symlink_to(self.write("cible.png", PNG))
            cases.append(link)                         # lien symbolique
        except OSError:
            pass
        for src in cases:
            with self.assertRaises(AssetError) as ctx:
                self.reg.import_asset(src, project_id="yc_projet1",
                                      approval=self.user)
            self.assertNotIn(str(self.base), str(ctx.exception))

    def test_import_depuis_la_racine_refuse(self):
        self.import_png()
        with self.assertRaises(AssetError):
            self.reg.import_asset(self.root / "registry.json",
                                  project_id="yc_projet1", approval=self.user,
                                  kind="project")

    # -- IDOR, révocation, altération ---------------------------------------
    def test_idor_et_id_forge(self):
        asset = self.import_png()
        for pid in ("yc_projet2", "../etc", ""):
            with self.assertRaises(AssetError):
                self.reg.get(asset.asset_id, project_id=pid)
            with self.assertRaises(AssetError):
                self.reg.resolve_for_engine(asset.asset_id, project_id=pid)
        for forged in ("asset_" + "A" * 32, "../../etc/passwd",
                       "asset_court", "", None, 42):
            with self.assertRaises(AssetError):
                self.reg.get(forged, project_id="yc_projet1")

    def test_revocation(self):
        asset = self.import_png()
        revoked = self.reg.revoke(asset.asset_id, project_id="yc_projet1")
        self.assertTrue(revoked.revoked)
        self.assertEqual(self.reg.list_assets(project_id="yc_projet1"), ())
        with self.assertRaises(AssetError) as ctx:
            self.reg.resolve_for_engine(asset.asset_id, project_id="yc_projet1")
        self.assertEqual(ctx.exception.code, "revoked")
        # réimport du même contenu après révocation : nouvel id utilisable
        again = self.import_png("photo2.png")
        self.assertNotEqual(again.asset_id, asset.asset_id)
        self.reg.resolve_for_engine(again.asset_id, project_id="yc_projet1")

    def test_fichier_remplace_hash_divergent_refuse(self):
        asset = self.import_png()
        stored = self.reg.resolve_for_engine(asset.asset_id,
                                             project_id="yc_projet1")
        stored.write_bytes(PNG[:-1] + b"Z")            # même taille, altéré
        with self.assertRaises(AssetError) as ctx:
            self.reg.resolve_for_engine(asset.asset_id, project_id="yc_projet1")
        self.assertEqual(ctx.exception.code, "hash_mismatch")
        self.assertNotIn(str(self.base), str(ctx.exception))

    def test_registre_corrompu_fail_closed(self):
        self.import_png()
        (self.root / "registry.json").write_text("{pas du json")
        with self.assertRaises(AssetError) as ctx:
            AssetRegistry(self.root)
        self.assertEqual(ctx.exception.code, "registry_corrupt")
        # stored_name piégé (traversal) dans un registre forgé
        forged = {"version": 1, "assets": [{
            "asset_id": "asset_" + "A" * 32, "project_id": "yc_p",
            "display_name": "x", "kind": "image", "format": "png",
            "sha256": "0" * 64, "size": 10,
            "stored_name": "../../etc/passwd", "imported_by": "user",
            "imported_at": "2026-12-21T00:00:00+00:00", "licence": None,
            "storage": "copied", "revoked": False}]}
        (self.root / "registry.json").write_text(json.dumps(forged))
        with self.assertRaises(AssetError):
            AssetRegistry(self.root)

    @unittest.skipUnless(os.name == "posix", "permissions POSIX")
    def test_permissions_owner_only(self):
        self.import_png()
        self.assertEqual(os.stat(self.root).st_mode & 0o777, 0o700)
        self.assertEqual(
            os.stat(self.root / "registry.json").st_mode & 0o777, 0o600)



    def test_registry_probe_waveform_roundtrip_et_injection(self):
        # L14 : probe/waveform persistés, relus après réouverture,
        # registre forgé rejeté fermé (registry_corrupt).
        asset = self.import_png()
        probe = {"probe_status": "measured",
                 "probe_source": "ffprobe_deposit",
                 "container": "png_pipe", "has_video": True,
                 "has_audio": False, "width": 1, "height": 1,
                 "decode_status": "verified",
                 "waveform_status": "absent"}
        waveform = {"peaks": [0.0, 0.5, 1.0],
                    "source": "generated_at_deposit"}
        updated = self.reg.attach_probe(
            asset.asset_id, project_id="yc_projet1",
            probe=probe, waveform=waveform)
        self.assertEqual(updated.probe, probe)
        self.assertEqual(updated.waveform, waveform)
        reopened = AssetRegistry(self.root).get(
            asset.asset_id, project_id="yc_projet1")
        self.assertEqual(reopened.probe, probe)
        self.assertEqual(reopened.waveform, waveform)
        public = reopened.to_public_dict()
        public["probe"]["width"] = 999
        self.assertEqual(reopened.probe["width"], 1)  # copie, pas alias
        registry_file = self.root / "registry.json"
        original = registry_file.read_text()
        for forge in (
                lambda rec: rec["probe"].update({"chemin": "/etc/passwd"}),
                lambda rec: rec["probe"].update(
                    {"container": "/etc/passwd"}),
                lambda rec: rec["waveform"].update(
                    {"peaks": [0.5, 1.5]}),
                lambda rec: rec.update({"injection": True})):
            data = json.loads(original)
            forge(data["assets"][0])
            registry_file.write_text(json.dumps(data))
            with self.assertRaises(AssetError) as ctx:
                AssetRegistry(self.root)
            self.assertEqual(ctx.exception.code, "registry_corrupt")
        registry_file.write_text(original)
        self.assertEqual(
            AssetRegistry(self.root).get(
                asset.asset_id, project_id="yc_projet1").probe, probe)


if __name__ == "__main__":
    unittest.main()
