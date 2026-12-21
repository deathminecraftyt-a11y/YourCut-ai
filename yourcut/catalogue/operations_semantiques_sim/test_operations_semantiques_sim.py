"""Tests du prototype pur « contrat opérations sémantiques A ».

Nominaux : lot mixte 4 kinds, aperçu obligatoire, ids stables, undo/
redo, rejeu de journal. Négatifs : NaN/infini/flottant, durée négative
ou nulle, clip/effet inconnu, hors bornes sans clamp, enums, clés,
adjacence, chevauchements, aperçu absent/divergent/périmé, journal
altéré. Chaque refus vérifie que l'état d'origine est inchangé.
"""

from __future__ import annotations

import copy
import math
import unittest

from yourcut.catalogue.operations_semantiques_sim import (
    Journal,
    OperationRefusal,
    RationalTime,
    State,
    apply_preview,
    plan,
    replay,
)


def t(num: int, den: int = 1) -> dict:
    return {"num": num, "den": den}


def etat_initial() -> State:
    # clip_a [0,4) et clip_b [4,8) adjacents sur track_v1 ; clip_c libre.
    return State(
        clips=[
            {"id": "clip_a", "track_id": "track_v1",
             "start": t(0), "duration": t(4)},
            {"id": "clip_b", "track_id": "track_v1",
             "start": t(4), "duration": t(4)},
            {"id": "clip_c", "track_id": "track_v2",
             "start": t(0), "duration": t(10)},
        ],
        effects=[{"id": "fx_opacite", "clip_id": "clip_a"}],
    )


def lot_mixte() -> list[dict]:
    return [
        {"kind": "transition", "action": "set", "from_clip_id": "clip_a",
         "to_clip_id": "clip_b", "transition_kind": "fondu",
         "duration": t(1, 2)},
        {"kind": "keyframe", "action": "set", "effect_id": "fx_opacite",
         "clip_id": "clip_a", "property": "opacity", "at": t(1, 3),
         "value_milli": 500, "interpolation": "bezier"},
        {"kind": "texte", "action": "set", "track_id": "track_titre",
         "start": t(1), "duration": t(2), "text": "Bonjour",
         "position": "lower_third", "template_id": "titre"},
        {"kind": "vitesse", "action": "set", "clip_id": "clip_c",
         "speed_num": 3, "speed_den": 2},
    ]


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.state = etat_initial()
        self.hash_initial = self.state.hash()

    def refuse(self, ops, code: str) -> None:
        with self.assertRaises(OperationRefusal) as ctx:
            plan(self.state, ops)
        self.assertEqual(ctx.exception.code, code, str(ctx.exception))
        self.assertEqual(self.state.hash(), self.hash_initial,
                         "un refus ne doit jamais muter l'état")


