import re
from dataclasses import dataclass

LABEL = r"(?:addendum|addenda|amendment|corrigendum)"
NUMBER = re.compile(
    rf"\b{LABEL}[\s_-]*(?:(?:no\.?|number|#)[\s_-]*)?"
    r"([0-9]{1,4})(?![0-9])\b",
    re.IGNORECASE,
)
MULTIPLE = re.compile(
    r"^\s*(?:[-–—,./&]|and\b|to\b)\s*[0-9]",
    re.IGNORECASE,
)
SUPPORT = re.compile(
    rf"\b(?:per|to|for|under|of)\s+{LABEL}\b"
    r"|\b(?:attachment|exhibit|appendix|pricing sheet)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AddendumMatch:
    number: str
    primary: bool


def _numbers(value: str) -> set[str] | None:
    # ESBD filenames commonly separate words using underscores.
    value = value.replace("_", " ")
    matches = list(NUMBER.finditer(value))
    if any(MULTIPLE.match(value[m.end():]) for m in matches):
        return None
    return {str(int(m.group(1))) for m in matches}


def classify_addendum(title: str, filename: str) -> AddendumMatch | None:
    title = (title or "").strip()
    filename = (filename or "").strip()
    # Acknowledgment forms are not evidence of an issued addendum.
    if "acknowledg" in f"{title} {filename}".lower():
        return None

    title_numbers = _numbers(title)
    file_numbers = _numbers(filename)
    if title_numbers is None or file_numbers is None:
        return None
    numbers = title_numbers | file_numbers
    if len(numbers) != 1 or "0" in numbers:
        return None

    return AddendumMatch(
        number=next(iter(numbers)),
        primary=bool(title_numbers) and not SUPPORT.search(title),
    )
