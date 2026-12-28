# Development

How the recipe helper is built, and why. The README says what it does.

## The data

Everything in `data/` and `cookbooks/` is made by the scripts in `data/` and
committed. The skill fetches only one thing while it runs: its language's
translated cookbook, once.

| Step | Script | Makes |
|---|---|---|
| 1. The cookbooks | `build_data.py <lang>` | `recipes_<lang>.json` for the eight cookbooks |
| 2. Clean them again | `build_data.py --clean` | the same files, markup removed (no refetch) |
| 3. Translate the titles | `translate_titles.py [langs]` | `titles.json`, `titles_<lang>.json` |
| 4. Ingredients | `build_ingredients.py [--index]` | `ingredients.json`, `ingredient_index.json` |
| 5. Translate the cookbooks | `translate_recipes.py <lang>` | `../cookbooks/<lang>.json.gz` |

Steps 3–5 must be run again after step 1 or 2. Step 5 runs by itself in
GitHub Actions (the "Cookbooks" workflow), one job per language, but only
when the recipes, the titles or the scripts changed – not at every push or
release. It commits the cookbooks to `cookbooks/`; tag a release after it
has finished.

### 1. The cookbooks

Each Wikibooks cookbook is its own collection, not a translation of the
English one, and is laid out a little differently:

- **en-us**: `{{recipesummary}}` infobox, `== Ingredients ==` bulleted,
  `== Procedure ==` numbered. Found through `Category:Recipes`.
- **de-de**: `{{:Kochbuch/_Vorlage/_RezeptBox}}`, `== Zutaten ==`,
  `== Zubereitung ==` bulleted. Found through its category.
- **da-dk**: `{{Infoboks opskrift}}`, `== Ingredienser ==`,
  `== Fremgangsmåde ==`. No category tree – found as subpages of
  `WikiKogebogen/`.

Danish writes many ingredients as templates (`{{ING|ris|grødris}}`,
`{{k|Forårsløg}}`), and English some amounts and temperatures
(`{{convert|350|F|C}}`, `{{fraction|1|2}}`). They are expanded to the words and
numbers they show – a converted amount is left out, only the one that was
written is kept. A template not known here is dropped, so a new one shows as a
hole in a line: "500 g" of nothing.

A page is kept when it has both an ingredient list and steps; the infobox is
only metadata (some real recipes have none). Coverage from the run in August
2026: en-us 3,129 of 3,850 pages, de-de 341 of 640, da-dk 156 of 458.

