"""Agent tests with a fake LLM and fake tools: no API key or database needed."""
from types import SimpleNamespace as NS

from src.agent import Agent
from src.tools.sql_tool import validate_sql


# ---------------------------------------------------------------- SQL guard
def test_validate_sql_allows_selects():
    assert validate_sql("SELECT * FROM v_period_returns ORDER BY return_1y DESC") is None
    assert validate_sql("with x as (select 1) select * from x;") is None
    assert validate_sql("select * from companies where name = 'Update Inc'") is None  # word inside string


def test_validate_sql_blocks_writes():
    assert "Only SELECT" in validate_sql("DELETE FROM companies")
    assert "one statement" in validate_sql("select 1; drop table companies")
    assert "DROP" in validate_sql("with x as (select 1) select * from x where 1=1 /* */ and drop")
    assert "PG_SLEEP" in validate_sql("select pg_sleep(100)")
    assert "Only SELECT" in validate_sql("-- comment\nupdate companies set name='x'")


# ---------------------------------------------------------------- agent loop
class FakeAnthropic:
    """Replays scripted responses: each item is a list of ('text', str) or ('tool', name, input)."""
    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        blocks = []
        for i, item in enumerate(self.script.pop(0)):
            if item[0] == "text":
                blocks.append(NS(type="text", text=item[1]))
            else:
                blocks.append(NS(type="tool_use", id=f"t{len(self.calls)}_{i}", name=item[1], input=item[2]))
        return NS(content=blocks)


def _agent(script, sql_result=None):
    a = Agent(provider="anthropic", model="test", client=FakeAnthropic(script))
    a.run_sql = lambda sql, max_rows=200: sql_result or {"columns": ["ticker", "r"], "rows": [["NVDA", 0.5]],
                                           "row_count": 1, "truncated": False}
    return a


def test_sql_then_answer():
    a = _agent([[("tool", "run_sql", {"sql": "select 1"})], [("text", "NVDA returned 50.0%.")]])
    res = a.ask("best stock?")
    assert res.answer == "NVDA returned 50.0%."
    assert [s["tool"] for s in res.steps] == ["run_sql"]
    # the tool result was sent back to the model
    last_user = a.client.calls[1]["messages"][-1]["content"][0]
    assert last_user["type"] == "tool_result" and "NVDA" in last_user["content"]


def test_chart_checks_columns():
    a = _agent([[("tool", "make_chart", {"sql": "select 1", "x": "trade_date", "y": "r", "kind": "line", "title": "t"})],
                [("text", "done")]])
    res = a.ask("chart")
    assert res.charts == []
    assert "not in query result" in res.steps[0]["output"]["error"]


def test_chart_added():
    a = _agent([[("tool", "make_chart", {"sql": "select 1", "x": "ticker", "y": "r", "kind": "bar", "title": "t"})],
                [("text", "done")]])
    res = a.ask("chart")
    assert len(res.charts) == 1 and res.charts[0]["rows"] == [["NVDA", 0.5]]


def test_step_limit_stops_loop():
    looping = [[("tool", "run_sql", {"sql": "select 1"})]] * 8 + [[("text", "partial answer")]]
    a = _agent(looping)
    res = a.ask("loop")
    assert len(res.steps) == 8
    assert "tools" not in a.client.calls[-1]  # last call is forced to answer without tools
    assert res.answer == "partial answer"



def test_only_sql_and_chart_tools_offered():
    a = _agent([[("text", "hi")]])
    a.ask("hello")
    assert [t["name"] for t in a.client.calls[0]["tools"]] == ["run_sql", "make_chart"]


def test_unknown_tool_returns_error():
    a = _agent([[("tool", "search_filings", {"query": "risks"})], [("text", "Only numbers here.")]])
    res = a.ask("tesla risks")
    tool_result = a.client.calls[1]["messages"][-1]["content"][0]
    assert tool_result["is_error"] and "Unknown tool" in tool_result["content"]
    assert res.answer == "Only numbers here."


def test_chart_gets_bigger_row_limit():
    a = _agent([[("tool", "make_chart", {"sql": "select 1", "x": "ticker", "y": "r", "kind": "line", "title": "t"})],
                [("text", "done")]])
    seen = []
    a.run_sql = lambda sql, max_rows=200: seen.append(max_rows) or {
        "columns": ["ticker", "r"], "rows": [["NVDA", 0.5]], "row_count": 1, "truncated": False}
    a.ask("chart")
    assert seen == [2000]


def test_history_text_lists_tools():
    a = _agent([[("tool", "run_sql", {"sql": "select 1", "purpose": "rank returns"}),
                 ("tool", "make_chart", {"sql": "select 1", "x": "ticker", "y": "r", "kind": "bar", "title": "Returns"})],
                [("text", "V led.")]])
    text = a.ask("best?").history_text()
    assert text.startswith("V led.")
    assert "run_sql: rank returns" in text and "make_chart: Returns (chart shown to the user)" in text
