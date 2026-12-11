"""
Renders the GitHub Pages Explore, Downloads, Questionnaires and Apps pages via Jinja2
templates.

Unlike render_html.py/render_doc.py, version/generated/release-base are not read from
health-profile.json in the checkout — pages.yml resolves them from the actual GitHub
Release at build time (see Design-Entscheidung 5 in doc/github-actions-plan.md) and
passes them in as CLI args. health-profile.json itself IS read (via --profile) to embed
the sunburst/browse partial on the Explore page (Phase C, interactive-catalogue-plan.md) —
pages.yml points --profile at the freshly downloaded release asset in _site/, not the
possibly-stale repo checkout.

The pages share one sidebar layout via Jinja2 template inheritance
(render/templates/_base.{de,en}.html.j2).

Templates:  render/templates/_base.{de,en}.html.j2        (shared sidebar/shell)
            render/templates/index.{de,en}.html.j2          (Explore)
            render/templates/downloads.{de,en}.html.j2       (Downloads)
            render/templates/questionnaires.{de,en}.html.j2 (Questionnaires)
            render/templates/apps.{de,en}.html.j2           (Apps)
            render/templates/_browse_table.{de,en}.html.j2 (embedded on Explore, shared
                                                             with browse.{de,en}.html.j2)
Output:     index.html          (English Explore page, served at the Pages root)
            index.de.html
            downloads.en.html
            downloads.de.html
            questionnaires.en.html
            questionnaires.de.html
            apps.en.html
            apps.de.html

Usage:
    python scripts/render_index.py --version 0.1.2 --generated 2026-08-13 \
        --release-base https://github.com/jr-health/prenudge-health-profile/releases/latest/download \
        --profile health-profile.json --out-dir _site

Requires:
    pip install jinja2
"""

import argparse
import json
from pathlib import Path
from shutil import copyfile
from jinja2 import Environment, FileSystemLoader

from apps import apps_overview
from consolidate import SCOPES, filter_tree
# The Explore page embeds the browse table partial, which uses md_html - share
# render_html.py's filter instead of keeping a second copy (scripts/ is on
# sys.path when run as `python scripts/render_index.py`).
from render_html import md_html
from questionnaires import questionnaire_rows

ROOT = Path(__file__).parent.parent
TEMPLATES_DIR = ROOT / "render" / "templates"

# One entry per rendered page. "out" for the English Explore page is unsuffixed
# because it's served at the Pages root; every other page follows the {name}.{locale}.html
# convention already used by the browse pages.
PAGES = [
    {"name": "index", "locale": "en", "active": "explore", "out": "index.html"},
    {"name": "index", "locale": "de", "active": "explore", "out": "index.de.html"},
    {"name": "downloads", "locale": "en", "active": "downloads", "out": "downloads.en.html"},
    {"name": "downloads", "locale": "de", "active": "downloads", "out": "downloads.de.html"},
    {"name": "questionnaires", "locale": "en", "active": "questionnaires", "out": "questionnaires.en.html"},
    {"name": "questionnaires", "locale": "de", "active": "questionnaires", "out": "questionnaires.de.html"},
    {"name": "apps", "locale": "en", "active": "apps", "out": "apps.en.html"},
    {"name": "apps", "locale": "de", "active": "apps", "out": "apps.de.html"},
]


def nav_href(name, locale):
    return next(p["out"] for p in PAGES if p["name"] == name and p["locale"] == locale)


def main():
    parser = argparse.ArgumentParser(description="Render the GitHub Pages catalogue pages")
    parser.add_argument("--version", required=True, help="Release version, e.g. 0.1.2")
    parser.add_argument("--generated", required=True, help="Generated date, e.g. 2026-08-13")
    parser.add_argument("--release-base", required=True, help="Base URL for release download assets")
    parser.add_argument("--profile", default=str(ROOT / "health-profile.json"),
                         help="health-profile.json to embed the browse table on the Explore page")
    parser.add_argument("--out-dir", default=str(ROOT / "_site"), help="Output directory")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    profile = json.loads(Path(args.profile).read_text(encoding="utf-8"))
    scoped_profiles = {
        scope: {"categories": filter_tree(profile["categories"], scope)}
        for scope in SCOPES
    }

    # Older release checkouts may not provide the script that the switch uses.
    scope_script = out_dir / "render" / "scope.js"
    if not scope_script.is_file():
        scope_script.parent.mkdir(parents=True, exist_ok=True)
        copyfile(ROOT / "render" / "scope.js", scope_script)

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["md_html"] = md_html

    for page in PAGES:
        locale = page["locale"]
        template_name = f"{page['name']}.{locale}.html.j2"
        context = {}
        if page["name"] == "questionnaires":
            context = {
                "questionnaires_by_scope": {
                    scope: questionnaire_rows(scoped_profile, locale)
                    for scope, scoped_profile in scoped_profiles.items()
                },
            }
        elif page["name"] == "apps":
            providers, totals = apps_overview(profile.get("data_providers") or [], scoped_profiles, locale)
            context = {"providers": providers, "totals": totals}
        template = env.get_template(template_name)
        content = template.render(
            locale=locale,
            version=args.version,
            generated=args.generated,
            release_base=args.release_base,
            profile=profile,
            active=page["active"],
            base_path="",
            href_en=nav_href(page["name"], "en"),
            href_de=nav_href(page["name"], "de"),
            nav_explore_href=nav_href("index", page["locale"]),
            nav_downloads_href=nav_href("downloads", page["locale"]),
            nav_sunburst_href=f"render/sunburst.{page['locale']}.html",
            nav_table_href=f"render/browse.{page['locale']}.html",
            **context,
        )
        out_path = out_dir / page["out"]
        out_path.write_text(content, encoding="utf-8")
        print(f"  Written: {out_path}")


if __name__ == "__main__":
    main()