class TestNominal(Base):
    def test_lot_mixte_4_kinds_apercu_puis_apply(self):
        apercu = plan(self.state, lot_mixte())
        # Aperçu avant/après complet, plan sans mutation.
        self.assertEqual(self.state.hash(), self.hash_initial)
        self.assertEqual(apercu.before_hash, self.hash_initial)
        self.assertNotEqual(apercu.before_hash, apercu.after_hash)
        sections = {d["section"] for d in apercu.diff}
        self.assertEqual(sections,
                         {"transitions", "keyframes", "texts", "clips"})
        self.assertEqual(len(apercu.op_ids), 4)
        nouvel = apply_preview(self.state, apercu, apercu.preview_hash)
        self.assertEqual(nouvel.hash(), apercu.after_hash)
        self.assertEqual(nouvel.revision, 1)
        snap = nouvel.snapshot()
        # Vitesse 3/2 sur 10 s ⇒ durée rationnelle exacte 20/3 s.
        self.assertEqual(snap["clips"]["clip_c"]["duration"],
                         {"num": 20, "den": 3})
        self.assertEqual(snap["clips"]["clip_c"]["speed"],
                         {"num": 3, "den": 2})
        (kf,) = snap["keyframes"].values()
        self.assertEqual(kf["at"], {"num": 1, "den": 3})
        self.assertEqual(kf["value_milli"], 500)

    def test_ids_stables_et_derives_deterministes(self):
        a = plan(self.state, lot_mixte())
        b = plan(etat_initial(), lot_mixte())
        self.assertEqual(a.op_ids, b.op_ids)
        self.assertEqual(a.preview_hash, b.preview_hash)
        self.assertEqual(a.after_hash, b.after_hash)
        (tid,) = a.after["transitions"]
        (txtid,) = a.after["texts"]
        self.assertRegex(tid, r"^tr_[0-9a-f]{16}$")
        self.assertRegex(txtid, r"^txt_[0-9a-f]{16}$")
        for oid in a.op_ids:
            self.assertRegex(oid, r"^op_[0-9a-f]{16}$")

    def test_rationnel_normalise_meme_hash(self):
        self.assertEqual(RationalTime(2, 4), RationalTime(1, 2))
        ops = lot_mixte()
        ops[0] = {**ops[0], "duration": t(2, 4)}
        self.assertEqual(plan(self.state, ops).preview_hash,
                         plan(self.state, lot_mixte()).preview_hash)

    def test_remove_transition_texte_keyframe(self):
        journal = Journal()
        apercu = plan(self.state, lot_mixte())
        etat1 = journal.record_apply(self.state, apercu,
                                     apercu.preview_hash)
        (tid,) = apercu.after["transitions"]
        (txtid,) = apercu.after["texts"]
        apercu2 = plan(etat1, [
            {"kind": "transition", "action": "remove",
             "transition_id": tid},
            {"kind": "texte", "action": "remove", "text_id": txtid},
            {"kind": "keyframe", "action": "remove",
             "effect_id": "fx_opacite", "clip_id": "clip_a",
             "property": "opacity", "at": t(1, 3)},
        ])
        etat2 = journal.record_apply(etat1, apercu2, apercu2.preview_hash)
        snap = etat2.snapshot()
        self.assertEqual(snap["transitions"], {})
        self.assertEqual(snap["texts"], {})
        self.assertEqual(snap["keyframes"], {})

    def test_vitesse_retour_1_sur_1_restaure_duree_exacte(self):
        apercu = plan(self.state, [lot_mixte()[3]])
        etat1 = apply_preview(self.state, apercu, apercu.preview_hash)
        apercu2 = plan(etat1, [{"kind": "vitesse", "action": "set",
                                "clip_id": "clip_c",
                                "speed_num": 1, "speed_den": 1}])
        etat2 = apply_preview(etat1, apercu2, apercu2.preview_hash)
        self.assertEqual(
            etat2.snapshot()["clips"]["clip_c"]["duration"], t(10))


class TestApercuObligatoire(Base):
    def test_apply_sans_apercu_presente_refuse(self):
        apercu = plan(self.state, lot_mixte())
        for presente in (None, ""):
            with self.assertRaises(OperationRefusal) as ctx:
                apply_preview(self.state, apercu, presente)
            self.assertEqual(ctx.exception.code, "apercu_obligatoire")

    def test_apply_hash_divergent_refuse(self):
        apercu = plan(self.state, lot_mixte())
        with self.assertRaises(OperationRefusal) as ctx:
            apply_preview(self.state, apercu, "0" * 64)
        self.assertEqual(ctx.exception.code, "apercu_divergent")

    def test_apercu_perime_refuse(self):
        apercu = plan(self.state, lot_mixte())
        autre = plan(self.state, [lot_mixte()[3]])
        etat1 = apply_preview(self.state, autre, autre.preview_hash)
        with self.assertRaises(OperationRefusal) as ctx:
            apply_preview(etat1, apercu, apercu.preview_hash)
        self.assertEqual(ctx.exception.code, "etat_divergent")

    def test_apercu_mute_apres_calcul_refuse(self):
        apercu = plan(self.state, lot_mixte())
        apercu.after["texts"].clear()  # altération post-calcul
        with self.assertRaises(OperationRefusal) as ctx:
            apply_preview(self.state, apercu, apercu.preview_hash)
        self.assertEqual(ctx.exception.code, "apercu_divergent")
        self.assertEqual(self.state.hash(), self.hash_initial)

    def test_lot_sans_changement_refuse(self):
        # Vitesse déjà 1/1 : rien à approuver.
        self.refuse([{"kind": "vitesse", "action": "set",
                      "clip_id": "clip_c", "speed_num": 1, "speed_den": 1}],
                    "aucun_changement")
        self.refuse([], "lot_vide")


