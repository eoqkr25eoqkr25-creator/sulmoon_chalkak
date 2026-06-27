from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class OptionTemplate:
    value: str
    box: tuple[float, float, float, float]


@dataclass
class QuestionTemplate:
    question_id: str
    options: list[OptionTemplate]
    response_type: str = "single"
    min_confidence: float = 0.015
    min_darkness: float = 0.08
    multi_mark_darkness: float = 0.045

    def absolute_box(self, box: tuple[float, float, float, float], image_size: tuple[int, int]) -> tuple[int, int, int, int]:
        width, height = image_size
        x1, y1, x2, y2 = box
        if max(box) <= 1.0:
            return (
                round(x1 * width),
                round(y1 * height),
                round(x2 * width),
                round(y2 * height),
            )
        return round(x1), round(y1), round(x2), round(y2)


@dataclass
class PageTemplate:
    page: int
    questions: list[QuestionTemplate]


@dataclass
class SurveyTemplate:
    template_id: str
    name: str
    version: str
    success_threshold: float
    pages: list[PageTemplate]

    def page(self, page_number: int) -> PageTemplate:
        for page_template in self.pages:
            if page_template.page == page_number:
                return page_template
        for page_template in self.pages:
            if page_template.page == 0:
                return page_template
        if len(self.pages) == 1:
            return self.pages[0]
        return PageTemplate(page=page_number, questions=[])


def load_template(path: Path) -> SurveyTemplate:
    data = json.loads(path.read_text(encoding="utf-8"))
    return parse_template(data)


def parse_template(data: dict[str, Any]) -> SurveyTemplate:
    default_confidence = float(data.get("default_min_confidence", 0.015))
    default_darkness = float(data.get("default_min_darkness", 0.08))
    default_multi_mark_darkness = float(data.get("default_multi_mark_darkness", 0.045))
    pages: list[PageTemplate] = []
    for page_data in data.get("pages", []):
        questions: list[QuestionTemplate] = []
        for question_data in page_data.get("questions", []):
            options = [
                OptionTemplate(value=str(option["value"]), box=tuple(float(v) for v in option["box"]))
                for option in question_data.get("options", [])
            ]
            questions.append(
                QuestionTemplate(
                    question_id=str(question_data["id"]),
                    options=options,
                    response_type=str(question_data.get("response_type", "single")),
                    min_confidence=float(question_data.get("min_confidence", default_confidence)),
                    min_darkness=float(question_data.get("min_darkness", default_darkness)),
                    multi_mark_darkness=float(question_data.get("multi_mark_darkness", default_multi_mark_darkness)),
                )
            )
        pages.append(PageTemplate(page=int(page_data["page"]), questions=questions))

    return SurveyTemplate(
        template_id=str(data["template_id"]),
        name=str(data["name"]),
        version=str(data.get("version", "1")),
        success_threshold=float(data.get("success_threshold", 0.95)),
        pages=pages,
    )
