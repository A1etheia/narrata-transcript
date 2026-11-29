import dataclasses
import json
import unittest
from typing import Any

from test_candidates import ONLY_FIRST
from test_decisions import NONE
from test_report import BLOCK_MS, _KnownSession, _ReportCase
from test_session_time import FIRST, MANIFEST, SECOND, SOURCE
from test_speakers import NAME, PARTICIPANTS, entry
from test_uncertainty import diarized, transcript
from test_working import SURE, UNSURE, spoken

from transcript.contract import validate
from transcript.decisions import SETTLED, SessionDecisions, write_decisions
from transcript.export import (
    _REVIEW_STATUS,
    UNLABELLED,
    ExportError,
    _pipeline,
    build,
    compose,
    write_export,
)
from transcript.manifest import Manifest
from transcript.reference import Passage, ReferenceTranscript
from transcript.report import Pipeline, Used, report_json
from transcript.speakers import SpeakerAssignment
from transcript.working import WorkingError, write_working
from transcript.working import compose as compose_working

GROUP_ID = 7  # made up, like every id here
GROUPS = {"beispielgruppe": GROUP_ID}
OTHER_SOURCE = dataclasses.replace(SOURCE, file="zweite.m4a", sha256="cd" * 32)
# The recordings back to back, as `transcript manifest` lays them out
TWO_RECORDINGS = dataclasses.replace(
    MANIFEST,
    segments=(
        FIRST,
        dataclasses.replace(
            SECOND,
            source=OTHER_SOURCE,
            start_ms=FIRST.end_ms,
            end_ms=FIRST.end_ms + SECOND.duration_ms,
            overlap_before_ms=0,
        ),
    ),
)


def at(passage: Passage, start_ms: int | None) -> Passage:
    """`passage`, moved to start at `start_ms`; None leaves it without times."""
    end_ms = None if start_ms is None else start_ms + BLOCK_MS
    return spanning(passage, start_ms, end_ms)


def spanning(passage: Passage, start_ms: int | None, end_ms: int | None) -> Passage:
    """`passage`, moved to `start_ms` to `end_ms`."""
    return dataclasses.replace(passage, start_ms=start_ms, end_ms=end_ms)


def part(passage: Passage, asr_passage: int, start_ms: int, end_ms: int) -> Passage:
    """`passage` as a part of backend passage `asr_passage`, cut at a speaker change."""
    return dataclasses.replace(
        spanning(passage, start_ms, end_ms), asr_passage=asr_passage
    )


def one_per_second(*passages: Passage) -> ReferenceTranscript:
    """A diarized transcript whose n-th passage starts at n - 1 seconds."""
    return transcript(
        *(at(p, n * 1000) for n, p in enumerate(passages)), diarization=diarized()
    )


class _ExportCase(_ReportCase):
    """A confident passage and five candidates, one second apart."""

    def setUp(self) -> None:
        super().setUp()
        self.reference = one_per_second(
            spoken(1, *SURE), *(spoken(n, *UNSURE) for n in range(2, 7))
        )
        self.rated(self.reference)

    def exported(
        self,
        decisions: SessionDecisions = NONE,
        assignment: SpeakerAssignment | None = None,
        manifest: Manifest = ONLY_FIRST,
        reference: ReferenceTranscript | None = None,
    ) -> dict[str, Any]:
        stored, report = self.reported(decisions, assignment, manifest, reference)
        return build(stored, manifest, report, PARTICIPANTS, GROUP_ID)

    def passages(self, document: dict[str, Any], name: str) -> list[Any]:
        return [passage[name] for passage in document["passages"]]


