"""A cookbook for every Emkay language: the recipes the skill has, translated
ahead of time, so they are read in your language - on any device, with no
translator on it.

    pip install ctranslate2 transformers sentencepiece sacremoses torch
    python3 data/translate_recipes.py fr-fr            # one language
    python3 data/translate_recipes.py fr-fr --limit 20 # a trial

Writes cookbooks/<lang>.json.gz:

    {"en-us": {"Cookbook:Bobotie": {"title": ..., "ingredients": [...],
                                    "steps": [...]}, ...},
     "de-de": {...}, "da-dk": {...}}

- every recipe not already in that language's own cookbook. The title is the
  one data/translate_titles.py made, so finding and reading agree.
- English is the hub, as for the titles: the other cookbooks' recipes are
  first translated to English (the en-us cookbook, made first), then from English to the language - or, for
  Galician and Basque, from English to Spanish and on from there (VIA).
- The same OPUS-MT models as the titles, run with CTranslate2 (int8) - many
  times faster on a CPU than transformers. The GitHub workflow
  "cookbooks" runs one language per job.
- Quantities are never translated: every number, fraction, range and the
  unit written with it as a symbol ("2", "½", "1-2", "350 °F", "200 g") is
  masked before the model sees it and put back after, as ovos-localize does
  with slots. A sentence whose masks don't all come back gets a second
  chance unmasked, kept only if exactly the same numbers come out. One that
  still fails, or comes back broken, drops its whole recipe from that
  language - a recipe with a wrong amount is worse than none; the skill
  then shows the original.

The files are not part of the PyPI package: the skill fetches only its own
language's file from GitHub, for the version it is, the first time it needs
it (see __init__.py, cookbook()).
"""
import argparse
import gzip
import json
import re
import subprocess
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent
OUT = DATA.parent / "cookbooks"
sys.path.insert(0, str(DATA))
from translate_titles import GLUED_RE, MODELS, REPEAT_RE, SOURCES, TO_ENGLISH, VIA, own  # noqa: E402

BATCH = 48
#: a quantity: a number, fraction or range, with a unit written as a symbol
QUANTITY_RE = re.compile(
    r"(?:\d+(?:[.,]\d+)?|[½⅓⅔¼¾⅛⅜⅝⅞])(?:\s*[½⅓⅔¼¾⅛⅜⅝⅞])?"
    r"(?:\s*/\s*\d+)?(?:\s*[-–]\s*(?:\d+(?:[.,]\d+)?|[½⅓⅔¼¾⅛⅜⅝⅞]))?"
    r"(?:\s*(?:°\s*[CF]|°|%|kg|g|mg|ml|dl|cl|l|cm|mm)\b)?")
MASK_RE = re.compile(r"\[(\d+)\]")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÆØÅÄÖÜ0-9])")

_translators = {}


def _translator(model_name):
    """A CTranslate2 translator and tokenizer for an OPUS-MT model,
    converted once into ct2/ (int8)."""
    if model_name not in _translators:
        import ctranslate2
        from transformers import MarianTokenizer
        out = DATA.parent / "ct2" / model_name.split("/")[-1]
        if not out.exists():
            subprocess.run(["ct2-transformers-converter", "--model", model_name, "--output_dir", str(out),
                            "--quantization", "int8"], check=True)
        _translators[model_name] = (ctranslate2.Translator(str(out), compute_type="int8"),
                                    MarianTokenizer.from_pretrained(model_name))
    return _translators[model_name]


def translate_texts(model_name, texts, prefix=None):
    """Texts translated in order, in batches (each text a sentence or so)."""
    translator, tok = _translator(model_name)
    todo = sorted(set(texts), key=len)
    done = {}
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        src = [tok.convert_ids_to_tokens(tok.encode(f"{prefix} {t}" if prefix else t)) for t in batch]
        results = translator.translate_batch(src, beam_size=2, max_decoding_length=256)
        for text, result in zip(batch, results):
            ids = tok.convert_tokens_to_ids(result.hypotheses[0])
            done[text] = tok.decode(ids, skip_special_tokens=True).strip()
        if (i // BATCH) % 20 == 0:
            print(f"  {model_name}: {min(i + BATCH, len(todo))}/{len(todo)}", flush=True)
    return [done[t] for t in texts]


def mask(line):
    """A line with its quantities masked: ("[0] cup flour", ["2"])."""
    found = []

    def keep(m):
        found.append(m.group(0))
        return f"[{len(found) - 1}]"

    return QUANTITY_RE.sub(keep, line), found


def unmask(text, found):
    """The quantities put back, or None when they didn't all come back."""
    seen = [int(n) for n in MASK_RE.findall(text)]
    if sorted(seen) != list(range(len(found))):
        return None
    return MASK_RE.sub(lambda m: found[int(m.group(1))], text)


NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?|[½⅓⅔¼¾⅛⅜⅝⅞]")


FRACTIONS = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅛": "1/8", "⅜": "3/8",
             "⅝": "5/8", "⅞": "7/8"}


#: "1⁄2" (the fraction slash a model writes) back to "½", as the recipe had it
SLASHED_RE = re.compile(r"\d⁄\d")
UNSLASH = {written.replace("/", "⁄"): fraction for fraction, written in FRACTIONS.items()}


def numbers(text):
    """The numbers in a text, in order - "1,5" and "1.5" alike, and "½" as
    "1⁄2" or "1/2", as models often write it."""
    for fraction, written in FRACTIONS.items():
        text = text.replace(fraction, f" {written} ")
    return [n.replace(",", ".") for n in NUMBER_RE.findall(text)]


