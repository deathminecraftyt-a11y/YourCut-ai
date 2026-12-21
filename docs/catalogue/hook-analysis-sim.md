# Analyse hook Shorts IA — prototype pur (contrat déclaratif)

Prototype logique pure, sans produit, sans MCP, sans média réel :
`yourcut/catalogue/hook_analysis_sim/`. Aucun statut de la matrice 1320
n'est promu par ce document.

## Objet

L'hôte déclare les événements des premières secondes d'un Short déjà
décrit (accroche texte / visuelle / sonore, sujet, promesse, preuve,
question, contraste, appel à l'action) dans une fenêtre exacte, avec des
scores déclarés rationnels bornés (clarté, lisibilité). Le contrat calcule
en entiers et rationnels exacts :

- délais du premier sujet, de la première promesse, de la première preuve
  (et premier texte / visuel / sonore déclarés), relatifs au début de la
  fenêtre ;
- densité d'événements par seconde (rationnel exact + milli arrondi
  half-up d'affichage, jamais utilisé pour décider) ;
- couverture de la fenêtre, trou initial, trou final, plus grand trou
  interne, trous internes au-delà de la cible ;
- moyennes et minima exacts des scores déclarés ;
- verdict prudent **par rapport aux cibles déclarées seulement** :
  `donnees_insuffisantes`, `a_revoir_prioritaire`, `a_revoir` ou
  `conforme_aux_cibles_declarees` ;
- avertissements et recommandations de revue bornés (64 chacun,
  troncature signalée par `warnings_truncated` /
  `recommendations_truncated` et totaux exacts).

## Non-objectifs (explicites)

- **Aucune prédiction de rétention, de vues ou de performance.** Les
  cibles sont des bornes de revue déclarées, pas des seuils mesurés.
  Toute clé de prédiction/garantie (`prediction_retention`,
  `vues_garanties`, `score_viral`, …) est refusée :
  `prediction_interdite`.
- Aucune détection réelle : rien n'est lu, ni fichier, ni chemin, ni URL
  (`champ_interdit`, `chemin_interdit`).
- Aucune modification : sortie `proposition_revue_seulement: true`,
  `applique: false`, recommandations en `action: "a_revoir"` seulement.
  Toute modification future exige plan exact, aperçu et approbation
  humaine, hors de ce prototype.

## Contrat fail-closed

Schémas `yourcut.hook_analysis.request.v1` /
`yourcut.hook_analysis.result.v1`. Refus nommés, sans résultat partiel,
sans jamais échoer le texte déclaré (libellés absents de la sortie et des
messages d'erreur) :

- champs inconnus / manquants, schéma ou profil inconnu, type
  d'événement ou canal hors ensembles fermés ;
- booléens déguisés (`booleen_deguise`), flottants même entiers
  (`flottant_interdit`), chaînes à la place de nombres ;
- fenêtre exacte bornée (début 0–60 000 ms, durée 500–30 000 ms),
  événements 1–128, ordonnés, sans chevauchement (adjacence autorisée),
  sans doublon d'identifiant, entièrement dans la fenêtre ;
- scores rationnels `{numerateur, denominateur}` bornés (dénominateur
  1–1 000, score ≤ 1) ; lisibilité refusée sur un canal sans texte
  (`score_incoherent`) ;
- libellés ≤ 80 caractères, sans chemin ni caractère de contrôle/format ;
  identifiants au format fermé `[A-Za-z0-9][A-Za-z0-9._-]*` ;
- cibles personnalisées bornées et jamais supérieures à la fenêtre ;
- entrée hostile bornée : budget de nœuds et profondeur de scan limités
  (`entree_trop_grande`), sortie JSON bornée.

Profils cibles fermés (indicatifs, à valider par Nlox) :
`short_standard` (défaut), `short_rapide`, `short_pose` ; `targets`
peut surcharger chaque borne individuellement.

Fonction pure : idempotente, sans mutation de l'entrée, déterministe.

## Limites assumées

- Chevauchements refusés même entre canaux différents (texte sur visuel
  simultané non représentable dans cette v1) : limite du prototype,
  à trancher avant tout usage produit.
- Les scores sont déclarés par l'hôte ; leur sincérité et leur mesure
  réelle ne sont pas vérifiées.
- Aucune validation sur vidéo réelle, aucun appareil, aucune métrique
  YouTube : rien ici ne prouve un effet sur la rétention.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.hook_analysis_sim.tests.test_hook_analysis_sim -v
python3 -m py_compile yourcut/catalogue/hook_analysis_sim/contract.py \
  yourcut/catalogue/hook_analysis_sim/__init__.py \
  yourcut/catalogue/hook_analysis_sim/__main__.py \
  yourcut/catalogue/hook_analysis_sim/tests/test_hook_analysis_sim.py
python3 -m yourcut.catalogue.hook_analysis_sim
```
