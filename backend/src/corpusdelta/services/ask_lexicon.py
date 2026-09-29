"""Shared lexical cues for deterministic Ask planning and validation.

These word sets are deliberately small and explicit. They are lexical signals only;
no ontology or semantic alias generation happens here.
"""

import re

WORD = re.compile(r"[a-z0-9]+", re.IGNORECASE)

STOP = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "to",
    "of",
    "in",
    "is",
    "are",
    "was",
    "were",
    "what",
    "which",
    "who",
    "how",
    "did",
    "do",
    "does",
    "from",
    "for",
    "had",
    "has",
    "have",
    "involve",
    "involves",
    "with",
    "across",
    "available",
    "edition",
    "editions",
    "report",
    "reports",
}
CHANGE = {
    "change",
    "changed",
    "changes",
    "compare",
    "compared",
    "comparing",
    "comparison",
    "differ",
    "difference",
    "modified",
    "added",
    "removed",
}
PAIRWISE_ANALYTICAL = {
    "increase",
    "increased",
    "decrease",
    "decreased",
    "higher",
    "lower",
    "more",
    "fewer",
    "largest",
    "smallest",
    "both",
    "either",
    "while",
    "mixed",
}
EVOLUTION = {"evolve", "evolved", "evolution", "over", "trend", "trajectory", "across"}
TEMPORAL_NUMERIC = EVOLUTION | {
    "consistently",
    "direction",
    "reversal",
    "reversed",
    "increase",
    "increased",
    "decrease",
    "decreased",
}
NUMERIC = {
    "metric",
    "value",
    "values",
    "number",
    "numeric",
    "rate",
    "percentage",
    "percent",
    "score",
    "total",
    "increase",
    "decrease",
    "trend",
}
TABLE_CUES = {
    "who",
    "responsible",
    "responsibility",
    "deadline",
    "deadlines",
    "due",
    "recommendation",
    "recommendations",
    "organization",
    "organisation",
}
# Bare pronouns that require conversational context CorpusDelta does not keep.
UNRESOLVED_REFERENCES = {"them", "those", "these", "it", "that", "this"}


def question_words(question: str) -> set[str]:
    return {word.casefold() for word in WORD.findall(question)}


def question_terms(question: str) -> set[str]:
    return {
        word.casefold()
        for word in WORD.findall(question)
        if len(word) > 2 and word.casefold() not in STOP and not word.isdigit()
    }
