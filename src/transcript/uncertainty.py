"""Rating passages as confident, needs_review or uncertain (TOOL-35).

Each passage of a reference transcript gets a level and the reasons behind it.
The rules are small and fixed; their thresholds come from `review.uncertainty`
in the configuration. A rule whose data is missing does not fire: the missing
signal family is listed instead, and no value is guessed. A passage without any
signal on the quality of the recognition is `needs_review`, never `confident`.

The rating reads the transcript and its hints and changes neither. It holds no
text, so this module has nothing to hide from a log. `write_assessment` stores
the ratings of one segment as `review/segment-NN.uncertainty.json`, together with
the thresholds and the transcript they came from.
"""

import bisect
import dataclasses
import datetime
import functools
import itertools
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_args

from transcript import jsonfile
from transcript.config import LEVELS, Level, UncertaintyThresholds
from transcript.hints import Hint, SegmentHints, stored_hints
from transcript.jsonfile import DataFileError, write_atomic
from transcript.reference import (
    Overlap,
    Passage,
    ReferenceTranscript,
    Speech,
    load_reference,
)
from transcript.session import SessionPaths

# 3: the rule `wordless_speech`, its family `speech` and its threshold (TOOL-116)
UNCERTAINTY_FORMAT_VERSION = 3


class UncertaintyError(DataFileError):
    """A rating file is missing, invalid or belongs to another segment."""


Rule = Literal[
    "no_signals",
    "low_confidence",
    "very_low_confidence",
    "no_speech",
    "low_logprob",
    "repetition",
    "gap",
    "sparse",
    "missing_times",
    "speaker_unclear",
    "crosstalk",
    "wordless_speech",
    "known_variant",
    "ambiguous",
    "similar",
]
# Signal families a rule needs; a passage lists those it lacks. `speech` is the
# diarization's record of where anyone speaks.
Family = Literal[
    "word_confidence", "segment_signals", "word_times", "speaker", "speech", "hints"
]
# Families that say how sure the recognition itself was. Times, speakers and
# hints can raise a level but never make a passage confident on their own.
_QUALITY: tuple[Family, ...] = ("word_confidence", "segment_signals")
_SEGMENT_SIGNALS = ("no_speech_prob", "avg_logprob", "compression_ratio")
_MIN_SPARSE_SPAN_MS = 1000  # shorter passages are too short to judge density

Span = tuple[int | None, int | None]


@dataclass(frozen=True)
class Reason:
    """A rule that fired, with the value it saw and the threshold it used."""

    rule: Rule
    level: Level
    value: float | None = None
    threshold: float | None = None
    words: tuple[int, ...] = ()  # positions in `Passage.words`


@dataclass(frozen=True)
class PassageRating:
    passage: int
    level: Level
    reasons: tuple[Reason, ...]
    missing: tuple[Family, ...]  # in the order of `Family`


def assess(
    reference: ReferenceTranscript,
    hints: SegmentHints | None,
    thresholds: UncertaintyThresholds,
) -> tuple[PassageRating, ...]:
    """One rating per passage, in order; equal input gives equal output.

    Hints made from another version of the transcript are not used.
    """
    used = usable_hints(hints, reference)
    diarization = reference.diarization
    rater = _Rater(
        thresholds,
        timed=reference.asr.delivers_times,
        overlaps=None if diarization is None else _Overlaps(diarization.overlaps),
        wordless=None
        if diarization is None or diarization.speech is None
        else _by_passage(
            reference.passages,
            wordless_speech(
                reference,
                diarization.speech,
                thresholds.wordless_speech_ms,
                thresholds.wordless_word_cap_ms,
            ),
        ),
        hints=None if used is None else used.by_passage(),
    )
    return tuple(rater.rate(passage) for passage in reference.passages)


