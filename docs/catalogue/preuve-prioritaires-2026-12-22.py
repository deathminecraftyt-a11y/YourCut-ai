#!/usr/bin/env python3
"""Agent 9/20 (2026-12-22) : promeut en disponible_prouvee_ia uniquement les
lignes exercees de bout en bout via MCP (plan approuve + relecture) par des
tests relances le 2026-12-22. Idempotent. Ne touche aucune autre ligne."""
import pathlib, re, sys

M = pathlib.Path(__file__).with_name("MATRICE-1320.md")
# id -> (outil reel, preuve)
P = {
 38: ("yourcut.history_list", "Exec 2026-12-22: yourcut.core.tests.test_read_tools OK (history_list relu); suite core 359 tests OK"),
 43: ("yourcut.asset_import", "Exec 2026-12-22: yourcut.mcp.tests.test_asset_import OK (depot PNG, import approuve, kind=image relu); video/audio NON prouves"),
 127: ("yourcut.timeline_get", "Exec 2026-12-22: test_read_tools OK (timeline_get relu)"),
 136: ("yourcut.clip_split via yourcut.timeline_apply_operations", "Exec 2026-12-22: test_agent_loop.test_clip_effect_audio_color_tools_via_plan OK (clip.split at_ms=2000, durees relues)"),
 137: ("yourcut.clip_split via yourcut.timeline_apply_operations", "Exec 2026-12-22: idem ligne 136 (meme operation clip.split prouvee)"),
 192: ("yourcut.clip_speed_set", "Exec 2026-12-22: yourcut.mcp.tests.test_clip_speed_set OK (boucle plan approuve/apply/rejeu/undo, ratio exact)"),
 200: ("yourcut.transition_set", "Exec 2026-12-22: test_transition_keyframe_text + test_transitions_titres_keyframes OK (boucle 3 outils, upsert/remove/undo); rendu visuel NON prouve"),
 289: ("yourcut.keyframe_set", "Exec 2026-12-22: test_transition_keyframe_text OK (keyframe sur effet, boucle MCP); rendu visuel NON prouve"),
 344: ("yourcut.keyframe_set", "Exec 2026-12-22: idem ligne 289 (upsert/remove/bornes prouves)"),
 386: ("yourcut.text_update", "Exec 2026-12-22: test_transition_keyframe_text OK (titre cree via MCP, relu dans bundle); rendu visuel NON prouve"),
 418: ("yourcut.text_update (template_id)", "Exec 2026-12-22: test_transition_keyframe_text OK (template_id=title-royal-center relu)"),
 494: ("yourcut.timeline_apply_operations (audio.set_gain)", "Exec 2026-12-22: test_agent_loop OK (gain_db=-3.5 relu); audio_mix_update direct NON exerce"),
 585: ("yourcut.captions_update", "Exec 2026-12-22: test_agent_loop OK (caption start/end modifies, relus)"),
 657: ("yourcut.qa_report", "Exec 2026-12-22: test_read_tools OK (qa_report checks relus, qa_unavailable honnete)"),
 667: ("yourcut.history_list", "Exec 2026-12-22: test_read_tools OK (historique des actions relu)"),
 820: ("yourcut.project_create (1080x1920)", "Exec 2026-12-22: test_agent_loop.test_snapshot_and_project_create_via_approval OK (1080x1920 cree apres approbation)"),
 1007: ("yourcut.project_create/list/get", "Exec 2026-12-22: test_agent_loop + test_read_tools OK"),
 1008: ("yourcut.asset_import + yourcut.asset_probe", "Exec 2026-12-22: test_asset_import + test_read_tools OK (probe online/hash relu)"),
 1010: ("yourcut.render_create + yourcut.job_status", "Exec 2026-12-22: test_jobs_render_export OK 7/7 (rendu ffmpeg reel 180x320 preset yourcut-shorts, restart); 1080p/4K NON prouves"),
}
NEXT = "Preuve IA locale acquise 2026-12-22; reste rendu visuel/appareil reel et deploiement MCP final"

lines = M.read_text().splitlines()
out, done = [], set()
for line in lines:
    m = re.match(r"\| (\d+) \| (.*?) \| (\w+) \| (.*?) \| (.*?) \| (.*?) \| (.*?) \|", line)
    if m and int(m.group(1)) in P:
        i = int(m.group(1)); tool, proof = P[i]
        line = f"| {i} | {m.group(2)} | disponible_prouvee_ia | {tool} | {proof} | {NEXT} | agent 9 (2026-12-22) |"
        done.add(i)
    out.append(line)
assert done == set(P), f"lignes manquantes: {set(P)-done}"
text = "\n".join(out) + "\n"
# Totaux recalcules depuis les lignes, jamais a la main
import collections
c = collections.Counter(re.findall(r"\| \d+ \| .*? \| (\w+) \|", text, re.M))
assert sum(c.values()) == 1320, c
for k, v in c.items():
    text = re.sub(rf"^- {k} : \d+$", f"- {k} : {v}", text, flags=re.M)
M.write_text(text)
print(dict(c), "total", sum(c.values()))
