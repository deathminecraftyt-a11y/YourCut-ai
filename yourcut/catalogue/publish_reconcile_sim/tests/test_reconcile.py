"""Tests du prototype réconciliation opérateur (doubles étiquetés).

Authentificateur et vérificateur de preuve sont des doubles de test :
aucune auth Quantum, aucune plateforme réelle, aucun envoi.
"""
import itertools
import pathlib
import threading
import unittest

from ..reconcile import (
    PublishReconcileSim, ReconcileRefusal, UncertainJob,
)

NOW = 1_800_000_000.0
HASH = "a" * 64
CANARY = "CANARY-SECRET-9f3"


def identity(op="op-1", roles=("publish_reconciler",),
             projects=("proj-1",), platforms=("youtube",),
             mfa=True, expires=NOW + 3600):
    return {"operator_id": op, "roles": list(roles),
            "projects": list(projects), "platforms": list(platforms),
            "mfa_verified": mfa, "expires_at": expires}


OPERATORS = {
    "cred-1": identity("op-1"),
    "cred-2": identity("op-2"),
    "cred-norole": identity("op-3", roles=("viewer",)),
    "cred-scope": identity("op-4", projects=("autre-projet",)),
    "cred-nomfa": identity("op-5", mfa=False),
    "cred-expired": identity("op-6", expires=NOW - 1),
}


def authenticator(credential):
    if credential == "cred-boom":
        raise RuntimeError(CANARY)
    return OPERATORS.get(credential)


class Verifier:
    """Double plateforme : confirme seulement les evidence_id connus."""

    def __init__(self, verdict=True):
        self.verdict = verdict
        self.calls = 0

    def __call__(self, evidence, job):
        self.calls += 1
        if self.verdict == "boom":
            raise RuntimeError(CANARY)
        return self.verdict


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


_ids = itertools.count(1)


def sent_evidence(**over):
    ev = {"kind": "confirmed_sent",
          "evidence_id": f"ev-{next(_ids)}", "job_id": "job-1",
          "platform": "youtube", "dedup_key": HASH,
          "checked_at": NOW, "publish_id": "pub-123",
          "platform_status": "private", "published_at": NOW - 100}
    ev.update(over)
    return ev


def absent_evidence(**over):
    ev = {"kind": "confirmed_not_sent",
          "evidence_id": f"ev-{next(_ids)}", "job_id": "job-1",
          "platform": "youtube", "dedup_key": HASH,
          "checked_at": NOW, "search_from": NOW - 1000,
          "search_to": NOW - 10, "result_count": 0,
          "search_exhaustive": True}
    ev.update(over)
    return ev


def make_job(**over):
    kw = dict(job_id="job-1", project_id="proj-1", platform="youtube",
              request_hash=HASH, revision=7,
              attempt_started_at=NOW - 500, uncertain_since=NOW - 400)
    kw.update(over)
    return UncertainJob(**kw)


class ReconcileTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.verifier = Verifier()
        self.sim = PublishReconcileSim(
            authenticator=authenticator,
            evidence_verifier=self.verifier, clock=self.clock)
        self.sim.register(make_job())

    def refusal(self, code, fn, *args, **kw):
        with self.assertRaises(ReconcileRefusal) as ctx:
            fn(*args, **kw)
        self.assertEqual(ctx.exception.code, code)
        self.assertNotIn(CANARY, str(ctx.exception))
        return ctx.exception

    def sent(self, **over):
        kw = dict(credential="cred-1", job_id="job-1",
                  evidence=sent_evidence(), expected_revision=7)
        kw.update(over)
        return self.sim.reconcile_sent(**kw)

    def propose(self, **over):
        kw = dict(credential="cred-1", job_id="job-1",
                  evidence=absent_evidence(), expected_revision=7)
        kw.update(over)
        return self.sim.propose_not_sent(**kw)

    # -- chemins heureux -----------------------------------------------------
    def test_sent_avec_preuve_verifiee(self):
        r = self.sent()
        self.assertEqual((r.outcome, r.status, r.revision, r.publish_id,
                          r.next_action),
                         ("reconciled_sent", "sent", 8, "pub-123", "none"))
        self.assertEqual(self.sim.status("job-1")["status"], "sent")
        self.assertTrue(self.sim.verify_audit_chain())

    def test_not_sent_double_controle(self):
        p = self.propose()
        self.assertEqual((p.outcome, p.status, p.next_action),
                         ("not_sent_proposed", "send_uncertain",
                          "second_operator_confirmation"))
        # Toujours incertain après le 1er contrôle : aucun renvoi possible.
        self.assertEqual(self.sim.status("job-1")["status"],
                         "send_uncertain")
        r = self.sim.confirm_not_sent(
            credential="cred-2", job_id="job-1",
            proposal_id=p.proposal_id, evidence=absent_evidence(),
            expected_revision=7)
        self.assertEqual((r.outcome, r.status, r.revision, r.next_action),
                         ("reconciled_not_sent", "prepared", 8,
                          "manual_reapproval_required"))
        self.assertIn("resend:none", r.trace)

    def test_preuve_envoi_annule_proposition(self):
        self.propose()
        r = self.sent()
        self.assertEqual(r.status, "sent")
        events = [e["event"] + ":" + e["outcome"]
                  for e in self.sim.audit_journal()]
        self.assertIn("reconciled_sent:proposal_overridden", events)

    def test_retrait_proposition(self):
        self.propose()
        r = self.sim.withdraw_proposal(credential="cred-2",
                                       job_id="job-1")
        self.assertEqual(r.status, "send_uncertain")
        self.assertFalse(self.sim.status("job-1")["pending_not_sent"])
        self.propose()  # nouvelle proposition possible

    # -- opérateur : fail-closed ----------------------------------------------
    def test_operateurs_refuses(self):
        cases = [
            (None, "operator_unauthenticated"),
            ("", "operator_unauthenticated"),
            ("cred-inconnu", "operator_unauthenticated"),
            ("cred-boom", "operator_unauthenticated"),
            ("cred-norole", "operator_unauthorized"),
            ("cred-scope", "operator_unauthorized"),
            ("cred-nomfa", "operator_step_up_required"),
            ("cred-expired", "operator_session_expired"),
        ]
        for cred, code in cases:
            with self.subTest(cred=cred):
                self.refusal(code, self.sim.reconcile_sent,
                             credential=cred, job_id="job-1",
                             evidence=sent_evidence(),
                             expected_revision=7)
        self.assertEqual(self.sim.status("job-1")["status"],
                         "send_uncertain")
        self.assertEqual(self.verifier.calls, 0)  # preuve jamais sondée

    def test_sans_authentificateur_refus(self):
        sim = PublishReconcileSim(evidence_verifier=self.verifier,
                                  clock=self.clock)
        sim.register(make_job())
        self.refusal("operator_unauthenticated", sim.reconcile_sent,
                     credential="cred-1", job_id="job-1",
                     evidence=sent_evidence(), expected_revision=7)

    def test_identite_malformee_refusee(self):
        for bad in ({"operator_id": "op-1"}, identity(mfa=1),
                    {**identity(), "extra": 1},
                    identity(roles="publish_reconciler")):
            sim = PublishReconcileSim(
                authenticator=lambda c, b=bad: b,
                evidence_verifier=self.verifier, clock=self.clock)
            sim.register(make_job())
            with self.subTest(bad=str(bad)[:40]):
                with self.assertRaises(ReconcileRefusal):
                    sim.reconcile_sent(credential="x", job_id="job-1",
                                       evidence=sent_evidence(),
                                       expected_revision=7)

    # -- preuve : fail-closed ---------------------------------------------------
    def test_preuves_ambigues_refusees(self):
        cases = [
            sent_evidence(publish_id=""), sent_evidence(publish_id=None),
            sent_evidence(platform_status="deleted"),
            sent_evidence(platform_status="unknown"),
            sent_evidence(dedup_key="b" * 64),
            sent_evidence(job_id="job-2"),
            sent_evidence(platform="tiktok"),
            sent_evidence(published_at=NOW - 5000),  # avant tentative
            sent_evidence(checked_at=NOW + 3600),    # futur
            sent_evidence(checked_at=NOW - 500),     # avant incertitude
            sent_evidence(secret=CANARY),            # clé inconnue
            {k: v for k, v in sent_evidence().items()
             if k != "publish_id"},
            absent_evidence(),                       # mauvais kind
            "pas-un-mapping", None,
        ]
        for ev in cases:
            with self.subTest(ev=str(ev)[:50]):
                self.refusal("proof_ambiguous", self.sim.reconcile_sent,
                             credential="cred-1", job_id="job-1",
                             evidence=ev, expected_revision=7)
        self.assertEqual(self.sim.status("job-1")["status"],
                         "send_uncertain")

    def test_absence_ambigue_refusee(self):
        cases = [
            absent_evidence(result_count=1),
            absent_evidence(result_count=True),
            absent_evidence(search_exhaustive=False),
            absent_evidence(search_from=NOW - 100),   # fenêtre incomplète
            absent_evidence(search_to=NOW - 450),     # avant incertitude
            absent_evidence(dedup_key="b" * 64),
        ]
        for ev in cases:
            with self.subTest(ev=str(ev)[:50]):
                self.refusal("proof_ambiguous", self.sim.propose_not_sent,
                             credential="cred-1", job_id="job-1",
                             evidence=ev, expected_revision=7)
        self.assertFalse(self.sim.status("job-1")["pending_not_sent"])

    def test_preuve_perimee_et_non_verifiee(self):
        self.clock.now = NOW + 901
        self.refusal("proof_stale", self.sim.reconcile_sent,
                     credential="cred-1", job_id="job-1",
                     evidence=sent_evidence(), expected_revision=7)
        self.clock.now = NOW
        for verdict, code in ((False, "proof_unverified"),
                              (1, "proof_unverified"),
                              ("yes", "proof_unverified"),
                              ("boom", "proof_ambiguous")):
            self.verifier.verdict = verdict
            with self.subTest(verdict=verdict):
                self.refusal(code, self.sim.reconcile_sent,
                             credential="cred-1", job_id="job-1",
                             evidence=sent_evidence(),
                             expected_revision=7)
        self.verifier.verdict = True
        sim = PublishReconcileSim(authenticator=authenticator,
                                  clock=self.clock)  # sans vérificateur
        sim.register(make_job())
        self.refusal("proof_unverified", sim.reconcile_sent,
                     credential="cred-1", job_id="job-1",
                     evidence=sent_evidence(), expected_revision=7)
        self.sent()  # les refus n'ont rien consommé ni bloqué

    def test_rejeu_preuve_refuse(self):
        ev = sent_evidence()
        self.sent(evidence=ev)
        self.sim.register(make_job(job_id="job-2"))
        ev2 = dict(ev, job_id="job-2")
        self.refusal("proof_replay", self.sim.reconcile_sent,
                     credential="cred-1", job_id="job-2", evidence=ev2,
                     expected_revision=7)

    # -- double contrôle ---------------------------------------------------------
    def test_double_controle_exige(self):
        # Confirmation sans proposition.
        self.refusal("double_control_required",
                     self.sim.confirm_not_sent, credential="cred-2",
                     job_id="job-1", proposal_id="x",
                     evidence=absent_evidence(), expected_revision=7)
        p = self.propose()
        # Même opérateur : refus, proposition intacte.
        self.refusal("double_control_required",
                     self.sim.confirm_not_sent, credential="cred-1",
                     job_id="job-1", proposal_id=p.proposal_id,
                     evidence=absent_evidence(), expected_revision=7)
        # Mauvais proposal_id.
        self.refusal("proposal_mismatch", self.sim.confirm_not_sent,
                     credential="cred-2", job_id="job-1",
                     proposal_id="forge", evidence=absent_evidence(),
                     expected_revision=7)
        # Seconde proposition pendant qu'une est en cours.
        self.refusal("proposal_already_pending",
                     self.sim.propose_not_sent, credential="cred-2",
                     job_id="job-1", evidence=absent_evidence(),
                     expected_revision=7)
        self.assertTrue(self.sim.status("job-1")["pending_not_sent"])

    def test_seconde_preuve_anterieure_proposition_refusee(self):
        self.clock.now = NOW + 300
        p = self.propose(evidence=absent_evidence(checked_at=NOW + 300,
                                                  search_to=NOW + 290))
        self.refusal("proof_ambiguous", self.sim.confirm_not_sent,
                     credential="cred-2", job_id="job-1",
                     proposal_id=p.proposal_id,
                     evidence=absent_evidence(),  # checked_at = NOW
                     expected_revision=7)
        self.assertTrue(self.sim.status("job-1")["pending_not_sent"])

    def test_proposition_expiree(self):
        p = self.propose()
        self.clock.now = NOW + 601
        self.refusal("double_control_required",
                     self.sim.confirm_not_sent, credential="cred-2",
                     job_id="job-1", proposal_id=p.proposal_id,
                     evidence=absent_evidence(checked_at=NOW + 601),
                     expected_revision=7)
        self.assertFalse(self.sim.status("job-1")["pending_not_sent"])
        events = [e["event"] for e in self.sim.audit_journal()]
        self.assertIn("proposal_expired", events)

    # -- état / révision / arguments ----------------------------------------------
    def test_transitions_et_revision(self):
        self.refusal("stale_revision", self.sim.reconcile_sent,
                     credential="cred-1", job_id="job-1",
                     evidence=sent_evidence(), expected_revision=6)
        self.refusal("stale_revision", self.sim.reconcile_sent,
                     credential="cred-1", job_id="job-1",
                     evidence=sent_evidence(), expected_revision=True)
        self.refusal("unknown_job", self.sim.reconcile_sent,
                     credential="cred-1", job_id="job-x",
                     evidence=sent_evidence(), expected_revision=7)
        self.refusal("invalid_argument", self.sim.reconcile_sent,
                     credential="cred-1", job_id="job-1",
                     evidence=sent_evidence(), expected_revision=7,
                     reason_code=f"texte libre {CANARY}")
        self.sent()
        # Sorti de send_uncertain : plus aucune réconciliation.
        self.refusal("invalid_transition", self.sim.reconcile_sent,
                     credential="cred-1", job_id="job-1",
                     evidence=sent_evidence(), expected_revision=8)
        self.refusal("invalid_transition", self.sim.propose_not_sent,
                     credential="cred-1", job_id="job-1",
                     evidence=absent_evidence(), expected_revision=8)

    def test_register_strict(self):
        self.refusal("duplicate_job", self.sim.register, make_job())
        for bad in (make_job(job_id="job 2"), make_job(request_hash="zz"),
                    make_job(revision=-1),
                    make_job(uncertain_since=NOW - 600)):
            with self.subTest(bad=bad):
                with self.assertRaises(ReconcileRefusal):
                    self.sim.register(bad)

    # -- journal d'audit sans secret -----------------------------------------------
    def test_audit_sans_secret_chaine_intacte(self):
        self.refusal("operator_unauthenticated", self.sim.reconcile_sent,
                     credential="cred-boom", job_id="job-1",
                     evidence=sent_evidence(secret=CANARY),
                     expected_revision=7)
        p = self.propose()
        self.sim.confirm_not_sent(
            credential="cred-2", job_id="job-1",
            proposal_id=p.proposal_id, evidence=absent_evidence(),
            expected_revision=7)
        journal = self.sim.audit_journal()
        blob = repr(journal)
        for secret in (CANARY, "cred-1", "cred-2", "op-1", "op-2"):
            self.assertNotIn(secret, blob)
        self.assertTrue(self.sim.verify_audit_chain())
        outcomes = [e["outcome"] for e in journal]
        self.assertIn("refused:operator_unauthenticated", outcomes)
        # Altération détectée par la chaîne.
        self.sim._audit[1]["outcome"] = "ok"
        self.assertFalse(self.sim.verify_audit_chain())

    # -- concurrence -----------------------------------------------------------------
    def test_concurrence_un_seul_gagnant(self):
        results, refusals = [], []

        def worker(i):
            try:
                results.append(self.sim.reconcile_sent(
                    credential="cred-1" if i % 2 else "cred-2",
                    job_id="job-1",
                    evidence=sent_evidence(publish_id=f"pub-{i}"),
                    expected_revision=7))
            except ReconcileRefusal as r:
                refusals.append(r.code)

        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 1)
        self.assertEqual(len(refusals), 7)
        self.assertTrue(set(refusals) <= {"invalid_transition",
                                          "stale_revision"})
        self.assertEqual(self.sim.status("job-1")["revision"], 8)
        self.assertTrue(self.sim.verify_audit_chain())

    def test_concurrence_propose_vs_sent(self):
        outcomes = []

        def propose():
            try:
                outcomes.append(self.propose().outcome)
            except ReconcileRefusal as r:
                outcomes.append(r.code)

        def send():
            try:
                outcomes.append(self.sent().outcome)
            except ReconcileRefusal as r:
                outcomes.append(r.code)

        threads = [threading.Thread(target=propose),
                   threading.Thread(target=send)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # Sent gagne toujours au final (direct ou par override).
        self.assertEqual(self.sim.status("job-1")["status"], "sent")
        self.assertIn("reconciled_sent", outcomes)

    # -- garde source : aucun sender/réseau/câblage -----------------------------------
    def test_garde_source(self):
        src = pathlib.Path(__file__).resolve().parent.parent
        code = (src / "reconcile.py").read_text(encoding="utf-8")
        for banned in ("import socket", "urllib", "import requests",
                       "sender(", "from ..claim_send_sim",
                       "yourcut.mcp", "subprocess"):
            self.assertNotIn(banned, code)


if __name__ == "__main__":
    unittest.main()
