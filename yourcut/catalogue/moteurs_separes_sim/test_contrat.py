"""Tests du contrat moteurs séparés — fixtures seulement, rien n'est lancé."""

import math
import unittest
from dataclasses import replace
from pathlib import Path

from .contrat import (
    AssetDeclare,
    Champ,
    ManifesteMoteur,
    Operation,
    RefusContrat,
    RegistreAssets,
    RegistreMoteurs,
    construire_plan,
    manifestes_fixtures,
    registre_fixtures,
)

JOB = "job_" + "1" * 16
ASSET = "asset_" + "a" * 16
OUTPUT = "output_" + "d" * 16


def demande_valide(**surcharge):
    demande = {
        "engine_id": "mlt",
        "operation": "render",
        "job_id": JOB,
        "arguments": {
            "source": ASSET,
            "sortie": OUTPUT,
            "largeur": 1920,
            "hauteur": 1080,
            "fps": 30.0,
            "profil": "final",
        },
        "timeout_s": 600,
        "stdout_max_bytes": 1024 * 1024,
        "stderr_max_bytes": 1024 * 1024,
        "output_max_bytes": 1024 * 1024 * 1024,
    }
    demande.update(surcharge)
    return demande


class Base(unittest.TestCase):
    def setUp(self):
        self.moteurs, self.assets = registre_fixtures()

    def refus(self, code, demande):
        with self.assertRaises(RefusContrat) as ctx:
            construire_plan(demande, self.moteurs, self.assets)
        self.assertEqual(ctx.exception.code, code)


class TestPlanValide(Base):
    def test_plan_mlt_sans_shell_env_minimal(self):
        plan = construire_plan(demande_valide(), self.moteurs, self.assets)
        self.assertFalse(plan.shell)
        self.assertFalse(plan.execute)
        self.assertTrue(plan.kill_groupe)
        self.assertTrue(plan.drain_borne)
        self.assertEqual(plan.argv[0], "melt")
        self.assertIn(f"--source=job/{JOB}/assets/{ASSET}/clip.mp4", plan.argv)
        self.assertIn(f"--sortie=job/{JOB}/output/{OUTPUT}", plan.argv)
        self.assertEqual(plan.cwd_confine, f"job/{JOB}/work")
        self.assertEqual(
            set(plan.environnement),
            {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "TZ"},
        )
        self.assertEqual(plan.environnement["HOME"], f"job/{JOB}/home")
        self.assertEqual(plan.timeout_s, 600.0)

    def test_quatre_fixtures_declarees(self):
        ids = {m.engine_id for m in manifestes_fixtures()}
        self.assertEqual(ids, {"mlt", "blender", "obs", "kdenlive"})

    def test_binaire_observe_conforme_accepte(self):
        mlt = self.moteurs.obtenir("mlt")
        plan = construire_plan(
            demande_valide(
                binaire_observe={
                    "version": mlt.version_epinglee,
                    "sha256": mlt.sha256_binaire,
                }
            ),
            self.moteurs,
            self.assets,
        )
        self.assertEqual(plan.sha256_binaire, mlt.sha256_binaire)

    def test_env_ajustement_liste_fermee(self):
        plan = construire_plan(
            demande_valide(env={"LANG": "fr_FR.UTF-8"}),
            self.moteurs,
            self.assets,
        )
        self.assertEqual(plan.environnement["LANG"], "fr_FR.UTF-8")

    def test_argument_optionnel_absent(self):
        plan = construire_plan(
            {
                "engine_id": "obs",
                "operation": "record",
                "job_id": JOB,
                "arguments": {"sortie": OUTPUT, "duree_s": 60},
                "timeout_s": 120,
                "stdout_max_bytes": 1024,
                "stderr_max_bytes": 1024,
                "output_max_bytes": 1024,
            },
            self.moteurs,
            self.assets,
        )
        self.assertNotIn("--micro=true", plan.argv)


