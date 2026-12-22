from pathlib import Path

import pytest

from fabric_framework.cli import main

EXAMPLES = str(Path(__file__).parents[2] / "examples")
DAY1 = str(Path(EXAMPLES) / "data" / "customer_day1.csv")


def test_validate_passes_for_examples(capsys):
    assert main(["--config", EXAMPLES, "validate"]) == 0
    assert "1 entities valid" in capsys.readouterr().out


def test_validate_fails_for_bad_config(tmp_path, capsys):
    (tmp_path / "entities").mkdir()
    (tmp_path / "entities" / "bad.yml").write_text("entity: crm.customer\n")
    assert main(["--config", str(tmp_path), "validate"]) == 1
    assert "business_key: Field required" in capsys.readouterr().err


def test_plan_shows_the_steps(capsys):
    assert main(["--config", EXAMPLES, "plan"]) == 0
    assert "merge on customer_id" in capsys.readouterr().out


def land(lake, entity="crm.customer", file=DAY1, when="2026-12-01T18:00:00Z"):
    args = ["land", entity, file, "--extract-ts", when, "--lake", str(lake)]
    return main(["--config", EXAMPLES, *args])


def test_land_twice_gives_one_batch(tmp_path):
    assert land(tmp_path) == 0
    assert land(tmp_path) == 0
    assert len(list(tmp_path.rglob("_SUCCESS"))) == 1


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"entity": "crm.nope"}, "unknown entity"),
        ({"file": "nope.csv"}, "file not found"),
        ({"when": "2026-12-01T18:00:00"}, "needs a time zone"),
    ],
)
def test_land_rejects_mistakes(tmp_path, capsys, change, message):
    assert land(tmp_path, **change) == 1
    assert message in capsys.readouterr().err
