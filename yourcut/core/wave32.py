"""Lot wave32 (ids 424,425,450,460,462,519,538,542,572,576,577,
579,586,590,599) — logique locale pure, aucun réseau, aucun cloud.

Traduction : dictionnaire local fermé FR<->EN (phrases puis mots).
Un mot hors dictionnaire est conservé tel quel et compté comme
non traduit : jamais de traduction inventée ni d'appel cloud.
Orthographe/grammaire : fautes connues + heuristiques déclarées.
Couleur : graphe de nœuds DAG sérialisé en chaîne bornée, espace
colorimétrique personnalisé (primaires xy + blanc + gamma) validé
géométriquement, matrice de conversion calculée (RP177).
Sons : bibliothèque locale de sons synthétisés (générés sur
l'appareil, licence déclarée ``local-generated``), cherchables et
importables en WAV réel.
"""
from __future__ import annotations

import math
import re
import unicodedata

# ---------------------------------------------------------------- lexique
# Phrases d'abord (plus longue correspondance), puis mots.
_PHRASES_FR_EN = {
    "bonjour a tous": "hello everyone",
    "bienvenue dans": "welcome to",
    "merci de regarder": "thanks for watching",
    "a bientot": "see you soon",
    "bonne journee": "have a nice day",
    "bonne nuit": "good night",
    "s il vous plait": "please",
    "au revoir": "goodbye",
    "bon anniversaire": "happy birthday",
    "nouvelle video": "new video",
    "premiere partie": "part one",
    "deuxieme partie": "part two",
    "sous titres": "subtitles",
    "plan de coupe": "cutaway shot",
    "bibliotheque de sons": "sound library",
    "correction de tonalite": "pitch correction",
}
_WORDS_FR_EN = {
    "bonjour": "hello", "merci": "thanks", "bienvenue": "welcome",
    "video": "video", "titre": "title", "titres": "titles",
    "sous-titre": "subtitle", "sous-titres": "subtitles",
    "musique": "music", "son": "sound", "sons": "sounds",
    "audio": "audio", "couleur": "color", "couleurs": "colors",
    "image": "picture", "images": "pictures", "plan": "shot",
    "plans": "shots", "coupe": "cut", "montage": "editing",
    "projet": "project", "nouveau": "new", "nouvelle": "new",
    "premier": "first", "premiere": "first", "deuxieme": "second",
    "dernier": "last", "derniere": "last", "grand": "big",
    "petit": "small", "beau": "beautiful", "belle": "beautiful",
    "rouge": "red", "bleu": "blue", "vert": "green",
    "jaune": "yellow", "noir": "black", "blanc": "white",
    "violet": "purple", "jour": "day", "nuit": "night",
    "matin": "morning", "soir": "evening", "monde": "world",
    "histoire": "story", "aventure": "adventure",
    "voyage": "journey", "maison": "house", "ville": "city",
    "nature": "nature", "mer": "sea", "montagne": "mountain",
    "soleil": "sun", "lune": "moon", "etoile": "star",
    "etoiles": "stars", "ciel": "sky", "terre": "earth",
    "feu": "fire", "eau": "water", "vent": "wind",
    "ami": "friend", "amis": "friends", "famille": "family",
    "enfant": "child", "enfants": "children",
    "homme": "man", "femme": "woman", "chat": "cat",
    "chien": "dog", "oiseau": "bird", "fleur": "flower",
    "arbre": "tree", "livre": "book", "ecole": "school",
    "travail": "work", "jeu": "game", "sport": "sport",
    "cuisine": "kitchen", "recette": "recipe",
    "rapide": "fast", "lent": "slow", "fort": "strong",
    "doux": "soft", "chaud": "warm", "froid": "cold",
    "heureux": "happy", "triste": "sad", "libre": "free",
    "vrai": "true", "faux": "false", "bon": "good",
    "bonne": "good", "mauvais": "bad", "meilleur": "best",
    "le": "the", "la": "the", "les": "the", "un": "a",
    "une": "a", "des": "some", "de": "of", "du": "of",
    "et": "and", "ou": "or", "mais": "but", "avec": "with",
    "sans": "without", "pour": "for", "dans": "in",
    "sur": "on", "sous": "under", "chez": "at", "vers": "towards",
    "est": "is", "sont": "are", "je": "I", "tu": "you",
    "il": "he", "elle": "she", "nous": "we", "vous": "you",
    "ils": "they", "mon": "my", "ma": "my", "ton": "your",
    "son2": "his", "ce": "this", "cette": "this",
    "qui": "who", "que": "that", "quoi": "what",
    "quand": "when", "comment": "how", "pourquoi": "why",
    "oui": "yes", "non": "no", "aussi": "also",
    "tres": "very", "trop": "too", "plus": "more",
    "moins": "less", "toujours": "always", "jamais": "never",
    "maintenant": "now", "demain": "tomorrow", "hier": "yesterday",
    "aujourd": "today", "hui": "today",
    "partie": "part", "chapitre": "chapter", "episode": "episode",
    "saison": "season", "serie": "series", "film": "movie",
    "chaine": "channel", "abonne": "subscriber",
    "abonnes": "subscribers", "like": "like",
    "partage": "share", "commentaire": "comment",
    "effet": "effect", "effets": "effects",
    "transition": "transition", "texte": "text",
    "voix": "voice", "parole": "speech", "langue": "language",
    "francais": "french", "anglais": "english",
    "traduction": "translation", "orthographe": "spelling",
    "erreur": "error", "erreurs": "errors",
    "dynamique": "dynamic", "anime": "animated",
    "karaoke": "karaoke", "integre": "embedded",
    "export": "export", "rendu": "render",
    "qualite": "quality", "parfait": "perfect",
    "royal": "royal", "galaxie": "galaxy", "univers": "universe",
    "createur": "creator", "archange": "archangel",
    "lumiere": "light", "ombre": "shadow", "reve": "dream",
    "magie": "magic", "pouvoir": "power", "force": "strength",
    "coeur": "heart", "ame": "soul", "esprit": "spirit",
    "temps": "time", "espace": "space", "vie": "life",
    "amour": "love", "paix": "peace", "joie": "joy",
    "secret": "secret", "mystere": "mystery",
    "legende": "legend", "heros": "hero", "roi": "king",
    "reine": "queen", "prince": "prince", "princesse": "princess",
}
_WORDS_FR_EN.pop("son2", None)