class TestJournal(Base):
    def _deux_lots(self):
        journal = Journal()
        a1 = plan(self.state, lot_mixte())
        etat1 = journal.record_apply(self.state, a1, a1.preview_hash)
        a2 = plan(etat1, [{"kind": "texte", "action": "set",
                           "track_id": "track_titre", "start": t(5),
                           "duration": t(1), "text": "Fin"}])
        etat2 = journal.record_apply(etat1, a2, a2.preview_hash)
        return journal, etat1, etat2

    def test_undo_exact_puis_redo(self):
        journal, etat1, etat2 = self._deux_lots()
        retour = journal.undo(etat2)
        self.assertEqual(retour.hash(), etat1.hash())
        retour = journal.undo(retour)
        self.assertEqual(retour.hash(), self.hash_initial)
        with self.assertRaises(OperationRefusal) as ctx:
            journal.undo(retour)
        self.assertEqual(ctx.exception.code, "journal_vide")
        avant = journal.redo(retour)
        self.assertEqual(avant.hash(), etat1.hash())
        avant = journal.redo(avant)
        self.assertEqual(avant.hash(), etat2.hash())

    def test_rejeu_journal_exporte(self):
        journal, _, etat2 = self._deux_lots()
        rejoue = replay(etat_initial(), journal.export())
        self.assertEqual(rejoue.hash(), etat2.hash())
        self.assertEqual(rejoue.snapshot(), etat2.snapshot())

    def test_journal_altere_refuse_au_rejeu(self):
        journal, _, _ = self._deux_lots()
        for champ, valeur in (("after_hash", "0" * 64),
                              ("preview_hash", "0" * 64),
                              ("seq", 99)):
            exporte = copy.deepcopy(journal.export())
            exporte[0][champ] = valeur
            with self.assertRaises(OperationRefusal) as ctx:
                replay(etat_initial(), exporte)
            self.assertEqual(ctx.exception.code, "journal_divergent",
                             champ)
        # Opération altérée dans le journal : hash d'op divergent.
        exporte = copy.deepcopy(journal.export())
        exporte[0]["ops"][1]["value_milli"] = 501
        with self.assertRaises(OperationRefusal):
            replay(etat_initial(), exporte)
        # Snapshot avant altéré : refus même si les hashes sont intacts.
        exporte = copy.deepcopy(journal.export())
        exporte[0]["before"]["revision"] = 42
        with self.assertRaises(OperationRefusal) as ctx:
            replay(etat_initial(), exporte)
        self.assertEqual(ctx.exception.code, "journal_divergent")

    def test_undo_etat_divergent_refuse(self):
        journal, etat1, _ = self._deux_lots()
        with self.assertRaises(OperationRefusal) as ctx:
            journal.undo(etat1)  # pas l'état après la dernière entrée
        self.assertEqual(ctx.exception.code, "journal_divergent")


