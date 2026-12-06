"""Compare heard phones with US English pronunciation variants from CMUdict."""

import gzip
import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
from unicodedata import normalize

from backend.app.schemas.pronunciation import PronunciationEvaluation
from backend.app.utils.audio import InvalidRecording


# CMUdict: https://github.com/cmusphinx/cmudict/tree/74790861f652b15e4ac49015a90074ad62a27690
_DICTIONARY = Path(__file__).resolve().parents[2] / "resources" / "pronunciation" / "cmudict.dict.gz"

PHONE_IPA = {
    "AA": "ɑ", "AE": "æ", "AH": "ʌ", "AO": "ɔ", "AW": "aʊ", "AX": "ə",
    "AY": "aɪ", "B": "b", "CH": "tʃ", "D": "d", "DH": "ð", "EH": "ɛ",
    "ER": "ɝ", "EY": "eɪ", "F": "f", "G": "ɡ", "HH": "h", "IH": "ɪ",
    "IY": "i", "JH": "dʒ", "K": "k", "L": "l", "M": "m", "N": "n",
    "NG": "ŋ", "OW": "oʊ", "OY": "ɔɪ", "P": "p", "R": "ɹ", "S": "s",
    "SH": "ʃ", "T": "t", "TH": "θ", "UH": "ʊ", "UW": "u", "V": "v",
    "W": "w", "Y": "j", "Z": "z", "ZH": "ʒ",
}

MAX_SCORE_WITH_SOUND_ERROR = 74
_PHONE_ALIASES = {
    "g": ("ɡ",), "ɫ": ("l",), "ɻ": ("ɹ",),
    "ɜ": ("ɝ",), "əɹ": ("ɚ",), "ɐ": ("ʌ",),
    "əl": ("ə", "l"), "l̩": ("ə", "l"),
    "n̩": ("ə", "n"), "m̩": ("ə", "m"),
    "ɑɹ": ("ɑ", "ɹ"), "ɔɹ": ("ɔ", "ɹ"), "oɹ": ("ɔ", "ɹ"),
    "ɛɹ": ("ɛ", "ɹ"), "ɪɹ": ("ɪ", "ɹ"), "ʊɹ": ("ʊ", "ɹ"),
    "aɪɚ": ("aɪ", "ɚ"), "aɪə": ("aɪ", "ə"), "ju": ("j", "u"),
}
_VOWELS = frozenset("ɑ æ ʌ ɔ aʊ ə aɪ ɛ ɝ eɪ ɪ i oʊ ɔɪ ʊ u ɚ".split())
_PHONE_DIACRITICS = str.maketrans("", "", "ːˑʰ˺͜͡")

PhoneSequence = tuple[str, ...]
PronunciationVariants = tuple[PhoneSequence, ...]


def _normalize_phone(value: str) -> str:
    phone = value.strip().upper()
    if phone == "AH0":
        return "AX"
    return re.sub(r"[012]$", "", phone)


@lru_cache(maxsize=1)
def _pronunciation_dictionary() -> dict[str, list[PhoneSequence]]:
    dictionary: dict[str, list[PhoneSequence]] = {}
    with gzip.open(_DICTIONARY, mode="rt", encoding="utf-8") as source:
        for line in source:
            entry = line.split("#", 1)[0].split()
            if len(entry) < 2 or entry[0].startswith(";;;"):
                continue
            word = entry[0].split("(", 1)[0].casefold()
            phones = tuple(entry[1:])
            variants = dictionary.setdefault(word, [])
            if phones and phones not in variants:
                variants.append(phones)
    return dictionary


def word_pronunciation_variants(word: str) -> PronunciationVariants:
    """Return the dictionary's ARPAbet variants with their stress markers."""
    key = word.casefold().replace("’", "'")
    return tuple(_pronunciation_dictionary().get(key, ()))


