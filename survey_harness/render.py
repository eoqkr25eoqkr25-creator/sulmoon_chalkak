from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import fitz
from PIL import Image, ImageOps


@dataclass
class RenderedPage:
    index: int
    image: Image.Image


def load_pages(file_path: Path, dpi: int = 200) -> list[RenderedPage]:
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        return render_pdf(file_path, dpi)
    return [RenderedPage(index=1, image=ImageOps.exif_transpose(Image.open(file_path)).convert("RGB"))]


def render_pdf(file_path: Path, dpi: int = 200) -> list[RenderedPage]:
    header = file_path.read_bytes()[:64]
    if not header.startswith(b"%PDF"):
        preview = header.decode("latin1", errors="replace").strip()
        raise ValueError(
            f"{file_path} does not look like a standard PDF. "
            f"Header starts with {preview!r}. "
            "Export or print it to an unprotected PDF/PNG/JPG before using the harness."
        )
    zoom = dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)
    try:
        document = fitz.open(file_path)
    except Exception as error:
        raise ValueError(
            f"Could not render {file_path}. If this is a DRM/encrypted PDF, "
            "export or print it to an unprotected PDF/PNG/JPG first."
        ) from error
    pages: list[RenderedPage] = []
    for page_index in range(document.page_count):
        page = document.load_page(page_index)
        pixmap = page.get_pixmap(matrix=matrix, alpha=False)
        image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        pages.append(RenderedPage(index=page_index + 1, image=image))
    document.close()
    return pages
