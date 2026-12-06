"""Answer word pronunciation lookups using the local CMUdict data."""

import re

from backend.app.services.articulation import articulation_steps, asks_about_articulation, lookup_sound_guide
from backend.app.utils.pronunciation import arpabet_to_ipa, word_pronunciation_variants

_WORD = r"[a-z]+(?:[-'’][a-z]+)*"
_TERM = rf"""["'‘’“”`]*(?P<word>{_WORD})(?!\w|[-'’][a-z])["'‘’“”`]*"""
_WORD_REQUESTS = tuple(re.compile(pattern) for pattern in (
    rf"\btừ\s+{_TERM}",
    rf"\b(?:phát âm|phiên âm|ipa|trọng âm|cách đọc|đọc|khẩu hình(?: miệng)?)(?:\s*:\s*|\s+)(?:của\s+)?(?:từ\s+)?{_TERM}",
    rf"\b(?:pronounce|pronunciation of|ipa for)\s+(?:the word\s+)?{_TERM}",
    rf"^{_TERM}\s+(?:đọc|phát âm|trọng âm|ipa|pronunciation|khẩu hình|có\s+(?:đọc|chữ))\b",
))
_PRONUNCIATION = re.compile(
    r"\b(?:phát âm|phiên âm|ipa|trọng âm|đọc|câm|pronounce|pronunciation|silent)\b"
)
_BARE_WORD = re.compile(rf"^(?:(?:hướng dẫn\s+(?:cho\s+(?:tôi|em|mình)\s+)?)?từ\s+)?{_TERM}\s*[?.!]?$")
_FOLLOW_UP = re.compile(r"^(?:cho .{0,30}ví dụ|trọng âm|có âm câm không|chữ nào câm)")
_OTHER_REQUEST = re.compile(r"\b(?:phân biệt|so sánh|khác nhau|đuôi)\b")
_NOT_A_TARGET = {"a", "anh", "cua", "em", "gi", "hello", "hi", "ipa", "khi", "la", "nhu", "toi"}

_SILENT_LETTERS = {
    "debt": "b",
    "doubt": "b",
    "knight": "k",
    "know": "k",
    "lamb": "b",
    "receipt": "p",
    "subtle": "b",
    "write": "w",
}
_READ_VARIANTS = {
    "ɹid": "dạng nguyên mẫu, hiện tại và danh từ",
    "ɹɛd": "dạng quá khứ và quá khứ phân từ",
}
_EXAMPLES = {
    "debt": "She paid off her **debt**. (Cô ấy đã trả hết nợ.)",
    "read": "I **read** every day (/ɹid/). (Tôi đọc mỗi ngày.)\n"
            "Yesterday, I **read** a book (/ɹɛd/). (Hôm qua tôi đọc một cuốn sách.)",
}


def _requested_word(message: str) -> str | None:
    text = message.casefold().strip()
    if _OTHER_REQUEST.search(text):
        return None
    bare_match = _BARE_WORD.fullmatch(text)
    if bare_match and bare_match["word"] not in _NOT_A_TARGET:
        return bare_match["word"].replace("’", "'")
    if _PRONUNCIATION.search(text) or asks_about_articulation(text):
        for pattern in _WORD_REQUESTS:
            for match in pattern.finditer(text):
                if match["word"] not in _NOT_A_TARGET:
                    return match["word"].replace("’", "'")
    return None


def _format_lookup(word: str, *, include_example: bool, include_articulation: bool) -> str:
    variants = word_pronunciation_variants(word)
    if not variants:
        return f"Chưa tìm thấy phiên âm của **{word}** trong CMUdict. Bạn có thể kiểm tra lại chính tả."

    lines = [f"**{word}** · Phát âm tiếng Anh Mỹ", ""]
    all_sounds = []
    for variant in variants:
        sounds = tuple(arpabet_to_ipa(phone) for phone in variant)
        all_sounds.extend(sounds)
        ipa = "".join(sounds)
        label = _READ_VARIANTS.get(ipa) if word == "read" else None
        line = f"- **IPA:** /{ipa}/" + (f" ({label})" if label else "")
        lines.append(line)
        vowels = [phone for phone in variant if phone[-1].isdigit()]
        if len(variants) == 1:
            lines.append("- **Các âm:** " + " + ".join(f"/{sound}/" for sound in sounds))
        stressed = [str(i) for i, phone in enumerate(vowels, start=1) if phone.endswith("1")]
        if len(vowels) > 1 and stressed:
            lines.append(f"- **Trọng âm chính:** Âm tiết {', '.join(stressed)}.")

    if word in _SILENT_LETTERS:
        lines.append(f"- **Chữ câm:** Không phát âm chữ **{_SILENT_LETTERS[word]}**.")
    if include_articulation:
        lines.extend(("", "**Khẩu hình theo từng âm**", "", *articulation_steps(all_sounds)))
    if include_example:
        example = _EXAMPLES.get(word)
        if example:
            lines.extend(("", "**Ví dụ**", example))
        else:
            lines.extend(("", "Bạn có thể gửi một câu chứa từ này để luyện đọc theo ngữ cảnh."))

    lines.extend(("", "Nguồn phiên âm: [CMUdict](https://github.com/cmusphinx/cmudict)."))
    return "\n".join(lines)


def lookup_pronunciation_reply(message: str, history: list[dict[str, str]]) -> str | None:
    """Use a fixed Vietnamese format for sounds, words, and related follow-ups."""
    sound_reply = lookup_sound_guide(message)
    if sound_reply:
        return sound_reply

    word = _requested_word(message)
    include_articulation = asks_about_articulation(message)
    text = message.casefold().strip()
    if not word and (include_articulation or _FOLLOW_UP.search(text)):
        previous = next(
            (turn["content"] for turn in reversed(history)
             if turn["role"] == "user" and not _FOLLOW_UP.search(turn["content"].casefold().strip())),
            "",
        )
        word = _requested_word(previous)
        if include_articulation and not word:
            return lookup_sound_guide(previous) or (
                "Bạn muốn xem khẩu hình của âm hay từ nào? "
                "Ví dụ: **khẩu hình âm /θ/** hoặc **khẩu hình từ debt**."
            )
    if word:
        return _format_lookup(word, include_example="ví dụ" in text, include_articulation=include_articulation)
    return None
