from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

from .template import PageTemplate


@dataclass
class RecognitionResult:
    source_file: str
    page: int
    question_id: str
    recognized_value: str
    confidence: float
    selected_darkness: float
    second_darkness: float
    ambiguous: bool
    notes: str


def recognize_image(image: Image.Image, page_template: PageTemplate) -> list[RecognitionResult]:
    grayscale = ImageOps.grayscale(image)
    results: list[RecognitionResult] = []
    for question in page_template.questions:
        option_scores: list[tuple[str, float]] = []
        for option in question.options:
            box = question.absolute_box(option.box, grayscale.size)
            darkness = measure_darkness(grayscale, box)
            option_scores.append((option.value, darkness))

        option_scores.sort(key=lambda item: item[1], reverse=True)
        if question.response_type == "multi":
            results.append(recognize_multi_question(question.question_id, option_scores, question.min_darkness))
            continue

        selected_value, selected_darkness = option_scores[0]
        second_darkness = option_scores[1][1] if len(option_scores) > 1 else 0.0
        confidence = selected_darkness - second_darkness
        ambiguous = confidence < question.min_confidence
        notes = ""
        if selected_darkness < question.min_darkness:
            ambiguous = True
            notes = "selected mark is too light"
        elif second_darkness >= question.multi_mark_darkness:
            ambiguous = True
            notes = "possible correction/cross-out"
        elif ambiguous:
            notes = "top two options are too close"

        results.append(
            RecognitionResult(
                source_file="",
                page=0,
                question_id=question.question_id,
                recognized_value=selected_value,
                confidence=round(float(confidence), 4),
                selected_darkness=round(float(selected_darkness), 4),
                second_darkness=round(float(second_darkness), 4),
                ambiguous=ambiguous,
                notes=notes,
            )
        )
    return results


def recognize_multi_question(
    question_id: str,
    option_scores: list[tuple[str, float]],
    min_darkness: float,
) -> RecognitionResult:
    selected = [(value, score) for value, score in option_scores if score >= min_darkness]
    selected.sort(key=lambda item: int(item[0]) if item[0].isdigit() else item[0])
    recognized_value = ";".join(value for value, _ in selected) if selected else "무응답"
    selected_darkness = max((score for _, score in selected), default=0.0)
    second_darkness = sorted((score for _, score in selected), reverse=True)[1] if len(selected) > 1 else 0.0
    notes = "multi response"
    if not selected:
        notes = "multi response blank"
    return RecognitionResult(
        source_file="",
        page=0,
        question_id=question_id,
        recognized_value=recognized_value,
        confidence=round(float(selected_darkness), 4),
        selected_darkness=round(float(selected_darkness), 4),
        second_darkness=round(float(second_darkness), 4),
        ambiguous=False,
        notes=notes,
    )


def measure_darkness(image: Image.Image, box: tuple[int, int, int, int]) -> float:
    crop = image.crop(box)
    values = np.asarray(crop, dtype=np.float32)
    if values.size == 0:
        return 0.0
    darkness = 1.0 - (values / 255.0)
    return float(darkness.mean())
