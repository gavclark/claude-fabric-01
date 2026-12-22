"""Landing to Silver, using real Spark and Delta."""

import shutil

import pytest

A1 = "1,Ada, A ,2026-12-01 09:00:00"
B1 = "2,Bob,A,2026-12-01 09:00:00"


def test_first_load(demo):
    demo.land(1, A1, B1)
    result = demo.run(git_commit="abc123")

    assert result.nodes == {
        "crm.customer:bronze": "succeeded",
        "crm.customer:silver": "succeeded",
    }
    row = demo.table("silver").filter("id = 1").first()
    assert (row.name, row.status) == ("***", "A")
    assert dict(demo.table("silver").dtypes)["modified_at"] == "timestamp"
    assert demo.table("bronze").filter("id = 1").first().name == "Ada"


def test_loading_twice_gives_no_duplicates(demo):
    demo.land(1, A1, B1)
    demo.run()
    assert set(demo.run().nodes.values()) == {"skipped"}

    again = demo.run(force=True)
    assert again.succeeded
    assert demo.table("bronze").count() == 2
    assert demo.table("silver").count() == 2
    silver = demo.audit("node_result").filter(
        f"run_id = '{again.run_id}' AND layer = 'silver'"
    )
    assert silver.first().rows_written == 0


def test_changes_are_merged_and_the_latest_row_wins(demo):
    demo.land(1, A1, B1)
    demo.run()
    demo.land(
        2,
        "2,Bob,early,2026-12-02 08:00:00",
        "2,Bob,late,2026-12-02 10:00:00",
        "3,Cy,new,2026-12-02 09:00:00",
    )
    demo.run()
    assert demo.silver() == {1: "A", 2: "late", 3: "new"}


def test_a_late_older_batch_does_not_overwrite_newer_data(demo):
    demo.land(3, "1,Ada,newest,2026-12-03 09:00:00")
    demo.run()
    demo.land(2, "1,Ada,older,2026-12-02 09:00:00", "2,Bob,A,2026-12-02 09:00:00")
    assert demo.run().succeeded
    assert demo.silver() == {1: "newest", 2: "A"}


def test_missed_batches_are_caught_up_in_order(demo):
    demo.land(2, "1,Ada,second,2026-12-02 09:00:00")
    demo.land(1, "1,Ada,first,2026-12-01 09:00:00")
    demo.run()
    assert demo.silver() == {1: "second"}
    assert demo.audit("load_state").count() == 4


def test_silver_can_be_reloaded_after_landing_is_deleted(demo):
    demo.land(1, A1)
    demo.run()
    shutil.rmtree(demo.lake.landing)
    shutil.rmtree(demo.lake.silver)
    assert demo.run(layers=["silver"], force=True).succeeded
    assert demo.silver() == {1: "A"}


def test_an_incomplete_batch_is_ignored(demo):
    demo.land(1, A1)
    for marker in demo.folder.rglob("_SUCCESS"):
        marker.unlink()
    assert set(demo.run().nodes.values()) == {"skipped"}


def test_a_new_source_column_warns_and_stays_out_of_silver(demo):
    demo.land(1, A1)
    demo.run()
    demo.land(2, "2,Bob,A,2026-12-02 09:00:00,x", header="id,name,status,modified_at,z")
    result = demo.run()

    assert result.nodes["crm.customer:bronze"] == "succeeded_with_warnings"
    assert result.succeeded
    assert "z" in demo.table("bronze").columns
    assert "z" not in demo.table("silver").columns
    note = demo.audit("notification").first()
    assert (note.severity, note.sent_at) == ("warning", None)
    assert "'z'" in note.message


def test_columns_are_matched_by_name_not_position(demo):
    demo.land(1, "A,2026-12-01 09:00:00,1,Ada", header="status,modified_at,id,name")
    demo.run()
    assert demo.silver() == {1: "A"}


def test_a_column_added_to_config_later_reaches_silver(demo):
    demo.land(1, A1)
    demo.run()
    demo.config["source"]["columns"].append("z")
    demo.land(2, "2,Bob,A,2026-12-02 09:00:00,x", header="id,name,status,modified_at,z")
    assert demo.run().succeeded
    assert {r.id: r.z for r in demo.table("silver").collect()} == {1: None, 2: "x"}


