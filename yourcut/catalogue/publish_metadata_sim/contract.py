"""Prototype — contrat métadonnées de publication SEO IA SIMULÉ.

Logique pure, non câblée : prépare et contrôle un titre, une
description, des hashtags et des chapitres *déclaratifs* avant toute
publication réelle. Il n'existe ici aucune fonction de publication,
d'envoi, d'upload ni d'appel plateforme/réseau/fichier.

Principes :
1. Bornes internes déclarées (titre, description, hashtags,
   chapitres) — ce ne sont PAS les limites officielles d'une
   plateforme, qui restent à vérifier contre sa documentation/API.
2. Préparation seulement : une proposition conforme aboutit à
   ``PREVIEW_REQUIRED`` puis, après relecture humaine liée par
   empreinte au contenu exact, à ``APPROVED_FOR_MANUAL_USE``.
   ``auto_publish`` vaut toujours ``False`` ; demander une
   publication automatique est un refus, pas une option.
3. Anti-spam déterministe : bourrage de mots-clés, hashtags en
   double ou en excès, liens/mentions en excès, lignes dupliquées,
   tout-capitales, ponctuation/emoji en excès, caractères
   invisibles/bidi trompeurs.
4. Fail-closed : plateforme ou langue inconnue, droits non
   déclarés, contenu IA sans divulgation présente dans la
   description, contenu trompeur déclaré → refus (``BLOCKED``),
   jamais de préparation partielle.

Frontière erreurs / violations : modèle structurellement invalide
(types, booléen passé comme nombre, NaN/infini, durée hors bornes)
→ ``TypeError``/``ValueError``. Modèle valide mais non conforme →
``PublishMetadataReport(passed=False, status="BLOCKED", …)`` avec
violations triées de façon déterministe.

Le MCP reste la dernière étape ; rien ici ne le touche.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Optional

# --- Bornes internes du contrat (déclarées, pas des limites officielles) ---
MIN_TITLE_CHARS, MAX_TITLE_CHARS = 3, 100
TITLE_WARN_CHARS = 70
MAX_TITLE_WORDS = 20
MIN_DESCRIPTION_CHARS, MAX_DESCRIPTION_CHARS = 20, 3000
MIN_DESCRIPTION_WORDS = 5
DESCRIPTION_WARN_CHARS = 100
MIN_HASHTAGS, MAX_HASHTAGS = 1, 15
HASHTAG_WARN_COUNT = 10
MIN_HASHTAG_CHARS, MAX_HASHTAG_CHARS = 2, 30
MAX_HASHTAGS_TOTAL_CHARS = 200
MAX_CHAPTERS = 50
MIN_CHAPTERS_IF_PRESENT = 3
MIN_CHAPTER_GAP_SECONDS = 10.0
MIN_CHAPTER_TITLE_CHARS, MAX_CHAPTER_TITLE_CHARS = 2, 50
MIN_DURATION_SECONDS, MAX_DURATION_SECONDS = 5.0, 43200.0  # 5 s à 12 h
# Anti-spam
MAX_KEYWORD_REPEATS = 5          # occurrences d'un même mot de contenu
MAX_KEYWORD_RATIO = 0.12         # part d'un mot dans titre+description
MAX_URLS_IN_DESCRIPTION = 5
MAX_MENTIONS_IN_DESCRIPTION = 5
MAX_HASHTAGS_IN_TITLE = 3
MAX_HASHTAGS_IN_DESCRIPTION = 15
MAX_EMOJI_TOTAL = 10
ALL_CAPS_MIN_LETTERS = 10
ALL_CAPS_RATIO = 0.8

ALLOWED_PLATFORMS = frozenset({
    "generic", "youtube", "youtube_shorts", "tiktok", "instagram_reels",
})
ALLOWED_LANGUAGES = frozenset({
    "fr", "en", "es", "de", "it", "pt", "nl", "ar",
})

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_HASHTAG_RE = re.compile(r"^#?[^\W_][\w]*$", re.UNICODE)
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_MENTION_RE = re.compile(r"@[^\W_][\w.]*", re.UNICODE)
_HASHTAG_IN_TEXT_RE = re.compile(r"#[^\W_][\w]*", re.UNICODE)
_PUNCT_RUN_RE = re.compile(r"[!?]{4,}|\.{4,}")
# Contrôles bidi / invisibles pouvant tromper sur le texte affiché.
_DECEPTIVE_CHARS = frozenset(
    chr(c) for c in (
        list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A))
        + [0x200B, 0x200C, 0x200D, 0xFEFF, 0x00AD]
    )
)
_STOPWORDS = frozenset({
    "avec", "dans", "pour", "plus", "cette", "sont", "être", "etre",
    "vous", "nous", "leur", "leurs", "mais", "tout", "tous", "aussi",
    "the", "and", "with", "this", "that", "from", "your", "have",
    "will", "what", "when", "dans", "chez", "sous", "entre", "après",
    "apres", "avant", "comme", "alors", "ainsi",
})
_CLICKBAIT_PHRASES = (
    "vous ne croirez pas", "you won't believe", "you wont believe",
    "choquant", "shocking", "miracle", "secret enfin révélé",
    "secret enfin revele", "à couper le souffle",
)
_AI_DISCLOSURE_MARKERS = (
    "intelligence artificielle", "généré par ia", "genere par ia",
    "générée par ia", "generee par ia", "contenu ia", "ai-generated",
    "ai generated", "generated with ai", "créé avec l'ia",
    "cree avec l'ia", "made with ai",
)


def _check_bool(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{name} doit être un booléen")
    return value


def _check_str(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} doit être une chaîne")
    return value


def _fold(text: str) -> str:
    """Minuscules sans accents, pour comparaisons anti-spam/dédup."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _content_words(text: str) -> list[str]:
    return [
        w for w in (_fold(tok) for tok in _WORD_RE.findall(text))
        if len(w) >= 4 and w not in _STOPWORDS
    ]


