"""
One-off, multi-language data pipeline for ovos-skill-recipe-helper.

Fetches recipes from each native language's own Wikibooks Cookbook-
equivalent, parses the per-language recipe infobox template plus
Ingredients/Steps sections into a common structured shape, and writes
data/recipes_<lang>.json.

Only the three cookbooks the skill ships are covered here - en-us,
da-dk, de-de (see DEVELOPMENT.md for why). Every other language finds
these recipes through their titles, translated ahead of time by
translate_titles.py.

Per-language DISCOVERY differs (see README.md "Multi-language"
table, verified live 2026-08-21):
- en-us, de-de: category traversal (Category:Recipes /
  Kategorie:Kochbuch/ Alle Rezepte)
- da-dk: NO category tree for recipes - allpages prefix scan under
  WikiKogebogen/ instead, since recipes are manually-indexed subpages

Per-language PARSING also differs (verified live, real wikitext
samples, not assumed):
- en-us: `{{recipesummary|...}}` infobox, `== Ingredients ==`
  bulleted, `== Procedure ==` NUMBERED (`#`) steps
- da-dk: `{{Infoboks opskrift|...}}` infobox, `== Ingredienser ==`
  bulleted, `== Fremgangsmåde ==` NUMBERED (`#`) steps
- de-de: `{{:Kochbuch/_Vorlage/_RezeptBox|...}}` infobox,
  `== Zutaten ==` bulleted, `== Zubereitung ==` BULLETED (`*`) steps
  - NOT numbered, confirmed against 3 separate sample pages

A page is only kept if its infobox template is actually found during
parsing - this doubles as the filter for "is this really a recipe
page" (vs. a meta/navigation page swept up by discovery) instead of
trying to hand-enumerate non-recipe page names, and a per-language
parse-coverage percentage (pages kept / pages discovered) is logged
at the end of each run so there's a real number, not an assumption.

`steps` is stored as a JSON list of strings throughout, deliberately
never flattened into one blob - see issue #2 (step-by-step
walkthrough is out of scope for v1, but this keeps it cheap to add
later without re-parsing).

Usage: python3 build_data.py <lang-code>
e.g.:  python3 build_data.py da-dk

Not shipped with the skill - run once per language, output committed
as static data/recipes_<lang>.json. Politely rate-limited (0.5s
between page fetches) with retry-on-429 backoff and incremental
checkpointing every 50 recipes, so an interruption doesn't lose
progress. Safe to re-run - resumes from whatever's already saved.
"""
import html
import json
import re
import sys
import time
from pathlib import Path

import requests

OUTPUT_DIR = Path(__file__).resolve().parent
REQUEST_DELAY_SECONDS = 0.5
MAX_RETRIES = 5


def make_headers():
    # Wikimedia asks for a way to reach whoever runs a script; the repo's
    # issues are that place
    return {"User-Agent": "ovos-skill-recipe-helper data pipeline "
                          "(https://github.com/emkay-voice/ovos-skill-recipe-helper/issues)"}


