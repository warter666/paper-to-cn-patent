import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "validate_review_cycle", ROOT / "scripts" / "validate_review_cycle.py"
)
VALIDATOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = VALIDATOR
SPEC.loader.exec_module(VALIDATOR)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def make_pass_round(work: Path, checkpoint: str) -> dict:
    folder = work / "reviews" / checkpoint / "round-01"
    folder.mkdir(parents=True, exist_ok=True)
    draft = folder / "draft.txt"
    draft.write_text(f"{checkpoint} draft\n", encoding="utf-8")
    review = folder / "review.json"
    write_json(
        review,
        {"checkpoint": checkpoint, "round": 1, "verdict": "pass", "findings": []},
    )
    return {
        "round": 1,
        "draft": draft.relative_to(work).as_posix(),
        "draft_sha256": hashlib.sha256(draft.read_bytes()).hexdigest(),
        "review": review.relative_to(work).as_posix(),
        "verdict": "pass",
    }


def valid_cycle(work: Path) -> dict:
    return {
        "schema_version": "1.0",
        "task_mode": "full-draft",
        "mode": "multi-agent",
        "status": "passed",
        "writer_agent": "parent-writer",
        "reviewer_agent": "child-source-reviewer",
        "checkpoints": [
            {"name": "claims", "max_rounds": 3, "rounds": [make_pass_round(work, "claims")]},
            {
                "name": "full-draft",
                "max_rounds": 3,
                "rounds": [make_pass_round(work, "full-draft")],
            },
        ],
    }


class ReviewCycleValidationTests(unittest.TestCase):
    def test_valid_cycle_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            cycle_path = work / "review-cycle.json"
            data = valid_cycle(work)
            write_json(cycle_path, data)
            self.assertEqual([], VALIDATOR.validate(data, cycle_path))

    def test_same_agent_fails_independence(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            cycle_path = work / "review-cycle.json"
            data = valid_cycle(work)
            data["reviewer_agent"] = data["writer_agent"]
            codes = {item.code for item in VALIDATOR.validate(data, cycle_path)}
            self.assertIn("AGENT_SEPARATION", codes)

    def test_false_pass_with_major_finding_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            cycle_path = work / "review-cycle.json"
            data = valid_cycle(work)
            item = data["checkpoints"][0]["rounds"][0]
            review_path = work / item["review"]
            write_json(
                review_path,
                {
                    "checkpoint": "claims",
                    "round": 1,
                    "verdict": "pass",
                    "findings": [
                        {
                            "id": "R1-F001",
                            "severity": "major",
                            "category": "semantic-drift",
                            "draft_locator": "权利要求1",
                            "source_ids_checked": ["P001"],
                            "explanation": "改变了原文关系。",
                            "required_action": "恢复原文关系。",
                        }
                    ],
                },
            )
            codes = {item.code for item in VALIDATOR.validate(data, cycle_path)}
            self.assertIn("FALSE_PASS", codes)

    def test_changed_snapshot_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            cycle_path = work / "review-cycle.json"
            data = valid_cycle(work)
            draft_path = work / data["checkpoints"][0]["rounds"][0]["draft"]
            draft_path.write_text("changed\n", encoding="utf-8")
            codes = {item.code for item in VALIDATOR.validate(data, cycle_path)}
            self.assertIn("DRAFT_CHANGED", codes)


if __name__ == "__main__":
    unittest.main()