def arpabet_to_ipa(phone: str) -> str:
    return "ɚ" if phone == "ER0" else PHONE_IPA[_normalize_phone(phone)]


def reference_pronunciations(target: str) -> list[PronunciationVariants]:
    normalized = target.casefold().replace("’", "'").strip(" \t\n.,!?")
    dictionary = _pronunciation_dictionary()
    words = [normalized] if normalized in dictionary else re.split(r"[\s-]+", normalized)
    references = [
        tuple(dict.fromkeys(
            tuple(arpabet_to_ipa(phone) for phone in variant)
            for variant in dictionary.get(word, ())
        ))
        for word in words
    ]
    if not all(references):
        raise InvalidRecording("Chưa có phiên âm tham chiếu cho từ này. Hãy chọn từ khác để luyện.")
    return references


class _Alignment(NamedTuple):
    errors: int = 0
    reference_length: int = 0
    first_difference: tuple[str | None, str | None] | None = None

    def compare(self, expected: str | None, heard: str | None, *, accepts_flap: bool = False) -> "_Alignment":
        differs = expected != heard and not (accepts_flap and heard == "ɾ")
        difference = self.first_difference or ((expected, heard) if differs else None)
        return _Alignment(self.errors + differs, self.reference_length + (expected is not None), difference)

    def rank(self) -> tuple[int, int]:
        return self.errors, -self.reference_length


def _best_alignment(references: list[PronunciationVariants], heard: PhoneSequence) -> _Alignment:
    # Each cell represents the best alignment for one prefix of the heard phones.
    previous = [_Alignment()]
    for phone in heard:
        previous.append(previous[-1].compare(None, phone))

    for variants in references:
        variant_rows = []
        for variant in variants:
            row = previous
            for index, expected in enumerate(variant):
                accepts_flap = (
                    expected in {"t", "d"} and 0 < index < len(variant) - 1
                    and variant[index - 1] in _VOWELS and variant[index + 1] in {"ə", "ɚ"}
                )
                next_row = [row[0].compare(expected, None)]
                for i, observed in enumerate(heard):
                    choices = (
                        row[i].compare(expected, observed, accepts_flap=accepts_flap),
                        row[i + 1].compare(expected, None),
                        next_row[i].compare(None, observed),
                    )
                    next_row.append(min(choices, key=_Alignment.rank))
                row = next_row
            variant_rows.append(row)
        previous = [min(cells, key=_Alignment.rank) for cells in zip(*variant_rows)]
    return previous[-1]


def grade_pronunciation(references: list[PronunciationVariants], observed: list[str] | None) -> PronunciationEvaluation:
    if not observed:
        raise InvalidRecording("Không nghe rõ các âm trong bản ghi. Hãy thu âm lại.")

    heard = []
    for token in observed:
        phone = normalize("NFC", token).translate(_PHONE_DIACRITICS)
        heard.extend(_PHONE_ALIASES.get(phone, (phone,)))

    alignment = _best_alignment(references, tuple(heard))
    if alignment.first_difference is None:
        return PronunciationEvaluation(
            score=100,
            feedback="Các âm nghe được khớp với một cách phát âm tham chiếu.",
            tip="Tiếp tục luyện và nghe lại âm mẫu nếu cần.",
        )

    expected, actual = alignment.first_difference
    if expected is None:
        feedback = f"Nghe thấy âm thừa /{actual}/."
    elif actual is None:
        feedback = f"Chưa nghe thấy âm /{expected}/."
    else:
        feedback = f"Nghe thấy âm gần /{actual}/ ở chỗ cần âm /{expected}/."
    length = max(len(heard), alignment.reference_length)
    score = min(round(100 * (1 - alignment.errors / length)), MAX_SCORE_WITH_SOUND_ERROR)
    return PronunciationEvaluation(
        score=score,
        feedback=feedback,
        tip="Nghe mẫu, tập riêng âm vừa được chỉ ra rồi thu âm lại cả từ.",
    )