class TestRefusNumeriques(Base):
    def test_nan_infini_flottant_refuses(self):
        base = lot_mixte()
        for valeur, code in ((math.nan, "parametre_non_fini"),
                             (math.inf, "parametre_non_fini"),
                             (-math.inf, "parametre_non_fini"),
                             (0.5, "type_invalide")):
            ops = copy.deepcopy(base)
            ops[1]["value_milli"] = valeur
            self.refuse(ops, code)
        ops = copy.deepcopy(base)
        ops[0]["duration"] = {"num": math.nan, "den": 1}
        self.refuse(ops, "parametre_non_fini")

    def test_bool_nest_pas_un_entier(self):
        ops = lot_mixte()
        ops[3] = {**ops[3], "speed_num": True}
        self.refuse(ops, "type_invalide")

    def test_duree_negative_et_nulle(self):
        ops = lot_mixte()
        ops[0] = {**ops[0], "duration": t(-1, 2)}
        self.refuse(ops, "duree_negative")
        ops = lot_mixte()
        ops[2] = {**ops[2], "duration": t(-2)}
        self.refuse(ops, "duree_negative")
        ops = lot_mixte()
        ops[2] = {**ops[2], "duration": t(0)}
        self.refuse(ops, "duree_nulle")
        # Fondu de durée 0 refusé ; cut de durée 0 accepté, cut > 0 refusé.
        ops = lot_mixte()
        ops[0] = {**ops[0], "duration": t(0)}
        self.refuse(ops, "duree_nulle")
        cut = [{"kind": "transition", "action": "set",
                "from_clip_id": "clip_a", "to_clip_id": "clip_b",
                "transition_kind": "cut", "duration": t(1)}]
        self.refuse(cut, "hors_bornes")
        cut[0]["duration"] = t(0)
        plan(self.state, cut)  # nominal, ne lève pas

    def test_temps_negatif_et_denominateur(self):
        ops = lot_mixte()
        ops[1] = {**ops[1], "at": t(-1)}
        self.refuse(ops, "temps_negatif")
        ops = lot_mixte()
        ops[2] = {**ops[2], "start": t(-1)}
        self.refuse(ops, "temps_negatif")
        ops = lot_mixte()
        ops[0] = {**ops[0], "duration": {"num": 1, "den": 0}}
        self.refuse(ops, "denominateur_nul")
        ops = lot_mixte()
        ops[0] = {**ops[0], "duration": {"num": 1, "den": -2}}
        self.refuse(ops, "hors_bornes")

    def test_hors_bornes_sans_clamp(self):
        # Keyframe opacity 1001 milli : refus, pas de clamp à 1000.
        ops = lot_mixte()
        ops[1] = {**ops[1], "value_milli": 1001}
        self.refuse(ops, "hors_bornes")
        self.assertEqual(self.state.snapshot()["keyframes"], {})
        ops = lot_mixte()
        ops[1] = {**ops[1], "value_milli": -1}
        self.refuse(ops, "hors_bornes")
        # Bornes exactes acceptées.
        for valeur in (0, 1000):
            ops = lot_mixte()
            ops[1] = {**ops[1], "value_milli": valeur}
            plan(self.state, ops)
        # Vitesse : ratio > 10, < 1/10, parties hors [1, 1000].
        for num, den in ((11, 1), (1, 11), (0, 1), (1001, 100),
                         (1, 1001), (-2, 1)):
            self.refuse([{"kind": "vitesse", "action": "set",
                          "clip_id": "clip_c", "speed_num": num,
                          "speed_den": den}], "hors_bornes")
        # Texte trop long.
        ops = lot_mixte()
        ops[2] = {**ops[2], "text": "x" * 501}
        self.refuse(ops, "hors_bornes")
        # Transition plus longue que le plus court clip (4 s).
        ops = lot_mixte()
        ops[0] = {**ops[0], "duration": t(5)}
        self.refuse(ops, "hors_bornes")
        # Keyframe au-delà du clip (4 s), borne exacte acceptée.
        ops = lot_mixte()
        ops[1] = {**ops[1], "at": t(9, 2)}
        self.refuse(ops, "hors_bornes")
        ops = lot_mixte()
        ops[1] = {**ops[1], "at": t(4)}
        plan(self.state, ops)


class TestRefusReferencesEtSchema(Base):
    def test_clip_inconnu_chaque_kind(self):
        ops = lot_mixte()
        ops[0] = {**ops[0], "to_clip_id": "clip_zzz"}
        self.refuse(ops, "clip_inconnu")
        ops = lot_mixte()
        ops[1] = {**ops[1], "clip_id": "clip_zzz"}
        self.refuse(ops, "clip_inconnu")
        self.refuse([{"kind": "vitesse", "action": "set",
                      "clip_id": "clip_zzz", "speed_num": 2,
                      "speed_den": 1}], "clip_inconnu")

    def test_effet_inconnu_et_clip_incoherent(self):
        ops = lot_mixte()
        ops[1] = {**ops[1], "effect_id": "fx_zzz"}
        self.refuse(ops, "effet_inconnu")
        ops = lot_mixte()
        ops[1] = {**ops[1], "clip_id": "clip_b"}  # effet sur clip_a
        self.refuse(ops, "clip_incoherent")

    def test_kind_action_cle_enum_inconnus(self):
        self.refuse([{"kind": "effet", "action": "set"}], "kind_inconnu")
        self.refuse([{"kind": "vitesse", "action": "remove",
                      "clip_id": "clip_c"}], "action_inconnue")
        ops = lot_mixte()
        ops[3] = {**ops[3], "ripple": True}
        self.refuse(ops, "parametre_inconnu")
        ops = lot_mixte()
        del ops[3]["speed_den"]
        self.refuse(ops, "parametre_manquant")
        ops = lot_mixte()
        ops[0] = {**ops[0], "transition_kind": "explosion"}
        self.refuse(ops, "hors_bornes")
        ops = lot_mixte()
        ops[1] = {**ops[1], "property": "blur"}
        self.refuse(ops, "hors_bornes")
        ops = lot_mixte()
        ops[2] = {**ops[2], "position": "coin"}
        self.refuse(ops, "hors_bornes")

    def test_direction_requise_ou_interdite(self):
        wipe = {"kind": "transition", "action": "set",
                "from_clip_id": "clip_a", "to_clip_id": "clip_b",
                "transition_kind": "wipe", "duration": t(1)}
        self.refuse([wipe], "parametre_manquant")
        plan(self.state, [{**wipe, "direction": "gauche"}])
        fondu = {**wipe, "transition_kind": "fondu", "direction": "gauche"}
        self.refuse([fondu], "parametre_inconnu")

    def test_id_invalide_et_remove_inconnu(self):
        self.refuse([{"kind": "vitesse", "action": "set",
                      "clip_id": "../clip_c", "speed_num": 2,
                      "speed_den": 1}], "id_invalide")
        self.refuse([{"kind": "transition", "action": "remove",
                      "transition_id": "tr_zzz"}], "transition_inconnue")
        self.refuse([{"kind": "texte", "action": "remove",
                      "text_id": "txt_zzz"}], "texte_inconnu")
        self.refuse([{"kind": "keyframe", "action": "remove",
                      "effect_id": "fx_opacite", "clip_id": "clip_a",
                      "property": "opacity", "at": t(1)}],
                    "keyframe_inconnu")

    def test_texte_vide_ou_controle(self):
        for texte in ("", "   ", "a\x00b"):
            ops = lot_mixte()
            ops[2] = {**ops[2], "text": texte}
            self.refuse(ops, "type_invalide")


