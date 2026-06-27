from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .harness import evaluate_folder, finalize_review, inspect_file, recognize_file
from .template import load_template
from .template_builder import build_grid_template


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="survey_harness",
        description="Template-based marked survey recognition and accuracy harness.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="Render and inspect a PDF or image file.")
    inspect_parser.add_argument("file", type=Path)
    inspect_parser.add_argument("--output-dir", type=Path, default=Path("outputs/inspect"))
    inspect_parser.add_argument("--dpi", type=int, default=200)

    run_parser = subparsers.add_parser("run", help="Recognize one PDF or image file with a template.")
    run_parser.add_argument("file", type=Path)
    run_parser.add_argument("--template", type=Path, required=True)
    run_parser.add_argument("--output-dir", type=Path, default=Path("outputs/run"))
    run_parser.add_argument("--dpi", type=int, default=200)
    run_parser.add_argument("--debug", action="store_true")
    run_parser.add_argument(
        "--fallback-threshold",
        type=float,
        default=0.5,
        help="Create Codex eye-review fallback files when ambiguous ratio is at or above this value.",
    )

    eval_parser = subparsers.add_parser("evaluate", help="Recognize a folder and compare with answer key.")
    eval_parser.add_argument("--input-dir", type=Path, required=True)
    eval_parser.add_argument("--template", type=Path, required=True)
    eval_parser.add_argument("--answer-key", type=Path, required=True)
    eval_parser.add_argument("--output-dir", type=Path, default=Path("outputs/evaluation"))
    eval_parser.add_argument("--dpi", type=int, default=200)
    eval_parser.add_argument("--debug", action="store_true")

    finalize_parser = subparsers.add_parser("finalize", help="Apply human review decisions to recognized CSV.")
    finalize_parser.add_argument("--recognized", type=Path, required=True)
    finalize_parser.add_argument("--review-decisions", type=Path, required=True)
    finalize_parser.add_argument("--output", type=Path, required=True)

    template_parser = subparsers.add_parser("make-template", help="Create a grid template from a blank form PDF.")
    template_parser.add_argument("form_pdf", type=Path)
    template_parser.add_argument("--output", type=Path, required=True)
    template_parser.add_argument("--template-id", required=True)
    template_parser.add_argument("--name", required=True)
    template_parser.add_argument("--questions", type=int, required=True)
    template_parser.add_argument("--options", type=int, required=True)
    template_parser.add_argument("--dpi", type=int, default=200)
    template_parser.add_argument("--success-threshold", type=float, default=0.95)
    template_parser.add_argument(
        "--multi",
        default="",
        help="Comma-separated multi-response questions, e.g. Q03,Q07-Q10 or 3,7-10.",
    )

    args = parser.parse_args()

    try:
        if args.command == "inspect":
            inspect_file(args.file, args.output_dir, args.dpi)
            return 0
        if args.command == "make-template":
            build_grid_template(
                form_pdf=args.form_pdf,
                output_path=args.output,
                template_id=args.template_id,
                name=args.name,
                question_count=args.questions,
                option_count=args.options,
                dpi=args.dpi,
                success_threshold=args.success_threshold,
                multi_questions=parse_question_set(args.multi),
            )
            return 0
        if args.command == "finalize":
            finalize_review(args.recognized, args.review_decisions, args.output)
            return 0

        template = load_template(args.template)
        if args.command == "run":
            recognize_file(args.file, template, args.output_dir, args.dpi, args.debug, args.fallback_threshold)
            return 0
        if args.command == "evaluate":
            evaluate_folder(args.input_dir, template, args.answer_key, args.output_dir, args.dpi, args.debug)
            return 0
    except Exception as error:
        print(f"[오류] {error}", file=sys.stderr)
        return 1

    parser.error(f"Unknown command: {args.command}")
    return 2


def parse_question_set(value: str) -> set[str]:
    questions: set[str] = set()
    for part in value.split(","):
        part = part.strip().upper()
        if not part:
            continue
        if "-" in part:
            start_raw, end_raw = [item.strip() for item in part.split("-", 1)]
            start = question_number(start_raw)
            end = question_number(end_raw)
            for number in range(start, end + 1):
                questions.add(f"Q{number:02d}")
        else:
            questions.add(f"Q{question_number(part):02d}")
    return questions


def question_number(value: str) -> int:
    value = value.strip().upper()
    if value.startswith("Q"):
        value = value[1:]
    return int(value)
