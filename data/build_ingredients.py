"""What can I make with chicken, peas and oranges? The data for that (issue #1).

    python3 data/build_ingredients.py          # names from Wikidata, then the index
    python3 data/build_ingredients.py --index  # just the index again

Two files:

data/ingredients.json - about 140 common ingredients, each with its names in
every Emkay language: {"chicken": {"da-dk": ["kylling", ...], ...}}. The
names are Wikidata's labels and aliases (CC0) for the items in CONCEPTS - not
machine translated, so "ærter" is peas in Danish because people wrote so.
Fetched once and kept; a re-run only fetches what is missing. A few names
are added by hand (EXTRA), where Wikidata's label is the plant or the animal
and not what is said in a kitchen.

data/ingredient_index.json - which recipes use which ingredient, for each
cookbook: {"en-us": {"chicken": [12, 87, ...]}}, the numbers being the
recipe's place among the cookbook's keys in data/titles.json (sorted). Made
by looking for the ingredient's names, in the cookbook's own language, in
each recipe's list of ingredients.
"""
import json
import re
import sys
import time
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parent
API = "https://www.wikidata.org/w/api.php"
HEADERS = {"User-Agent": "ovos-skill-recipe-helper data pipeline "
                         "(https://github.com/emkay-voice/ovos-skill-recipe-helper/issues)"}

#: Emkay language -> Wikidata's language code
WIKIDATA_LANGS = {
    "en-us": "en", "da-dk": "da", "de-de": "de", "fr-fr": "fr", "it-it": "it", "es-es": "es",
    "pt-pt": "pt", "pt-br": "pt-br", "nl-nl": "nl", "ca-es": "ca", "gl-es": "gl", "eu-es": "eu",
    "sv-se": "sv", "nb-no": "nb",
}
SOURCES = ("en-us", "da-dk", "de-de", "fr-fr", "pt-br", "es-es", "nl-nl", "it-it")

#: ingredient -> what to search Wikidata for (the first hit that is food is
#: taken), the item itself (Q...) where a search finds the plant and not
#: what is eaten, or the item of an English Wikipedia article (w:Title);
#: several add their names together
CONCEPTS = {
    "chicken": ["chicken meat"], "beef": ["beef"], "pork": ["pork"], "lamb": ["lamb meat"],
    "turkey": ["turkey meat"], "duck": ["duck meat"], "bacon": ["w:Bacon"], "ham": ["w:Ham"],
    "sausage": ["sausage"], "minced meat": ["ground meat"], "fish": ["fish as food"],
    "salmon": ["salmon as food"], "tuna": ["tuna as food"], "cod": ["cod as food"],
    "herring": ["herring as food"], "mackerel": ["mackerel as food"], "shrimp": ["shrimp as food"],
    "mussel": ["mussel as food"], "egg": ["egg as food"], "milk": ["milk"], "cream": ["cream"],
    "butter": ["butter"], "cheese": ["cheese"], "parmesan": ["Parmigiano-Reggiano"],
    "mozzarella": ["mozzarella"], "feta": ["feta"], "yogurt": ["yogurt"], "sour cream": ["sour cream"],
    "flour": ["flour"], "sugar": ["table sugar"], "honey": ["honey"], "rice": ["Q5090"], "pasta": ["pasta"],
    "spaghetti": ["spaghetti"], "noodles": ["noodle"], "bread": ["bread"], "oats": ["rolled oats"],
    "potato": ["Q16587531"], "sweet potato": ["sweet potato"], "carrot": ["carrot"], "onion": ["onion"],
    "garlic": ["Q21546392"], "leek": ["leek"], "shallot": ["shallot"], "tomato": ["tomato"],
    "cucumber": ["cucumber"], "lettuce": ["lettuce"], "spinach": ["spinach"], "cabbage": ["cabbage"],
    "broccoli": ["broccoli"], "cauliflower": ["cauliflower"], "pea": ["pea"], "bean": ["bean"],
    "green bean": ["green bean"], "lentil": ["lentil"], "chickpea": ["chickpea"], "corn": ["maize"],
    "bell pepper": ["bell pepper"], "chili pepper": ["chili pepper"], "mushroom": ["edible mushroom"],
    "zucchini": ["zucchini"], "eggplant": ["eggplant"], "pumpkin": ["w:Pumpkin"], "celery": ["celery"],
    "asparagus": ["asparagus"], "avocado": ["Q961769"], "olive": ["olive"], "apple": ["apple"],
    "pear": ["w:Pear"], "banana": ["banana"], "orange": ["orange fruit"], "lemon": ["lemon"],
    "lime": ["lime fruit"], "strawberry": ["strawberry"], "raspberry": ["raspberry"],
    "blueberry": ["blueberry fruit"], "cherry": ["cherry"], "grape": ["grape"], "pineapple": ["pineapple"],
    "mango": ["mango"], "peach": ["Q13202263"], "plum": ["plum"], "coconut": ["coconut"],
    "raisin": ["w:Raisin"], "almond": ["almond"], "walnut": ["walnut"], "hazelnut": ["hazelnut"],
    "peanut": ["peanut"], "chocolate": ["chocolate"], "cocoa": ["cocoa powder"], "vanilla": ["vanilla"],
    "cinnamon": ["cinnamon"], "ginger": ["ginger"], "basil": ["basil"], "parsley": ["parsley"],
    "dill": ["dill"], "thyme": ["thyme"], "rosemary": ["Q68315046"], "oregano": ["oregano"],
    "coriander": ["coriander"], "mint": ["mint"], "cumin": ["cumin"], "paprika": ["paprika"],
    "curry": ["curry powder"], "nutmeg": ["nutmeg"], "black pepper": ["black pepper"],
    "vinegar": ["w:Vinegar"], "olive oil": ["w:Olive oil"], "soy sauce": ["w:Soy sauce"],
    "mustard": ["mustard condiment"], "ketchup": ["ketchup"], "mayonnaise": ["mayonnaise"],
    "tofu": ["tofu"], "quinoa": ["quinoa"], "couscous": ["couscous"], "beetroot": ["beetroot"],
    "radish": ["radish"], "kale": ["w:Kale"], "rhubarb": ["rhubarb"], "apricot": ["apricot"],
    "fig": ["Q36146"], "cranberry": ["cranberry"], "blackberry": ["w:Blackberry"], "sesame": ["sesame"],
    "yeast": ["w:Baker's yeast"], "jam": ["fruit preserves"], "wine": ["wine"], "beer": ["beer"],
    "stock": ["broth"], "barley": ["barley"], "rye": ["rye"], "semolina": ["w:Semolina"],
    "gelatin": ["gelatin"], "cottage cheese": ["cottage cheese"], "cream cheese": ["cream cheese"],
    "tortilla": ["tortilla"], 
}

