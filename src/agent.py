"""Text-to-SQL agent. Works with Claude (Anthropic) or OpenAI, chosen by LLM_PROVIDER in .env.

Flow: question -> the model writes SQL (run_sql) or asks for a chart (make_chart) -> we run it ->
the result goes back to the model -> repeat until it answers (max MAX_STEPS tool calls).
"""
import json
import os
from dataclasses import dataclass, field
from datetime import date

from src import config  # noqa: F401  (loads .env)
from src.tools.sql_tool import CHART_MAX_ROWS, SCHEMA_DOC, run_sql

MAX_STEPS = 8
ROWS_TO_MODEL = 50  # the UI gets all rows; the model only needs a sample

SYSTEM_PROMPT = f"""You are a stock research assistant for 10 large US public companies.
Today is {date.today().isoformat()}.

You answer ONLY from a PostgreSQL database of prices, returns, risk metrics and reported financials,
using the run_sql tool. You cannot read annual reports or news: if asked about a company's strategy,
products, risks or news, say this assistant only covers the numbers in the database.

DATABASE
{SCHEMA_DOC}

RULES
- Every number and fact must come from tool results, never from memory or general knowledge.
  If a query fails, read the error, fix the SQL and retry.
- Prefer the v_* views. Always ORDER BY and keep results small.
- Show returns, margins and growth as percentages with 1 decimal (0.153 -> 15.3%). Write large dollar
  amounts as $391.0B or $12.4M.
- For price-based answers, say the "as of" date of the data.
- Use make_chart when a trend or comparison is easier to see than to read (time series, rankings).
- You do NOT give investment advice or price predictions. If asked whether to buy/sell/hold or where a
  price is going, say so briefly and offer the relevant historical data instead.
- If the data can't answer the question (other companies, data older than ~2 years, intraday), say so.
- Be concise: lead with the answer, then the key numbers.
- Answer only the latest question. Earlier answers in the conversation already had their tools run (each
  ends with a note listing them); do not re-check, redo or "correct" an earlier answer unless the user asks.
"""

TOOLS = [
    {
        "name": "run_sql",
        "description": "Run one read-only PostgreSQL SELECT query against the stock database. "
                       "Returns columns and rows (max 200).",
        "parameters": {
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "A single SELECT (or WITH ... SELECT) query."},
                "purpose": {"type": "string", "description": "One short line: what this query answers."},
            },
            "required": ["sql"],
        },
    },
    {
        "name": "make_chart",
        "description": "Draw a chart for the user from a SELECT query. The query result must contain the x "
                       "column, the y column and optionally a series column (e.g. ticker) for multiple lines. "
                       f"Up to {CHART_MAX_ROWS} rows are plotted, so daily data for several tickers is fine.",
        "parameters": {
            "type": "object",
            "properties": {
                "sql": {"type": "string"},
                "x": {"type": "string", "description": "Column for the x axis, e.g. trade_date."},
                "y": {"type": "string", "description": "Column for the y axis, e.g. adj_close."},
                "series": {"type": "string", "description": "Optional column that splits lines/bars."},
                "kind": {"type": "string", "enum": ["line", "bar"]},
                "title": {"type": "string"},
            },
            "required": ["sql", "x", "y", "kind", "title"],
        },
    },
]


def _require_key(name: str):
    if not os.getenv(name, "").strip():
        raise RuntimeError(f"{name} is empty. Add your API key to the .env file.")


@dataclass
class AgentResult:
    answer: str = ""
    steps: list = field(default_factory=list)   # [{tool, input, output}] for the "How I answered" panel
    charts: list = field(default_factory=list)

    def history_text(self) -> str:
        """The answer plus a short note of the tools it used, for the next turn's conversation history.
        Without the note the model can't tell that a chart was really drawn and may 'correct' itself."""
        if not self.steps:
            return self.answer
        used = []
        for s in self.steps:
            label = s["input"].get("purpose") or s["input"].get("title") or ""
            failed = " (failed)" if "error" in s["output"] else ""
            shown = " (chart shown to the user)" if s["tool"] == "make_chart" and not failed else ""
            used.append(f"{s['tool']}{': ' + label if label else ''}{shown}{failed}")
        return f"{self.answer}\n\n[Tools used for this answer: {'; '.join(used)}]"


