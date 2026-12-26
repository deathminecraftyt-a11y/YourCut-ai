"""Sécurité vague 2 (agent 11) : tests négatifs exécutés, disjoints.

Suite de l'audit lecture seule agent-09 (docs/catalogue/agents-20261223/
agent-09-securite-mcp.md). Ce fichier ne modifie aucun code partagé
(server.py / soundcraft_tools.py / engines/music/analyze.py sont en
cours chez des agents parallèles) : il prouve par exécution, sur les
modules purs ou à catalogue mocké, que les refus tiennent :

- allowlist : outil inconnu / brut / scope forgé refusés même en
  ``quantum:full``, rétrogradation de descripteur masquée, consentement
  jamais au-delà du demandé ;
- approbation exacte : assertion Ed25519 liée au hash/plan/outil/cible/
  niveau/acteur exacts, TTL, scopes fermés, auto-approbation, autre
  clé, rejeu jti durable ;
- shell / chemin libre : noms bruts pliés (casse/camel/séparateurs),
  clés d'arguments brutes imbriquées, scan borné fail-closed, aucun
  ``shell=True`` dans les lanceurs MCP/music (grep exécuté) ;
- plugin tiers : ``plugin_id``/instrument/process hors catalogue
  built-in refusés (catalogue mocké, aucun moteur lancé), champs
  inconnus d'opération refusés, input matériel / bus inconnu refusés
  au pré-vol ;
- music_analyze P1 : manifest déguisé refusé avant ffmpeg (binaire
  inexistant : le code d'erreur prouve qu'aucun spawn n'a eu lieu),
  symlink refusé, durée hors bornes refusée ;
- quotas : params de job > 64 Kio, kind sensible sans approbation,
  plafond de jobs actifs, idempotence conflictuelle.

Non couvert ici (voir rapport vague2-agent-11) : quota de débit sur
les lectures coûteuses (absent, P2 agent-09), défaut write du relais,
lanceurs plafonnant après coup.
"""
import re
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from yourcut.mcp import soundcraft_tools
from yourcut.mcp.approval import (
    SCOPE_ACTION, ApprovalAssertionError, DeviceKey, DurableJtiStore,
    ensure_pin, sign_assertion, verify_assertion,
)
from yourcut.mcp.guard import (
    RawDispatchRefused, check_dispatch_name, check_no_raw_arguments,
    is_raw_dispatch_name, raw_argument_key,
)
from yourcut.mcp.jobs import JobError, JobManager
from yourcut.mcp.scopes import (
    APPROVAL_ENHANCED, APPROVAL_NONE, APPROVAL_PLAN, SCOPE_FULL,
    SCOPE_READ, SCOPE_WRITE, ConsentChoice, InsufficientScope,
    ScopeError, UnknownToolError, authorize_tool, filter_tools_list,
    resolve_consent, validate_scopes,
)

REPO = Path(__file__).resolve().parents[3]


