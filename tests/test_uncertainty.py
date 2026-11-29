import dataclasses
import datetime
import json
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

from test_reference import minimal

from transcript.asr.backend import FEATURES
from transcript.config import UncertaintyThresholds
from transcript.hints import Candidate, Hint, SegmentHints, write_hints
from transcript.narrata import Relevance
from transcript.reference import (
    TIME_CAPABILITIES,
    AsrInfo,
    Diarization,
    Failure,
    Overlap,
    Passage,
    ReferenceTranscript,
    Speech,
    Word,
    update_reference,
)
from transcript.session import SessionPaths
from transcript.uncertainty import (
    UNCERTAINTY_FORMAT_VERSION,
    PassageRating,
    Reason,
    UncertaintyError,
    assess,
    assess_session,
    load_assessment,
    segment_assessment,
    write_assessment,
)

LIMITS = UncertaintyThresholds()
TOUCHY = UncertaintyThresholds(crosstalk_ms=50)  # for crosstalk of a few words
WHISPER = {"word_timestamps": True, "segment_timestamps": True}
CALM = {"no_speech_prob": 0.01, "avg_logprob": -0.2, "compression_ratio": 1.3}
PROCESSED_AT = "2026-11-04T20:00:00+01:00"  # as in test_reference.minimal


def words(*confidences: float | None, step: int = 300) -> tuple[Word, ...]:
    """Made-up words, each `step` ms after the previous one and 250 ms long."""
    return tuple(
        Word(f"wort{n}", n * step, n * step + 250, confidence, "SPEAKER_00")
        for n, confidence in enumerate(confidences)
    )


def passage(found: tuple[Word, ...] = (), index: int = 1, **changes: Any) -> Passage:
    values: dict[str, Any] = {
        "index": index,
        "text": " ".join(w.text for w in found),
        "start_ms": found[0].start_ms if found else 0,
        "end_ms": found[-1].end_ms if found else 0,
        "words": found,
        "speaker": "SPEAKER_00",
        "signals": dict(CALM),
    }
    values.update(changes)
    return Passage(**values)


def transcript(
    *passages: Passage,
    capabilities: dict[str, bool] | None = None,
    diarization: Diarization | None = None,
) -> ReferenceTranscript:
    return minimal(
        passages=passages,
        asr=AsrInfo(
            backend_id="fake",
            model="fake",
            capabilities=WHISPER if capabilities is None else capabilities,
        ),
        diarization=diarization,
    )


def diarized(*overlaps: Overlap, speech: tuple[Speech, ...] | None = ()) -> Diarization:
    """A diarization that heard no one unless `speech` says where."""
    return Diarization(
        "fake", "fake", ("SPEAKER_00", "SPEAKER_01"), overlaps=overlaps, speech=speech
    )


def hint(signal: str = "known_variant", ambiguous: bool = False) -> Hint:
    candidate = Candidate("place", 1, "Grauwasser", "name", "name", "session", False)
    return Hint(
        passage=1,
        first_word=1,
        last_word=2,
        start_ms=300,
        end_ms=850,
        heard="Grau Wasser",
        signal=signal,  # type: ignore[arg-type]
        method=None if signal == "known_variant" else "spelling",
        score=None if signal == "known_variant" else 0.9,
        candidates=(candidate,),
        ambiguous=ambiguous,
    )


def tiered(*relevance: Relevance) -> Hint:
    """A `similar` hint by spelling with one candidate per tier."""
    base = hint("similar")
    (candidate,) = base.candidates
    return dataclasses.replace(
        base,
        candidates=tuple(
            dataclasses.replace(candidate, id=n, relevance=tier)
            for n, tier in enumerate(relevance, start=1)
        ),
    )


def hints(*found: Hint, processed_at: str = PROCESSED_AT) -> SegmentHints:
    return SegmentHints(1, "ab" * 32, processed_at, 0, found)


def rate(
    reference: ReferenceTranscript,
    found: SegmentHints | None = None,
    limits: UncertaintyThresholds = LIMITS,
) -> PassageRating:
    (rating,) = assess(reference, found, limits)
    return rating


def rules(rating: PassageRating) -> list[str]:
    return [reason.rule for reason in rating.reasons]


