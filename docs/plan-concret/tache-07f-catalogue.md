# Tâche 7f/13 — Catalogue MATRICE-1320 : lot P0 « archivage médias »

Date : 2026-12-21. Aucun commit/push. Zones des tâches 1-6/8-10 non touchées
(ni MCP, ni UI, ni core) : nouveau paquet isolé + matrice + ce checkpoint.
Suite directe de `tache-07e-catalogue.md` (contrôle qualité).

## Lot choisi (cohérent, prouvable sur fichiers réels)
Fonctionnalités `a_creer` d'archivage/gestion avancée des médias (§27),
implémentées en vrai (stdlib uniquement, chemins relatifs validés, liens
symboliques jamais suivis, écritures atomiques, refus d'écrasement) :
- 1199 Recherche par empreinte numérique : index SHA-256 réel d'un arbre,
  recherche exacte/préfixe (≥ 8 hex), groupes de doublons.
- 1209 Compression des archives : zip DEFLATED (STORED pour mp4/jpg déjà
  compressés), manifeste SHA-256 embarqué, gain mesuré ; vérification anti
  zip-bomb (taille décompressée, ratio), traversée et liens refusés, CRC.
- 1212 Contrôle de l'espace de stockage : `disk_usage` réel + taille de
  l'arbre, verdict ok/warn/insufficient pour un besoin en octets.
- 1215 Suppression des ressources inutilisées : plan dry-run vs chemins
  utilisés, exécution sur confirmation explicite seulement, confinement
  re-vérifié, corbeille récupérable `.yourcut-trash/` (rien de supprimé).
- 1220 Sauvegarde différentielle : complète marquée + différentielle ne
  copiant que nouveaux/modifiés, suppressions consignées, chaîne restaurable.
- 1221 Restauration sélective : sous-ensemble restauré, SHA-256 revérifié
  avant/après, atomique, refus d'écrasement, reste de la destination intact.

Code : `yourcut/catalogue/tache07f_archive/archive_tools.py`
Tests : `yourcut/catalogue/tache07f_archive/test_archive_tools.py`

## Preuves (evidence-based-completion)
Commande : `python3 -m unittest yourcut.catalogue.tache07f_archive.test_archive_tools -v`
Résultat : **6 tests, OK** (0,23 s), sur arbres de fichiers réels (texte
compressible, mp4 aléatoires, doublon exact). Aucun mock. Vérifié :
empreinte = SHA-256 indépendant, recherche exacte/préfixe, doublons,
refus préfixe court/non-hex ; gain d'archive > 0, contenu relu du zip,
STORED vs DEFLATED par format, refus écrasement, zip traversée et zip-bomb
(ratio) rejetés ; espace libre/total réels, taille d'arbre exacte, verdict
insufficient au-delà du libre ; plan inutilisés exact, refus sans
confirmation, déplacement en corbeille récupérable, utilisés intacts ;
différentielle = 2 copiés/1 supprimé/2 inchangés non copiés, chaîne
complète+différentielle restaurée octet pour octet avec suppression
appliquée, base non-complète refusée ; restauration sélective d'1 fichier
sans toucher au reste, écrasement et sélection absente refusés, sauvegarde
corrompue détectée par empreinte avant toute écriture.

## Compteur strict (avant → après, recalculé depuis les 1320 lignes)
| statut | avant | après |
|---|---|---|
| a_creer | 288 | **282** (−6 : ids 1199, 1209, 1212, 1215, 1220, 1221) |
| codee_non_prouvee | 888 | **894** (+6) |
| disponible_prouvee_ia | 10 | 10 (inchangé, volontairement) |
| moteur_separe | 82 | 82 |
| materiel_cloud_licence | 52 | 52 |
| total | 1320 | 1320 |

Honnêteté : **aucune promotion en `disponible_prouvee_ia`** — aucun de ces
outils n'est branché au MCP (zone autre tâche) ni prouvé bout en bout par un
agent ; l'ensemble des chemins « utilisés » (1215) est fourni par l'appelant,
pas encore dérivé des clips/générations/autres projets du bundle. Statut
correct = `codee_non_prouvee`. En-tête totaux resynchronisé sur le recompte
par cellule statut.

## Non vérifié / prochaine étape
- Branchement MCP (lecture 1199/1212, écritures approuvées 1209/1215/1220/
  1221, asset_id opaques) + test IA e2e : condition pour `disponible_prouvee_ia`.
- Dérivation des ressources utilisées depuis le bundle, purge définitive de
  la corbeille, différentielles en chaîne longue, archives tar, volumes
  réseau/NAS, très gros arbres (> 100 000 fichiers bornés) : non prouvés.
- UI archivage : hors zone, non faite.