class TestRefusMoteurManifeste(Base):
    def test_moteur_non_declare(self):
        self.refus("moteur_non_declare", demande_valide(engine_id="ffmpeg"))
        self.refus("moteur_non_declare", demande_valide(engine_id=None))
        self.refus("moteur_non_declare", demande_valide(engine_id="../../melt"))

    def test_operation_non_declaree(self):
        self.refus("operation_non_declaree", demande_valide(operation="shell"))

    def test_licence_inconnue(self):
        base = manifestes_fixtures()[0]
        for licence in ("proprietary", "MIT", "", "GPL", None):
            with self.subTest(licence=licence):
                with self.assertRaises(RefusContrat) as ctx:
                    replace(base, licence_spdx=licence)
                self.assertEqual(ctx.exception.code, "licence_inconnue")

    def test_separation_et_code_copie_refuses(self):
        base = manifestes_fixtures()[0]
        for surcharge in (
            {"separation": "bibliotheque"},
            {"separation": "statique"},
            {"code_copie": True},
            {"sources_incluses": False},
            {"notice_incluse": False},
        ):
            with self.subTest(surcharge=surcharge):
                with self.assertRaises(RefusContrat):
                    replace(base, **surcharge)

    def test_version_non_epinglee(self):
        base = manifestes_fixtures()[0]
        for version in ("latest", ">=7.0", "7.x", "*", "7", "", None):
            with self.subTest(version=version):
                with self.assertRaises(RefusContrat) as ctx:
                    replace(base, version_epinglee=version)
                self.assertEqual(ctx.exception.code, "version_non_epinglee")

    def test_hash_invalide(self):
        base = manifestes_fixtures()[0]
        for h in ("0" * 64, "A" * 64, "abc", "", None):
            with self.subTest(h=h):
                with self.assertRaises(RefusContrat) as ctx:
                    replace(base, sha256_binaire=h)
                self.assertEqual(ctx.exception.code, "hash_binaire_invalide")

    def test_executable_chemin_refuse(self):
        base = manifestes_fixtures()[0]
        for exe in ("/usr/bin/melt", "../melt", "melt;rm", "-melt", "melt x"):
            with self.subTest(exe=exe):
                with self.assertRaises(RefusContrat):
                    replace(base, executable=exe)

    def test_moteur_duplique(self):
        with self.assertRaises(RefusContrat) as ctx:
            self.moteurs.declarer(manifestes_fixtures()[0])
        self.assertEqual(ctx.exception.code, "moteur_deja_declare")

    def test_binaire_observe_different(self):
        mlt = self.moteurs.obtenir("mlt")
        self.refus(
            "hash_observe_different",
            demande_valide(
                binaire_observe={
                    "version": mlt.version_epinglee,
                    "sha256": "f" * 64,
                }
            ),
        )
        self.refus(
            "version_observee_differente",
            demande_valide(
                binaire_observe={
                    "version": "9.9.9",
                    "sha256": mlt.sha256_binaire,
                }
            ),
        )


