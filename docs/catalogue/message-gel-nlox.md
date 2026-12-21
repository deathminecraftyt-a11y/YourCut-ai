Nlox, YourCut — 3 décisions bloquantes avant de recoder, dans cet ordre :
P0-1 → P0-7 → P0-9. Détail : `docs/catalogue/decisions-nlox-v3.md`.
Les A sont les recommandations des documents, pas des décisions prises.

**P0-1 — Sauvegarde du travail local**
- A : commits découpés + push vérifié (captures PNG exclues, scan et
  inventaire des ignorés avant, restauration prouvée).
- B : archive privée hors VM seule, commits plus tard.
Sans décision, une perte/remplacement de VM peut perdre le catalogue
et les vagues (chiffres de l'arbre à re-mesurer au moment du gel).

**P0-7 — Registre canonique des outils IA + gel des noms + compteur**
- A : valider le registre et le gel des noms, compteur « cœur 72 exact »
  (collaboration et groupes I/K hors cœur, comptés à part).
- B : garder l'ancienne définition « ~72 » (collaboration dedans) ;
  les ajouts deviennent alors un dépassement à replanifier.

**P0-9 — Honnêteté du compteur IA** (après P0-7)
- A : 7 rétrogradations + 2 renommages ; compteur 23 → 16 provisoires,
  dont 6 à re-prouver, sinon rétrogradés aussi.
- B : règle stricte, un appel MCP direct prouvé par outil ; compteur 9–11.

**Gel conservatoire en attendant ta réponse**
- G-oui : lecture/prototype seulement ; aucun codage dans l'arbre,
  aucun nouvel outil enregistré, aucun commit/push, rien dans le MCP.
- G-non : pas de gel ; dis alors ce qui peut continuer malgré tout.

Réponses copiables (change les lettres si besoin) :

```
P0-1 A, P0-7 A, P0-9 A, G-oui
```

```
P0-1 B, P0-7 B, P0-9 B, G-oui
```

```
P0-1 _, P0-7 _, P0-9 _, G-oui   (remplace _ par A ou B)
```

Ou, si tu veux réfléchir : `G-oui, décisions plus tard`.
