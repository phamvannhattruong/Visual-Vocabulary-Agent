"""Predict the closest learned visual class. This is not a pronunciation verdict."""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.services.mouth_assessment.evaluator import read_clip
from backend.app.services.mouth_assessment.ml_features import model_parameters, overlaps, predict_rows, vector
from backend.app.services.mouth_assessment.reference import (
    TARGETS, InsufficientInput, save_json, summarize_clip,
)


def predict(folder, model_path):
    result = dict(experimental=True, task="visual_pattern")
    try:
        model = json.loads(model_path.read_text(encoding="utf-8"))
        model_parameters(model)
        if model["task"] != result["task"] or model["algorithm"] not in ("logistic", "linear_svm"):
            raise ValueError("Incompatible visual classifier")
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return dict(result, status="model_unavailable", reason=str(exc))
    try:
        target, meta, report, frames = read_clip(folder, "", require_label=False)
        if target and target not in TARGETS:
            return dict(result, status="unsupported_target", target_ipa=target)
        sample = summarize_clip(meta, frames, report)
        row = vector(sample, model["variant"])
        label = str(predict_rows(model, [row])[0])
        warnings = list(sample["quality"]["warnings"])
        if any(overlaps(s, sample) for s in model["training_intervals"]):
            warnings.append("training_interval_overlap")
        return dict(result, status="classified", algorithm=model["algorithm"], variant=model["variant"],
                    target_ipa=target or None, predicted_ipa=label, warnings=warnings)
    except InsufficientInput as exc:
        return dict(result, status="insufficient_input", reason=str(exc))
    except (KeyError, OSError, TypeError, ValueError, AttributeError, IndexError) as exc:
        return dict(result, status="invalid_input", reason=str(exc))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = predict(args.folder, args.model)
    if args.output:
        save_json(args.output, result)
    print(json.dumps(result, ensure_ascii=sys.stdout.encoding.lower() != "utf-8", indent=2))
    if result["status"] in ("invalid_input", "model_unavailable"):
        sys.exit(2)
