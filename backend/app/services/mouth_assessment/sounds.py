"""Visual evidence required for practice. Keep the trained class order fixed."""
from enum import Enum


class Motion(Enum):
    OPEN = "open"
    CLOSE_RELEASE = "close_release"
    HOLD_CLOSED = "hold_closed"


# Adding a practice target does not add a class to the existing SVM.
TARGETS = ("iː", "uː", "ɑː", "ɔː", "p", "m")
PRACTICE = {
    "iː": Motion.OPEN,
    "uː": Motion.OPEN,
    "ɑː": Motion.OPEN,
    "ɔː": Motion.OPEN,
    "p": Motion.CLOSE_RELEASE,
    "m": Motion.HOLD_CLOSED,
    "b": Motion.CLOSE_RELEASE,
}
PRACTICE_TARGETS = tuple(PRACTICE)


def needs_contact(ipa):
    return PRACTICE.get(ipa) in (Motion.CLOSE_RELEASE, Motion.HOLD_CLOSED)