class DocumentTest(_ExportCase):
    def test_the_export_is_valid_contract_v1(self) -> None:
        self.assertEqual(validate(self.exported()), ())

    def test_the_head_names_session_source_and_pipeline(self) -> None:
        document = self.exported()

        self.assertEqual(document["contract_version"], "1.0")
        self.assertEqual(
            document["session"],
            {
                "group": GROUP_ID,
                "ordinal": 42,
                "play_session_id": 4711,
                "session_date": "2026-11-04",
            },
        )
        self.assertEqual(
            document["source"],
            {
                "file_name": SOURCE.file,
                "duration_seconds": ONLY_FIRST.duration_ms / 1000,
                "audio_sha256": SOURCE.sha256,
            },
        )
        pipeline = document["pipeline"]
        self.assertEqual((pipeline["backend"], pipeline["model"]), ("fake", "fake"))
        self.assertEqual(pipeline["knowledge_snapshot_id"], "snapshot")
        self.assertRegex(pipeline["config_hash"], r"^[0-9a-f]{16}$")
        (thresholds,) = pipeline["thresholds"]["uncertainty"]
        self.assertEqual(thresholds["segments"], (1,))
        # an open object in the schema: a new threshold needs no contract change
        self.assertIn("wordless_speech_ms", json.dumps(thresholds))

    def test_stats_is_the_report_unchanged(self) -> None:
        stored, report = self.reported()

        document = build(stored, ONLY_FIRST, report, PARTICIPANTS, GROUP_ID)

        self.assertEqual(document["stats"], report_json(report))

    def test_a_passage_carries_time_label_text_tier_and_status(self) -> None:
        first = self.exported()["passages"][0]

        self.assertEqual(
            first,
            {
                "id": "p-00000000-s01-speaker-00",
                "start": 0.0,
                "end": 0.85,
                "speaker_label": "s01-SPEAKER_00",
                "participant_id": None,
                "text": "wort0 wort1 wort2",
                "asr_text": None,
                "confidence_tier": "confident",
                "review_status": "unreviewed",
                "review_note": None,
                "markers": [],
                "segment_ref": None,
                "knowledge_hints": [],
                "layers": {},
            },
        )

    def test_a_split_recording_names_the_segment(self) -> None:
        document = self.exported(manifest=MANIFEST)

        self.assertEqual(set(self.passages(document, "segment_ref")), {"segment-01"})
        self.assertEqual(validate(document), ())

    def test_a_split_recording_is_one_recording_of_contract_1_0(self) -> None:
        document = self.exported(manifest=MANIFEST)

        self.assertEqual(document["contract_version"], "1.0")
        self.assertEqual(
            document["source"],
            {
                "file_name": SOURCE.file,
                "duration_seconds": MANIFEST.duration_ms / 1000,
                "audio_sha256": SOURCE.sha256,
            },
        )


class RecordingsTest(_ExportCase):
    """A session recorded as two files: contract 1.1 with `source.recordings`."""

    def test_two_recordings_are_listed_in_session_order(self) -> None:
        document = self.exported(manifest=TWO_RECORDINGS)

        first = {
            "file_name": SOURCE.file,
            "duration_seconds": FIRST.duration_ms / 1000,
            "audio_sha256": SOURCE.sha256,
        }
        second = {
            "file_name": OTHER_SOURCE.file,
            "duration_seconds": SECOND.duration_ms / 1000,
            "audio_sha256": OTHER_SOURCE.sha256,
            "starts_at": FIRST.duration_ms / 1000,
        }
        self.assertEqual(document["contract_version"], "1.1")
        self.assertEqual(
            document["source"],
            {**first, "recordings": [{**first, "starts_at": 0.0}, second]},
        )
        self.assertEqual(validate(document), ())

    def test_two_recordings_are_written_as_one_file(self) -> None:
        stored, report = self.reported(manifest=TWO_RECORDINGS)

        write_export(
            self.paths, build(stored, TWO_RECORDINGS, report, PARTICIPANTS, GROUP_ID)
        )

        self.assertTrue(self.paths.transcript_export.is_file())