def log(progress_file, msg):
    print(msg, flush=True)
    with open(progress_file, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def api_get(domain, params, retries=0):
    try:
        r = requests.get(f"https://{domain}/w/api.php", params=params,
                          headers=make_headers(), timeout=30)
    except requests.RequestException:
        if retries < MAX_RETRIES:
            time.sleep(2 ** retries)
            return api_get(domain, params, retries + 1)
        raise
    if r.status_code == 429:
        wait = min(60, 2 ** (retries + 2))
        time.sleep(wait)
        if retries < MAX_RETRIES:
            return api_get(domain, params, retries + 1)
        r.raise_for_status()
    r.raise_for_status()
    return r.json()


def fetch_pages_wikitext(domain, page_titles):
    """{title: wikitext} for up to 50 pages in one request - one request
    per page was slow enough to be throttled. Missing pages are left out;
    a title that redirects is followed and kept under the asked-for title."""
    data = api_get(domain, {
        "action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
        "titles": "|".join(page_titles), "redirects": 1, "format": "json", "formatversion": 2,
    })
    query = data.get("query", {})
    back = {r["to"]: r["from"] for r in query.get("redirects", [])}
    back.update({n["to"]: n["from"] for n in query.get("normalized", [])})
    out = {}
    for page in query.get("pages", []):
        revisions = page.get("revisions")
        if revisions:
            title = back.get(page["title"], page["title"])
            out[back.get(title, title)] = revisions[0]["slots"]["main"]["content"]
    return out


def discover_by_category(domain, category_title, progress_file, recurse_subcats=True, max_depth=3):
    """Recursively walks a category tree collecting article (ns=0)
    titles - used for en-us (Category:Recipes has 15 subcategories,
    confirmed during research) and de-de (Kategorie:Kochbuch/ Alle
    Rezepte, flat but large enough to need pagination)."""
    seen_cats = set()
    titles = set()

    def walk(cat, depth):
        if cat in seen_cats or depth > max_depth:
            return
        seen_cats.add(cat)
        cmcontinue = None
        while True:
            params = {
                "action": "query", "list": "categorymembers",
                "cmtitle": cat, "cmlimit": 500, "format": "json",
            }
            if cmcontinue:
                params["cmcontinue"] = cmcontinue
            data = api_get(domain, params)
            for m in data["query"]["categorymembers"]:
                if m["ns"] == 14 and recurse_subcats:  # subcategory
                    walk(m["title"], depth + 1)
                elif m["ns"] == 0 or m["ns"] == 102:  # article / Cookbook: ns
                    titles.add(m["title"])
            if "continue" in data:
                cmcontinue = data["continue"]["cmcontinue"]
                time.sleep(0.2)
            else:
                break

    walk(category_title, 0)
    log(progress_file, f"  discover_by_category({category_title!r}): "
                        f"{len(titles)} candidate pages across {len(seen_cats)} categories")
    return sorted(titles)


def discover_by_prefix(domain, prefix, progress_file):
    """Lists all subpages under a prefix - used for da-dk, which has
    no Category:Recipes-equivalent tree at all (confirmed during
    research). This will include some non-recipe meta/navigation
    subpages (e.g. WikiKogebogen/Opsætning) - those get filtered out
    downstream by the infobox-template check in parse_da_recipe(),
    not here, since hand-enumerating meta page names is fragile."""
    titles = []
    apcontinue = None
    while True:
        params = {
            "action": "query", "list": "allpages",
            "apprefix": prefix, "apnamespace": 0,
            "aplimit": 500, "format": "json",
        }
        if apcontinue:
            params["apcontinue"] = apcontinue
        data = api_get(domain, params)
        titles.extend(m["title"] for m in data["query"]["allpages"])
        cont = data.get("continue", {}).get("apcontinue")
        if not cont:
            break
        apcontinue = cont
        time.sleep(0.2)
    log(progress_file, f"  discover_by_prefix({prefix!r}): {len(titles)} candidate pages")
    return titles


# --- Per-language parsers ---
# Each returns a dict (see RECIPE_SHAPE below) or None if the page
# doesn't actually contain this language's recipe infobox template -
# that None IS the quality filter, see module docstring.

RECIPE_SHAPE = {
    "title": None, "category": None, "servings": None, "time": None,
    "difficulty": None, "ingredients": [], "steps": [],
}

INFOBOX_RE = re.compile(r"\{\{[^|{}]*[Rr]ecipesummary\s*(.*?)\n\}\}", re.DOTALL)
# NOTE: [ \t] not \s around the '=' and at the end - \s also matches
# \n, which let an EMPTY field's value silently swallow the next
# line's content into this field's capture group (found by testing
# against real da-dk/de-de pages with blank infobox fields, e.g.
# "| billede      = \n| kategori = X" - "billede" was capturing
# "| kategori = X" before this fix, confirmed via direct regex test).
#
# NOTE: field-name pattern is [^\s=|]+ , NOT [A-Za-z]+ - da-dk's own
# "sværhedsgrad" (difficulty) field name contains "æ", which
# [A-Za-z]+ silently fails to match at all (not a partial match, a
# TOTAL miss for that field - found by testing against a real page
# where "sværhedsgrad = 3" never showed up in parsed output at all).
# [^\s=|]+ is deliberately generic rather than enumerating known
# accented letters (æ/ø/å, ß, ñ, ...) - covers whatever future
# languages' field names contain without more per-language patching.
FIELD_RE = re.compile(r"^[ \t]*\|[ \t]*([^\s=|]+)[ \t]*=[ \t]*([^\n]*?)[ \t]*$", re.MULTILINE)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->")
BULLET_RE = re.compile(r"^\*\s*(.+)$", re.MULTILINE)
NUMBERED_RE = re.compile(r"^#\s*(.+)$", re.MULTILINE)
COLON_RE = re.compile(r"^:\s*(.+)$", re.MULTILINE)
WIKILINK_STRIP_RE = re.compile(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]")


FILE_LINK_RE = re.compile(r"\[\[(?:File|Image|Datei|Bild|Fil|Billede|Fichier|Archivo|Imagen|Arquivo|Ficheiro|Imagem|Bestand|Afbeelding|Immagine):(?:[^\[\]]|\[\[[^\]]*\]\])*\]\]",
                          re.IGNORECASE)
REF_RE = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", re.DOTALL | re.IGNORECASE)
# what is left of a picture once its [[File:...]] lost the brackets:
# "thumb|A caption" in front of the line's own text
PICTURE_LEFTOVER_RE = re.compile(r"^(?:(?:thumb|mini|miniatur|right|left|center|\d+px)\|)+[^']*")
PICTURE_TAIL_RE = re.compile(r"thumb\|[^|]*(?:\|\d+(?:x\d+)?px)?$")
TAG_RE = re.compile(r"</?[a-z][^>]*>", re.IGNORECASE)


def _clean_wikitext_line(text):
    """Strips [[wikilinks]] down to display text and collapses
    leftover whitespace - shared by every language's ingredient/step
    line cleanup. Also drops what is only markup when a line is read
    aloud or shown: pictures, <ref> footnotes, '''bold''' and
    ''italics'', HTML tags and entities (&nbsp;, &deg;)."""
    text = FILE_LINK_RE.sub("", text)
    text = REF_RE.sub("", text)
    text = WIKILINK_STRIP_RE.sub(r"\1", text)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)  # strip stray templates
    text = re.sub(r"\{\{[^{}]*$", "", text)       # a template cut off by the line's end
    text = PICTURE_LEFTOVER_RE.sub("", text.strip())
    text = PICTURE_TAIL_RE.sub("", text)
    text = re.sub(r"^[#*:]+\s*", "", text)        # a nested list's own marker
    text = re.sub(r"<sup>\s*o\s*</sup>", "°", text, flags=re.IGNORECASE)
    text = TAG_RE.sub("", text)
    text = text.replace("'''", "").replace("''", "")
    text = html.unescape(text).replace("\xa0", " ")
    text = re.sub(r"\|[^\s|]*", "", text)        # a stray "|word" a page left behind
    return " ".join(text.split())


