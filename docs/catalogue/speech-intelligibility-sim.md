# QC intelligibilité de la parole déclarée — prototype logique pure

Zone : `yourcut/catalogue/speech_intelligibility_sim/` (non câblée, aucun
MCP, aucun code produit ne l'importe). Contrat déclaratif : l'hôte décrit
des segments de parole et des mesures **déclarées**, l'IA demande un profil
fermé ou des seuils exacts bornés, le module rend un rapport QC
déterministe en arithmétique rationnelle exacte (`fractions.Fraction`).

## Ce que ce n'est pas

- Aucun audio réel lu ni analysé, aucune intelligibilité réellement
  mesurée : confiance du rapport toujours `declare_non_verifie`, meilleur
  verdict `dans_les_seuils_declares` — jamais « safe », « intelligible »
  ni « garanti ».
- Aucune identification de locuteur, aucune biométrie, aucun chemin de
  fichier, aucune correction ni suppression automatique. Les champs de
  ces catégories sont refusés nommément (`CHEMIN_INTERDIT`,
  `CORRECTION_AUTO_INTERDITE`, `IDENTITE_INTERDITE`), où qu'ils
  apparaissent dans les objets fermés. Aucun segment n'est désigné pour
  suppression ; une correction future exigerait plan exact + aperçu +
  approbation humaine.
- Distinct des zones déjà couvertes : analyse audio générale,
  restauration dialogue, réduction de bruit, EQ/compresseur,
  meter/ducking, transcription, diarisation, événements audio. Ici,
  uniquement le QC déclaratif sur mesures fournies par l'hôte.

## Entrées fermées (fail-closed)

Hôte : `{"segments": [...]}` uniquement, 1 à 2000 segments ordonnés,
non chevauchants (adjacence `fin == début suivant` autorisée), ids
opaques anonymes uniques `[A-Za-z0-9_-]{1,64}`. Par segment : `debut_s`,
`fin_s` (0 à 86400 s, durée ≤ 3600 s), `snr_db` déclaré (−30 à 60),
`reverberation_s` déclarée (0 à 10), `debit_mots_min` déclaré (30 à 400),
`musique_presente` et `effets_presents` booléens stricts,
`confiance_transcription` optionnelle (0 à 1).

Demande IA : exactement un de `profil` (fermé : `podcast`,
`video_courte`, `accessibilite_renforcee`) ou `seuils` exacts
(`snr_min_db`, `reverberation_max_s`, `debit_min_mots_min` <
`debit_max_mots_min`, `musique_sur_parole_autorisee`,
`confiance_transcription_min` optionnel), plus `max_alertes` optionnel
(entier 1 à 500, défaut 100).

Nombres de décision exacts uniquement : `int` (jamais `bool`),
`Fraction` bornée, ou chaîne `p`, `p/q`, `p.ddd` (point décimal, ni
virgule, ni notation scientifique, ni espaces, ni signe `+`). Flottants
refusés (`FLOTTANT_AMBIGU`), booléens déguisés refusés
(`BOOLEEN_DEGUISE` : `1` pour un booléen, `True` pour un nombre).
Champs inconnus/manquants, segments dupliqués/chevauchants/non
monotones/vides/trop longs, mesures hors bornes, demande ambiguë,
profil inconnu, seuils de débit incohérents : refus nommé `RefusQC`
avec code, aucun résultat partiel. Zéro segment est refusé
(`AUCUN_SEGMENT`) : pas de verdict vide rassurant.

## Calculs exacts et verdicts

Par segment, violations dans un ordre fixe : `SNR_SOUS_SEUIL`,
`REVERBERATION_AU_DESSUS_SEUIL`, `DEBIT_TROP_RAPIDE`, `DEBIT_TROP_LENT`,
`MUSIQUE_SUR_PAROLE_NON_AUTORISEE`, `CONFIANCE_TRANSCRIPTION_BASSE`,
`CONFIANCE_TRANSCRIPTION_NON_DECLAREE`. Bornes de seuil incluses (valeur
exactement au seuil = conforme). Si un seuil de confiance est en vigueur
(profils, ou seuil explicite), une confiance non déclarée est une
violation : fail-closed, même si le seuil vaut 0. Sans seuil de
confiance, elle n'est pas évaluée. La présence d'effets déclarée est
comptée mais jamais une violation (aucun niveau d'effets n'est déclaré,
donc rien à comparer) ; la musique déclarée est toujours comptée, et
n'est une violation que si le profil/seuil ne l'autorise pas sur la
parole.

Verdict segment : `dans_les_seuils_declares` (aucune violation),
`critique` (≥ 2 violations, ou déficit SNR ≥ 10 dB, ou excès de
réverbération ≥ 2 s), sinon `a_revoir`. Verdict global : `critique` si
au moins un segment critique ou si la proportion de durée hors seuils
dépasse strictement 1/2 ; `a_revoir` si une durée hors seuils subsiste ;
sinon `dans_les_seuils_declares`.

Rapport (dict JSON-sérialisable, rationnels en chaînes exactes) :
totaux (durée de parole, durée et proportion hors seuils, nombres de
segments hors seuils/critiques, chevauchements musique et effets
déclarés en nombre et durée, détail par critère — durées par critère
non additives entre critères), pire segment hors seuils (tri documenté :
plus de violations, puis SNR déclaré le plus bas, puis réverbération
déclarée la plus haute, puis début, puis id ; `null` si aucun), verdict
et valeurs déclarées par segment, alertes triées (critiques d'abord,
puis début, id, code) citant id, valeur déclarée et seuil, bornées par
`max_alertes` avec `alertes_total` et `alertes_tronquees` signalés,
recommandations de revue fermées dédupliquées triées (`appliquee:
false`, condition `plan_exact_apercu_approbation_humaine`),
avertissements bornés triés. Fonction pure : entrées jamais mutées,
idempotente.

## Profils fermés

| Profil | SNR min (dB) | Réverb. max (s) | Débit (mots/min) | Musique sur parole | Confiance min |
|---|---|---|---|---|---|
| `podcast` | 12 | 4/5 | 90–180 | non | 17/20 |
| `video_courte` | 10 | 1 | 100–200 | oui | 4/5 |
| `accessibilite_renforcee` | 18 | 1/2 | 80–160 | non | 23/25 |

Ces seuils sont des conventions de prototype, pas des normes
d'intelligibilité validées.

## Preuves et limites

Depuis `~/workspace/YourCut-ai` :

```
python3 -m unittest yourcut.catalogue.speech_intelligibility_sim.tests.test_intelligibilite
python3 -m py_compile yourcut/catalogue/speech_intelligibility_sim/*.py yourcut/catalogue/speech_intelligibility_sim/tests/*.py
python3 -m yourcut.catalogue.speech_intelligibility_sim
```

Non vérifié / hors périmètre : aucune mesure réelle (SNR,
réverbération, débit, confiance) n'est produite ni validée ici — tout
dépend de l'hôte ; les seuils des profils ne sont pas étalonnés sur des
écoutes ; aucun câblage produit, MCP ou interface ; statut matrice
1320 non promu par ce prototype.
