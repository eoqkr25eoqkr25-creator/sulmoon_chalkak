from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path
from typing import Iterable

import pandas as pd
from PIL import Image, ImageDraw

from .recognizer import RecognitionResult, recognize_image
from .render import load_pages
from .template import PageTemplate, SurveyTemplate


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
DEFAULT_FALLBACK_THRESHOLD = 0.5
INVALID_VALUE = "무효"


def inspect_file(file_path: Path, output_dir: Path, dpi: int = 200) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    pages = load_pages(file_path, dpi=dpi)
    metadata = {
        "file": str(file_path),
        "page_count": len(pages),
        "pages": [],
    }
    for index, page in enumerate(pages, start=1):
        page_path = output_dir / f"{file_path.stem}_page_{index}.png"
        page.image.save(page_path)
        metadata["pages"].append(
            {
                "page": index,
                "width": page.image.width,
                "height": page.image.height,
                "image": str(page_path),
            }
        )
    (output_dir / "inspect.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[완료] {len(pages)} page(s) rendered to {output_dir}")


def recognize_file(
    file_path: Path,
    template: SurveyTemplate,
    output_dir: Path,
    dpi: int = 200,
    debug: bool = False,
    fallback_threshold: float = DEFAULT_FALLBACK_THRESHOLD,
) -> list[RecognitionResult]:
    output_dir.mkdir(parents=True, exist_ok=True)
    pages = load_pages(file_path, dpi=dpi)
    results: list[RecognitionResult] = []
    for page in pages:
        page_template = template.page(page.index)
        page_results = recognize_image(page.image, page_template)
        for result in page_results:
            result.source_file = file_path.name
            result.page = page.index
        results.extend(page_results)
        if debug:
            debug_path = output_dir / f"{file_path.stem}_page_{page.index}_debug.png"
            draw_debug(page.image, page_template, page_results).save(debug_path)

    result_rows = [asdict(result) for result in results]
    csv_path = output_dir / f"{file_path.stem}_recognized.csv"
    json_path = output_dir / f"{file_path.stem}_recognized.json"
    summary_path = output_dir / f"{file_path.stem}_summary.md"
    _write_csv(csv_path, result_rows)
    json_path.write_text(json.dumps(result_rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_recognition_summary(summary_path, file_path.name, results)
    write_review_queue(output_dir / "review", file_path.name, pages, template, results)
    write_fallback_package_if_needed(output_dir, file_path.name, pages, template, results, fallback_threshold)
    print(f"[완료] recognized {len(results)} question(s): {csv_path}")
    return results


def evaluate_folder(
    input_dir: Path,
    template: SurveyTemplate,
    answer_key_path: Path,
    output_dir: Path,
    dpi: int = 200,
    debug: bool = False,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    answer_key = pd.read_csv(answer_key_path, dtype=str).fillna("")
    required = {"source_file", "question_id", "expected_value"}
    missing = required.difference(answer_key.columns)
    if missing:
        raise ValueError(f"answer key is missing columns: {', '.join(sorted(missing))}")

    rows: list[dict[str, object]] = []
    for file_path in iter_input_files(input_dir):
        file_output = output_dir / "files" / file_path.stem
        recognized = recognize_file(file_path, template, file_output, dpi=dpi, debug=debug)
        for result in recognized:
            rows.append(asdict(result))

    recognized_df = pd.DataFrame(rows)
    if recognized_df.empty:
        raise ValueError(f"No supported input files found in {input_dir}")

    join_columns = ["source_file", "question_id"]
    if "page" in answer_key.columns:
        answer_key["page"] = answer_key["page"].astype(int)
        recognized_df["page"] = recognized_df["page"].astype(int)
        join_columns.insert(1, "page")

    merged = answer_key.merge(
        recognized_df,
        how="left",
        on=join_columns,
        suffixes=("_expected", "_recognized"),
    )
    merged["recognized_value"] = merged["recognized_value"].fillna("")
    merged["is_match"] = merged["expected_value"].astype(str) == merged["recognized_value"].astype(str)

    total = int(len(merged))
    correct = int(merged["is_match"].sum())
    accuracy = correct / total if total else 0.0
    summary = {
        "total_questions": total,
        "correct_questions": correct,
        "accuracy": round(accuracy, 4),
        "success_threshold": template.success_threshold,
        "passed": accuracy >= template.success_threshold,
    }

    recognized_df.to_csv(output_dir / "recognized_all.csv", index=False, encoding="utf-8-sig")
    merged.to_csv(output_dir / "accuracy_by_question.csv", index=False, encoding="utf-8-sig")
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    write_summary_md(output_dir / "summary.md", template.name, summary)
    print(f"[완료] accuracy {summary['accuracy']:.2%}: {output_dir / 'summary.md'}")


def iter_input_files(input_dir: Path) -> Iterable[Path]:
    for path in sorted(input_dir.rglob("*")):
        if path.is_file() and (path.suffix.lower() == ".pdf" or path.suffix.lower() in IMAGE_EXTENSIONS):
            yield path


def draw_debug(image: Image.Image, page_template, results: list[RecognitionResult]) -> Image.Image:
    annotated = image.convert("RGB").copy()
    draw = ImageDraw.Draw(annotated)
    by_question = {result.question_id: result for result in results}
    for question in page_template.questions:
        result = by_question.get(question.question_id)
        for option in question.options:
            box = question.absolute_box(option.box, annotated.size)
            outline = "green" if result and option.value == result.recognized_value else "red"
            draw.rectangle(box, outline=outline, width=3)
            draw.text((box[0], max(0, box[1] - 18)), f"{question.question_id}:{option.value}", fill=outline)
    return annotated


def write_review_queue(review_dir: Path, source_name: str, pages, template: SurveyTemplate, results: list[RecognitionResult]) -> None:
    ambiguous_results = [result for result in results if result.ambiguous]
    if not ambiguous_results:
        return

    crop_dir = review_dir / "crops"
    crop_dir.mkdir(parents=True, exist_ok=True)
    pages_by_index = {page.index: page.image for page in pages}
    rows: list[dict[str, object]] = []

    for index, result in enumerate(ambiguous_results, start=1):
        page_image = pages_by_index[result.page]
        page_template = template.page(result.page)
        crop_path = crop_dir / f"{index:03d}_p{result.page}_{result.question_id}.png"
        crop_ambiguous_question(page_image, page_template, result).save(crop_path)
        rows.append(
            {
                "review_id": f"{index:03d}",
                "source_file": result.source_file,
                "page": result.page,
                "question_id": result.question_id,
                "recognized_value": result.recognized_value,
                "confidence": result.confidence,
                "notes": result.notes,
                "image_path": str(crop_path),
                "final_value": default_review_value(result),
            }
        )

    queue_csv = review_dir / "review_queue.csv"
    _write_review_csv(queue_csv, rows)
    write_review_markdown(review_dir / "review_queue.md", source_name, rows)


def crop_ambiguous_question(image: Image.Image, page_template: PageTemplate, result: RecognitionResult) -> Image.Image:
    question = next((item for item in page_template.questions if item.question_id == result.question_id), None)
    if question is None:
        return image.copy()

    annotated = image.convert("RGB").copy()
    draw = ImageDraw.Draw(annotated)
    boxes = [question.absolute_box(option.box, annotated.size) for option in question.options]
    min_x = min(box[0] for box in boxes)
    min_y = min(box[1] for box in boxes)
    max_x = max(box[2] for box in boxes)
    max_y = max(box[3] for box in boxes)
    width, height = annotated.size

    for option, box in zip(question.options, boxes):
        outline = "green" if option.value == result.recognized_value else "red"
        draw.rectangle(box, outline=outline, width=4)
        draw.text((box[0], max(0, box[1] - 20)), option.value, fill=outline)

    crop_box = (
        max(0, min_x - round(width * 0.48)),
        max(0, min_y - 30),
        min(width, max_x + round(width * 0.03)),
        min(height, max_y + 30),
    )
    return annotated.crop(crop_box)


def write_review_markdown(path: Path, source_name: str, rows: list[dict[str, object]]) -> None:
    lines = [
        f"# {source_name} 채팅 검수 큐",
        "",
        "아래 이미지를 5개씩 보고 `final_value`를 확정합니다.",
        "`selected mark is too light`는 자동 인식값을 기본 확정값으로 채우고, `top two options are too close`처럼 실제 선택이 갈리는 항목만 사람이 다시 봅니다.",
        "",
    ]
    for row in rows:
        row_number = int(str(row["review_id"]))
        if (row_number - 1) % 5 == 0:
            batch_number = ((row_number - 1) // 5) + 1
            lines.extend([f"## Batch {batch_number}", ""])
        image_path = Path(str(row["image_path"])).resolve()
        lines.extend(
            [
                f"### {row['review_id']} - page {row['page']} / {row['question_id']}",
                "",
                f"- 자동 인식값: {row['recognized_value']}",
                f"- 메모: {row['notes']}",
                f"- 확정값: {row['final_value']}",
                "",
                f"![{row['review_id']} {row['question_id']}]({image_path})",
                "",
            ]
        )
    path.write_text("\n".join(lines), encoding="utf-8")


def default_review_value(result: RecognitionResult) -> str:
    if result.notes == "selected mark is too light":
        return result.recognized_value
    return ""


def finalize_review(recognized_path: Path, review_decisions_path: Path, output_path: Path) -> None:
    recognized = pd.read_csv(recognized_path, dtype=str).fillna("")
    decisions = pd.read_csv(review_decisions_path, dtype=str).fillna("")
    required = {"source_file", "page", "question_id", "final_value"}
    missing = required.difference(decisions.columns)
    if missing:
        raise ValueError(f"review decisions are missing columns: {', '.join(sorted(missing))}")

    recognized["page"] = recognized["page"].astype(str)
    decisions["page"] = decisions["page"].astype(str)
    decisions["final_value"] = decisions["final_value"].astype(str).str.strip()
    decisions = decisions[decisions["final_value"] != ""]
    final = recognized.merge(
        decisions[["source_file", "page", "question_id", "final_value"]],
        how="left",
        on=["source_file", "page", "question_id"],
    )
    final["final_value"] = final["final_value"].fillna(final["recognized_value"])
    final["final_value"] = final["final_value"].replace({"?": INVALID_VALUE})
    final["review_status"] = final.apply(
        lambda row: "human_confirmed" if row["final_value"] != row["recognized_value"] or str(row["ambiguous"]) == "True" else "auto",
        axis=1,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    final.to_csv(output_path, index=False, encoding="utf-8-sig")
    print(f"[완료] final results written: {output_path}")


def write_fallback_package_if_needed(
    output_dir: Path,
    source_name: str,
    pages,
    template: SurveyTemplate,
    results: list[RecognitionResult],
    fallback_threshold: float,
) -> None:
    if not results:
        return
    ambiguous_count = sum(1 for result in results if result.ambiguous)
    ambiguous_ratio = ambiguous_count / len(results)
    if ambiguous_ratio < fallback_threshold:
        return

    fallback_dir = output_dir / "fallback_eye_review"
    page_dir = fallback_dir / "pages"
    page_dir.mkdir(parents=True, exist_ok=True)

    page_rows: list[dict[str, object]] = []
    for page in pages:
        page_path = page_dir / f"{Path(source_name).stem}_page_{page.index}.png"
        page.image.save(page_path)
        page_template = template.page(page.index)
        page_rows.append(
            {
                "source_file": source_name,
                "page": page.index,
                "image_path": str(page_path),
                "questions": [question.question_id for question in page_template.questions],
            }
        )

    manifest = {
        "source_file": source_name,
        "reason": "coordinate recognition ambiguous ratio reached fallback threshold",
        "fallback_mode": "codex_eye_review",
        "fallback_threshold": fallback_threshold,
        "ambiguous_count": ambiguous_count,
        "total_questions": len(results),
        "ambiguous_ratio": round(ambiguous_ratio, 4),
        "invalid_value": INVALID_VALUE,
        "rules": [
            "Use coordinate recognition as the default first pass.",
            "If at least half of recognized questions are ambiguous, do not trust the coordinate pass as final.",
            "Use Codex visual review on rendered page images as fallback.",
            f"Mark invalid single-response answers as {INVALID_VALUE}, not ? or blank.",
            "For multi-response questions, use semicolon-separated values such as 1;3;5.",
        ],
        "pages": page_rows,
    }
    (fallback_dir / "fallback_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    write_fallback_manual_entry_csv(fallback_dir / "manual_entry.csv", page_rows)
    write_fallback_readme(fallback_dir / "README.md", manifest)


def write_fallback_manual_entry_csv(path: Path, page_rows: list[dict[str, object]]) -> None:
    question_ids = sorted({question for row in page_rows for question in row["questions"]})
    fieldnames = ["source_file", "page", "image_path", *question_ids, "notes"]
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in page_rows:
            output_row = {
                "source_file": row["source_file"],
                "page": row["page"],
                "image_path": row["image_path"],
                "notes": "",
            }
            for question_id in question_ids:
                output_row[question_id] = ""
            writer.writerow(output_row)


def write_fallback_readme(path: Path, manifest: dict[str, object]) -> None:
    lines = [
        "# Codex Eye Review Fallback",
        "",
        "좌표 기반 인식 결과의 애매 비율이 기준 이상이라 Codex 눈검수 fallback이 필요합니다.",
        "",
        f"- 전체 문항: {manifest['total_questions']}",
        f"- 애매 문항: {manifest['ambiguous_count']}",
        f"- 애매 비율: {manifest['ambiguous_ratio']:.2%}",
        f"- fallback 기준: {manifest['fallback_threshold']:.2%}",
        f"- 무효 표기: `{INVALID_VALUE}`",
        "",
        "## 원칙",
        "",
        "1. 기본값은 좌표 기반 인식 결과입니다.",
        "2. 오류/애매 비율이 50% 이상이면 자동 결과를 최종으로 쓰지 않습니다.",
        "3. `pages/*.png`를 Codex 눈검수로 읽고 `manual_entry.csv`에 값을 입력합니다.",
        f"4. 단일응답 문항의 복수 체크, 판독 불가, 취소 흔적 미해결은 `{INVALID_VALUE}`로 적습니다.",
        "5. 복수응답 허용 문항은 `1;3;5`처럼 세미콜론으로 적습니다.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_summary_md(path: Path, template_name: str, summary: dict[str, object]) -> None:
    status = "PASS" if summary["passed"] else "FAIL"
    path.write_text(
        "\n".join(
            [
                f"# {template_name} 정확도 리포트",
                "",
                f"- 상태: {status}",
                f"- 전체 문항: {summary['total_questions']}",
                f"- 정답 문항: {summary['correct_questions']}",
                f"- 정확도: {summary['accuracy']:.2%}",
                f"- 성공 기준: {summary['success_threshold']:.2%}",
                "",
            ]
        ),
        encoding="utf-8",
    )


def write_recognition_summary(path: Path, source_name: str, results: list[RecognitionResult]) -> None:
    total = len(results)
    ambiguous = sum(1 for result in results if result.ambiguous)
    by_page: dict[int, list[RecognitionResult]] = {}
    for result in results:
        by_page.setdefault(result.page, []).append(result)
    lines = [
        f"# {source_name} 인식 요약",
        "",
        f"- 전체 문항: {total}",
        f"- 애매한 문항: {ambiguous}",
        f"- 바로 검토 가능한 문항: {total - ambiguous}",
        "",
        "## 페이지별 요약",
        "",
        "| page | total | ambiguous |",
        "|---:|---:|---:|",
    ]
    for page, page_results in sorted(by_page.items()):
        page_ambiguous = sum(1 for result in page_results if result.ambiguous)
        lines.append(f"| {page} | {len(page_results)} | {page_ambiguous} |")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    fieldnames = [
        "source_file",
        "page",
        "question_id",
        "recognized_value",
        "confidence",
        "selected_darkness",
        "second_darkness",
        "ambiguous",
        "notes",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def _write_review_csv(path: Path, rows: list[dict[str, object]]) -> None:
    fieldnames = [
        "review_id",
        "source_file",
        "page",
        "question_id",
        "recognized_value",
        "confidence",
        "notes",
        "image_path",
        "final_value",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})
