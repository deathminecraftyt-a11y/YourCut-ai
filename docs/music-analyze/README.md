# Analyse musique pour IA — `yourcut.music_analyze`

Idée de Nlox (2026-12-21) : au lieu qu'une IA écoute/décrive une
musique entière (coûteux en tokens), YourCut analyse localement et
renvoie un JSON compact directement actionnable.

## Usage

```bash
python3 -m yourcut.cli --json music analyze musique.mp3
python3 -m yourcut.cli --json call yourcut.music_analyze \
  --args '{"file":"musique.mp3","fps":30}'
# ou asset du projet : {"project_id":"...","asset_id":"..."}
```

## Sortie compacte (`yourcut.music_analyze/1`)

`bpm` + `bpm_conf`, `beats`, `downbeats`, `accents`
`[t, force, type, t_brut, t_grille, ecart_ms, conf]` (P0-1
2026-12-22 : onset daté au début de montée d'enveloppe par bande,
latence grave/médium compensée, recalage grille double-croches si
confiante ; `t` = temps à utiliser, `t_brut`/`ecart_ms`/`conf`
exposent l'incertitude, `grid {fit, snapped, merged, fitted}`),
`drop {t, gain, conf, beat}`, `sections`
`[début, fin, label, énergie]`, `wave` (120 pics), `loud`
(LUFS/true peak/LRA), `energy`, et `rec` : `cuts_s` quantifiés à la
frame, `shakes` (type/amplitude/rotation/decay), `velocity`
(graph U + punch zoom au drop), `text` (centre translucide,
importance — pas transcription bas d'écran), `loop`.

## Preuve Imitadora (fichier fourni par Nlox)

`imitadora-analysis.json` : 23,104 s, **89,8 BPM** mesurés sur le
fichier exact (la recherche web annonçait 112 BPM pour une autre
version slowed — la mesure du fichier fait foi), beat 0,668 s,
drop principal 10,24 s, LUFS −18,17. Musique jamais modifiée.

## Limites honnêtes

Heuristiques DSP (flux spectral + grave, autocorrélation) : confiance
fournie, drop/sections à vérifier à l'oreille, downbeat estimation.
Hors cœur gelé 72 : budget I (≤4), lecture seule, scope
`quantum:yourcut:read`. Déploiement MCP Quantum unique en dernière
étape, comme tout YourCut.
