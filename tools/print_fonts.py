"""Register a regular/bold pair with Cyrillic glyphs for the analog sheets."""

import os
import sys
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


def register_print_fonts() -> None:
    candidates = [
        (Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", "segoeui.ttf", "segoeuib.ttf"),
        (Path("/System/Library/Fonts/Supplemental"), "Arial.ttf", "Arial Bold.ttf"),
        (Path("/usr/share/fonts/truetype/dejavu"), "DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
    ]
    for directory, regular, bold in candidates:
        if (directory / regular).is_file() and (directory / bold).is_file():
            pdfmetrics.registerFont(TTFont("R", str(directory / regular)))
            pdfmetrics.registerFont(TTFont("B", str(directory / bold)))
            print(f"PDF fonts: {regular}, {bold}", file=sys.stderr)
            return
    searched = ", ".join(str(directory) for directory, _, _ in candidates)
    raise FileNotFoundError(f"Для PDF нужна пара шрифтов Segoe UI, Arial или DejaVu Sans. Проверены {searched}.")