class TestAllowlistScopes(unittest.TestCase):
    def test_outil_inconnu_refuse_meme_full(self):
        for name in ("yourcut.invente", "yourcut.project_delete_all",
                     "yourcut.", "yourcut.Project_List",
                     "yourcut.project_list.extra", "", None, 42):
            with self.assertRaises(UnknownToolError, msg=repr(name)):
                authorize_tool(name, [SCOPE_FULL])

    def test_outil_brut_refuse_meme_full(self):
        for name in ("yourcut.command_run", "yourcut.shell",
                     "yourcut.ui_click", "shell", "commandRun",
                     "filmcraft/script.run"):
            with self.assertRaises(UnknownToolError, msg=name):
                authorize_tool(name, [SCOPE_FULL])

    def test_read_ne_peut_pas_ecrire(self):
        with self.assertRaises(InsufficientScope):
            authorize_tool("yourcut.render_create", [SCOPE_READ])
        with self.assertRaises(InsufficientScope):
            authorize_tool("yourcut.plan_preview", [SCOPE_READ])
        decision = authorize_tool("yourcut.project_list", [SCOPE_READ])
        self.assertEqual(decision.approval_level, APPROVAL_NONE)

    def test_scope_ne_vaut_jamais_approbation(self):
        # Même quantum:full : l'écriture reste soumise à approbation.
        for tool, level in (("yourcut.clip_split", APPROVAL_PLAN),
                            ("yourcut.render_create", APPROVAL_ENHANCED),
                            ("yourcut.audio_session_update",
                             APPROVAL_ENHANCED),
                            ("yourcut.asset_import", APPROVAL_ENHANCED)):
            decision = authorize_tool(tool, [SCOPE_FULL])
            self.assertEqual(decision.approval_level, level, tool)
            self.assertTrue(decision.approval_required, tool)
            self.assertFalse(decision.scope_grants_approval, tool)

    def test_scope_forge_refuse_sans_interpretation(self):
        for scopes in (["quantum:yourcut:admin"], ["quantum:*:write"],
                       ["Quantum:yourcut:write"], ["yourcut:write"],
                       ["quantum:inconnu:write"], [None], [42],
                       "quantum:yourcut:write", None):
            with self.assertRaises(ScopeError, msg=repr(scopes)):
                validate_scopes(scopes)

    def test_tools_list_retrogradation_et_inconnu_masques(self):
        tools = [
            {"name": "yourcut.render_create", "scope": SCOPE_READ},
            {"name": "yourcut.invente", "scope": SCOPE_READ},
            {"name": "yourcut.shell", "scope": SCOPE_READ},
            {"name": "yourcut.project_list", "scope": SCOPE_READ},
            {"name": "yourcut.clip_split", "scope": SCOPE_WRITE},
        ]
        visible = [t["name"] for t in
                   filter_tools_list(tools, [SCOPE_READ])]
        self.assertEqual(visible, ["yourcut.project_list"])
        # Même en full, brut et inconnu restent masqués.
        visible_full = [t["name"] for t in
                        filter_tools_list(tools, [SCOPE_FULL])]
        self.assertNotIn("yourcut.shell", visible_full)
        self.assertNotIn("yourcut.invente", visible_full)
        self.assertNotIn("yourcut.render_create", visible_full)

    def test_consentement_jamais_au_dela_du_demande(self):
        granted = resolve_consent(
            [SCOPE_READ], ConsentChoice("choose", {"yourcut": "write"}))
        self.assertEqual(granted, frozenset({SCOPE_READ}))
        with self.assertRaises(ScopeError):
            resolve_consent([SCOPE_READ],
                            ConsentChoice("choose", {"wiki": "write"}))
        self.assertEqual(resolve_consent([SCOPE_WRITE],
                                         ConsentChoice("refuse")),
                         frozenset())


