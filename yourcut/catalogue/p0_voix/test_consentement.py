"""Tests P0 consentement vocal authentifié — logique pure, stdlib."""
import base64
import hashlib
import json
import unittest
from datetime import datetime, timedelta, timezone

from yourcut.catalogue.p0_voix.consentement import (
    CleCompte, ConsentementError, RegistreConfiance, analyser_document,
    appliquer_revocation, autoriser, cle_publique_ed25519,
    creer_document, creer_revocation, empreinte_audio,
    empreinte_audio_octets, signer_document, signer_revocation,
    _signer_ed25519, _verifier_ed25519,
)

UTC = timezone.utc
T0 = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
COMPTE = "qacct_0123456789abcdef"
AUTRE_COMPTE = "qacct_fedcba9876543210"
GRAINE = bytes(range(32))
GRAINE_AUTRE = bytes(range(32, 64))
AUDIO = b"RIFF....enregistrement-reference-voix" * 64
EMPREINTE = empreinte_audio_octets(AUDIO)


def registre_ed25519(**kwargs):
    return RegistreConfiance(cles=(CleCompte(
        quantum_account_id=COMPTE, key_id="cle-1", algorithm="ed25519",
        cle=cle_publique_ed25519(GRAINE), **kwargs),))


def document(**remplacements):
    champs = dict(
        consent_id="consent-1", quantum_account_id=COMPTE,
        subject_id="sujet-1", sujet_est_titulaire=True,
        voice_profile_id="profil-1",
        reference_audio_fingerprint=EMPREINTE,
        purposes=["narration"], languages=["fr", "fr-BE"],
        commercial_use=False, project_ids=["projet-1"],
        max_duration_seconds=600,
        granted_at=T0, expires_at=T0 + timedelta(days=180))
    champs.update(remplacements)
    return creer_document(**champs)


def signe(doc=None, graine=GRAINE, key_id="cle-1", signe_le=None):
    return signer_document(doc or document(), key_id=key_id,
                           algorithm="ed25519", cle=graine,
                           signe_le=signe_le or T0)


def autorise(record, registre=None, **remplacements):
    champs = dict(
        quantum_account_id=COMPTE, voice_profile_id="profil-1",
        empreinte_reference=EMPREINTE, purpose="narration",
        language="fr-BE", commercial_use=False, projet_id="projet-1",
        duree_secondes=120, now=T0 + timedelta(days=1),
        registre=registre or registre_ed25519())
    champs.update(remplacements)
    return autoriser(record, **champs)


class TestEmpreinteAudio(unittest.TestCase):
    def test_independante_du_decoupage(self):
        chunks = [AUDIO[i:i + 7] for i in range(0, len(AUDIO), 7)]
        self.assertEqual(empreinte_audio(iter(chunks)), EMPREINTE)
        self.assertTrue(EMPREINTE.startswith("sha256:"))
        self.assertEqual(len(EMPREINTE), 7 + 64)

    def test_domaine_separe_du_sha256_brut(self):
        brut = "sha256:" + hashlib.sha256(AUDIO).hexdigest()
        self.assertNotEqual(EMPREINTE, brut)

    def test_octet_modifie_change_empreinte(self):
        modifie = AUDIO[:-1] + bytes([AUDIO[-1] ^ 1])
        self.assertNotEqual(empreinte_audio_octets(modifie), EMPREINTE)

    def test_vide_et_types_refuses(self):
        for mauvais in (b"", [], [b"", b""]):
            with self.assertRaises(ConsentementError):
                empreinte_audio(mauvais) if isinstance(mauvais, list) \
                    else empreinte_audio_octets(mauvais)
        with self.assertRaises(ConsentementError):
            empreinte_audio(AUDIO)          # bytes unique : ambigu
        with self.assertRaises(ConsentementError):
            empreinte_audio(["texte"])
        with self.assertRaises(ConsentementError):
            empreinte_audio_octets(AUDIO, max_octets=10)


