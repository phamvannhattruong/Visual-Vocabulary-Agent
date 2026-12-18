"""Compare a Module 1 recording against a versioned IPA reference."""
import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from uuid import uuid4

from backend.app.services.mouth_assessment.evaluator import evaluate
from backend.app.services.mouth_assessment.reference import DEFAULT_REFERENCE, save_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--ipa", default="")
    parser.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(args.folder, args.ipa, args.reference)
    output = args.output or args.folder.parent / "evaluations" / uuid4().hex / "evaluation.json"
    try:
        save_json(output, result)
    except OSError as exc:
        parser.error(str(exc))
    print(result["status"], *result["reasons"])
    print(output)
    if result["status"] == "invalid_input":
        sys.exit(2)


if __name__ == "__main__":
    main()