class TestApprobationExacte(unittest.TestCase):
    HASH = "sha256:" + "a" * 64
    NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key = DeviceKey(bytes(range(32)))
        self.pin = ensure_pin(Path(self.tmp.name), self.key, "user:nlox")
        self.kwargs = dict(
            scope=SCOPE_ACTION, plan_id="plan_1", plan_hash=self.HASH,
            project_id="proj_1", tool="yourcut.clip_split",
            approval_level="plan", actor_id="agent:ia",
            target={"clip_id": "c1"}, approver_id="user:nlox",
            expires_at=self.NOW + timedelta(seconds=300), now=self.NOW)

    def _verify(self, token, **overrides):
        args = {k: v for k, v in self.kwargs.items()
                if k != "expires_at"}
        args["deadline"] = self.kwargs["expires_at"]
        args.update(overrides)
        return verify_assertion(token, self.pin, **args)

    def test_assertion_exacte_acceptee(self):
        token, claims = sign_assertion(self.key, **self.kwargs)
        verified = self._verify(token)
        self.assertEqual(verified["plan_hash"], self.HASH)
        self.assertEqual(verified["jti"], claims["jti"])

    def test_toute_deviation_refusee(self):
        token, _ = sign_assertion(self.key, **self.kwargs)
        deviations = (
            {"plan_hash": "sha256:" + "b" * 64},      # plan modifié
            {"plan_id": "plan_2"},
            {"project_id": "proj_2"},                  # autre projet
            {"tool": "yourcut.render_create"},         # autre outil
            {"approval_level": "enhanced"},            # niveau gonflé
            {"actor_id": "agent:autre"},
            {"target": {"clip_id": "c2"}},             # cible changée
            {"scope": "yourcut.mcp.write_path.approve"},
            {"approver_id": "user:autre"},
        )
        for override in deviations:
            with self.assertRaises(ApprovalAssertionError,
                                   msg=repr(override)):
                self._verify(token, **override)

    def test_jeton_altere_ou_autre_cle_refuse(self):
        token, _ = sign_assertion(self.key, **self.kwargs)
        body, sig = token.split(".", 1)
        altered = body[:-2] + ("AA" if not body.endswith("AA")
                               else "BB") + "." + sig
        with self.assertRaises(ApprovalAssertionError):
            self._verify(altered)
        other = DeviceKey(bytes(range(32, 64)))
        foreign, _ = sign_assertion(other, **self.kwargs)
        with self.assertRaises(ApprovalAssertionError):
            self._verify(foreign)
        for garbage in ("", "pas-un-jeton", None, 42):
            with self.assertRaises(ApprovalAssertionError):
                self._verify(garbage)

    def test_expiration_ttl_et_scopes_fermes(self):
        token, _ = sign_assertion(self.key, **self.kwargs)
        with self.assertRaises(ApprovalAssertionError) as ctx:
            self._verify(token, now=self.NOW + timedelta(seconds=301),
                         deadline=self.NOW + timedelta(seconds=900))
        self.assertEqual(ctx.exception.code, "approval_expired")
        # TTL > 600 s : signature refusée à l'émission.
        with self.assertRaises(ApprovalAssertionError):
            sign_assertion(self.key, **{**self.kwargs, "expires_at":
                                        self.NOW + timedelta(hours=2)})
        # Publication / clonage : jamais approuvables hors-ligne.
        for scope in ("yourcut.publish.approve",
                      "yourcut.voice.clone.approve", "inconnu"):
            with self.assertRaises(ApprovalAssertionError, msg=scope):
                sign_assertion(self.key, **{**self.kwargs,
                                            "scope": scope})

    def test_auto_approbation_refusee(self):
        with self.assertRaises(ApprovalAssertionError):
            sign_assertion(self.key, **{**self.kwargs,
                                        "approver_id": "agent:ia"})
        with self.assertRaises(ApprovalAssertionError):
            sign_assertion(self.key, **{**self.kwargs,
                                        "actor_id": "user:nlox"})

    def test_rejeu_jti_durable_refuse(self):
        token, claims = sign_assertion(self.key, **self.kwargs)
        store = DurableJtiStore(Path(self.tmp.name))
        args = dict(exp=claims["exp"], scope=SCOPE_ACTION,
                    plan_id="plan_1", now=self.NOW)
        self.assertTrue(store.consume(claims["jti"], **args))
        self.assertFalse(store.consume(claims["jti"], **args))
        # Survivant à un « redémarrage » (nouvelle instance, même base).
        self.assertTrue(DurableJtiStore(Path(self.tmp.name))
                        .is_consumed(claims["jti"], now=self.NOW))


class TestShellCheminLibre(unittest.TestCase):
    def test_noms_bruts_toutes_variantes(self):
        for name in ("shell", "Shell", "shell_run", "run-shell",
                     "commandRun", "executeCommand", "uiClick",
                     "yourcut.command_run", "engine.shell.exec",
                     "x.script.run", " script_ui ", "prefs_set",
                     "filmcraft/ui_click"):
            self.assertTrue(is_raw_dispatch_name(name), name)
            with self.assertRaises(RawDispatchRefused, msg=name):
                check_dispatch_name(name)

    def test_outils_types_legitimes_non_bloques(self):
        for name in ("yourcut.project_list", "yourcut.audio_command_list",
                     "yourcut.music_analyze", "yourcut.render_create"):
            self.assertFalse(is_raw_dispatch_name(name), name)

    def test_cles_brutes_imbriquees_refusees(self):
        for args in ({"command": "rm -rf /"},
                     {"ops": [{"shell": "id"}]},
                     {"a": {"b": {"script_path": "/tmp/x.py"}}},
                     {"exec_command": "id"},
                     {"params": [{"run_command": "id"}]}):
            self.assertIsNotNone(raw_argument_key(args), repr(args))
            with self.assertRaises(RawDispatchRefused):
                check_no_raw_arguments(args)
        # Une valeur texte contenant « shell » reste un sous-titre.
        self.assertIsNone(raw_argument_key(
            {"text": "shell command script", "script_asset_id": "a1"}))

    def test_scan_borne_fail_closed(self):
        deep = current = {}
        for _ in range(64):
            current["x"] = {}
            current = current["x"]
        self.assertIsNotNone(raw_argument_key(deep))

    def test_aucun_shell_true_dans_lanceurs(self):
        offenders = []
        for folder in (REPO / "yourcut" / "mcp",
                       REPO / "yourcut" / "engines" / "music"):
            for path in folder.glob("*.py"):
                text = path.read_text(encoding="utf-8", errors="ignore")
                if re.search(r"shell\s*=\s*True|os\.system\(|os\.popen\(",
                             text):
                    offenders.append(str(path.relative_to(REPO)))
        self.assertEqual(offenders, [])


