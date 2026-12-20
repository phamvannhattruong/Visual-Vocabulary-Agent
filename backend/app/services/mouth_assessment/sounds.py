"""Visual evidence required for practice. Keep the trained class order fixed."""
from enum import Enum


class Motion(Enum):
    OPEN = "open"
    CLOSE_RELEASE = "close_release"
    HOLD_CLOSED = "hold_closed"


# Adding a practice target does not add a class to the existing SVM.
TARGETS = ("iː", "uː", "ɑː", "ɔː", "p", "m")
PRACTICE = {
    # Monophthongs (10/12 with >= 5 valid samples; /æ/ and /ɜː/ need more clean clips)
    "iː": Motion.OPEN,
    "ɪ": Motion.OPEN,
    "e": Motion.OPEN,
    "ʌ": Motion.OPEN,
    "ɑː": Motion.OPEN,
    "ɒ": Motion.OPEN,
    "ɔː": Motion.OPEN,
    "ʊ": Motion.OPEN,
    "uː": Motion.OPEN,
    "ə": Motion.OPEN,
    # Diphthongs (5/8 with >= 6 valid samples; /eɪ/, /eə/, /aʊ/ need more clean clips)
    "aɪ": Motion.OPEN,
    "ɔɪ": Motion.OPEN,
    "əʊ": Motion.OPEN,
    "ɪə": Motion.OPEN,
    "ʊə": Motion.OPEN,
    # Consonants (23/24 with >= 5 valid samples; /s/ needs more clean clips)
    "p": Motion.CLOSE_RELEASE,
    "b": Motion.CLOSE_RELEASE,
    "t": Motion.OPEN,
    "d": Motion.OPEN,
    "k": Motion.OPEN,
    "g": Motion.OPEN,
    "f": Motion.OPEN,
    "v": Motion.OPEN,
    "θ": Motion.OPEN,
    "ð": Motion.OPEN,
    "z": Motion.OPEN,
    "ʃ": Motion.OPEN,
    "ʒ": Motion.OPEN,
    "tʃ": Motion.OPEN,
    "dʒ": Motion.OPEN,
    "m": Motion.HOLD_CLOSED,
    "n": Motion.OPEN,
    "ŋ": Motion.OPEN,
    "h": Motion.OPEN,
    "l": Motion.OPEN,
    "r": Motion.OPEN,
    "j": Motion.OPEN,
    "w": Motion.OPEN,
}
PRACTICE_TARGETS = tuple(PRACTICE)


def needs_contact(ipa):
    return PRACTICE.get(ipa) in (Motion.CLOSE_RELEASE, Motion.HOLD_CLOSED)
