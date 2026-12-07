"""DAG structure test. Runs only where Airflow is installed (skipped in the chatbot's .venv)."""
import os

import pytest

pytest.importorskip("airflow")


def test_dag_loads_and_has_expected_shape():
    from airflow.models.dagbag import DagBag
    bag = DagBag(dag_folder=os.path.join(os.path.dirname(__file__), "..", "dags"))
    assert not bag.import_errors, bag.import_errors
    dag = bag.get_dag("stock_daily_refresh")
    deps = {t.task_id: set(t.downstream_task_ids) for t in dag.tasks}
    assert deps == {
        "load_companies": {"load_prices", "load_financials"},
        "load_prices": {"quality_checks"},
        "load_financials": {"quality_checks"},
        "quality_checks": set(),
    }
    assert dag.get_task("quality_checks").retries == 0
    assert not dag.catchup