#: names a kitchen uses that Wikidata may not list for the item - for the
#: cookbooks' languages (to find it in the recipes) and the Scandinavian ones
EXTRA = {
    "chicken": {"en-us": ["chicken"], "da-dk": ["kylling"], "de-de": ["hähnchen", "huhn", "hühnchen"],
                "nb-no": ["kylling"], "sv-se": ["kyckling"], "nl-nl": ["kip"], "fr-fr": ["poulet"],
                "it-it": ["pollo"], "es-es": ["pollo"], "pt-pt": ["frango"], "pt-br": ["frango"],
                "ca-es": ["pollastre"], "gl-es": ["polo"], "eu-es": ["oilasko"]},
    "minced meat": {"en-us": ["ground beef", "minced beef", "mince"], "da-dk": ["hakket oksekød", "fars", "hakkekød"],
                    "de-de": ["hackfleisch", "gehacktes"], "nb-no": ["kjøttdeig"], "sv-se": ["köttfärs"]},
    "egg": {"en-us": ["egg", "eggs"], "da-dk": ["æg"], "de-de": ["ei", "eier"], "nb-no": ["egg"], "sv-se": ["ägg"]},
    "orange": {"en-us": ["orange"], "da-dk": ["appelsin"], "de-de": ["orange", "apfelsine"], "nb-no": ["appelsin"],
               "sv-se": ["apelsin"]},
    "blueberry": {"da-dk": ["blåbær"], "de-de": ["heidelbeere", "blaubeere"], "nb-no": ["blåbær"], "sv-se": ["blåbär"]},
    "cod": {"en-us": ["cod"], "da-dk": ["torsk"], "de-de": ["kabeljau", "dorsch"], "nb-no": ["torsk"], "sv-se": ["torsk"]},
    "duck": {"en-us": ["duck"], "da-dk": ["and", "andebryst"], "de-de": ["ente", "entenbrust"], "nb-no": ["and"],
             "sv-se": ["anka"]},
    "fig": {"en-us": ["fig"], "da-dk": ["figen"], "de-de": ["feige"], "nb-no": ["fiken"], "sv-se": ["fikon"],
            "fr-fr": ["figue"], "it-it": ["fico"], "es-es": ["higo"], "nl-nl": ["vijg"], "pt-pt": ["figo"],
            "pt-br": ["figo"], "ca-es": ["figa"], "gl-es": ["figo"]},
    "green bean": {"da-dk": ["grønne bønner", "bønnebelg"], "nb-no": ["aspargesbønner"]},
    "herring": {"en-us": ["herring"], "da-dk": ["sild"], "de-de": ["hering"], "nb-no": ["sild"], "sv-se": ["sill"]},
    "jam": {"en-us": ["jam"], "da-dk": ["syltetøj", "marmelade"], "de-de": ["marmelade", "konfitüre"],
            "nb-no": ["syltetøy"], "sv-se": ["sylt"]},
    "mackerel": {"en-us": ["mackerel"], "da-dk": ["makrel"], "de-de": ["makrele"], "nb-no": ["makrell"],
                 "sv-se": ["makrill"]},
    "mussel": {"en-us": ["mussel"], "da-dk": ["muslinger", "blåmuslinger"], "de-de": ["muschel", "miesmuschel"],
               "nb-no": ["blåskjell"], "sv-se": ["musslor"]},
    "salmon": {"en-us": ["salmon"], "da-dk": ["laks"], "de-de": ["lachs"], "nb-no": ["laks"], "sv-se": ["lax"]},
    "shrimp": {"en-us": ["shrimp", "prawn"], "da-dk": ["rejer", "reje"], "de-de": ["garnele", "krabben"],
               "nb-no": ["reker"], "sv-se": ["räkor"]},
    "tuna": {"en-us": ["tuna"], "da-dk": ["tun"], "de-de": ["thunfisch"], "nb-no": ["tunfisk"], "sv-se": ["tonfisk"]},
    "turkey": {"en-us": ["turkey"], "da-dk": ["kalkun"], "de-de": ["pute", "truthahn"], "nb-no": ["kalkun"],
               "sv-se": ["kalkon"]},
    "pea": {"da-dk": ["ærter", "ært"], "nb-no": ["erter"], "sv-se": ["ärtor"]},
    "milk": {"da-dk": ["mælk", "sødmælk", "letmælk"], "nb-no": ["melk"], "sv-se": ["mjölk"]},
    "sugar": {"en-us": ["sugar"], "da-dk": ["sukker", "rørsukker"], "de-de": ["zucker"], "nb-no": ["sukker"],
              "sv-se": ["socker"]},
    "walnut": {"da-dk": ["valnød", "valnødder"], "de-de": ["walnuss", "walnüsse"], "nb-no": ["valnøtter"]},
    "mushroom": {"da-dk": ["svampe", "champignon", "champignoner"], "de-de": ["pilze", "champignons"],
                 "nb-no": ["sopp", "champignon"], "sv-se": ["svamp", "champinjoner"]},
    "fish": {"da-dk": ["fisk"], "nb-no": ["fisk"]},
    "tomato": {"da-dk": ["tomat", "tomater"]},
    "cabbage": {"da-dk": ["hvidkål"], "sv-se": ["vitkål", "kål"], "nb-no": ["kål"]},
    "bean": {"sv-se": ["bönor"], "nb-no": ["bønner"]},
    "pear": {"sv-se": ["päron"], "nb-no": ["pære"]},
    "plum": {"sv-se": ["plommon"], "nb-no": ["plomme"]},
    "peach": {"sv-se": ["persika"], "nb-no": ["fersken"]},
    "shallot": {"sv-se": ["schalottenlök"], "nb-no": ["sjalottløk"], "fr-fr": ["échalote"]},
    "bell pepper": {"sv-se": ["paprika"]},
    "salt": {},
}
EXTRA.pop("salt")
for concept, names in {
        "blueberry": {"fr-fr": ["myrtille"], "es-es": ["arándano"], "nl-nl": ["bosbes", "blauwe bes"],
                      "it-it": ["mirtillo"], "pt-pt": ["mirtilo"]},
        "cod": {"fr-fr": ["cabillaud", "morue"], "es-es": ["bacalao"], "it-it": ["merluzzo", "baccalà"],
                "nl-nl": ["kabeljauw"], "pt-pt": ["bacalhau"]},
        "herring": {"fr-fr": ["hareng"], "es-es": ["arenque"], "nl-nl": ["haring"], "it-it": ["aringa"],
                    "pt-pt": ["arenque"]},
        "mackerel": {"fr-fr": ["maquereau"], "es-es": ["caballa"], "nl-nl": ["makreel"], "it-it": ["sgombro"],
                     "pt-pt": ["cavala"]},
        "mussel": {"fr-fr": ["moule"], "es-es": ["mejillón", "mejillones"], "nl-nl": ["mossel"],
                   "it-it": ["cozza", "cozze"], "pt-pt": ["mexilhão", "mexilhões"]},
        "jam": {"fr-fr": ["confiture"], "es-es": ["mermelada"], "nl-nl": ["jam"], "it-it": ["marmellata"],
                "pt-pt": ["geleia", "doce"]},
        "salmon": {"fr-fr": ["saumon"], "es-es": ["salmón"], "nl-nl": ["zalm"], "it-it": ["salmone"],
                   "pt-pt": ["salmão"]},
        "shrimp": {"fr-fr": ["crevette"], "es-es": ["gamba", "camarón"], "nl-nl": ["garnaal", "garnalen"],
                   "it-it": ["gambero", "gamberi"], "pt-pt": ["camarão", "camarões"]},
        "tuna": {"fr-fr": ["thon"], "es-es": ["atún"], "nl-nl": ["tonijn"], "it-it": ["tonno"], "pt-pt": ["atum"]},
        "duck": {"fr-fr": ["canard"], "es-es": ["pato"], "nl-nl": ["eend"], "it-it": ["anatra"], "pt-pt": ["pato"]},
        "turkey": {"fr-fr": ["dinde"], "es-es": ["pavo"], "nl-nl": ["kalkoen"], "it-it": ["tacchino"],
                   "pt-pt": ["peru"]},
        "celery": {"pt-pt": ["aipo"]},
        "minced meat": {"pt-pt": ["carne moída"], "es-es": ["carne picada"], "nl-nl": ["gehakt"],
                        "it-it": ["carne macinata"], "fr-fr": ["viande hachée"]},
        "peach": {"pt-pt": ["pêssego"]},
        "shallot": {"pt-pt": ["chalota"], "es-es": ["chalota", "chalote"], "nl-nl": ["sjalot"]},
        "yeast": {"it-it": ["lievito"]},
        "egg": {"fr-fr": ["œuf", "oeuf"], "es-es": ["huevo"], "nl-nl": ["ei", "eieren"], "it-it": ["uovo", "uova"],
                "pt-pt": ["ovo"]},
}.items():
    for lang, more in names.items():
        EXTRA.setdefault(concept, {}).setdefault(lang, []).extend(more)

