"""定位引文原句并为长材料提取与当前节点相关的片段。"""

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from typing import NamedTuple


SENTENCE_END = re.compile(r'(?:[。！？!?]+|[.](?=\s|$))[”’」』）"\)]*|\r?\n+')
PARAGRAPH_END = re.compile(r"\r?\n(?:[^\S\r\n]*\r?\n)+|\u2029")
WORDS = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")


class QuotePassage(NamedTuple):
    paragraph: list[str]
    surrounding: list[str]
    sentences: list[str]


def text_ends(text: str, boundary: re.Pattern[str]) -> list[int]:
    ends = [match.end() for match in boundary.finditer(text)]
    if not ends or ends[-1] != len(text):
        ends.append(len(text))
    return ends


def sentence_ends(text: str) -> list[int]:
    return text_ends(text, SENTENCE_END)


def merge_spans(text: str, spans: list[tuple[int, int]]) -> list[str]:
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return [text[start:end].strip() for start, end in merged]


def quote_passages(text: str, quote: str) -> Iterator[QuotePassage]:
    pattern = re.compile(r"\s+".join(re.escape(word) for word in quote.split()))
    sentences = [0, *sentence_ends(text)]
    paragraphs = [0, *text_ends(text, PARAGRAPH_END)]
    matches_by_paragraph: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for match in pattern.finditer(text):
        paragraph_start = paragraphs[bisect_right(paragraphs, match.start()) - 1]
        paragraph_end = paragraphs[bisect_left(paragraphs, match.end())]
        first = bisect_right(sentences, match.start()) - 1
        last = bisect_left(sentences, match.end())
        matches_by_paragraph.setdefault((paragraph_start, paragraph_end), []).append((first, last))

    for (start, end), sentence_matches in matches_by_paragraph.items():
        containing = [(max(start, sentences[first]), min(end, sentences[last]))
                      for first, last in sentence_matches]
        surrounding = [(max(start, sentences[max(0, first - 1)]),
                        min(end, sentences[min(len(sentences) - 1, last + 1)]))
                       for first, last in sentence_matches]
        yield QuotePassage(
            [text[start:end].strip()], merge_spans(text, surrounding), merge_spans(text, containing),
        )


def relevance_terms(text: str) -> set[str]:
    terms = set()
    for token in WORDS.findall(text.casefold()):
        if token.isascii() or len(token) == 1:
            terms.add(token)
        else:
            terms.update(token[index:index + 2] for index in range(len(token) - 1))
    return terms
