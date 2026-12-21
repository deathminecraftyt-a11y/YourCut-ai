"""Tests du prototype pur « contrat restauration dialogue audio ».

Signaux synthétiques déterministes uniquement : aucune écoute réelle,
aucun moteur réel — les chiffres prouvent le contrat, pas la qualité
perceptuelle.
"""

import dataclasses
import math
import random
import unittest

from yourcut.catalogue.dialogue_restore_sim import (
    DialogueRestoreError,
    DialogueRestoreParams,
    MeasureWindow,
    ModelDescriptor,
    RestoreRequest,
    apply_restore,
    canonical_samples_hash,
    measure_dialogue,
    preview_restore,
    simulate_restore,
)

RATE = 16_000


def make_signal():
    """2 s mono : 0-0,5 s bruit+ronflement+clics, puis voix 200 Hz."""
    rng = random.Random(20261221)
    out = []
    for i in range(2 * RATE):
        t = i / RATE
        x = 0.05 * math.sin(2 * math.pi * 50 * t)      # ronflement 50 Hz
        x += rng.uniform(-0.02, 0.02)                  # bruit de fond
        if t >= 0.5:
            x += 0.4 * math.sin(2 * math.pi * 200 * t)  # voix simulée
        out.append(x)
    for idx in (1000, 4000, 7000, 20000, 26000):       # clics impulsifs
        out[idx] += 0.9
    return [out]


def make_request(**overrides):
    kwargs = dict(
        source_asset_id="asset-dialogue-001",
        output_asset_id="asset-dialogue-001-restaure",
        model=ModelDescriptor(
            model_id="modele-denoise-sim",
            licence_spdx="Apache-2.0",
            engine_kind="modele_ia_local",
        ),
        params=DialogueRestoreParams(),
        noise_window=MeasureWindow(0.0, 0.5),
        voice_window=MeasureWindow(1.0, 0.5),
    )
    kwargs.update(overrides)
    return RestoreRequest(**kwargs)


class PreviewApplyTest(unittest.TestCase):
    def test_apercu_avant_apres_mesure(self):
        req = make_request()
        preview = preview_restore(make_signal(), RATE, req)
        self.assertIsNotNone(preview.before.noise_rms_dbfs)
        self.assertIsNotNone(preview.after.noise_rms_dbfs)
        # Bruit et ronflement baissés, SNR gagné, voix préservée.
        self.assertGreater(preview.noise_reduction_db, 5.0)
        self.assertGreater(preview.hum_reduction_db, 5.0)
        self.assertGreater(preview.snr_gain_db, 5.0)
        self.assertGreater(preview.voice_change_db, -1.0)
        self.assertGreaterEqual(preview.clicks_fixed, 3)
        self.assertFalse(preview.is_noop)
        self.assertNotEqual(preview.original_hash, preview.derived_hash)
        d = preview.to_dict()
        self.assertTrue(d["non_destructif"])
        self.assertEqual(d["before"]["units"]["rms_dbfs"], "dBFS")
        self.assertEqual(d["deltas"]["units"], "dB")

    def test_apply_preserve_original_hash_et_entree(self):
        req = make_request()
        signal = make_signal()
        snapshot = [list(ch) for ch in signal]
        hash_before = canonical_samples_hash(req.source_asset_id, RATE, signal)
        preview = preview_restore(signal, RATE, req)
        result = apply_restore(preview, signal, RATE, req)
        self.assertTrue(result.original_preserved)
        self.assertEqual(result.original_hash, hash_before)
        self.assertEqual(result.original_hash_after, hash_before)
        self.assertEqual(signal, snapshot)  # entrée jamais mutée
        self.assertEqual(result.output_asset_id, "asset-dialogue-001-restaure")
        self.assertNotEqual(
            canonical_samples_hash(req.output_asset_id, RATE, result.channels),
            hash_before,
        )
        self.assertEqual(result.derived_hash, preview.derived_hash)

    def test_deterministe(self):
        req = make_request()
        a = preview_restore(make_signal(), RATE, req)
        b = preview_restore(make_signal(), RATE, req)
        self.assertEqual(a, b)
        self.assertEqual(
            simulate_restore(make_signal(), RATE, req),
            simulate_restore(make_signal(), RATE, req),
        )

    def test_stereo_et_silence(self):
        req = make_request()
        mono = make_signal()[0]
        preview = preview_restore([mono, mono], RATE, req)
        self.assertEqual(preview.before.channels, 2)
        silent = [[0.0] * RATE]
        req_s = make_request(voice_window=None)
        m = measure_dialogue(silent, RATE, req_s)
        self.assertTrue(m.is_silent)
        self.assertIsNone(m.rms_dbfs)  # pas de faux nombre clampé
        self.assertIsNone(m.peak_dbfs)

    def test_roundtrip_dict(self):
        req = make_request()
        self.assertEqual(RestoreRequest.from_dict(req.to_dict()), req)