#: names that find the wrong thing in a recipe ("pepper" is black pepper as
#: often as a bell pepper, "bun" is bread but also a cooking term ...)
REMOVE = {
    "en-us": {"pepper", "pulse", "brew", "bun", "buns", "mel", "preserve", "james welch", "mbmb",
              "cookbook:mozzarella cheese"},
    "da-dk": {"rødbedefarve", "betaniner", "tomatplante"},
    "sv-se": {"fond", "svampplockning"},
    "fr-fr": {"fullred"},
}


def get(params, retries=0):
    params = dict(params, format="json")
    r = requests.get(API, params=params, headers=HEADERS, timeout=30)
    if r.status_code == 429 and retries < 5:
        time.sleep(10 * (retries + 1))
        return get(params, retries + 1)
    r.raise_for_status()
    time.sleep(0.5)
    return r.json()


FOODISH = re.compile(r"food|fruit|vegetable|meat|spice|herb|cheese|dish|ingredient|plant|seed|nut|grain|"
                     r"cereal|legume|berry|condiment|sauce|bread|pasta|product|beverage|drink|dairy|oil|"
                     r"fish|mushroom|sugar|milk|flour|egg|sweet|chocolate|powder|tuber|bulb|root", re.I)


NOT_FOOD = re.compile(r"name|commune|album|article|district|band|film|song|village|municipality|menu|"
                      r"mill|fly|disorder|disease|company|genus", re.I)


