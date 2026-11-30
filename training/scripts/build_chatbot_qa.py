"""Convert collected IPA and bilingual examples into chatbot QA drafts."""

import argparse
import json
from pathlib import Path

if __package__:
    from .collect_chatbot_data import DEFAULT_OUTPUT, write_jsonl
else:
    from collect_chatbot_data import DEFAULT_OUTPUT, write_jsonl


SYSTEM_PROMPT = (
    "You are an English tutor for Vietnamese learners. Answer questions about English "
    "vocabulary, grammar, translation, or pronunciation. Start with the answer and keep it concise. "
    "Explain in Vietnamese by default and use English for examples or translations when requested. "
    "Politely redirect unrelated questions in Vietnamese."
)
ACCENTS = {"en_UK": "Anh–Anh", "en_US": "Anh–Mỹ"}
SOURCE_FIELDS = ("source_id", "source_url", "license", "license_url")


def read_jsonl(path):
    with path.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number}: {error.msg}") from error
            if not isinstance(record, dict):
                raise ValueError(f"{path}:{line_number}: expected a JSON object")
            yield record


def source_metadata(record):
    source = {field: record[field] for field in SOURCE_FIELDS}
    if "author" in record:
        source["author"] = record["author"]
    return source


def example(task, question, answer, sources):
    return {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ],
        "task": task,
        "review_status": "needs_review",
        "sources": sources,
    }


def pronunciation_examples(records):
    words = {}
    for record in records:
        word = record["word"].strip()
        accent = record["accent"]
        variants = record["ipa"]
        if not word or accent not in ACCENTS or not isinstance(variants, list) or not variants:
            raise ValueError(f"Invalid pronunciation record for {word!r} ({accent!r})")
        group = words.setdefault(word.casefold(), {"word": word, "accents": {}, "sources": []})
        pronunciations = group["accents"].setdefault(accent, {})
        for variant in variants:
            if not isinstance(variant, str) or not variant.strip():
                raise ValueError(f"Invalid IPA variant for {word!r} ({accent!r})")
            pronunciations[variant.strip()] = None
        source = source_metadata(record)
        if source not in group["sources"]:
            group["sources"].append(source)

    for group in words.values():
        word = group["word"]
        labels = []
        lines = []
        for accent, label in ACCENTS.items():
            if accent in group["accents"]:
                labels.append(label)
                lines.append(f"- {label}: {', '.join(group['accents'][accent])}")
        question = f"Từ “{word}” có phiên âm IPA gì theo giọng {' và '.join(labels)}?"
        answer = f"Phiên âm IPA của “{word}”:\n" + "\n".join(lines)
        yield example("pronunciation", question, answer, group["sources"])


def translation_examples(records):
    sentences = {}
    for record in records:
        english = record["english"]
        vietnamese = record["vietnamese"]
        original = english["text"].strip()
        translation = vietnamese["text"].strip()
        if not original or not translation:
            raise ValueError("A bilingual pair contains an empty sentence")
        group = sentences.setdefault(original, {})
        sources = group.setdefault(translation, [])
        pair = {"english": source_metadata(english), "vietnamese": source_metadata(vietnamese)}
        if pair not in sources:
            sources.append(pair)

    for original, translations in sentences.items():
        question = f"Dịch câu “{original}” sang tiếng Việt giúp em."
        if len(translations) == 1:
            answer = next(iter(translations))
        else:
            answer = "Có thể dịch theo các cách sau:\n" + "\n".join(f"- {text}" for text in translations)
        sources = [pair for pairs in translations.values() for pair in pairs]
        yield example("translation", question, answer, sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_OUTPUT, help="directory with collected JSONL files")
    args = parser.parse_args()

    try:
        pronunciation = list(pronunciation_examples(read_jsonl(args.input_dir / "ipa.jsonl")))
        translation = list(translation_examples(read_jsonl(args.input_dir / "sentences_en_vi.jsonl")))
        if not pronunciation and not translation:
            raise ValueError("No collected records to convert")
        print(f"Pronunciation: {len(pronunciation)} | Translation: {len(translation)}")
        write_jsonl(args.input_dir / "chatbot_qa_draft.jsonl", pronunciation + translation)
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as error:
        parser.exit(1, f"Conversion failed: {error}\n")


if __name__ == "__main__":
    main()
