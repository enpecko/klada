import json
from datetime import date
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API_URL = "https://oris.ceskyorientak.cz/API/"


class OrisApiError(Exception):
    """The ORIS API could not return a usable response."""


def _request(params):
    url = f"{API_URL}?{urlencode({'format': 'json', **params})}"
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "KladaApp/0.1"},
    )
    try:
        with urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise OrisApiError("ORIS API se nepodařilo kontaktovat nebo vrátilo neplatný JSON.") from exc

    if not isinstance(payload, dict) or payload.get("Status") != "OK":
        raise OrisApiError("ORIS API vrátilo chybu nebo neočekávanou odpověď.")
    return payload.get("Data")


def _collection_values(data):
    """ORIS returns collections as keyed objects; empty collections may be []."""
    if isinstance(data, dict):
        return [item for item in data.values() if isinstance(item, dict)]
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if data in (None, ""):
        return []
    raise OrisApiError("ORIS API vrátilo neočekávaný formát kolekce.")


def get_event_list(date_from: date, date_to: date):
    data = _request(
        {
            "method": "getEventList",
            "sport": 1,
            "datefrom": date_from.isoformat(),
            "dateto": date_to.isoformat(),
        }
    )
    return _collection_values(data)


def get_event(oris_id: int):
    data = _request({"method": "getEvent", "id": oris_id})
    if not isinstance(data, dict):
        raise OrisApiError(f"ORIS API nevrátilo detail závodu {oris_id}.")
    return data


def get_event_categories(event_data):
    return _collection_values(event_data.get("Classes", {}))


def get_event_discipline(event_data):
    """Return the ORIS discipline ID and Czech name from an event record."""
    discipline = event_data.get("Discipline")
    if not isinstance(discipline, dict):
        return None, ""
    try:
        discipline_id = int(discipline.get("ID"))
    except (TypeError, ValueError):
        discipline_id = None
    discipline_name = str(discipline.get("NameCZ") or "").strip()[:100]
    return discipline_id, discipline_name


def get_event_results(oris_id: int):
    data = _request({"method": "getEventResults", "eventid": oris_id})
    return _collection_values(data)


def get_user_event_entries(oris_id: int, date_from: date, date_to: date):
    data = _request(
        {
            "method": "getUserEventEntries",
            "userid": oris_id,
            "datefrom": date_from.isoformat(),
            "dateto": date_to.isoformat(),
        }
    )
    if isinstance(data, dict):
        entries = []
        for key, item in data.items():
            if not isinstance(item, dict):
                raise OrisApiError("ORIS API vrátilo neočekávaný formát přihlášek osoby.")
            entry = dict(item)
            entry.setdefault("_oris_collection_key", key)
            entries.append(entry)
        return entries
    return _collection_values(data)

