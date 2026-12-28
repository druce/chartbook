"""The words on the summary and the title pages."""
from dataclasses import dataclass


@dataclass
class Commentary:
    headline: str
    bullets: list[tuple[str, str | None]]  # text, and the id of the slide that shows it
    by: str  # claude | computed
    asof: str
