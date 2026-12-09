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

None. Where you are in a recipe (`cooking.json`) and your language's
cookbook are kept in the skill's own folder.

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

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.

The recipes are from the Wikibooks cookbooks, © Wikibooks contributors,
CC BY-SA 4.0; the translated titles and cookbooks are derived from them under
the same license. The ingredient names are from Wikidata (CC0). See [CREDITS.md](CREDITS.md).