def clean_recipes(recipes):
    """Runs _clean_wikitext_line over an already built recipes file
    again (the cleaning above got better after the data was built),
    dropping lines that end up empty - so nothing has to be fetched
    from Wikibooks anew. Usage: python3 build_data.py --clean"""
    for recipe in recipes.values():
        recipe["title"] = _clean_wikitext_line(recipe["title"])
        for field in ("servings", "time"):
            if recipe.get(field):
                recipe[field] = _clean_wikitext_line(recipe[field]) or None
        for field in ("ingredients", "steps"):
            recipe[field] = [line for line in map(_clean_wikitext_line, recipe[field]) if line]
    return recipes


def _extract_fields(infobox_body):
    """Splits MediaWiki template parameters on top-level '|', not
    just newline-separated '| key = value' lines - recipesummary
    turns out to ALSO appear as a single-line, pipe-separated
    one-liner on some pages (confirmed live: Cookbook:Kachumbari is
    '{{recipesummary|category=Salad recipes|servings=4|...}}' all on
    one line - the earlier newline-anchored version silently matched
    ZERO fields on this shape, not a partial match, a total miss).

    [[wikilink|display text]] pipes are protected first so they
    aren't mistaken for parameter separators - image fields commonly
    contain one, e.g. de-de's '[[Image:Foo.jpg|300px]]', confirmed on
    live Kochbuch/ Aioli.

    Also strips HTML comments used as inline usage instructions
    (de-de's template ships one per field, e.g. 'Kochbuch/ Saucen
    <!-- Name einer existierenden Kategorie -->', confirmed live) and
    normalizes empty values to None."""
    protected = []

    def _protect(m):
        protected.append(m.group(0))
        return f"\x00{len(protected) - 1}\x00"

    safe_body = re.sub(r"\[\[[^\]]*\]\]", _protect, infobox_body)

    fields = {}
    for part in safe_body.split("|"):
        part = part.replace("\n", " ")
        if "=" not in part:
            continue
        key, _, value = part.partition("=")
        key = key.strip().lower()
        if not key or " " in key:
            continue
        value = HTML_COMMENT_RE.sub("", value).strip()
        for i, original in enumerate(protected):
            value = value.replace(f"\x00{i}\x00", original)
        fields[key] = value if value else None
    return fields


