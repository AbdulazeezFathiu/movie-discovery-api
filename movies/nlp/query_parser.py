"""
Turn a natural-language movie request into hard filters plus
a free-text theme.

    "90s sci-fi under 2 hours with a twist ending"
    -> genres:  Science Fiction
       years:   1990-1999
       runtime: <= 120 min
       theme:   "twist ending"

The filters are applied in the database; the theme goes to
hybrid search. Rules are plain regular expressions so every
interpretation is predictable, testable and explained back to
the user in the API response.
"""

import re
from dataclasses import dataclass, field

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
}

# Phrase -> TMDB genre names. Longer phrases are matched first.
GENRE_PHRASES = {
    "sci-fi": ["Science Fiction"],
    "scifi": ["Science Fiction"],
    "sci fi": ["Science Fiction"],
    "science fiction": ["Science Fiction"],
    "rom-com": ["Romance", "Comedy"],
    "romcom": ["Romance", "Comedy"],
    "romantic comedy": ["Romance", "Comedy"],
    "romantic": ["Romance"],
    "romance": ["Romance"],
    "love story": ["Romance"],
    "comedy": ["Comedy"],
    "comedies": ["Comedy"],
    "funny": ["Comedy"],
    "horror": ["Horror"],
    "scary": ["Horror"],
    "slasher": ["Horror"],
    "action": ["Action"],
    "martial arts": ["Action"],
    "adventure": ["Adventure"],
    "animated": ["Animation"],
    "animation": ["Animation"],
    "cartoon": ["Animation"],
    "anime": ["Animation"],
    "crime": ["Crime"],
    "heist": ["Crime"],
    "gangster": ["Crime"],
    "mafia": ["Crime"],
    "documentary": ["Documentary"],
    "documentaries": ["Documentary"],
    "drama": ["Drama"],
    "dramas": ["Drama"],
    "fantasy": ["Fantasy"],
    "historical": ["History"],
    "history": ["History"],
    "period piece": ["History"],
    "musical": ["Music"],
    "music": ["Music"],
    "mystery": ["Mystery"],
    "whodunit": ["Mystery"],
    "thriller": ["Thriller"],
    "thrillers": ["Thriller"],
    "war movie": ["War"],
    "war film": ["War"],
    "war drama": ["War", "Drama"],
    "ww2": ["War"],
    "wwii": ["War"],
    "world war": ["War"],
    "western": ["Western"],
    "westerns": ["Western"],
    "family movie": ["Family"],
    "family film": ["Family"],
    "family-friendly": ["Family"],
    "family friendly": ["Family"],
    "animated family": ["Animation", "Family"],
    "for the whole family": ["Family"],
    "for the family": ["Family"],
    "for kids": ["Family"],
    "kids movie": ["Family"],
}

LANGUAGES = {
    "english": "en",
    "korean": "ko",
    "japanese": "ja",
    "french": "fr",
    "spanish": "es",
    "german": "de",
    "italian": "it",
    "chinese": "zh",
    "mandarin": "zh",
    "cantonese": "cn",
    "hindi": "hi",
    "bollywood": "hi",
    "russian": "ru",
    "portuguese": "pt",
    "brazilian": "pt",
    "swedish": "sv",
    "danish": "da",
    "norwegian": "no",
    "dutch": "nl",
    "thai": "th",
    "indonesian": "id",
    "persian": "fa",
    "turkish": "tr",
}

HIGHLY_RATED = 7.0

# Words that carry no meaning once filters are removed
FILLER = {
    "a", "an", "the", "movie", "movies", "film", "films", "flick",
    "from", "in", "of", "with", "and", "or", "that", "is", "set",
    "made", "released", "long", "language", "show", "me", "find",
    "some", "something", "any", "good", "great", "best", "i",
    "want", "to", "watch", "like", "one", "s", "era",
    "old", "classic", "vintage",
}