class LevelTest(unittest.TestCase):
    def test_a_clean_passage_with_every_signal_is_confident(self) -> None:
        rating = rate(transcript(passage(words(0.9, 0.95, 0.8))), hints())

        self.assertEqual(rating.level, "confident")
        self.assertEqual(rating.reasons, ())
        self.assertEqual(rating.missing, ("speaker", "speech"))

    def test_the_level_is_the_highest_of_the_reasons(self) -> None:
        reference = transcript(
            passage(
                words(0.1, 0.9, 0.9, 0.9, 0.9, 0.9),
                signals={**CALM, "compression_ratio": 3.0},
            )
        )

        rating = rate(reference)

        self.assertEqual(rating.level, "uncertain")
        self.assertEqual(rules(rating), ["very_low_confidence", "repetition"])

    def test_one_rating_per_passage_in_order(self) -> None:
        reference = transcript(
            passage(words(0.9), index=1), passage(words(0.9), index=2)
        )

        ratings = assess(reference, None, LIMITS)

        self.assertEqual([r.passage for r in ratings], [1, 2])

    def test_equal_input_gives_equal_output_and_leaves_the_input_alone(self) -> None:
        reference = transcript(passage(words(0.3, 0.9, 0.1), speaker=None))
        found = hints(hint())
        before = repr((reference, found))

        first = assess(reference, found, LIMITS)

        self.assertEqual(assess(reference, found, LIMITS), first)
        self.assertEqual(repr((reference, found)), before)


class ConfidenceTest(unittest.TestCase):
    def test_a_share_of_low_words_raises_the_level(self) -> None:
        cases = (
            ((0.9, 0.9, 0.9, 0.9, 0.9), None),
            ((0.4, 0.9, 0.9, 0.9, 0.9), "needs_review"),
            ((0.4, 0.4, 0.4, 0.9, 0.9), "uncertain"),
        )
        for confidences, level in cases:
            with self.subTest(confidences=confidences):
                rating = rate(transcript(passage(words(*confidences))))
                found = [r for r in rating.reasons if r.rule == "low_confidence"]
                self.assertEqual([r.level for r in found], [level] if level else [])

    def test_the_reason_names_share_threshold_and_words(self) -> None:
        rating = rate(transcript(passage(words(0.4, 0.9, 0.9, 0.9, 0.3))))

        self.assertEqual(
            rating.reasons,
            (Reason("low_confidence", "needs_review", 0.4, 0.2, (0, 4)),),
        )

    def test_one_very_low_word_is_enough_for_needs_review(self) -> None:
        rating = rate(transcript(passage(words(0.1, *[0.9] * 9))))

        self.assertEqual(
            rating.reasons,
            (Reason("very_low_confidence", "needs_review", 0.1, 0.2, (0,)),),
        )

    def test_thresholds_come_from_the_configuration(self) -> None:
        reference = transcript(passage(words(0.6, 0.9, 0.9, 0.9)))

        self.assertEqual(rate(reference).level, "needs_review")
        lenient = UncertaintyThresholds(word_low=0.5)
        self.assertEqual(rate(reference, limits=lenient).level, "confident")

    def test_without_confidence_the_rule_does_not_fire(self) -> None:
        rating = rate(transcript(passage(words(None, None))))

        self.assertNotIn("low_confidence", rules(rating))
        self.assertIn("word_confidence", rating.missing)


class SegmentSignalTest(unittest.TestCase):
    def test_each_signal_fires_past_its_threshold(self) -> None:
        cases = (
            ("no_speech_prob", 0.7, "no_speech", "needs_review"),
            ("avg_logprob", -1.2, "low_logprob", "needs_review"),
            ("compression_ratio", 2.6, "repetition", "uncertain"),
        )
        for name, value, rule, level in cases:
            with self.subTest(name=name):
                rating = rate(
                    transcript(passage(words(0.9), signals={**CALM, name: value}))
                )
                self.assertEqual(rules(rating), [rule])
                self.assertEqual(rating.level, level)

    def test_calm_signals_do_not_fire(self) -> None:
        self.assertEqual(rate(transcript(passage(words(0.9)))).reasons, ())

    def test_without_signals_the_rule_does_not_fire(self) -> None:
        rating = rate(transcript(passage(words(0.9), signals={})))

        self.assertEqual(rating.reasons, ())
        self.assertIn("segment_signals", rating.missing)


