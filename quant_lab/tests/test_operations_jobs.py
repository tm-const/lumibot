"""Worker ownership, priority, pause and durable scheduling integration."""

import pytest

from quant_lab.terminal.storage import TerminalStore

pytest_plugins = ["quant_lab.tests.test_terminal"]


def test_exclusive_worker_start_cannot_interrupt_active_owner(tmp_path):
    from quant_lab.terminal.jobs import JobRunner
    from quant_lab.tests.test_operations import config

    store = TerminalStore(tmp_path)
    first, second = JobRunner(store, config(tmp_path)), JobRunner(store, config(tmp_path))
    first.start()
    try:
        with pytest.raises(RuntimeError, match="another process"):
            second.start()
        second.close()
        with store.connection() as db:
            assert db.execute("SELECT instance FROM worker_health").fetchone() == (first.instance,)
    finally:
        first.close()


def test_schedule_claim_is_durable_and_missed_ticks_do_not_catch_up(terminal):
    from datetime import timedelta

    from quant_lab.operations.scheduling import ScheduleInput, create_schedule, tick
    from quant_lab.terminal.quantitative import research_templates
    from quant_lab.terminal.storage import utcnow

    app, _ = terminal
    store = app.state.store
    user = {"user_id": "admin", "role": "admin"}
    data = store.dataset(store.datasets(user)[0]["id"], user)
    body = research_templates(data, "DEMO")["features"].model_dump(mode="json")
    spec = ScheduleInput(
        title="Synthetic daily task", request=body, wall_time="09:30", enabled=True
    )
    now = utcnow()
    key = create_schedule(store, user, spec, now=now)
    with store.connection() as db:
        db.execute("UPDATE research_schedules SET next_at=? WHERE id=?", (now.isoformat(), key))
    tick(store, app.state.config, now=now)
    tick(store, app.state.config, now=now)
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1
        assert db.execute("SELECT status FROM schedule_runs").fetchall() == [("enqueued",)]
    late = create_schedule(store, user, spec, now=now)
    with store.connection() as db:
        db.execute(
            "UPDATE research_schedules SET next_at=? WHERE id=?",
            ((now - timedelta(minutes=10)).isoformat(), late),
        )
    tick(store, app.state.config, now=now)
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1
        assert db.execute(
            "SELECT status FROM schedule_runs WHERE schedule_id=?", (late,)
        ).fetchone() == ("missed",)


def test_priority_selects_admin_job_and_pause_survives_reopen(terminal):
    from fastapi import HTTPException

    from quant_lab.terminal.jobs import create_job
    from quant_lab.terminal.schemas import MonteCarloJob

    app, _ = terminal
    store = app.state.store
    user = {"user_id": "admin", "role": "admin"}
    request = MonteCarloJob.model_validate(
        {
            "operation": "monte_carlo",
            "observations": [0.01, -0.02, 0.03],
            "config": {
                "seed": 1,
                "simulations": 10,
                "horizon": 3,
                "block_size": 1,
                "starting_capital": 1000,
                "capital_floor": 900,
            },
        }
    )
    low = create_job(store, app.state.config, user, request, "priority-low-key")
    high = create_job(store, app.state.config, user, request, "priority-high-key", priority=5)
    assert app.state.runner.run_one()
    assert store.job(high["id"], user)["status"] == "succeeded"
    assert store.job(low["id"], user)["status"] == "queued"
    with pytest.raises(HTTPException) as error:
        create_job(
            store,
            app.state.config,
            {"user_id": "researcher", "role": "researcher"},
            request,
            "forbidden-priority",
            priority=1,
        )
    assert error.value.status_code == 403
    with store.connection() as db:
        db.execute("UPDATE operation_settings SET value='true' WHERE name='research_paused'")
    assert not app.state.runner.run_one()
    reopened = TerminalStore(store.directory)
    with reopened.connection() as db:
        assert db.execute(
            "SELECT value FROM operation_settings WHERE name='research_paused'"
        ).fetchone() == ("true",)
