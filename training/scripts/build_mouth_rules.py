"""Build a reproducible descriptive policy from all practice targets."""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.services.mouth_assessment.reference import DEFAULT_ZIP, PRACTICE_TARGETS, build
from backend.app.services.mouth_assessment.rules import RULES_PATH, compile_rules


def export(reference, path=RULES_PATH, *, replace=False):
    rules = compile_rules(reference)
    raw = (json.dumps(rules, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()
    if path.exists() and path.read_bytes() == raw:
        return rules
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb" if replace else "xb") as stream:
        stream.write(raw)
    return rules


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ZIP)
    parser.add_argument("--output", type=Path, default=RULES_PATH)
    parser.add_argument("--replace", action="store_true", help="Replace an existing different policy")
    args = parser.parse_args()
    ref = build(args.archive, targets=PRACTICE_TARGETS)
    policy = export(ref, args.output, replace=args.replace)
    print(f"{len(policy['targets'])} targets, {len(ref['rejected'])} rejected. {args.output}")
