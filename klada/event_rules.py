import re
import unicodedata


EXCLUDED_ORIS_DISCIPLINE_IDS = frozenset({5, 6, 10, 12, 13, 15, 17, 20})
_TEAM_EVENT_TERMS = re.compile(
    r"(?:^|[^a-z0-9])(?:stafet\w*|druzstv\w*|relay\w*|team\w*|klub\w*|"
    r"oblastn\w*\s+vyber\w*)(?:$|[^a-z0-9])"
)
_NON_RACE_EVENT_TERMS = re.compile(
    r"(?:^|[^a-z0-9])(?:skolen\w*|workshop\w*|seminar\w*|soustreden\w*|"
    r"kemp\w*|camp\w*|kurz\w*|trenink\w*)(?:$|[^a-z0-9])"
)


def _normalize_name(name):
    normalized_name = unicodedata.normalize("NFKD", name or "")
    return "".join(
        character for character in normalized_name if not unicodedata.combining(character)
    ).casefold()


def is_excluded_oris_event_data(event_data):
    discipline = event_data.get("Discipline")
    discipline_id = None
    if isinstance(discipline, dict):
        try:
            discipline_id = int(discipline.get("ID"))
        except (TypeError, ValueError):
            pass

    normalized_name = _normalize_name(event_data.get("Name"))
    is_non_race_name = bool(_NON_RACE_EVENT_TERMS.search(normalized_name))
    if discipline_id is not None:
        return discipline_id in EXCLUDED_ORIS_DISCIPLINE_IDS or is_non_race_name
    return is_non_race_name or bool(_TEAM_EVENT_TERMS.search(normalized_name))