class TimingTest(unittest.TestCase):
    def test_a_long_pause_between_words_is_a_gap(self) -> None:
        found = (*words(0.9, 0.9, 0.9), Word("spät", 3400, 3600, 0.9, "SPEAKER_00"))

        rating = rate(transcript(passage(found)))

        self.assertEqual(
            rating.reasons, (Reason("gap", "needs_review", 2550, 2500, (3,)),)
        )

    def test_sparse_speech_over_a_long_passage_needs_review(self) -> None:
        found = words(0.9, 0.9)
        rating = rate(transcript(passage(found, end_ms=4000)))

        self.assertEqual(rules(rating), ["sparse"])
        self.assertEqual(rating.reasons[0].value, 0.5)

    def test_a_short_passage_is_never_sparse(self) -> None:
        self.assertEqual(rate(transcript(passage(words(0.9)))).reasons, ())

    def test_backend_without_times_is_missing_not_flagged(self) -> None:
        untimed = (Word("wort", confidence=0.9),)
        reference = transcript(
            passage(untimed, start_ms=None, end_ms=None), capabilities={}
        )

        rating = rate(reference)

        self.assertEqual(rating.reasons, ())
        self.assertIn("word_times", rating.missing)

    def test_time_capabilities_are_backend_features(self) -> None:
        self.assertLessEqual(set(TIME_CAPABILITIES), set(FEATURES))
        for capabilities, expected in (
            ({}, False),
            ({"word_timestamps": "yes"}, False),
            ({"segment_timestamps": True}, True),
        ):
            with self.subTest(capabilities=capabilities):
                info = AsrInfo("fake", "fake", capabilities=capabilities)
                self.assertIs(info.delivers_times, expected)

    def test_times_a_backend_promises_but_lacks_need_review(self) -> None:
        found = (*words(0.9), Word("wort", confidence=0.9))

        rating = rate(transcript(passage(found, end_ms=250)))

        self.assertEqual(
            rating.reasons, (Reason("missing_times", "needs_review", 1, None, (1,)),)
        )


class NoSignalTest(unittest.TestCase):
    def test_a_passage_without_any_quality_signal_is_never_confident(self) -> None:
        reference = transcript(
            passage(
                (Word("wort"),), start_ms=None, end_ms=None, signals={}, speaker=None
            ),
            capabilities={},
        )

        rating = rate(reference, hints())

        self.assertEqual(rating.level, "needs_review")
        self.assertEqual(rules(rating), ["no_signals"])
        self.assertEqual(
            rating.missing,
            ("word_confidence", "segment_signals", "word_times", "speaker", "speech"),
        )

    def test_times_alone_never_make_a_passage_confident(self) -> None:
        rating = rate(transcript(passage(words(None, None), signals={})))

        self.assertEqual(rating.level, "needs_review")
        self.assertEqual(rules(rating), ["no_signals"])
        self.assertNotIn("word_times", rating.missing)

    def test_a_passage_without_words_is_not_rated_confident(self) -> None:
        rating = rate(transcript(passage(signals={}), capabilities={}))

        self.assertEqual(rating.level, "needs_review")