def _extract_list_items(body):
    """Tries `#` numbered, then `*` bulleted, then `:` colon-indented
    (a MediaWiki definition-list idiom some da-dk pages use for
    steps instead of a real list - confirmed live on
    WikiKogebogen/A Touch of Class) - first non-empty match wins.
    Found by testing against a real 10-page da-dk sample where a
    numbered-only extraction produced only ~1/10 successful parses;
    most of the "failures" turned out to be real recipes using `:`
    or `*` instead of `#`, not actually bad pages. Shared by
    ingredients (usually `*`, but tolerant here too) and steps."""
    for pattern in (NUMBERED_RE, BULLET_RE, COLON_RE):
        items = pattern.findall(body)
        if items:
            return items
    return []


def _extract_section(wikitext, heading_names):
    """Returns the wikitext body between one of the given `==Heading==`
    names and the next `==...==` heading, or None if not found. Tries
    each heading name in order (some languages/pages vary slightly)."""
    for heading in heading_names:
        m = re.search(rf"==\s*{re.escape(heading)}\s*==\n(.*?)(?=\n==|\Z)",
                       wikitext, re.DOTALL)
        if m:
            return m.group(1)
    return None


def parse_en_recipe(title, wikitext):
    """en-us: {{recipesummary|...}}, ==Ingredients== bulleted,
    ==Procedure== NUMBERED. Verified against Cookbook:Bobotie
    (multi-line infobox) and Cookbook:Kachumbari (single-line
    infobox - same template, different formatting) live wikitext,
    2026-08-21.

    The infobox is METADATA ONLY, not the quality gate - confirmed
    some real recipe pages (e.g. de-de's Kochbuch/ Schokokuchen) have
    NO infobox at all, just the Ingredients/Procedure sections
    directly. Requiring the infobox would have silently dropped those
    as false negatives. The real gate is: both sections present and
    non-empty."""
    m = re.search(r"\{\{\s*recipesummary\b(.*?)\}\}", wikitext,
                  re.DOTALL | re.IGNORECASE)
    fields = _extract_fields(m.group(1)) if m else {}

    ing_body = _extract_section(wikitext, ["Ingredients"])
    steps_body = _extract_section(wikitext, ["Procedure"])
    if ing_body is None or steps_body is None:
        return None

    ingredients = _clean_list(ing_body)
    steps = _clean_list(steps_body)
    if not ingredients or not steps:
        return None

    return {
        "title": title.split(":", 1)[-1],
        "category": fields.get("category"),
        "servings": fields.get("servings"),
        "time": fields.get("time"),
        "difficulty": fields.get("difficulty"),
        "ingredients": ingredients,
        "steps": steps,
    }


def parse_da_recipe(title, wikitext):
    """da-dk: {{Infoboks opskrift|...}}, ==Ingredienser== bulleted,
    ==Fremgangsmåde== NUMBERED/bulleted/colon-indented (see
    _extract_list_items). Verified against
    WikiKogebogen/Teriyaki Kylling live wikitext, 2026-08-21.

    Infobox is metadata only, not the quality gate - see
    parse_en_recipe()'s docstring for why (same reasoning applies).

    DECIDED, OUT OF SCOPE (not a bug, not deferred):
    {{WikiKogebogen/Mangor|...}} is a THIRD infobox family (~20% of a
    60-page live sample, 2026-08-21) used for historical recipes
    apparently sourced from an old physical cookbook ("Mangor's
    Kogebog" per earlier research). These have NO ingredients/steps
    STRUCTURE at all - just free-flowing prose describing the dish,
    no bullets, no numbers, no colon-indents. Decided 2026-08-21 (see
    closed issue #4) to permanently exclude these from this skill:
    it's da-dk-only with no en-us/de-de equivalent, and it's prose
    content, not the ingredients+steps interaction this skill is
    built around - the right fit for this, if ever built, is a
    separate skill (e.g. an offline historical/heritage-recipe
    reader), not a special case bolted onto this one. Returns None
    for these, same as a genuine non-recipe page - no fragile
    prose-splitting heuristic needed since this is intentionally out
    of scope, not a gap to work around."""
    m = re.search(r"\{\{\s*Infoboks opskrift\b(.*?)\}\}", wikitext,
                  re.DOTALL | re.IGNORECASE)
    fields = _extract_fields(m.group(1)) if m else {}

    ing_body = _extract_section(wikitext, ["Ingredienser"])
    steps_body = _extract_section(wikitext, ["Fremgangsmåde"])
    if ing_body is None or steps_body is None:
        return None

    ingredients = _clean_list(ing_body)
    steps = _clean_list(steps_body)
    if not ingredients or not steps:
        return None

    return {
        "title": title.split("/", 1)[-1],
        "category": fields.get("kategori"),
        "servings": fields.get("portioner"),
        "time": fields.get("tid"),
        "difficulty": fields.get("sværhedsgrad"),
        "ingredients": ingredients,
        "steps": steps,
    }