class TestRefusArguments(Base):
    def test_argument_libre(self):
        args = dict(demande_valide()["arguments"], extra="x")
        self.refus("argument_libre", demande_valide(arguments=args))

    def test_cles_libres_demande(self):
        for cle, valeur in (
            ("argv", ["melt", "-consumer"]),
            ("command", "melt; rm -rf /"),
            ("shell", True),
            ("cwd", "/etc"),
            ("kill_groupe", False),
            ("drain_borne", False),
        ):
            with self.subTest(cle=cle):
                self.refus("demande_cle_libre", demande_valide(**{cle: valeur}))

    def test_argument_requis_absent(self):
        args = dict(demande_valide()["arguments"])
        del args["fps"]
        self.refus("argument_requis_absent", demande_valide(arguments=args))

    def test_types_stricts(self):
        cas = [
            ("largeur", True),      # bool n'est pas un entier
            ("largeur", 1920.0),
            ("largeur", "1920"),
            ("fps", "30"),
            ("fps", True),
            ("profil", "rapide"),   # hors enum
            ("largeur", 8),         # sous le minimum
            ("largeur", 10**30),    # au-dessus du maximum
        ]
        for nom, valeur in cas:
            with self.subTest(nom=nom, valeur=valeur):
                args = dict(demande_valide()["arguments"], **{nom: valeur})
                with self.assertRaises(RefusContrat):
                    construire_plan(
                        demande_valide(arguments=args), self.moteurs, self.assets
                    )

    def test_reel_non_fini(self):
        for valeur in (math.nan, math.inf, -math.inf):
            with self.subTest(valeur=valeur):
                args = dict(demande_valide()["arguments"], fps=valeur)
                self.refus(
                    "argument_non_fini", demande_valide(arguments=args)
                )

    def test_texte_borne_refuse_shell_et_chemins(self):
        base = {
            "engine_id": "kdenlive",
            "operation": "render",
            "job_id": JOB,
            "timeout_s": 60,
            "stdout_max_bytes": 1024,
            "stderr_max_bytes": 1024,
            "output_max_bytes": 1024,
        }
        for texte in ("a;rm", "$(id)", "-option", "/etc/passwd", "a/b",
                      "a\\b", "..", "https://x", "a\nb", "x" * 65):
            with self.subTest(texte=texte):
                demande = dict(
                    base,
                    arguments={
                        "projet": "asset_" + "c" * 16,
                        "sortie": OUTPUT,
                        "libelle": texte,
                    },
                )
                with self.assertRaises(RefusContrat):
                    construire_plan(demande, self.moteurs, self.assets)


class TestRefusChemins(Base):
    def test_asset_chemin_brut_refuse(self):
        for source in ("/home/user/clip.mp4", "../clip.mp4", "clip.mp4",
                       "asset_" + "a" * 16 + "/../secret", "file:///etc/passwd"):
            with self.subTest(source=source):
                args = dict(demande_valide()["arguments"], source=source)
                self.refus(
                    "asset_id_invalide", demande_valide(arguments=args)
                )

    def test_asset_non_declare(self):
        args = dict(
            demande_valide()["arguments"], source="asset_" + "e" * 16
        )
        self.refus("asset_non_declare", demande_valide(arguments=args))

    def test_output_id_invalide(self):
        args = dict(demande_valide()["arguments"], sortie="/tmp/out.mp4")
        self.refus("output_id_invalide", demande_valide(arguments=args))

    def test_job_id_traversal(self):
        self.refus("job_id_invalide", demande_valide(job_id="../job"))
        self.refus("job_id_invalide", demande_valide(job_id="job_" + "Z" * 16))

    def test_asset_declaration_refusee(self):
        for nom in ("script.sh", "prog.exe", "../clip.mp4", "a/b.mp4",
                    ".mp4", "clip"):
            with self.subTest(nom=nom):
                with self.assertRaises(RefusContrat):
                    AssetDeclare(ASSET, nom)

    def test_asset_duplique(self):
        with self.assertRaises(RefusContrat):
            self.assets.declarer(AssetDeclare(ASSET, "autre.mp4"))