class ReviewTest(_ExportCase):
    def test_each_outcome_has_its_status_and_markers(self) -> None:
        document = self.exported(
            self.decided(
                (2, "confirmed", None),
                (3, "corrected", "Grauwasser"),
                (4, "unintelligible", None),
                (5, "kept", None),
                (6, "deferred", None),
            )
        )

        self.assertEqual(
            self.passages(document, "review_status"),
            ["unreviewed", "confirmed", "corrected", "corrected", "confirmed", "open"],
        )
        self.assertEqual(
            self.passages(document, "confidence_tier"),
            ["confident", *["needs_review"] * 5],
        )
        corrected, unintelligible = document["passages"][2:4]
        self.assertEqual(
            (corrected["text"], corrected["asr_text"]),
            ("Grauwasser", "wort0 wort1 wort2"),
        )
        self.assertEqual(
            (unintelligible["text"], unintelligible["asr_text"]),
            ("", "wort0 wort1 wort2"),
        )
        self.assertEqual(
            self.passages(document, "markers"),
            [[], [], [], [{"type": "unintelligible", "at": 3.0}], [], []],
        )
        self.assertEqual(validate(document), ())

    def test_ids_stay_when_the_review_changes(self) -> None:
        before = self.exported()
        after = self.exported(
            self.decided((3, "corrected", "Grauwasser"), (4, "unintelligible", None))
        )

        self.assertEqual(self.passages(before, "id"), self.passages(after, "id"))
        self.assertNotEqual(before["passages"][2], after["passages"][2])

    def test_passages_with_the_same_start_and_label_get_a_suffix(self) -> None:
        reference = transcript(
            at(spoken(1, *SURE), 0), at(spoken(2, *SURE), 0), diarization=diarized()
        )
        self.rated(reference)

        document = self.exported(reference=reference)

        self.assertEqual(
            self.passages(document, "id"),
            ["p-00000000-s01-speaker-00", "p-00000000-s01-speaker-00-2"],
        )
        self.assertEqual(validate(document), ())


class CutIdTest(_ExportCase):
    """Ids across a cut at a speaker change (TOOL-96)."""

    def ids(self, *passages: Passage) -> list[str]:
        reference = transcript(*passages, diarization=diarized())
        self.rated(reference)
        document = self.exported(reference=reference)
        self.assertEqual(validate(document), ())
        return self.passages(document, "id")

    def test_a_cut_passage_keeps_its_id_in_its_first_part(self) -> None:
        uncut = self.ids(at(spoken(1, *SURE), 0), at(spoken(2, *SURE), 1000))

        cut = self.ids(
            # one SPEAKER_01 word, three SPEAKER_00: the majority stays SPEAKER_00
            part(spoken(1, 0.9, label="SPEAKER_01"), 1, 0, 400),
            part(spoken(2, *SURE), 1, 400, BLOCK_MS),
            part(spoken(3, *SURE), 2, 1000, 1000 + BLOCK_MS),
        )

        self.assertEqual(cut, [uncut[0], "p-00000400-s01-speaker-00", uncut[1]])
        self.assertEqual(uncut[0], "p-00000000-s01-speaker-00")

    def test_a_later_part_never_takes_a_first_parts_id(self) -> None:
        ids = self.ids(
            part(spoken(1, 0.9, label="SPEAKER_01"), 1, 0, 1000),
            part(spoken(2, *SURE), 1, 1000, 1000 + BLOCK_MS),  # sorts first at 1 s
            part(spoken(3, *SURE), 2, 1000, 1000 + BLOCK_MS),
        )

        self.assertEqual(
            ids,
            [
                "p-00000000-s01-speaker-00",
                "p-00001000-s01-speaker-00-2",
                "p-00001000-s01-speaker-00",
            ],
        )