class SpeakerTest(unittest.TestCase):
    def test_no_majority_label_is_speaker_unclear(self) -> None:
        found = (Word("a", 0, 250, 0.9, "SPEAKER_00"), Word("b", 300, 550, 0.9, None))

        rating = rate(transcript(passage(found, speaker=None), diarization=diarized()))

        self.assertEqual(
            rating.reasons, (Reason("speaker_unclear", "needs_review", 1, None, (1,)),)
        )

    def test_an_overlap_with_the_passage_is_crosstalk(self) -> None:
        reference = transcript(
            passage(words(0.9, 0.9)),
            diarization=diarized(Overlap(400, 700), Overlap(5000, 6000)),
        )

        rating = rate(reference, limits=TOUCHY)

        self.assertEqual(
            rating.reasons,
            (Reason("crosstalk", "needs_review", 150, TOUCHY.crosstalk_ms),),
        )

    def test_crosstalk_shorter_than_the_minimum_is_ignored(self) -> None:
        reference = transcript(
            passage(words(0.9, 0.9)), diarization=diarized(Overlap(400, 700))
        )

        self.assertEqual(rate(reference).reasons, ())
        self.assertEqual(
            rate(reference, limits=UncertaintyThresholds(crosstalk_ms=150)).level,
            "needs_review",
        )

    def test_overlapping_crosstalk_ranges_count_once(self) -> None:
        reference = transcript(
            passage(words(0.9, 0.9)),
            diarization=diarized(
                Overlap(500, 600), Overlap(100, 300), Overlap(200, 400), Overlap(0, 50)
            ),
        )

        rating = rate(reference, limits=TOUCHY)

        self.assertEqual(
            rating.reasons,
            (Reason("crosstalk", "needs_review", 400, TOUCHY.crosstalk_ms),),
        )

    def test_crosstalk_is_found_among_many_ranges(self) -> None:
        overlaps = tuple(Overlap(n * 1000, n * 1000 + 100) for n in range(20000))
        passages = [
            passage(words(0.9, 0.9), index=1, start_ms=50, end_ms=550),
            passage(words(0.9, 0.9), index=2, start_ms=5200, end_ms=5800),
        ]
        reference = transcript(*passages, diarization=diarized(*overlaps))

        started = time.perf_counter()
        ratings = assess(reference, None, TOUCHY)

        self.assertLess(time.perf_counter() - started, 1)
        self.assertEqual([r.level for r in ratings], ["needs_review", "confident"])
        self.assertEqual(ratings[0].reasons[0].value, 50)

    def test_a_clear_speaker_without_overlap_is_fine(self) -> None:
        rating = rate(
            transcript(passage(words(0.9)), diarization=diarized(Overlap(900, 1000)))
        )

        self.assertEqual(rating.reasons, ())
        self.assertNotIn("speaker", rating.missing)

    def test_without_diarization_speakers_are_missing(self) -> None:
        rating = rate(transcript(passage(words(0.9), speaker=None)))

        self.assertEqual(rating.reasons, ())
        self.assertIn("speaker", rating.missing)


class HintTest(unittest.TestCase):
    def test_hint_signals_raise_the_level(self) -> None:
        cases = (
            (hint("known_variant"), "known_variant", "needs_review"),
            (hint("similar"), "similar", "needs_review"),
            (hint("similar", ambiguous=True), "ambiguous", "uncertain"),
            (hint("known_variant", ambiguous=True), "ambiguous", "uncertain"),
        )
        for found, rule, level in cases:
            with self.subTest(rule=rule, signal=found.signal):
                rating = rate(transcript(passage(words(0.9, 0.9, 0.9))), hints(found))
                self.assertEqual(rules(rating), [rule])
                self.assertEqual(rating.level, level)
                self.assertEqual(rating.reasons[0].words, (1, 2))

    def test_the_similar_level_comes_from_the_configuration(self) -> None:
        reference = transcript(passage(words(0.9, 0.9, 0.9)))
        found = hints(hint("similar"))

        quiet = UncertaintyThresholds(similar_level="confident")
        self.assertEqual(rate(reference, found, quiet).reasons, ())
        loud = UncertaintyThresholds(similar_level="uncertain")
        self.assertEqual(rate(reference, found, loud).level, "uncertain")

    def test_a_similar_hint_by_sound_has_its_own_level(self) -> None:
        reference = transcript(passage(words(0.9, 0.9, 0.9)))
        found = hints(dataclasses.replace(hint("similar"), method="sound"))

        self.assertEqual(rate(reference, found).reasons, ())
        loud = UncertaintyThresholds(similar_sound_level="needs_review")
        self.assertEqual(rate(reference, found, loud).level, "needs_review")

    def test_a_similar_hint_on_archive_terms_has_its_own_level(self) -> None:
        reference = transcript(passage(words(0.9, 0.9, 0.9)))
        found = hints(tiered("archive"))

        quiet = rate(reference, found)
        self.assertEqual(quiet.reasons, ())
        self.assertEqual(quiet.level, "confident")
        loud = UncertaintyThresholds(similar_archive_level="needs_review")
        self.assertEqual(rate(reference, found, loud).level, "needs_review")

    def test_nearer_tiers_keep_the_similar_level(self) -> None:
        reference = transcript(passage(words(0.9, 0.9, 0.9)))
        for tiers in (("pc",), ("session",), ("recent",), ("archive", "recent")):
            with self.subTest(tiers=tiers):
                rating = rate(reference, hints(tiered(*tiers)))
                self.assertEqual(rules(rating), ["similar"])
                self.assertEqual(rating.level, "needs_review")

    def test_a_sound_hit_on_archive_terms_follows_the_sound_level(self) -> None:
        reference = transcript(passage(words(0.9, 0.9, 0.9)))
        found = hints(dataclasses.replace(tiered("archive"), method="sound"))
        limits = UncertaintyThresholds(similar_sound_level="uncertain")

        self.assertEqual(rate(reference, found, limits).level, "uncertain")

    def test_hints_of_another_passage_do_not_count(self) -> None:
        reference = transcript(
            passage(words(0.9), index=1), passage(words(0.9), index=2)
        )

        ratings = assess(reference, hints(hint()), LIMITS)

        self.assertEqual([r.level for r in ratings], ["needs_review", "confident"])

    def test_hints_of_another_transcript_version_are_missing(self) -> None:
        found = hints(hint(), processed_at="2026-11-05T08:00:00+01:00")

        rating = rate(transcript(passage(words(0.9, 0.9, 0.9))), found)

        self.assertEqual(rating.reasons, ())
        self.assertIn("hints", rating.missing)

    def test_without_hints_they_are_missing(self) -> None:
        self.assertIn("hints", rate(transcript(passage(words(0.9)))).missing)