class TestRefusLimitesEnv(Base):
    def test_timeout_nan_inf_et_types(self):
        for valeur in (math.nan, math.inf, -math.inf, True, "600", None):
            with self.subTest(valeur=valeur):
                self.refus("timeout_non_fini", demande_valide(timeout_s=valeur))

    def test_timeout_hors_bornes(self):
        for valeur in (0, -1, 0.01, 3600.1, 10**9):
            with self.subTest(valeur=valeur):
                self.refus(
                    "timeout_hors_bornes", demande_valide(timeout_s=valeur)
                )

    def test_caps_invalides(self):
        for cle in ("stdout_max_bytes", "stderr_max_bytes", "output_max_bytes"):
            for valeur in (math.nan, 0, -1, 1.5, True, "1024", None, 10**18):
                with self.subTest(cle=cle, valeur=valeur):
                    with self.assertRaises(RefusContrat):
                        construire_plan(
                            demande_valide(**{cle: valeur}),
                            self.moteurs,
                            self.assets,
                        )

    def test_env_secret_et_parent_refuses(self):
        for env in (
            {"OPENROUTER_API_KEY": "x"},
            {"AWS_SECRET_ACCESS_KEY": "x"},
            {"PATH": "/tmp/evil"},
            {"HOME": "/home/user"},
            {"LD_PRELOAD": "/tmp/x.so"},
            {"LANG": "fr_FR.UTF-8;rm"},
            {"TZ": "Europe/Brussels"},
        ):
            with self.subTest(env=env):
                self.refus("env_cle_refusee", demande_valide(env=env))

    def test_demande_non_mapping(self):
        for demande in (None, "melt", [("engine_id", "mlt")], 42):
            with self.subTest(demande=demande):
                self.refus("demande_type_invalide", demande)


class TestSpecInvalide(unittest.TestCase):
    def test_champ_borne_nan(self):
        with self.assertRaises(RefusContrat):
            Champ("fps", "reel", minimum=math.nan)

    def test_operation_champ_duplique(self):
        with self.assertRaises(RefusContrat):
            Operation("op", (Champ("a", "entier"), Champ("a", "entier")))

    def test_manifeste_sans_operation(self):
        base = manifestes_fixtures()[0]
        with self.assertRaises(RefusContrat):
            replace(base, operations=())

    def test_newline_final_refuse_partout(self):
        # Régression critic-loop : ``$`` regex accepte un ``\n`` final,
        # ``fullmatch`` le refuse (job_id confiné notamment).
        moteurs, assets = registre_fixtures()
        for surcharge in (
            {"job_id": JOB + "\n"},
            {"engine_id": "mlt\n"},
            {"operation": "render\n"},
        ):
            with self.subTest(surcharge=surcharge):
                with self.assertRaises(RefusContrat):
                    construire_plan(
                        demande_valide(**surcharge), moteurs, assets
                    )
        args = dict(demande_valide()["arguments"], source=ASSET + "\n")
        with self.assertRaises(RefusContrat):
            construire_plan(
                demande_valide(arguments=args), moteurs, assets
            )

    def test_entier_geant_refuse_sans_exception_fuyante(self):
        moteurs, assets = registre_fixtures()
        with self.assertRaises(RefusContrat):
            construire_plan(
                demande_valide(timeout_s=10**400), moteurs, assets
            )
        args = dict(demande_valide()["arguments"], fps=10**400)
        with self.assertRaises(RefusContrat):
            construire_plan(
                demande_valide(arguments=args), moteurs, assets
            )

    def test_env_valeur_non_chaine_refusee(self):
        moteurs, assets = registre_fixtures()
        with self.assertRaises(RefusContrat):
            construire_plan(
                demande_valide(env={"LANG": ["C.UTF-8"]}), moteurs, assets
            )

    def test_specs_mutables_ou_mal_typees_refusees(self):
        with self.assertRaises(RefusContrat):
            Champ("profil", "enum", choix=["a", "b"])  # liste, pas tuple
        with self.assertRaises(RefusContrat):
            Champ("x", "entier", requis="non")
        with self.assertRaises(RefusContrat):
            Operation("op", [Champ("x", "entier")])
        base = manifestes_fixtures()[0]
        with self.assertRaises(RefusContrat):
            replace(base, operations=list(base.operations))
        with self.assertRaises(RefusContrat):
            replace(base, version_epinglee="1.0.0-..")

    def test_aucun_lancement_dans_le_module(self):
        source = Path(__file__).with_name("contrat.py").read_text(
            encoding="utf-8"
        )
        for interdit in ("import subprocess", "os.system", "os.exec",
                         "Popen", "shell=True"):
            self.assertNotIn(interdit, source)


if __name__ == "__main__":
    unittest.main()