def _merged(spans: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """`spans` sorted, with overlapping and touching ones joined."""
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


class _Overlaps:
    """Crosstalk ranges, merged and sorted, for a lookup per passage."""

    def __init__(self, overlaps: Sequence[Overlap]) -> None:
        merged = _merged((o.start_ms, o.end_ms) for o in overlaps)
        self._starts = [start for start, _ in merged]
        self._ends = [end for _, end in merged]

    def shared_ms(self, start: int, end: int) -> int:
        """Milliseconds of `start`..`end` that lie in a crosstalk range."""
        first = bisect.bisect_right(self._ends, start)  # ends grow with starts
        last = bisect.bisect_left(self._starts, end)
        return sum(
            min(end, self._ends[n]) - max(start, self._starts[n])
            for n in range(first, last)
        )


def wordless_speech(
    reference: ReferenceTranscript,
    speech: Sequence[Speech],
    least_ms: int,
    word_cap_ms: int,
) -> list[tuple[int, int]]:
    """Where the diarization hears speech and the transcript has no word.

    The ranges of `speech` minus the times of all words of the segment, each
    stretch from `least_ms` on, in order. A word counts as at most
    `word_cap_ms` long: Whisper stretches the word before skipped speech over
    the gap. A stretch always lies in one pause between two words so counted,
    also where that pause separates two passages.
    """
    words = _merged(
        (word.start_ms, min(word.end_ms, word.start_ms + word_cap_ms))
        for word in reference.words
        if word.start_ms is not None
        and word.end_ms is not None
        and word.end_ms > word.start_ms
    )
    ends = [end for _, end in words]
    spots = []
    for heard in speech:
        cursor = heard.start_ms
        position = bisect.bisect_right(ends, cursor)  # the first word ending later
        while position < len(words) and words[position][0] < heard.end_ms:
            start, end = words[position]
            if start - cursor >= least_ms:
                spots.append((cursor, start))
            cursor = max(cursor, end)
            position += 1
        if heard.end_ms - cursor >= least_ms:
            spots.append((cursor, heard.end_ms))
    return spots


def _by_passage(
    passages: Sequence[Passage], spots: Iterable[tuple[int, int]]
) -> dict[int, list[tuple[int, int]]]:
    """Per passage index the spots it stands for.

    A spot belongs to every passage whose span it touches. A spot between two
    passages belongs to both, the one before and the one after: the speech
    missing there may be the end of the one or the start of the other.
    Passages without times take none.
    """
    spans = sorted(
        (start, max(start, end), passage.index)
        for passage in passages
        for start, end in (_span(passage),)
        if start is not None and end is not None
    )
    starts = [start for start, _, _ in spans]
    # the latest end up to each passage: spans may reach past the next start
    reach = list(itertools.accumulate((end for _, end, _ in spans), max))
    found: dict[int, list[tuple[int, int]]] = {}
    for spot in spots:
        last = bisect.bisect_left(starts, spot[1])  # passages starting before its end
        first = bisect.bisect_right(reach, spot[0])
        touched = [n for n in range(first, last) if spans[n][1] > spot[0]]
        around = [n for n in (last - 1, last) if 0 <= n < len(spans)]
        for n in touched or around:
            found.setdefault(spans[n][2], []).append(spot)
    return found


@dataclass(frozen=True)
class _Rater:
    limits: UncertaintyThresholds
    timed: bool  # the backend can deliver times
    overlaps: _Overlaps | None  # None: no diarization
    # spots of speech without words by passage; None: no speech ranges
    wordless: dict[int, list[tuple[int, int]]] | None
    hints: dict[int, tuple[Hint, ...]] | None  # by passage; None: no usable hints

    def rate(self, passage: Passage) -> PassageRating:
        span = _span(passage)
        missing: list[Family] = []
        reasons: list[Reason] = []
        checks: tuple[tuple[Family, Callable[[], list[Reason] | None]], ...] = (
            ("word_confidence", lambda: self._confidence(passage)),
            ("segment_signals", lambda: self._signals(passage)),
            ("word_times", lambda: self._timing(passage, span)),
            ("speaker", lambda: self._speaker(passage, span)),
            ("speech", lambda: self._speech(passage)),
            ("hints", lambda: self._hints(passage)),
        )
        for family, check in checks:
            found = check()
            if found is None:
                missing.append(family)
            else:
                reasons += found
        reasons += self._missing_times(passage)
        if all(family in missing for family in _QUALITY):
            reasons.insert(0, Reason("no_signals", "needs_review"))
        level = max((r.level for r in reasons), key=LEVELS.index, default="confident")
        return PassageRating(passage.index, level, tuple(reasons), tuple(missing))

    def _confidence(self, passage: Passage) -> list[Reason] | None:
        rated = [
            (n, w.confidence)
            for n, w in enumerate(passage.words)
            if w.confidence is not None
        ]
        if not rated:
            return None
        limits = self.limits
        reasons = []
        low = tuple(n for n, value in rated if value < limits.word_low)
        share = len(low) / len(rated)
        if share >= limits.low_share_uncertain:
            level: Level | None = "uncertain"
            threshold = limits.low_share_uncertain
        elif share >= limits.low_share_review:
            level, threshold = "needs_review", limits.low_share_review
        else:
            level = None
        if low and level is not None:
            reasons.append(Reason("low_confidence", level, share, threshold, low))
        very_low = tuple(n for n, value in rated if value < limits.word_very_low)
        if very_low:
            lowest = min(value for _, value in rated)
            reasons.append(
                Reason(
                    "very_low_confidence",
                    "needs_review",
                    lowest,
                    limits.word_very_low,
                    very_low,
                )
            )
        return reasons

    def _signals(self, passage: Passage) -> list[Reason] | None:
        signals = passage.signals
        if not any(name in signals for name in _SEGMENT_SIGNALS):
            return None
        limits = self.limits
        reasons = []
        no_speech = signals.get("no_speech_prob")
        if no_speech is not None and no_speech >= limits.no_speech_prob:
            reasons.append(
                Reason("no_speech", "needs_review", no_speech, limits.no_speech_prob)
            )
        logprob = signals.get("avg_logprob")
        if logprob is not None and logprob <= limits.avg_logprob:
            reasons.append(
                Reason("low_logprob", "needs_review", logprob, limits.avg_logprob)
            )
        ratio = signals.get("compression_ratio")
        if ratio is not None and ratio >= limits.compression_ratio:
            # Whisper's sign of a loop: the text may not have been spoken at all.
            reasons.append(
                Reason("repetition", "uncertain", ratio, limits.compression_ratio)
            )
        return reasons

    def _timing(self, passage: Passage, span: Span) -> list[Reason] | None:
        """Pauses and sparse speech, where words may have been left out."""
        timed = [
            (n, w.start_ms, w.end_ms)
            for n, w in enumerate(passage.words)
            if w.start_ms is not None and w.end_ms is not None
        ]
        start, end = span
        if not timed or start is None or end is None:
            return None
        limits = self.limits
        reasons = []
        # (pause, position of the word after it); ties go to the later word
        widest = max(
            (
                (later - earlier, n)
                for (_, _, earlier), (n, later, _) in itertools.pairwise(timed)
            ),
            default=None,
        )
        if widest is not None and widest[0] >= limits.gap_ms:
            reasons.append(
                Reason("gap", "needs_review", widest[0], limits.gap_ms, (widest[1],))
            )
        if end - start >= _MIN_SPARSE_SPAN_MS:
            rate = len(passage.words) / ((end - start) / 1000)
            if rate < limits.min_words_per_second:
                reasons.append(
                    Reason("sparse", "needs_review", rate, limits.min_words_per_second)
                )
        return reasons

    def _speaker(self, passage: Passage, span: Span) -> list[Reason] | None:
        if self.overlaps is None:
            return None
        reasons = []
        if passage.speaker is None and passage.words:
            unlabelled = tuple(
                n for n, w in enumerate(passage.words) if w.speaker is None
            )
            reasons.append(
                Reason(
                    "speaker_unclear", "needs_review", len(unlabelled), None, unlabelled
                )
            )
        start, end = span
        if start is not None and end is not None:
            shared = self.overlaps.shared_ms(start, end)
            limit = self.limits.crosstalk_ms
            if shared >= limit:
                reasons.append(Reason("crosstalk", "needs_review", shared, limit))
        return reasons

    def _speech(self, passage: Passage) -> list[Reason] | None:
        """Speech the diarization hears in or next to the passage, without a word.

        The value is the longest such spot. Per spot the reason names the word
        right after it, or the passage's last word for a spot behind it. A spot
        may start inside a long word, past the length the word counts with.
        """
        if self.wordless is None:
            return None
        spots = self.wordless.get(passage.index)
        if not spots:
            return []
        timed = [
            (word.start_ms, n)
            for n, word in enumerate(passage.words)
            if word.start_ms is not None
        ]
        words = set()
        for _, end in spots:
            after = [n for start, n in timed if start >= end]
            if after or timed:
                words.add(after[0] if after else timed[-1][1])
        return [
            Reason(
                "wordless_speech",
                "needs_review",
                max(end - start for start, end in spots),
                self.limits.wordless_speech_ms,
                tuple(sorted(words)),
            )
        ]

    def _hints(self, passage: Passage) -> list[Reason] | None:
        if self.hints is None:
            return None
        reasons = []
        for hint in self.hints.get(passage.index, ()):
            words = _hint_words(hint)
            if hint.ambiguous:
                reasons.append(
                    Reason("ambiguous", "uncertain", hint.score, None, words)
                )
            elif hint.signal == "known_variant":
                reasons.append(
                    Reason("known_variant", "needs_review", None, None, words)
                )
            else:
                level = self._similar_level(hint)
                if level != "confident":
                    reasons.append(Reason("similar", level, hint.score, None, words))
        return reasons

    def _similar_level(self, hint: Hint) -> Level:
        """Sound first, then the archive tier, then every other spelling hit."""
        if hint.method == "sound":
            return self.limits.similar_sound_level
        if hint.nearest_relevance == "archive":
            return self.limits.similar_archive_level
        return self.limits.similar_level

    def _missing_times(self, passage: Passage) -> list[Reason]:
        """Times the backend can deliver but did not, for the passage or its words."""
        if not self.timed:
            return []
        untimed = tuple(
            n
            for n, w in enumerate(passage.words)
            if w.start_ms is None or w.end_ms is None
        )
        if passage.start_ms is None or passage.end_ms is None or untimed:
            return [
                Reason("missing_times", "needs_review", len(untimed), None, untimed)
            ]
        return []


def _span(passage: Passage) -> Span:
    """The passage's times, else those of its first and last timed word."""
    start, end = passage.start_ms, passage.end_ms
    if start is None:
        start = min(
            (w.start_ms for w in passage.words if w.start_ms is not None), default=None
        )
    if end is None:
        end = max(
            (w.end_ms for w in passage.words if w.end_ms is not None), default=None
        )
    return start, end


def _hint_words(hint: Hint) -> tuple[int, ...]:
    if hint.first_word is None or hint.last_word is None:
        return ()
    return tuple(range(hint.first_word, hint.last_word + 1))


def level_counts() -> Counter[Level]:
    """A counter of passages per level with every level present, also at 0."""
    return Counter(dict.fromkeys(LEVELS, 0))


@dataclass(frozen=True)
class SegmentAssessment:
    """The ratings of one segment and what they were made from."""

    segment: int
    reference_processed_at: str  # of the reference transcript that was rated
    knowledge_snapshot_id: str | None  # of the hints used; None: no hints used
    thresholds: UncertaintyThresholds
    ratings: tuple[PassageRating, ...]

    def counts(self) -> Counter[Level]:
        """Passages per level; every level is present, also with 0."""
        counts = level_counts()
        counts.update(rating.level for rating in self.ratings)
        return counts

    def matches(self, reference: ReferenceTranscript) -> bool:
        """Whether this rating was made from this version of `reference`."""
        return (
            self.segment == reference.segment.index
            and self.reference_processed_at == reference.processing.processed_at
        )

    def used_hints(self, hints: SegmentHints | None) -> SegmentHints | None:
        """`hints` if this rating was made with them, else `None`."""
        if (
            hints is None
            or hints.segment != self.segment
            or hints.reference_processed_at != self.reference_processed_at
            or hints.knowledge_snapshot_id != self.knowledge_snapshot_id
        ):
            return None
        return hints


def usable_hints(
    hints: SegmentHints | None, reference: ReferenceTranscript
) -> SegmentHints | None:
    """`hints` if they were made from this version of `reference`, else `None`."""
    return hints if hints is not None and hints.matches(reference) else None


def segment_assessment(
    reference: ReferenceTranscript,
    hints: SegmentHints | None,
    thresholds: UncertaintyThresholds,
) -> SegmentAssessment:
    used = usable_hints(hints, reference)
    return SegmentAssessment(
        segment=reference.segment.index,
        reference_processed_at=reference.processing.processed_at,
        knowledge_snapshot_id=None if used is None else used.knowledge_snapshot_id,
        thresholds=thresholds,
        ratings=assess(reference, used, thresholds),
    )


def assess_session(
    paths: SessionPaths, indices: Iterable[int], thresholds: UncertaintyThresholds
) -> Counter[Level]:
    """Rate the transcribed segments among `indices`; passages per level.

    A failed segment loses its rating; a segment without a transcript keeps
    whatever it has. Hints are used where a hint file exists.
    """
    total = level_counts()
    for index in indices:
        if not paths.reference(index).is_file():
            continue
        reference = load_reference(paths, index)
        if reference.status != "transcribed":
            paths.review_uncertainty(index).unlink(missing_ok=True)
            continue
        assessment = segment_assessment(
            reference, stored_hints(paths, index), thresholds
        )
        write_assessment(paths, assessment)
        total.update(assessment.counts())
    return total


def write_assessment(
    paths: SessionPaths,
    assessment: SegmentAssessment,
    now: datetime.datetime | None = None,
) -> None:
    """Replace the rating file of `assessment.segment` atomically."""
    moment = now or datetime.datetime.now().astimezone()
    write_atomic(
        paths.review_uncertainty(assessment.segment),
        {
            "format_version": UNCERTAINTY_FORMAT_VERSION,
            "session": str(paths.key),
            "segment": assessment.segment,
            "created_at": moment.isoformat(timespec="seconds"),
            "reference": {
                "file": paths.reference(assessment.segment).name,
                "processed_at": assessment.reference_processed_at,
            },
            "knowledge_snapshot_id": assessment.knowledge_snapshot_id,
            "thresholds": dataclasses.asdict(assessment.thresholds),
            # an overview for people reading the file; `load_assessment` ignores it
            "counts": dict(assessment.counts()),
            "passages": [rating_json(rating) for rating in assessment.ratings],
        },
    )


def load_assessment(paths: SessionPaths, index: int) -> SegmentAssessment:
    """The stored rating of segment `index`; `UncertaintyError` if absent or invalid."""
    path = paths.review_uncertainty(index)
    data = _read_json(path, "uncertainty rating")
    if data.get("format_version") != UNCERTAINTY_FORMAT_VERSION:
        raise UncertaintyError(
            f"{path}: unsupported format_version; run transcript assess again"
        )
    if data.get("session") != str(paths.key) or data.get("segment") != index:
        raise UncertaintyError(f"{path}: belongs to another session or segment")
    reference = _field(data, "reference", dict, path)
    return SegmentAssessment(
        segment=index,
        reference_processed_at=_field(reference, "processed_at", str, path),
        knowledge_snapshot_id=_optional(data, "knowledge_snapshot_id", str, path),
        thresholds=_thresholds_from(_field(data, "thresholds", dict, path), path),
        ratings=tuple(
            rating_from(item, number, path)
            for number, item in enumerate(
                jsonfile.list_of(data, "passages", dict, path, UncertaintyError),
                start=1,
            )
        ),
    )


def _thresholds_from(data: dict[str, Any], path: Path) -> UncertaintyThresholds:
    names = {f.name for f in dataclasses.fields(UncertaintyThresholds)}
    try:
        if set(data) != names:
            raise ValueError("thresholds do not match")
        return UncertaintyThresholds(**data)
    except (TypeError, ValueError):
        raise UncertaintyError(f"{path}: field 'thresholds' invalid") from None


def rating_json(rating: PassageRating) -> dict[str, Any]:
    """The JSON fields of a rating; review candidates store the same ones."""
    return {
        "passage": rating.passage,
        "level": rating.level,
        "reasons": [dataclasses.asdict(r) for r in rating.reasons],
        "missing": list(rating.missing),
    }


def rating_from(data: dict[str, Any], number: int, path: Path) -> PassageRating:
    """One passage rating; an error from it names the entry number."""
    try:
        return PassageRating(
            passage=_field(data, "passage", int, path),
            level=_one_of(data, "level", LEVELS, path),
            reasons=tuple(
                _reason_from(item, path)
                for item in jsonfile.list_of(
                    data, "reasons", dict, path, UncertaintyError
                )
            ),
            missing=tuple(
                _check(value, _FAMILIES, "missing", path)
                for value in jsonfile.list_of(
                    data, "missing", str, path, UncertaintyError
                )
            ),
        )
    except UncertaintyError as error:
        detail = str(error).removeprefix(f"{path}: ")
        raise UncertaintyError(f"{path}: passage entry {number}: {detail}") from None


def _reason_from(data: dict[str, Any], path: Path) -> Reason:
    return Reason(
        rule=_one_of(data, "rule", _RULES, path),
        level=_one_of(data, "level", LEVELS, path),
        value=_number(data, "value", path),
        threshold=_number(data, "threshold", path),
        words=tuple(jsonfile.list_of(data, "words", int, path, UncertaintyError)),
    )


_RULES: tuple[Rule, ...] = get_args(Rule)
_FAMILIES: tuple[Family, ...] = get_args(Family)
_field = functools.partial(jsonfile.field, error=UncertaintyError)
_one_of = functools.partial(jsonfile.one_of, error=UncertaintyError)
_check = functools.partial(jsonfile.check_one_of, error=UncertaintyError)
_optional = functools.partial(jsonfile.optional_field, error=UncertaintyError)
_number = functools.partial(jsonfile.optional_number, error=UncertaintyError)
_read_json = functools.partial(jsonfile.read_object, error=UncertaintyError)
