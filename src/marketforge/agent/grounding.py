"""Deterministic check that numbers and names in the agent's facts came from tools, not from the LLM."""

from __future__ import annotations

import re
from typing import Any, Iterable

_REFS = re.compile(r"\b(?:ev|candidate|analysis|snapshot|run|proposal):[\w:.\-]+")
_DATES = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?|\b\d{1,2}\.\d{1,2}\.\d{2,4}\b|\b\d{1,2}:\d{2}\b")
_THOUSANDS = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")  # English style: 6,990 or 1,234.5
_NUMBER = re.compile(r"(?<![\w.,])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])|(?<![\w.,])\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?|(?<![\w.,])\d+(?:[.,]\d+)?")


def _parse(token: str) -> tuple[float, int]:
    if _THOUSANDS.fullmatch(token):
        token = token.replace(",", "")
    token = re.sub(r"[   ]", "", token).replace(",", ".")
    return float(token), len(token.split(".")[1]) if "." in token else 0


def numbers_in_text(text: str) -> list[tuple[float, int, str]]:
    clean = _DATES.sub(" ", _REFS.sub(" ", text))
    return [(*_parse(match.group()), match.group()) for match in _NUMBER.finditer(clean)]


def numbers_in_data(data: Any) -> set[float]:
    """Every number a tool returned, including numbers inside page text."""
    if isinstance(data, bool) or data is None:
        return set()
    if isinstance(data, (int, float)):
        return {abs(float(data))}
    if isinstance(data, str):
        return {value for value, _, _ in numbers_in_text(data)}
    if isinstance(data, dict):
        return set().union(*(numbers_in_data(value) for value in data.values())) if data else set()
    if isinstance(data, (list, tuple, set)):
        return set().union(*(numbers_in_data(value) for value in data)) if data else set()
    return set()


def ungrounded_numbers(texts: Iterable[str], known: set[float]) -> list[str]:
    """Numbers that no tool returned. A rounded form of a known number is accepted.

    Small bare counts ("3 competitors") are ignored: the agent may count items itself.
    """
    bad: list[str] = []
    for text in texts:
        for value, decimals, token in numbers_in_text(text):
            if value <= 12 and decimals == 0 and not re.search(rf"{re.escape(token)}\s*(?:%|₽|руб|RUB)", text):
                continue
            if any(abs(round(item, decimals) - value) < 1e-9 for item in known):
                continue
            bad.append(token)
    return list(dict.fromkeys(bad))


_WRITTEN_BY_AGENT = {"label", "reason", "query"}  # a tool only repeats these, so they prove nothing


def words_in_data(data: Any) -> set[str]:
    """Every Latin word a tool returned, in lower case."""
    if isinstance(data, str):
        return {word.lower() for word in re.findall(r"[A-Za-z]{3,}", data)}
    if isinstance(data, dict):
        return set().union(*(words_in_data(value) for key, value in data.items() if key not in _WRITTEN_BY_AGENT))
    if isinstance(data, (list, tuple, set)):
        return set().union(*(words_in_data(value) for value in data))
    return set()


def unknown_names(texts: Iterable[str], known: set[str]) -> list[str]:
    """Latin names inside Russian text that no tool returned, for example an invented competitor.

    English text and names in Cyrillic are not checked: there a capital letter does not single out a name.
    """
    names = [name for text in texts if re.search("[а-яё]", text, re.I) for name in re.findall(r"\b[A-Z][a-z]{2,}\b", _REFS.sub(" ", text))]
    return [name for name in dict.fromkeys(names) if name.lower() not in known]
