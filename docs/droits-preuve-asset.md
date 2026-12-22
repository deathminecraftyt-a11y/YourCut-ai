# Preuve de licence par asset (ressources corrigées §2)

Aucune plateforme ne garantit zéro réclamation Content ID. La
protection réelle : une preuve conservée par asset dans le projet,
exportable pour contester.

## À l'import

```bash
yourcut import deposit titre.mp3 --project-id yc_... --kind audio \
  --source Uppbeat \
  --source-url https://uppbeat.io/track/... \
  --author "Nom de l'auteur" \
  --licence "Uppbeat Free License" \
  --credit "Music from Uppbeat: https://uppbeat.io/t/..." \
  --attribution-required --retrieved-at 2026-12-22
```

Preuve validée avant dépôt (`yourcut/core/rights.py`) : source, URL
https publique sans identifiants, auteur, licence exacte, crédit
(obligatoire si `--attribution-required`), date d'obtention. Elle est
persistée au registre confiné, puis dans `assets[].rights` du bundle
avec le SHA-256 du fichier et la date d'import. Réimporter le même
contenu avec une preuve corrigée met à jour registre et bundle.

## Sorties

```bash
yourcut import credits --project-id yc_...   # bloc crédits description
yourcut import proof   --project-id yc_...   # dossier Content ID (markdown)
yourcut --json import proof --project-id yc_... [--asset-id asset_...]
```

Le bloc crédits ne contient que les crédits exacts dus (dédupliqués) ;
aucune attribution due = bloc vide, jamais inventé. L'export de preuve
liste par asset source, URL, auteur, licence, crédit, dates et hash ;
un asset sans preuve complète est marqué `proof_complete: false` avec
les champs manquants, et les licences NC/ND/SA/Restricted sont
signalées (`risk_flags`) sans être présentées comme sûres.
