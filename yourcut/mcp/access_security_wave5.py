"""Lot wave5 access1071 + wave6 access (2026-12-27) — IDs 1071,
1076/1077 (extra_tools), 1080, 1082, 1083, 1084.

Opérations ``ui`` de ``yourcut.mode_set`` (aucun nouvel outil) :
- 1071 gestion des secrets par références seulement
  (``vault://…``, ``env:NOM``, ``keyring://…``) : aucune valeur
  brute acceptée, stockée ou relue ; rotation versionnée,
  révocation définitive. Aucun vault/keyring OS n'est contacté :
  YourCut ne garde que la référence, la valeur vit dans le coffre
  de l'utilisateur.
- 1080 registre de droits par asset (licence, attribution, source)
  + verdict d'usage commercial/non commercial ; droits inconnus =
  refus par défaut. Aucun avis juridique revendiqué.
- 1083 contraste : ratios WCAG mesurés par paire (AA/AAA) et mode
  contraste élevé persisté, palette mesurée >= 7:1, CSS
  ``prefers-contrast``/``forced-colors`` dans yourcut/web.
- 1084 taille de texte réglable persistée (0,85..2,0, base 16 px),
  variable CSS ``--yc-text-scale`` dans yourcut/web.
"""
import copy
import hashlib
import os
import re
import time
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

SECRET_REF = re.compile(
    r"^(vault|keyring)://[A-Za-z0-9][A-Za-z0-9_.\-/]{0,127}$"
    r"|^env:[A-Z][A-Z0-9_]{0,63}$")
_RAW_HINTS = ("sk-", "ghp_", "gho_", "xoxb-", "xoxp-", "-----begin",
              "bearer ", "password", "motdepasse", "github_pat_",
              "glpat-", "akia", "aiza", "eyj")
# Segment de chemin assez long pour cacher une valeur brute
# (hex >= 32 ou base64url >= 40) : refusé, une référence nomme
# un emplacement, elle ne transporte jamais le secret.
_LONG_SEGMENT = re.compile(r"^[A-Za-z0-9_\-]{40,}$|^[0-9a-fA-F]{32,}$")
# B4 (wave6) : motifs de secrets connus, cherchés sur la forme
# compacte (séparateurs retirés) mais ancrés à une frontière de
# chunk — « sk - … », « s k-… », « sk_… », « ghp… » sans underscore
# sont vus, sans confondre « disque dur… » (sk intérieur au mot).
_KNOWN_PREFIX = re.compile(
    r"(?:sk(?:proj|ant|live|test|svc)?|gh[pousr]|githubpat|glpat|"
    r"akia|asia|aiza|eyj)[a-z0-9]{16,}"
    r"|xox[bpras][a-z0-9]{10,}"
    r"|ya29[a-z0-9]{16,}"
    r"|(?:password|motdepasse|bearer)[a-z0-9]{8,}"
    r"|begin[a-z]{0,12}privatekey")
# Homoglyphes courants (cyrillique) ramenés au latin avant analyse.
_HOMOGLYPHS = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x",
    "у": "y", "і": "i", "ѕ": "s", "к": "k", "һ": "h", "ј": "j"})


def _normalize(text):
    """NFKC (pleine largeur…), zéro-largeur/format retirés,
    accents et homoglyphes ramenés — la forme analysée, jamais
    stockée à la place de l'original légitime."""
    folded = unicodedata.normalize("NFKC", text)
    folded = "".join(
        ch for ch in unicodedata.normalize("NFKD", folded)
        if unicodedata.category(ch) not in ("Cf", "Mn"))
    return folded.translate(_HOMOGLYPHS)


def _is_mixed_chunk(chunk):
    """Chunk d'allure aléatoire : lettres+chiffres, ou casse qui
    alterne sans arrêt (base64 découpé). Un mot CamelCase ou un
    nom propre (1-2 transitions) n'est pas mixte."""
    has_digit = any(ch.isdigit() for ch in chunk)
    has_letter = any(ch.isalpha() for ch in chunk)
    if has_digit and has_letter:
        return True
    transitions = sum(
        1 for a, b in zip(chunk, chunk[1:])
        if a.isalpha() and b.isalpha()
        and a.isupper() != b.isupper())
    return transitions >= 3


