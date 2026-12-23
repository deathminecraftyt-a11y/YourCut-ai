"""Registre de preuve de licence par asset (ressources corrigées §2).

À l'import d'un asset externe (clip/musique/SFX), la preuve conservée
dans le projet est : source, URL de la page source, auteur, licence
exacte, crédit à publier, date d'obtention et hash SHA-256 du fichier
(le hash vit sur l'asset ; il est joint à l'export de preuve).

Deux sorties dérivées, jamais recopiées à la main :

- :func:`credits_block` — bloc crédits prêt à coller dans la
  description de publication (crédit exact quand la source l'exige,
  ex. Uppbeat/NCS/CC BY ; rien pour les licences sans attribution
  sauf crédit fourni volontairement) ;
- :func:`proof_export` / :func:`proof_markdown` — dossier de preuve
  exportable pour contester une réclamation Content ID : par asset,
  source, URL, auteur, licence, crédit publié, dates et hash.

Validation fail-closed : URL https sans identifiants, textes bornés
sans caractères de contrôle, date ISO. Les licences à risque pour un
usage monétisé/modifié (NC, ND, SA, « Restricted ») ne sont pas
refusées ici — l'import d'un fichier de l'utilisateur reste possible —
mais elles sont signalées par :func:`risk_flags` dans la preuve et le
bloc crédits, jamais présentées comme « sans risque ».
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from urllib.parse import urlparse

from yourcut.core.terminal_text import has_terminal_controls

__all__ = [
    "RightsError", "validate_rights", "risk_flags", "credits_block",
    "proof_export", "proof_markdown", "RIGHTS_FIELDS",
]

RIGHTS_FIELDS = ("source", "source_url", "author", "licence",
                 "licence_url", "credit", "attribution_required",
                 "retrieved_at")
_LIMITS = {"source": 120, "author": 200, "licence": 200,
           "credit": 1000, "source_url": 2048, "licence_url": 2048}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class RightsError(ValueError):
    """Preuve de licence invalide : ``code`` stable, message FR."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _clean_text(field: str, value, *, required: bool) -> str | None:
    if value is None:
        if required:
            raise RightsError("rights_incomplete",
                              f"preuve de licence : {field} requis")
        return None
    if not isinstance(value, str):
        raise RightsError("rights_invalid",
                          f"preuve de licence : {field} texte requis")
    text = " ".join(value.split())
    if not text:
        if required:
            raise RightsError("rights_incomplete",
                              f"preuve de licence : {field} requis")
        return None
    if len(text) > _LIMITS[field] or has_terminal_controls(value):
        raise RightsError("rights_invalid",
                          f"preuve de licence : {field} invalide")
    return text


def _clean_url(field: str, value, *, required: bool) -> str | None:
    text = _clean_text(field, value, required=required)
    if text is None:
        return None
    parsed = urlparse(text)
    # https seulement, hôte réel, aucun identifiant embarqué : l'URL de
    # preuve ne doit ni fuiter un secret ni pointer en local.
    if parsed.scheme != "https" or not parsed.hostname \
            or parsed.username or parsed.password \
            or parsed.hostname in ("localhost",) \
            or "." not in parsed.hostname:
        raise RightsError(
            "rights_invalid",
            f"preuve de licence : {field} URL https publique requise")
    return text


def _clean_date(value) -> str:
    if value is None:
        return date.today().isoformat()
    if not isinstance(value, str):
        raise RightsError("rights_invalid",
                          "preuve de licence : retrieved_at date ISO requise")
    text = value.strip()
    try:
        parsed = date.fromisoformat(text[:10])
    except ValueError:
        raise RightsError(
            "rights_invalid",
            "preuve de licence : retrieved_at date ISO requise") from None
    if parsed > date.today():
        raise RightsError("rights_invalid",
                          "preuve de licence : retrieved_at dans le futur")
    return parsed.isoformat()


def validate_rights(rights) -> dict:
    """Normalise une preuve de licence ou lève :class:`RightsError`.

    Requis : ``source``, ``source_url``, ``author``, ``licence``.
    ``credit`` devient requis si ``attribution_required`` est vrai
    (crédit exact imposé par la licence, ex. Uppbeat/NCS/CC BY) ;
    ``retrieved_at`` vaut aujourd'hui par défaut.
    """
    if not isinstance(rights, dict):
        raise RightsError("rights_invalid",
                          "preuve de licence : objet requis")
    unknown = set(rights) - set(RIGHTS_FIELDS)
    if unknown:
        raise RightsError(
            "rights_invalid",
            "preuve de licence : champs inconnus "
            + ", ".join(sorted(unknown)))
    attribution = rights.get("attribution_required", False)
    if not isinstance(attribution, bool):
        raise RightsError(
            "rights_invalid",
            "preuve de licence : attribution_required booléen requis")
    clean = {
        "source": _clean_text("source", rights.get("source"),
                              required=True),
        "source_url": _clean_url("source_url", rights.get("source_url"),
                                 required=True),
        "author": _clean_text("author", rights.get("author"),
                              required=True),
        "licence": _clean_text("licence", rights.get("licence"),
                               required=True),
        "licence_url": _clean_url("licence_url",
                                  rights.get("licence_url"),
                                  required=False),
        "credit": _clean_text("credit", rights.get("credit"),
                              required=attribution),
        "attribution_required": attribution,
        "retrieved_at": _clean_date(rights.get("retrieved_at")),
    }
    return {k: v for k, v in clean.items() if v is not None}


