"""Tests cœur publish_* direct : connecteurs honnêtes, scopes, step-up.

Aucune publication réelle : connecteur factice injecté par le test
(contrat hôte), vérificateur step-up factice rendant des claims.
Preuve visée : sans connecteur ou sans step-up, refus typé avant
tout effet ; avec les deux, journal publish.* cohérent avec
publish_list ; aucun faux succès (réponse vide/statut inconnu/
exception = échec journalisé).
"""

import hashlib
import json
import pathlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from yourcut.mcp import registry, scopes
from yourcut.mcp.publish_tools import (
    APPROVAL_SCOPE, PLATFORM_LIMITS, TOOL_APPROVAL, TOOL_SCOPES,
    ConnectorDescriptor, ConnectorRegistry, PublishToolError,
    PublishTools, platform_limits, tool_specs)
from yourcut.mcp.registry_tools import CanonicalTools, REFUSAL_REASONS

ARTIFACT_ID = "art_" + "a" * 24


def make_bundle(root):
    bundle = pathlib.Path(root) / "demo.yourcut"
    (bundle / "exports").mkdir(parents=True)
    doc = {"format": "yourcut.project", "schema_version": 1,
           "project_id": "yc_demo", "name": "Démo", "revision": 3,
           "assets": [], "timelines": []}
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    data = b"\x00\x00\x00\x18ftypmp42" + b"x" * 256
    (bundle / "exports" / f"{ARTIFACT_ID}.mp4").write_bytes(data)
    sidecar = {"tool": "yourcut.render_create", "params": {},
               "artifact": {"artifact_id": ARTIFACT_ID,
                            "kind": "render", "format": "mp4",
                            "sha256": "sha256:" + hashlib.sha256(
                                data).hexdigest(),
                            "size_bytes": len(data)},
               "measurements": {}}
    (bundle / "exports" / f"{ARTIFACT_ID}.json").write_text(
        json.dumps(sidecar), encoding="utf-8")
    return bundle


class FakeConnector:
    """Connecteur hôte factice : enregistre, ne publie rien."""

    def __init__(self, capabilities=("create", "update", "cancel",
                                     "metric")):
        self.descriptor = ConnectorDescriptor(
            connector_id="fake-youtube", platform="youtube",
            account_id="nlox", capabilities=frozenset(capabilities))
        self.calls = []
        self.create_result = {"id": "vid123",
                              "url": "https://youtube.example/v/vid123"}
        self.update_result = {"status": "updated"}
        self.cancel_result = {"status": "deleted"}
        self.metric_result = {"metrics": {"views": 42, "likes": 7},
                              "fetched_at": "2026-12-22T12:00:00+00:00"}
        self.fail = None

    def _run(self, name, payload, result):
        self.calls.append((name, dict(payload)))
        if self.fail is not None:
            raise self.fail
        return result

    def create(self, payload):
        return self._run("create", payload, self.create_result)

    def update(self, payload):
        return self._run("update", payload, self.update_result)

    def cancel(self, payload):
        return self._run("cancel", payload, self.cancel_result)

    def metric(self, payload):
        return self._run("metric", payload, self.metric_result)


def verifier_ok(proof, expected):
    if proof != "preuve-step-up":
        raise ValueError("preuve invalide")
    return {**expected, "sub": "user:nlox", "nonce": "nonce-12345678",
            "exp": int((datetime.now(timezone.utc)
                        + timedelta(seconds=300)).timestamp())}


CREATE_ARGS = {
    "project_id": "yc_demo", "artifact_id": ARTIFACT_ID,
    "platform": "youtube", "account_id": "nlox",
    "title": "Titre exact", "description": "Desc",
    "hashtags": ["#yourcut"], "visibility": "private",
    "expected_revision": 3, "idempotency_key": "pub-1"}
TARGET_ARGS = {
    "project_id": "yc_demo", "platform": "youtube",
    "account_id": "nlox", "remote_id": "vid123"}


class PublishToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)
        self.connector = FakeConnector()
        self.registry = ConnectorRegistry()
        self.registry.register(self.connector)
        self.tools = PublishTools(self.tmp.name, self.registry,
                                  step_up_verifier=verifier_ok)

    def create(self, **over):
        return self.tools.call(
            "yourcut.publish_create", {**CREATE_ARGS, **over},
            approval_proof="preuve-step-up")

    def code_of(self, fn):
        with self.assertRaises(PublishToolError) as ctx:
            fn()
        return ctx.exception.code

    # -- scopes / registre : figés, non listés, non survenus ----------

    def test_scopes_approbation_figes_et_listes(self):
        self.assertEqual(TOOL_SCOPES, dict(scopes.PUBLISH_TOOL_SCOPES))
        self.assertEqual(TOOL_APPROVAL,
                         dict(scopes.PUBLISH_TOOL_APPROVAL))
        self.assertEqual(APPROVAL_SCOPE, scopes.PUBLISH_APPROVAL_SCOPE)
        self.assertEqual(TOOL_SCOPES["yourcut.publish_metric_get"],
                         registry.READ)
        for name in ("publish_create", "publish_update",
                     "publish_cancel"):
            self.assertEqual(TOOL_SCOPES[f"yourcut.{name}"],
                             registry.WRITE)
            self.assertEqual(TOOL_APPROVAL[f"yourcut.{name}"],
                             "enhanced")
        # Registre gelé aligné, 34/34 branchés (paquet local +
        # refus sans connecteur au serveur ; envoi direct ici).
        entries = {e.nom: e for e in registry.ENTREES}
        for spec in tool_specs():
            short = spec["name"].removeprefix("yourcut.")
            self.assertEqual(spec["scope"], entries[short].scope)
            self.assertEqual(entries[short].statut, "branche")
            self.assertFalse(spec["inputSchema"]
                             ["additionalProperties"])
            self.assertEqual(scopes.TOOL_SCOPES[spec["name"]],
                             spec["scope"])
            self.assertEqual(
                scopes.TOOL_APPROVAL[spec["name"]],
                TOOL_APPROVAL[spec["name"]])
        self.assertEqual(dict(REFUSAL_REASONS), {})

    def test_fermeture_hors_ligne_exacte(self):
        from yourcut.mcp import agent_loop, write_path
        for module in (agent_loop, write_path):
            for closed in ("yourcut.publish_create", "publish_update",
                           "yourcut.publish_cancel", "yourcut.publish",
                           "yourcut.voice_clone"):
                self.assertTrue(module._tool_closed(closed), closed)
            # Régression critic-loop : le gabarit local et la lecture
            # ne doivent plus être fermés par sous-chaîne.
            for opened in ("yourcut.publish_metadata_generate",
                           "yourcut.publish_list",
                           "yourcut.publish_metric_get"):
                self.assertFalse(module._tool_closed(opened), opened)
        # Seule exception agent_loop : paquet local figé P1-10 A.
        self.assertFalse(agent_loop._closed_for(
            "yourcut.publish_create",
            {"mode": "package_local",
             "delivery": "manual_upload"}))
        self.assertTrue(agent_loop._closed_for(
            "yourcut.publish_create", {"mode": "direct"}))

    # -- portes fermées : aucun effet, aucun journal -------------------

    def test_sans_connecteur_refus_avant_approbation(self):
        tools = PublishTools(self.tmp.name)  # aucun connecteur
        self.assertEqual(
            self.code_of(lambda: tools.call(
                "yourcut.publish_create", CREATE_ARGS,
                approval_proof="preuve-step-up")),
            "connector_unavailable")
        self.assertEqual(
            self.code_of(lambda: tools.call(
                "yourcut.publish_metric_get", TARGET_ARGS)),
            "connector_unavailable")
        self.assertFalse((self.bundle / "history").exists())

    def test_mauvais_compte_ou_capacite_refuses(self):
        self.assertEqual(
            self.code_of(lambda: self.create(account_id="autre")),
            "connector_unavailable")
        registry2 = ConnectorRegistry()
        registry2.register(FakeConnector(capabilities=("metric",)))
        tools = PublishTools(self.tmp.name, registry2,
                             step_up_verifier=verifier_ok)
        self.assertEqual(
            self.code_of(lambda: tools.call(
                "yourcut.publish_create", CREATE_ARGS,
                approval_proof="preuve-step-up")),
            "connector_unavailable")
        self.assertEqual(self.connector.calls, [])

    def test_sans_step_up_scope_ferme_meme_avec_connecteur(self):
        tools = PublishTools(self.tmp.name, self.registry)  # pas de vérif.
        self.assertEqual(
            self.code_of(lambda: tools.call(
                "yourcut.publish_create", CREATE_ARGS,
                approval_proof="preuve-step-up")),
            "approval_scope_closed")
        self.assertEqual(self.connector.calls, [])
        # Lecture métrique : pas d'approbation, mais cible absente.
        self.assertEqual(
            self.code_of(lambda: tools.call(
                "yourcut.publish_metric_get", TARGET_ARGS)),
            "publication_not_found")

    def test_preuve_invalide_ou_claims_faux_refuses(self):
        self.assertEqual(
            self.code_of(lambda: self.tools.call(
                "yourcut.publish_create", CREATE_ARGS,
                approval_proof="mauvaise")),
            "approval_unverified")

        def verifier_bool(proof, expected):
            return True
        tools = PublishTools(self.tmp.name, self.registry,
                             step_up_verifier=verifier_bool)
        self.assertEqual(
            self.code_of(lambda: tools.call(
                "yourcut.publish_create", CREATE_ARGS,
                approval_proof="x")),
            "approval_unverified")

        def verifier_autre_compte(proof, expected):
            claims = verifier_ok("preuve-step-up", expected)
            claims["account_id"] = "autre"
            return claims
        tools = PublishTools(self.tmp.name, self.registry,
                             step_up_verifier=verifier_autre_compte)
        self.assertEqual(
            self.code_of(lambda: tools.call(
                "yourcut.publish_create", CREATE_ARGS,
                approval_proof="preuve-step-up")),
            "approval_unverified")
        self.assertEqual(self.connector.calls, [])

    def test_arguments_interdits_et_schema_ferme(self):
        for extra in ({"approved": True}, {"token": "x"},
                      {"url": "https://x.example"},
                      {"inconnu": 1}):
            self.assertEqual(
                self.code_of(lambda e=extra: self.create(**e)),
                "invalid_argument", extra)
        self.assertEqual(
            self.code_of(lambda: self.create(platform="vimeo")),
            "invalid_argument")
        self.assertEqual(
            self.code_of(lambda: self.create(expected_revision=2)),
            "revision_conflict")
        self.assertEqual(
            self.code_of(lambda: self.create(
                artifact_id="art_" + "b" * 24)),
            "artifact_not_found")

    def test_artefact_modifie_refuse(self):
        (self.bundle / "exports" / f"{ARTIFACT_ID}.mp4").write_bytes(
            b"autre contenu")
        self.assertEqual(self.code_of(lambda: self.create()),
                         "artifact_hash_mismatch")
        self.assertEqual(self.connector.calls, [])

    # -- flux complet factice : create → metric → update → cancel -----

    def test_flux_complet_et_journal_publish_list(self):
        created = self.create()
        self.assertEqual((created["status"], created["remote_id"]),
                         ("done", "vid123"))
        payload = self.connector.calls[0][1]
        self.assertEqual(payload["title"], "Titre exact")
        self.assertEqual(payload["hashtags"], ["yourcut"])
        self.assertNotIn("token", payload)

        # Anti-doublon : même contenu exact, refusé avant connecteur.
        self.assertEqual(self.code_of(lambda: self.create()),
                         "already_published")
        self.assertEqual(len(self.connector.calls), 1)

        metric = self.tools.call("yourcut.publish_metric_get",
                                 TARGET_ARGS)
        self.assertEqual(metric["metrics"], {"views": 42, "likes": 7})
        self.assertIn("comments", metric["metrics_absentes"])
        self.assertEqual(metric["source"], "fake-youtube")

        # Rejeu du nonce d'approbation de la création : refusé.
        self.assertEqual(
            self.code_of(lambda: self.tools.call(
                "yourcut.publish_update",
                {**TARGET_ARGS, "title": "Nouveau",
                 "expected_revision": 3, "idempotency_key": "upd-1"},
                approval_proof="preuve-step-up")),
            "approval_replay")

        def verifier_nonce2(proof, expected):
            claims = verifier_ok(proof, expected)
            claims["nonce"] = "nonce-87654321"
            return claims
        tools2 = PublishTools(self.tmp.name, self.registry,
                              step_up_verifier=verifier_nonce2)
        updated = tools2.call(
            "yourcut.publish_update",
            {**TARGET_ARGS, "title": "Nouveau",
             "expected_revision": 3, "idempotency_key": "upd-1"},
            approval_proof="preuve-step-up")
        self.assertEqual(updated["status"], "updated")
        self.assertEqual(updated["fields"], ["title"])

        def verifier_nonce3(proof, expected):
            claims = verifier_ok(proof, expected)
            claims["nonce"] = "nonce-11112222"
            return claims
        tools3 = PublishTools(self.tmp.name, self.registry,
                              step_up_verifier=verifier_nonce3)
        cancelled = tools3.call(
            "yourcut.publish_cancel",
            {**TARGET_ARGS, "expected_revision": 3,
             "idempotency_key": "can-1"},
            approval_proof="preuve-step-up")
        self.assertEqual(cancelled["status"], "cancelled")

        # Après annulation : tout refuse, aucun faux succès.
        for name, args in (
                ("yourcut.publish_metric_get", TARGET_ARGS),
                ("yourcut.publish_cancel",
                 {**TARGET_ARGS, "expected_revision": 3,
                  "idempotency_key": "can-2"})):
            self.assertEqual(
                self.code_of(lambda n=name, a=args: tools3.call(
                    n, a, approval_proof="preuve-step-up")),
                "publication_cancelled", name)

        # publish_list (branché) relit le journal sans secret/nonce.
        listed = CanonicalTools(self.tmp.name).call(
            "yourcut.publish_list", {"project_id": "yc_demo"})
        self.assertEqual(listed["total"], 1)
        pub = listed["publications"][0]
        self.assertEqual(pub["status"], "cancelled")
        self.assertEqual(pub["remote_id"], "vid123")
        self.assertNotIn("nonce", pub)
        self.assertNotIn("proof", pub)

    # -- aucun faux succès ----------------------------------------------

    def test_reponse_vide_ou_exception_journalise_echec(self):
        self.connector.create_result = {}
        self.assertEqual(self.code_of(lambda: self.create()),
                         "publisher_failed")
        listed = CanonicalTools(self.tmp.name).call(
            "yourcut.publish_list", {"project_id": "yc_demo"})
        self.assertEqual(listed["publications"][0]["status"], "failed")

    def test_exception_connecteur_sans_secret_dans_erreur(self):
        self.connector.fail = RuntimeError(
            "token=supersecretvalue refusé par la plateforme")
        with self.assertRaises(PublishToolError) as ctx:
            self.create()
        self.assertEqual(ctx.exception.code, "publisher_failed")
        self.assertNotIn("supersecretvalue", ctx.exception.message_fr)
        journal = (self.bundle / "history" / "journal.jsonl").read_text(
            encoding="utf-8")
        self.assertNotIn("supersecretvalue", journal)

    def test_update_statut_inconnu_et_sans_champ(self):
        self.create()
        self.assertEqual(
            self.code_of(lambda: self.tools.call(
                "yourcut.publish_update",
                {**TARGET_ARGS, "expected_revision": 3,
                 "idempotency_key": "upd-0"},
                approval_proof="preuve-step-up")),
            "invalid_argument")
        self.connector.update_result = {"status": "peut-etre"}

        def verifier_nonce2(proof, expected):
            claims = verifier_ok(proof, expected)
            claims["nonce"] = "nonce-22223333"
            return claims
        tools2 = PublishTools(self.tmp.name, self.registry,
                              step_up_verifier=verifier_nonce2)
        self.assertEqual(
            self.code_of(lambda: tools2.call(
                "yourcut.publish_update",
                {**TARGET_ARGS, "title": "X", "expected_revision": 3,
                 "idempotency_key": "upd-2"},
                approval_proof="preuve-step-up")),
            "publisher_failed")
        listed = CanonicalTools(self.tmp.name).call(
            "yourcut.publish_list", {"project_id": "yc_demo"})
        self.assertEqual(listed["publications"][0]["status"],
                         "update_failed")

    def test_metrique_invalide_refusee_pas_corrigee(self):
        self.create()
        self.connector.metric_result = {"metrics": {"views": -1}}
        self.assertEqual(
            self.code_of(lambda: self.tools.call(
                "yourcut.publish_metric_get", TARGET_ARGS)),
            "publisher_failed")
        self.connector.metric_result = {
            "metrics": {"views": 1, "champ_secret": "x"}}
        metric = self.tools.call("yourcut.publish_metric_get",
                                 TARGET_ARGS)
        self.assertEqual(metric["metrics"], {"views": 1})

    def test_cible_arbitraire_refusee(self):
        self.assertEqual(
            self.code_of(lambda: self.tools.call(
                "yourcut.publish_metric_get",
                {**TARGET_ARGS, "remote_id": "video-de-quelqu-un"})),
            "publication_not_found")
        self.assertEqual(self.connector.calls, [])

    def test_registre_connecteurs_hote_strict(self):
        registry2 = ConnectorRegistry()
        registry2.register(FakeConnector())
        with self.assertRaises(ValueError):
            registry2.register(FakeConnector())  # doublon, pas d'écrasement
        with self.assertRaises(ValueError):
            ConnectorDescriptor(connector_id="x", platform="vimeo",
                                account_id="nlox")
        self.assertEqual(registry2.descriptors()[0]["connector_id"],
                         "fake-youtube")

    # -- limites plateforme 920 : avant connecteur/approbation -------

    def test_limites_youtube_refusees_avant_approbation(self):
        # Titre 101 > 100 (schéma générique : 200), 16 hashtags
        # > 15 (schéma : 30) : refus limites typé. Description
        # 5001 > 5000 : déjà refusée par le schéma fermé
        # (invalid_argument) avant les limites — défense en
        # profondeur des deux côtés. Aucun appel connecteur,
        # aucun journal, aucune troncature silencieuse.
        for over in ({"title": "x" * 101},
                     {"hashtags": [f"tag{i}" for i in range(16)]}):
            self.assertEqual(
                self.code_of(lambda o=over: self.create(**o)),
                "platform_limit_exceeded", over.keys())
        self.assertEqual(
            self.code_of(lambda: self.create(
                description="x" * 5001)),
            "invalid_argument")
        self.assertEqual(self.connector.calls, [])
        self.assertFalse((self.bundle / "history").exists())
        # Bornes exactes acceptées à la validation (sans publier).
        validated = self.tools.validate(
            "yourcut.publish_create",
            {**CREATE_ARGS, "title": "x" * 100,
             "description": "x" * 5000,
             "hashtags": [f"tag{i}" for i in range(15)]})
        self.assertEqual(validated["platform_limits"]["title_max_chars"],
                         100)
        self.assertEqual(self.connector.calls, [])

    def test_limites_autres_plateformes_non_verifiees(self):
        # Une plateforme à la fois (agent-28) : create/update hors
        # YouTube refusés honnêtement, même avant le connecteur.
        for platform in ("tiktok", "instagram", "x", "facebook"):
            self.assertIsNone(platform_limits(platform), platform)
            self.assertEqual(
                self.code_of(lambda pl=platform: self.create(
                    platform=pl)),
                "platform_limits_unverified", platform)
            self.assertEqual(
                self.code_of(lambda pl=platform: self.tools.call(
                    "yourcut.publish_update",
                    {**TARGET_ARGS, "platform": pl, "title": "X",
                     "expected_revision": 3,
                     "idempotency_key": "upd-lim"},
                    approval_proof="preuve-step-up")),
                "platform_limits_unverified", platform)
        self.assertEqual(set(PLATFORM_LIMITS), {"youtube"})
        self.assertEqual(self.connector.calls, [])
        # metric/cancel ne portent pas de métadonnées : pas de
        # blocage limites (ici : refus connecteur, l'ordre prouve
        # que les limites ne s'appliquent pas à la lecture).
        self.assertEqual(
            self.code_of(lambda: self.tools.call(
                "yourcut.publish_metric_get",
                {**TARGET_ARGS, "platform": "tiktok"})),
            "connector_unavailable")

    def test_limites_update_partiel(self):
        self.create()
        self.assertEqual(
            self.code_of(lambda: self.tools.call(
                "yourcut.publish_update",
                {**TARGET_ARGS, "title": "x" * 101,
                 "expected_revision": 3, "idempotency_key": "upd-lim2"},
                approval_proof="preuve-step-up")),
            "platform_limit_exceeded")
        # Seul l'appel create a eu lieu : update refusé avant
        # approbation (nonce non consommé, connecteur non appelé).
        self.assertEqual([c[0] for c in self.connector.calls],
                         ["create"])


if __name__ == "__main__":
    unittest.main()