class TestInvariantsFinaux(Base):
    def test_transition_non_adjacente(self):
        self.refuse([{"kind": "transition", "action": "set",
                      "from_clip_id": "clip_b", "to_clip_id": "clip_a",
                      "transition_kind": "fondu", "duration": t(1)}],
                    "transition_non_adjacente")
        self.refuse([{"kind": "transition", "action": "set",
                      "from_clip_id": "clip_a", "to_clip_id": "clip_c",
                      "transition_kind": "fondu", "duration": t(1)}],
                    "transition_non_adjacente")

    def test_transition_paire_dupliquee(self):
        ops = [lot_mixte()[0],
               {**lot_mixte()[0], "transition_id": "tr_autre",
                "duration": t(1)}]
        self.refuse(ops, "transition_dupliquee")

    def test_texte_chevauchant(self):
        ops = [lot_mixte()[2],
               {"kind": "texte", "action": "set", "track_id": "track_titre",
                "start": t(2), "duration": t(2), "text": "Chevauche"}]
        self.refuse(ops, "chevauchement")
        # Même horaire, autre piste : accepté.
        ops[1] = {**ops[1], "track_id": "track_autre"}
        plan(self.state, ops)

    def test_vitesse_ecrase_voisin_refusee(self):
        # clip_a ralenti ×1/2 ⇒ durée 8 s, écrase clip_b [4,8).
        self.refuse([{"kind": "vitesse", "action": "set",
                      "clip_id": "clip_a", "speed_num": 1,
                      "speed_den": 2}], "chevauchement")

    def test_vitesse_invalide_keyframe_existant(self):
        journal = Journal()
        apercu = plan(self.state, [lot_mixte()[1]])  # kf à 1/3 s
        etat1 = journal.record_apply(self.state, apercu,
                                     apercu.preview_hash)
        # clip_a ×10 ⇒ durée 2/5 s… kf à 1/3 ≤ 2/5 : encore valide.
        # ×10 puis keyframe à 3 s dans le même lot : invalide au final.
        with self.assertRaises(OperationRefusal) as ctx:
            plan(etat1, [
                {"kind": "vitesse", "action": "set", "clip_id": "clip_a",
                 "speed_num": 10, "speed_den": 1},
                {"kind": "keyframe", "action": "set",
                 "effect_id": "fx_opacite", "clip_id": "clip_a",
                 "property": "scale", "at": t(3), "value_milli": 1000},
            ])
        self.assertEqual(ctx.exception.code, "hors_bornes")
        self.assertEqual(etat1.hash(), apercu.after_hash)

    def test_lot_atomique_valide_puis_invalide(self):
        ops = lot_mixte() + [{"kind": "vitesse", "action": "set",
                              "clip_id": "clip_zzz", "speed_num": 2,
                              "speed_den": 1}]
        self.refuse(ops, "clip_inconnu")
        self.assertEqual(self.state.snapshot()["transitions"], {})


if __name__ == "__main__":
    unittest.main()