@dataclass
class ParsedQuery:
    text: str
    theme: str = ""
    genres: list = field(default_factory=list)
    year_min: int = None
    year_max: int = None
    runtime_min: int = None
    runtime_max: int = None
    language: str = None
    rating_min: float = None
    matched: list = field(default_factory=list)

    @property
    def has_filters(self):
        return bool(self.constraints())

    def constraints(self):
        values = {
            "genres": self.genres or None,
            "year_min": self.year_min,
            "year_max": self.year_max,
            "runtime_min": self.runtime_min,
            "runtime_max": self.runtime_max,
            "language": self.language,
            "rating_min": self.rating_min,
        }
        return {k: v for k, v in values.items() if v is not None}

    def explain(self):
        """
        Human-readable interpretation, returned by the API.
        """
        parts = []

        if self.genres:
            parts.append(" + ".join(self.genres))

        if self.year_min and self.year_max:
            if self.year_min == self.year_max:
                parts.append(f"released in {self.year_min}")
            else:
                parts.append(f"released {self.year_min}-{self.year_max}")
        elif self.year_min:
            parts.append(f"released {self.year_min} or later")
        elif self.year_max:
            parts.append(f"released {self.year_max} or earlier")

        if self.runtime_min and self.runtime_max:
            parts.append(
                f"{self.runtime_min}-{self.runtime_max} minutes"
            )
        elif self.runtime_max:
            parts.append(f"at most {self.runtime_max} minutes")
        elif self.runtime_min:
            parts.append(f"at least {self.runtime_min} minutes")

        if self.language:
            parts.append(f"original language: {self.language}")

        if self.rating_min is not None:
            parts.append(f"rated {self.rating_min:g}+")

        if self.theme:
            parts.append(f'about "{self.theme}"')

        return ", ".join(parts)


def decade_start(token):
    """
    "90s" -> 1990, "1990s" -> 1990, "2000s" -> 2000, "10s" -> 2010
    """
    digits = token.rstrip("'s").rstrip("’")

    if len(digits) == 4:
        return int(digits)

    two = int(digits)

    return 2000 + two if two <= 20 else 1900 + two


def parse_hours(amount):
    amount = amount.strip().lower()

    if amount in NUMBER_WORDS:
        return NUMBER_WORDS[amount]

    return float(amount)