def risk_flags(rights: dict) -> list[str]:
    """Risques licence pour usage monétisé/modifié (informatif)."""
    licence = (rights.get("licence") or "").upper()
    flags = []
    if re.search(r"\bNC\b|NON[- ]?COMMERCIAL|NON[- ]?COMMERCIALE", licence):
        flags.append("non_commercial")
    if re.search(r"\bND\b|NO[- ]?DERIV", licence):
        flags.append("no_derivatives")
    if re.search(r"\bSA\b|SHARE[- ]?ALIKE", licence):
        flags.append("share_alike")
    if "RESTRICTED" in licence:
        flags.append("restricted")
    if rights.get("attribution_required") and not rights.get("credit"):
        flags.append("attribution_missing")
    return flags


def _credit_line(entry: dict) -> str | None:
    rights = entry.get("rights") or {}
    if not rights:
        return None
    if rights.get("credit"):
        return rights["credit"]
    if rights.get("attribution_required"):
        # Attribution exigée sans crédit exact fourni : ligne générée
        # depuis la preuve (ne devrait pas arriver, validate_rights
        # exige le crédit ; les anciens bundles peuvent l'imposer).
        title = entry.get("display_name") or entry.get("id") or "Asset"
        return (f"{title} — {rights.get('author', '?')} "
                f"({rights.get('licence', '?')}) "
                f"{rights.get('source_url', '')}").strip()
    return None


def credits_block(entries) -> str:
    """Bloc crédits de description depuis les assets du projet.

    ``entries`` : dicts asset (bundle ou registre) portant ``rights``.
    Lignes dédupliquées, ordre d'import conservé. Chaîne vide si
    aucune attribution n'est due — jamais un bloc inventé.
    """
    lines: list[str] = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        line = _credit_line(entry)
        if line and line not in lines:
            lines.append(line)
    if not lines:
        return ""
    return "Crédits / Credits:\n" + "\n".join(lines)


def proof_export(project_id: str, entries, *,
                 exported_at: str | None = None) -> dict:
    """Dossier de preuve Content ID (dict sérialisable).

    Un asset sans preuve complète est listé avec ``proof_complete``
    faux et ses champs manquants : l'export ne maquille jamais un
    trou en preuve.
    """
    assets = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        rights = entry.get("rights") or {}
        sha = str(entry.get("sha256") or "").removeprefix("sha256:")
        missing = [f for f in ("source", "source_url", "author",
                               "licence", "retrieved_at")
                   if not rights.get(f)]
        if not _SHA256_RE.match(sha):
            missing.append("sha256")
        assets.append({
            "asset_id": entry.get("id") or entry.get("asset_id"),
            "display_name": entry.get("display_name"),
            "kind": entry.get("kind"),
            "sha256": sha or None,
            "source": rights.get("source"),
            "source_url": rights.get("source_url"),
            "author": rights.get("author"),
            "licence": rights.get("licence") or rights.get("license"),
            "licence_url": rights.get("licence_url"),
            "credit": rights.get("credit"),
            "attribution_required": bool(
                rights.get("attribution_required")),
            "retrieved_at": rights.get("retrieved_at"),
            "imported_at": rights.get("imported_at")
                           or entry.get("imported_at"),
            "risk_flags": risk_flags(rights),
            "proof_complete": not missing,
            "missing": missing,
        })
    return {
        "format": "yourcut.rights-proof",
        "version": 1,
        "project_id": project_id,
        "exported_at": exported_at or datetime.now(
            timezone.utc).isoformat(),
        "credits_block": credits_block(entries),
        "assets": assets,
    }


def proof_markdown(proof: dict) -> str:
    """Rendu texte du dossier de preuve, prêt à joindre/coller."""
    lines = [
        "# Preuve de licence par asset — contestation Content ID",
        "",
        f"Projet : {proof.get('project_id')} · "
        f"Exporté le : {proof.get('exported_at')}",
        "",
        "Chaque asset ci-dessous a été obtenu depuis la source indiquée, "
        "sous la licence indiquée, à la date indiquée. Le hash SHA-256 "
        "identifie le fichier exact importé dans le projet.",
    ]
    for asset in proof.get("assets") or []:
        lines += ["", f"## {asset.get('display_name') or asset.get('asset_id')}",
                  f"- Asset : {asset.get('asset_id')} ({asset.get('kind')})",
                  f"- SHA-256 : {asset.get('sha256')}",
                  f"- Source : {asset.get('source')}",
                  f"- URL source : {asset.get('source_url')}",
                  f"- Auteur : {asset.get('author')}",
                  f"- Licence : {asset.get('licence')}"]
        if asset.get("licence_url"):
            lines.append(f"- URL licence : {asset['licence_url']}")
        lines += [f"- Obtenu le : {asset.get('retrieved_at')}",
                  f"- Importé le : {asset.get('imported_at')}"]
        if asset.get("credit"):
            lines.append(f"- Crédit publié : {asset['credit']}")
        if asset.get("risk_flags"):
            lines.append("- Alertes licence : "
                         + ", ".join(asset["risk_flags"]))
        if not asset.get("proof_complete"):
            lines.append("- Preuve INCOMPLÈTE, manquant : "
                         + ", ".join(asset.get("missing") or []))
    if proof.get("credits_block"):
        lines += ["", "## Bloc crédits de description", "",
                  proof["credits_block"]]
    return "\n".join(lines) + "\n"
