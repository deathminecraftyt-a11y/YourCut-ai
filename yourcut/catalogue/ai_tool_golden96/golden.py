"""Golden nominatif (dry-run) des 96 ``ai_tool`` non canoniques.

Prototype de l'étape 1 de ``docs/catalogue/plan-ai-tool-96.md``, corrigé
par ``plan-corrections-qa-ai-tool-96.md`` (F3/F4/F6/F8) et
``plan-corrections-qa-qa-ai.md`` (G3/G4/G6/G7) :

- sélection des 96 = regex syntaxique du plan §1 appliquée aux valeurs
  **avant** migration, lues en lecture seule dans les rapports
  ``docs/catalogue/agents/agent-*.json`` (aucun JSON source modifié) ;
- pour chaque id, l'objet attendu complet : ``ai_tool_raw`` verbatim,
  ``ai_tool`` (premier appel), ``ai_tools`` (ordre du raw), catégorie et
  ``ai_tool_calls`` structurés proposés, avec tous les champs du schéma
  F3+G3 présents et leurs défauts (``params={}``, ``param_names=[]``,
  ``required_params=[]``, ``free_params=[]``, ``interpreted_params=[]``,
  ``residual=None``, ``outputs=[]``, ``note=None``, ``relation=None``) ;
- qualificateurs G3b : ``required_params=["expires_at"]`` (id 1077),
  ``free_params=["width", "height"]`` (id 824, 2e appel), ``[]`` ailleurs ;
- ``kind=plugin`` / ``kind=template`` imposés registre (ids 1319/1320)
  en ``note`` verbatim, jamais dans ``params`` (G3a, arbitrage P1-11) ;
- résidus F3 : 444 ``residual="hue/sat"``, 445 ``residual="luma"`` ;
  sortie F3 : 825 ``outputs=["vfr/cfr"]`` ;
- paramètres interprétés F3/F6 : exactement 13 lignes (441-445, 448,
  801, 802, 804, 806, 808, 809, 827) ;
- les 11 ``alias_incomplet`` (étape 2 bloquée) portent leur nature de
  blocage et la question humaine exacte (F4 corrigé par G4 : id 34 =
  énumération **et** verbes, id 28 discriminant = hypothèse marquée) ;
- empreintes du corpus (F8/G7) : SHA-256 de
  ``json.dumps([[id, ai_tool], ...] trié par id, separators=(",", ":"),
  ensure_ascii=False).encode("utf-8")``, ids entiers, sans saut de
  ligne final. Si une empreinte diffère, le golden est périmé : le
  générateur échoue au lieu de produire un golden faux.

La table ``SPEC`` ci-dessous est la transcription nominative des tables
§3 du plan (corrigées) : c'est la source unique (G6) dont dérivent le
golden JSON et, à la passe, les tables et le champ ``ai_tool_calls``.
Aucune valeur n'est inventée : ``params`` garde les chaînes verbatim
(``vbr1Pass``, ``crf|cqp``), sauf ``sections=[...]`` interprété (F3).
Étape 2 (registre, absorptions, arbitrages P0-7/P1-9/P1-11) : rien
n'est appliqué ici.

CLI (dry-run par défaut, n'écrit rien) ::

    python3 -m yourcut.catalogue.ai_tool_golden96
    python3 -m yourcut.catalogue.ai_tool_golden96 --write

``--write`` écrit uniquement ``golden96.json`` à côté de ce module
(zone exclusive du prototype), jamais un rapport source.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

CANONICAL_RE = re.compile(r"^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")

# Empreintes du corpus lu par le plan (plan-ai-tool-96.md §0, F8/G7).
# Régénéré le 2026-12-21 : le corpus commité a bougé depuis le plan
# (id 2 devenu canonique ``yourcut.project_get`` ; ids 73, 528, 771,
# 772, 773 annotés non canoniques) — sélection = 100 lignes, le nom
# historique du module (golden96) est conservé.
EXPECTED_HASH_96 = (
    "5c0ce3ea8c333500ee70e9af08375a0b52ebd6910e0019518120650a76931014"
)
EXPECTED_HASH_1320 = (
    "a4d2db6634d6dd7d440d724373dce307bf19d4a7f72805fea7251b9ceb43716f"
)

CALL_FIELDS = (
    "name", "params", "param_names", "required_params", "free_params",
    "interpreted_params", "residual", "outputs", "note", "relation",
)
CATEGORIES = ("composite", "slash", "parametre", "annotation", "numerique")
INTERPRETED_IDS = (441, 442, 443, 444, 445, 448,
                   801, 802, 804, 806, 808, 809, 827)
ALIAS_INCOMPLET_IDS = (28, 34, 107, 553, 820, 821, 822, 823,
                       1023, 1077, 1312)

_REPO = Path(__file__).resolve().parents[3]
DEFAULT_REPORTS_DIR = _REPO / "docs" / "catalogue" / "agents"
GOLDEN_PATH = Path(__file__).resolve().parent / "golden96.json"


def _c(name: str, params: Optional[dict] = None,
       param_names: Tuple[str, ...] = (), note: Optional[str] = None,
       relation: Optional[str] = None, **extra: Any) -> dict:
    """Un appel structuré, tous les champs F3+G3 présents (défauts G3d)."""
    call = {
        "name": name,
        "params": dict(params or {}),
        "param_names": list(param_names),
        "required_params": [],
        "free_params": [],
        "interpreted_params": [],
        "residual": None,
        "outputs": [],
        "note": note,
        "relation": relation,
    }
    for key, value in extra.items():
        if key not in call or key in ("name", "params", "param_names",
                                      "note", "relation"):
            raise ValueError(f"champ d'appel inattendu: {key!r}")
        call[key] = value
    return call


def _pair(a: str, b: str, note: Optional[str] = None) -> List[dict]:
    """Deux appels partageant la même note verbatim (ex. ``(proposes)``)."""
    return [_c(a, note=note), _c(b, note=note)]


# Transcription nominative des tables §3 du plan, corrigées F3/F6/G3.
# id -> (catégorie, [appels dans l'ordre du raw])
SPEC: Dict[int, Tuple[str, List[dict]]] = {
    # --- 3.1 Composite : 31 lignes, 67 appels ---
    10: ("composite", _pair("yourcut.project_template_list",
                            "yourcut.project_create_from_template")),
    26: ("composite", _pair("yourcut.history_undo", "yourcut.history_redo",
                            note="existants")),
    27: ("composite", _pair("yourcut.shortcuts_list",
                            "yourcut.shortcuts_set",
                            note="proposes, spec.json")),
    28: ("composite", _pair("yourcut.profile_list",
                            "yourcut.profile_upsert", note="proposes")),
    29: ("composite", [
        _c("yourcut.project_preferences_get", note="proposes"),
        _c("yourcut.project_preferences_set", note="proposes"),
        _c("yourcut.project_get", note="existant", relation="lecture_via"),
    ]),
    34: ("composite", _pair("yourcut.project_lock",
                            "yourcut.project_unlock", note="proposes")),
    35: ("composite", _pair("yourcut.project_get", "yourcut.project_list",
                            note="existants")),
    96: ("composite", _pair("yourcut.media_folder_assign",
                            "yourcut.media_search_by_folder")),
    107: ("composite", _pair("yourcut.asset_proxy_status",
                             "yourcut.asset_proxy_toggle")),
    444: ("composite", [
        _c("yourcut.color_update", {"sections": ["hsl"]}, note="propose",
           interpreted_params=["sections"], residual="hue/sat"),
        _c("yourcut.color_pick", note="a creer, pipette"),
    ]),
    553: ("composite", [
        _c("yourcut.qa_report", note="existant"),
        _c("yourcut.audio_loudness_read", note="propose temps reel"),
    ]),
    554: ("composite", _pair("yourcut.audio_plugin_list",
                             "yourcut.audio_plugin_insert")),
    785: ("composite", [
        _c("yourcut.format_export", {"format": "gif"}, note="propose"),
        _c("yourcut.asset_import", note="existant",
           relation="secondaire_existant"),
    ]),
    788: ("composite", [
        _c("yourcut.format_export", {"format": "png"}, note="propose"),
        _c("yourcut.asset_import", note="existant",
           relation="secondaire_existant"),
    ]),
    820: ("composite", [
        _c("yourcut.project_create", {"width": "1080", "height": "1920"}),
        _c("yourcut.format_preset", note="preset propose"),
    ]),
    821: ("composite", [
        _c("yourcut.project_create", {"width": "1080", "height": "1080"}),
        _c("yourcut.format_preset", note="preset propose"),
    ]),
    822: ("composite", [
        _c("yourcut.project_create", {"width": "1080", "height": "1350"}),
        _c("yourcut.format_preset", note="preset propose"),
    ]),
    823: ("composite", [
        _c("yourcut.project_create", {"width": "2520", "height": "1080"}),
        _c("yourcut.format_preset", note="preset propose"),
    ]),
    824: ("composite", [
        _c("yourcut.project_create"),
        _c("yourcut.render_create", param_names=("width", "height"),
           note="width,height libres", free_params=["width", "height"]),
    ]),
    826: ("composite", [
        _c("yourcut.render_create", param_names=("fps_num", "fps_den"),
           note="fps_num/fps_den"),
        _c("yourcut.render_cfr_normalize", note="propose"),
    ]),
    827: ("composite", [
        _c("yourcut.export_interchange", {"format": "edl"}, note="edl",
           interpreted_params=["format"]),
        _c("yourcut.timecode_convert", note="propose"),
    ]),
    857: ("composite", [
        _c("yourcut.export_encoders_list"),
        _c("yourcut.export_encoding_plan", {"preference": "hardware"}),
    ]),
    1004: ("composite", _pair("yourcut.automation_recipe_validate",
                              "yourcut.automation_recipe_run")),
    1006: ("composite", [_c("yourcut.job_start"), _c("yourcut.job_status"),
                         _c("yourcut.job_cancel")]),
    1007: ("composite", [_c("yourcut.project_create"),
                         _c("yourcut.project_list"),
                         _c("yourcut.project_get"),
                         _c("yourcut.project_snapshot")]),
    1008: ("composite", _pair("yourcut.asset_import",
                              "yourcut.asset_probe")),
    1010: ("composite", _pair("yourcut.render_create",
                              "yourcut.render_status")),
    1012: ("composite", [_c("yourcut.subtitles_automate"),
                         _c("yourcut.captions_get"),
                         _c("yourcut.captions_update")]),
    1023: ("composite", _pair("yourcut.plugin_list",
                              "yourcut.plugin_set_enabled")),
    1315: ("composite", [
        _c("yourcut.api_exchange", note="propose"),
        _c("yourcut.export_interchange", note="existant"),
    ]),
    # --- 3.2 Slash : 11 lignes, 22 appels ---
    18: ("slash", _pair("yourcut.workspace_layout_get",
                        "yourcut.workspace_layout_set", note="proposé")),
    30: ("slash", _pair("yourcut.preferences_get",
                        "yourcut.preferences_set", note="proposes")),
    705: ("slash", _pair("yourcut.library.templates.list",
                         "yourcut.library.templates.apply")),
    706: ("slash", _pair("yourcut.library.compositions.save",
                         "yourcut.library.compositions.insert")),
    708: ("slash", _pair("yourcut.library.logos.add",
                         "yourcut.library.logos.place")),
    709: ("slash", _pair("yourcut.library.shapes.list",
                         "yourcut.library.shapes.insert")),
    710: ("slash", _pair("yourcut.library.icons.search",
                         "yourcut.library.icons.insert")),
    711: ("slash", _pair("yourcut.library.stickers.add",
                         "yourcut.library.stickers.insert")),
    712: ("slash", _pair("yourcut.library.emojis.search",
                         "yourcut.library.emojis.insert")),
    # G3a : kind imposé registre en note, jamais dans params.
    1319: ("slash", _pair(
        "yourcut.marketplace_plugin_list",
        "yourcut.marketplace_plugin_install",
        note="proposes, bloques; imposé registre : kind=plugin (étape 2)")),
    1320: ("slash", _pair(
        "yourcut.marketplace_template_list",
        "yourcut.marketplace_template_install",
        note="proposes; imposé registre : kind=template (étape 2)")),
    # --- 3.3 Paramètre explicite : 23 lignes, 23 appels ---
    21: ("parametre", [_c("yourcut.workspace_mode_set",
                          {"mode": "fullscreen"}, note="proposé")]),
    22: ("parametre", [_c("yourcut.workspace_mode_set",
                          {"mode": "cinema"}, note="proposé")]),
    23: ("parametre", [_c("yourcut.workspace_mode_set",
                          {"mode": "compact"}, note="proposé")]),
    24: ("parametre", [_c("yourcut.workspace_mode_set",
                          {"mode": "professional"}, note="proposé")]),
    109: ("parametre", [_c("yourcut.asset_proxy_toggle",
                           {"mode": "original"})]),
    118: ("parametre", [_c("yourcut.track_add", {"kind": "audio"})]),
    119: ("parametre", [_c("yourcut.track_add", {"kind": "image"})]),
    120: ("parametre", [_c("yourcut.track_add", {"kind": "text"})]),
    784: ("parametre", [_c("yourcut.format_export", {"format": "mjpeg"},
                           note="propose")]),
    786: ("parametre", [_c("yourcut.format_export", {"format": "apng"},
                           note="bloque: pas d'encodeur")]),
    787: ("parametre", [_c("yourcut.format_export", {"format": "tiff"},
                           note="propose")]),
    789: ("parametre", [_c("yourcut.format_export", {"format": "jpeg"},
                           note="propose")]),
    790: ("parametre", [_c("yourcut.format_export", {"format": "exr"},
                           note="propose")]),
    791: ("parametre", [_c("yourcut.format_export",
                           {"format": "openexr"},
                           note="propose, alias exr")]),
    792: ("parametre", [_c("yourcut.render_create",
                           {"preset_id": "audio-wav"},
                           note="existant non branche")]),
    819: ("parametre", [_c("yourcut.project_create",
                           {"width": "1920", "height": "1080"})]),
    854: ("parametre", [_c("yourcut.export_encoding_plan",
                           {"bitrate_mode": "cbr"})]),
    855: ("parametre", [_c("yourcut.export_encoding_plan",
                           {"bitrate_mode": "vbr1Pass"})]),
    856: ("parametre", [_c("yourcut.export_encoding_plan",
                           {"bitrate_mode": "crf|cqp"},
                           param_names=("crf",), note="crf")]),
    858: ("parametre", [_c("yourcut.export_encoding_plan",
                           {"preference": "software"})]),
    859: ("parametre", [_c("yourcut.export_encoding_plan",
                           {"preference": "gpu"})]),
    860: ("parametre", [_c("yourcut.export_encoding_plan",
                           {"preference": "cpu"})]),
    861: ("parametre", [_c("yourcut.export_encoding_plan",
                           {"bitrate_mode": "vbr2Pass"})]),
    # --- 3.4 Annotation / paramètre implicite : 29 lignes, 29 appels ---
    19: ("annotation", [_c("yourcut.workspace_panel_resize",
                           note="proposé")]),
    20: ("annotation", [_c("yourcut.workspace_panel_detach",
                           note="proposé")]),
    25: ("annotation", [_c("yourcut.history_list", note="existant")]),
    31: ("annotation", [_c("yourcut.project_snapshot", note="existant")]),
    32: ("annotation", [_c("yourcut.backup_export_external",
                           note="propose")]),
    33: ("annotation", [_c("yourcut.backup_cloud_sync",
                           note="propose, bloque sans compte")]),
    73: ("annotation", [_c("yourcut.asset_probe",
                            note="lecture stockée ; détection non branchée")]),
    108: ("annotation", [_c("yourcut.asset_proxy_create",
                            param_names=("auto_on_import",),
                            note="auto_on_import")]),
    441: ("annotation", [_c("yourcut.color_update",
                            {"sections": ["wheels"]}, note="propose",
                            interpreted_params=["sections"])]),
    442: ("annotation", [_c("yourcut.color_update",
                            {"sections": ["basic"]}, note="propose",
                            interpreted_params=["sections"])]),
    443: ("annotation", [_c("yourcut.color_update",
                            {"sections": ["hsl"]}, note="propose",
                            interpreted_params=["sections"])]),
    445: ("annotation", [_c("yourcut.color_update",
                            {"sections": ["hsl"]},
                            note="propose; mode luma-only a creer moteur",
                            interpreted_params=["sections"],
                            residual="luma")]),
    446: ("annotation", [_c("yourcut.color_skin_correct",
                            note="propose, preset HSL Secondary")]),
    447: ("annotation", [_c(
        "yourcut.color_skin_detect",
        note="propose, lecture: part peau + teinte moyenne")]),
    448: ("annotation", [_c("yourcut.color_update",
                            {"sections": ["hsl"]},
                            param_names=("hsl_show_mask",),
                            note="propose; isolation finale a creer",
                            interpreted_params=["sections"])]),
    528: ("annotation", [_c(
        "yourcut.audio_normalize_create",
        note="proposé, inexistant ; canonique gelé : "
             "yourcut.audio_normalize_create")]),
    771: ("annotation", [_c("yourcut.export_h264",
                             note="proposé, inexistant")]),
    772: ("annotation", [_c("yourcut.export_hevc",
                             note="proposé, inexistant")]),
    773: ("annotation", [_c("yourcut.export_av1",
                             note="proposé, inexistant")]),
    801: ("annotation", [_c("yourcut.render_create",
                            {"preset_id": "eac3"},
                            note="preset eac3 a creer",
                            interpreted_params=["preset_id"])]),
    802: ("annotation", [_c("yourcut.render_create",
                            {"preset_id": "atmos"},
                            note="preset atmos, bloque licence",
                            interpreted_params=["preset_id"])]),
    804: ("annotation", [_c("yourcut.render_create",
                            {"preset_id": "720p"},
                            note="preset 720p a creer",
                            interpreted_params=["preset_id"])]),
    806: ("annotation", [_c("yourcut.render_create",
                            {"preset_id": "1440p"},
                            note="preset 1440p a creer",
                            interpreted_params=["preset_id"])]),
    808: ("annotation", [_c("yourcut.render_create",
                            {"preset_id": "5k"},
                            note="preset 5k a creer",
                            interpreted_params=["preset_id"])]),
    809: ("annotation", [_c("yourcut.render_create",
                            {"preset_id": "6k"},
                            note="preset 6k a creer",
                            interpreted_params=["preset_id"])]),
    825: ("annotation", [_c(
        "yourcut.asset_probe", param_names=("r_frame_rate",),
        note="a etendre: r_frame_rate + verdict vfr/cfr; propose",
        outputs=["vfr/cfr"])]),
    862: ("annotation", [_c(
        "yourcut.export_encoding_plan",
        param_names=("audio_codec", "audio_bitrate_kbps"),
        note="audio_codec, audio_bitrate_kbps")]),
    1077: ("annotation", [_c("yourcut.share_link_create",
                             param_names=("expires_at",),
                             note="expires_at obligatoire",
                             required_params=["expires_at"])]),
    1312: ("annotation", [_c("yourcut.collab_share_plan", note="propose")]),
    1313: ("annotation", [_c("yourcut.dam_sync_plan", note="propose")]),
    1314: ("annotation", [_c("yourcut.production_sync", note="propose")]),
    1316: ("annotation", [_c("yourcut.project_exchange", note="propose")]),
    1317: ("annotation", [_c("yourcut.dependencies_audit",
                             note="propose")]),
    1318: ("annotation", [_c("yourcut.library_sync_plan",
                             note="propose")]),
    # --- 3.5 Segment numérique : 2 lignes, 2 appels ---
    342: ("numerique", [_c("yourcut.animation_2d")]),
    343: ("numerique", [_c("yourcut.animation_3d")]),
}

# F4 corrigé par G4 : nature du blocage + question humaine exacte.
# Une ligne ne sort d'alias_incomplet que si la réponse couvre toutes
# les natures écrites (34 : énumération et renommage ; 553 : phase et
# target_type). Étape 2 seulement ; l'étape 1 passe sans perte.
ALIAS_INCOMPLET: Dict[int, Dict[str, str]] = {
    28: {"nature": "verbe ambigu (upsert)",
         "question": "profile_create, profile_update, ou les deux ? — le "
                     "discriminant « selon présence d'id » est une "
                     "hypothèse de la question, absent du raw : à "
                     "confirmer, pas une donnée d'origine (ou ui_only)"},
    34: {"nature": "extension d'énumération et verbes hors liste",
         "question": "Étendre resource_type à project et confirmer le "
                     "renommage en collab_lock_acquire/release, ou "
                     "verrou local ui_only ? La valeur est connue ; "
                     "répondre à la seule énumération ne suffit pas"},
    107: {"nature": "valeur absente",
          "question": "enabled = ? (toggle sans valeur d'origine)"},
    553: {"nature": "deux discriminants absents",
          "question": "qa_check(kind=loudness, phase=?, target_type=?) "
                      "— les deux, pas un seul"},
    820: {"nature": "opération absente",
          "question": "format_preset : list, create, apply, ou "
                      "preset_id en argument de project_create ?"},
    821: {"nature": "opération absente",
          "question": "format_preset : list, create, apply, ou "
                      "preset_id en argument de project_create ?"},
    822: {"nature": "opération absente",
          "question": "format_preset : list, create, apply, ou "
                      "preset_id en argument de project_create ?"},
    823: {"nature": "opération absente",
          "question": "format_preset : list, create, apply, ou "
                      "preset_id en argument de project_create ?"},
    1023: {"nature": "valeur absente",
           "question": "enabled = ? (set_enabled sans valeur d'origine)"},
    1077: {"nature": "discriminant absent",
           "question": "share_link_create(resource_type=?) "
                       "(expires_at requis déjà connu)"},
    1312: {"nature": "discriminant absent ou exposition",
           "question": "share_link_create(resource_type=?), ou ui_only "
                       "(P1-9) ?"},
}


def corpus_hash(pairs: List[Tuple[int, str]]) -> str:
    """Empreinte F8/G7 : paires [id entier, ai_tool] triées par id,
    JSON compact, non-ASCII tels quels, UTF-8, pas de saut final."""
    payload = json.dumps([[i, a] for i, a in sorted(pairs)],
                         separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def read_corpus(reports_dir: Path = DEFAULT_REPORTS_DIR
                ) -> List[Tuple[int, str, str]]:
    """Lit (id, ai_tool, fichier) des rapports, lecture seule."""
    rows: List[Tuple[int, str, str]] = []
    for path in sorted(Path(reports_dir).glob("agent-*.json")):
        for row in json.loads(path.read_text(encoding="utf-8")):
            rows.append((int(row["id"]), row["ai_tool"], path.name))
    rows.sort(key=lambda r: r[0])
    return rows


def build_golden(reports_dir: Path = DEFAULT_REPORTS_DIR) -> dict:
    """Construit le golden en mémoire (dry-run : aucune écriture).

    Échoue si le corpus a changé (empreintes F8) ou si la sélection
    regex ne correspond pas exactement à la table nominative.
    """
    rows = read_corpus(reports_dir)
    non_canonical = [r for r in rows if not CANONICAL_RE.match(r[1])]
    hash_96 = corpus_hash([(i, a) for i, a, _ in non_canonical])
    hash_1320 = corpus_hash([(i, a) for i, a, _ in rows])
    if hash_96 != EXPECTED_HASH_96 or hash_1320 != EXPECTED_HASH_1320:
        raise ValueError(
            "empreinte corpus différente du plan (golden périmé, "
            f"régénérer les tables) : 96={hash_96} 1320={hash_1320}")
    selected = [i for i, _, _ in non_canonical]
    if selected != sorted(SPEC):
        raise ValueError(
            f"sélection regex != table nominative : "
            f"manquants={sorted(set(selected) - set(SPEC))} "
            f"en trop={sorted(set(SPEC) - set(selected))}")

    entries = []
    for row_id, raw, source_file in non_canonical:
        category, calls = SPEC[row_id]
        # Copie profonde : le golden ne partage pas l'état de SPEC.
        calls = json.loads(json.dumps(calls, ensure_ascii=False))
        entries.append({
            "id": row_id,
            "source_file": source_file,
            "ai_tool_raw": raw,
            "ai_tool": calls[0]["name"],
            "ai_tools": [c["name"] for c in calls],
            "ai_tool_category": category,
            "ai_tool_calls": calls,
            "alias_incomplet": (
                dict(ALIAS_INCOMPLET[row_id])
                if row_id in ALIAS_INCOMPLET else None),
        })
    golden = {
        "schema": "yourcut.ai_tool_golden96/v1",
        "dry_run": True,
        "source": "docs/catalogue/agents/agent-*.json (lecture seule)",
        "selection": "regex syntaxique plan §1 sur valeurs avant migration",
        "corpus_hash_96": hash_96,
        "corpus_hash_1320": hash_1320,
        "counts": {},
        "entries": entries,
    }
    golden["counts"] = validate_golden(golden)
    return golden


def validate_golden(golden: dict) -> dict:
    """Valide comptes et schéma ; retourne les comptes prouvés.

    Lève ``ValueError`` au premier écart (100/146/93/11, catégories,
    champs F3+G3, inclusions G3d, contrôles nominatifs G3c).
    """
    entries = golden["entries"]
    calls = [c for e in entries for c in e["ai_tool_calls"]]
    counts = {
        "entries": len(entries),
        "calls": len(calls),
        "distinct_names": len({c["name"] for c in calls}),
        "alias_incomplet": sum(1 for e in entries if e["alias_incomplet"]),
        "categories": {cat: sum(1 for e in entries
                                if e["ai_tool_category"] == cat)
                       for cat in CATEGORIES},
        "explicit_param_pairs": sum(
            len([k for k in c["params"]
                 if k not in c["interpreted_params"]]) for c in calls),
        "interpreted_lines": sum(
            1 for e in entries
            if any(c["interpreted_params"] for c in e["ai_tool_calls"])),
    }
    expected = {"entries": 100, "calls": 146, "distinct_names": 93,
                "alias_incomplet": 11, "explicit_param_pairs": 35,
                "interpreted_lines": 13}
    for key, want in expected.items():
        if counts[key] != want:
            raise ValueError(f"compte {key}={counts[key]} != {want}")
    if counts["categories"] != {"composite": 30, "slash": 11,
                                "parametre": 23, "annotation": 34,
                                "numerique": 2}:
        raise ValueError(f"catégories fausses : {counts['categories']}")

    ids = [e["id"] for e in entries]
    if ids != sorted(ids) or len(set(ids)) != 100:
        raise ValueError("ids non triés ou dupliqués")
    interpreted = tuple(e["id"] for e in entries
                        if any(c["interpreted_params"]
                               for c in e["ai_tool_calls"]))
    if interpreted != INTERPRETED_IDS:
        raise ValueError(f"lignes interprétées {interpreted} "
                         f"!= {INTERPRETED_IDS}")
    alias = tuple(e["id"] for e in entries if e["alias_incomplet"])
    if alias != ALIAS_INCOMPLET_IDS:
        raise ValueError(f"alias_incomplet {alias} != {ALIAS_INCOMPLET_IDS}")

    for entry in entries:
        if not entry["ai_tool_calls"]:
            raise ValueError(f"id {entry['id']} : aucun appel")
        if entry["ai_tool"] != entry["ai_tool_calls"][0]["name"]:
            raise ValueError(f"id {entry['id']} : ai_tool != 1er appel")
        if entry["ai_tools"] != [c["name"]
                                 for c in entry["ai_tool_calls"]]:
            raise ValueError(f"id {entry['id']} : ai_tools incohérent")
        if CANONICAL_RE.match(entry["ai_tool_raw"]):
            raise ValueError(f"id {entry['id']} : raw canonique, hors 96")
        for call in entry["ai_tool_calls"]:
            if tuple(call) != CALL_FIELDS:
                raise ValueError(
                    f"id {entry['id']} : champs {tuple(call)} "
                    f"!= {CALL_FIELDS}")
            if not CANONICAL_RE.match(call["name"]):
                raise ValueError(
                    f"id {entry['id']} : nom non canonique {call['name']}")
            if not set(call["interpreted_params"]) <= set(call["params"]):
                raise ValueError(f"id {entry['id']} : interpreted_params "
                                 "hors params")
            qualifiers = call["required_params"] + call["free_params"]
            if not set(qualifiers) <= set(call["param_names"]):
                raise ValueError(f"id {entry['id']} : qualificateur hors "
                                 "param_names")
            if set(call["required_params"]) & set(call["free_params"]):
                raise ValueError(f"id {entry['id']} : required/free "
                                 "non disjoints")

    by_id = {e["id"]: e for e in entries}
    # Contrôles nominatifs G3c.
    if by_id[444]["ai_tool_calls"][0]["residual"] != "hue/sat":
        raise ValueError("id 444 : residual != hue/sat")
    if by_id[445]["ai_tool_calls"][0]["residual"] != "luma":
        raise ValueError("id 445 : residual != luma")
    if by_id[825]["ai_tool_calls"][0]["outputs"] != ["vfr/cfr"]:
        raise ValueError("id 825 : outputs != [vfr/cfr]")
    if by_id[1077]["ai_tool_calls"][0]["required_params"] != ["expires_at"]:
        raise ValueError("id 1077 : required_params != [expires_at]")
    if by_id[824]["ai_tool_calls"][1]["free_params"] != ["width", "height"]:
        raise ValueError("id 824 : free_params != [width, height]")
    for row_id, kind in ((1319, "kind=plugin"), (1320, "kind=template")):
        for call in by_id[row_id]["ai_tool_calls"]:
            if "kind" in call["params"] or kind not in (call["note"] or ""):
                raise ValueError(f"id {row_id} : {kind} doit être en "
                                 "note, absent de params (G3a)")
    return counts


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Golden 96 ai_tool_calls (dry-run, lecture seule)")
    parser.add_argument("--write", action="store_true",
                        help="écrire golden96.json dans la zone du "
                             "prototype (défaut : dry-run, rien écrit)")
    args = parser.parse_args(argv)
    golden = build_golden()
    print(json.dumps({"counts": golden["counts"],
                      "corpus_hash_96": golden["corpus_hash_96"],
                      "corpus_hash_1320": golden["corpus_hash_1320"],
                      "dry_run": not args.write},
                     ensure_ascii=False, indent=2))
    if args.write:
        GOLDEN_PATH.write_text(
            json.dumps(golden, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        print(f"écrit : {GOLDEN_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
