"""Run held-out questions through the same SSE endpoint as the chatbot UI."""

import argparse
import json
from collections import Counter
from pathlib import Path
from time import monotonic, sleep

import httpx

TRAINING = Path(__file__).resolve().parents[1]
CASES_PATH = TRAINING / "eval" / "chatbot_cases.jsonl"
DEFAULT_RESULTS = TRAINING / "data" / "collected" / "chatbot_eval_results.jsonl"


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run_case(client, case):
    started = monotonic()
    chunks, providers = [], []
    complete = False
    with client.stream("POST", "/api/v1/chat/stream", json={"messages": case["messages"]}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                complete = True
                break
            event = json.loads(data)
            chunks.append(event.get("content", ""))
            provider = (event.get("provider", "unknown"), event.get("model"))
            if provider not in providers:
                providers.append(provider)
    return {
        **case,
        "reply": "".join(chunks),
        "providers": [{"provider": name, "model": model} for name, model in providers],
        "complete": complete,
        "elapsed_seconds": round(monotonic() - started, 2),
    }


def run_suite(client, output, interval=0):
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="\n") as stream:
        for index, case in enumerate(read_jsonl(CASES_PATH)):
            if index and interval:
                sleep(interval)
            try:
                result = run_case(client, case)
            except (httpx.HTTPError, ValueError) as error:
                result = {**case, "complete": False, "error": str(error), "providers": []}
            print(case["id"], result["providers"], flush=True)
            stream.write(json.dumps(result, ensure_ascii=False) + "\n")
            stream.flush()


def score_results(results, grades, provider=None):
    cases = read_jsonl(CASES_PATH)
    ids = {case["id"] for case in cases}
    by_id = {row["id"]: row for row in results}
    if len(results) != len(ids) or ids != by_id.keys() or ids != grades.keys():
        raise ValueError("Results and grades must each cover the 20 evaluation cases")
    if any(type(grade) is not bool for grade in grades.values()):
        raise ValueError("Use true or false for every manual grade")
    counts, totals = Counter(), Counter()
    for case in cases:
        result = by_id[case["id"]]
        sources = {event["provider"] for event in result["providers"]}
        usable = result["complete"] and result.get("reply", "").strip() and bool(sources)
        usable = usable and "unavailable" not in sources and "unknown" not in sources
        totals[case["group"]] += 1
        counts[case["group"]] += bool(usable and (provider is None or sources == {provider}) and grades[case["id"]])

    for group, total in totals.items():
        print(f"{group}: {counts[group]}/{total}")
    score = counts.total()
    passed = score >= 16 and all(counts[group] >= 3 for group in totals) and counts["followup"] == 4
    print(f"Overall: {score}/{len(ids)} ({'pass' if passed else 'below target'})")
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--interval", type=float, default=0, help="seconds between requests")
    parser.add_argument("--grades", type=Path, help="score existing output using a JSON object mapping case IDs to booleans")
    parser.add_argument("--provider", help="count only replies from this provider when scoring")
    args = parser.parse_args()
    if args.interval < 0 or args.timeout <= 0:
        parser.error("use a nonnegative --interval and positive --timeout")
    try:
        if args.grades:
            grades = json.loads(args.grades.read_text(encoding="utf-8"))
            return 0 if score_results(read_jsonl(args.output), grades, args.provider) else 1
        with httpx.Client(base_url=args.base_url, timeout=args.timeout) as client:
            run_suite(client, args.output, args.interval)
        return 0
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"Evaluation failed: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