def parse_de_recipe(title, wikitext):
    """de-de: {{:Kochbuch/_Vorlage/_RezeptBox|...}}, ==Zutaten==
    bulleted, ==Zubereitung== ALSO BULLETED (not numbered - confirmed
    against Aioli/Maispuffer/Schokokuchen, 2026-08-21). Steps are
    still split into a list, one bullet per step - order preserved
    from source order, just via `*` not `#`.

    Infobox is OFTEN ABSENT here (confirmed live: Kochbuch/
    Schokokuchen has none at all, just the sections directly) -
    metadata only, not the quality gate. See parse_en_recipe()'s
    docstring for the general reasoning."""
    m = re.search(r"\{\{:Kochbuch/_Vorlage/_RezeptBox\b(.*?)\}\}",
                  wikitext, re.DOTALL | re.IGNORECASE)
    fields = _extract_fields(m.group(1)) if m else {}

    ing_body = _extract_section(wikitext, ["Zutaten"])
    steps_body = _extract_section(wikitext, ["Zubereitung"])
    if ing_body is None or steps_body is None:
        return None

    ingredients = _clean_list(ing_body)
    steps = _clean_list(steps_body)
    if not ingredients or not steps:
        return None

    return {
        "title": title.split("/", 1)[-1].strip(),
        "category": fields.get("kategorie"),
        "servings": fields.get("portionen"),
        "time": fields.get("zubereitungszeit"),
        "difficulty": fields.get("schwierigkeitsgrad"),
        "ingredients": ingredients,
        "steps": steps,
    }


# --- the French, Portuguese, Spanish, Dutch and Italian cookbooks (#10) --

#: inline templates that stand for a word: {{i|beurre}}, {{ing|chocolate|cacao}},
#: {{Kb|p=tuinboon|tuinbonen}}, Danish {{ING|ris|grødris}}, {{Ingrediens|Akvavit}} and
#: {{k|Forårsløg}}, English {{cb|sugar}} -> the last unnamed parameter is what is shown
WORD_TEMPLATES = {"i", "i'", "ingrédient", "ingredient", "ingrediens", "ing", "k", "rec", "kb", "sub", "w", "wp", "lang",
                  "techniquecuisine", "ustensile", "coc", "subp", "cb"}
INLINE_TEMPLATE_RE = re.compile(r"\{\{([^{}|]+)((?:\|[^{}]*)?)\}\}")


def _template_args(args):
    """'|a|b=c|d' -> (["a", "d"], {"b": "c"})"""
    unnamed, named = [], {}
    for part in args.split("|")[1:]:
        key, eq, value = part.partition("=")
        if eq and re.fullmatch(r"[\w' ]+", key.strip()):
            named[key.strip()] = value.strip()
        else:
            unnamed.append(part.strip())
    return unnamed, named


#: the English cookbook's {{fraction|1|2}} as one sign, where there is one
FRACTIONS = {"1/2": "½", "1/3": "⅓", "2/3": "⅔", "1/4": "¼", "3/4": "¾", "1/8": "⅛", "3/8": "⅜", "5/8": "⅝", "7/8": "⅞"}


def _amount_template(name, unnamed):
    """The English cookbook's templates for amounts and temperatures, or None
    for another template. {{convert|350|F|C}} is shown as it was written,
    350 °F; the converted one is left out, as nothing here should do sums
    with somebody's recipe. {{convert|2|-|3|cm|in}} is 2 - 3 cm."""
    if name in ("convert", "convert/3", "#invoke:temperature"):
        if name.startswith("#"):        # {{#invoke:temperature|f|375}}: the unit first
            unnamed = unnamed[1:] + unnamed[:1]
        shown = []
        for part in unnamed:
            shown.append(part)
            if not re.fullmatch(r"-?[\d.,/+]+|-|–|x|×|by|to|and|or", part):
                break                   # the unit: what comes after is what to convert to
        unit = shown[-1].strip("°").upper() if shown else ""
        if unit in ("F", "C"):
            shown[-1] = f"°{unit}"
        return " ".join(shown)
    if name in ("fraction", "frac") and unnamed:
        whole, part = (unnamed[0], unnamed[1:]) if len(unnamed) == 3 else ("", unnamed)
        part = "/".join(part)
        return f"{whole}{FRACTIONS[part]}" if part in FRACTIONS else f"{whole} {part}".strip()
    if name == "cups" and unnamed:
        return f"{unnamed[0]} cups"
    if name in ("g", "kg"):
        return name
    return None


