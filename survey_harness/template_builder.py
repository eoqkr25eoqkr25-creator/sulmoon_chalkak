from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .render import load_pages


def build_grid_template(
    form_pdf: Path,
    output_path: Path,
    template_id: str,
    name: str,
    question_count: int,
    option_count: int,
    dpi: int = 200,
    success_threshold: float = 0.95,
    multi_questions: set[str] | None = None,
) -> None:
    multi_questions = multi_questions or set()
    pages = load_pages(form_pdf, dpi=dpi)
    if not pages:
        raise ValueError(f"No pages rendered from {form_pdf}")
    image = pages[0].image.convert("L")
    width, height = image.size
    vertical_lines, horizontal_lines = detect_grid_lines(image)

    if len(vertical_lines) < option_count + 1:
        raise ValueError(
            f"Could not detect enough option columns. Found {len(vertical_lines)}, need {option_count + 1}."
        )
    if len(horizontal_lines) < question_count + 1:
        raise ValueError(
            f"Could not detect enough question rows. Found {len(horizontal_lines)}, need {question_count + 1}."
        )

    option_boundaries = vertical_lines[-(option_count + 1) :]
    row_boundaries = horizontal_lines[-(question_count + 1) :]
    questions = []
    for question_index in range(question_count):
        question_id = f"Q{question_index + 1:02d}"
        y_top = row_boundaries[question_index]
        y_bottom = row_boundaries[question_index + 1]
        options = []
        for option_index in range(option_count):
            x_left = option_boundaries[option_index]
            x_right = option_boundaries[option_index + 1]
            box = inset_box(x_left, y_top, x_right, y_bottom, width, height)
            options.append({"value": str(option_index + 1), "box": box})
        questions.append(
            {
                "id": question_id,
                "response_type": "multi" if question_id in multi_questions else "single",
                "options": options,
                "min_confidence": 0.006,
                "min_darkness": 0.025,
                "multi_mark_darkness": 0.045,
            }
        )

    data = {
        "template_id": template_id,
        "name": name,
        "version": "1",
        "success_threshold": success_threshold,
        "default_min_confidence": 0.006,
        "default_min_darkness": 0.025,
        "default_multi_mark_darkness": 0.045,
        "coordinate_mode": "ratio",
        "source_form_pdf": str(form_pdf),
        "notes": (
            "빈 양식 PDF의 표 그리드에서 자동 생성한 템플릿입니다. "
            "page 0은 모든 응답 PDF 페이지에 반복 적용됩니다."
        ),
        "multi_questions": sorted(multi_questions),
        "detected_grid": {
            "rendered_width": width,
            "rendered_height": height,
            "option_boundaries": option_boundaries,
            "row_boundaries": row_boundaries,
        },
        "pages": [{"page": 0, "questions": questions}],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[완료] template written: {output_path}")


def detect_grid_lines(image) -> tuple[list[int], list[int]]:
    values = np.asarray(image, dtype=np.uint8)
    mask = values < 210
    height, width = mask.shape

    x0, x1 = round(width * 0.05), round(width * 0.96)
    y0, y1 = round(height * 0.12), round(height * 0.86)
    sub = mask[y0:y1, x0:x1]
    vertical_density = sub.mean(axis=0)
    horizontal_density = sub.mean(axis=1)

    vertical = group_centers([x0 + i for i, density in enumerate(vertical_density) if density > 0.45])
    horizontal = group_centers([y0 + i for i, density in enumerate(horizontal_density) if density > 0.45])
    return vertical, horizontal


def group_centers(values: list[int]) -> list[int]:
    groups: list[list[int]] = []
    for value in values:
        if not groups or value - groups[-1][-1] > 3:
            groups.append([])
        groups[-1].append(value)
    return [round(sum(group) / len(group)) for group in groups]


def inset_box(
    x_left: int,
    y_top: int,
    x_right: int,
    y_bottom: int,
    width: int,
    height: int,
) -> list[float]:
    cell_width = x_right - x_left
    cell_height = y_bottom - y_top
    margin_x = cell_width * 0.16
    margin_y = cell_height * 0.13
    return [
        round((x_left + margin_x) / width, 5),
        round((y_top + margin_y) / height, 5),
        round((x_right - margin_x) / width, 5),
        round((y_bottom - margin_y) / height, 5),
    ]