class SpeakerTest(_ExportCase):
    def setUp(self) -> None:
        super().setUp()
        self.reference = one_per_second(
            spoken(1, *SURE, label="SPEAKER_00"),
            spoken(2, *SURE, label="SPEAKER_01"),
            spoken(3, *SURE, label="SPEAKER_00"),
        )
        self.rated(self.reference)

    def test_only_a_person_is_named_and_crosstalk_is_marked(self) -> None:
        assignment = SpeakerAssignment(
            (
                entry(self.reference, "SPEAKER_00", 11),
                entry(self.reference, "SPEAKER_01", assigned="multiple"),
            )
        )

        document = self.exported(assignment=assignment)

        self.assertEqual(
            document["speakers"],
            {
                "s01-SPEAKER_00": {"participant_id": 11, "display_name": f"{NAME} 11"},
                "s01-SPEAKER_01": None,
            },
        )
        self.assertEqual(self.passages(document, "participant_id"), [11, None, 11])
        self.assertEqual(
            self.passages(document, "markers"),
            [[], [{"type": "crosstalk", "at": 1.0}], []],
        )
        self.assertEqual(validate(document), ())

    def test_two_gms_are_two_speakers_with_their_own_person(self) -> None:
        # TOOL-106: Narrata can only tell them apart by label and participant_id
        gms = tuple(dataclasses.replace(p, role="gm") for p in PARTICIPANTS[:2])
        assignment = SpeakerAssignment(
            (
                entry(self.reference, "SPEAKER_00", 11),
                entry(self.reference, "SPEAKER_01", 12),
            )
        )
        stored, report = self.reported(assignment=assignment)

        document = build(stored, ONLY_FIRST, report, gms, GROUP_ID)

        self.assertEqual(
            document["speakers"],
            {
                "s01-SPEAKER_00": {"participant_id": 11, "display_name": f"{NAME} 11"},
                "s01-SPEAKER_01": {"participant_id": 12, "display_name": f"{NAME} 12"},
            },
        )
        self.assertEqual(self.passages(document, "participant_id"), [11, 12, 11])
        self.assertEqual(validate(document), ())

    def test_an_open_label_stays_a_label(self) -> None:
        document = self.exported()

        self.assertEqual(
            document["speakers"], {"s01-SPEAKER_00": None, "s01-SPEAKER_01": None}
        )
        self.assertEqual(self.passages(document, "markers"), [[], [], []])

    def test_a_passage_without_label_is_unlabelled(self) -> None:
        reference = transcript(at(spoken(1, *SURE, label=None), 0))
        self.rated(reference)

        document = self.exported(reference=reference)

        self.assertEqual(document["speakers"], {UNLABELLED: None})
        self.assertEqual(self.passages(document, "id"), ["p-00000000-unlabelled"])
        self.assertEqual(validate(document), ())


class RefusalTest(_ExportCase):
    def test_a_passage_without_times_is_refused(self) -> None:
        reference = transcript(
            at(spoken(1, *SURE), 0), at(spoken(2, *SURE), None), diarization=diarized()
        )
        self.rated(reference)

        with self.assertRaises(ExportError) as raised:
            self.exported(reference=reference)

        message = str(raised.exception)
        self.assertIn("segment 1, passage 2: no start or end time", message)
        self.assertNotIn("wort", message)

    def test_a_play_session_id_that_is_no_integer_is_refused(self) -> None:
        manifest = dataclasses.replace(ONLY_FIRST, play_session_id="ps-4711")

        with self.assertRaises(ExportError) as raised:
            self.exported(manifest=manifest)

        self.assertIn("'play_session_id' is no integer", str(raised.exception))
        self.assertNotIn("ps-4711", str(raised.exception))

    def test_an_empty_working_version_is_refused(self) -> None:
        stored, report = self.reported()

        with self.assertRaisesRegex(ExportError, "nothing to export"):
            build(
                dataclasses.replace(stored, blocks=()),
                ONLY_FIRST,
                report,
                PARTICIPANTS,
                GROUP_ID,
            )


