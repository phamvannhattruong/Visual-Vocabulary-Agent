"""Collect IPA and bilingual sentence candidates from ipa-dict and Tatoeba."""

import argparse
import json
import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from urllib.request import Request, urlopen


DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "collected"
DEFAULT_WORDS = """
think thin thick thank three teeth tooth bath path both mouth south
this that these those they them then there mother father brother weather
bit beat sit seat ship sheep live leave fill feel fit feet chip cheap
pat bat pack back pin bin pill bill cap cab rope robe
""".split()
IPA_REPO = "https://github.com/open-dict-data/ipa-dict"
IPA_EXPORT = "https://raw.githubusercontent.com/open-dict-data/ipa-dict/master/data"
IPA_LICENSES = {"en_US": "MIT", "en_UK": "GPL-3.0"}
TATOEBA_API = "https://api.tatoeba.org/v1/sentences"
TATOEBA_LICENSES = {
    "CC BY 2.0 FR": "https://creativecommons.org/licenses/by/2.0/fr/",
    "CC0 1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
}
WORD_PATTERN = re.compile(r"[a-z]+(?:'[a-z]+)*")


@contextmanager
def atomic_file(path, mode, **kwargs):
    with NamedTemporaryFile(mode, dir=path.parent, delete=False, **kwargs) as stream:
        temporary = Path(stream.name)
        try:
            yield stream
            stream.close()
            temporary.replace(path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def fetch(url, path, refresh):
    if path.is_file() and path.stat().st_size and not refresh:
        return path

    print(f"Downloading {url}", flush=True)
    request = Request(url, headers={"User-Agent": "VisualVocabularyAgent-DataCollector/1.0"})
    with urlopen(request, timeout=60) as response, atomic_file(path, "wb") as output:
        shutil.copyfileobj(response, output)
        size = output.tell()
        expected = response.headers.get("Content-Length")
        if not size or (expected is not None and size != int(expected)):
            raise ValueError(f"Empty or incomplete download: {url}")
    return path


def pronunciation_records(accent, path, words):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            word, _, pronunciations = line.strip().partition("\t")
            if word.casefold().replace("’", "'") not in words or not pronunciations:
                continue
            yield {
                "word": word,
                "accent": accent,
                "ipa": [value.strip() for value in pronunciations.split(",")],
                "source_id": f"{accent}:{word}",
                "source_url": f"{IPA_REPO}/blob/master/data/{accent}.txt",
                "license": IPA_LICENSES[accent],
                "license_url": f"{IPA_REPO}#credits",
                "review_status": "needs_review",
            }


def sentence_source(sentence):
    sentence_id = sentence["id"]
    license_name = sentence["license"]
    return {
        "source_id": sentence_id,
        "source_url": f"https://tatoeba.org/en/sentences/show/{sentence_id}",
        "text": sentence["text"],
        "author": sentence.get("owner") or "Tatoeba contributors",
        "license": license_name,
        "license_url": TATOEBA_LICENSES[license_name],
    }


def sentence_records(sentences, word, per_word):
    seen = set()
    for english in sentences:
        english_words = WORD_PATTERN.findall(english["text"].casefold().replace("’", "'"))
        if word not in english_words or english.get("license") not in TATOEBA_LICENSES:
            continue
        for vietnamese in english.get("translations", []):
            if vietnamese.get("lang") != "vie" or not vietnamese.get("is_direct"):
                continue
            if vietnamese.get("license") not in TATOEBA_LICENSES or not vietnamese["text"].strip():
                continue
            key = (english["text"].casefold(), vietnamese["text"].casefold())
            if key in seen:
                continue
            seen.add(key)
            yield key, {
                "english": sentence_source(english),
                "vietnamese": sentence_source(vietnamese),
                "words": [word],
                "review_status": "needs_review",
            }
            if len(seen) == per_word:
                return


def collect_sentences(cache, words, per_word, refresh):
    pairs = {}
    limit = max(10, min(per_word * 3, 100))
    for word in sorted(words):
        query = urlencode({
            "lang": "eng",
            "q": f"={word}",
            "sort": "relevance",
            "limit": limit,
            "word_count": "3-20",
            "is_unapproved": "no",
            "trans:lang": "vie",
            "trans:is_direct": "yes",
            "trans:is_unapproved": "no",
        })
        path = fetch(f"{TATOEBA_API}?{query}", cache / f"tatoeba-exact-{word}-{limit}.json", refresh)
        with path.open(encoding="utf-8") as stream:
            sentences = json.load(stream)["data"]
        for key, record in sentence_records(sentences, word, per_word):
            if key in pairs:
                pairs[key]["words"].append(word)
            else:
                pairs[key] = record
    return pairs.values()


def write_jsonl(path, records):
    count = 0
    with atomic_file(path, "w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    print(f"{count} records -> {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--words", nargs="+", default=DEFAULT_WORDS, help="English target words")
    parser.add_argument("--per-word", type=int, default=5, help="maximum sentence pairs per word")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--refresh", action="store_true", help="download fresh copies of source exports")
    args = parser.parse_args()
    words = {word.casefold().replace("’", "'") for word in args.words}
    if args.per_word < 1 or any(not WORD_PATTERN.fullmatch(word) for word in words):
        parser.error("use a positive --per-word and English words separated by spaces")

    cache = args.output_dir / "downloads"
    try:
        cache.mkdir(parents=True, exist_ok=True)
        pronunciations = []
        for accent in IPA_LICENSES:
            ipa_path = fetch(f"{IPA_EXPORT}/{accent}.txt", cache / f"{accent}.txt", args.refresh)
            pronunciations.extend(pronunciation_records(accent, ipa_path, words))

        pairs = collect_sentences(cache, words, args.per_word, args.refresh)
        write_jsonl(args.output_dir / "ipa.jsonl", pronunciations)
        write_jsonl(args.output_dir / "sentences_en_vi.jsonl", pairs)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Collection failed: {error}\n")


if __name__ == "__main__":
    main()