About a fifth of the Danish pages use `{{WikiKogebogen/Mangor}}`: historical
recipes in prose, with no list of ingredients or steps. They are left out on
purpose (#4) – a step-at-a-time reader has nothing to step through there.

The French, Portuguese, Spanish, Dutch and Italian cookbooks (#10, December
2026) are found as subpages of their book (`Livre de cuisine/`, `Livro de
receitas/`, `Artes culinarias/Recetas/`, `Kookboek/`, `Libro di cucina/Ricette/`),
fetched 50 pages per request, and parsed by headings found by their start
("== Ingrédients (pour 4) =="):

- **fr-fr**: words and amounts are templates – `{{i|beurre}}`,
  `{{unité|250|g}}` – expanded to the words they show. 1,224 of 1,528 pages.
- **pt-br**: several ways to make a dish on one page (`Name - 1`, `- 2`);
  the first is taken – its bullets are the ingredients, its numbered lines
  the steps. Brazilian Portuguese, read as it is in pt-PT too (`OWN`).
  1,770 of 2,128.
- **es-es**: the recipe is a block template, `{{Artes culinarias/Datos de
  receta|ingredientes=…|procedimiento=…}}`, split on its own pipes. 940 of
  1,082.
- **nl-nl**: half of Kookboek is about ingredients and techniques, not
  recipes – skipped for having no lists. 558 of 1,113.
- **it-it**: 663 of 768.

Steps written as a paragraph (some Italian and Spanish pages) become one step
per sentence.

`steps` is kept as a list of strings all the way, which is what made the
step-at-a-time reading (#2) cheap.

### 3. The titles, translated ahead of time

A title is short, and with it a recipe can be found in every language without
translating anything while the skill runs – also in Emkay, which has no
translation plugin in the browser, and also in the fallback's quick "can you
answer this?", where loading a translation model (NLLB takes ~40 s the first
time) is out of the question.

- English is the hub: Danish and German titles are first translated to
  English, every other language from English – Norwegian too. Emkay
  translates its other Norwegian from Danish, but the Danish-to-Norwegian
  model mostly hands a Danish title back unchanged, so here the
  English-to-Scandinavian model (`tc-big-en-gmq`) does it.
- The models are Helsinki-NLP's OPUS-MT, the same family ovos-localize and
  Emkay's own in-browser translation use. They run on a CPU in minutes.
- A translation that comes back broken is dropped (empty, far too long, a
  word stuttered three times, words glued together – "BobotieCity in Italy").
  The original title is always searchable too, and a dish's name is often the
  same everywhere.
- Some translations are plainly wrong (a carrot cake that became "beetroot").
  That is why a language's own cookbook is always searched first, in full,
  before any translated title: a recipe that can be read to you beats one that
  can't.

### 5. A cookbook for every language

All the recipes, translated ahead of time, one file per language
(`cookbooks/<lang>.json.gz`, about 1 MB gzipped). So a recipe is read in your
language on any device, with no translator on it – an NLLB model on the
device took ~40 s to load and was out of reach for Emkay in a browser.

- Same hub and models as the titles, run with CTranslate2 (int8), many times
  faster on a CPU than transformers. The English cookbook – every other
  cookbook in English – is made first, in its own job, and the other
  languages are translated from it.
- Catalan uses the big `tc-big-en-cat_oci_spa` model; Galician and Basque go
  via Spanish (`VIA`), as their small models from English lost most amounts
  (#11): in a 25-recipe trial Catalan went from 11 to 24, Galician from 8 to
  22, Basque from 13 to 21. Lines are cut into sentences first, as a
  model cuts a long line short.
- **Amounts are never translated.** Every number, fraction, range and the
  unit written with it as a symbol ("2", "½", "1–2", "350 °F", "200 g") is
  masked before the model sees it and put back after, as ovos-localize masks
  slots. A line whose masks don't all come back, or comes back broken, drops
  its whole recipe from that language – a wrong amount is worse than none.
- Words for units ("cup", "TL") go through the model and may come out as
  they were.
- Not in the PyPI package (14 × 1 MB would be heavy in a browser): the skill
  fetches its own language's file from this repo, at its own version's tag
  (raw.githubusercontent.com answers a browser), keeps it in its folder and
  never fetches it again for that version. No network: it shows the
  original, as before.

### 4. Ingredients

"What can I make with chicken, peas and oranges?" needs the same ingredient in
every language – and in the cookbooks' own languages, to find it in the
recipes. Machine translating single words goes badly (no context), so the
names are Wikidata's labels and aliases for about 140 common ingredients,
written by people. Where Wikidata names the plant or the animal rather than
what a kitchen says ("chicken"), `EXTRA` adds the kitchen word by hand.

The index (`ingredient_index.json`) says which recipes use which ingredient,
by looking for the names – in the cookbook's language, also plural and at the
end of a compound ("hvedemel") – in each recipe's ingredient list. Recipes
are numbers there (their place among the sorted keys in `titles.json`), to
keep the file small.

Suggestions are the recipes using most of what you have; then those from your
own language's cookbook; then those needing the fewest other ingredients.

## Finding a recipe

`resolve()` looks in tiers: your own language's cookbook first, then the other
cookbooks (translated titles, then original titles). In each tier: the exact
title, a fuzzy match (speech-to-text gets words a little wrong), then the dish
as a word in a title, shortest first ("pancakes" → "Corn Pancakes"; in
languages that build compounds also at the end of a word, "pandekager" →
"Kikærtepandekage").

How a question is asked comes from `question.voc`, a pattern per line with
`{dish}` anywhere in it ("{dish} nola egiten da" in Basque).

## Cooking along

Where you are is `cooking.json` in the skill's folder: the recipe, the
language and the step, with a time. It is forgotten after `COOKING_HOURS`
(12). The step commands are intents, so they work whenever – after an hour
in the oven and a game in between. Plain "next"/"again"/"back" are only taken
in `converse()` (right after the skill spoke) and only as the whole sentence,
so "next song" stays the music's.

## My own cookbook (#13)

`my_cookbook.py` reads recipe files – Markdown/text (bullets are
ingredients, numbered lines steps; else the lines under an "Ingredients" and
a "Method" heading, in any Emkay language) and JSON – from the folders in the
settings, the upload folder (`my-recipes/`) and files fetched from urls
(`my-urls/`, a failed fetch keeps the last copy). They are read again at
start, every 10 minutes and when the page asks. They are the source `my`: a
tier of their own before every other in the title index, read as written in
every language (`is_own`), and in "what can I make" with an index made when
they are read – any ingredient name in any language, as they may be written
in any – and a point extra, as the family's favourites.

## The cooking teacher (#12)

The recipe helper owns the cookbooks, the search and "where was I"; the
cooking teacher only asks over the bus (message names at the top of
`__init__.py`, contract in the README). A recipe's start pings for a teacher
and waits `COMPANION_WAIT` (0.5 s) – the price of a recipe on a device without
one. A `position` from the teacher is kept with `by`; later step commands are
then sent to the teacher as `ovos.recipe.together` instead of being read.

## The screen

Cards are SVG pictures (800 × 480) on the system image page, as the exercise
coach does it, so they look the same on Emkay, a Mark II and any other screen,
and need nothing fetched. Tests check that no text runs off a card for any
recipe.

## Still open

- An optional MCP extra (#3).
- The other Wikibooks cookbooks (French, Dutch, Spanish, Portuguese,
  Italian).
