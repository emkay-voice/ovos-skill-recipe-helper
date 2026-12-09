# Data credits and licensing

## The recipes

From each language's own Wikibooks cookbook, fetched with the MediaWiki API
by `data/build_data.py` – English, German and Danish in August 2026, the
other five in December 2026:

| Cookbook | Root page | Recipes |
|---|---|---|
| English (`en-us`) | [Cookbook:Table of Contents](https://en.wikibooks.org/wiki/Cookbook:Table_of_Contents) | about 3,100 |
| German (`de-de`) | [Kochbuch](https://de.wikibooks.org/wiki/Kochbuch) | about 340 |
| Danish (`da-dk`) | [Wikimedia Kogebogen](https://da.wikibooks.org/wiki/Wikimedia_Kogebogen) | about 150 |
| French (`fr-fr`) | [Livre de cuisine](https://fr.wikibooks.org/wiki/Livre_de_cuisine) | about 1,200 |
| Portuguese (`pt-br`) | [Livro de receitas](https://pt.wikibooks.org/wiki/Livro_de_receitas) | about 1,800 |
| Spanish (`es-es`) | [Artes culinarias](https://es.wikibooks.org/wiki/Artes_culinarias) | about 950 |
| Dutch (`nl-nl`) | [Kookboek](https://nl.wikibooks.org/wiki/Kookboek) | about 550 |
| Italian (`it-it`) | [Libro di cucina](https://it.wikibooks.org/wiki/Libro_di_cucina) | about 650 |

Wikibooks page text is licensed **CC BY-SA 4.0**. The recipes in
`data/recipes_<lang>.json` are taken from those pages (markup removed), and
the translated titles in `data/titles_<lang>.json` are derived from them:
content from Wikibooks, © Wikibooks contributors, CC BY-SA 4.0. Each recipe's
key (`Cookbook:Bobotie`, `Kochbuch/ Apfelstrudel`, `WikiKogebogen/...`) is the
title of its page on that Wikibooks, so its history and authors can be found
there.

The data is a snapshot from when it was built, not kept in step with
Wikibooks' later edits.

## The translated titles and cookbooks

Machine translated with Helsinki-NLP's [OPUS-MT](https://huggingface.co/Helsinki-NLP)
models (Apache-2.0 or CC BY 4.0) by `data/translate_titles.py` and
`data/translate_recipes.py`. As translations of the recipes they are
derived from Wikibooks' pages and licensed the same way: CC BY-SA 4.0,
© Wikibooks contributors.

## The ingredient names

From [Wikidata](https://www.wikidata.org), CC0: the labels and aliases of the
items `data/build_ingredients.py` names, plus a few kitchen words added by
hand in that file.

## The code

Apache-2.0, see `LICENSE`. That does not extend to the data above.