def format_timestamp(seconds: float) -> str:
    """``MM:SS`` ou ``H:MM:SS`` — formatage pur, aucune plateforme."""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise TypeError("seconds doit être un nombre")
    total = float(seconds)
    if not math.isfinite(total) or total < 0:
        raise ValueError("seconds doit être fini et >= 0")
    whole = int(total)
    hours, rem = divmod(whole, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


@dataclass(frozen=True)
class Chapter:
    start_seconds: float
    title: str

    def __post_init__(self) -> None:
        if isinstance(self.start_seconds, bool) or not isinstance(
                self.start_seconds, (int, float)):
            raise TypeError("Chapter.start_seconds doit être un nombre")
        if not math.isfinite(float(self.start_seconds)):
            raise ValueError("Chapter.start_seconds doit être fini")
        if float(self.start_seconds) < 0:
            raise ValueError("Chapter.start_seconds ne peut pas être négatif")
        _check_str(self.title, "Chapter.title")


@dataclass(frozen=True)
class PublishMetadataProposal:
    """Proposition déclarative. Plateforme/langue/droits/divulgation
    sont des déclarations contrôlées, pas des vérités vérifiées sur
    une plateforme réelle."""

    proposal_id: str
    title: str
    description: str
    video_duration_seconds: float
    hashtags: tuple[str, ...] = ()
    chapters: tuple[Chapter, ...] = ()
    platform: str = "generic"        # inconnu = refus fail-closed
    language: str = "fr"             # inconnue = refus fail-closed
    rights_declared: bool = False    # False = refus fail-closed
    contains_ai_generated_content: bool = False
    ai_disclosure_declared: bool = False
    misleading_declared: bool = False
    request_auto_publish: bool = False  # True = refus, toujours

    def __post_init__(self) -> None:
        if not isinstance(self.proposal_id, str) or not _ID_RE.match(
                self.proposal_id):
            raise ValueError("PublishMetadataProposal.proposal_id invalide")
        _check_str(self.title, "title")
        _check_str(self.description, "description")
        # Plafonds structurels durs (anti-abus mémoire/CPU) : très
        # au-dessus des bornes métier, qui restent des violations.
        if len(self.title) > 10000 or len(self.description) > 50000:
            raise ValueError("title/description dépasse le plafond structurel")
        if isinstance(self.video_duration_seconds, bool) or not isinstance(
                self.video_duration_seconds, (int, float)):
            raise TypeError("video_duration_seconds doit être un nombre")
        duration = float(self.video_duration_seconds)
        if not math.isfinite(duration) or not (
                MIN_DURATION_SECONDS <= duration <= MAX_DURATION_SECONDS):
            raise ValueError(
                f"video_duration_seconds hors bornes "
                f"[{MIN_DURATION_SECONDS}, {MAX_DURATION_SECONDS}]")
        if not isinstance(self.hashtags, tuple) or not all(
                isinstance(h, str) for h in self.hashtags):
            raise TypeError("hashtags doit être un tuple de chaînes")
        if not isinstance(self.chapters, tuple) or not all(
                isinstance(c, Chapter) for c in self.chapters):
            raise TypeError("chapters doit être un tuple de Chapter")
        if len(self.hashtags) > 1000 or len(self.chapters) > 1000 or any(
                len(h) > 1000 for h in self.hashtags):
            raise ValueError("hashtags/chapters dépasse le plafond structurel")
        _check_str(self.platform, "platform")
        _check_str(self.language, "language")
        for name in ("rights_declared", "contains_ai_generated_content",
                     "ai_disclosure_declared", "misleading_declared",
                     "request_auto_publish"):
            _check_bool(getattr(self, name), name)

    def fingerprint(self) -> str:
        """Empreinte du contenu exact : tout changement après la
        relecture invalide la confirmation humaine."""
        payload = {
            "proposal_id": self.proposal_id,
            "title": unicodedata.normalize("NFC", self.title),
            "description": unicodedata.normalize("NFC", self.description),
            "duration": float(self.video_duration_seconds),
            "hashtags": list(self.hashtags),
            "chapters": [[float(c.start_seconds), c.title]
                         for c in self.chapters],
            "platform": self.platform,
            "language": self.language,
            "rights_declared": self.rights_declared,
            "contains_ai": self.contains_ai_generated_content,
            "ai_disclosure": self.ai_disclosure_declared,
            "misleading": self.misleading_declared,
            "auto_publish_requested": self.request_auto_publish,
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Finding:
    code: str
    subject: str
    detail: str


@dataclass(frozen=True)
class PublishMetadataReport:
    passed: bool
    status: str  # "BLOCKED" | "PREVIEW_REQUIRED" (jamais publié)
    violations: tuple[Finding, ...]
    warnings: tuple[Finding, ...]
    fingerprint: str
    auto_publish: bool = False  # invariant : jamais True


@dataclass(frozen=True)
class PreparedMetadata:
    """Métadonnées normalisées prêtes pour relecture humaine.

    ``publishable`` vaut toujours ``False`` : ceci est une
    préparation, pas un envoi. Aucune plateforme n'est contactée.
    """

    proposal_id: str
    platform: str
    language: str
    title: str
    description: str
    hashtags: tuple[str, ...]        # avec préfixe « # »
    chapter_lines: tuple[str, ...]   # « MM:SS Titre »
    fingerprint: str
    status: str = "READY_FOR_HUMAN_REVIEW"
    auto_publish: bool = False       # invariant : jamais True
    publishable: bool = False        # invariant : jamais True ici


@dataclass(frozen=True)
class HumanReviewApproval:
    """Relecture humaine du contenu exact. N'autorise qu'un usage
    manuel ; ce n'est ni une publication, ni un envoi plateforme."""

    proposal_id: str
    fingerprint: str
    status: str = "APPROVED_FOR_MANUAL_USE"
    auto_publish: bool = False  # invariant : jamais True


def _deceptive(text: str) -> bool:
    return any(
        c in _DECEPTIVE_CHARS
        or (unicodedata.category(c) == "Cc" and c not in "\n\t")
        for c in text
    )


def _emoji_count(text: str) -> int:
    return sum(
        1 for c in text
        if ord(c) >= 0x1F300 or 0x2600 <= ord(c) <= 0x27BF
    )


def evaluate(proposal: PublishMetadataProposal) -> PublishMetadataReport:
    if not isinstance(proposal, PublishMetadataProposal):
        raise TypeError("evaluate attend une PublishMetadataProposal")
    violations: list[Finding] = []
    warnings: list[Finding] = []
    pid = proposal.proposal_id

    def viol(code: str, subject: str, detail: str) -> None:
        violations.append(Finding(code, subject, detail))

    def warn(code: str, subject: str, detail: str) -> None:
        warnings.append(Finding(code, subject, detail))

    # --- Refus de principe / fail-closed ---
    if proposal.request_auto_publish:
        viol("AUTO_PUBLISH_FORBIDDEN", pid,
             "publication automatique demandée : refusée, préparation "
             "et relecture humaine uniquement")
    if proposal.misleading_declared:
        viol("MISLEADING_CONTENT_DECLARED", pid,
             "contenu trompeur déclaré par le proposant : refus")
    if proposal.platform not in ALLOWED_PLATFORMS:
        viol("PLATFORM_UNKNOWN", pid,
             f"plateforme inconnue ou non reconnue : {proposal.platform!r}")
    if proposal.language not in ALLOWED_LANGUAGES:
        viol("LANGUAGE_UNKNOWN", pid,
             f"langue inconnue ou non reconnue : {proposal.language!r}")
    if not proposal.rights_declared:
        viol("RIGHTS_NOT_DECLARED", pid,
             "droits sur le contenu non déclarés : refus fail-closed")
    if proposal.contains_ai_generated_content:
        if not proposal.ai_disclosure_declared:
            viol("AI_DISCLOSURE_MISSING", pid,
                 "contenu généré par IA sans divulgation déclarée")
        elif not any(marker in _fold(proposal.description)
                     or marker in proposal.description.casefold()
                     for marker in _AI_DISCLOSURE_MARKERS):
            viol("AI_DISCLOSURE_NOT_IN_DESCRIPTION", pid,
                 "divulgation IA déclarée mais absente de la description")

    title = proposal.title.strip()
    description = proposal.description.strip()

    # --- Titre borné ---
    if not title:
        viol("TITLE_EMPTY", "title", "titre vide ou blancs seulement")
    elif len(title) < MIN_TITLE_CHARS:
        viol("TITLE_TOO_SHORT", "title",
             f"{len(title)} caractères < {MIN_TITLE_CHARS}")
    if len(title) > MAX_TITLE_CHARS:
        viol("TITLE_TOO_LONG", "title",
             f"{len(title)} caractères > {MAX_TITLE_CHARS}")
    elif len(title) > TITLE_WARN_CHARS:
        warn("TITLE_LONG", "title",
             f"titre de {len(title)} caractères : risque de troncature "
             f"à l'affichage (seuil interne {TITLE_WARN_CHARS})")
    if "\n" in proposal.title or "\r" in proposal.title:
        viol("TITLE_MULTILINE", "title", "le titre doit tenir sur une ligne")
    if len(title.split()) > MAX_TITLE_WORDS:
        viol("TITLE_TOO_MANY_WORDS", "title",
             f"{len(title.split())} mots > {MAX_TITLE_WORDS}")
    if _deceptive(proposal.title):
        viol("DECEPTIVE_CHARACTERS", "title",
             "caractères de contrôle/invisibles/bidi dans le titre")
    letters = [c for c in title if c.isalpha()]
    if len(letters) >= ALL_CAPS_MIN_LETTERS and (
            sum(1 for c in letters if c.isupper()) / len(letters)
            > ALL_CAPS_RATIO):
        viol("SPAM_ALL_CAPS", "title", "titre quasi entièrement en capitales")
    if len(_HASHTAG_IN_TEXT_RE.findall(title)) > MAX_HASHTAGS_IN_TITLE:
        viol("SPAM_HASHTAGS_IN_TITLE", "title",
             f"plus de {MAX_HASHTAGS_IN_TITLE} hashtags dans le titre")
    folded_title = _fold(title)
    for phrase in _CLICKBAIT_PHRASES:
        if _fold(phrase) in folded_title:
            warn("CLICKBAIT_PHRASE", "title",
                 f"formulation racoleuse détectée : {phrase!r} "
                 "(avertissement, pas une preuve de tromperie)")
            break

    # --- Description bornée ---
    if len(description) < MIN_DESCRIPTION_CHARS:
        viol("DESCRIPTION_TOO_SHORT", "description",
             f"{len(description)} caractères < {MIN_DESCRIPTION_CHARS}")
    if len(description) > MAX_DESCRIPTION_CHARS:
        viol("DESCRIPTION_TOO_LONG", "description",
             f"{len(description)} caractères > {MAX_DESCRIPTION_CHARS}")
    elif 0 < len(description) < DESCRIPTION_WARN_CHARS:
        warn("DESCRIPTION_SHORT", "description",
             "description courte : peu de contexte SEO (seuil interne)")
    desc_words = _WORD_RE.findall(
        _HASHTAG_IN_TEXT_RE.sub(" ", _URL_RE.sub(" ", description)))
    if description and len(desc_words) < MIN_DESCRIPTION_WORDS:
        viol("DESCRIPTION_NOT_SUBSTANTIVE", "description",
             "description réduite à des liens/hashtags : pas de texte réel")
    if _deceptive(proposal.description):
        viol("DECEPTIVE_CHARACTERS", "description",
             "caractères de contrôle/invisibles/bidi dans la description")
    if len(_URL_RE.findall(description)) > MAX_URLS_IN_DESCRIPTION:
        viol("SPAM_TOO_MANY_URLS", "description",
             f"plus de {MAX_URLS_IN_DESCRIPTION} liens dans la description")
    if len(_MENTION_RE.findall(description)) > MAX_MENTIONS_IN_DESCRIPTION:
        viol("SPAM_TOO_MANY_MENTIONS", "description",
             f"plus de {MAX_MENTIONS_IN_DESCRIPTION} mentions")
    if len(_HASHTAG_IN_TEXT_RE.findall(description)) > (
            MAX_HASHTAGS_IN_DESCRIPTION):
        viol("SPAM_HASHTAGS_IN_DESCRIPTION", "description",
             f"plus de {MAX_HASHTAGS_IN_DESCRIPTION} hashtags "
             "dans la description")
    seen_lines: set[str] = set()
    for line in description.splitlines():
        key = _fold(line.strip())
        if len(key) >= 10:
            if key in seen_lines:
                viol("SPAM_DUPLICATE_LINE", "description",
                     f"ligne dupliquée : {line.strip()[:60]!r}")
                break
            seen_lines.add(key)

    # --- Anti-spam transversal titre + description ---
    combined = f"{title}\n{description}"
    if _PUNCT_RUN_RE.search(combined):
        viol("SPAM_PUNCTUATION_RUN", pid,
             "rafale de ponctuation (!!!!, ???? ou ....)")
    if _emoji_count(combined) > MAX_EMOJI_TOTAL:
        viol("SPAM_TOO_MANY_EMOJI", pid,
             f"plus de {MAX_EMOJI_TOTAL} emoji dans titre+description")
    words = _content_words(combined)
    if words:
        counts = Counter(words)
        worst, worst_count = counts.most_common(1)[0]
        if worst_count > MAX_KEYWORD_REPEATS and (
                worst_count / len(words) > MAX_KEYWORD_RATIO):
            viol("SPAM_KEYWORD_STUFFING", pid,
                 f"mot « {worst} » répété {worst_count} fois "
                 f"({worst_count / len(words):.0%} des mots de contenu)")

    # --- Hashtags bornés ---
    hashtags = proposal.hashtags
    if len(hashtags) < MIN_HASHTAGS:
        viol("HASHTAGS_MISSING", "hashtags",
             "aucun hashtag : au moins un requis par ce contrat")
    if len(hashtags) > MAX_HASHTAGS:
        viol("TOO_MANY_HASHTAGS", "hashtags",
             f"{len(hashtags)} hashtags > {MAX_HASHTAGS}")
    elif len(hashtags) > HASHTAG_WARN_COUNT:
        warn("MANY_HASHTAGS", "hashtags",
             f"{len(hashtags)} hashtags : proche du plafond interne")
    total_tag_chars = 0
    seen_tags: set[str] = set()
    for raw in hashtags:
        tag = raw.strip()
        bare = tag[1:] if tag.startswith("#") else tag
        total_tag_chars += len(bare)
        if not _HASHTAG_RE.match(tag) or not any(c.isalpha() for c in bare):
            viol("HASHTAG_INVALID", "hashtags",
                 f"hashtag invalide (lettres/chiffres/_ , une lettre "
                 f"minimum, sans espace) : {raw!r}")
            continue
        if not MIN_HASHTAG_CHARS <= len(bare) <= MAX_HASHTAG_CHARS:
            viol("HASHTAG_LENGTH", "hashtags",
                 f"hashtag {raw!r} hors [{MIN_HASHTAG_CHARS}, "
                 f"{MAX_HASHTAG_CHARS}] caractères")
        key = _fold(bare)
        if key in seen_tags:
            viol("HASHTAG_DUPLICATE", "hashtags",
                 f"hashtag en double (accents/casse ignorés) : {raw!r}")
        seen_tags.add(key)
        if _deceptive(raw):
            viol("DECEPTIVE_CHARACTERS", "hashtags",
                 f"caractères trompeurs dans le hashtag {raw!r}")
    if total_tag_chars > MAX_HASHTAGS_TOTAL_CHARS:
        viol("HASHTAGS_TOO_LONG_TOTAL", "hashtags",
             f"{total_tag_chars} caractères de hashtags > "
             f"{MAX_HASHTAGS_TOTAL_CHARS}")

    # --- Chapitres bornés ---
    chapters = proposal.chapters
    duration = float(proposal.video_duration_seconds)
    if chapters:
        if len(chapters) < MIN_CHAPTERS_IF_PRESENT:
            viol("TOO_FEW_CHAPTERS", "chapters",
                 f"{len(chapters)} chapitre(s) : 0 ou au moins "
                 f"{MIN_CHAPTERS_IF_PRESENT} requis")
        if len(chapters) > MAX_CHAPTERS:
            viol("TOO_MANY_CHAPTERS", "chapters",
                 f"{len(chapters)} chapitres > {MAX_CHAPTERS}")
        if float(chapters[0].start_seconds) != 0.0:
            viol("CHAPTERS_MUST_START_AT_ZERO", "chapters",
                 "le premier chapitre doit commencer à 0 s")
        seen_chapter_titles: set[str] = set()
        previous: Optional[float] = None
        for chapter in chapters:
            start = float(chapter.start_seconds)
            ctitle = chapter.title.strip()
            subject = f"chapter@{format_timestamp(start)}"
            if previous is not None:
                if start <= previous:
                    viol("CHAPTERS_NOT_INCREASING", subject,
                         "les débuts de chapitre doivent croître strictement")
                elif start - previous < MIN_CHAPTER_GAP_SECONDS:
                    viol("CHAPTER_GAP_TOO_SMALL", subject,
                         f"écart < {MIN_CHAPTER_GAP_SECONDS:.0f} s avec le "
                         "chapitre précédent")
            previous = start
            if start >= duration:
                viol("CHAPTER_BEYOND_DURATION", subject,
                     f"début à {start:.0f} s >= durée {duration:.0f} s")
            if not MIN_CHAPTER_TITLE_CHARS <= len(ctitle) <= (
                    MAX_CHAPTER_TITLE_CHARS):
                viol("CHAPTER_TITLE_LENGTH", subject,
                     f"titre de chapitre hors [{MIN_CHAPTER_TITLE_CHARS}, "
                     f"{MAX_CHAPTER_TITLE_CHARS}] caractères")
            if "\n" in chapter.title or "\r" in chapter.title:
                viol("CHAPTER_TITLE_MULTILINE", subject,
                     "le titre de chapitre doit tenir sur une ligne")
            if _deceptive(chapter.title):
                viol("DECEPTIVE_CHARACTERS", subject,
                     "caractères trompeurs dans le titre de chapitre")
            key = _fold(ctitle)
            if key and key in seen_chapter_titles:
                viol("CHAPTER_TITLE_DUPLICATE", subject,
                     f"titre de chapitre dupliqué : {ctitle!r}")
            seen_chapter_titles.add(key)
    elif duration > 600:
        warn("NO_CHAPTERS_LONG_VIDEO", "chapters",
             "vidéo de plus de 10 min sans chapitres (avertissement)")

    violations.sort(key=lambda f: (f.code, f.subject, f.detail))
    warnings.sort(key=lambda f: (f.code, f.subject, f.detail))
    passed = not violations
    return PublishMetadataReport(
        passed=passed,
        status="PREVIEW_REQUIRED" if passed else "BLOCKED",
        violations=tuple(violations),
        warnings=tuple(warnings),
        fingerprint=proposal.fingerprint(),
        auto_publish=False,
    )


def prepare(proposal: PublishMetadataProposal) -> PreparedMetadata:
    """Normalise pour relecture humaine. Refus fail-closed : si la
    proposition est bloquée, aucune préparation partielle n'est
    produite (``ValueError`` listant les codes)."""
    report = evaluate(proposal)
    if not report.passed:
        codes = ", ".join(sorted({v.code for v in report.violations}))
        raise ValueError(f"préparation refusée (fail-closed) : {codes}")
    hashtags = tuple(
        "#" + (h.strip()[1:] if h.strip().startswith("#") else h.strip())
        for h in proposal.hashtags
    )
    return PreparedMetadata(
        proposal_id=proposal.proposal_id,
        platform=proposal.platform,
        language=proposal.language,
        title=" ".join(proposal.title.split()),
        description=proposal.description.strip(),
        hashtags=hashtags,
        chapter_lines=tuple(
            f"{format_timestamp(float(c.start_seconds))} {c.title.strip()}"
            for c in proposal.chapters
        ),
        fingerprint=report.fingerprint,
    )


def confirm_human_review(
        proposal: PublishMetadataProposal,
        *,
        reviewed_fingerprint: str,
        human_confirmed: bool,
) -> HumanReviewApproval:
    """Confirmation humaine du contenu exact relu.

    Ré-évalue la proposition (un rapport forgé ou périmé ne suffit
    pas) et exige l'empreinte exacte. Résultat maximal :
    ``APPROVED_FOR_MANUAL_USE`` — jamais une publication.
    """
    _check_bool(human_confirmed, "human_confirmed")
    if not human_confirmed:
        raise ValueError("relecture humaine non confirmée : refus")
    if not isinstance(reviewed_fingerprint, str):
        raise TypeError("reviewed_fingerprint doit être une chaîne")
    report = evaluate(proposal)
    if not report.passed:
        codes = ", ".join(sorted({v.code for v in report.violations}))
        raise ValueError(f"proposition bloquée, confirmation refusée : {codes}")
    if reviewed_fingerprint != report.fingerprint:
        raise ValueError(
            "empreinte relue différente du contenu actuel : "
            "le contenu a changé depuis la relecture, refus")
    return HumanReviewApproval(
        proposal_id=proposal.proposal_id,
        fingerprint=report.fingerprint,
    )