def contains_raw_secret(text):
    """Vrai si un texte libre semble porter une valeur de secret.

    B4 : normalisation (pleine largeur, zéro-largeur, accents,
    homoglyphes), motifs connus ancrés aux frontières de chunks
    sur la forme compacte (préfixe découpé/variante vu), et
    fragments mixtes consécutifs (valeur découpée en chunks
    pointés/espacés/tiretés ou en segments de chemin)."""
    if not isinstance(text, str):
        return False
    normalized = _normalize(text)
    lowered = normalized.lower()
    if any(hint in lowered for hint in _RAW_HINTS):
        return True
    if any(_LONG_SEGMENT.match(tok.strip(".,;:()[]{}<>\"'"))
           for tok in re.split(r"\s+", normalized) if tok):
        return True
    chunks = re.findall(r"[A-Za-z0-9]+", normalized)
    # Motifs connus sur la forme compacte, ancrés aux frontières.
    compact = "".join(chunks).lower()
    offset = 0
    for chunk in chunks:
        if _KNOWN_PREFIX.match(compact, offset):
            return True
        offset += len(chunk)
    # Chunk unique d'allure aléatoire assez long.
    for chunk in chunks:
        if len(chunk) >= 40 or (len(chunk) >= 32
                                and _is_mixed_chunk(chunk)):
            return True
        if len(chunk) >= 24 and _is_mixed_chunk(chunk) \
                and any(ch.isupper() for ch in chunk) \
                and any(ch.islower() for ch in chunk) \
                and any(ch.isdigit() for ch in chunk):
            return True
    # Valeur découpée : fragments mixtes consécutifs dont la
    # concaténation atteint une longueur de secret.
    run_chunks = run_len = 0
    for chunk in chunks:
        if len(chunk) >= 4 and _is_mixed_chunk(chunk):
            run_chunks += 1
            run_len += len(chunk)
            if run_len >= 32 and run_chunks >= 2 \
                    or run_len >= 24 and run_chunks >= 3:
                return True
        else:
            run_chunks = run_len = 0
    return False


def mask_secret_text(text):
    """Réémission sûre : un texte d'allure secret (donnée héritée
    stockée avant le durcissement) ressort masqué + hash, jamais
    brut ; un texte légitime ressort tel quel."""
    if not isinstance(text, str) or not contains_raw_secret(text):
        return text
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return f"[masqué sha256:{digest}]"


def _public_secret(entry):
    public = dict(entry)
    public["reference"] = mask_secret_text(public.get("reference"))
    return public


def _public_rights(entry):
    public = dict(entry)
    public["attribution"] = mask_secret_text(
        public.get("attribution"))
    public["source"] = mask_secret_text(public.get("source"))
    return public


def mask_project_secrets(project):
    """Copie du projet unifié où références/attributions héritées
    d'allure secret sont masquées (project_unified_get ne réémet
    jamais une valeur brute déjà stockée)."""
    if not isinstance(project, dict):
        return project
    ui = project.get("ui")
    if not isinstance(ui, dict) \
            or not isinstance(ui.get("security"), dict):
        return project
    public = dict(project)
    public_ui = dict(ui)
    security = copy.deepcopy(ui["security"])
    refs = security.get("secret_refs")
    if isinstance(refs, dict):
        security["secret_refs"] = {
            key: _public_secret(value) if isinstance(value, dict)
            else value for key, value in refs.items()}
    rights = security.get("rights")
    if isinstance(rights, dict):
        security["rights"] = {
            key: _public_rights(value) if isinstance(value, dict)
            else value for key, value in rights.items()}
    public_ui["security"] = security
    public["ui"] = public_ui
    return public

