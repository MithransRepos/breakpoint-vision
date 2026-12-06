"""Deterministic grading. No LLM judge.

A response is graded in two steps:
  1. extract the final answer (the last `ANSWER:` line; otherwise fall back to
     the last non-empty line and mark the response as off-format);
  2. compare by answer type: whole numbers and labels exactly, gauge readings
     within the item's stated tolerance, grid sizes as an ordered pair.

Responses with no usable answer are counted wrong and reported separately as
parse failures, so a formatting problem is never mistaken for a vision failure.
"""
from __future__ import annotations

import re

WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUM = r"-?\d+(?:\.\d+)?"


def extract(text: str):
    """Return (answer_text, followed_format)."""
    text = (text or "").replace("\u2212", "-").replace("\u2013", "-")
    hits = re.findall(r"^\W*ANSWER\s*[:=]\s*(.+)", text, flags=re.I | re.M)   # only at the start of a line
    if hits:
        return hits[-1].strip().strip("*`_ ").rstrip("."), True
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return (lines[-1] if lines else ""), False


def _numbers(s: str):
    s = s.replace(",", "")
    out = [float(x) for x in re.findall(NUM, s)]
    if not out:
        out = [float(WORDS[w]) for w in re.findall(r"[a-z]+", s.lower()) if w in WORDS]
    return out


def parse(answer_type: str, raw: str):
    """Normalise an extracted answer to the canonical form, or None."""
    lead = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*(?:\(.*\))?\s*\.?", raw)   # "7 (3 red + 4 blue)"
    if lead and answer_type in ("int", "number"):
        raw = lead.group(1)
    if answer_type == "int":
        nums = _numbers(raw)
        return str(int(nums[0])) if len(nums) == 1 and nums[0] == int(nums[0]) else None
    if answer_type == "number":
        nums = _numbers(raw)
        return str(nums[0]) if len(nums) == 1 else None
    if answer_type == "label":
        s = raw.strip().strip("\"'()[]*. ")
        m = re.fullmatch(r"(?:(?:bar|letter|option|path)\s+)?([A-Za-z])", s, flags=re.I)
        if m:
            return m.group(1).upper()
        found = re.findall(r"\b([A-Z])\b", raw)
        if len(found) > 1:
            found = [c for c in found if c not in "IA"]      # "I" and "A" are usually words here
        return found[0] if len(found) == 1 else None
    if answer_type == "pair":
        m = re.search(r"(\d+)\s*[x\u00d7*]\s*(\d+)", raw)                 # "4x6 (4 rows, 6 columns)"
        if m:
            return f"{int(m.group(1))}x{int(m.group(2))}"
        nums = [int(n) for n in re.findall(r"\d+", raw)]
        if len(nums) != 2:
            return None
        low = raw.lower()
        if "col" in low and "row" in low and low.index("col") < low.index("row"):
            nums.reverse()                      # "6 columns and 4 rows" -> 4x6
        return f"{nums[0]}x{nums[1]}"
    raise ValueError(answer_type)


def grade(answer_type: str, answer: str, tolerance: float, text: str) -> dict:
    raw, on_format = extract(text)
    parsed = parse(answer_type, raw)
    if parsed is None:
        return dict(correct=False, parsed=None, parse_ok=False, on_format=on_format)
    if answer_type == "number":
        ok = abs(float(parsed) - float(answer)) <= tolerance + 1e-9
    else:
        ok = parsed == answer
    return dict(correct=bool(ok), parsed=parsed, parse_ok=True, on_format=on_format)