class TestEd25519RFC8032(unittest.TestCase):
    def test_vecteur_rfc8032(self):
        # RFC 8032 §7.1, TEST 1 (message vide), graine exacte.
        graine = bytes.fromhex(
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031"
            "cae7f60")
        public = cle_publique_ed25519(graine)
        self.assertEqual(public.hex(),
                         "d75a980182b10ab7d54bfed3c964073a"
                         "0ee172f3daa62325af021a68f707511a")
        signature = _signer_ed25519(graine, b"")
        self.assertEqual(signature.hex(),
                         "e5564300c360ac729086e2cc806e828a"
                         "84877f1eb8e5d974d873e06522490155"
                         "5fb8821590a33bacc61e39701cf9b46b"
                         "d25bf5f0595bbe24655141438e7a100b")
        self.assertTrue(_verifier_ed25519(public, b"", signature))
        self.assertFalse(_verifier_ed25519(public, b"x", signature))


class TestSignatureEtIdentite(unittest.TestCase):
    def test_chemin_heureux_ed25519(self):
        record = analyser_document(signe(), registre=registre_ed25519())
        self.assertEqual(record.quantum_account_id, COMPTE)
        self.assertIs(autorise(record), record)
        provenance = record.provenance()
        self.assertEqual(provenance["key_id"], "cle-1")
        self.assertNotIn("subject_id", provenance)

    def test_chemin_heureux_hmac(self):
        cle = b"k" * 32
        registre = RegistreConfiance(cles=(CleCompte(
            COMPTE, "cle-hmac", "hmac-sha256", cle),))
        doc = signer_document(document(), key_id="cle-hmac",
                              algorithm="hmac-sha256", cle=cle,
                              signe_le=T0)
        record = analyser_document(doc, registre=registre)
        self.assertEqual(record.algorithm, "hmac-sha256")

    def test_non_signe_refuse(self):
        with self.assertRaises(ConsentementError) as ctx:
            analyser_document(document(), registre=registre_ed25519())
        self.assertEqual(ctx.exception.code, "consent_incomplete")

    def test_ancien_schema_refuse(self):
        for schema in ("yourcut.voice-consent/1",
                       "yourcut.voice-consent/2"):
            doc = signe()
            doc["schema"] = schema
            with self.assertRaises(ConsentementError) as ctx:
                analyser_document(doc, registre=registre_ed25519())
            self.assertEqual(ctx.exception.code,
                             "consent_unauthenticated")

    def test_registre_vide_ou_absent_refuse(self):
        for registre in (RegistreConfiance(), None):
            with self.assertRaises(ConsentementError) as ctx:
                analyser_document(signe(), registre=registre)
            self.assertEqual(ctx.exception.code,
                             "consent_signer_untrusted")

    def test_cle_autre_compte_refusee(self):
        # Document au nom de COMPTE, signé par la clé d'AUTRE_COMPTE.
        registre = RegistreConfiance(cles=(CleCompte(
            AUTRE_COMPTE, "cle-2", "ed25519",
            cle_publique_ed25519(GRAINE_AUTRE)),))
        doc = signe(graine=GRAINE_AUTRE, key_id="cle-2")
        with self.assertRaises(ConsentementError) as ctx:
            analyser_document(doc, registre=registre)
        self.assertEqual(ctx.exception.code, "consent_account_mismatch")

    def test_rejeu_par_autre_compte_refuse(self):
        record = analyser_document(signe(), registre=registre_ed25519())
        with self.assertRaises(ConsentementError) as ctx:
            autorise(record, quantum_account_id=AUTRE_COMPTE)
        self.assertEqual(ctx.exception.code, "consent_account_mismatch")

    def test_algorithme_epingle_par_registre(self):
        # Le document prétend HMAC, la clé enregistrée est Ed25519.
        doc = signer_document(document(), key_id="cle-1",
                              algorithm="hmac-sha256", cle=b"k" * 32,
                              signe_le=T0)
        with self.assertRaises(ConsentementError) as ctx:
            analyser_document(doc, registre=registre_ed25519())
        self.assertEqual(ctx.exception.code, "consent_signature_invalid")

    def test_falsification_chaque_champ_critique(self):
        falsifications = {
            "quantum_account_id": AUTRE_COMPTE,
            "subject_id": "sujet-2",
            "voice_profile_id": "profil-2",
            "reference_audio_fingerprint":
                empreinte_audio_octets(b"autre audio"),
            "purposes": ["narration", "podcast"],
            "languages": ["fr", "en"],
            "commercial_use": True,
            "project_ids": [],
            "max_duration_seconds": None,
            "expires_at": (T0 + timedelta(days=365)).isoformat(),
            "consent_id": "consent-2",
        }
        for champ, valeur in falsifications.items():
            doc = signe()
            doc[champ] = valeur
            with self.assertRaises(ConsentementError, msg=champ) as ctx:
                analyser_document(doc, registre=registre_ed25519())
            # Falsifier le compte est attrapé dès la liaison clé↔compte.
            attendu = ("consent_account_mismatch"
                       if champ == "quantum_account_id"
                       else "consent_signature_invalid")
            self.assertEqual(ctx.exception.code, attendu, champ)

    def test_signature_falsifiee_refusee(self):
        doc = signe()
        brut = bytearray(base64.urlsafe_b64decode(
            doc["signature"]["signature"]))
        brut[40] ^= 1
        doc["signature"]["signature"] = base64.urlsafe_b64encode(
            bytes(brut)).decode()
        with self.assertRaises(ConsentementError):
            analyser_document(doc, registre=registre_ed25519())

    def test_signed_at_hors_fenetre_refuse(self):
        doc = signe(signe_le=T0 + timedelta(days=181))
        with self.assertRaises(ConsentementError) as ctx:
            analyser_document(doc, registre=registre_ed25519())
        self.assertEqual(ctx.exception.code, "consent_signature_invalid")

    def test_cle_expiree_a_la_signature_refusee(self):
        registre = registre_ed25519(
            valide_jusqua=T0 - timedelta(days=1))
        with self.assertRaises(ConsentementError) as ctx:
            analyser_document(signe(), registre=registre)
        self.assertEqual(ctx.exception.code, "consent_signer_untrusted")

    def test_champ_inconnu_secret_doublon_refuses(self):
        doc = signe()
        doc["surnom"] = "x"
        with self.assertRaises(ConsentementError):
            analyser_document(doc, registre=registre_ed25519())
        doc = signe()
        doc["access_token"] = "secret"
        with self.assertRaises(ConsentementError) as ctx:
            analyser_document(doc, registre=registre_ed25519())
        self.assertEqual(ctx.exception.code, "secret_field_forbidden")
        texte = json.dumps(signe())
        doublon = texte[:-1] + ', "consent_id": "consent-9"}'
        with self.assertRaises(ConsentementError) as ctx:
            analyser_document(doublon, registre=registre_ed25519())
        self.assertEqual(ctx.exception.code, "consent_malformed")

    def test_compte_mal_forme_refuse(self):
        for compte in ("nlox@example.com", "qacct_court", "", None, 42):
            with self.assertRaises(ConsentementError):
                document(quantum_account_id=compte)


