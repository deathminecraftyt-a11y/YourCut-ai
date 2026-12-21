"""Prototype — parser de réponse de décisions copiable (logique pure).

Parse la réponse attendue par ``docs/catalogue/message-gel-nlox.md`` :

    P0-1 A, P0-7 A, P0-9 A, G-oui

Périmètre fermé, exactement quatre décisions :

- ``P0-1`` sauvegarde du travail local : ``A`` ou ``B`` ;
- ``P0-7`` registre canonique + gel des noms + compteur : ``A`` ou ``B`` ;
- ``P0-9`` honnêteté du compteur IA (dépend de P0-7) : ``A`` ou ``B`` ;
- ``G`` gel conservatoire : ``oui`` ou ``non``.

Principes (fail-closed, aucune décision inventée) :

1. **Rien n'est deviné.** Une décision absente reste ``missing`` ; un
   report explicite (« décisions plus tard ») reste ``deferred`` ; ni
   l'un ni l'autre n'est converti en choix, pas même en recommandation A.
2. **L'ambigu est refusé en bloc.** « oui aux A » (dont le périmètre
   varie selon le document source : 3 décisions + G, 5 décisions, ou
   20), « oui » seul, une négation, une condition, un « ou », un point
   d'interrogation, un placeholder ``_``, une option inconnue, un
   identifiant hors périmètre (``P0-2``, ``P0-10``, lot ``G1``…) ou deux
   valeurs contradictoires pour la même décision refusent **toute** la
   réponse : aucune décision partielle n'est exposée comme utilisable.
3. **Parser n'est pas autoriser.** Le résultat enregistre des choix ;
   il ne vaut ni ordre d'exécution (commit/push P0-1, enregistrement
   d'outils, MCP), ni preuve d'identité de l'émetteur.
   ``evaluate_gate`` retourne donc toujours
   ``execution_authorized=False``.

Aucun I/O, aucun import produit, aucun câblage : simulation de logique
pure, comme les autres prototypes ``yourcut/catalogue/*_sim``.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass

DECISION_GATE_SIM_VERSION = "decision-gate-sim/1"

#: Ordre canonique (ordre d'exécution des sources : P0-1 → P0-7 → P0-9,
#: puis le gel G qui encadre l'attente).
DECISION_ORDER: tuple[str, ...] = ("P0-1", "P0-7", "P0-9", "G")

#: Options admises par décision. Toute autre lettre est refusée, jamais
#: ramenée à l'option la plus proche.
DECISION_OPTIONS: dict[str, tuple[str, ...]] = {
    "P0-1": ("A", "B"),
    "P0-7": ("A", "B"),
    "P0-9": ("A", "B"),
    "G": ("oui", "non"),
}

#: Dépendances d'application (pas d'écriture) : P0-9 dépend de P0-7
#: (``decisions-nlox-v3.md``). Une décision P0-9 enregistrée sans P0-7
#: est conservée telle quelle mais signalée non applicable.
DECISION_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "P0-9": ("P0-7",),
}

MAX_INPUT_CHARS = 4_000

_DASH = r"[-‐‑‒–—―]"
# Mention « décision-like » large : sert à détecter aussi les formes
# malformées/hors périmètre au lieu de les ignorer silencieusement.
_P_MENTION_RE = re.compile(
    rf"\bP(\d+)\s*{_DASH}\s*(\d+)", re.IGNORECASE
)
_P_TOKEN_RE = re.compile(
    rf"\bP0\s*{_DASH}\s*(1|7|9)(?!\d)(?:\s*(=|:|{_DASH})\s*|\s+)?([ABab])"
    r"(?![A-Za-zÀ-ÿ])",
    re.IGNORECASE,
)
_G_TOKEN_RE = re.compile(
    rf"(?<![A-Za-zÀ-ÿ0-9])G\s*(?:=|:|{_DASH})?\s*(oui|non)"
    r"(?![A-Za-zÀ-ÿ])",
    re.IGNORECASE,
)
_G_LOT_RE = re.compile(r"(?<![A-Za-zÀ-ÿ0-9])G\d", re.IGNORECASE)
_G_BARE_RE = re.compile(rf"(?<![A-Za-zÀ-ÿ0-9])G(?![A-Za-zÀ-ÿ0-9])"
                        rf"(?!\s*(?:=|:|{_DASH})?\s*(?:oui|non)"
                        r"(?![A-Za-zÀ-ÿ]))", re.IGNORECASE)

# Formulations globales dont le périmètre n'est pas écrit dans la
# réponse : refusées plutôt qu'interprétées (voir docstring, point 2).
_GLOBAL_YES_RES = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\boui\s+aux\s+A\b",
    r"\btout\s+en\s+A\b",
    r"\bA\s+partout\b",
    r"\btoutes?\s+les\s+recommandations\b",
    r"\b(?:oui|ok|d['’]accord)\s+pour\s+tout\b",
    r"\bje\s+valide\s+tout\b",
))
_BARE_YES = frozenset({
    "oui", "ok", "d'accord", "d’accord", "vas-y", "go", "validé",
    "valide", "parfait", "oui merci",
})
_DEFERRAL_RES = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\bd[ée]cisions?\s+plus\s+tard\b",
    r"\bje\s+r[ée]fl[ée]chis\b",
    r"\b[àa]\s+r[ée]fl[ée]chir\b",
    r"\bje\s+reporte\b",
    r"\bdiff[ée]r[ée]\b",
))
# Marqueurs qui rendent une réponse copiable ambiguë. Volontairement
# stricts : le format attendu est une ligne copiable, pas de la prose
# négative ou conditionnelle (limite documentée).
_AMBIGUITY_RES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (code, re.compile(p, re.IGNORECASE)) for code, p in (
        ("ambiguous_question", r"\?"),
        # « A ou B », « A/B », « A et B » : alternative non tranchée.
        ("ambiguous_alternative",
         r"(?:\bou\b|/|\bet\s+(?-i:[AB])(?![A-Za-zÀ-ÿ]))"),
        ("ambiguous_conditional",
         r"\b(?:si|à\s+condition|sauf|seulement\s+si|quand)\b"),
        ("ambiguous_uncertainty",
         r"\b(?:peut[-\s]être|pas\s+sûr|je\s+sais\s+pas|hésite|"
         r"à\s+voir|on\s+verra)\b"),
        # « non » libre (hors jeton G-non masqué) : négation non rattachée.
        ("ambiguous_negation",
         r"\b(?:pas|jamais|non|refuse|refusé|contre)\b"),
    )
)


@dataclass(frozen=True)
class ParseError:
    """Refus typé : code stable + détail lisible + fragment fautif."""

    code: str
    detail: str
    fragment: str = ""


@dataclass(frozen=True)
class DecisionEntry:
    decision_id: str
    choice: str  # "A"/"B" pour P0-*, "oui"/"non" pour G
    raw: str     # fragment exact lu dans la réponse


@dataclass(frozen=True)
class ParseResult:
    """Résultat du parsing. ``status`` ∈ complete/partial/deferred/refused.

    Si ``status == "refused"``, ``decisions`` est vide : on n'expose
    aucune décision partielle d'une réponse ambiguë ou contradictoire.
    """

    status: str
    decisions: tuple[DecisionEntry, ...]
    missing: tuple[str, ...]
    deferred: tuple[str, ...]
    errors: tuple[ParseError, ...]
    warnings: tuple[str, ...]
    input_sha256: str

    @property
    def choices(self) -> dict[str, str]:
        return {d.decision_id: d.choice for d in self.decisions}


@dataclass(frozen=True)
class GateSummary:
    """Lecture « porte » d'un résultat parsé, sans aucun effet.

    ``execution_authorized`` est toujours ``False`` : ce prototype
    enregistre des choix, il n'autorise ni commit/push, ni
    enregistrement d'outil, ni branchement MCP.
    """

    decisions_complete: bool
    freeze_active: bool | None  # True G-oui, False G-non, None non tranché
    blockers: tuple[str, ...]
    replan_required: tuple[str, ...]
    execution_authorized: bool = False


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u00a0", " ").replace("\u202f", " ")
    # Retire les clôtures de bloc de code (copie depuis un message).
    lines = [ln for ln in text.splitlines()
             if not ln.strip().startswith("```")]
    return "\n".join(lines).strip()


def _refused(errors: list[ParseError], sha: str,
             warnings: tuple[str, ...] = ()) -> ParseResult:
    return ParseResult(
        status="refused", decisions=(), missing=DECISION_ORDER,
        deferred=(), errors=tuple(errors), warnings=warnings,
        input_sha256=sha,
    )


def parse_decision_reply(text: str) -> ParseResult:
    """Parse une réponse copiable. Ne devine jamais un choix absent.

    Lève ``TypeError`` si ``text`` n'est pas une chaîne ; tout le reste
    (vide, trop long, ambigu, contradictoire…) est un refus typé.
    """
    if not isinstance(text, str):
        raise TypeError(
            f"text doit être une chaîne, pas {type(text).__name__}")
    normalized = _normalize(text)
    sha = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    errors: list[ParseError] = []
    warnings: list[str] = []

    if not normalized:
        return _refused([ParseError("empty_input", "réponse vide")], sha)
    if len(normalized) > MAX_INPUT_CHARS:
        return _refused([ParseError(
            "input_too_long",
            f"{len(normalized)} caractères > {MAX_INPUT_CHARS} : "
            "coller la ligne copiable seule, pas le document")], sha)
    if normalized.casefold().strip(" .!") in _BARE_YES:
        return _refused([ParseError(
            "ambiguous_bare_yes",
            "un « oui » seul ne dit pas à quelles décisions il répond",
            normalized)], sha)
    for pattern in _GLOBAL_YES_RES:
        match = pattern.search(normalized)
        if match:
            errors.append(ParseError(
                "ambiguous_scope",
                "formulation globale refusée : son périmètre varie selon "
                "le document (3 décisions + G, 5, ou 20) ; répondre avec "
                "la ligne copiable explicite",
                match.group(0)))
            break

    # --- Jetons P0-* : chaque mention doit être un jeton valide. ---
    found: dict[str, list[DecisionEntry]] = {}
    token_spans: list[tuple[int, int]] = []
    for token in _P_TOKEN_RE.finditer(normalized):
        # Lettre minuscule sans séparateur explicite (=, :, -) refusée :
        # « P0-1 a été décidé » contient le verbe « a », pas un choix.
        # La mention sera signalée malformée ci-dessous.
        if token.group(3).islower() and token.group(2) is None:
            continue
        decision_id = f"P0-{token.group(1)}"
        entry = DecisionEntry(decision_id, token.group(3).upper(),
                              token.group(0))
        found.setdefault(decision_id, []).append(entry)
        token_spans.append(token.span())
    for mention in _P_MENTION_RE.finditer(normalized):
        decision_id = f"P{mention.group(1)}-{mention.group(2)}"
        if decision_id not in DECISION_OPTIONS:
            errors.append(ParseError(
                "unknown_decision",
                f"{decision_id} hors périmètre de cette porte "
                f"({', '.join(DECISION_ORDER)}) : non ignoré, car la "
                "réponse vise peut-être un autre périmètre",
                mention.group(0)))
        elif not any(start <= mention.start() < end
                     for start, end in token_spans):
            tail = normalized[mention.end():mention.end() + 8]
            if "_" in tail.split(",")[0].split(";")[0]:
                code, detail = (
                    "placeholder_not_filled",
                    f"{decision_id} : placeholder « _ » non remplacé")
            else:
                code, detail = (
                    "malformed_decision",
                    f"{decision_id} sans option A/B lisible "
                    "(lettre absente, inconnue ou collée à un mot)")
            errors.append(ParseError(code, detail, mention.group(0)))

    # --- Jeton G : « G-oui » / « G-non », jamais un lot G0…G7. ---
    for lot in _G_LOT_RE.finditer(normalized):
        errors.append(ParseError(
            "unknown_decision",
            "un lot G0…G7 n'est pas la décision de gel « G »",
            normalized[lot.start():lot.start() + 2]))
    for token in _G_TOKEN_RE.finditer(normalized):
        entry = DecisionEntry("G", token.group(1).casefold(),
                              token.group(0))
        found.setdefault("G", []).append(entry)
        token_spans.append(token.span())
    for bare in _G_BARE_RE.finditer(normalized):
        # Un « G » déjà couvert par un jeton valide n'est pas orphelin.
        if any(start <= bare.start() < end for start, end in token_spans):
            continue
        errors.append(ParseError(
            "malformed_decision",
            "« G » sans « oui »/« non » lisible", bare.group(0)))

    # --- Doublons : identiques tolérés (avertissement), contradictoires
    # refusés en bloc. ---
    decisions: dict[str, DecisionEntry] = {}
    for decision_id in DECISION_ORDER:
        entries = found.get(decision_id, [])
        if not entries:
            continue
        choices = {e.choice for e in entries}
        if len(choices) > 1:
            errors.append(ParseError(
                "contradictory_decision",
                f"{decision_id} reçoit des choix contradictoires : "
                + ", ".join(sorted(choices)),
                " / ".join(e.raw for e in entries)))
        else:
            decisions[decision_id] = entries[0]
            if len(entries) > 1:
                warnings.append(
                    f"duplicate_identical:{decision_id} "
                    f"({len(entries)} occurrences identiques)")

    # --- Report explicite : incompatible avec des choix P0-* écrits
    # (on ne sait pas lesquels sont reportés). ---
    deferral = next((p.search(normalized) for p in _DEFERRAL_RES
                     if p.search(normalized)), None)
    deferred: tuple[str, ...] = ()
    if deferral is not None:
        p_choices = [d for d in decisions if d != "G"]
        if p_choices:
            errors.append(ParseError(
                "contradictory_deferral",
                "report explicite et choix P0-* dans la même réponse : "
                "impossible de savoir ce qui est reporté",
                deferral.group(0)))
        else:
            deferred = tuple(d for d in DECISION_ORDER
                             if d != "G" and d not in decisions)

    # --- Ambiguïtés de prose, jetons valides masqués (le « non » de
    # « G-non » n'est pas une négation libre). ---
    masked = list(normalized)
    for start, end in token_spans:
        masked[start:end] = " " * (end - start)
    masked_text = "".join(masked)
    for code, pattern in _AMBIGUITY_RES:
        match = pattern.search(masked_text)
        if match:
            errors.append(ParseError(
                code,
                "formulation ambiguë refusée : répondre avec la ligne "
                "copiable seule",
                match.group(0)))

    if errors:
        return _refused(errors, sha, tuple(warnings))
    if not decisions and not deferred:
        return _refused([ParseError(
            "no_decision_found",
            "aucune décision du périmètre "
            f"({', '.join(DECISION_ORDER)}) dans la réponse",
            normalized[:80])], sha, tuple(warnings))

    missing = tuple(d for d in DECISION_ORDER
                    if d not in decisions and d not in deferred)
    if not missing and not deferred:
        status = "complete"
    elif deferred and not missing:
        status = "deferred"
    else:
        status = "partial"
    return ParseResult(
        status=status,
        decisions=tuple(decisions[d] for d in DECISION_ORDER
                        if d in decisions),
        missing=missing, deferred=deferred, errors=(),
        warnings=tuple(warnings), input_sha256=sha,
    )


def evaluate_gate(result: ParseResult) -> GateSummary:
    """Dérive l'état de la porte, sans autoriser aucune exécution."""
    if result.status == "refused":
        codes = ", ".join(e.code for e in result.errors)
        return GateSummary(
            decisions_complete=False, freeze_active=None,
            blockers=(f"réponse refusée ({codes}) : aucune décision "
                      "enregistrée, redemander la ligne copiable",),
            replan_required=())
    choices = result.choices
    blockers: list[str] = []
    for decision_id in DECISION_ORDER:
        if decision_id in result.missing:
            blockers.append(f"{decision_id} non tranchée")
        elif decision_id in result.deferred:
            blockers.append(f"{decision_id} reportée explicitement")
    for decision_id, deps in DECISION_DEPENDENCIES.items():
        if decision_id in choices:
            for dep in deps:
                if dep not in choices:
                    blockers.append(
                        f"{decision_id} enregistrée mais non applicable "
                        f"avant {dep} (dépendance des sources)")
    freeze_active: bool | None = None
    if choices.get("G") == "oui":
        freeze_active = True
    elif choices.get("G") == "non":
        freeze_active = False
        blockers.append(
            "gel refusé (G-non) : préciser ce qui peut continuer "
            "malgré tout avant tout codage")
    # Règle des sources : tout choix non-A = replan du lot touché.
    replan = tuple(d for d in ("P0-1", "P0-7", "P0-9")
                   if choices.get(d) == "B")
    complete = result.status == "complete"
    if complete and freeze_active:
        blockers.append(
            "décisions complètes sous gel : l'exécution (P0-1 d'abord) "
            "attend un ordre explicite distinct de cette réponse")
    return GateSummary(
        decisions_complete=complete, freeze_active=freeze_active,
        blockers=tuple(blockers), replan_required=replan)


def format_copiable(result: ParseResult) -> str:
    """Régénère la ligne copiable ; ``_`` marque ce qui n'est pas tranché.

    Un ``_`` régénéré n'est pas une décision : re-parser cette ligne
    sera refusé (``placeholder_not_filled``) tant qu'il subsiste.
    """
    choices = result.choices
    parts = []
    for decision_id in DECISION_ORDER:
        choice = choices.get(decision_id)
        if decision_id == "G":
            parts.append(f"G-{choice}" if choice else "G-_")
        else:
            parts.append(f"{decision_id} {choice or '_'}")
    return ", ".join(parts)
