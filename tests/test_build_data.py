"""The parsers for the French, Portuguese, Spanish, Dutch and Italian cookbooks
(#10), on wikitext shaped like their pages."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
import build_data as b  # noqa: E402

FR = """{{Livre de cuisine}}
[[File:Gâteau.jpg|thumb|right|Gâteau]]
== Ingrédients (pour 6 personnes) ==
* {{unité|250|g}} de {{i|chocolat}},
* 4 {{i|'=oui|œuf|œufs}},
* {{ingrédient|crevette|crevettes}}
== Préparation ==
# Cuire la pâte :
## préchauffer le four à [[Thermostat de cuisson|{{unité|180|°C}}]] ;
## enfourner {{unité|20|à=25|minutes}}.
"""

PT = """{{Navegação|[[Livro de receitas/Índice|<<< Índice]]}}
== Bolo - 1 ==
==='''Ingredientes e Preparo:'''===
* 2 xícaras (chá) de leite;
* 2 ovos;
:'''Preparo:'''
# Bater os ovos.
# Assar em forno quente.
== Bolo - 2 ==
==='''Ingredientes e Preparo:'''===
* 1 xícara de açúcar;
# Outro jeito.
"""

ES = """{{Artes culinarias/Datos de receta
|cat= Postre
|comensales=7
|ingredientes= <!-- un comentario -->
* 100g de {{ing|mantequilla}}.
* 5 cucharadas de {{ing|chocolate|cacao}} en polvo [[Archivo:Ayuda.png|Una nota.|15px]]
|procedimiento=
Calentar la mantequilla. Añadir el cacao y mezclar.
}}"""

NL = """{{Infobox recept
| Naam = Appelmoes
| Porties = 4
}}
==Ingrediënten==
*1 kg {{Kb|p=appel|appels}}
*{{Kb|suiker}}
==Bereidingswijze==
#Schil de appels.
#Kook ze zacht.
"""

IT = """== Ingredienti ==
per '''12''' persone
* 4 [[w:uova|uova]]
* 365 g di [[w:zucchero|zucchero]]
== Preparazione ==
Setacciare la farina. Infornare a 160° per 25 minuti.
== Consigli ==
Si possono ricoprire di noci.
"""


def test_french_templates_become_words_and_amounts():
    r = b.parse_fr_recipe("Livre de cuisine/Gâteau (2)", FR)
    assert r["title"] == "Gâteau"
    assert r["ingredients"] == ["250 g de chocolat,", "4 œufs,", "crevettes"]
    assert r["steps"] == ["Cuire la pâte :", "préchauffer le four à 180 °C ;", "enfourner 20 à 25 minutes."]


def test_portuguese_takes_the_first_way():
    r = b.parse_pt_recipe("Livro de receitas/Bolo", PT)
    assert r["ingredients"] == ["2 xícaras (chá) de leite;", "2 ovos;"]
    assert r["steps"] == ["Bater os ovos.", "Assar em forno quente."]


def test_spanish_block_template_and_a_paragraph_of_steps():
    r = b.parse_es_recipe("Artes culinarias/Recetas/Tarta", ES)
    assert r["ingredients"] == ["100g de mantequilla.", "5 cucharadas de cacao en polvo"]
    assert r["steps"] == ["Calentar la mantequilla.", "Añadir el cacao y mezclar."]
    assert r["servings"] == "7"


def test_dutch_infobox_and_lists():
    r = b.parse_nl_recipe("Kookboek/Appelmoes", NL)
    assert r["ingredients"] == ["1 kg appels", "suiker"] and r["servings"] == "4"
    assert r["steps"] == ["Schil de appels.", "Kook ze zacht."]


def test_italian_steps_from_a_paragraph():
    r = b.parse_it_recipe("Libro di cucina/Ricette/Brownies", IT)
    assert r["ingredients"] == ["4 uova", "365 g di zucchero"]
    assert r["steps"] == ["Setacciare la farina.", "Infornare a 160° per 25 minuti."]


def test_a_page_without_lists_is_not_a_recipe():
    assert b.parse_nl_recipe("Kookboek/Etiquette", "==Gebruik van bestek==\nIn sommige culturen ...") is None
