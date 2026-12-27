"""Offline unit tests for Cutaway rhythm planning, licensing gates, SearchPro ranking, and jianying-editing-suite bridge."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

import pysubs2

from cutaway import (
    RhythmConfig,
    UPSTREAM_SUITE_URL,
    build_plan,
    draft,
    load_cues,
    plan_slots,
    resolve_jianying_suite,
    run,
    window,
)
from search import clean_text, obtain, rank_pages, select


class RhythmTests(unittest.TestCase):
    def test_intro_guard_blocks_early_cuts(self) -> None:
        self.assertIsNone(window(0, 3500, 24000, []))
        self.assertEqual(window(0, 9000, 24000, []), (3000, 8000))

    def test_offset_and_min_gap_enforced(self) -> None:
        self.assertEqual(window(7000, 14000, 24000, [{"start": 3000, "end": 7000}]), (8500, 13500))
        self.assertEqual(window(10000, 14000, 24000, [{"start": 3000, "end": 7000}]), (10150, 14000))

    def test_coverage_budget_cap(self) -> None:
        self.assertIsNone(window(9000, 14000, 14000, [{"start": 3000, "end": 9000}]))

    def test_custom_rhythm_config(self) -> None:
        cfg = RhythmConfig(intro_ms=2000, gap_ms=1000, max_shot_ms=4000, max_coverage=0.6)
        self.assertEqual(window(0, 7000, 20000, [], cfg), (2000, 6000))

    def test_plan_slots_on_repo_example(self) -> None:
        repo = Path(__file__).resolve().parent
        cues = load_cues(repo / "example.srt")
        shots = json.loads((repo / "shots.json").read_text(encoding="utf-8-sig"))
        planned = plan_slots(cues, cues[-1].end, mapping=shots)
        self.assertEqual([item["cue"] for item in planned], [2, 4, 6])
        self.assertTrue(all(item["start"] >= 3000 for item in planned))
        for prev, curr in zip(planned, planned[1:]):
            self.assertGreaterEqual(curr["start"] - prev["end"], 1500)

    def test_dry_run_outputs_valid_json_without_network(self) -> None:
        repo = Path(__file__).resolve().parent
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = run(
                repo / "example.srt",
                repo / "nonexistent-dry-run-dir",
                shots=repo / "shots.json",
                dry_run=True,
            )
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["mode"], "dry-run")
        self.assertEqual(payload["plan_schema_version"], 2)
        self.assertEqual(payload["upstream_suite"], UPSTREAM_SUITE_URL)
        self.assertEqual(payload["planned_shots"], 3)
        self.assertLessEqual(payload["coverage_percent"], 55.0)

    def test_overlapping_srt_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_srt = Path(tmp) / "overlap.srt"
            sub = pysubs2.SSAFile()
            sub.append(pysubs2.SSAEvent(start=0, end=4000, text="Line 1"))
            sub.append(pysubs2.SSAEvent(start=3500, end=6000, text="Line 2"))
            sub.save(str(bad_srt))
            with self.assertRaisesRegex(ValueError, "non-overlapping"):
                load_cues(bad_srt)


class JianyingSuiteIntegrationTests(unittest.TestCase):
    def test_build_plan_emits_schema_v2_three_tracks(self) -> None:
        repo = Path(__file__).resolve().parent
        cues = load_cues(repo / "example.srt")
        shots = [{"start": 3650, "end": 7800, "clip": "shot-002.mp4"}]
        doc = build_plan(Path("out/main.mp4"), cues, shots, 24000)
        self.assertEqual(doc["schema_version"], 2)
        self.assertEqual(doc["upstream_suite"], UPSTREAM_SUITE_URL)
        self.assertEqual([t["type"] for t in doc["tracks"]], ["video", "video", "text"])
        self.assertEqual(doc["tracks"][0]["segments"][0]["duration_us"], 24000000)
        self.assertEqual(doc["tracks"][1]["segments"][0]["volume"], 0)
        self.assertEqual(doc["tracks"][1]["segments"][0]["start_us"], 3650000)
        self.assertEqual(len(doc["tracks"][2]["segments"]), len(cues))

    def test_missing_suite_raises_clear_upstream_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            with patch.dict(os.environ, {"JY_ASC_RUNTIME": "", "JIANYING_EDITING_SUITE_HOME": ""}):
                with patch("cutaway.Path.home", return_value=fake_home):
                    with self.assertRaisesRegex(RuntimeError, "Monica-423/jianying-editing-suite"):
                        resolve_jianying_suite(fake_home / "missing-suite")

    def test_resolve_and_bridge_draft_invokes_suite_backend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            suite = root / "jianying-editing-suite"
            backend = (
                suite
                / "third-party/jianying-draft-collab/skills/jianying-draft-collab/assets/runtime/scripts/draft_backend.py"
            )
            backend.parent.mkdir(parents=True)
            backend.write_text("# stub backend\n", encoding="utf-8")

            out = root / "out"
            out.mkdir()
            plan_file = out / "plan.json"
            plan_file.write_text('{"schema_version": 2}', encoding="utf-8")

            with patch("cutaway.subprocess.run") as mock_run:
                receipt = draft(out, plan_file, jianying_suite=suite, draft_name="行星肖像", register=True)
                self.assertEqual(mock_run.call_count, 3)
                actions = [call.args[0][2] for call in mock_run.call_args_list]
                self.assertEqual(actions, ["create", "validate", "install-copy"])
                self.assertTrue(receipt["validated"])
                self.assertTrue(receipt["registered"])
                self.assertTrue((out / "draft-receipt.json").is_file())


class SearchAdmissionTests(unittest.TestCase):
    def test_rank_pages_prioritizes_entity_tokens_and_filters_hosts(self) -> None:
        pages = [
            {
                "display": {
                    "url": "https://example.com/File:Voyager_1_Jupiter_Io_Europa.jpg",
                    "title": "File:Voyager 1 Jupiter Io Europa.jpg",
                }
            },
            {
                "display": {
                    "url": "https://commons.wikimedia.org/wiki/File:Jupiter_cloud.jpg",
                    "title": "File:Jupiter cloud.jpg - Wikimedia Commons",
                }
            },
            {
                "display": {
                    "url": "https://commons.wikimedia.org/wiki/File:Voyager_1_Jupiter_Io_Europa.jpg",
                    "title": "File:Voyager 1 Jupiter Io Europa.jpg - Wikimedia Commons",
                }
            },
            {
                "display": {
                    "url": "https://commons.wikimedia.org/wiki/File:Jupiter.svg",
                    "title": "File:Jupiter.svg - Wikimedia Commons",
                }
            },
        ]
        ranked = rank_pages("Voyager 1 Jupiter Io Europa", pages)
        self.assertEqual(len(ranked), 2)
        self.assertEqual(ranked[0][1], "Voyager 1 Jupiter Io Europa.jpg")

    @patch("search.requests.get")
    def test_license_rejects_non_pd_or_cc0(self, mock_get: MagicMock) -> None:
        mock_get.return_value.json.return_value = {
            "query": {
                "pages": {
                    "1": {
                        "imageinfo": [
                            {"extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}}}
                        ]
                    }
                }
            }
        }
        with self.assertRaisesRegex(ValueError, "license"):
            obtain("test.jpg", Path("."))
        mock_get.assert_called_once()

    @patch("search.requests.get")
    def test_domain_and_size_guard(self, mock_get: MagicMock) -> None:
        mock_get.return_value.json.return_value = {
            "query": {
                "pages": {
                    "1": {
                        "imageinfo": [
                            {
                                "url": "https://evil.example.org/a.jpg",
                                "size": 1024,
                                "extmetadata": {"LicenseShortName": {"value": "Public domain"}},
                            }
                        ]
                    }
                }
            }
        }
        with self.assertRaisesRegex(ValueError, "size or domain"):
            obtain("a.jpg", Path("."))

    @patch("search.requests.get")
    def test_obtain_downloads_and_hashes_public_domain(self, mock_get: MagicMock) -> None:
        body = b"fake-jpeg-bytes-for-unit-test"
        meta_resp = MagicMock()
        meta_resp.json.return_value = {
            "query": {
                "pages": {
                    "1": {
                        "imageinfo": [
                            {
                                "url": "https://upload.wikimedia.org/wikipedia/commons/a/ab/Mars.jpg",
                                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Mars.jpg",
                                "size": len(body),
                                "extmetadata": {
                                    "LicenseShortName": {"value": "Public domain"},
                                    "Artist": {"value": "<a href='x'>NASA/USGS</a>"},
                                },
                            }
                        ]
                    }
                }
            }
        }
        dl_resp = MagicMock()
        dl_resp.status_code = 200
        dl_resp.iter_content.return_value = [body]
        dl_resp.__enter__.return_value = dl_resp
        dl_resp.__exit__.return_value = False
        mock_get.side_effect = [meta_resp, dl_resp]

        with tempfile.TemporaryDirectory() as tmp:
            item = obtain("Mars.jpg", Path(tmp))
            self.assertEqual(item["license"], "Public domain")
            self.assertEqual(item["artist"], "NASA/USGS")
            self.assertTrue((Path(tmp) / item["file"]).exists())

    @patch("search.discover", return_value=[(9, "foo.jpg", "https://commons.wikimedia.org/wiki/File:foo.jpg")])
    @patch("search.obtain", return_value={"sha256": "used-hash", "name": "foo.jpg"})
    def test_dedup_records_audit_skip(self, _mock_obtain: MagicMock, _mock_discover: MagicMock) -> None:
        skipped: list[list[str]] = []
        self.assertIsNone(select("foo", Path("."), {"used-hash"}, skipped))
        self.assertEqual(skipped, [["foo.jpg", "duplicate sha256"]])

    def test_clean_text_strips_html(self) -> None:
        self.assertEqual(clean_text("<b>NASA</b> &amp; <i>JPL</i>"), "NASA & JPL")


if __name__ == "__main__":
    unittest.main()
