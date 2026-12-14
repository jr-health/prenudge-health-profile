"""
Validates referential integrity across all Health Profile JSON collections.

Checks:
  - No duplicate keys within a collection
  - dimension.category  -> valid category key
  - observation.dimension -> valid dimension key
  - observation.category  -> valid category key
  - de.key == en.key for every entry (i18n:duplicate consistency)
  - file name == key (Sveltia does not rename a file when its key changes)
  - observation.category == category of its dimension (both are set in the editor)
  - no legacy instrument fields (pn-fhir-ig-link -> pn-fhir-ig-links)
  - Literaturverzeichnis lines (`reference` field): informational notes only, never
    counted as warnings, so a typo there cannot block a release (--strict)

Usage:
    python scripts/validate.py
    python scripts/validate.py --strict   # exit code 1 on any warning
"""

import json
import re
import argparse
from pathlib import Path

from references import iter_reference_items, resolve, URL_TOKEN

ROOT = Path(__file__).parent.parent

COLLECTIONS = {
    "categories":  "hp-categories",
    "dimensions":  "hp-dimensions",
    "observations": "hp-observations",
    "data_providers": "data-provider",
}


def load_collection(folder: str) -> list[dict]:
    entries = []
    for path in sorted((ROOT / folder).glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            data = {}
            _error(f"Invalid JSON in {path.name}: {e}")
        data["_file"] = path.name
        entries.append(data)
    return entries


errors: list[str] = []
warnings: list[str] = []


def _error(msg: str):
    errors.append(msg)
    print(f"  ERROR   {msg}")


def _warn(msg: str):
    warnings.append(msg)
    print(f"  WARNING {msg}")


def key_of(entry: dict) -> str:
    return entry.get("de", {}).get("key") or entry.get("en", {}).get("key", "")


def check_duplicate_keys(name: str, entries: list[dict]):
    seen: dict[str, str] = {}
    for e in entries:
        k = key_of(e)
        if not k:
            _error(f"[{name}] {e.get('_file')} has no key field")
            continue
        if k in seen:
            _error(f"[{name}] duplicate key '{k}' in {e['_file']} (first seen in {seen[k]})")
        else:
            seen[k] = e["_file"]


def check_locale_key_mismatch(name: str, entries: list[dict]):
    for e in entries:
        de_key = e.get("de", {}).get("key")
        en_key = e.get("en", {}).get("key")
        if de_key and en_key and de_key != en_key:
            _error(f"[{name}] {e['_file']}: de.key '{de_key}' != en.key '{en_key}'")


def check_file_name_matches_key(name: str, entries: list[dict]):
    """Sveltia sets the file name from `key` only when an entry is created; a later key
    change leaves the old file name behind. Keys are referenced by the FHIR IG and apps."""
    for e in entries:
        k = key_of(e)
        if k and e["_file"] != f"{k}.json":
            _warn(f"[{name}] {e['_file']}: file name differs from key '{k}' (rename to {k}.json)")


# Fields replaced in the schema; an editor session started before the change
# still writes them (and drops the new field). Old name -> new name.
LEGACY_INSTRUMENT_FIELDS = {"pn-fhir-ig-link": "pn-fhir-ig-links"}


def check_legacy_instrument_fields(observations: list[dict]):
    for o in observations:
        for loc in ("de", "en"):
            for mi in o.get(loc, {}).get("measurement-instrument") or []:
                for old, new in LEGACY_INSTRUMENT_FIELDS.items():
                    if old in mi:
                        _warn(f"[observations] {o['_file']} ({loc}): legacy field '{old}' - use '{new}' "
                              f"(editor opened before the schema change? reload it)")


def check_dimension_category(observations: list[dict], dimensions: list[dict]):
    dim_category = {key_of(d): (d.get("de", {}).get("category") or d.get("en", {}).get("category"))
                    for d in dimensions}
    for o in observations:
        for loc in ("de", "en"):
            dim = o.get(loc, {}).get("dimension")
            cat = o.get(loc, {}).get("category")
            if dim in dim_category and cat and dim_category[dim] != cat:
                _warn(f"[observations] {o['_file']} ({loc}): category '{cat}' differs from "
                      f"category '{dim_category[dim]}' of its dimension '{dim}'")


def check_references(
    name: str,
    entries: list[dict],
    field: str,
    target_name: str,
    target_keys: set[str],
    required: bool = True,
):
    for e in entries:
        ref = e.get("de", {}).get(field) or e.get("en", {}).get(field)
        if not ref:
            if required:
                _warn(f"[{name}] {e['_file']} (key='{key_of(e)}'): missing '{field}'")
            continue
        if ref not in target_keys:
            _error(
                f"[{name}] {e['_file']} (key='{key_of(e)}'): "
                f"'{field}' = '{ref}' not found in [{target_name}]"
            )

YEAR_RE = re.compile(r"(?<![A-Za-z0-9])((?:19|20)\d\d[a-z]?|n\.d\.(?:-[a-z])?)(?=[.\s])")


def check_reference_lines(observations: list[dict]):
    """Notes (not warnings) on the `reference` fields: missing year, [URL] without a URL,
    and near-duplicates (same author + year, different text)."""
    by_author_year: dict[str, set[str]] = {}
    for obs in observations:
        for loc in ("de", "en"):
            for item, url_field in iter_reference_items(obs.get(loc) or {}):
                where = f"{obs['_file']} ({loc})"
                has_url = str(item.get(url_field) or "").lower().startswith("http")
                finished = resolve(item, url_field)
                if not finished:
                    continue  # empty or still the CMS template
                raw = " ".join(str(item.get("reference") or "").split())
                if URL_TOKEN in raw and not has_url:
                    print(f"  NOTE    [reference] {where}: uses {URL_TOKEN} but the entry has no URL: {finished[:60]}")
                m = YEAR_RE.search(finished)
                if not m:
                    print(f"  NOTE    [reference] {where}: no year (use n.d.): {finished[:60]}")
                    continue
                author = finished[:m.start()].strip().rstrip(".").casefold()
                by_author_year.setdefault(f"{author} {m.group(1)}", set()).add(finished)
    for key, texts in sorted(by_author_year.items()):
        if len(texts) > 1:
            print(f"  NOTE    [reference] same author/year '{key}' with {len(texts)} different texts - "
                  f"different publications (add a/b) or inconsistent wording?")
            for t in sorted(texts):
                print(f"            - {t[:110]}")


def main():
    parser = argparse.ArgumentParser(description="Validate Health Profile referential integrity")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 on warnings too")
    args = parser.parse_args()

    print("Loading collections...")
    categories   = load_collection(COLLECTIONS["categories"])
    dimensions   = load_collection(COLLECTIONS["dimensions"])
    observations = load_collection(COLLECTIONS["observations"])
    providers    = load_collection(COLLECTIONS["data_providers"])

    cat_keys  = {key_of(e) for e in categories}
    dim_keys  = {key_of(e) for e in dimensions}

    print("\nChecking for duplicate keys...")
    check_duplicate_keys("categories",    categories)
    check_duplicate_keys("dimensions",    dimensions)
    check_duplicate_keys("observations",  observations)
    check_duplicate_keys("data_providers", providers)

    print("Checking de.key == en.key consistency...")
    check_locale_key_mismatch("categories",    categories)
    check_locale_key_mismatch("dimensions",    dimensions)
    check_locale_key_mismatch("observations",  observations)
    check_locale_key_mismatch("data_providers", providers)

    print("Checking file name == key...")
    check_file_name_matches_key("categories",    categories)
    check_file_name_matches_key("dimensions",    dimensions)
    check_file_name_matches_key("observations",  observations)
    check_file_name_matches_key("data_providers", providers)

    print("Checking references...")
    check_references("dimensions",   dimensions,   "category",  "categories",  cat_keys)
    check_references("observations", observations, "dimension", "dimensions",  dim_keys, required=False)  # optional, being phased out
    check_references("observations", observations, "category",  "categories",  cat_keys)
    check_dimension_category(observations, dimensions)
    check_legacy_instrument_fields(observations)

    print("Checking Literaturverzeichnis references (notes only)...")
    check_reference_lines(observations)

    print()
    if not errors and not warnings:
        print("OK — no issues found.")
        return

    print(f"{'='*50}")
    print(f"  {len(errors)} error(s), {len(warnings)} warning(s)")

    if errors or (args.strict and warnings):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
