# P0 — Consentement vocal non authentifié (audit Notion)

Zone exclusive : ce document + `yourcut/catalogue/p0_voix/` (logique
pure, stdlib, tests). `yourcut/engines/voice/` n'a pas été touché.
Aucun commit.

## Constat d'audit

Au moment de l'audit, `engines/voice/consent.py` (modifié, non
committé, autre agent) contient déjà un schéma
`yourcut.voice-consent/2` signé Ed25519/HMAC avec trust store,
révocations hôte et refus du legacy v1 non authentifié. Le P0
« consentement non authentifié » est donc **partiellement** traité
là-bas. Trois trous subsistent, comblés ici en logique pure :

1. **Aucune identité compte Quantum.** v2 lie `subject_id` et
   `signed_name` déclaratifs ; rien ne lie le consentement au compte
   Quantum qui lancera le clonage, donc un document signé peut être
   rejoué par un autre compte, et `quantum_connection` n'a pas
   d'`account_id` non plus. `signed_name` met en plus une donnée
   personnelle dans un document qui circule.
2. **Empreinte audio non définie.** v2 déclare un SHA-256 hex de
   l'enregistrement de référence sans définir le calcul : deux hôtes
   peuvent calculer différemment, et un hash brut est réutilisable
   hors contexte.
3. **Révocation non authentifiée.** v2 s'en remet à des listes hôte
   (`revoked_consent_ids`) sans preuve que la révocation vient du
   titulaire.

## Conception livrée (`yourcut/catalogue/p0_voix/consentement.py`)

Schéma `yourcut.voice-consent/3`, fail-closed partout, refus typés
(`ConsentementError.code` stable pour UI/MCP), aucun secret accepté
dans le payload, champs stricts, clés JSON dupliquées rejetées.

### Signature numérique
- Ed25519 (RFC 8032, stdlib pure, vecteur RFC testé) préféré :
  graine privée côté signataire uniquement, l'hôte ne détient que la
  clé publique. HMAC-SHA256 en repli (clé coffre ≥ 32 octets) avec sa
  limite assumée : il prouve le passage par le service tenant le
  coffre, pas la signature personnelle.
- Octets signés = domaine séparé `yourcut.voice-consent/3\n` + JSON
  canonique du corps **et** des métadonnées (algorithme, `key_id`,
  `signed_at`) : rien n'est modifiable après signature.
- Algorithme et compte épinglés par le registre hôte, jamais choisis
  par le document (anti-downgrade). Signature base64url canonique,
  scalaire `s < L`, points de petit ordre rejetés.
- Anciens schémas v1/v2 et documents non signés : refusés
  (`consent_unauthenticated`), migration = ré-attestation + re-signature
  v3, jamais de conversion automatique.

### Identité compte Quantum
- `quantum_account_id` (format strict `qacct_…`) dans les octets
  signés ; `subject_id` pseudonyme, pas de nom personnel.
- `RegistreConfiance` immuable côté hôte : chaque `CleCompte` lie
  une clé de vérification à **un** compte, avec fenêtre de validité
  optionnelle. Registre vide/absent = tout refusé.
- `autoriser` exige compte demandeur = compte signataire
  (`consent_account_mismatch`) : anti-rejeu inter-comptes, prouvé par
  test dans les deux sens (clé d'un autre compte, rejeu par un autre
  compte, falsification du champ compte).
- Limite honnête : la logique pure vérifie la liaison
  document ↔ clé ↔ compte **telle que l'hôte l'a enregistrée** ;
  l'enregistrement initial d'une clé doit suivre une authentification
  Quantum réelle (MCP/OAuth, dernière étape décidée par Nlox). Ce
  module ne prouve pas à lui seul la possession du compte.

### Portée / expiration / révocation
- Portée signée : `purposes` (narration/dialogue/podcast/
  accessibility), `languages`, `commercial_use`, `project_ids`
  (vide = tous les projets du compte, non vide = liste fermée),
  `max_duration_seconds` optionnel, profil vocal. Tout dépassement
  au moment du job = `consent_scope`.