class RefusTest(unittest.TestCase):
    def assert_code(self, code, fn):
        with self.assertRaises(DialogueRestoreError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_force_hors_bornes_nan_types(self):
        for bad in (-0.1, 1.01, 2.0):
            self.assert_code(
                "hors_bornes", lambda b=bad: DialogueRestoreParams(strength=b))
        for bad in (float("nan"), float("inf"), float("-inf")):
            self.assert_code(
                "valeur_non_finie", lambda b=bad: DialogueRestoreParams(strength=b))
        for bad in (True, "0.7", None):
            self.assert_code(
                "type_invalide", lambda b=bad: DialogueRestoreParams(strength=b))

    def test_autres_parametres_bornes(self):
        cases = [
            dict(denoise_db=24.1), dict(denoise_db=-1.0),
            dict(declick_strength=1.5), dict(highpass_hz=10.0),
            dict(highpass_hz=float("nan")), dict(hum_hz=55),
            dict(hum_hz=True), dict(hum_harmonics=0), dict(hum_harmonics=6),
            dict(dereverb_strength=-0.1), dict(ceiling_dbfs=0.5),
            dict(ceiling_dbfs=float("inf")), dict(preserve_voice=1),
        ]
        for kwargs in cases:
            with self.assertRaises(DialogueRestoreError, msg=str(kwargs)):
                DialogueRestoreParams(**kwargs)

    def test_licence_modele_inconnue_ou_absente(self):
        for licence in ("", "  ", "Proprietary", "CC-BY-NC-4.0", "inconnue", None):
            self.assert_code(
                "licence_modele_inconnue",
                lambda lic=licence: ModelDescriptor("modele-x", lic),
            )
        for licence in ("GPL-3.0-only", "AGPL-3.0-only"):
            self.assert_code(
                "licence_moteur_separe_requis",
                lambda lic=licence: ModelDescriptor("modele-x", licence),
            )
        for licence in ("MIT", "Apache-2.0", "BSD-3-Clause"):
            ModelDescriptor("modele-x", licence)  # admises, sans erreur
        self.assert_code(
            "type_invalide",
            lambda: ModelDescriptor("modele-x", "MIT", engine_kind="cloud"),
        )

    def test_asset_id_seulement_et_non_destructif(self):
        for bad in ("/tmp/a.wav", "../a", "https://x/a", "a/b", "", "a b", None):
            self.assert_code(
                "asset_id_invalide",
                lambda b=bad: make_request(source_asset_id=b),
            )
        self.assert_code(
            "ecrasement_original_refuse",
            lambda: make_request(output_asset_id="asset-dialogue-001"),
        )
        data = make_request().to_dict()
        data["path"] = "/tmp/a.wav"  # champ chemin injecté : refusé
        self.assert_code("champs_invalides", lambda: RestoreRequest.from_dict(data))
        data = make_request().to_dict()
        data["params"]["filter"] = "afftdn=nr=99"
        self.assert_code("champs_invalides", lambda: RestoreRequest.from_dict(data))
        data = make_request().to_dict()
        data["params"]["units"] = {"strength": "dB"}  # unités forgées
        self.assert_code("champs_invalides", lambda: RestoreRequest.from_dict(data))
        data = make_request().to_dict()
        data["params"]["strength"] = float("nan")  # NaN via sérialisé
        self.assert_code(
            "valeur_non_finie", lambda: RestoreRequest.from_dict(data))

    def test_signal_invalide(self):
        req = make_request()
        sig = make_signal()
        sig[0][10] = float("nan")
        self.assert_code(
            "valeur_non_finie", lambda: preview_restore(sig, RATE, req))
        sig = make_signal()
        sig[0][10] = 99.0
        self.assert_code("hors_bornes", lambda: preview_restore(sig, RATE, req))
        self.assert_code(
            "longueurs_differentes",
            lambda: preview_restore([make_signal()[0], [0.0] * 1000], RATE, req),
        )
        self.assert_code(
            "type_invalide",
            lambda: preview_restore(make_signal(), 16000.0, req),
        )
        self.assert_code(
            "hors_bornes", lambda: preview_restore(make_signal(), 4000, req))

    def test_fenetres_invalides(self):
        self.assert_code(
            "fenetres_chevauchantes",
            lambda: make_request(voice_window=MeasureWindow(0.25, 0.5)),
        )
        req = make_request(noise_window=MeasureWindow(1.9, 0.5),
                           voice_window=None)
        self.assert_code(
            "fenetre_hors_signal",
            lambda: preview_restore(make_signal(), RATE, req),
        )
        self.assert_code(
            "valeur_non_finie", lambda: MeasureWindow(float("nan"), 0.5))

    def test_apply_sans_apercu_ou_forge_ou_retouche(self):
        req = make_request()
        signal = make_signal()
        preview = preview_restore(signal, RATE, req)
        self.assert_code(
            "apercu_manquant", lambda: apply_restore(None, signal, RATE, req))
        forged = dataclasses.replace(preview, noise_reduction_db=99.0)
        self.assert_code(
            "apercu_incoherent",
            lambda: apply_restore(forged, signal, RATE, req))
        forged_id = dataclasses.replace(preview, preview_id="0" * 64)
        self.assert_code(
            "apercu_incoherent",
            lambda: apply_restore(forged_id, signal, RATE, req))
        # Paramètre retouché après aperçu (force différente).
        req2 = make_request(params=DialogueRestoreParams(strength=0.2))
        self.assert_code(
            "apercu_incoherent",
            lambda: apply_restore(preview, signal, RATE, req2))
        # Signal différent après aperçu.
        autre = make_signal()
        autre[0][5000] += 0.1
        self.assert_code(
            "apercu_incoherent",
            lambda: apply_restore(preview, autre, RATE, req))

    def test_force_nulle_sans_effet_refusee_a_apply(self):
        req = make_request(
            params=DialogueRestoreParams(strength=0.0, ceiling_dbfs=0.0))
        signal = [[0.1 * math.sin(2 * math.pi * 200 * i / RATE)
                   for i in range(2 * RATE)]]
        preview = preview_restore(signal, RATE, req)
        self.assertTrue(preview.is_noop)
        self.assert_code(
            "restauration_sans_effet",
            lambda: apply_restore(preview, signal, RATE, req))

    def test_perte_voix_excessive_refusee(self):
        # Bruit fort dans la fenêtre bruit, voix faible ensuite :
        # l'atténuation maximale écraserait la voix.
        rng = random.Random(7)
        signal = [[
            rng.uniform(-0.3, 0.3) if i < RATE // 2
            else 0.02 * math.sin(2 * math.pi * 200 * i / RATE)
            for i in range(2 * RATE)
        ]]
        req = make_request(params=DialogueRestoreParams(
            strength=1.0, denoise_db=24.0, hum_hz=0))
        preview = preview_restore(signal, RATE, req)
        self.assertLess(preview.voice_change_db, -3.0)
        self.assertTrue(any(w.startswith("perte_voix")
                            for w in preview.warnings))
        self.assert_code(
            "perte_voix_excessive",
            lambda: apply_restore(preview, signal, RATE, req))
        # Désactivation explicite de la garde : application possible.
        req_off = make_request(params=DialogueRestoreParams(
            strength=1.0, denoise_db=24.0, hum_hz=0, preserve_voice=False))
        preview_off = preview_restore(signal, RATE, req_off)
        apply_restore(preview_off, signal, RATE, req_off)


if __name__ == "__main__":
    unittest.main()
