"""Transport contracts shared by offline and future application entry points."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


class CaseError(ValueError):
    """A case cannot enter the workflow because its envelope is invalid."""


@dataclass(frozen=True, slots=True)
class ResearchCase:
    case_id: str
    title: str
    requirements: tuple[str, ...]
    payload: dict[str, Any]

    @classmethod
    def from_dict(cls, value: Any) -> "ResearchCase":
        if not isinstance(value, dict):
            raise CaseError("A case must be a JSON object.")
        case_id = value.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip():
            raise CaseError("case_id must be a nonempty string.")
        title = value.get("title", "")
        if not isinstance(title, str):
            raise CaseError("title must be a string.")
        requirements = value.get("requirements", [])
        if not isinstance(requirements, list) or any(
            not isinstance(item, str) or not item.strip() for item in requirements
        ):
            raise CaseError("requirements must be an array of nonempty strings.")
        payload = value.get("input")
        if not isinstance(payload, dict) or not payload:
            raise CaseError("input must be a nonempty JSON object.")
        # Preserve user content exactly. Domain validation belongs to later gates.
        return cls(case_id, title, tuple(requirements), payload)

    @classmethod
    def load(cls, path: Path) -> "ResearchCase":
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise CaseError(f"Cannot read case {path}: {error}") from error

    def inspection(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "title": self.title,
            "requirements": list(self.requirements),
            "input_fields": list(self.payload),
        }
