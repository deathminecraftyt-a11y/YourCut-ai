# QC stéréo et phase audio déclarés — prototype logique pure

Zone : `yourcut/catalogue/stereo_phase_qc_sim/` (non câblée, aucun MCP,
aucun code produit ne l'importe). Contrat déclaratif : l'hôte décrit une
timeline mono/stéréo fermée et des segments ordonnés portant des mesures
**déclarées** déjà mesurées par l'hôte (niveau gauche/droit en dB,
corrélation de phase dans [-1, 1]), l'IA demande un profil fermé ou des
seuils exacts bornés, le module rend un rapport QC déterministe en
arithmétique rationnelle exacte (`fractions.Fraction`).

## Ce que ce n'est pas

- Aucun audio réel lu ni analysé, aucun équilibre ni aucune phase
  réellement mesurés : confiance du rapport toujours
  `declare_non_verifie`, meilleur verdict `dans_les_seuils_declares` —
  jamais « équilibré », « en phase », « mono-compatible » ni « garanti ».
- Aucun chemin de fichier, aucun secret, aucune correction automatique
  (recentrage, inversion de phase, normalisation, gain) : les champs de
  ces catégories sont refusés nommément (`CHEMIN_INTERDIT`,
  `CORRECTION_AUTO_INTERDITE`, `SECRET_INTERDIT`), où qu'ils
  apparaissent dans les objets fermés, y compris par sous-chaîne
  (`audio_path`, `inverser_phase`, `api_key`…). La sortie est une
  proposition de revue seulement (`correction_appliquee: false`,
  recommandations `appliquee: false`) ; une correction future exigerait
  plan exact + aperçu + approbation humaine.
- Distinct des zones déjà couvertes : analyse audio générale,
  meter/ducking, automation pan, distorsion QC, intelligibilité de la
  parole, stems. Ici, uniquement le QC déclaratif d'équilibre
  gauche/droit et de corrélation de phase sur mesures fournies par
  l'hôte. Un niveau déclaré au-dessus de 0 dB est compté et averti,
  jamais jugé ici (périmètre distorsion).

## Entrées fermées (fail-closed)

Hôte : `{"canaux", "duree_totale_s", "segments"}` uniquement.
`canaux` fermé : `mono` ou `stereo`. `duree_totale_s` dans (0, 86400].
1 à 2000 segments ordonnés, non chevauchants (adjacence
`fin == début suivant` autorisée, trous de couverture autorisés et
avertis), ids opaques uniques `[A-Za-z0-9_-]{1,64}` (jamais un chemin).
Par segment : `debut_s`, `fin_s` (durée dans (0, 3600] s, `fin` dans la
durée totale), `niveau_gauche_db`, `niveau_droit_db` déclarés dans
[-120, 12], `correlation` déclarée dans [-1, 1].

Convention de silence déclaré : un niveau exactement égal au plancher
-120 dB déclare un canal silencieux. La corrélation y est indéfinie
physiquement ; le contrat impose alors `correlation == 0`, exclut le
silence total des durées/moyenne/minimum de corrélation et de la
violation de corrélation, et signale un seul canal silencieux comme
violation propre (`CANAL_SILENCIEUX_DECLARE`, sans double violation de
corrélation pour la même cause). Un niveau sous le plancher est refusé,
jamais clampé ici : c'est à l'hôte de déclarer le plancher.

Mesures incohérentes refusées (`MESURE_INCOHERENTE`) : mono avec niveau
gauche != niveau droit ; mono non silencieux avec corrélation != 1 ;
canal au plancher de silence avec corrélation != 0.

Demande IA : exactement un de `profil` (fermé : `diffusion`, `podcast`,
`musique_large`) ou `seuils` exacts (`ecart_equilibre_max_db` dans
[0, 24], `correlation_min` dans [-1, 1]), plus `max_alertes` optionnel
(entier 1 à 500, défaut 100).

Nombres de décision exacts uniquement : `int` (jamais `bool`),
`Fraction` bornée, ou chaîne `p`, `p/q`, `p.ddd` (point décimal, ni
virgule, ni notation scientifique, ni espaces, ni signe `+`). Flottants
refusés (`FLOTTANT_AMBIGU`, NaN inclus), booléens déguisés refusés
(`BOOLEEN_DEGUISE`), `Decimal` et objets imbriqués refusés
(`TYPE_INVALIDE`). Champs inconnus/manquants, clé non textuelle,
segments dupliqués/chevauchants/non monotones/vides/trop longs/hors
durée totale, mesures hors bornes, demande ambiguë, profil inconnu,
canaux hors `mono`/`stereo` : refus nommé `RefusQC` avec code, aucun
résultat partiel. Zéro segment est refusé (`AUCUN_SEGMENT`) : pas de
verdict vide rassurant. Les agrégats rationnels exacts sont bornés
(4096 bits) : des dénominateurs premiers distincts en masse donnent un
refus nommé `NOMBRE_HORS_BORNES` plutôt qu'une sortie démesurée.