def _expand_inline_templates(text):
    """The templates the cookbooks write words and amounts with, as the
    words they show: {{i|beurre}} -> beurre, {{unité|250|g}} -> 250 g,
    {{unité|20|à=25|minutes}} -> 20 à 25 minutes. Inner ones first."""
    def expand(m):
        name = m.group(1).strip().lower()
        unnamed, named = _template_args(m.group(2))
        if name in ("unité", "unit"):
            if not unnamed:
                return ""
            to = f" à {named['à']}" if named.get("à") else ""
            return " ".join([unnamed[0] + to] + unnamed[1:])
        amount = _amount_template(name, unnamed)
        if amount is not None:
            return amount
        if name in WORD_TEMPLATES:
            return unnamed[-1].replace("_", " ") if unnamed else ""
        return m.group(0)
    for _ in range(4):
        text, n = INLINE_TEMPLATE_RE.subn(expand, text)
        if not n:
            break
    return text


def _template_params(wikitext, name):
    """The parameters of a block template ({{Artes culinarias/Datos de receta
    |ingredientes=* ... |procedimiento=# ...}}), split on its own top-level
    pipes - not those inside nested templates or links - or None."""
    m = re.search(r"\{\{\s*" + re.escape(name) + r"\s*\|", wikitext, re.IGNORECASE)
    if not m:
        return None
    braces, links, i, start, parts = 1, 0, m.end(), m.end(), []
    while i < len(wikitext) and braces:
        two = wikitext[i:i + 2]
        if two == "{{":
            braces, i = braces + 1, i + 2
        elif two == "}}":
            braces, i = braces - 1, i + 2
        elif two == "[[":
            links, i = links + 1, i + 2
        elif two == "]]":
            links, i = max(links - 1, 0), i + 2
        else:
            if wikitext[i] == "|" and braces == 1 and not links:
                parts.append(wikitext[start:i])
                start = i + 1
            i += 1
    parts.append(wikitext[start:i - 2])
    params = {}
    for part in parts:
        key, eq, value = part.partition("=")
        if eq:
            params[key.strip().lower()] = value.strip()
    return params


def _section_by_prefix(wikitext, names):
    """The body under a heading that starts with one of the names, at any
    level ("== Ingrédients (pour 4 personnes) ==", "=== Ingredientes e
    Preparo: ==="), up to the next heading of that level or higher."""
    for name in names:
        m = re.search(rf"^(=+)\s*'*\s*{re.escape(name)}[^\n]*?\1\s*$", wikitext, re.MULTILINE | re.IGNORECASE)
        if m:
            level = len(m.group(1))
            end = re.search(rf"^={{1,{level}}}[^=\n]", wikitext[m.end():], re.MULTILINE)
            return wikitext[m.end():m.end() + end.start()] if end else wikitext[m.end():]
    return None


def _clean_line(line):
    return _clean_wikitext_line(_expand_inline_templates(HTML_COMMENT_RE.sub("", line)))


def _steps(body):
    """The steps: the list, or - where they are written as a paragraph
    (some Italian and Spanish pages) - its sentences, one step each."""
    listed = _clean_list(body)
    if listed:
        return listed
    text = HTML_COMMENT_RE.sub("", body)
    text = re.sub(r"\{\{[^{}]*\}\}", lambda m: _expand_inline_templates(m.group(0))
                  if INLINE_TEMPLATE_RE.fullmatch(m.group(0)) and _expand_inline_templates(m.group(0)) != m.group(0)
                  else "", text)
    text = " ".join(line for line in text.splitlines() if line.strip() and not line.lstrip().startswith(("=", "[[Cat")))
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý])", _clean_wikitext_line(text))
    return [s for s in sentences if len(s) > 3]


def _clean_list(body, pattern=None):
    lines = pattern.findall(body) if pattern else _extract_list_items(body)
    return [line for line in map(_clean_line, lines) if line]


def _title_of(page):
    """'Livre de cuisine/Mousse au chocolat (3)' -> 'Mousse au chocolat'."""
    return re.sub(r"\s*\(\d+\)$", "", page.rsplit("/", 1)[-1]).strip()


def _infobox(wikitext, name):
    m = re.search(r"\{\{\s*" + re.escape(name) + r"\b(.*?)\}\}", wikitext, re.DOTALL | re.IGNORECASE)
    return _extract_fields(m.group(1)) if m else {}