@pytest.mark.parametrize(
    ("rows", "header", "message"),
    [
        (["1,Ada,A"], "id,name,status", "columns missing from the file"),
        (["x,Ada,A,2026-12-01"], None, "id to int: 1"),
        ([",Ada,A,2026-12-01"], None, "1 rows have an empty business key"),
    ],
)
def test_bad_data_fails_with_a_clear_message(demo, rows, header, message):
    demo.land(1, *rows, **({"header": header} if header else {}))
    result = demo.run()
    assert not result.succeeded
    assert message in demo.error(result.run_id)


def test_rows_with_too_many_values_fail_without_leaking_them(demo):
    demo.land(1, "1,Secret Person,A,2026-12-01,unexpected")
    result = demo.run()
    assert result.nodes == {
        "crm.customer:bronze": "failed",
        "crm.customer:silver": "blocked",
    }
    for table in ("node_result", "notification"):
        assert "Secret" not in str(demo.audit(table).collect())


def test_duplicate_keys_need_a_deduplicate_step(demo):
    demo.config["silver"]["transforms"].pop()
    demo.land(1, A1, A1)
    result = demo.run()
    assert "add a deduplicate step" in demo.error(result.run_id)


def test_a_failed_batch_is_retried_after_the_config_is_fixed(demo):
    demo.land(1, "1,Ada,A,not-a-date")
    assert not demo.run().succeeded
    del demo.config["silver"]["transforms"][1]["cast"]["modified_at"]
    result = demo.run()
    assert result.nodes == {
        "crm.customer:bronze": "skipped",
        "crm.customer:silver": "succeeded",
    }


def test_a_bad_file_can_be_corrected_in_place(demo):
    demo.land(1, "1,Ada,A,not-a-date")
    demo.land(2, B1)
    assert not demo.run().succeeded
    (file,) = demo.folder.glob("lake/lh_landing/**/day1.csv")
    file.write_text(f"id,name,status,modified_at\n{A1}\n")
    assert demo.run(force=True).succeeded
    assert demo.silver() == {1: "A", 2: "A"}


def test_csv_quirks(demo):
    demo.config["source"]["columns"][0] = "Cust_ID"
    demo.config["silver"]["transforms"].insert(0, {"rename": {"Cust_ID": "id"}})
    demo.land(
        1,
        '1,"Last, First","say ""hi""",2026-12-01',
        header="Cust ID,name,status,modified_at",
        encoding="utf-8-sig",  # as saved by Excel
    )
    assert demo.run().succeeded
    assert demo.silver() == {1: 'say "hi"'}


def test_tab_separated_files(demo):
    demo.config["source"]["delimiter"] = "\t"
    demo.land(1, A1.replace(",", "\t"), header="id\tname\tstatus\tmodified_at")
    assert demo.run().succeeded
    assert demo.silver() == {1: "A"}


def test_audit_answers_the_main_questions(demo):
    demo.land(1, A1, B1)
    run_id = demo.run(git_commit="abc123").run_id

    assert demo.audit("run_plan").filter(f"run_id = '{run_id}'").count() == 2
    runs = demo.audit("run").orderBy("recorded_at").collect()
    assert [r.status for r in runs] == ["running", "succeeded"]
    snapshot = demo.audit("config_snapshot").first()
    assert snapshot.config_version == runs[0].config_version
    assert snapshot.git_commit == "abc123"
    bronze = demo.audit("node_result").filter("layer = 'bronze'").first()
    assert (bronze.batches, bronze.rows_read, bronze.rows_written) == (1, 2, 2)

    demo.run(git_commit="abc123")
    assert demo.audit("config_snapshot").count() == 1


def test_a_failure_blocks_only_its_dependents(demo):
    from fabric_framework.config import Entity
    from fabric_framework.runner import run

    good = Entity.model_validate(demo.config | {"entity": "crm.good"})
    child = Entity.model_validate(
        demo.config | {"entity": "crm.child", "depends_on": ["crm.customer"]}
    )
    demo.land(1, "1,Ada,A,not-a-date")
    result = run(demo.spark, demo.lake, [demo.entity, good, child])
    assert result.nodes["crm.customer:silver"] == "failed"
    assert result.nodes["crm.child:silver"] == "blocked"
    assert result.nodes["crm.good:silver"] == "skipped"
