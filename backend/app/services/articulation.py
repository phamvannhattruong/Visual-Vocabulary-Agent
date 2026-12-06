"""English articulation guides used by the pronunciation tutor."""

import re

# English teaching symbols and articulations, cross-checked against the IPA
# chart and Essentials of Linguistics 2e, chapters 3.3–3.5.
_GUIDES = {
    "i": ("see", "Nâng phần trước lưỡi lên cao, giữ hàm gần khép và môi không tròn."),
    "ɪ": ("ship", "Hạ lưỡi và mở hàm nhẹ hơn so với /i/; để môi thư giãn, không tròn."),
    "ɛ": ("bed", "Mở hàm vừa, đặt phần trước lưỡi ở độ cao trung bình thấp và giữ môi không tròn."),
    "æ": ("cat", "Hạ hàm rộng hơn /ɛ/, giữ lưỡi về phía trước và môi không tròn."),
    "ʌ": ("cup", "Mở hàm vừa, giữ thân lưỡi gần giữa miệng và môi không tròn."),
    "ɑ": ("father", "Hạ hàm, giữ thân lưỡi thấp về phía sau và môi không tròn."),
    "ɒ": ("hot", "Mở hàm, hạ lưỡi về sau và làm tròn môi nhẹ. Đây là một cách đọc tiếng Anh Anh."),
    "ɔ": ("law", "Giữ lưỡi về phía sau, mở hàm vừa và làm tròn môi."),
    "ʊ": ("book", "Đưa thân lưỡi lên gần phía sau và làm tròn môi nhẹ."),
    "u": ("food", "Nâng thân lưỡi lên cao và làm tròn môi; giữ hàm gần khép."),
    "ɜː": ("bird", "Đặt thân lưỡi ở giữa miệng và giữ môi không tròn. Đây là dạng không có /r/ cuối trong một số giọng Anh."),
    "ə": ("about", "Thả lỏng hàm, lưỡi và môi. Phát âm nhẹ ở âm tiết không nhấn."),
    "ɝ": ("bird", "Nâng thân lưỡi hoặc hơi cong đầu lưỡi mà không chạm vòm. Giữ cộng hưởng /ɹ/ trong nguyên âm có trọng âm."),
    "ɚ": ("mother", "Giữ cộng hưởng /ɹ/ như /ɝ/, nhưng đọc nhẹ ở âm tiết không nhấn."),
    "eɪ": ("face", "Bắt đầu bằng nguyên âm trước rồi nâng lưỡi và khép hàm dần về /ɪ/."),
    "aɪ": ("my", "Bắt đầu với hàm mở, sau đó nâng lưỡi về phía trước và khép dần về /ɪ/."),
    "ɔɪ": ("boy", "Bắt đầu ở /ɔ/ với môi tròn, sau đó bỏ tròn môi và trượt về /ɪ/."),
    "aʊ": ("now", "Bắt đầu với hàm mở rồi khép dần và làm tròn môi về phía /ʊ/."),
    "oʊ": ("go", "Bắt đầu với môi tròn và giữ tròn môi khi trượt về /ʊ/."),
    "əʊ": ("go", "Bắt đầu gần /ə/ với môi thư giãn, rồi làm tròn môi khi trượt về /ʊ/."),
    "ɪə": ("near", "Bắt đầu ở /ɪ/, rồi thả lỏng lưỡi về giữa miệng để tới /ə/."),
    "eə": ("hair", "Bắt đầu với lưỡi phía trước rồi trượt dần về vị trí trung tâm của /ə/."),
    "ʊə": ("tour", "Bắt đầu ở /ʊ/ với môi hơi tròn rồi thả lỏng về /ə/. Cách đọc này thay đổi theo giọng."),
    "p": ("pen", "Khép hai môi để chặn hơi rồi mở môi để nhả hơi, không rung dây thanh."),
    "b": ("bed", "Khép hai môi rồi mở ra, có rung dây thanh."),
    "t": ("ten", "Chạm đầu lưỡi vào lợi trên ngay sau răng cửa rồi nhả lưỡi, không rung dây thanh."),
    "d": ("dog", "Chạm đầu lưỡi vào lợi trên ngay sau răng cửa rồi nhả lưỡi, có rung dây thanh."),
    "k": ("cat", "Chạm phần sau lưỡi vào ngạc mềm rồi nhả, không rung dây thanh."),
    "ɡ": ("go", "Chạm phần sau lưỡi vào ngạc mềm rồi nhả, có rung dây thanh."),
    "f": ("fish", "Chạm nhẹ môi dưới vào rìa răng trên và thổi hơi qua khe, không rung dây thanh."),
    "v": ("van", "Chạm nhẹ môi dưới vào rìa răng trên, cho hơi qua khe và rung dây thanh."),
    "θ": ("think", "Đặt nhẹ đầu lưỡi giữa hai hàm răng hoặc sát răng trên, rồi thổi hơi qua khe. Không rung dây thanh."),
    "ð": ("this", "Đặt lưỡi giống /θ/, cho hơi đi qua khe và rung dây thanh."),
    "s": ("see", "Đưa đầu hoặc mặt lưỡi sát lợi trên, chừa khe nhỏ cho hơi đi qua, không rung dây thanh."),
    "z": ("zoo", "Giữ vị trí lưỡi như /s/, cho hơi qua khe và rung dây thanh."),
    "ʃ": ("she", "Đưa mặt lưỡi tới ngay sau lợi trên, chừa khe cho hơi thoát, có thể hơi tròn môi."),
    "ʒ": ("vision", "Giữ vị trí lưỡi như /ʃ/, cho hơi qua khe và rung dây thanh."),
    "tʃ": ("chair", "Chặn hơi bằng mặt lưỡi ngay sau lợi rồi nhả qua khe hẹp như /ʃ/, không rung dây thanh."),
    "dʒ": ("jump", "Chặn hơi rồi nhả như /tʃ/, có rung dây thanh."),
    "m": ("man", "Khép hai môi để hơi thoát qua mũi."),
    "n": ("name", "Chạm đầu lưỡi vào lợi trên để hơi thoát qua mũi."),
    "ŋ": ("sing", "Chạm phần sau lưỡi vào ngạc mềm để hơi thoát qua mũi."),
    "h": ("hat", "Để miệng vào tư thế của nguyên âm tiếp theo và cho hơi thoát nhẹ."),
    "l": ("leg", "Đặt đầu lưỡi lên lợi trên và để hơi đi qua hai bên lưỡi."),
    "ɹ": ("red", "Nâng thân lưỡi hoặc hơi cong đầu lưỡi; tránh chạm hay rung đầu lưỡi vào vòm miệng."),
    "j": ("yes", "Nâng phần trước lưỡi gần ngạc cứng rồi trượt nhanh sang nguyên âm kế tiếp."),
    "w": ("we", "Làm tròn môi, nâng thân lưỡi về phía sau rồi trượt sang nguyên âm kế tiếp."),
}
_ALIASES = {"e": "ɛ", "g": "ɡ", "r": "ɹ", "iː": "i", "uː": "u", "ɑː": "ɑ", "ɔː": "ɔ", "ɛə": "eə"}
_SOUND_NOTATION = re.compile(r"/([^/\s]+)/|\[([^\]\s]+)\]")
_BARE_SOUND = re.compile(
    r"\b(?:(?<!phát )(?<!phiên )âm|khẩu hình(?: của)?)\s+(?!âm\b)([^\s?!,.;/\[\]]+)"
)
_ARTICULATION_REQUEST = re.compile(
    r"\b(?:khẩu hình|đặt (?:đầu )?lưỡi|vị trí lưỡi|đặt môi|chu môi|mouth shape|tongue placement)\b"
)
_SOUND_REQUEST = re.compile(r"\b(?:âm|ipa|phoneme|sound|phát âm|đọc)\b")


