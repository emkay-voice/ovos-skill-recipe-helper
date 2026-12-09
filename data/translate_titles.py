"""Every recipe's title in every Emkay language, so a dish can be found by
its name in any of them.

    pip install ctranslate2 transformers sentencepiece sacremoses torch
    python3 data/translate_titles.py              # all languages
    python3 data/translate_titles.py fr-fr it-it  # just these

The titles are translated on their own, short and quick: with them a French
"recette de bobotie" or a Danish "opskrift på kachumbari" finds the recipe.
The recipes themselves are translated by translate_recipes.py.

Writes data/titles.json (every cookbook's own titles, so the skill finds
a recipe without loading the big recipe files) and data/titles_<lang>.json,
one file per language:

    {"en-us": {"Cookbook:Bobotie": "Bobotie", ...},
     "de-de": {"Kochbuch/ Apfelstrudel": "Strudel aux pommes", ...},
     "da-dk": {...}}

- a recipes file (en-us, da-dk, de-de) maps its key to the title in this
  language. A language's own recipes are not in its own file (their titles
  already are in that language).
- English is the hub: the other cookbooks' titles are first translated to
  English, and every other language is translated from English - also
  Norwegian Bokmål, although Emkay translates its other Norwegian from
  Danish (design/guide/languages.md): the Danish-to-Norwegian model mostly
  hands a Danish title back unchanged. Galician and Basque go on from the
  Spanish translation (VIA): their own small models from English lost
  most amounts in the recipes (#11).
- The models are Helsinki-NLP's OPUS-MT (Apache-2.0 or CC BY 4.0), run on
  the CPU with CTranslate2. A translation that comes back broken (empty, far too long, a word
  repeated over and over) is left out; the title is then still found in its
  own language's words.
"""
import json
import re
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent
#: the cookbooks the skill has, each in its own language (see build_data.py)
SOURCES = ("en-us", "da-dk", "de-de", "fr-fr", "pt-br", "es-es", "nl-nl", "it-it")
#: a language that reads another's cookbook as its own: the Portuguese
#: cookbook is Brazilian, and is read as it is in Portugal too
OWN = {"pt-pt": "pt-br"}

#: language -> (model, a token the model needs in front of the text)
MODELS = {
    "en-us": None,  # the hub; see TO_ENGLISH
    "da-dk": ("Helsinki-NLP/opus-mt-en-da", None),
    "de-de": ("Helsinki-NLP/opus-mt-en-de", None),
    "fr-fr": ("Helsinki-NLP/opus-mt-en-fr", None),
    "it-it": ("Helsinki-NLP/opus-mt-en-it", None),
    "es-es": ("Helsinki-NLP/opus-mt-en-es", None),
    "nl-nl": ("Helsinki-NLP/opus-mt-en-nl", None),
    "sv-se": ("Helsinki-NLP/opus-mt-en-sv", None),
    # the small en-ca, en-gl and en-eu models lost most amounts (#11):
    # Catalan has a big model; Galician and Basque go via Spanish (VIA)
    "ca-es": ("Helsinki-NLP/opus-mt-tc-big-en-cat_oci_spa", ">>cat<<"),
    "gl-es": ("Helsinki-NLP/opus-mt-es-gl", None),
    "eu-es": ("Helsinki-NLP/opus-mt-es-eu", None),
    "pt-pt": ("Helsinki-NLP/opus-mt-tc-big-en-pt", ">>por<<"),
    "pt-br": ("Helsinki-NLP/opus-mt-tc-big-en-pt", ">>por<<"),
    # not from Danish, as Emkay's other Norwegian: opus-mt-da-no mostly
    # hands the Danish title back ("Majuspandekager")
    "nb-no": ("Helsinki-NLP/opus-mt-tc-big-en-gmq", ">>nob<<"),
}
#: languages translated from another language's translation, not from
#: English: language -> the one in between (its model is MODELS[language])
VIA = {"gl-es": "es-es", "eu-es": "es-es"}
TO_ENGLISH = {"da-dk": "Helsinki-NLP/opus-mt-da-en", "de-de": "Helsinki-NLP/opus-mt-de-en",
              "fr-fr": "Helsinki-NLP/opus-mt-fr-en", "pt-br": "Helsinki-NLP/opus-mt-ROMANCE-en",
              "es-es": "Helsinki-NLP/opus-mt-es-en", "nl-nl": "Helsinki-NLP/opus-mt-nl-en",
              "it-it": "Helsinki-NLP/opus-mt-it-en"}


