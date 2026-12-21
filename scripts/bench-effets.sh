#!/usr/bin/env bash
# Benchmark local fidélité/perf des effets EffectCraft (zone docs/parite/effets.md).
# Mesure le chemin CPU f32 sur frame synthétique déterministe : temps/frame
# 640x360 + 1920x1080, déterminisme (fidelity::compare_frames), activité
# (MAE vs entrée), échantillons non finis. Ne mesure ni le GPU ni la
# fidélité vs After Effects (aucun corpus AE dans le dépôt).
# Usage : scripts/bench-effets.sh [--json] [--dump-params] [id-effet ...]
set -euo pipefail
export PATH="$HOME/.cargo/bin:$PATH"
cd "$(dirname "$0")/../craft/effectcraft"
exec cargo run --release -q -p effectcraft-effects --example bench_effets -- "$@"