def asks_about_articulation(message: str) -> bool:
    return bool(_ARTICULATION_REQUEST.search(message.casefold()))


def _guide(symbol: str) -> tuple[str, str] | None:
    key = symbol.replace(":", "ː").replace("͡", "").replace("͜", "")
    return _GUIDES.get(_ALIASES.get(key, key))


def _requested_sounds(message: str) -> list[str]:
    text = message.casefold().strip()
    if _guide(text) and not text.isascii():
        return [text]
    if asks_about_articulation(text) or _SOUND_REQUEST.search(text) or _SOUND_NOTATION.fullmatch(text):
        symbols = [left or right for left, right in _SOUND_NOTATION.findall(text)]
        if symbols:
            return list(dict.fromkeys(symbols))
        symbols = [
            sound
            for token in _BARE_SOUND.findall(text)
            for sound in (("θ", "ð") if token == "th" else (token,))
            if _guide(sound)
        ]
        if not symbols:
            symbols = [token for token in text.rstrip("?.!").split() if not token.isascii() and _guide(token)]
        return list(dict.fromkeys(symbols))
    return []


def articulation_steps(symbols: list[str], *, include_examples: bool = False) -> list[str]:
    lines = []
    for symbol in dict.fromkeys(symbols):
        guide = _guide(symbol)
        if guide:
            example, instruction = guide
            suffix = f" Ví dụ: **{example}**." if include_examples else ""
            lines.append(f"- **/{symbol}/**: {instruction}{suffix}")
    return lines


def lookup_sound_guide(message: str) -> str | None:
    symbols = _requested_sounds(message)
    if not symbols:
        return None
    steps = articulation_steps(symbols, include_examples=True)
    if len(steps) < len(symbols):
        steps.append("Một số ký hiệu chưa có hướng dẫn khẩu hình trong VVA.")
    return "\n".join([
        "**Khẩu hình khi phát âm**", "", *steps,
        "", "[Xem bảng IPA và nghe âm mẫu](/ipa).",
    ])