def _recipe(page, ingredients, steps, fields=None):
    if not ingredients or not steps:
        return None
    fields = fields or {}
    return {"title": _title_of(page), "category": fields.get("category"), "servings": fields.get("servings"),
            "time": fields.get("time"), "difficulty": fields.get("difficulty"),
            "ingredients": ingredients, "steps": steps}


def _sections_recipe(page, wikitext, ingredient_names, step_names, fields=None):
    """The common shape: a heading over the ingredients and one over the
    steps, each with a list (numbered, bulleted or colon-indented)."""
    ing = _section_by_prefix(wikitext, ingredient_names)
    steps = _section_by_prefix(wikitext, step_names)
    if ing is None or steps is None:
        return None
    return _recipe(page, _clean_list(ing), _steps(steps), fields)


def parse_fr_recipe(title, wikitext):
    """fr-fr (Livre de cuisine): == Ingrédients (...) == bulleted, ==
    Préparation == numbered, sub-steps as '##'. Words and amounts are
    templates ({{i|beurre}}, {{unité|250|g}}), expanded."""
    return _sections_recipe(title, wikitext, ["Ingrédients"], ["Préparation", "Recette"])


def parse_pt_recipe(title, wikitext):
    """pt-br (Livro de receitas): often several ways under 'Name - 1',
    'Name - 2' headings; only the first is taken. In it the ingredients
    are bulleted and the steps numbered, both under one 'Ingredientes e
    Preparo' heading - so every bullet is an ingredient and every
    numbered line a step, until the next way."""
    first = re.split(r"^==[^=\n].*?-\s*2\s*==\s*$", wikitext, maxsplit=1, flags=re.MULTILINE)[0]
    body = _section_by_prefix(first, ["Ingredientes"])
    if body is None:
        return None
    body += "\n" + (_section_by_prefix(first, ["Modo de preparo", "Preparo"]) or "")
    return _recipe(title, _clean_list(body, BULLET_RE), _clean_list(body, NUMBERED_RE))


def parse_es_recipe(title, wikitext):
    """es-es (Artes culinarias/Recetas): the recipe is in a block template,
    {{Artes culinarias/Datos de receta|...|ingredientes=* ...
    |procedimiento=# ...}}; a few pages use headings instead."""
    params = _template_params(wikitext, "Artes culinarias/Datos de receta")
    if params and params.get("ingredientes") and params.get("procedimiento"):
        fields = {"category": params.get("cat") or None, "servings": params.get("comensales") or None,
                  "time": params.get("tiempo") or None, "difficulty": params.get("dificultad") or None}
        found = _recipe(title, _clean_list(params["ingredientes"]), _steps(params["procedimiento"]), fields)
        if found:
            return found
    return _sections_recipe(title, wikitext, ["Ingredientes"], ["Preparación", "Procedimiento", "Elaboración"])


def parse_nl_recipe(title, wikitext):
    """nl-nl (Kookboek): {{Infobox recept|...}}, ==Ingrediënten== and
    ==Bereidingswijze== (or ==Bereiding ...==). Many Kookboek pages are
    about an ingredient or a technique, not a recipe: no lists, skipped."""
    box = _infobox(wikitext, "Infobox recept")
    fields = {"category": box.get("categorie"), "servings": box.get("porties"), "time": box.get("tijd")}
    return _sections_recipe(title, wikitext, ["Ingrediënten", "Ingredienten"],
                            ["Bereidingswijze", "Bereiding"], fields)


def parse_it_recipe(title, wikitext):
    """it-it (Libro di cucina/Ricette): == Ingredienti == (bulleted or
    numbered) and == Preparazione == numbered."""
    return _sections_recipe(title, wikitext, ["Ingredienti"], ["Preparazione", "Procedimento"])


PARSERS = {
    "en-us": parse_en_recipe,
    "da-dk": parse_da_recipe,
    "de-de": parse_de_recipe,
    "fr-fr": parse_fr_recipe,
    "pt-br": parse_pt_recipe,
    "es-es": parse_es_recipe,
    "nl-nl": parse_nl_recipe,
    "it-it": parse_it_recipe,
}