def _fold(word: str) -> str:
    """Minuscule sans accents (clé de dictionnaire)."""
    folded = unicodedata.normalize("NFKD", word.lower())
    return "".join(c for c in folded if not unicodedata.combining(c))


_PHRASES_EN_FR = {v: k for k, v in _PHRASES_FR_EN.items()}
_WORDS_EN_FR: dict[str, str] = {}
for _fr, _en in _WORDS_FR_EN.items():
    _WORDS_EN_FR.setdefault(_en, _fr)

_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+(?:[-'][A-Za-zÀ-ÖØ-öø-ÿ]+)*")


def _match_case(source: str, translated: str) -> str:
    if source.isupper() and len(source) > 1:
        return translated.upper()
    if source[:1].isupper():
        return translated[:1].upper() + translated[1:]
    return translated


def translate_text(text: str, source: str, target: str) -> dict:
    """Traduction locale par dictionnaire FR<->EN.

    Retourne texte traduit, mots inconnus (conservés tels quels),
    couverture. Aucun réseau : hors dictionnaire = non traduit,
    jamais inventé.
    """
    if source not in ("fr", "en") or target not in ("fr", "en"):
        raise ValueError(
            f"langues supportées fr/en seulement : {source}->{target}")
    if source == target:
        raise ValueError("langue source = cible : rien à traduire")
    phrases = _PHRASES_FR_EN if source == "fr" else _PHRASES_EN_FR
    words = _WORDS_FR_EN if source == "fr" else _WORDS_EN_FR
    tokens = list(_TOKEN_RE.finditer(text))
    out: list[str] = []
    unknown: list[str] = []
    translated_count = 0
    pos = 0
    i = 0
    while i < len(tokens):
        match = tokens[i]
        out.append(text[pos:match.start()])
        # Phrase la plus longue (3, 2 mots) d'abord.
        done = False
        for span in (3, 2):
            if i + span <= len(tokens):
                group = tokens[i:i + span]
                key = " ".join(_fold(t.group()) for t in group)
                if key in phrases and all(
                        text[group[j].end():group[j + 1].start()].strip()
                        in ("", "'") or
                        text[group[j].end():group[j + 1].start()]
                        .isspace()
                        for j in range(span - 1)):
                    out.append(_match_case(
                        match.group(), phrases[key]))
                    translated_count += span
                    pos = group[-1].end()
                    i += span
                    done = True
                    break
        if done:
            continue
        word = match.group()
        key = _fold(word)
        if key in words:
            out.append(_match_case(word, words[key]))
            translated_count += 1
        elif "-" in word and all(
                _fold(part) in words for part in word.split("-")):
            out.append(_match_case(word, "-".join(
                words[_fold(part)] for part in word.split("-"))))
            translated_count += 1
        else:
            out.append(word)
            if len(word) > 1:
                unknown.append(word)
        pos = match.end()
        i += 1
    out.append(text[pos:])
    total = len(tokens)
    return {
        "text": "".join(out),
        "unknown_words": unknown,
        "translated_words": translated_count,
        "total_words": total,
        "coverage": (round(translated_count / total, 3)
                     if total else 1.0),
        "engine": "local-dictionary",
        "source_language": source,
        "target_language": target,
    }


# ------------------------------------------------------- orthographe / langue
_MISSPELLINGS = {
    "fr": {
        "bonjor": "bonjour", "bonjourr": "bonjour",
        "mercis": "merci", "bienvenu": "bienvenue",
        "tittre": "titre", "vidio": "vidéo", "vidoe": "vidéo",
        "musike": "musique", "couleur": None, "couleure": "couleur",
        "montaje": "montage", "sous-titres": None,
        "soustitre": "sous-titre", "soustitres": "sous-titres",
        "ortographe": "orthographe", "traducion": "traduction",
        "dinamique": "dynamique", "annime": "animé",
        "karoke": "karaoké", "biblioteque": "bibliothèque",
        "tonnalite": "tonalité", "syncronisation": "synchronisation",
        "erure": "erreur", "ereure": "erreur",
        "toujour": "toujours", "jamai": "jamais",
        "maintenent": "maintenant", "demin": "demain",
        "aujourdhui": "aujourd'hui", "parfaitt": "parfait",
        "galaxye": "galaxie", "universs": "univers",
        "createure": "créateur", "lumiere": None,
        "lumier": "lumière", "reve": None, "reves": "rêves",
        "sa": None, "ces": None, "ses": None, "et": None,
        "est": None, "a": None, "au": None, "aux": None,
    },
    "en": {
        "helo": "hello", "helllo": "hello", "welcom": "welcome",
        "titel": "title", "subtitels": "subtitles",
        "musik": "music", "colur": "color", "colour": None,
        "editng": "editing", "spellng": "spelling",
        "translashion": "translation", "dinamic": "dynamic",
        "animted": "animated", "karoke": "karaoke",
        "libary": "library", "syncronisation": "synchronization",
        "eror": "error", "erors": "errors", "tomorow": "tomorrow",
        "yestarday": "yesterday", "beautifull": "beautiful",
        "galaxi": "galaxy", "univerce": "universe",
        "creater": "creator", "freind": "friend",
        "familly": "family", "childern": "children",
        "teh": "the", "recieve": "receive", "seperate": "separate",
        "occured": "occurred", "goverment": "government",
    },
}
# None = forme correcte connue (pas une faute), retirée des fautes.
for _lang in _MISSPELLINGS:
    _MISSPELLINGS[_lang] = {k: v for k, v in
                            _MISSPELLINGS[_lang].items() if v}

_KNOWN_WORDS = {
    "fr": set(_WORDS_FR_EN) | {_fold(w) for w in (
        "aujourd'hui", "c'est", "l'univers", "d'accord")},
    "en": set(_WORDS_EN_FR),
}


def spellcheck(text: str, language: str) -> list[dict]:
    """Fautes connues du dictionnaire local (mot -> correction).

    Un mot inconnu du dictionnaire n'est PAS déclaré fautif : le
    dictionnaire est petit et fermé, on ne signale que les fautes
    répertoriées, jamais de faux positif inventé.
    """
    if language not in ("fr", "en"):
        raise ValueError(f"langue fr/en seulement : {language}")
    issues = []
    for match in _TOKEN_RE.finditer(text):
        word = match.group()
        fix = _MISSPELLINGS[language].get(_fold(word))
        if fix:
            issues.append({
                "word": word, "suggestion": _match_case(word, fix),
                "kind": "spelling", "offset": match.start()})
    return issues


def fix_spelling(text: str, language: str) -> tuple[str, list[dict]]:
    issues = spellcheck(text, language)
    if not issues:
        return text, issues
    out, pos = [], 0
    for issue in issues:
        out.append(text[pos:issue["offset"]])
        out.append(issue["suggestion"])
        pos = issue["offset"] + len(issue["word"])
    out.append(text[pos:])
    return "".join(out), issues


def linguistic_issues(text: str, language: str) -> list[dict]:
    """Erreurs linguistiques heuristiques déclarées + orthographe.

    Règles : mot doublé, ponctuation répétée, espace manquante
    après ponctuation, majuscule manquante en début de phrase,
    guillemets non fermés, fautes du dictionnaire local.
    """
    issues = list(spellcheck(text, language))
    words = list(_TOKEN_RE.finditer(text))
    for prev, cur in zip(words, words[1:]):
        if _fold(prev.group()) == _fold(cur.group()) \
                and len(cur.group()) > 1:
            issues.append({"word": cur.group(),
                           "suggestion": "",
                           "kind": "double_word",
                           "offset": cur.start()})
    for match in re.finditer(r"([.!?,;:])\1+", text):
        if match.group() not in ("...", "!!", "??"):
            issues.append({"word": match.group(),
                           "suggestion": match.group(1),
                           "kind": "repeated_punctuation",
                           "offset": match.start()})
    for match in re.finditer(r"[.!?][A-ZÀ-Ö]", text):
        issues.append({"word": match.group(),
                       "suggestion": match.group()[0] + " "
                       + match.group()[1],
                       "kind": "missing_space",
                       "offset": match.start()})
    stripped = text.lstrip()
    if stripped and stripped[0].islower():
        issues.append({"word": stripped.split()[0],
                       "suggestion": stripped[0].upper()
                       + stripped.split()[0][1:],
                       "kind": "capitalization",
                       "offset": len(text) - len(stripped)})
    if text.count("«") != text.count("»") \
            or text.count('"') % 2 == 1:
        issues.append({"word": "«»" if "«" in text else '"',
                       "suggestion": "»" if "«" in text else '"',
                       "kind": "unbalanced_quotes",
                       "offset": max(text.rfind("«"),
                                     text.rfind('"'))})
    issues.sort(key=lambda item: item["offset"])
    return issues


def fix_linguistic(text: str, language: str) -> tuple[str, list[dict]]:
    """Corrige ce qui est corrigeable sans deviner le sens."""
    issues = linguistic_issues(text, language)
    fixed, _ = fix_spelling(text, language)
    fixed = re.sub(r"\b(\w+)(\s+)\1\b", r"\1", fixed,
                   flags=re.IGNORECASE)
    fixed = re.sub(r"([,;:])\1+", r"\1", fixed)
    fixed = re.sub(r"([.!?])\1(?!\1)", r"\1", fixed)
    fixed = re.sub(r"([.!?])([A-ZÀ-Ö])", r"\1 \2", fixed)
    stripped = fixed.lstrip()
    if stripped and stripped[0].islower():
        fixed = fixed[:len(fixed) - len(stripped)] \
            + stripped[0].upper() + stripped[1:]
    if fixed.count("«") > fixed.count("»"):
        fixed += " »"
    if fixed.count('"') % 2 == 1:
        fixed += '"'
    return fixed, issues


# ---------------------------------------------------------------- couleur
NODE_KINDS = {
    "brightness": (-1.0, 1.0), "contrast": (-1.0, 1.0),
    "saturation": (0.0, 3.0), "gamma": (0.1, 3.0),
    "temperature": (-1.0, 1.0), "tint": (-1.0, 1.0),
    "vibrance": (-1.0, 1.0),
}
_NODE_RE = re.compile(
    r"^([A-Za-z][A-Za-z0-9_]{0,15}):([a-z]+)=(-?\d+(?:\.\d+)?)"
    r"(?:<([A-Za-z][A-Za-z0-9_]*(?:,[A-Za-z][A-Za-z0-9_]*)*))?$")


def parse_color_nodes(spec: str) -> list[dict]:
    """Graphe de nœuds de grading, chaîne bornée -> ordre topo.

    Format : ``n1:brightness=0.2;n2:contrast=0.3<n1`` — ``<``
    liste les entrées du nœud (série/parallèle fusionné par
    moyenne déclarée au rendu si plusieurs entrées). DAG strict :
    cycle, entrée inconnue, kind/valeur hors bornes = refus.
    """
    if not isinstance(spec, str) or not spec.strip() \
            or len(spec) > 1024:
        raise ValueError("color_nodes : chaîne bornée requise")
    nodes: dict[str, dict] = {}
    for part in spec.split(";"):
        match = _NODE_RE.match(part.strip())
        if not match:
            raise ValueError(f"color_nodes : nœud illisible {part!r}")
        node_id, kind, value, inputs = match.groups()
        if node_id in nodes:
            raise ValueError(f"color_nodes : nœud dupliqué {node_id}")
        if kind not in NODE_KINDS:
            raise ValueError(
                f"color_nodes : kind {kind!r} hors "
                f"{sorted(NODE_KINDS)}")
        lo, hi = NODE_KINDS[kind]
        number = float(value)
        if not lo <= number <= hi:
            raise ValueError(
                f"color_nodes : {kind}={number} hors [{lo}, {hi}]")
        nodes[node_id] = {
            "id": node_id, "kind": kind, "value": number,
            "inputs": inputs.split(",") if inputs else []}
    if not 1 <= len(nodes) <= 16:
        raise ValueError("color_nodes : 1 à 16 nœuds")
    for node in nodes.values():
        for upstream in node["inputs"]:
            if upstream not in nodes:
                raise ValueError(
                    f"color_nodes : entrée inconnue {upstream}")
            if upstream == node["id"]:
                raise ValueError("color_nodes : auto-boucle refusée")
    ordered: list[dict] = []
    done: set[str] = set()
    remaining = dict(nodes)
    while remaining:
        ready = [n for n in remaining.values()
                 if all(u in done for u in n["inputs"])]
        if not ready:
            raise ValueError("color_nodes : cycle détecté, DAG requis")
        for node in sorted(ready, key=lambda n: n["id"]):
            ordered.append(node)
            done.add(node["id"])
            del remaining[node["id"]]
    return ordered


def _xy_to_xyz(x: float, y: float) -> tuple[float, float, float]:
    if y <= 0:
        raise ValueError("primaires : y doit être > 0")
    return (x / y, 1.0, (1.0 - x - y) / y)


def _mat_inverse(m: list[list[float]]) -> list[list[float]]:
    a, b, c = m[0]
    d, e, f = m[1]
    g, h, i = m[2]
    det = a * (e * i - f * h) - b * (d * i - f * g) \
        + c * (d * h - e * g)
    if abs(det) < 1e-12:
        raise ValueError("espace colorimétrique dégénéré")
    return [
        [(e * i - f * h) / det, (c * h - b * i) / det,
         (b * f - c * e) / det],
        [(f * g - d * i) / det, (a * i - c * g) / det,
         (c * d - a * f) / det],
        [(d * h - e * g) / det, (b * g - a * h) / det,
         (a * e - b * d) / det],
    ]


def _rgb_to_xyz_matrix(primaries, white):
    cols = [_xy_to_xyz(x, y) for x, y in primaries]
    matrix = [[cols[0][r], cols[1][r], cols[2][r]] for r in range(3)]
    inv = _mat_inverse(matrix)
    wx, wy, wz = _xy_to_xyz(*white)
    scales = [sum(inv[r][c] * (wx, wy, wz)[c] for c in range(3))
              for r in range(3)]
    if any(s <= 0 for s in scales):
        raise ValueError(
            "espace colorimétrique : blanc hors du triangle "
            "des primaires")
    return [[matrix[r][c] * scales[c] for c in range(3)]
            for r in range(3)]


_SRGB_PRIMARIES = ((0.64, 0.33), (0.30, 0.60), (0.15, 0.06))
_D65 = (0.3127, 0.3290)
_CUSTOM_SPACE_RE = re.compile(
    r"^([A-Za-z][A-Za-z0-9_-]{0,31}):"
    r"(\d(?:\.\d+)?),(\d(?:\.\d+)?);"
    r"(\d(?:\.\d+)?),(\d(?:\.\d+)?);"
    r"(\d(?:\.\d+)?),(\d(?:\.\d+)?);"
    r"(\d(?:\.\d+)?),(\d(?:\.\d+)?);"
    r"(\d(?:\.\d+)?)$")


def parse_custom_space(spec: str) -> dict:
    """Espace personnalisé ``nom:rx,ry;gx,gy;bx,by;wx,wy;gamma``.

    Triangle des primaires non dégénéré, blanc dans le triangle,
    gamma 1..3 : sinon refus, jamais d'espace deviné.
    """
    if not isinstance(spec, str) or len(spec) > 256:
        raise ValueError("custom_space : chaîne bornée requise")
    match = _CUSTOM_SPACE_RE.match(spec.strip())
    if not match:
        raise ValueError(
            "custom_space : format nom:rx,ry;gx,gy;bx,by;wx,wy;gamma")
    name = match.group(1)
    nums = [float(v) for v in match.groups()[1:]]
    primaries = [(nums[0], nums[1]), (nums[2], nums[3]),
                 (nums[4], nums[5])]
    white, gamma = (nums[6], nums[7]), nums[8]
    for x, y in (*primaries, white):
        if not (0.0 < x < 1.0 and 0.0 < y < 1.0 and x + y <= 1.0):
            raise ValueError(
                f"custom_space : coordonnée xy invalide {(x, y)}")
    (x1, y1), (x2, y2), (x3, y3) = primaries
    area = abs(x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2)) / 2
    if area < 0.01:
        raise ValueError(
            "custom_space : triangle des primaires dégénéré")
    if not 1.0 <= gamma <= 3.0:
        raise ValueError("custom_space : gamma hors [1, 3]")
    _rgb_to_xyz_matrix(primaries, white)  # blanc dans le triangle
    return {"name": name, "primaries": primaries,
            "white": white, "gamma": gamma, "area": area}


def custom_space_to_srgb_matrix(spec: str) -> list[list[float]]:
    """Matrice linéaire espace perso -> sRGB (via XYZ, RP177)."""
    space = parse_custom_space(spec)
    src = _rgb_to_xyz_matrix(space["primaries"], space["white"])
    dst_inv = _mat_inverse(
        _rgb_to_xyz_matrix(_SRGB_PRIMARIES, _D65))
    return [[sum(dst_inv[r][k] * src[k][c] for k in range(3))
             for c in range(3)] for r in range(3)]


# ---------------------------------------------------------------- audio
def pitch_cents(detected_hz: float, target_hz: float) -> int:
    if not (20.0 <= detected_hz <= 20000.0
            and 20.0 <= target_hz <= 20000.0):
        raise ValueError("fréquences pitch hors [20, 20000] Hz")
    return int(round(1200.0 * math.log2(target_hz / detected_hz)))


# ------------------------------------------------------- bibliothèque sons
# Sons synthétisés localement (aucun fichier tiers, aucune licence
# externe) : paramètres de synthèse déterministes, WAV généré à
# l'import. Licence déclarée honnêtement : généré sur l'appareil.
SOUND_LIBRARY = (
    {"id": "sfx_pop", "name": "Pop", "kind": "sfx",
     "tags": ["pop", "click", "ui", "bouton"], "duration_s": 0.25,
     "waveform": "sine", "freq_from": 900.0, "freq_to": 300.0},
    {"id": "sfx_whoosh", "name": "Whoosh", "kind": "sfx",
     "tags": ["whoosh", "transition", "souffle", "vent"],
     "duration_s": 0.8, "waveform": "noise",
     "freq_from": 400.0, "freq_to": 2400.0},
    {"id": "sfx_ding", "name": "Ding notification", "kind": "sfx",
     "tags": ["ding", "notification", "cloche", "bell"],
     "duration_s": 1.2, "waveform": "sine",
     "freq_from": 1568.0, "freq_to": 1568.0},
    {"id": "sfx_riser", "name": "Riser tension", "kind": "sfx",
     "tags": ["riser", "tension", "montee", "build"],
     "duration_s": 2.0, "waveform": "sawtooth",
     "freq_from": 110.0, "freq_to": 880.0},
    {"id": "sfx_impact", "name": "Impact grave", "kind": "sfx",
     "tags": ["impact", "boom", "grave", "hit"],
     "duration_s": 1.0, "waveform": "sine",
     "freq_from": 120.0, "freq_to": 40.0},
    {"id": "sfx_sparkle", "name": "Étincelles", "kind": "sfx",
     "tags": ["sparkle", "magie", "etoile", "magic"],
     "duration_s": 1.0, "waveform": "sine",
     "freq_from": 2093.0, "freq_to": 3136.0},
    {"id": "sfx_click", "name": "Clic souris", "kind": "sfx",
     "tags": ["click", "clic", "souris", "ui"],
     "duration_s": 0.12, "waveform": "square",
     "freq_from": 2000.0, "freq_to": 1200.0},
    {"id": "sfx_success", "name": "Succès arpège", "kind": "sfx",
     "tags": ["success", "succes", "victoire", "win"],
     "duration_s": 0.9, "waveform": "sine",
     "freq_from": 523.25, "freq_to": 1046.5},
    {"id": "amb_rain", "name": "Pluie douce", "kind": "ambiance",
     "tags": ["pluie", "rain", "ambiance", "nature"],
     "duration_s": 4.0, "waveform": "noise",
     "freq_from": 800.0, "freq_to": 800.0},
    {"id": "amb_wind", "name": "Vent léger", "kind": "ambiance",
     "tags": ["vent", "wind", "ambiance", "air"],
     "duration_s": 4.0, "waveform": "noise",
     "freq_from": 300.0, "freq_to": 500.0},
    {"id": "mus_pad_calme", "name": "Nappe calme", "kind": "music",
     "tags": ["musique", "music", "calme", "pad", "fond"],
     "duration_s": 4.0, "waveform": "sine",
     "freq_from": 261.63, "freq_to": 261.63},
    {"id": "mus_pulse", "name": "Pulse rythmique", "kind": "music",
     "tags": ["musique", "music", "rythme", "beat", "pulse"],
     "duration_s": 2.0, "waveform": "square",
     "freq_from": 130.81, "freq_to": 130.81},
)


def search_sounds(query: str = "", kind: str | None = None) -> list[dict]:
    needle = _fold(query.strip())
    results = []
    for entry in SOUND_LIBRARY:
        if kind and entry["kind"] != kind:
            continue
        haystack = _fold(entry["name"] + " " + entry["id"] + " "
                         + " ".join(entry["tags"]))
        if needle and not all(part in haystack
                              for part in needle.split()):
            continue
        results.append({**entry,
                        "source": "local_library",
                        "licence": "local-generated",
                        "licence_detail_fr":
                            "Son synthétisé localement par YourCut, "
                            "aucun fichier tiers."})
    return results


def synthesize_sound(entry: dict, sample_rate: int = 48000) -> bytes:
    """WAV PCM16 mono du son de bibliothèque (déterministe)."""
    import array
    import io
    import random
    import wave as wave_module
    duration = float(entry["duration_s"])
    frames = int(duration * sample_rate)
    samples = array.array("h")
    rng = random.Random(entry["id"])
    phase = 0.0
    lowpass = 0.0
    for index in range(frames):
        t = index / sample_rate
        ratio = index / max(1, frames - 1)
        freq = entry["freq_from"] * (
            entry["freq_to"] / entry["freq_from"]) ** ratio
        phase += 2.0 * math.pi * freq / sample_rate
        waveform = entry["waveform"]
        if waveform == "noise":
            raw = rng.uniform(-1.0, 1.0)
            alpha = min(0.9, freq / sample_rate * 2.0)
            lowpass += alpha * (raw - lowpass)
            value = lowpass * 2.0
        elif waveform == "sawtooth":
            value = 2.0 * ((phase / (2.0 * math.pi)) % 1.0) - 1.0
            value *= 0.5
        elif waveform == "square":
            value = 0.4 if math.sin(phase) >= 0 else -0.4
        else:
            value = math.sin(phase)
            if entry["id"] == "sfx_success":
                step = min(3, int(ratio * 4))
                value = math.sin(
                    2.0 * math.pi * 523.25
                    * (2.0 ** (step * 4 / 12.0)) * t)
            elif entry["id"] == "mus_pad_calme":
                value = (math.sin(2 * math.pi * 261.63 * t)
                         + math.sin(2 * math.pi * 329.63 * t)
                         + math.sin(2 * math.pi * 392.0 * t)) / 3.0
            elif entry["id"] == "sfx_sparkle":
                value = math.sin(phase) * (
                    0.6 + 0.4 * math.sin(2 * math.pi * 13.0 * t))
        envelope = min(1.0, t / 0.01) * (1.0 - ratio) ** 0.7
        if entry["kind"] in ("ambiance", "music"):
            envelope = min(1.0, t / 0.3, (duration - t) / 0.3)
        clipped = max(-1.0, min(1.0, value * envelope * 0.8))
        samples.append(int(clipped * 32767))
    buffer = io.BytesIO()
    with wave_module.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(samples.tobytes())
    return buffer.getvalue()


def word_timings(text: str, start_s: float,
                 end_s: float) -> list[tuple[str, float, float]]:
    """Répartition proportionnelle aux caractères (déclarée)."""
    words = text.split()
    if not words or end_s <= start_s:
        return []
    weights = [len(word) + 1 for word in words]
    total = sum(weights)
    cursor = start_s
    timings = []
    for word, weight in zip(words, weights):
        span = (end_s - start_s) * weight / total
        timings.append((word, cursor, cursor + span))
        cursor += span
    return timings
