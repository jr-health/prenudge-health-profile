"""Collect the questionnaire metadata for the GitHub Pages table."""

import re
from urllib.parse import urlsplit


SOURCE_TYPE = "Questionnaire · manual (self-reported)"
# Some entries use the manual source type for self-measurements, guidelines
# or individual questions whose parent questionnaire is unnamed.
GENERIC_INSTRUMENT = re.compile(
    r"selbst(?:angaben|mess.*|[- ]gemessene werte| definierte frage)|blutdruckselbstmessung"
    r"|(?:nicht standardisierte|unstandardisierte|validerte|validierte)\s+frage.*"
    r"|frage (?:aus|die|nach) .*|österreichische[n]? ernährungsempfehlungen.*"
    r"|statistik austria|isced-level.*",
    re.IGNORECASE,
)
ATHIS_EDITION = re.compile(r"\bATHIS\b.*?\b(20\d{2})\b", re.IGNORECASE)


def questionnaire_instruments(observation):
    return [
        instrument for instrument in observation.get("measurement-instrument", [])
        if instrument.get("source-type") == SOURCE_TYPE
    ]


def instrument_name(instrument):
    return (instrument.get("device") or instrument.get("questionnaire") or "").strip()


def web_url(value):
    value = (value or "").strip()
    if not re.fullmatch(r"https?://[^\s<>]+", value):
        return ""
    try:
        return value if urlsplit(value).hostname else ""
    except ValueError:
        return ""


def questionnaire_rows(profile, locale):
    rows = {}
    other_locale = "en" if locale == "de" else "de"
    for category in profile["categories"]:
        category_title = (category.get(locale) or {}).get("title") or (category.get(other_locale) or {}).get("title")
        for dimension in category["dimensions"]:
            for observation in dimension["observations"]:
                localized = observation.get(locale) or {}
                fallback = observation.get(other_locale) or {}
                indicator = (category_title, localized.get("title") or fallback.get("title"))
                instruments = questionnaire_instruments(localized)
                fallback_instruments = questionnaire_instruments(fallback)
                if len(instruments) == len(fallback_instruments) == 1:
                    # The observation has a single questionnaire entry in each language.
                    instrument, other = instruments[0], fallback_instruments[0]
                    name = instrument_name(instrument) or instrument_name(other)
                    key_name = instrument_name(instrument if locale == "de" else other) or name
                    add_instrument(rows, name, key_name, instrument, other, indicator)
                else:
                    for instrument in instruments + fallback_instruments:
                        name = instrument_name(instrument)
                        add_instrument(rows, name, name, instrument, {}, indicator)
    return sorted(rows.values(), key=lambda row: row["name"].casefold())


def add_instrument(rows, name, key_name, instrument, fallback, indicator):
    fhir_links = set()  # questionnaire links: decide whether and how the row is listed
    all_links = {}      # every IG link (questionnaire, maps, profiles) in metadata order
    for entry in (instrument, fallback):
        for raw in entry.get("pn-fhir-ig-links") or []:
            link = web_url(raw)
            if link:
                all_links[link] = None
            if re.search(r"/Questionnaire-[^/]+\.html$", urlsplit(link).path):
                fhir_links.add(link)
    if not fhir_links and (not name or GENERIC_INSTRUMENT.fullmatch(name)):
        return

    edition = ATHIS_EDITION.search(key_name)
    if edition:
        key = f"athis {edition.group(1)}"
    elif key_name:
        key = " ".join(key_name.split()).casefold()
    else:
        key = tuple(sorted(fhir_links))
    row = rows.setdefault(key, {
        "name": name,
        "indicators": {},
        "sources": {},
        "fhir_links": {},
        "licence_statuses": set(),
        "licence_links": set(),
    })
    if edition and len(name) > len(row["name"]):
        row["name"] = name
    if any(indicator):
        row["indicators"][indicator] = None
    row["fhir_links"].update(all_links)
    for entry in (instrument, fallback):
        licence = entry.get("licence-required")
        if isinstance(licence, bool):
            row["licence_statuses"].add(licence)
        licence_link = web_url(entry.get("licence-link"))
        if licence_link:
            row["licence_links"].add(licence_link)
        for source in entry.get("sources", []):
            link = web_url(source.get("system"))
            description = (source.get("source-description") or "").strip()
            source_key = link or description
            sources = row["sources"]
            if source_key and (source_key not in sources or not sources[source_key][1]):
                sources[source_key] = (link, description)