## Calculs exacts et verdicts

Par segment, violations dans un ordre fixe :
`CANAL_SILENCIEUX_DECLARE`, `ECART_EQUILIBRE_EXCESSIF`
(|gauche - droit| > écart max), `CORRELATION_SOUS_SEUIL`
(corrélation < minimum, hors silence). Bornes de seuil incluses (valeur
exactement au seuil = conforme). Écart signé gauche - droit, écart
absolu et direction (`gauche_plus_fort`, `droit_plus_fort`,
`equilibre_exact`) rapportés par segment.

Verdict segment : `dans_les_seuils_declares` (aucune violation),
`critique` (≥ 2 violations, ou corrélation sous le seuil et ≤ -1/2, ou
excès d'écart ≥ 12 dB au-delà du seuil), sinon `a_revoir`. Verdict
global : `critique` si au moins un segment critique ou si la proportion
de durée couverte hors seuils dépasse strictement 1/2 ; `a_revoir` si
une durée hors seuils subsiste ; sinon `dans_les_seuils_declares`.

Rapport (dict JSON-sérialisable, rationnels en chaînes exactes) :
totaux (durée totale déclarée, couverte, non couverte et proportion de
couverture ; durée et proportion hors seuils sur la durée couverte ;
nombres de segments hors seuils/critiques ; écart absolu maximal et son
segment, écart absolu moyen pondéré par la durée couverte, silence
inclus ; corrélation minimale et moyenne pondérée hors silence —
`null` si aucune corrélation évaluable ; durées de silence total, de
canal silencieux, de corrélation négative (< 0), faible ([0, 1/5),
convention de prototype indépendante du profil) et sous le seuil
demandé, hors silence ; segments au-dessus de 0 dB comptés ; détail par
critère, durées non additives entre critères), pire segment hors seuils
(tri documenté : plus de violations, puis corrélation déclarée la plus
basse, puis écart absolu le plus grand, puis début, puis id ; `null` si
aucun), verdict et valeurs déclarées par segment (au plus 2000, borne
d'entrée), alertes triées (critiques d'abord, puis début, id, code)
citant id, valeur déclarée et seuil, bornées par `max_alertes` avec
`alertes_total` et `alertes_tronquees` signalés, recommandations de
revue fermées dédupliquées triées (`appliquee: false`, condition
`plan_exact_apercu_approbation_humaine`), avertissements bornés triés
(codes fermés, au plus un par cause : mono sans équilibre à évaluer,
couverture partielle, corrélation négative/faible déclarée même dans
les seuils d'un profil permissif, silence total, stéréo déclaré sans
différence gauche/droit, niveaux au-dessus de 0 dB, alertes tronquées).
Fonction pure : entrées jamais mutées, idempotente.

## Profils fermés

| Profil | Écart max (dB) | Corrélation min |
|---|---|---|
| `diffusion` | 3/2 | 0 |
| `podcast` | 3 | 1/5 |
| `musique_large` | 6 | -1/4 |

Ces seuils sont des conventions de prototype, pas des normes de
diffusion validées. Le profil `musique_large` tolère une corrélation
légèrement négative : la durée négative reste comptée et avertie, le
verdict ne revendique rien au-delà des seuils déclarés.

## Preuves et limites

Depuis `~/workspace/YourCut-ai` :

```
python3 -m unittest yourcut.catalogue.stereo_phase_qc_sim.tests.test_stereo_phase_qc_sim
python3 -m py_compile yourcut/catalogue/stereo_phase_qc_sim/*.py yourcut/catalogue/stereo_phase_qc_sim/tests/*.py
python3 -m yourcut.catalogue.stereo_phase_qc_sim
```

Non vérifié / hors périmètre : aucune mesure réelle (niveaux,
corrélation) n'est produite ni validée ici — tout dépend de l'hôte, y
compris la nature du niveau déclaré (crête, RMS…) que le contrat ne
distingue pas ; les seuils des profils et la bande « faible » ne sont
pas étalonnés sur des écoutes ; la convention silence = plancher exact
-120 dB et corrélation 0 doit être adoptée par l'hôte réel ; aucun
câblage produit, MCP ou interface ; statut matrice 1320 non promu par
ce prototype.