LICENSES = {
    # licence: (commercial, attribution requise)
    "own": (True, False),
    "cc0": (True, False),
    "cc-by": (True, True),
    "cc-by-sa": (True, True),
    "cc-by-nc": (False, True),
    "cc-by-nc-sa": (False, True),
    "royalty_free": (True, False),
    "editorial_only": (False, True),
    "unknown": (False, False),
}

HIGH_CONTRAST_PAIRS = [
    {"id": "texte-fond", "foreground": "#ffffff",
     "background": "#000000"},
    {"id": "lien-fond", "foreground": "#ffff00",
     "background": "#000000"},
    {"id": "texte-panneau", "foreground": "#000000",
     "background": "#ffffff"},
]

OPS = {
    "secret_reference_set": {"secret_id", "reference"},
    "secret_reference_list": set(),
    "secret_reference_rotate": {"secret_id", "reference"},
    "secret_reference_revoke": {"secret_id"},
    "secret_reference_check": {"secret_id"},
    "asset_rights_set": {"asset_id", "license", "attribution",
                         "source"},
    "asset_rights_check": {"asset_id", "use"},
    "asset_rights_export_check": {"asset_ids", "use"},
    "screen_reader_audit_web": set(),
    "contrast_check": {"pairs"},
    "high_contrast_set": {"enabled"},
    "text_scale_set": {"scale"},
}


def _storage(reference):
    if reference.startswith("vault://"):
        return "vault"
    if reference.startswith("keyring://"):
        return "keyring"
    return "env"


def _check_reference(reference, err):
    if not isinstance(reference, str) or not reference:
        raise err("reference requise : vault://… | env:NOM | "
                  "keyring://… (jamais la valeur du secret)")
    segments = re.split(r"[/:]", reference)
    # B4 : détection normalisée complète — une valeur découpée en
    # segments de chemin ou en chunks pointés est refusée aussi.
    if contains_raw_secret(reference) \
            or any(_LONG_SEGMENT.match(seg) for seg in segments) \
            or not SECRET_REF.match(reference):
        raise err("valeur brute refusée : seule une référence "
                  "vault://… | env:NOM | keyring://… est acceptée, "
                  "jamais le secret lui-même")
    return reference