FAKE_CATALOG = [
    {"id": "eq_builtin", "instrument": False, "params": []},
    {"id": "synth_builtin", "instrument": True, "params": []},
]


class TestPluginTiers(unittest.TestCase):
    """Catalogue mocké : aucun moteur SoundCraft lancé."""

    def setUp(self):
        patcher = mock.patch.object(soundcraft_tools, "_plugins_cached",
                                    return_value=FAKE_CATALOG)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _translate(self, op, ctx=None):
        return soundcraft_tools._translate(op, {}, ctx)

    def test_plugin_tiers_ou_chemin_refuse(self):
        for plugin_id in ("../../evil", "/usr/lib/vst/evil.so",
                          "vst3:third_party", "clap:evil", "inconnu",
                          "eq_builtin; rm -rf /", ""):
            with self.assertRaises(soundcraft_tools.SoundcraftError,
                                   msg=plugin_id):
                self._translate({"kind": "insert_create", "track_id": 1,
                                 "slot": 0, "plugin_id": plugin_id})

    def test_plugin_builtin_accepte_instrument_refuse_en_insert(self):
        command, _ = self._translate(
            {"kind": "insert_create", "track_id": 1, "slot": 0,
             "plugin_id": "eq_builtin"})
        self.assertTrue(command)
        with self.assertRaises(soundcraft_tools.SoundcraftError):
            self._translate({"kind": "insert_create", "track_id": 1,
                             "slot": 0, "plugin_id": "synth_builtin"})
        with self.assertRaises(soundcraft_tools.SoundcraftError):
            self._translate({"kind": "track_create",
                             "track_kind": "instrument",
                             "instrument": "vst3:tiers"})

    def test_process_libre_refuse(self):
        for process in ("../../x", "shell", "process_inconnu"):
            with self.assertRaises(soundcraft_tools.SoundcraftError,
                                   msg=process):
                self._translate({"kind": "process_apply", "clip_id": 1,
                                 "process": process})
        command, params = self._translate(
            {"kind": "process_apply", "clip_id": 1,
             "process": "normalize", "params": {"target_db": -14.0}})
        self.assertEqual(params["process"], "normalize")
        with self.assertRaises(soundcraft_tools.SoundcraftError):
            self._translate({"kind": "process_apply", "clip_id": 1,
                             "process": "normalize",
                             "params": {"target_db": 99.0}})

    def test_champ_inconnu_et_operation_inconnue_refuses(self):
        with self.assertRaises(soundcraft_tools.SoundcraftError):
            self._translate({"kind": "insert_create", "track_id": 1,
                             "slot": 0, "plugin_id": "eq_builtin",
                             "path": "/etc/passwd"})
        with self.assertRaises(soundcraft_tools.SoundcraftError):
            self._translate({"kind": "command_run", "command": "id"})

    def test_input_materiel_et_bus_inconnu_refuses_prevol(self):
        ctx = {"tracks": {1: {}}, "clips": set(), "busses": {"Reverb"}}
        for source in ("mic", "input_1", "midi:clavier", "../x"):
            with self.assertRaises(soundcraft_tools.SoundcraftError,
                                   msg=source):
                self._translate({"kind": "track_input", "track_id": 1,
                                 "input": source}, ctx)
        with self.assertRaises(soundcraft_tools.SoundcraftError):
            self._translate({"kind": "send_create", "track_id": 1,
                             "slot": 0, "bus": "BusInconnu"}, ctx)


