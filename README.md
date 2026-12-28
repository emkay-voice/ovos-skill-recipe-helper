# <img src='icon.png' card_color='#D4483B' width='50' height='50' style='vertical-align:bottom'/> Recipe Helper

Recipes from the Wikibooks cookbooks, read aloud a step at a time and shown on
the screen while you cook – in every language Emkay speaks. Made for
[Emkay](https://emkay.ai), works on any OpenVoiceOS.

[![Build](https://github.com/emkay-voice/ovos-skill-recipe-helper/actions/workflows/publish.yml/badge.svg)](https://github.com/emkay-voice/ovos-skill-recipe-helper/actions/workflows/publish.yml)
[![PyPI version](https://img.shields.io/pypi/v/ovos-skill-recipe-helper.svg)](https://pypi.org/project/ovos-skill-recipe-helper/)

## Examples

- "Give me a recipe for pancakes"
- "How do I make carbonara?"
- "What can I make with chicken, peas and oranges?"
- "Next step" · "Repeat the step" · "Previous step" · "Read the ingredients again"
- "Where was I?" · "Continue the recipe"
- "Opskrift på banankage" · "Wie mache ich Pfannkuchen?" · "Recette de bobotie"

## Cooking along

The skill reads what you need, then step 1, and waits. Say **"next step"**
when you are ready for the next one. Right after it has spoken, a plain
"next", "again" or "back" does too.

Where you are is kept on the device for 12 hours, also through a restart. Put
the cake in the oven, play a game or some music, and come back with "where
was I?" or "next step".

On a screen, the ingredients are shown as a card, then each step big enough
to read from across the kitchen.

## What can I make?

Tell it what you have – "I have chicken, peas and oranges, what can I make?" –
and it suggests up to three recipes that use most of it, shown numbered on the
screen. Pick one ("the second one") and it is cooked along like any other.

It knows about 140 common ingredients by name in every language below. The
names come from [Wikidata](https://www.wikidata.org), so "ærter" is peas in
Danish because people wrote so, not because a machine guessed.

## My own recipes

Mum's buns and the family's Christmas pudding can sit next to the cookbooks.
They are found first, and read just as you wrote them – never translated.

- **Upload** them on the skill's page in the control panel ("My recipes"),
- point it at **folders** on the device, or
- at **web addresses** of recipe files (fetched again every 10 minutes; the
  last copy is kept when they can't be reached).

A recipe is a small text or Markdown file:

```markdown
# Mum's buns

- 50 g yeast
- 5 dl milk
- 1 kg flour

1. Warm the milk.
2. Stir in the yeast.
3. Knead in the flour.
```

The title is the first line, ingredients start with `-`, steps are numbered.
Plain text with an "Ingredients" and a "Method" heading works too (in any of
the languages below), and so does a `.json` file with `title`,
`ingredients` and `steps` – or a list of them.

## Recipes from other skills

A skill with recipes of its own can hand them to this one, and they are cooked along like all the others.
[Kitchen Basics](https://github.com/emkay-voice/ovos-skill-kitchen-basics) does: the plain, everyday
dishes – pancakes, rye bread, brown sauce – that the cookbooks don't always have. They are found after
your own recipes and before the cookbooks, when you say the dish's name. How a skill does it is under
[How it works](#how-it-works).

## Cooking with the cooking teacher

With [ovos-skill-cooking-teacher](https://github.com/emkay-voice/ovos-skill-cooking-teacher)
installed, a recipe can also be cooked *together*: the teacher goes through
the same steps and adds what a teacher would – washing hands first, a note
about raw egg, "shall I show you how to whisk?". The teacher's own setting
decides whether it asks, always does it, or leaves it to the recipe helper.
Without the teacher nothing changes. The two talk over the bus – see
[How it works](#how-it-works).

## Languages

There are eight cookbooks, about 8,800 recipes: English (about 3,100),
Portuguese (Brazilian, about 1,800), French (about 1,200), Spanish (about
950), Italian (about 650), Dutch (about 550), German (about 340) and Danish
(about 150). Every recipe can be found in every language Emkay speaks:

`ca-ES da-DK de-DE en-US es-ES eu-ES fr-FR gl-ES it-IT nb-NO nl-NL pt-BR pt-PT sv-SE`

- Each recipe's **title** is translated ahead of time into each language, so
  "recette de bobotie" finds the English Bobotie. The titles are machine
  translated ([OPUS-MT](https://huggingface.co/Helsinki-NLP)) – better than
  nothing, but some are odd, and a few are wrong. Your own language's
  cookbook is always searched first.
- A recipe in **your language's cookbook** is read to you as it is. The
  Portuguese cookbook is Brazilian, and is read as it is in pt-PT too.
- Every other recipe is read from **your language's translated cookbook**:
  all the recipes, machine translated ahead of time (OPUS-MT), with every
  amount kept exactly as written – a recipe whose numbers didn't come
  through cleanly is left out. Expect odd wording now and then.
- The translated cookbooks are not in the package. The skill fetches the one
  for your language from this repo the first time it needs it (about 1 MB),
  and keeps it. Until it has it – or with no network – it tells you it only
  has the recipe in English (or French, Danish …) and shows it on the screen.
  Everything else works offline.

The Swedish and Norwegian texts are machine translated and only loosely read
through by a native Danish speaker. Corrections are very welcome.

## Settings

The control panel's "My recipes" page: upload recipes, list and delete them,
and set the folders and web addresses to read. Where you are in a recipe (`cooking.json`), your
language's cookbook and your uploaded recipes are kept in the skill's own
folder.

## Without the control panel

The settings are in `~/.config/mycroft/skills/ovos-skill-recipe-helper.emkay-voice/settings.json`:

| Setting | Default | What it does |
|---|---|---|
| `folders` | `[]` | Folders on the device with your own recipes (`.md`, `.txt` or `.json`) |
| `urls` | `[]` | Web addresses of recipe files |

For example, your own recipes in a folder:

```json
{
  "folders": [
    "~/Documents/Recipes"
  ]
}
```

OpenVoiceOS makes the file the first time the skill runs: add your line inside its `{ }` and keep
the rest. Changes work at once.

## How it works

- **Finding a recipe**: its own intent ("recipe for X"), Common Query (other
  ways of asking, weighed against other knowledge skills) and a low-priority
  fallback. All three only answer when a recipe matches, so other sentences
  pass through untouched.
- **The data**: `data/recipes_<lang>.json` (the cookbooks),
  `data/titles.json` and `data/titles_<lang>.json` (the titles, and the
  titles translated), `data/ingredients.json` and
  `data/ingredient_index.json` (ingredient names and which recipes use them),
  and `cookbooks/<lang>.json.gz` (the translated cookbooks, fetched, not
  packaged). The big cookbooks are only loaded when a recipe is read.
- **The bus**, for the cooking teacher (#12) – replies are `<name>.response`:

  ```
  ovos.recipe.companion.ping  {lang}                         -> ovos.recipe.companion.pong {skill_id, mode}
  ovos.recipe.search          {query, lang}                  -> {results: [{source, key, title}]}
  ovos.recipe.get             {source, key, lang}            -> {source, key, lang, title, servings, time, ingredients, steps, notice}
  ovos.recipe.current         {}                             -> {source, key, lang, step} or {}
  ovos.recipe.together        {source, key, lang, step}      (recipe helper -> the teacher, to take over)
  ovos.recipe.position        {source, key, lang, step, by}  (the teacher -> recipe helper: "where was I")
  ```

  When a recipe starts, the recipe helper pings (waiting half a second):
  `plain` or no answer – as always; `ask` – the opening ends with "or say
  'let's cook it together'"; `together` – it says nothing and sends
  `ovos.recipe.together`. After a `position` from the teacher, "next step"
  goes to the teacher as `ovos.recipe.together`.
- **Recipes from other skills** come over the bus too:

  ```
  ovos.recipe.provider.ping     {lang}                      the recipe helper asks, at its start
  ovos.recipe.provider.recipes  {skill_id, lang, recipes}   the skill answers – and sends it when it starts itself
  ovos.recipe.provider.gone     {skill_id}                  the skill stops: its recipes go
  ovos.recipe.start             {source, key, lang}         -> {ok}: cook this recipe, as if it was asked for
  ```

  `recipes` is `{key: {title, names, serves, time, ingredients, steps}}`; `names` are other names for the
  dish. The skill's `skill_id` is the `source` in all the messages above, so the cooking teacher can cook
  them as well. Answer only in languages you have.
- **My own cookbook**'s page: `ovos.recipe.mine.list`, `.upload` (a file in
  base64 parts, as ovos-skill-documents), `.delete`, `.rescan`, `.sources`.
- Unit conversion inside a recipe ("how many grams is 2 dl of flour") is
  [ovos-skill-convert](https://github.com/emkay-voice/ovos-skill-convert)'s.

How the data is made, and why it is made that way, is in
[DEVELOPMENT.md](DEVELOPMENT.md).

## Install

```bash
pip install ovos-skill-recipe-helper
```

## Category

**Daily**

## Tags

#recipes #cooking #food #offline #wikibooks

## Questions and ideas

Ask, share an idea or show what you made in [Store & Skills](https://github.com/orgs/emkay-voice/discussions/categories/store-skills) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-skill-recipe-helper/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.

The recipes are from the Wikibooks cookbooks, © Wikibooks contributors,
CC BY-SA 4.0; the translated titles and cookbooks are derived from them under
the same license. The ingredient names are from Wikidata (CC0). See [CREDITS.md](CREDITS.md).