class TestPorteeExpiration(unittest.TestCase):
    def setUp(self):
        self.record = analyser_document(signe(),
                                        registre=registre_ed25519())

    def test_portee_refus(self):
        cas = [
            ({"purpose": "podcast"}, "consent_scope"),
            ({"language": "en"}, "consent_scope"),
            ({"commercial_use": True}, "consent_scope"),
            ({"projet_id": "projet-2"}, "consent_scope"),
            ({"projet_id": None}, "consent_scope"),
            ({"duree_secondes": 601}, "consent_scope"),
            ({"voice_profile_id": "profil-2"},
             "consent_profile_mismatch"),
            ({"empreinte_reference":
              empreinte_audio_octets(b"autre")},
             "consent_reference_mismatch"),
            ({"empreinte_reference": "sha256:" + "0" * 64},
             "consent_reference_mismatch"),
        ]
        for remplacements, code in cas:
            with self.assertRaises(ConsentementError,
                                   msg=str(remplacements)) as ctx:
                autorise(self.record, **remplacements)
            self.assertEqual(ctx.exception.code, code, remplacements)

    def test_expiration_et_pas_encore_valide(self):
        with self.assertRaises(ConsentementError) as ctx:
            autorise(self.record, now=T0 + timedelta(days=180))
        self.assertEqual(ctx.exception.code, "consent_expired")
        with self.assertRaises(ConsentementError) as ctx:
            autorise(self.record, now=T0 - timedelta(hours=1))
        self.assertEqual(ctx.exception.code, "consent_not_yet_valid")
        # Dans la dérive d'horloge tolérée : accepté.
        autorise(self.record, now=T0 - timedelta(minutes=4))

    def test_validite_max_366_jours(self):
        with self.assertRaises(ConsentementError):
            document(expires_at=T0 + timedelta(days=367))
        document(expires_at=T0 + timedelta(days=366))

    def test_projets_vide_couvre_tous_les_projets_du_compte(self):
        doc = signe(document(project_ids=[]))
        record = analyser_document(doc, registre=registre_ed25519())
        autorise(record, projet_id="n-importe-quel-projet")


