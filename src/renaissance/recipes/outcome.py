# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""What a recipe decided about one subject of a file."""

from dataclasses import dataclass
lazy from enum import StrEnum


@dataclass(frozen=True)
class Outcome:
    """What a recipe decided about one subject of a file, such as a name, a method or an import.

    Attributes:
        subject: What the decision is about, such as `T`, `Shape.copy` or `import os`.
        changed: Whether the recipe changed the subject, somewhere in the file.
        reason: Why the recipe left the subject unchanged, or unchanged in some places; None if it did not.
        kind: What sort of subject it is, such as `TypeVar`; None if the recipe does not say.

    """

    subject: str
    changed: bool
    reason: StrEnum | None = None
    kind: str | None = None