def contrast_ratio(foreground, background):
    def lum(hexv):
        vals = [int(hexv[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        vals = [c / 12.92 if c <= 0.03928
                else ((c + 0.055) / 1.055) ** 2.4 for c in vals]
        return 0.2126 * vals[0] + 0.7152 * vals[1] \
            + 0.0722 * vals[2]
    hi, lo = sorted((lum(foreground), lum(background)),
                    reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _pair_result(pair, err):
    if not isinstance(pair, dict) or not pair.get("id"):
        raise err("pairs [{id,foreground,background,large_text?}]")
    for key in ("foreground", "background"):
        value = pair.get(key)
        if not isinstance(value, str) \
                or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise err(f"{key} : #rrggbb requis")
    ratio = contrast_ratio(pair["foreground"], pair["background"])
    large = pair.get("large_text") is True
    return {"id": str(pair["id"]), "ratio": round(ratio, 2),
            "large_text": large,
            "aa": ratio >= (3.0 if large else 4.5),
            "aaa": ratio >= (4.5 if large else 7.0)}


WEB_DIR = Path(__file__).resolve().parents[1] / "web"
_VOID = {"input", "img", "br", "hr", "meta", "link", "source"}


def css_high_contrast_pairs(err):
    """1083 : palette mesurée dans le vrai styles.css livré."""
    css_path = WEB_DIR / "styles.css"
    try:
        css = css_path.read_text(encoding="utf-8")
    except OSError:
        raise err("styles.css introuvable, palette non mesurable")
    match = re.search(r':root\[data-contrast="high"\]\s*\{([^}]*)\}',
                      css)
    if not match:
        raise err('bloc :root[data-contrast="high"] absent du CSS')
    variables = dict(re.findall(r"(--[a-z-]+)\s*:\s*(#[0-9a-fA-F]{6})",
                                match.group(1)))
    wanted = [("texte-fond", "--on-surface", "--surface"),
              ("texte-secondaire-fond", "--on-surface-variant",
               "--surface"),
              ("lien-fond", "--primary", "--surface"),
              ("texte-bouton", "--on-primary", "--primary"),
              ("focus-fond", "--focus", "--surface")]
    pairs = []
    for pair_id, fg, bg in wanted:
        if fg not in variables or bg not in variables:
            raise err(f"variable CSS absente : {fg}/{bg}")
        pairs.append({"id": pair_id, "foreground": variables[fg],
                      "background": variables[bg]})
    media = [name for name in ("prefers-contrast: more",
                               "forced-colors: active")
             if name in css]
    return pairs, media


class _AuditParser(HTMLParser):
    """1082 : noms accessibles calculés sur le HTML livré, sans
    supposer qu'un bouton/lien a du texte (wave5 le supposait)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.controls = []
        self.images = []
        self.headings = []
        self.landmarks = {}
        self.ids_text = {}
        self.labels_for = {}
        self.duplicate_ids = []
        self.seen_ids = set()
        self.lang = None
        self.skip_link = False
        self.aria_live = 0
        self.positive_tabindex = []

    def _record(self, node):
        tag, attrs = node["tag"], node["attrs"]
        text = " ".join("".join(node["text"]).split())
        if attrs.get("id"):
            if attrs["id"] in self.seen_ids:
                self.duplicate_ids.append(attrs["id"])
            self.seen_ids.add(attrs["id"])
            if text:
                self.ids_text[attrs["id"]] = text
        if tag == "label" and attrs.get("for") and text:
            self.labels_for[attrs["for"]] = text
        if tag in ("button", "a", "input", "select", "textarea") \
                or attrs.get("role") == "button":
            node["inner_text"] = text
            self.controls.append(node)

    def handle_starttag(self, tag, attrs_list):
        attrs = dict(attrs_list)
        if tag == "html":
            self.lang = attrs.get("lang")
        if tag in ("main", "nav", "header", "footer", "aside"):
            self.landmarks[tag] = self.landmarks.get(tag, 0) + 1
        if len(tag) == 2 and tag[0] == "h" and tag[1].isdigit():
            self.headings.append(int(tag[1]))
        if attrs.get("aria-live"):
            self.aria_live += 1
        tabindex = attrs.get("tabindex")
        if tabindex and tabindex.lstrip("-").isdigit() \
                and int(tabindex) > 0:
            self.positive_tabindex.append(attrs.get("id") or tag)
        if tag == "img":
            self.images.append(attrs)
            alt = attrs.get("alt")
            if alt:
                for node in self.stack:
                    node["text"].append(" " + alt + " ")
        node = {"tag": tag, "attrs": attrs, "text": [],
                "in_label": any(n["tag"] == "label"
                                for n in self.stack),
                "label_text": None}
        if node["in_label"]:
            for parent in reversed(self.stack):
                if parent["tag"] == "label":
                    node["label_node"] = parent
                    break
        if tag in _VOID:
            self._record(node)
        else:
            self.stack.append(node)

    def handle_data(self, data):
        for node in self.stack:
            node["text"].append(data)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                node = self.stack.pop(i)
                del self.stack[i:]
                self._record(node)
                if tag == "a" and node["attrs"].get("href") == "#main" \
                        and node.get("inner_text"):
                    self.skip_link = True
                return


def screen_reader_audit_web(err):
    html_path = WEB_DIR / "index.html"
    try:
        html = html_path.read_text(encoding="utf-8")
    except OSError:
        raise err("yourcut/web/index.html introuvable")
    parser = _AuditParser()
    parser.feed(html)
    parser.close()
    while parser.stack:
        parser._record(parser.stack.pop())
    issues = []
    named = 0
    for node in parser.controls:
        attrs = node["attrs"]
        name = (attrs.get("aria-label") or "").strip()
        if not name and attrs.get("aria-labelledby"):
            name = " ".join(parser.ids_text.get(ref, "")
                            for ref in
                            attrs["aria-labelledby"].split()).strip()
        if not name and attrs.get("id") in parser.labels_for:
            name = parser.labels_for[attrs["id"]]
        if not name and node.get("label_node") is not None:
            name = " ".join("".join(
                node["label_node"]["text"]).split())
        if not name:
            name = node.get("inner_text") or ""
        if not name and node["tag"] == "input" and attrs.get(
                "type") in ("submit", "button", "reset"):
            name = attrs.get("value") or ""
        if name:
            named += 1
        else:
            issues.append({
                "id": attrs.get("id") or node["tag"],
                "tag": node["tag"],
                "issue": "nom_accessible_manquant",
                "placeholder_only": bool(attrs.get("placeholder")),
                "title_only": bool(attrs.get("title"))})
    for attrs in parser.images:
        if "alt" not in attrs:
            issues.append({"id": attrs.get("src") or "img",
                           "tag": "img", "issue": "alt_manquant"})
    jumps = [f"h{a}->h{b}" for a, b in zip(parser.headings,
                                            parser.headings[1:])
             if b > a + 1]
    return {
        "ui_operation": "screen_reader_audit_web",
        "feature_id": 1082,
        "source": "yourcut/web/index.html",
        "lang": parser.lang,
        "skip_link": parser.skip_link,
        "landmarks": parser.landmarks,
        "headings_total": len(parser.headings),
        "heading_jumps": jumps,
        "aria_live_regions": parser.aria_live,
        "controls_total": len(parser.controls),
        "controls_named": named,
        "controls_unnamed": len(parser.controls) - named,
        "images_total": len(parser.images),
        "duplicate_ids": parser.duplicate_ids,
        "positive_tabindex": parser.positive_tabindex,
        "issues": issues,
        "ok": not issues and bool(parser.lang)
        and parser.skip_link and not parser.duplicate_ids
        and not parser.positive_tabindex,
        "dynamic_js_controls_audited": False,
        "real_screen_reader_tested": False,
        "note_fr": "Audit structurel mesuré sur le HTML livré "
                   "(noms calculés, aucun texte supposé) ; aucun "
                   "lecteur d'écran réel (NVDA/VoiceOver/TalkBack) "
                   "testé, contrôles générés en JS non audités."}


def apply(ui, op, a, err, check_id, audit):
    """Retourne (résultat, muté) ou None si op hors lot."""
    if op not in OPS:
        return None
    sec = ui["security"]
    sec.setdefault("secret_refs", {})
    sec.setdefault("rights", {})
    ui["a11y"].setdefault("high_contrast", False)
    ui["a11y"].setdefault("text_scale", 1.0)

    if op in ("secret_reference_set", "secret_reference_rotate",
              "secret_reference_revoke", "secret_reference_list",
              "secret_reference_check"):
        if op == "secret_reference_list":
            secrets = [_public_secret(sec["secret_refs"][k])
                       for k in sorted(sec["secret_refs"])]
            return {"ui_operation": op, "feature_id": 1071,
                    "secrets": secrets, "total": len(secrets),
                    "value_stored": False}, False
        secret_id = check_id(a.get("secret_id"), "secret_id")
        existing = sec["secret_refs"].get(secret_id)
        if op == "secret_reference_check":
            # 1071 wave6 : présence sans jamais lire/renvoyer la
            # valeur. env: seul le nom est testé dans os.environ
            # (``in`` ne récupère pas la valeur) ; vault/keyring
            # ne sont pas contactés (present=null, honnête).
            if existing is None:
                raise err(f"secret inconnu : {secret_id}")
            if existing["revoked"]:
                present, reason = False, "revoked"
            elif existing["storage"] == "env":
                present = existing["reference"][4:] in os.environ
                reason = "env_present" if present else "env_absent"
            else:
                present, reason = None, "coffre_non_contacte"
            return {"ui_operation": op, "feature_id": 1071,
                    "secret_id": secret_id,
                    "storage": existing["storage"],
                    "version": existing["version"],
                    "present": present, "reason": reason,
                    "value_read": False, "value_stored": False,
                    "vault_contacted": False}, False
        if op == "secret_reference_revoke":
            if existing is None:
                raise err(f"secret inconnu : {secret_id}")
            existing["revoked"] = True
            existing["revoked_at"] = int(time.time())
            audit(ui, secret_id, "mcp", "secret_reference_revoke")
            return {"ui_operation": op, "feature_id": 1071,
                    "secret": _public_secret(existing)}, True
        reference = _check_reference(a.get("reference"), err)
        if op == "secret_reference_set":
            if existing is not None and not existing["revoked"]:
                raise err(f"secret déjà enregistré : {secret_id} "
                          "(utiliser secret_reference_rotate)")
            version = (existing["version"] + 1) if existing else 1
            entry = {"secret_id": secret_id, "reference": reference,
                     "storage": _storage(reference),
                     "version": version, "revoked": False,
                     "value_stored": False,
                     "updated_at": int(time.time())}
            sec["secret_refs"][secret_id] = entry
            audit(ui, secret_id, "mcp", "secret_reference_set")
            return {"ui_operation": op, "feature_id": 1071,
                    "secret": _public_secret(entry)}, True
        # rotate
        if existing is None:
            raise err(f"secret inconnu : {secret_id}")
        if existing["revoked"]:
            raise err(f"secret révoqué, rotation refusée : "
                      f"{secret_id} (réenregistrer une référence)")
        existing.update(reference=reference,
                        storage=_storage(reference),
                        version=existing["version"] + 1,
                        updated_at=int(time.time()))
        audit(ui, secret_id, "mcp", "secret_reference_rotate")
        return {"ui_operation": op, "feature_id": 1071,
                "secret": _public_secret(existing),
                "previous_reference_revoked": True}, True

    if op == "asset_rights_export_check":
        # 1080 wave6 : verdict d'export groupé + manifeste
        # d'attributions prêt à joindre à l'export ; un asset
        # inconnu ou non commercial bloque l'export commercial.
        use = a.get("use")
        if use not in ("commercial", "noncommercial"):
            raise err("use : commercial|noncommercial")
        asset_ids = a.get("asset_ids")
        if not isinstance(asset_ids, list) or not asset_ids \
                or len(asset_ids) > 100:
            raise err("asset_ids : liste 1..100")
        verdicts, attributions, blocked = [], [], []
        for raw_id in asset_ids:
            asset_id = check_id(raw_id, "asset_id")
            entry = sec["rights"].get(asset_id)
            if entry is None or entry["license"] == "unknown":
                verdicts.append({"asset_id": asset_id,
                                 "allowed": False,
                                 "reason": "droits_inconnus"})
                blocked.append(asset_id)
                continue
            allowed = entry["commercial_allowed"] \
                or use == "noncommercial"
            verdicts.append({
                "asset_id": asset_id, "allowed": allowed,
                "license": entry["license"],
                "reason": "ok" if allowed
                else "licence_non_commerciale"})
            if not allowed:
                blocked.append(asset_id)
            if entry["attribution_required"]:
                attributions.append(
                    f"« {asset_id} » — "
                    f"{mask_secret_text(entry['attribution'])} "
                    f"({entry['license']})")
        return {"ui_operation": op, "feature_id": 1080,
                "use": use, "export_allowed": not blocked,
                "blocked_asset_ids": blocked,
                "verdicts": verdicts,
                "attribution_manifest": attributions,
                "legal_advice": False}, False

    if op in ("asset_rights_set", "asset_rights_check"):
        asset_id = check_id(a.get("asset_id"), "asset_id")
        if op == "asset_rights_set":
            license_id = a.get("license")
            if license_id not in LICENSES:
                raise err(f"license hors {sorted(LICENSES)}")
            attribution = a.get("attribution")
            if attribution is not None and (
                    not isinstance(attribution, str)
                    or len(attribution) > 300):
                raise err("attribution : texte <= 300 caractères")
            source = a.get("source")
            if source is not None and (
                    not isinstance(source, str)
                    or len(source) > 300):
                raise err("source : texte <= 300 caractères")
            commercial, needs_attr = LICENSES[license_id]
            if contains_raw_secret(attribution) \
                    or contains_raw_secret(source):
                raise err("valeur de secret refusée dans "
                          "attribution/source (1071 : jamais en "
                          "clair)")
            if needs_attr and not (attribution or "").strip():
                raise err("attribution requise pour cette licence")
            entry = {"asset_id": asset_id, "license": license_id,
                     "attribution": attribution, "source": source,
                     "commercial_allowed": commercial,
                     "attribution_required": needs_attr,
                     "updated_at": int(time.time())}
            sec["rights"][asset_id] = entry
            audit(ui, asset_id, "mcp", "asset_rights_set")
            return {"ui_operation": op, "feature_id": 1080,
                    "rights": _public_rights(entry)}, True
        use = a.get("use")
        if use not in ("commercial", "noncommercial"):
            raise err("use : commercial|noncommercial")
        entry = sec["rights"].get(asset_id)
        if entry is None or entry["license"] == "unknown":
            return {"ui_operation": op, "feature_id": 1080,
                    "asset_id": asset_id, "use": use,
                    "allowed": False, "reason": "droits_inconnus",
                    "attribution_required": False,
                    "attribution_text": None}, False
        allowed = entry["commercial_allowed"] \
            or use == "noncommercial"
        text = None
        if entry["attribution_required"]:
            text = (f"« {asset_id} » — "
                    f"{mask_secret_text(entry['attribution'])} "
                    f"({entry['license']})")
        return {"ui_operation": op, "feature_id": 1080,
                "asset_id": asset_id, "use": use,
                "allowed": allowed,
                "reason": "ok" if allowed
                else "licence_non_commerciale",
                "license": entry["license"],
                "attribution_required":
                    entry["attribution_required"],
                "attribution_text": text}, False

    if op == "screen_reader_audit_web":
        return screen_reader_audit_web(err), False

    if op == "contrast_check":
        pairs = a.get("pairs")
        if not isinstance(pairs, list) or not pairs \
                or len(pairs) > 100:
            raise err("pairs [{id,foreground,background}] (1..100)")
        results = [_pair_result(p, err) for p in pairs]
        return {"ui_operation": op, "feature_id": 1083,
                "results": results,
                "ok": all(r["aa"] for r in results),
                "standard": "WCAG 2.x AA 4.5:1 (3:1 grand texte), "
                            "AAA 7:1 (4.5:1 grand texte)"}, False

    if op == "high_contrast_set":
        if not isinstance(a.get("enabled"), bool):
            raise err("enabled : booléen requis")
        ui["a11y"]["high_contrast"] = a["enabled"]
        # 1083 wave6 : palette relue dans le vrai styles.css
        # livré (plus seulement la constante), ratios mesurés.
        css_pairs, css_media = css_high_contrast_pairs(err)
        results = [_pair_result(p, err) for p in css_pairs]
        return {"ui_operation": op, "feature_id": 1083,
                "a11y": ui["a11y"], "palette": results,
                "palette_source": "yourcut/web/styles.css "
                                  ':root[data-contrast="high"]',
                "min_ratio": min(r["ratio"] for r in results),
                "css_media": ["prefers-contrast", "forced-colors"],
                "css_media_measured": css_media,
                "real_browser_tested": False}, True

    if op == "text_scale_set":
        scale = a.get("scale")
        if not isinstance(scale, (int, float)) \
                or isinstance(scale, bool) \
                or not 0.85 <= scale <= 2.0:
            raise err("scale : nombre 0.85..2.0 requis")
        ui["a11y"]["text_scale"] = float(scale)
        return {"ui_operation": op, "feature_id": 1084,
                "a11y": ui["a11y"],
                "font_px": round(16 * float(scale), 2),
                "css_variable": "--yc-text-scale",
                "real_browser_tested": False}, True

    return None  # pragma: no cover
