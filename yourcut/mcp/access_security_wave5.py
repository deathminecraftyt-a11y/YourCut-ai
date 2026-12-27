"""Lot wave5 access1071 (2026-12-27) — IDs 1071, 1080, 1083, 1084.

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
import re
import time

SECRET_REF = re.compile(
    r"^(vault|keyring)://[A-Za-z0-9][A-Za-z0-9_.\-/]{0,127}$"
    r"|^env:[A-Z][A-Z0-9_]{0,63}$")
_RAW_HINTS = ("sk-", "ghp_", "gho_", "xoxb-", "-----begin",
              "bearer ", "password", "motdepasse")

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
    "asset_rights_set": {"asset_id", "license", "attribution",
                         "source"},
    "asset_rights_check": {"asset_id", "use"},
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
    lowered = reference.lower()
    if any(hint in lowered for hint in _RAW_HINTS) \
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
              "secret_reference_revoke", "secret_reference_list"):
        if op == "secret_reference_list":
            secrets = [sec["secret_refs"][k]
                       for k in sorted(sec["secret_refs"])]
            return {"ui_operation": op, "feature_id": 1071,
                    "secrets": secrets, "total": len(secrets),
                    "value_stored": False}, False
        secret_id = check_id(a.get("secret_id"), "secret_id")
        existing = sec["secret_refs"].get(secret_id)
        if op == "secret_reference_revoke":
            if existing is None:
                raise err(f"secret inconnu : {secret_id}")
            existing["revoked"] = True
            existing["revoked_at"] = int(time.time())
            audit(ui, secret_id, "mcp", "secret_reference_revoke")
            return {"ui_operation": op, "feature_id": 1071,
                    "secret": existing}, True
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
                    "secret": entry}, True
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
                "secret": existing,
                "previous_reference_revoked": True}, True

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
                    "rights": entry}, True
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
            text = (f"« {asset_id} » — {entry['attribution']} "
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
        results = [_pair_result(p, err)
                   for p in HIGH_CONTRAST_PAIRS]
        return {"ui_operation": op, "feature_id": 1083,
                "a11y": ui["a11y"], "palette": results,
                "min_ratio": min(r["ratio"] for r in results),
                "css_media": ["prefers-contrast", "forced-colors"],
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