def search(term):
    """The Wikidata item for a search term: the first hit that is food (a
    genus or a surname with the same name is not)."""
    hits = get({"action": "wbsearchentities", "search": term, "language": "en", "type": "item",
                "limit": 10})["search"]
    for hit in hits:
        description = hit.get("description", "")
        if FOODISH.search(description) and not NOT_FOOD.search(description):
            return hit["id"], hit.get("label"), description
    return None


def article(title):
    """The Wikidata item of an English Wikipedia article."""
    entities = get({"action": "wbgetentities", "sites": "enwiki", "titles": title, "props": "descriptions",
                    "languages": "en"})["entities"]
    qid = next(iter(entities))
    if qid.startswith("-"):
        return None
    return qid, title, entities[qid].get("descriptions", {}).get("en", {}).get("value", "")


def names_of(qid):
    """{Emkay language: [lowercase label and aliases]} of an item."""
    entity = get({"action": "wbgetentities", "ids": qid, "props": "labels|aliases",
                  "languages": "|".join(WIKIDATA_LANGS.values())})["entities"][qid]
    out = {}
    for lang, code in WIKIDATA_LANGS.items():
        found = []
        if code in entity.get("labels", {}):
            found.append(entity["labels"][code]["value"])
        found += [a["value"] for a in entity.get("aliases", {}).get(code, [])]
        # a name is said, not looked up: no "(food)", no Latin, nothing long
        clean = [re.sub(r"\s*\(.*?\)", "", n).strip().lower() for n in found]
        out[lang] = [n for n in dict.fromkeys(clean) if n and len(n.split()) <= 3]
    return out


