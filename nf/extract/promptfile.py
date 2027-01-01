"""What part of a prompt file the model is given, and how a run's analysis scope joins it.

A prompt file opens with an HTML comment that records its lineage: what changed since
the last version and why, often citing the runs that motivated the change. That record
is for us, not for the model. It used to be sent anyway, because the whole file was read
as the system message, so the v6 header's notes about how earlier runs drew particular
drawings reached the model in a test that calls itself blind. v6 itself says that only
what lies below its first `---` line is handed to the model; body() returns exactly that.

compose() is the single place where an engineer's analysis scope is added to a prompt.
The canvas launcher writes its result into the run folder as prompt_used.md, so what a
run was told stays on record next to what it drew. The same heading and lead sentence
are used for every run and both conditions, so only the engineer's own words differ.
"""
from __future__ import annotations

from pathlib import Path

SCOPE_HEADING = "## Analysis scope (set by the engineer for this drawing)"
SCOPE_LEAD = ("The engineer has limited this extraction to the scope below. Leave out "
              "everything it excludes, even where the instructions above say to place or "
              "include everything you can see.")


def body(text: str) -> str:
    """The prompt as the model reads it.

    A leading HTML comment, and the `---` line that closes it, are dropped. A file that
    does not open with a comment is returned unchanged.
    """
    s = text.lstrip()
    if not s.startswith("<!--"):
        return text
    end = s.find("-->")
    if end < 0:
        return text
    rest = s[end + 3:].lstrip()
    if rest.startswith("---"):
        rest = rest[3:]
    return rest.lstrip("\n")


def compose(prompt_file: Path, scope: str = "") -> str:
    """body() of the file, followed by the scope section when a scope was given."""
    text = body(Path(prompt_file).read_text(encoding="utf-8")).rstrip() + "\n"
    scope = (scope or "").strip()
    if scope:
        text += f"\n{SCOPE_HEADING}\n{SCOPE_LEAD}\n\n{scope}\n"
    return text
