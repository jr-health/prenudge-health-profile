"""Build app-provider coverage from measured-indicator metadata."""

from collections import defaultdict


def apps_overview(providers, scoped_profiles, locale):
    other_locale = "en" if locale == "de" else "de"

    def localized(entry, field):
        return (entry.get(locale) or {}).get(field) or (entry.get(other_locale) or {}).get(field)

    totals = {}
    coverage = {}
    for scope in ("minimalset", "extended"):
        totals[scope] = 0
        coverage[scope] = defaultdict(list)
        for category in scoped_profiles[scope]["categories"]:
            category_title = localized(category, "title")
            for dimension in category["dimensions"]:
                for observation in dimension["observations"]:
                    totals[scope] += 1
                    indicator = (category_title, localized(observation, "title"))
                    provider_keys = {
                        key
                        for language in (locale, other_locale)
                        for instrument in (observation.get(language) or {}).get("measurement-instrument", [])
                        for key in (instrument.get("app-providers") or [])
                    }
                    for key in provider_keys:
                        coverage[scope][key].append(indicator)

    rows = []
    for provider in providers:
        key = localized(provider, "key")
        rows.append({
            "name": localized(provider, "name"),
            "app": localized(provider, "app-name"),
            "indicators": {scope: coverage[scope].get(key, []) for scope in totals},
        })

    return sorted(rows, key=lambda row: (row["name"] or "").casefold()), totals
