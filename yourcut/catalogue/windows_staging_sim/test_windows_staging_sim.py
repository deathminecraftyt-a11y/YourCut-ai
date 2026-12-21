"""Tests du prototype staging Windows anti faux-vert (fixtures mémoire/tmp)."""
import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

from yourcut.catalogue.windows_staging_sim import (
    BINAIRES_ATTENDUS, CREDIT, TAILLE_MIN_DEFAUT,
    charger_dossier, detecter_python, format_rapport, valider_staging,
)


def faux_pe(taille=TAILLE_MIN_DEFAUT, machine=0x8664, graine=b"\x00"):
    data = bytearray(graine * taille)
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\x00\x00"
    struct.pack_into("<H", data, 0x84, machine)
    return bytes(data)


def fausse_ico(tailles=9):
    entrees = b"".join(bytes([16 + i]) + b"\x00" * 15 for i in range(tailles))
    return b"\x00\x00\x01\x00" + struct.pack("<H", tailles) + entrees + b"PNGDATA"


def staging_valide():
    fichiers = {nom: faux_pe(graine=bytes([i + 1]))
                for i, nom in enumerate(BINAIRES_ATTENDUS)}
    fichiers["yourcut.ico"] = fausse_ico()
    fichiers["licence-fr.rtf"] = (
        "{\\rtf1\\ansi Licence YourCut. " + CREDIT +
        " Vente du logiciel interdite.}").encode()
    fichiers["NOTICE"] = (CREDIT + "\nVente interdite.\n").encode()
    pins = {nom: hashlib.sha256(fichiers[nom]).hexdigest()
            for nom in BINAIRES_ATTENDUS}
    return fichiers, pins


def codes(verdict):
    return {i.code for i in verdict.issues}


