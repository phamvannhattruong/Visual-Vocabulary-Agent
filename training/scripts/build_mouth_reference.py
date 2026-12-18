"""Build experimental IPA profiles from the original dataset ZIP."""
import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.services.mouth_assessment.reference import DEFAULT_REFERENCE, DEFAULT_ZIP, build, save_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ZIP)
    parser.add_argument("--output", type=Path, default=DEFAULT_REFERENCE)
    args = parser.parse_args()
    try:
        reference = build(args.archive)
        save_json(args.output, reference)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(f"{len(reference['profiles'])} targets, {len(reference['rejected'])} rejected. {args.output}")


if __name__ == "__main__":
    main()