def own(lang):
    """The cookbooks a language reads as they are: its own, and the one it
    shares (OWN)."""
    return {lang, OWN.get(lang)}



def _translate(model_name, texts, prefix=None):
    """Texts translated with one model, in order - with CTranslate2, as the
    cookbooks are (translate_recipes.py)."""
    from translate_recipes import translate_texts
    return translate_texts(model_name, texts, prefix)


REPEAT_RE = re.compile(r"\b(\w+)\b(?:\W+\1\b){2,}", re.IGNORECASE)
GLUED_RE = re.compile(r"[a-zß-ÿ][A-ZÀ-Þ]")


def usable(source, translated):
    """A translation worth keeping: not empty, not run away, not a word
    stuttered three times (how a small model breaks on a short input)."""
    translated = translated.strip()
    if not translated or len(translated) > 3 * len(source) + 20:
        return None
    if REPEAT_RE.search(translated) and not REPEAT_RE.search(source):
        return None
    # an unknown name gets words glued on: "Bobotie" -> "BobotieCity in Italy"
    if GLUED_RE.search(translated) and not GLUED_RE.search(source):
        return None
    return translated


def from_hub(english, originals, src, lang):
    """A cookbook's titles as a language is translated from them: in
    English, or in the language in between where it goes via one (VIA) -
    straight from that cookbook when it is the one in between."""
    if lang not in VIA:
        return english
    if src == VIA[lang]:
        return originals
    model_name, prefix = MODELS[VIA[lang]]
    return translate_map(model_name, english, prefix)


def load_titles():
    titles = {}
    for lang in SOURCES:
        with open(DATA / f"recipes_{lang}.json", encoding="utf-8") as f:
            titles[lang] = {key: recipe["title"] for key, recipe in json.load(f).items()}
    return titles


_done = {}


def translate_map(model_name, titles, prefix=None):
    """{key: title} translated, leaving out what came back broken. The same
    titles with the same model are translated once (pt-PT and pt-BR share
    their model)."""
    memo = (model_name, prefix, tuple(sorted(titles.items())))
    if memo in _done:
        return _done[memo]
    keys = list(titles)
    done = _translate(model_name, [titles[k] for k in keys], prefix)
    _done[memo] = {k: t for k, t in ((k, usable(titles[k], d)) for k, d in zip(keys, done)) if t}
    return _done[memo]


def write_originals(titles):
    """data/titles.json: every cookbook's own titles, small, so the skill
    can build its index without loading the big recipe files."""
    path = DATA / "titles.json"
    path.write_text(json.dumps(titles, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                    encoding="utf-8")


def main(langs):
    titles = load_titles()
    write_originals(titles)
    # every recipe's title in English first: the hub for the others
    english = {"en-us": titles["en-us"]}
    for lang, model_name in TO_ENGLISH.items():
        print(f"{lang} -> en-us", flush=True)
        english[lang] = translate_map(model_name, titles[lang])
    for lang in langs:
        print(f"-> {lang}", flush=True)
        result = {}
        if lang == "en-us":
            result = {src: english[src] for src in SOURCES if src != "en-us"}
        else:
            model_name, prefix = MODELS[lang]
            for src in SOURCES:
                if src not in own(lang):
                    result[src] = translate_map(model_name, from_hub(english[src], titles[src], src, lang),
                                                prefix)
        path = DATA / f"titles_{lang}.json"
        path.write_text(json.dumps(result, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8")
        print(f"   {path.name}: {sum(map(len, result.values()))} titles", flush=True)


if __name__ == "__main__":
    wanted = [a.lower() for a in sys.argv[1:]] or list(MODELS)
    unknown = [a for a in wanted if a not in MODELS]
    if unknown:
        sys.exit(f"unknown language(s): {unknown}; known: {list(MODELS)}")
    main(wanted)