def late(start: int, index: int = 3) -> Word:
    """A word of `words()`' kind at `start`."""
    return Word(f"wort{index}", start, start + 250, 0.9, "SPEAKER_00")


def wordless(rating: PassageRating) -> list[Reason]:
    return [r for r in rating.reasons if r.rule == "wordless_speech"]


class WordlessSpeechTest(unittest.TestCase):
    """`words(0.9, 0.9)` end at 550 ms."""

    def test_speech_in_a_pause_of_a_passage_names_the_word_after_it(self) -> None:
        found = (*words(0.9, 0.9, 0.9), late(3400))  # as in the gap test
        reference = transcript(
            passage(found), diarization=diarized(speech=(Speech(0, 3650),))
        )

        rating = rate(reference)

        self.assertEqual(
            rating.reasons,
            (
                Reason("gap", "needs_review", 2550, 2500, (3,)),
                Reason("wordless_speech", "needs_review", 2550, 2000, (3,)),
            ),
        )
        self.assertNotIn("speech", rating.missing)

    def test_only_the_part_the_diarization_hears_counts(self) -> None:
        found = (*words(0.9, 0.9, 0.9), late(3400))
        for heard, values in (((1000, 3000), [2000]), ((1000, 2999), [])):
            with self.subTest(heard=heard):
                reference = transcript(
                    passage(found), diarization=diarized(speech=(Speech(*heard),))
                )

                self.assertEqual([r.value for r in wordless(rate(reference))], values)

    def test_speech_between_two_passages_stands_at_both(self) -> None:
        reference = transcript(
            passage(words(0.9, 0.9), index=1),
            passage((late(4000, 0), late(4300, 1)), index=2),
            passage((late(9000, 0),), index=3),
            diarization=diarized(speech=(Speech(0, 4550), Speech(9000, 9250))),
        )

        before, after, far = assess(reference, None, LIMITS)

        self.assertEqual(
            before.reasons,
            (Reason("wordless_speech", "needs_review", 3450, 2000, (1,)),),
        )
        self.assertEqual(
            after.reasons,
            (Reason("wordless_speech", "needs_review", 3450, 2000, (0,)),),
        )
        self.assertEqual(far.reasons, ())

    def test_speech_within_the_span_of_a_passage_stays_with_it(self) -> None:
        reference = transcript(
            passage(words(0.9, 0.9), index=1, end_ms=4000),
            passage((late(4000, 0), late(4300, 1)), index=2),
            diarization=diarized(speech=(Speech(0, 4550),)),
        )

        first, second = assess(reference, None, LIMITS)

        self.assertEqual([r.words for r in wordless(first)], [(1,)])
        self.assertEqual(wordless(second), [])

    def test_several_spots_give_one_reason_with_the_longest(self) -> None:
        found = (*words(0.9, 0.9), late(3000, 2), late(7000))
        reference = transcript(
            passage(found), diarization=diarized(speech=(Speech(0, 7250),))
        )

        self.assertEqual(
            wordless(rate(reference)),
            [Reason("wordless_speech", "needs_review", 3750, 2000, (2, 3))],
        )

    def test_the_threshold_decides(self) -> None:
        reference = transcript(
            passage((*words(0.9, 0.9), late(2400, 2))),
            diarization=diarized(speech=(Speech(0, 2650),)),
        )

        self.assertEqual(wordless(rate(reference)), [])
        touchy = UncertaintyThresholds(wordless_speech_ms=1850)
        self.assertEqual(
            [(r.value, r.threshold) for r in wordless(rate(reference, limits=touchy))],
            [(1850, 1850)],
        )

    def test_a_word_stretched_over_the_gap_counts_as_at_most_the_cap(self) -> None:
        stretched = Word("wort1", 300, 3400, 0.9, "SPEAKER_00")
        reference = transcript(
            passage((*words(0.9), stretched, late(3400, 2))),
            diarization=diarized(speech=(Speech(0, 3650),)),
        )

        self.assertEqual(
            wordless(rate(reference)),
            [Reason("wordless_speech", "needs_review", 2100, 2000, (2,))],
        )
        for cap, values in ((1100, [2000]), (1101, []), (60000, [])):
            with self.subTest(cap=cap):
                limits = UncertaintyThresholds(wordless_word_cap_ms=cap)
                found = wordless(rate(reference, limits=limits))
                self.assertEqual([r.value for r in found], values)

    def test_a_spot_behind_a_stretched_last_word_names_that_word(self) -> None:
        stretched = Word("wort1", 300, 3400, 0.9, "SPEAKER_00")
        reference = transcript(
            passage((*words(0.9), stretched)),
            diarization=diarized(speech=(Speech(0, 3400),)),
        )

        self.assertEqual(
            wordless(rate(reference)),
            [Reason("wordless_speech", "needs_review", 2100, 2000, (1,))],
        )

    def test_a_pause_nobody_speaks_in_is_no_wordless_speech(self) -> None:
        found = (*words(0.9, 0.9, 0.9), late(3400))
        reference = transcript(
            passage(found), diarization=diarized(speech=(Speech(0, 850),))
        )

        self.assertEqual(rules(rate(reference)), ["gap"])

    def test_a_passage_without_times_takes_none(self) -> None:
        untimed = (Word("wort", confidence=0.9),)
        reference = transcript(
            passage(untimed, start_ms=None, end_ms=None),
            capabilities={},
            diarization=diarized(speech=(Speech(0, 5000),)),
        )

        rating = rate(reference)

        self.assertEqual(rating.reasons, ())
        self.assertNotIn("speech", rating.missing)

    def test_without_speech_ranges_the_family_is_missing(self) -> None:
        found = (*words(0.9, 0.9, 0.9), late(3400))
        for name, diarization in (
            ("no diarization", None),
            ("format 3", diarized(speech=None)),
        ):
            with self.subTest(name):
                rating = rate(transcript(passage(found), diarization=diarization))

                self.assertEqual(rules(rating), ["gap"])
                self.assertIn("speech", rating.missing)
        self.assertNotIn("speaker", rating.missing)  # format 3 has speaker data


class RatingFileTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.paths = SessionPaths(minimal().key, Path(directory.name))
        self.reference = transcript(
            passage(words(0.9, 0.9, 0.9), index=1),
            passage(words(0.3, 0.3, 0.9), index=2),
        )
        update_reference(self.paths, self.reference)
        self.path = self.paths.review_uncertainty(1)

    def stored(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def rewrite(self, data: dict) -> None:
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def test_a_round_trip_keeps_every_field(self) -> None:
        assessment = segment_assessment(self.reference, hints(hint()), LIMITS)

        write_assessment(self.paths, assessment, datetime.datetime(2026, 11, 6, 9))

        self.assertEqual(load_assessment(self.paths, 1), assessment)
        data = self.stored()
        self.assertEqual(data["format_version"], UNCERTAINTY_FORMAT_VERSION)
        self.assertEqual(data["reference"]["file"], "segment-01.json")
        self.assertEqual(data["knowledge_snapshot_id"], "ab" * 32)
        self.assertEqual(
            data["counts"], {"confident": 0, "needs_review": 1, "uncertain": 1}
        )

    def test_wordless_speech_is_stored_with_value_and_threshold(self) -> None:
        reference = transcript(
            passage((*words(0.9, 0.9, 0.9), late(3400))),
            diarization=diarized(speech=(Speech(0, 3650),)),
        )
        update_reference(self.paths, reference)

        assess_session(self.paths, [1], LIMITS)

        self.assertIn(
            {
                "rule": "wordless_speech",
                "level": "needs_review",
                "value": 2550,
                "threshold": 2000,
                "words": [3],
            },
            self.stored()["passages"][0]["reasons"],
        )
        self.assertEqual(self.stored()["thresholds"]["wordless_speech_ms"], 2000)
        self.assertEqual(
            load_assessment(self.paths, 1).ratings, assess(reference, None, LIMITS)
        )

    def test_the_file_holds_no_text(self) -> None:
        write_hints(self.paths, hints(hint()))
        assess_session(self.paths, [1], LIMITS)

        text = self.path.read_text(encoding="utf-8")
        for secret in ("wort", "Grau", "SPEAKER_"):
            self.assertNotIn(secret, text)

    def test_the_session_step_uses_matching_hints_and_counts_levels(self) -> None:
        write_hints(self.paths, hints(hint()))

        counts = assess_session(self.paths, [1, 2], LIMITS)

        self.assertEqual(
            dict(counts), {"confident": 0, "needs_review": 1, "uncertain": 1}
        )
        stored = load_assessment(self.paths, 1)
        self.assertEqual(stored.knowledge_snapshot_id, "ab" * 32)
        self.assertEqual([r.rule for r in stored.ratings[0].reasons], ["known_variant"])
        self.assertFalse(self.paths.review_uncertainty(2).exists())

    def test_without_hint_file_hints_are_missing(self) -> None:
        assess_session(self.paths, [1], LIMITS)

        stored = load_assessment(self.paths, 1)
        self.assertIsNone(stored.knowledge_snapshot_id)
        self.assertIn("hints", stored.ratings[0].missing)

    def test_a_failed_segment_loses_its_rating(self) -> None:
        assess_session(self.paths, [1], LIMITS)
        update_reference(
            self.paths,
            minimal(status="failed", error=Failure("ResourceError", True)),
        )

        counts = assess_session(self.paths, [1], LIMITS)

        self.assertFalse(self.path.exists())
        self.assertEqual(sum(counts.values()), 0)

    def test_another_version_or_segment_is_rejected(self) -> None:
        assess_session(self.paths, [1], LIMITS)
        data = self.stored()
        # 1: before `similar_archive_level` (TOOL-99)
        # 2: before `wordless_speech` (TOOL-116)
        for version in (1, 2, UNCERTAINTY_FORMAT_VERSION + 1):
            self.rewrite({**data, "format_version": version})
            with self.assertRaisesRegex(UncertaintyError, "run transcript assess"):
                load_assessment(self.paths, 1)
        self.rewrite({**data, "segment": 2})
        with self.assertRaisesRegex(UncertaintyError, "another session or segment"):
            load_assessment(self.paths, 1)

    def test_an_invalid_entry_names_position_and_field(self) -> None:
        assess_session(self.paths, [1], LIMITS)
        data = self.stored()
        data["passages"][1]["reasons"][0]["rule"] = "guess"
        self.rewrite(data)

        with self.assertRaisesRegex(
            UncertaintyError, "passage entry 2: field 'rule' invalid"
        ):
            load_assessment(self.paths, 1)

    def test_invalid_thresholds_are_rejected(self) -> None:
        assess_session(self.paths, [1], LIMITS)
        data = self.stored()
        data["thresholds"]["word_very_low"] = 0.9
        self.rewrite(data)

        with self.assertRaisesRegex(UncertaintyError, "field 'thresholds' invalid"):
            load_assessment(self.paths, 1)


if __name__ == "__main__":
    unittest.main()
