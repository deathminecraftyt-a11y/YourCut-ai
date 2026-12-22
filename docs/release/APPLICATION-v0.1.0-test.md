# Application des notes finales v0.1.0-test

Préparé le 2026-12-22. Fichier prêt à appliquer :
`docs/release/notes-v0.1.0-test-finales.md`
(SHA256 du fichier :
`b5153aaea86361adade4e9359f7ae3cfef67af70b0916ce749e6a6b78bc4b27e`,
copie exacte des notes corrigées `docs/release-notes-v0.1.0-test.md`,
qui ajoutent la provenance vérifiée du MSI — run 50809869740,
commit `1709a719e73be2a49dd67ceb7f538b074afbe290` — que le
générateur seul ne peut pas exprimer sans attribuer à tort ce
run/commit aux assets Linux et macOS).

## Vérifications avant application (2026-12-22)

- `bash scripts/test-release-notes.sh` : 22 contrôles OK.
- `python3 scripts/release-notes.py --check docs/release/notes-v0.1.0-test-finales.md` : OK.
- `python3 packaging/validate.py` : OK.
- Empreintes croisées trois fois : digests GitHub des assets
  (`gh release view v0.1.0-test`), contenu du `SHA256SUMS` publié
  téléchargé (407 octets, SHA256
  `478ac0d18bb2765a4bf4a37905a131a0de182e6f476f8e0c07e652cdcdf9e445`,
  égal à son digest GitHub), et lignes SHA256 des notes finales :
  ensemble identique (Linux tar.gz, macOS DMG, Windows MSI non
  signé, Shorts mp4).

## Commande exacte (body seul, ni tag ni assets touchés)

```sh
cd ~/workspace/YourCut-ai
python3 scripts/release-notes.py --check docs/release/notes-v0.1.0-test-finales.md
gh release edit v0.1.0-test --repo deathminecraftyt-a11y/YourCut-ai --notes-file docs/release/notes-v0.1.0-test-finales.md
gh release view v0.1.0-test --repo deathminecraftyt-a11y/YourCut-ai --json tagName,name,isPrerelease,assets,body
```

Après application, relire le body public, le repasser à
`scripts/release-notes.py --check`, et confirmer qu'aucun
placeholder ne subsiste et que les digests des 5 assets sont
inchangés.

## Appliqué le 2026-12-22 (notes prêtes, body seul, sans risque)

Commande ci-dessus exécutée, exit 0. Preuve par
`gh release view v0.1.0-test` après application : titre et
pré-release inchangés, body public identique au fichier final
(à la ligne vide finale près ajoutée par la relecture),
`--check` OK sur le body relu, 0 placeholder, 4 lignes SHA256
réelles, digests des 5 assets inchangés.
URL : https://github.com/deathminecraftyt-a11y/YourCut-ai/releases/tag/v0.1.0-test