- Expiration : `granted_at`/`expires_at`, validité maximale
  **366 jours** (renouveler = re-signer, `remplace_consent_id` lie
  l'ancien), `signed_at` dans la fenêtre, dérive d'horloge 5 min,
  contrôles refaits au moment du job (`autoriser`), pas seulement à
  l'analyse.
- Révocation authentifiée `yourcut.voice-consent-revocation/1` :
  signée par une clé du compte propriétaire, vérifiée avant
  application, idempotente. `compte_proprietaire` obligatoire à
  l'application (un autre compte ne peut pas révoquer le
  consentement d'autrui dans un registre partagé — trou trouvé et
  fermé pendant les tests). Une clé révoquée/expirée peut encore
  révoquer (direction sûre), jamais autoriser. Révocations de clé et
  de compte également bloquantes à l'analyse et au job.

### Empreinte audio
`empreinte_audio(chunks)` = `sha256:<hex>` de
`domaine ‖ longueur_totale_be64 ‖ sha256(octets_bruts)` : streaming,
indépendante du découpage en chunks, séparée de tout autre SHA-256,
vide/type invalide/> 512 Mio refusés. L'hôte recalcule sur le fichier
réel et passe l'empreinte à `autoriser` (comparaison à temps
constant). Elle lie les octets exacts : un ré-encodage exige un
consentement amendé signé ; une empreinte perceptuelle ne prouve
rien et est hors périmètre.

## Preuves

```
python3 -m unittest yourcut.catalogue.p0_voix.test_consentement
Ran 27 tests in ~3s — OK
```

Couverture : vecteur RFC 8032 ; chemins heureux Ed25519 + HMAC ;
non signé, v1/v2, registre vide/absent refusés ; clé d'un autre
compte, rejeu inter-comptes, downgrade d'algorithme refusés ;
falsification de chaque champ critique (compte, sujet, profil,
empreinte, finalités, langues, commercial, projets, durée,
expiration, id) ; signature falsifiée ; `signed_at` hors fenêtre ;
clé expirée ; champ inconnu/secret/doublon JSON ; compte mal formé ;
portée (finalité/langue/commercial/projet/durée/profil/empreinte) ;
expiration, pas-encore-valide, validité max 366 j ; révocation
signée bloquant analyse + job, forgée/autre compte refusée, clé
révoquée, compte révoqué ; empreinte (découpage, domaine, octet
modifié, vide, taille).

## Intégration restant à faire (hors zone, par le propriétaire de
`engines/voice`)

1. Faire consommer v3 par le moteur Pocket TTS : `analyser_document`
   à la réception, `autoriser` avant synthèse avec l'empreinte
   recalculée du fichier de référence et le compte Quantum de la
   session ; journaliser `provenance()` (sans donnée personnelle).
2. Extraire le crypto Ed25519 partagé (ici dupliqué volontairement :
   zone exclusive autonome) vers un module commun, supprimer le
   doublon.
3. Provisionner le registre : enregistrement des clés après
   authentification Quantum, persistance + diffusion des révocations
   (l'hôte reste responsable de leur propagation ; un registre
   périmé autorise encore — prévoir une fraîcheur maximale côté hôte).
4. Parcours de collecte du consentement (UI) : génération de clé côté
   titulaire, déclaration v1, signature, renouvellement avant
   expiration ; retirer `signed_name` des documents qui circulent.
5. Décider du sort de v2 : le remplacer par v3 (recommandé) plutôt
   que maintenir deux schémas signés.

Non vérifié / hors périmètre : aucune intégration moteur, aucune
authentification Quantum réelle, aucune valeur juridique du
consentement (texte de déclaration et conformité RGPD/droit à la
voix à valider séparément), signature Ed25519 pure-Python non durcie
side-channel (côté signataire uniquement).
