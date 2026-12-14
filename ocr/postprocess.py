"""Text clean-up applied after recognition (formatting preferences)."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class OutputOptions:
    join_lines: bool = False
    collapse_blank_lines: bool = False
    strip_trailing_spaces: bool = True


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "")


def _join_paragraph(lines: list[str]) -> str:
    out = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if not out:
            out = line
        elif out.endswith("-") and line[:1].islower() and len(out) > 1 and out[-2].isalpha():
            out = out[:-1] + line            # re-join words hyphenated at a line break
        else:
            out += " " + line
    return out


def format_text(text: str, opts: OutputOptions) -> str:
    text = normalize_newlines(text)
    if opts.strip_trailing_spaces:
        text = "\n".join(line.rstrip() for line in text.split("\n"))
    if opts.join_lines:
        paragraphs = re.split(r"\n\s*\n", text)
        text = "\n\n".join(p for p in (_join_paragraph(par.split("\n")) for par in paragraphs) if p)
    if opts.collapse_blank_lines:
        text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n")