LANG_CONFIGS = {
    "en-us": {
        "domain": "en.wikibooks.org",
        "discovery": "category",
        "category": "Category:Recipes",
    },
    "da-dk": {
        "domain": "da.wikibooks.org",
        "discovery": "prefix",
        "prefix": "WikiKogebogen/",
    },
    "de-de": {
        "domain": "de.wikibooks.org",
        "discovery": "category",
        "category": "Kategorie:Kochbuch/ Alle Rezepte",
    },
    "fr-fr": {"domain": "fr.wikibooks.org", "discovery": "prefix", "prefix": "Livre de cuisine/"},
    # Brazilian Portuguese ("xícara", "pó Royal"); read as it is in pt-PT too
    "pt-br": {"domain": "pt.wikibooks.org", "discovery": "prefix", "prefix": "Livro de receitas/"},
    "es-es": {"domain": "es.wikibooks.org", "discovery": "prefix", "prefix": "Artes culinarias/Recetas/"},
    "nl-nl": {"domain": "nl.wikibooks.org", "discovery": "prefix", "prefix": "Kookboek/"},
    "it-it": {"domain": "it.wikibooks.org", "discovery": "prefix", "prefix": "Libro di cucina/Ricette/"},
}


def discover_titles(lang, progress_file):
    config = LANG_CONFIGS[lang]
    if config["discovery"] == "category":
        return discover_by_category(config["domain"], config["category"], progress_file)
    elif config["discovery"] == "prefix":
        return discover_by_prefix(config["domain"], config["prefix"], progress_file)
    raise ValueError(f"Unknown discovery strategy for {lang}")


def build_recipes(lang, progress_file, recipes_file, candidates_file):
    domain = LANG_CONFIGS[lang]["domain"]
    parser = PARSERS[lang]

    if candidates_file.exists():
        with open(candidates_file, encoding="utf-8") as f:
            candidates = json.load(f)
        log(progress_file, f"[{lang}] Resuming candidate list: {len(candidates)} pages")
    else:
        log(progress_file, f"[{lang}] Discovering candidate pages...")
        candidates = discover_titles(lang, progress_file)
        with open(candidates_file, "w", encoding="utf-8") as f:
            json.dump(candidates, f, ensure_ascii=False, indent=2)

    recipes = {}
    if recipes_file.exists():
        with open(recipes_file, encoding="utf-8") as f:
            recipes = json.load(f)
        log(progress_file, f"[{lang}] Resuming: {len(recipes)} recipes already parsed")

    already_tried = set(recipes.keys())
    remaining = [t for t in candidates if t not in already_tried]
    log(progress_file, f"[{lang}] {len(remaining)} pages left to fetch (of {len(candidates)} candidates)")

    skipped = 0
    batch = 50
    for i in range(0, len(remaining), batch):
        titles = remaining[i:i + batch]
        log(progress_file, f"  [{lang}] ...fetching #{i} ({titles[0]!r})")
        pages = fetch_pages_wikitext(domain, titles)
        for title in titles:
            parsed = parser(title, pages[title]) if title in pages else None
            if parsed:
                recipes[title] = parsed
            else:
                skipped += 1
        time.sleep(REQUEST_DELAY_SECONDS)
        with open(recipes_file, "w", encoding="utf-8") as f:
            json.dump(recipes, f, ensure_ascii=False, indent=2)
        log(progress_file, f"  [{lang}] progress: {min(i + batch, len(remaining))}/{len(remaining)} this run, "
                            f"{len(recipes)} recipes saved, {skipped} skipped")

    with open(recipes_file, "w", encoding="utf-8") as f:
        json.dump(recipes, f, ensure_ascii=False, indent=2)

    total_tried = len(recipes) + skipped
    coverage = (len(recipes) / total_tried * 100) if total_tried else 0.0
    log(progress_file, f"[{lang}] DONE. {len(recipes)} recipes saved to {recipes_file} "
                        f"({coverage:.1f}% parse coverage of {total_tried} pages tried this run)")


if __name__ == "__main__":
    if sys.argv[1:] == ["--clean"]:
        for lang in LANG_CONFIGS:
            path = OUTPUT_DIR / f"recipes_{lang}.json"
            with open(path, encoding="utf-8") as f:
                cleaned = clean_recipes(json.load(f))
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cleaned, f, ensure_ascii=False, indent=2)
            print(f"[{lang}] cleaned {len(cleaned)} recipes")
        sys.exit(0)
    if len(sys.argv) != 2 or sys.argv[1] not in LANG_CONFIGS:
        print(f"Usage: python3 build_data.py <lang-code>")
        print(f"Available: {list(LANG_CONFIGS.keys())}")
        sys.exit(1)

    lang = sys.argv[1]
    progress_file = OUTPUT_DIR / f"progress_{lang}.log"
    recipes_file = OUTPUT_DIR / f"recipes_{lang}.json"
    candidates_file = OUTPUT_DIR / f"candidates_{lang}.json"

    build_recipes(lang, progress_file, recipes_file, candidates_file)
