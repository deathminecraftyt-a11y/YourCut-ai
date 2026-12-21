# 04 — Appareils liés, pause de session et révocation

Trois actions à ne pas confondre, présentées dans cet ordre de
gravité croissante sur le même écran :

```text
Pause / Arrêt de session   temporaire, réversible, cet appareil
Réduction de scopes (03)   durable, réversible via page d'auth
Révocation d'appareil      terminale : nouvel appairage complet
                           obligatoire pour reconnecter
```

## 1. Écran « Appareils et révocation »

```text
┌────────────────────────────────────────────┐
│ ←  Appareils liés à votre compte Quantum   │
│                                            │
│ CET APPAREIL                               │
│ ● Tablette de Nlox — Android               │
│   Lié le 21 déc. 2026 · expire le …        │
│   Empreinte : sha256:9f2c…a41b             │
│   Session IA : en cours                    │
│   [Pause] [Arrêter]  [Renommer]            │
│   [ Révoquer cet appareil ]                │
│                                            │
│ AUTRES APPAREILS                           │
│ ● PC bureau — Windows                      │
│   Lié le … · dernière activité il y a 3 j  │
│   Empreinte : sha256:77be…02d1             │
│   [ Révoquer ]                             │
│ ○ Ancien téléphone — Android               │
│   Révoqué le … (appareil perdu)            │
│                                            │
│ Un appareil que vous ne reconnaissez pas ? │
│ Révoquez-le immédiatement, puis changez     │
│ votre mot de passe Quantum sur la page     │
│ d'auth.                                    │
└────────────────────────────────────────────┘
```

- En mode préparation locale, seuls les appareils connus localement
  sont listés, avec la mention « Liste locale de préparation — la
  liste complète du compte apparaîtra quand le MCP Quantum final
  sera branché. » Ne jamais inventer d'autres appareils.
- Chaque appareil : nom, plateforme, dates (liaison, expiration,
  dernière activité), empreinte courte, état (lié / révoqué /
  expiré). L'appareil courant est toujours en premier et marqué
  « Cet appareil ».
- Renommer : local au compte, 1–64 caractères, sans effet sur
  l'accès ; le nouveau nom est ce que les IA voient dans
  `device_status`.

## 2. Pause et arrêt de session (cet appareil)

- **Pause** : l'IA ne peut plus lancer d'action sur cet appareil ;
  les lectures/modifications en cours se terminent ou échouent
  proprement, aucun nouveau plan n'est applicable. Bandeau
  permanent dans YourCut tant que la pause dure : « Pilotage IA
  en pause sur cet appareil. [Reprendre] ». L'IA reçoit l'état
  `paused`, pas un faux `device_not_linked`.
- **Arrêt** : session fermée ; relancer exige une action explicite
  (« Reprendre le pilotage IA » dans YourCut, ou demande explicite
  à l'IA). État par défaut après redémarrage, expiration ou doute :
  **arrêtée** (fail-closed) — jamais « en cours » par défaut.
- Pause/arrêt ne changent ni les scopes ni l'appairage ; l'UI le
  dit : « Vos autorisations et la liaison de l'appareil sont
  conservées. »

## 3. Révocation

### 3.1 Parcours

```text
[ Révoquer cet appareil ]
  → Écran de confirmation (pas une simple boîte de dialogue) :
    « Révoquer "Tablette de Nlox" ? »
    « Dès la confirmation :
      • aucune IA ne pourra plus lire ni modifier les projets
        de cet appareil (device_not_linked) ;
      • les plans préparés mais non appliqués sont annulés ;
      • un rendu en cours sur cet appareil continue localement,
        mais l'IA ne pourra plus suivre ni relancer de rendu ;
      • vos projets et fichiers ne sont pas supprimés ;
      • pour reconnecter, il faudra un nouvel appairage complet
        (nouveau code/QR). »
    Motif (optionnel, aide le journal) :
      ○ Je ne m'en sers plus   ○ Appareil perdu ou volé
      ○ Je retire mon consentement   ○ Remplacé par un autre
      ○ Sécurité / appareil inconnu
    [ Révoquer définitivement ]   [ Annuler ]
  → Succès : « Appareil révoqué. » + état écosystème mis à jour,
    YourCut = « Révoqué — appareil non lié ».
```

- Motifs alignés sur le contrat local (`user_revoked`,
  `device_lost`, `consent_withdrawn`, `replaced`, `security`) ;
  le motif par défaut est `user_revoked`, jamais bloquant.
- Révoquer **un autre appareil** depuis celui-ci : même parcours,
  en nommant l'appareil cible ; si c'est le dernier appareil lié,
  le dire (« Plus aucun appareil YourCut ne sera lié à votre
  compte »).
- Aucune révocation par simple deep link, notification ou action
  d'IA sans approbation explicite de l'utilisateur.

### 3.2 Effets et honnêteté réseau

- **Effet local immédiat**, même hors ligne : cet appareil cesse
  d'accepter tout pilotage dès la confirmation, jeton local
  effacé du coffre.
- **Confirmation serveur** : si le réseau est absent, l'état
  affiché est « Révoqué sur cet appareil — confirmation du compte
  Quantum en attente (hors ligne). » avec réessai automatique à la
  reconnexion et bouton « Réessayer maintenant ». Ne jamais
  afficher « révoqué partout » avant l'accusé serveur ; à
  l'inverse, ne jamais laisser croire que l'appareil reste
  pilotable localement.
- Côté serveur (préparation MCP) : tombstone atomique avant toute
  mutation, file de commandes purgée, session arrêtée ; un jeton
  révoqué ne redevient jamais valide, même rejoué.
- **Idempotence UI** : révoquer un appareil déjà révoqué affiche
  « Déjà révoqué le <date> », sans erreur ni double journal.
- Après révocation, les scopes accordés restent lisibles pour
  l'audit (journal, écran autorisations en lecture) mais sont
  traités comme nuls partout : aucun accès résiduel affiché.

### 3.3 Après révocation

- L'écran Connexion repasse en variante « appareil non lié »
  (01 §2), avec la mention « Dernier appareil révoqué le <date> »
  et le bouton « Lier cet appareil » (nouvel appairage complet,
  nouveau code ; l'ancien code et l'ancien jeton sont morts).
- L'identité d'appareil est conservée côté contrat : un autre
  appareil ne peut pas reprendre l'identifiant d'un appareil
  révoqué avec une empreinte différente ; si l'UI rencontre ce
  refus (`device_identity_mismatch`), elle l'explique en FR
  (05) au lieu d'afficher le code brut seul.

## 4. Expiration (à distinguer de la révocation)

- Liaison expirée (90 jours préparation MCP) : état « Expiré »,
  IA en `device_not_linked`, bouton « Relier cet appareil ».
  Texte : « La liaison a expiré automatiquement, ce n'est pas une
  sanction : reliez l'appareil pour continuer. »
- Avertissements J-7 / J-1 (01 §2.2) ; pas de renouvellement
  silencieux en arrière-plan : relier = appairage explicite.
