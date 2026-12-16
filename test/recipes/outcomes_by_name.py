# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Read the outcomes of a type parameter recipe by name."""

lazy from collections.abc import Sequence

lazy from renaissance.recipes.outcome import Outcome


def statuses(outcomes: Sequence[Outcome]) -> dict[str, str]:
    """Return each name an outcome changed as "fixed", and each name an outcome left with a reason as "unsafe"."""
    return {outcome.subject: "fixed" if outcome.changed else "unsafe" for outcome in outcomes if outcome.changed or outcome.reason}


def reasons(outcomes: Sequence[Outcome]) -> dict[str, object]:
    """Return the reason of each outcome that has one, by name."""
    return {outcome.subject: outcome.reason for outcome in outcomes if outcome.reason is not None}