class _Parser:
    def __init__(self, text, reference_year):
        self.result = ParsedQuery(text=text)
        self.reference_year = reference_year
        # Work on a lowercase copy; matched spans are blanked out
        self.rest = " " + text.lower() + " "

    def take(self, pattern, handler):
        """
        Find every match of pattern, call handler(match), and
        remove the matched text from what's left of the query.
        """
        def replace(match):
            if handler(match) is False:
                return match.group(0)
            self.result.matched.append(match.group(0).strip())
            return " "

        self.rest = re.sub(pattern, replace, self.rest)

    def parse(self):
        r = self.result

        # Years
        decade = r"((?:19|20)?\d0)(?:'|’)?s"

        def decade_range(m):
            first = decade_start(m.group(1))
            last = decade_start(m.group(2)) + 9
            r.year_min, r.year_max = first, last

        self.take(
            rf"\b(?:the\s+)?{decade}\s*(?:or|and|to|-)\s*(?:the\s+)?{decade}\b",
            decade_range,
        )

        def decade_single(m):
            start = decade_start(m.group(1))
            r.year_min, r.year_max = start, start + 9

        self.take(rf"\b(?:from\s+)?(?:the\s+)?{decade}\b", decade_single)

        def between(m):
            r.year_min, r.year_max = sorted(
                (int(m.group(1)), int(m.group(2)))
            )

        self.take(
            r"\bbetween\s+((?:19|20)\d\d)\s+and\s+((?:19|20)\d\d)\b",
            between,
        )

        def before(m):
            r.year_max = int(m.group(2)) - 1

        self.take(
            r"\b(before|pre-?|older than)\s*((?:19|20)\d\d)\b", before
        )

        def after(m):
            year = int(m.group(2))
            r.year_min = year + 1 if m.group(1) == "after" else year

        self.take(
            r"\b(after|since|post-?)\s*((?:19|20)\d\d)\b", after
        )

        def exact_year(m):
            r.year_min = r.year_max = int(m.group(1))

        self.take(r"\b(?:in\s+|from\s+)?((?:19|20)\d\d)\b", exact_year)

        def recent(m):
            if r.year_min is None:
                r.year_min = self.reference_year - 7

        # Not plain "new": it would catch "New York"
        self.take(
            r"\b(recent|newer|latest|new release)s?\b", recent
        )

        # Runtime
        hours = r"(\d+(?:\.\d+)?|one|two|three|four|five)"

        def runtime(m):
            word, amount, half, unit = m.groups()
            value = parse_hours(amount) + (0.5 if half else 0)
            minutes = round(value * 60) if unit.startswith("h") else round(value)

            if word in ("under", "less than", "shorter than", "at most", "below", "max"):
                r.runtime_max = minutes
            else:
                r.runtime_min = minutes

        self.take(
            rf"\b(under|less than|shorter than|at most|below|max|"
            rf"over|more than|longer than|at least)\s+{hours}"
            rf"(\s+and\s+a\s+half)?\s*(hours?|hrs?|minutes?|mins?)\b"
            rf"(?:\s+long)?",
            runtime,
        )

        def runtime_or_less(m):
            amount, half, unit, direction = m.groups()
            value = parse_hours(amount) + (0.5 if half else 0)
            minutes = round(value * 60) if unit.startswith("h") else round(value)

            if direction in ("less", "shorter", "under", "max"):
                r.runtime_max = minutes
            else:
                r.runtime_min = minutes

        self.take(
            rf"\b{hours}(\s+and\s+a\s+half)?\s*(hours?|hrs?|minutes?|mins?)"
            rf"\s+(?:or\s+)?(less|shorter|under|max|more|longer|over)\b",
            runtime_or_less,
        )

        def short(m):
            if r.runtime_max is None:
                r.runtime_max = 90

        self.take(r"\bshort\b", short)

        # Rating
        def rating_number(m):
            r.rating_min = float(m.group(1))

        self.take(
            r"\brated\s+(?:above|over|at least|\+)?\s*(\d+(?:\.\d+)?)"
            r"(?:\s*/\s*10)?\b(?:\s+or\s+(?:more|higher|above))?",
            rating_number,
        )

        def highly(m):
            r.rating_min = HIGHLY_RATED

        self.take(
            r"\b(highly|top|well|critically)[\s-]+(rated|reviewed|acclaimed)\b"
            r"|\bacclaimed\b",
            highly,
        )

        # Language ("korean", "french-language", "in hindi")
        names = "|".join(sorted(LANGUAGES, key=len, reverse=True))

        def language(m):
            if r.language is None:
                r.language = LANGUAGES[m.group(1)]

        self.take(
            rf"\b(?:in\s+)?({names})(?:[\s-]+language)?\b", language
        )

        # Genres, longest phrases first
        for phrase in sorted(GENRE_PHRASES, key=len, reverse=True):
            def genre(m, phrase=phrase):
                for name in GENRE_PHRASES[phrase]:
                    if name not in r.genres:
                        r.genres.append(name)

            self.take(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", genre)

        # Whatever is left is the theme
        words = re.findall(r"[a-z0-9']+", self.rest)
        theme = [w for w in words if w not in FILLER]

        # Drop leading/trailing connector words like "about"
        while theme and theme[0] in {"about", "where", "which", "who"}:
            theme.pop(0)

        r.theme = " ".join(theme)

        return r


def parse_query(text, reference_year=2017):
    """
    Parse a movie request. `reference_year` anchors words like
    "recent" (the newest release year in the catalogue).
    """
    if not isinstance(text, str) or not text.strip():
        return ParsedQuery(text=text or "")

    return _Parser(text.strip(), reference_year).parse()