class FileTest(_KnownSession):
    def written(self, decisions: SessionDecisions = NONE) -> bytes:
        write_decisions(self.paths, decisions)
        write_working(self.paths, compose_working(self.paths, ONLY_FIRST))
        write_export(self.paths, compose(self.paths, ONLY_FIRST, GROUPS))
        return self.paths.transcript_export.read_bytes()

    def test_equal_inputs_give_an_equal_file_under_output(self) -> None:
        first = self.written()

        self.assertEqual(self.written(), first)
        self.assertEqual(self.paths.transcript_export.parent, self.paths.output_dir)
        self.assertTrue(first.startswith(b'{\n  "contract_version": "1.0",'))

    def test_a_re_export_after_more_review_keeps_the_ids(self) -> None:
        before = json.loads(self.written())
        after = json.loads(self.written(self.decided((2, "corrected", "Grauwasser"))))

        ids = [[p["id"] for p in d["passages"]] for d in (before, after)]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(after["passages"][1]["text"], "Grauwasser")

    def test_the_ids_do_not_depend_on_the_previous_file(self) -> None:
        first = self.written()
        self.paths.transcript_export.write_bytes(b"not json")

        self.assertEqual(self.written(), first)
        self.paths.transcript_export.unlink()
        self.assertEqual(self.written(), first)

    def test_names_and_text_stay_readable(self) -> None:
        self.written(self.decided((2, "corrected", "Grauwasser")))
        data = json.loads(self.written(self.decided((2, "corrected", "Grüne Au"))))

        self.assertIn("Grüne Au", self.paths.transcript_export.read_text("utf-8"))
        self.assertEqual(validate(data), ())

    def test_a_group_without_id_is_refused(self) -> None:
        with self.assertRaisesRegex(
            ExportError, "narrata.groups has no group id for beispielgruppe"
        ):
            compose(self.paths, ONLY_FIRST, {})

    def test_an_outdated_working_version_is_refused(self) -> None:
        write_working(self.paths, compose_working(self.paths, ONLY_FIRST))
        write_decisions(self.paths, self.decided((2, "confirmed", None)))

        with self.assertRaisesRegex(WorkingError, "outdated; run transcript working"):
            compose(self.paths, ONLY_FIRST, GROUPS)

    def test_a_violation_writes_nothing_and_quotes_no_value(self) -> None:
        write_working(self.paths, compose_working(self.paths, ONLY_FIRST))
        document = compose(self.paths, ONLY_FIRST, GROUPS)
        document["passages"][0]["review_status"] = "Grauwasser"

        with self.assertRaises(ExportError) as raised:
            write_export(self.paths, document)

        message = str(raised.exception)
        self.assertIn("not written, 1 contract violation(s)", message)
        self.assertIn("/passages/0/review_status", message)
        self.assertNotIn("Grauwasser", message)
        self.assertFalse(self.paths.transcript_export.exists())


class MappingTest(unittest.TestCase):
    def test_every_settling_status_has_a_contract_status(self) -> None:
        self.assertEqual(set(_REVIEW_STATUS), set(SETTLED))


class ConfigHashTest(unittest.TestCase):
    def hashed(self, settings: dict[str, Any]) -> str:
        used = Used({"backend_id": "fake", "model": "fake", "settings": settings}, (1,))
        pipeline = Pipeline("0", (used,), (), (), "snapshot", "1.0")
        return _pipeline(pipeline, "snapshot")["config_hash"]

    def test_a_level_filter_changes_the_hash(self) -> None:
        """The contract has no field for the filter; the hash tells runs apart."""
        entry = {"chain": "loudnorm=I=-16:TP=-1.5:LRA=11", "ffmpeg": "6.1.1"}
        plain = {"beam_size": 5}

        filtered = self.hashed({**plain, "level_filter": entry})

        self.assertNotEqual(filtered, self.hashed(plain))
        self.assertEqual(filtered, self.hashed({"level_filter": entry, **plain}))


if __name__ == "__main__":
    unittest.main()