class TestRevocation(unittest.TestCase):
    def setUp(self):
        self.registre = registre_ed25519()
        self.record = analyser_document(signe(), registre=self.registre)

    def revocation_signee(self, graine=GRAINE, key_id="cle-1",
                          compte=COMPTE):
        return signer_revocation(
            creer_revocation(
                revocation_id="rev-1", quantum_account_id=compte,
                consent_id="consent-1", reason="consent_withdrawn",
                revoked_at=T0 + timedelta(days=2)),
            key_id=key_id, algorithm="ed25519", cle=graine,
            signe_le=T0 + timedelta(days=2))

    def test_revocation_signee_bloque_analyse_et_job(self):
        registre = appliquer_revocation(self.registre, self.revocation_signee(),
                             compte_proprietaire=COMPTE)
        with self.assertRaises(ConsentementError) as ctx:
            analyser_document(signe(), registre=registre)
        self.assertEqual(ctx.exception.code, "consent_revoked")
        # Même un record déjà analysé est bloqué au moment du job.
        with self.assertRaises(ConsentementError) as ctx:
            autorise(self.record, registre=registre)
        self.assertEqual(ctx.exception.code, "consent_revoked")
        # Idempotent.
        self.assertEqual(
            appliquer_revocation(registre, self.revocation_signee(),
                                 compte_proprietaire=COMPTE),
            registre)

    def test_revocation_forgee_ou_autre_compte_refusee(self):
        forgee = self.revocation_signee(graine=GRAINE_AUTRE)
        with self.assertRaises(ConsentementError):
            appliquer_revocation(self.registre, forgee,
                                 compte_proprietaire=COMPTE)
        registre = self.registre.avec_cle(CleCompte(
            AUTRE_COMPTE, "cle-2", "ed25519",
            cle_publique_ed25519(GRAINE_AUTRE)))
        autre = self.revocation_signee(graine=GRAINE_AUTRE,
                                       key_id="cle-2",
                                       compte=AUTRE_COMPTE)
        # Révocation valide mais d'un autre compte que le propriétaire
        # du consentement : refusée dans un registre partagé.
        with self.assertRaises(ConsentementError) as ctx:
            appliquer_revocation(registre, autre,
                                 compte_proprietaire=COMPTE)
        self.assertEqual(ctx.exception.code, "consent_account_mismatch")
        usurpee = self.revocation_signee(graine=GRAINE_AUTRE,
                                         key_id="cle-2", compte=COMPTE)
        with self.assertRaises(ConsentementError) as ctx:
            appliquer_revocation(registre, usurpee,
                                 compte_proprietaire=COMPTE)
        self.assertEqual(ctx.exception.code, "consent_account_mismatch")

    def test_cle_revoquee_bloque_et_peut_encore_revoquer(self):
        registre = self.registre.revoquer_cle("cle-1")
        with self.assertRaises(ConsentementError) as ctx:
            analyser_document(signe(), registre=registre)
        self.assertEqual(ctx.exception.code, "consent_revoked")
        registre = appliquer_revocation(
            registre, self.revocation_signee(),
            compte_proprietaire=COMPTE)
        self.assertIn("consent-1", registre.consentements_revoques)

    def test_compte_revoque_bloque(self):
        registre = self.registre.revoquer_compte(COMPTE)
        with self.assertRaises(ConsentementError) as ctx:
            autorise(self.record, registre=registre)
        self.assertEqual(ctx.exception.code, "consent_revoked")


if __name__ == "__main__":
    unittest.main()