class TestStagingSim(unittest.TestCase):
    def valider(self, fichiers, pins, **kw):
        kw.setdefault("python_disponible", True)
        return valider_staging(fichiers, pins, **kw)

    def test_stage_only_valide_mais_jamais_pret_wix(self):
        f, p = staging_valide()
        v = self.valider(f, p, mode="stage_only")
        self.assertTrue(v.ok, format_rapport(v))
        self.assertEqual(v.statut, "STAGING_VALIDE_PAS_PREUVE_WIX")
        self.assertFalse(v.pret_wix)

    def test_complet_simule_ne_prouve_pas_wix_non_plus(self):
        f, p = staging_valide()
        v = self.valider(f, p, mode="complet_simule")
        self.assertTrue(v.ok, format_rapport(v))
        self.assertFalse(v.pret_wix)

    def test_faux_exe_4_octets_refuse_meme_hash_epingle(self):
        # Le faux vert historique : 4D 5A 90 00 passait le staging réel.
        f, p = staging_valide()
        faux = b"\x4d\x5a\x90\x00"
        for nom in BINAIRES_ATTENDUS:
            f[nom] = faux
            p[nom] = hashlib.sha256(faux).hexdigest()
        v = self.valider(f, p)
        self.assertFalse(v.ok)
        self.assertIn("TAILLE_IMPLAUSIBLE", codes(v))
        self.assertIn("PE_INVALIDE", codes(v))

    def test_rtf_absent_refuse(self):
        f, p = staging_valide()
        del f["licence-fr.rtf"]
        v = self.valider(f, p)
        self.assertFalse(v.ok)
        self.assertIn("RTF_ABSENT", codes(v))

    def test_hash_divergent_refuse(self):
        f, p = staging_valide()
        p[BINAIRES_ATTENDUS[0]] = "0" * 64
        v = self.valider(f, p)
        self.assertFalse(v.ok)
        self.assertIn("HASH_DIVERGENT", codes(v))

    def test_python_absent_refus_fail_closed(self):
        f, p = staging_valide()
        v = self.valider(f, p, python_disponible=False)
        self.assertFalse(v.ok)
        self.assertIn("PYTHON_ABSENT", codes(v))

    def test_icone_absente_refusee(self):
        f, p = staging_valide()
        del f["yourcut.ico"]
        self.assertIn("ICONE_ABSENTE", codes(self.valider(f, p)))

    def test_notice_absente_refusee(self):
        f, p = staging_valide()
        del f["NOTICE"]
        self.assertIn("NOTICE_ABSENTE", codes(self.valider(f, p)))

    def test_notice_sans_credit_refusee(self):
        f, p = staging_valide()
        f["NOTICE"] = b"notice quelconque\n"
        self.assertIn("NOTICE_INVALIDE", codes(self.valider(f, p)))

    def test_rtf_placeholder_sans_credit_refuse(self):
        f, p = staging_valide()
        f["licence-fr.rtf"] = b"{\\rtf1 TODO}"
        self.assertIn("RTF_INVALIDE", codes(self.valider(f, p)))

    def test_hash_non_epingle_refuse(self):
        f, p = staging_valide()
        del p[BINAIRES_ATTENDUS[1]]
        self.assertIn("HASH_NON_EPINGLE", codes(self.valider(f, p)))

    def test_hash_epingle_malforme_refuse(self):
        f, p = staging_valide()
        p[BINAIRES_ATTENDUS[1]] = "pas-un-hash"
        self.assertIn("HASH_EPINGLE_MALFORME", codes(self.valider(f, p)))

    def test_mz_gonfle_sans_pe_refuse(self):
        f, p = staging_valide()
        gonfle = b"MZ" + b"\x00" * (TAILLE_MIN_DEFAUT - 2)
        f[BINAIRES_ATTENDUS[0]] = gonfle
        p[BINAIRES_ATTENDUS[0]] = hashlib.sha256(gonfle).hexdigest()
        self.assertIn("PE_INVALIDE", codes(self.valider(f, p)))

    def test_machine_x86_refusee(self):
        f, p = staging_valide()
        exe = faux_pe(machine=0x014C)
        f[BINAIRES_ATTENDUS[0]] = exe
        p[BINAIRES_ATTENDUS[0]] = hashlib.sha256(exe).hexdigest()
        self.assertIn("MACHINE_NON_X64", codes(self.valider(f, p)))

    def test_magic_absent_refuse(self):
        f, p = staging_valide()
        exe = bytearray(faux_pe())
        exe[0:4] = b"\x7fELF"
        f[BINAIRES_ATTENDUS[0]] = bytes(exe)
        p[BINAIRES_ATTENDUS[0]] = hashlib.sha256(bytes(exe)).hexdigest()
        self.assertIn("MAGIC_MZ_ABSENT", codes(self.valider(f, p)))

    def test_exe_inattendu_non_epingle_refuse(self):
        f, p = staging_valide()
        f["surprise.exe"] = faux_pe()
        self.assertIn("BINAIRE_INATTENDU", codes(self.valider(f, p)))

    def test_binaire_manquant_refuse(self):
        f, p = staging_valide()
        del f[BINAIRES_ATTENDUS[2]]
        self.assertIn("BINAIRE_MANQUANT", codes(self.valider(f, p)))

    def test_doublon_casse_windows_refuse(self):
        f, p = staging_valide()
        f["notice"] = f["NOTICE"]
        self.assertIn("NOM_INVALIDE", codes(self.valider(f, p)))

    def test_chemin_traversant_refuse(self):
        f, p = staging_valide()
        f["../evil.exe"] = faux_pe()
        self.assertIn("NOM_INVALIDE", codes(self.valider(f, p)))

    def test_mode_inconnu_refuse(self):
        f, p = staging_valide()
        v = self.valider(f, p, mode="pret_wix")
        self.assertFalse(v.ok)
        self.assertIn("MODE_INCONNU", codes(v))
        self.assertFalse(v.pret_wix)

    def test_icone_tailles_insuffisantes_refusee(self):
        f, p = staging_valide()
        f["yourcut.ico"] = fausse_ico(tailles=3)
        self.assertIn("ICONE_INVALIDE", codes(self.valider(f, p)))

    def test_icone_tronquee_refusee(self):
        f, p = staging_valide()
        f["yourcut.ico"] = b"\x00\x00\x01\x00" + struct.pack("<H", 9) + b"\x00" * 8
        self.assertIn("ICONE_INVALIDE", codes(self.valider(f, p)))

    def test_taille_frontiere(self):
        f, p = staging_valide()  # exactement au seuil : passe (test 1)
        exe = faux_pe(taille=TAILLE_MIN_DEFAUT - 1)
        f[BINAIRES_ATTENDUS[0]] = exe
        p[BINAIRES_ATTENDUS[0]] = hashlib.sha256(exe).hexdigest()
        self.assertIn("TAILLE_IMPLAUSIBLE", codes(self.valider(f, p)))

    def test_entrees_non_bytes_ou_pin_non_str_refusees_sans_crash(self):
        f, p = staging_valide()
        f[BINAIRES_ATTENDUS[0]] = "pas des octets"
        p[BINAIRES_ATTENDUS[1]] = 12345
        v = self.valider(f, p)
        self.assertFalse(v.ok)
        self.assertIn("TYPE_INVALIDE", codes(v))
        self.assertIn("HASH_EPINGLE_MALFORME", codes(v))

    def test_detecter_python_fail_closed(self):
        self.assertFalse(detecter_python(which=lambda nom: None))
        self.assertTrue(detecter_python(which=lambda nom: "/usr/bin/python"))
        def boom(nom):
            raise OSError("which cassé")
        self.assertFalse(detecter_python(which=boom))

    def test_charger_dossier_tmp_et_symlink_refuse(self):
        f, p = staging_valide()
        with tempfile.TemporaryDirectory() as tmp:
            for nom, data in f.items():
                (Path(tmp) / nom).write_bytes(data)
            charges = charger_dossier(tmp)
            self.assertEqual(charges, f)
            self.assertTrue(self.valider(charges, p).ok)
            (Path(tmp) / "lien.exe").symlink_to(Path(tmp) / BINAIRES_ATTENDUS[0])
            with self.assertRaises(ValueError):
                charger_dossier(tmp)


if __name__ == "__main__":
    unittest.main()
