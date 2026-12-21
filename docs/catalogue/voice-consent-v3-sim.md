# Contrat consentement voix v3 — prototype simulé

Prototype pur, zone exclusive : `yourcut/catalogue/voice_consent_v3_sim/`
(`sim.py`, `test_sim.py`, `__init__.py`). Aucun câblage produit, aucun
clonage réel, aucun audio, aucun secret, aucun MCP, aucun commit/push.
Contexte lu en lecture seule : `docs/catalogue/synthese-p0-p1.md`
(chantier P0 consentement voix — moteur v2 sans identité compte =
rejeu inter-comptes ; v3 lié au compte Quantum exigé avant tout
branchement Pocket TTS ; Kokoro sans clonage n'est pas concerné).

## Contrat simulé

- **Liaison** : un consentement `yourcut.voice-consent/3` lie
  `consent_id` + compte `qacct_…` + `voice_…` + usages + fenêtre
  `[granted_at, expires_at)` bornée à 366 jours. Usages fermés :
  `preview_internal`, `publication_noncommercial`,
  `publication_commercial` — le commercial n'est jamais implicite et
  son octroi exige une preuve d'assurance `step_up`.
- **Preuve d'identité injectée** : `IdentityProof` opaque (compte,
  référence, fenêtre de validité, assurance) + vérificateur injecté.
  Le module ne fabrique ni ne stocke aucun secret ; vérificateur absent,
  en exception, ou répondant autre chose que `True` strict = refus.
- **Texte versionné hashé** : registre de textes par version (gabarit
  `3.0` de simulation), empreinte SHA-256 à domaine séparé
  (`yourcut.voice-consent/3-text\0<version>\0<texte>`), revérifiée à
  l'octroi **et à chaque autorisation** — un texte altéré ou retiré du
  registre après l'octroi bloque la génération. Une version `2.0` est
  refusée (`consent_text_version_unknown`) : pas de double schéma.
- **Révocation immédiate** : sous verrou, l'autorisation suivante
  refuse (`consent_revoked`), y compris entre deux chunks d'une
  génération en cours si l'hôte re-vérifie par chunk (contrat exigé de
  l'intégration). Révocation par un autre compte refusée ; double
  révocation refusée mais le blocage persiste.
- **Fail-closed** : compte de session ≠ compte du consentement
  (`account_mismatch`, le rejeu inter-comptes de la v2), preuve d'un
  autre compte, voix différente, expiré (borne incluse : `now ==
  expires_at` refuse), pas encore valide, usage non couvert
  (`usage_not_covered_commercial` distingué), usage inconnu ou variante
  de casse, timestamps naïfs, ids malformés ou non-chaînes, doublon
  d'id, validité > 366 j : tout refuse avec un code stable.
- **Journal sans audio** : événements `granted`, `grant_denied`,
  `revoked`, `revoke_denied`, `generation_allowed`,
  `generation_denied`, scalaires uniquement (ids au format attendu ou
  `<malformed>`, usage, code, version + empreinte du texte). L'API
  d'autorisation ne reçoit ni audio ni texte à synthétiser ; la
  référence de preuve et le texte du consentement n'y entrent jamais
  (prouvé par test sur le JSON du journal).

## Preuves

```bash
cd ~/workspace/YourCut-ai
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.voice_consent_v3_sim.test_sim
# Ran 36 tests in 0.045s — OK
```

36 tests, dont les négatifs : rejeu inter-comptes (session et preuve),
commercial non couvert, expiration à la borne, révocation immédiate et
en pleine génération, 16 autorisations concurrentes après révocation
toutes refusées, vérificateur absent/en exception/truthy non-`True`,
texte v2, empreinte falsifiée, texte altéré après octroi, journal sans
audio/texte/preuve ni id malformé recopié.

Passe critique appliquée après la première version verte : entrées
non-chaînes qui crashaient au lieu de refuser proprement, journal qui
recopiait un id arbitraire (secret collé par erreur), octroi commercial
sans step-up — corrigés et couverts par `TestCriticHardening`.

## Non vérifié / hors périmètre (explicite)

- **Juridique** : valeur du texte `3.0` (gabarit), RGPD, preuve du
  consentement, âge/identité réelle du donneur — à valider séparément.
- **Serveur Quantum** : émission réelle de la preuve d'identité,
  provisionnement du registre après authentification, fraîcheur des
  révocations entre appareils, persistance durable (ici mémoire seule :
  un redémarrage perd consentements **et révocations** — l'intégration
  exige un store durable, sinon fail-open après restart).
- **Moteur réel** : `engines/voice/` non touché ; consommation v3 par
  Pocket TTS, re-vérification par chunk, empreinte audio de référence,
  alignement de la gate captions (encore v2 selon la synthèse) et
  retrait de `signed_name` restent à faire. Aucune synthèse exécutée.
- Horloge injectée supposée fiable ; révocation impossible avec une
  preuve expirée (ré-authentification requise, choix assumé anti-DoS).
- MCP `yourcut.*` : dernière étape, non concernée ici.
