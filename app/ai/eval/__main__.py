"""
Module entrypoint for `python -m app.ai.eval`.
"""
import argparse
import sys
from app.ai.eval.runner import DEFAULT_DATASET_PATH, DEFAULT_REPORT_PATH, run_golden_evaluation


def main():
    parser = argparse.ArgumentParser(description='Run NetDocVault AI Golden Evaluation Suite')
    parser.add_argument('--mode', choices=['mock', 'live'], default='mock', help='mock (CI) or live (Ollama+Qdrant)')
    parser.add_argument('--dataset', default=DEFAULT_DATASET_PATH, help='Path to golden dataset JSON')
    parser.add_argument('--output', default=DEFAULT_REPORT_PATH, help='Output markdown report path')
    args = parser.parse_args()

    summary = run_golden_evaluation(
        mode=args.mode,
        dataset_path=args.dataset,
        report_path=args.output,
    )
    print(
        f"[EVAL mode={summary['mode']}] total={summary['total_questions']} "
        f"doc_acc={summary['document_accuracy_pct']}% "
        f"loc_acc={summary['location_accuracy_pct']}% "
        f"ood_acc={summary['ood_refusal_accuracy_pct']}% "
        f"rbac_leaks={summary['rbac_leak_count']} "
        f"p50={summary['latency_p50_ms']}ms p95={summary['latency_p95_ms']}ms"
    )
    print(f"Report written to: {args.output}")
    if not summary['passed_targets']:
        sys.exit(1)


if __name__ == '__main__':
    main()
