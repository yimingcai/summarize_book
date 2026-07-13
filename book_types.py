from dataclasses import dataclass


@dataclass(frozen=True)
class Chapter:
    index: int
    title: str
    text: str


@dataclass(frozen=True)
class Book:
    title: str
    authors: list[str]
    chapters: list[Chapter]
