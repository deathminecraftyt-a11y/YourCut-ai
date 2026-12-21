# Prototype `jwks_fetch_gate` — garde fetch JWKS (logique pure injectée)

Date : 2026-12-21. Zone exclusive de cette mission :
`yourcut/catalogue/jwks_fetch_gate/` + ce fichier. **Aucun câblage
produit, aucun réseau réel, aucun commit/push.** Le vérificateur v2
(`approval_verifier_v2/`) est inchangé ; la garde ne l'importe pas
(l'égalité de la constante issuer est prouvée en test seulement).

Sources : `plan-corrections-qa-a1.md` §1 (« Surface réseau nouvelle …
timeout total et taille réponse JWKS en valeurs, redirections refusées
ou URL finale contrôlée (HTTPS→HTTP interdit), nombre max de clés et
profondeur JSON bornés … tester source lente et source énorme »),
`approval-verifier-v2.md` (non-vérifié : « fetch production (HTTPS,
timeout 3 s, réponse ≤ 64 Kio, redirections) non écrit ni audité ici ;
la source est injectée » ; cooldown D6 60 s, aucun stale-if-error D3,
`JWKS_MAX_ENTRIES=256`), skill `vibe-coding-security-audit` (HTTPS
imposé pt 17, aucun secret dans les erreurs pt 4, entrées bornées
pt 13/15, rate limiting pt 20).

## Contrat

```python
gate = JwksFetchGate(transport)   # transport injecté, seul lieu réseau futur
jwks: dict = gate.fetch()         # ou gate() — forme source zéro-arg
```

`transport(FetchRequest) -> FetchResponse` reçoit l'URL épinglée,
`method="GET"`, des en-têtes figés (`Accept` JSON/JWK-set,
`Accept-Encoding: identity` ; ni `Authorization`, ni cookie),
`timeout_seconds` (budget total), `max_bytes` et
`follow_redirects=False`. Il rend statut, en-têtes, corps (`bytes` ou
itérable de chunks) et `final_url` s'il la connaît. La garde valide
tout, ou lève `JwksFetchError` codée alignée v2 :
`approval_jwks_unavailable` (transport/statut/redirection/timeout/
cooldown/horloge) ou `approval_jwks_invalid` (taille/type de
contenu/JSON/forme), message générique sans URL de redirection, corps
ni exception transport ; `reason` interne stable pour les tests/logs.

## Bornes décidées (constantes, pas des exemples)

| Garde | Valeur | Comportement |
|---|---|---|
| Issuer | `https://quantum-mcp-nlox.vercel.app` épinglé, chemin `/.well-known/jwks.json` | Autre issuer (http, autre hôte, userinfo, query, chemin) refusé à la construction, même passé en paramètre ; chemin traversal/URL absolue/query refusés. Changer d'issuer = changer le code |
| Timeout total | **3 s**, horloge monotone injectée | Vérifié avant transport, à son retour, entre chunks ; résultat tardif jeté même valide (source lente testée) |
| Taille réponse | **≤ 64 Kio** en streaming | `Content-Length` annoncé > borne refusé avant lecture ; cumul chunks > borne = abandon sans consommer la suite (source énorme testée) ; longueur annoncée ≠ réelle refusée ; flood de chunks vides borné (4096) |
| Redirections | **refusées** (choix strict) | Tout 3xx refusé, même same-origin HTTPS ; `final_url` ≠ URL épinglée refusée (downgrade/cross-origin/chemin) ; seul 200 sert |
| Contenu | `application/json` ou `application/jwk-set+json`, charset utf-8/us-ascii, encodage identité | Type absent/autre, gzip, en-têtes dupliqués conflictuels ou à caractères de contrôle refusés |
| JSON | profondeur ≤ 16 (scan itératif avant `json.loads`), nœuds ≤ 8192, `keys` 1–256 | UTF-8 strict sans BOM, clés dupliquées et `NaN`/`Infinity` refusés ; entrées non-mapping d'un JWKS mixte laissées au filtrage du vérificateur, pas pré-filtrées ici |
| Cooldown | **60 s**, tout essai compte | Succès ou échec pose la référence monotone dès le départ ; pendant le cooldown, dernier succès resservi en copie si le dernier essai a réussi, sinon refus codé — **aucun stale-if-error** |
| Single-flight | 1 essai transport concurrent | Les autres appels attendent puis relisent l'état (succès → copie, échec → refus) ; réentrée du transport refusée codée, pas de deadlock |
| Paramètres | anti-affaiblissement | Constructeur peut durcir (timeout < 3 s, cooldown > 60 s, taille < 64 Kio), jamais relâcher les constantes décidées |

Pas de TTL de cache propre dans la garde : passé le cooldown, chaque
`fetch()` retente le transport. Un double cache (garde 300 s +
vérificateur 300 s) masquerait le refresh forcé sur `kid` inconnu du
v2 et rendrait une rotation invisible ; la garde est un bouclier
anti-rafale, le cache/TTL reste au vérificateur.

## Preuves (2026-12-21, cette machine, Python 3.12.3)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.jwks_fetch_gate.tests.test_gate
# Ran 29 tests in 0.502s — OK
# + adjacent inchangé : … jwks_fetch_gate… approval_verifier_v2…
# Ran 70 tests in 18.599s — OK  (29 garde + 41 v2)
```

Sondes nommées : requête épinglée HTTPS sans secret ; issuer/chemin
hostiles refusés ; 301/302-downgrade/307-cross-origin/308 refusés sans
fuite d'URL ni de corps ; `final_url` altérée refusée ; statuts non-200
et types de statut ; taille annoncée refusée avant lecture, streaming
énorme abandonné sans consommer la suite, exactement 64 Kio acceptés /
+1 refusé, `Content-Length` incohérent ; types de chunks et flood vide ;
type de contenu/charset/encodage stricts, doublons d'en-têtes ;
transport lent et chunk lent jetés malgré un corps valide, exceptions
transport rabattues sans fuite ; JSON dupliqué/`NaN`/BOM/non-UTF-8/
257 clés/profondeur 20 000 refusée par scan (pas par `RecursionError`),
crochets en chaîne acceptés ; cooldown succès/échec/premier échec,
non-stale après échec, rafale de 50 appels = 1 essai ; concurrence
8 appels = 1 essai (succès et échec), réentrée refusée ; horloge
invalide/qui recule refusée ; égalité issuer avec le v2.

Gardes grep (à la livraison, voir rapport) : aucun import réseau
(`urllib.request`/`socket`/`requests`/`http.client`) dans la zone hors
tests — seul `urllib.parse.urlsplit` (parsing d'URL, aucune connexion) ;
`jwks_fetch_gate` référencé dans `yourcut/` hors sa zone = 0 (aucun
câblage).

## Non vérifié / hors périmètre

- **Aucun transport réel écrit ni audité** : l'adaptateur production
  (urllib ou autre) reste à écrire au câblage et doit prouver qu'il
  applique `timeout_seconds` aux sockets (la garde borne ce qu'elle
  *accepte*, elle ne peut pas interrompre un transport bloqué — les
  appels en single-flight attendraient avec lui), qu'il ne suit pas les
  redirections, ne décompresse pas, vérifie le certificat TLS de
  l'issuer épinglé et rapporte `final_url`. Un transport qui suit en
  silence sans rapporter `final_url` viole le contrat sans que la garde
  puisse le détecter.
- Chemin `/.well-known/jwks.json` conventionnel, **à confirmer contre
  l'émetteur réel du lot C** (inexistant) ; idem `Content-Type` strict :
  si l'émetteur réel sert autre chose, c'est la constante qui bouge en
  revue, pas un relâchement silencieux.
- DNS rebinding / SSRF par résolution, épinglage de certificat (pinning
  SPKI), proxies d'environnement : hors logique pure, à traiter dans
  l'adaptateur transport (l'URL est fixe, mais la résolution ne l'est
  pas).
- Intégration au vérificateur : forme zéro-arg compatible en surface,
  mais l'articulation cooldown garde (60 s) × cooldown/TTL v2 et le
  fetch sous verrous AgentLoop pendant un apply (plan §1) restent à
  prouver au câblage lot A, avec source lente/énorme en conditions
  réelles. Constante issuer source unique à établir là (ici : recopiée,
  égalité testée).
- Fuzzing du parseur JSON, timing, exclusion des tests des artefacts
  livrés : non mesurés ici.

## Verdict

Prototype **prêt à servir de base au fetch production du lot A/C** :
bornes chiffrées du plan fermées et prouvées par 29 tests sans réseau.
Ne pas en déduire : transport réel, TLS, ni autorisation de câbler.