class TestMusicAnalyzeP1(unittest.TestCase):
    """P1 agent-09 : vérifie si le parallèle l'a déjà corrigé."""

    def test_manifest_deguise_refuse_avant_ffmpeg(self):
        from yourcut.engines.music import MusicAnalyzeError, analyze_music
        manifests = {
            "track.mp4": "#EXTM3U\n#EXTINF:4.0,\nhttp://127.0.0.1:9/s.ts\n",
            "track.wav": "ffconcat version 1.0\nfile '../outside.wav'\n",
            "playlist.m3u8": "#EXTM3U\n#EXTINF:4.0,\n../outside.ts\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, content in manifests.items():
                path = Path(tmp) / name
                path.write_text(content, encoding="utf-8")
                # Binaire inexistant : si ffmpeg était lancé, le code
                # serait music_decode_failed, pas manifest_refused.
                with self.assertRaises(MusicAnalyzeError, msg=name) as ctx:
                    analyze_music(path, ffmpeg="/inexistant/ffmpeg")
                self.assertEqual(ctx.exception.code,
                                 "music_manifest_refused", name)

    def test_symlink_et_duree_hors_bornes_refuses(self):
        from yourcut.engines.music import MusicAnalyzeError, analyze_music
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.wav"
            real.write_bytes(b"RIFF....WAVE")
            link = Path(tmp) / "link.wav"
            link.symlink_to(real)
            with self.assertRaises(MusicAnalyzeError) as ctx:
                analyze_music(link, ffmpeg="/inexistant/ffmpeg")
            self.assertEqual(ctx.exception.code, "music_not_found")
            for duration in (0, -1, 10_000, float("inf")):
                with self.assertRaises(MusicAnalyzeError, msg=str(duration)):
                    analyze_music(real, duration_s=duration,
                                  ffmpeg="/inexistant/ffmpeg")


class TestQuotasJobs(unittest.TestCase):
    def setUp(self):
        self.manager = JobManager(max_workers=1, max_active=2)
        self.addCleanup(self.manager.close)
        self.gate = threading.Event()
        self.addCleanup(self.gate.set)

    def test_params_trop_volumineux_refuses(self):
        self.manager.register("qa", lambda params: {})
        with self.assertRaises(JobError):
            self.manager.start("qa", {"blob": "x" * 70_000},
                               idempotency_key="k1")

    def test_kind_sensible_sans_approbation_refuse(self):
        self.manager.register("render", lambda params: {},
                              approval_level="enhanced")
        with self.assertRaises(JobError) as ctx:
            self.manager.start("render", {}, idempotency_key="k2")
        self.assertEqual(ctx.exception.code, "plan_approval_required")

    def test_kind_inconnu_et_argument_brut_refuses(self):
        with self.assertRaises(JobError):
            self.manager.start("shell", {}, idempotency_key="k3")
        self.manager.register("qa", lambda params: {})
        with self.assertRaises(JobError):
            self.manager.start("qa", {"command": "id"},
                               idempotency_key="k4")

    def test_plafond_jobs_actifs_et_idempotence(self):
        def blocking(ctx, params):
            self.gate.wait(timeout=10)
            return {}

        self.manager.register("qa", blocking)
        self.manager.start("qa", {"n": 1}, idempotency_key="a")
        self.manager.start("qa", {"n": 2}, idempotency_key="b")
        with self.assertRaises(JobError) as ctx:
            self.manager.start("qa", {"n": 3}, idempotency_key="c")
        self.assertEqual(ctx.exception.code, "job_limit_exceeded")
        # Même clé, requête différente : conflit, rien relancé.
        with self.assertRaises(JobError) as ctx:
            self.manager.start("qa", {"n": 99}, idempotency_key="a")
        self.assertEqual(ctx.exception.code, "idempotency_conflict")


if __name__ == "__main__":
    unittest.main()
