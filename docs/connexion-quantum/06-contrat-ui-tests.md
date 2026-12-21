# 06 — Contrat UI, accessibilité, style et critères d'acceptation

## 1. Contrat de données (local d'abord)

L'UI consomme une vue d'état unique, produite localement aujourd'hui
par le contrat existant, demain par la couche MCP finale, sans
changement d'écran :

```text
VueConnexionQuantum
  mode: "preparation_locale" | "branche_mcp"   // pilote le bandeau 05 §1
  compte: { etat: connecte|non_connecte|inconnu,
            nom_affiche?, derniere_verification? }
  cet_appareil: null | {
            nom, plateforme, empreinte_publique,
            lie_le, expire_le?, derniere_activite?,
            session: en_cours|pause|arretee,
            statut: lie|revoque|expire }
  services: [ { service: chat|wiki|search|yourcut|hub|releases|ecosystem,
                etat: write|read|not_connected|revoked|expired|inconnu,
                label_read_fr, label_write_fr } ]   // service_states()
  scopes_yourcut: { niveau: aucun|read|write|full, client_ia? }
  fraicheur: { verifie_le, source: local|mcp }
```

Correspondances obligatoires avec l'existant :

- `services[].etat` vient de `service_states()` du contrat local
  (`not_connected`/`read`/`write`/`revoked`/`expired`) ; `inconnu`
  est un état **d'affichage** ajouté par l'UI quand la vérification
  échoue — il ne doit jamais être persisté comme un état réel ni
  converti en `not_connected`.
- Libellés FR = `CONSENT_LABELS_FR` de `yourcut/mcp/scopes.py`,
  mot pour mot ; scopes techniques affichés tels quels
  (`quantum:yourcut:read|write`, `quantum:full`).
- Aucun champ secret dans la vue : pas de jeton, mot de passe,
  clé, cookie — même masqué, même « pour debug ». Le contrat local
  rejette déjà ces champs ; l'UI ne doit pas les réintroduire.
- Dates affichées en heure locale de l'utilisateur, avec date
  absolue dès que l'échéance dépasse 24 h ; le relatif (« il y a
  2 min ») ne remplace jamais une date d'expiration.
- Écritures UI autorisées en local : renommer l'appareil, pause/
  reprise/arrêt de session, réduction de scopes, révocation,
  annulation d'appairage. Tout le reste (accorder, élargir,
  authentifier) est un renvoi page d'auth unique.

## 2. Écarts sources à trancher au branchement MCP final

L'UI est spécifiée pour absorber ces écarts sans refonte ; ils
doivent être tranchés explicitement dans le lot final, pas par
défaut silencieux :

1. **Prévisualisation du compte avant réclamation** (02 §3) :
   absente de la préparation actuelle pour un code tapé ; à ajouter
   (appel non consommant) ou repli révocation immédiate assumé.
2. **Durée de liaison** : 90 jours (préparation MCP) vs jusqu'à
   366 jours (contrat local). L'UI affiche la date renvoyée.
3. **Scopes à l'appairage** : `pairing_start` ne porte pas les
   scopes demandés ; la confirmation 02 §3 les affiche seulement
   si la couche les fournit, sinon elle renvoie à l'écran
   Autorisations après liaison, sans les inventer.
4. **Plafond d'appareils** : révocation automatique des plus
   anciens côté MCP ; l'UI doit l'annoncer avant confirmation
   quand l'information est disponible (02 §6).
5. **Liste multi-appareils / multi-clients** : locale seulement
   en préparation ; complète seulement une fois branchée (04 §1).

## 3. Accessibilité et ergonomie

- Cibles tactiles ≥ 44×44 px ; action principale jamais à côté
  d'une action destructrice (révocation séparée visuellement et
  spatialement, jamais en bouton principal).
- Badges d'état : icône + texte + couleur ; aucun sens porté par
  la couleur seule ; contraste AA minimum sur fond translucide
  clair et sombre (tokens `quantum.royal`, vérifier sur les deux
  thèmes et sur fond personnalisé).
- Focus visible au clavier, ordre de tabulation = ordre de
  lecture, écrans de confirmation avec focus initial sur le titre
  (pas sur le bouton destructeur), `Échap`/retour = annuler sans
  effet.
- Lecteur d'écran : chaque badge lu en toutes lettres (« YourCut
  AI, lecture et écriture, cet appareil lié »), compte à rebours
  d'appairage annoncé aux seuils (5 min, 1 min, expiré), pas en
  continu ; erreurs associées au champ code (`aria-describedby`).