def restore(masked, found):
    """The sentence as it was before masking."""
    return MASK_RE.sub(lambda m: found[int(m.group(1))], masked)


def broken(source, text):
    return (not text or len(text) > 3 * len(source) + 30
            or (REPEAT_RE.search(text) and not REPEAT_RE.search(source))
            or (GLUED_RE.search(text) and not GLUED_RE.search(source)))


def translate_recipes(model_name, recipes, prefix=None):
    """{key: recipe} translated; a recipe with any line that doesn't come
    through intact is left out. Lines are cut into sentences, as a long
    line is cut short by the model."""
    pieces = []          # (key, field, line number, sentence number, masked, quantities)
    for key, recipe in recipes.items():
        for field in ("ingredients", "steps"):
            for n, line in enumerate(recipe[field]):
                for s, sentence in enumerate(SENTENCE_RE.split(line)):
                    masked, found = mask(sentence)
                    pieces.append((key, field, n, s, masked, found))
    texts = translate_texts(model_name, [p[4] for p in pieces], prefix)
    results = [unmask(text, p[5]) if not broken(p[4], text) else None for p, text in zip(pieces, texts)]
    # a second chance for what lost its masks (small models, e.g. Basque and
    # Swedish, mangle them): the sentence as it is, kept only if exactly the
    # same numbers come out as went in
    again = [i for i, r in enumerate(results) if r is None]
    if again:
        print(f"  {len(again)} sentences again, without masks", flush=True)
        plain = [restore(pieces[i][4], pieces[i][5]) for i in again]
        for i, source, text in zip(again, plain, translate_texts(model_name, plain, prefix)):
            if not broken(source, text) and numbers(text) == numbers(source):
                results[i] = SLASHED_RE.sub(lambda m: UNSLASH.get(m.group(0), m.group(0)), text)
    lines, bad = {}, set()
    for (key, field, n, s, masked, found), restored in zip(pieces, results):
        if restored is None:
            bad.add(key)
            continue
        lines.setdefault((key, field, n), {})[s] = restored
    out = {}
    for key, recipe in recipes.items():
        if key in bad:
            continue
        out[key] = {field: [" ".join(v for _, v in sorted(lines[(key, field, n)].items()))
                            for n in range(len(recipe[field]))]
                    for field in ("ingredients", "steps")}
    return out, len(bad)


def load(source):
    with open(DATA / f"recipes_{source}.json", encoding="utf-8") as f:
        return json.load(f)


def english_hub(recipes, lang, limit):
    """Every other cookbook in English. Taken from cookbooks/en-us.json.gz
    when it is there - the workflow makes it first, in its own job, so the
    other languages' jobs don't each translate ~6,000 recipes to English
    again - otherwise translated here."""
    hub = OUT / "en-us.json.gz"
    english = {}
    if lang != "en-us" and hub.exists() and not limit:
        with gzip.open(hub, "rt", encoding="utf-8") as f:
            english = json.load(f)
        print(f"English from {hub.name}", flush=True)
    for source, model_name in TO_ENGLISH.items():
        if source not in own(lang) and source not in english:   # a cookbook the file hasn't got
            print(f"{source} -> en-us", flush=True)
            english[source], dropped = translate_recipes(model_name, recipes[source])
            print(f"   {len(english[source])} recipes, {dropped} left out", flush=True)
    english["en-us"] = recipes["en-us"]
    return english


def main(lang, limit=None):
    recipes = {source: load(source) for source in SOURCES}
    if limit:
        recipes = {s: dict(list(r.items())[:limit]) for s, r in recipes.items()}
    titles = json.loads((DATA / f"titles_{lang}.json").read_text(encoding="utf-8"))
    english = english_hub(recipes, lang, limit)
    cookbook = {}
    for source in SOURCES:
        if source in own(lang):
            continue
        if lang == "en-us":
            translated = english[source]
        else:
            hub = english[source]
            if lang in VIA:        # Galician and Basque go via Spanish (#11)
                if source == VIA[lang]:
                    hub = recipes[source]
                else:
                    print(f"{source} -> {VIA[lang]}", flush=True)
                    hub, dropped = translate_recipes(MODELS[VIA[lang]][0], hub, MODELS[VIA[lang]][1])
                    print(f"   {len(hub)} recipes, {dropped} left out", flush=True)
            model_name, prefix = MODELS[lang]
            print(f"{source} -> {lang}", flush=True)
            translated, dropped = translate_recipes(model_name, hub, prefix)
            print(f"   {len(translated)} recipes, {dropped} left out", flush=True)
        cookbook[source] = {
            key: {"title": titles.get(source, {}).get(key) or recipes[source][key]["title"],
                  "ingredients": recipe["ingredients"], "steps": recipe["steps"]}
            for key, recipe in translated.items()}
    OUT.mkdir(exist_ok=True)
    path = OUT / f"{lang}.json.gz"
    data = json.dumps(cookbook, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    # no time stamp in the file: the same cookbook gives the same bytes, so
    # git only sees a change when there is one
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as f:
        f.write(data)
    print(f"{path.name}: {sum(map(len, cookbook.values()))} recipes", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lang", choices=sorted(MODELS))
    parser.add_argument("--limit", type=int, help="only the first N recipes of each cookbook (a trial)")
    args = parser.parse_args()
    main(args.lang, args.limit)