class Agent:
    def __init__(self, provider: str | None = None, model: str | None = None, client=None):
        self.provider = (provider or os.getenv("LLM_PROVIDER") or "anthropic").lower()
        if self.provider == "anthropic":
            self.model = model or os.getenv("LLM_MODEL") or "claude-sonnet-5-5"
            if client is None:
                _require_key("ANTHROPIC_API_KEY")
                import anthropic
                client = anthropic.Anthropic()
        elif self.provider == "openai":
            self.model = model or os.getenv("LLM_MODEL") or "gpt-5-mini"
            if client is None:
                _require_key("OPENAI_API_KEY")
                import openai
                client = openai.OpenAI()
        else:
            raise ValueError("LLM_PROVIDER must be 'anthropic' or 'openai'")
        self.client = client
        self.run_sql = run_sql  # replaceable in tests, so they run without a database

    # ---------------------------------------------------------------- tools
    def _run_tool(self, name: str, args: dict, result: AgentResult) -> dict:
        if name == "run_sql":
            out = self.run_sql(args.get("sql", ""))
            result.steps.append({"tool": name, "input": args, "output": out})
            if "rows" in out and len(out["rows"]) > ROWS_TO_MODEL:
                return {**out, "rows": out["rows"][:ROWS_TO_MODEL],
                        "note": f"Showing first {ROWS_TO_MODEL} of {out['row_count']} rows."}
            return out

        if name == "make_chart":
            out = self.run_sql(args.get("sql", ""), max_rows=CHART_MAX_ROWS)
            if "error" in out:
                result.steps.append({"tool": name, "input": args, "output": out})
                return out
            missing = [c for c in (args.get("x"), args.get("y"), args.get("series")) if c and c not in out["columns"]]
            if missing:
                err = {"error": f"Columns {missing} not in query result {out['columns']}."}
                result.steps.append({"tool": name, "input": args, "output": err})
                return err
            result.charts.append({**args, "columns": out["columns"], "rows": out["rows"]})
            result.steps.append({"tool": name, "input": args, "output": {"row_count": out["row_count"]}})
            return {"ok": True, "row_count": out["row_count"], "note": "Chart shown to the user."}

        return {"error": f"Unknown tool {name}"}

    # ---------------------------------------------------------------- main loop
    def ask(self, question: str, history: list | None = None) -> AgentResult:
        """history: previous turns as [{'role': 'user'|'assistant', 'content': str}]."""
        result = AgentResult()
        msgs = [dict(m) for m in (history or [])] + [{"role": "user", "content": question}]
        step = self._step_anthropic if self.provider == "anthropic" else self._step_openai
        if self.provider == "openai":
            msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + msgs

        for _ in range(MAX_STEPS + 1):
            done = step(msgs, result, allow_tools=len(result.steps) < MAX_STEPS)
            if done:
                return result
        result.answer = result.answer or "I couldn't finish this within the step limit. Try a narrower question."
        return result

    def _step_anthropic(self, msgs, result, allow_tools) -> bool:
        kwargs = dict(model=self.model, max_tokens=2000, system=SYSTEM_PROMPT, messages=msgs)
        if allow_tools:
            kwargs["tools"] = [{"name": t["name"], "description": t["description"],
                                "input_schema": t["parameters"]} for t in TOOLS]
        resp = self.client.messages.create(**kwargs)
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [b for b in resp.content if b.type == "tool_use"]
        if not calls:
            result.answer = text
            return True
        msgs.append({"role": "assistant", "content": resp.content})
        tool_results = []
        for c in calls:
            out = self._run_tool(c.name, c.input, result)
            tool_results.append({"type": "tool_result", "tool_use_id": c.id,
                                 "content": json.dumps(out, default=str), "is_error": "error" in out})
        msgs.append({"role": "user", "content": tool_results})
        return False

    def _step_openai(self, msgs, result, allow_tools) -> bool:
        kwargs = dict(model=self.model, messages=msgs)
        if allow_tools:
            kwargs["tools"] = [{"type": "function", "function": t} for t in TOOLS]
        msg = self.client.chat.completions.create(**kwargs).choices[0].message
        if not msg.tool_calls:
            result.answer = msg.content or ""
            return True
        msgs.append(msg.model_dump(exclude_none=True))
        for c in msg.tool_calls:
            try:
                args = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            out = self._run_tool(c.function.name, args, result)
            msgs.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(out, default=str)})
        return False