- Mouvement réduit respecté (`prefers-reduced-motion`) : aucune
  animation indispensable à la compréhension d'un état.
- Saisie du code : clavier adapté, coller autorisé, pas de
  blocage du gestionnaire de mots de passe sur un champ qui n'en
  est pas un (le code n'est pas un mot de passe : ne pas le
  marquer comme tel).

## 4. Style

Bleu royal translucide Quantum (`#1D4ED8` / `#3B82F6`, tokens
`yourcut/theme/quantum.royal.json`), clair et sombre, fond
modifiable sans perte de lisibilité des badges, aucune mascotte,
aucun néon, logo « Y Nova Cut » blanc sur fond noir inchangé.
Mêmes écrans et mêmes textes sur web/PWA et apps Craft ; seules
les entrées de navigation diffèrent (01 §1).

## 5. Ordre d'implémentation (local d'abord, MCP en dernier)

1. Écrans 01/03/04/05 contre le contrat local + données de
   démonstration clairement étiquetées « démonstration locale »
   (jamais présentées comme un compte réel).
2. Parcours appairage 02 en local simulé (contrat local :
   demande, confirmation empreinte, consentement, expiration,
   révocation) sans réseau.
3. Journal lecture seule branché sur le journal local existant.
4. QA captures 390/800/1280, clair/sombre, clavier, lecteur
   d'écran ; revue des textes FR mot pour mot (05).
5. **En toute dernière étape seulement** : branchement MCP final
   (réclamation réelle, liste d'appareils du compte, scopes par
   client), levée du bandeau préparation locale après preuve en
   ligne, retest complet des parcours.

## 6. Critères d'acceptation (tests UI à écrire avec l'implémentation)

État et honnêteté :

- [ ] Appareil non lié : variante 01 §2 affichée, `device_not_linked`
      visible, aucune IA présentée comme pouvant lire les projets.
- [ ] Mode préparation locale : bandeau 05 §1 présent, aucun faux
      code généré, aucun service distant annoncé « connecté ».
- [ ] Hors ligne : états « inconnu » datés, jamais convertis en
      connecté/non connecté ; révocation locale toujours possible.
- [ ] Écosystème : ordre Quantum AI, Wiki-AI, Quantum Search,
      YourCut ; services techniques repliés ; fraîcheur affichée.

Appairage :

- [ ] Code `XXXX-XXXX` : casse/tiret/coller tolérés, QR YourCut
      accepté, QR Quantum Search refusé avec le texte dédié.
- [ ] Confirmation du compte avant réclamation (QR ou
      prévisualisation) ; repli sans prévisualisation avec
      révocation immédiate en un tap.
- [ ] Code expiré / inconnu / déjà utilisé : messages 05, saisie
      vidée pour l'expiré, pas de différenciation inconnu/utilisé.
- [ ] Double tap « Lier » = une seule réclamation ; timeout =
      « Vérifier l'état », pas de nouveau code consommé à l'aveugle.
- [ ] Aucun jeton/secret affiché, copiable ou journalisé à aucun
      moment du parcours.

Scopes :

- [ ] Read/write expliqués avec les textes 03 §1 ; scope ≠
      approbation visible près de l'écriture.
- [ ] Réduction write→read→aucun immédiate ; élargissement
      impossible dans YourCut, renvoi page d'auth unique.
- [ ] `quantum:full` affiché comme accès complet, réduction
      full→par service possible.
- [ ] Plan préparé puis réduction : plan inapplicable, journal
      explicite.

Révocation et session :

- [ ] Pause/arrêt/reprise distincts de la révocation ; défaut
      fail-closed « arrêtée » après redémarrage.
- [ ] Révocation : confirmation dédiée, effets listés, motif
      optionnel, effet local immédiat même hors ligne, état
      « confirmation en attente » honnête, idempotence.
- [ ] Après révocation : retour variante non lié, nouvel
      appairage complet exigé, aucun bouton « réactiver ».
- [ ] Expiration J-7/J-1 avertie ; expiré ≠ révoqué dans les
      textes.

Transverse :

- [ ] Aucun champ mot de passe / clé API / Client ID / URL de
      serveur dans aucun écran ; un seul renvoi auth, toujours le
      même, suffixé ↗.
- [ ] 390/800/1280 px, clair/sombre, clavier seul, lecteur
      d'écran, mouvement réduit : parcours complets faisables.
- [ ] Textes FR conformes à 05 §4 mot pour mot.