def build_names():
    path = DATA / "ingredients.json"
    kept = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for concept, terms in CONCEPTS.items():
        if concept in kept:
            continue
        merged = {lang: [] for lang in WIKIDATA_LANGS}
        for term in terms:
            if re.fullmatch(r"Q\d+", term):
                hit = (term, term, "given")
            elif term.startswith("w:"):
                hit = article(term[2:])
            else:
                hit = search(term)
            if hit is None:
                print(f"  {concept}: nothing found for {term!r}")
                continue
            print(f"  {concept}: {hit[0]} {hit[1]} - {hit[2]}", flush=True)
            for lang, names in names_of(hit[0]).items():
                merged[lang] += names
        kept[concept] = merged
    for concept, extra in EXTRA.items():
        for lang, names in extra.items():
            kept.setdefault(concept, {})[lang] = list(dict.fromkeys(names + kept.get(concept, {}).get(lang, [])))
    for concept in kept:
        # Wikidata rarely has pt-BR labels of its own: Portuguese ones do
        kept[concept]["pt-br"] = list(dict.fromkeys(kept[concept].get("pt-br", [])
                                                    + kept[concept].get("pt-pt", [])))
        for lang in kept[concept]:
            kept[concept][lang] = [n for n in dict.fromkeys(kept[concept][lang])
                                   if re.search(r"[^\W\d_]", n) and not re.search(r"\d", n)
                                   and n not in REMOVE.get(lang, ())]
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return kept


#: plural and compound endings, as the skill uses them (ENDINGS in __init__.py)
ENDINGS = {"en-us": ("s", "es"), "da-dk": ("r", "er", "e"), "de-de": ("n", "en", "e", "er", "s"),
           "fr-fr": ("s", "x"), "pt-br": ("s", "es"), "es-es": ("s", "es"), "nl-nl": ("s", "en"),
           "it-it": ()}
#: cookbooks whose language builds compounds: the name may end a longer word
COMPOUNDS = ("da-dk", "de-de", "nl-nl")


def name_pattern(names, lang):
    """One regex for an ingredient's names in a cookbook's language: a
    name as a word, also in the plural - in Danish, German and Dutch also
    at the end of a compound, so "mel" finds "hvedemel". Italian plurals
    change the last vowel ("pomodoro", "pomodori")."""
    endings = "|".join(ENDINGS[lang])
    parts = []
    for name in names:
        n = re.escape(name)
        if lang == "it-it" and name[-1:] in "aeio" and len(name) > 3:
            n = re.escape(name[:-1]) + "[aeio]"
        head = "" if lang in COMPOUNDS else r"(?<!\w)"
        tail = f"(?:{endings})?" if endings else ""
        parts.append(rf"{head}{n}{tail}(?!\w)")
    return re.compile("|".join(parts), re.IGNORECASE) if parts else None


def build_index(names):
    titles = json.loads((DATA / "titles.json").read_text(encoding="utf-8"))
    index = {}
    for source in SOURCES:
        recipes = json.loads((DATA / f"recipes_{source}.json").read_text(encoding="utf-8"))
        keys = sorted(titles[source])
        patterns = {c: name_pattern(n.get(source, []), source) for c, n in names.items()}
        index[source] = {}
        for number, key in enumerate(keys):
            text = " \n ".join(recipes[key]["ingredients"])
            for concept, pattern in patterns.items():
                if pattern is not None and pattern.search(text):
                    index[source].setdefault(concept, []).append(number)
        print(f"  {source}: {len(keys)} recipes, {sum(map(len, index[source].values()))} uses")
    path = DATA / "ingredient_index.json"
    path.write_text(json.dumps(index, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:] == ["--index"]:
        names = json.loads((DATA / "ingredients.json").read_text(encoding="utf-8"))
    else:
        names = build_names()
    build_index(names)
