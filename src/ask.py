"""Ask one question from the terminal:  python -m src.ask "Which stock had the best 1-year return?" """
import sys

from src.agent import Agent


def main():
    if len(sys.argv) < 2:
        print('Usage: python -m src.ask "your question"')
        sys.exit(1)
    res = Agent().ask(" ".join(sys.argv[1:]))
    print("\n" + res.answer + "\n")
    for i, s in enumerate(res.steps, 1):
        inp = s["input"]
        detail = inp.get("sql", "")
        status = "ERROR: " + s["output"]["error"] if "error" in s["output"] else "ok"
        print(f"--- step {i}: {s['tool']} ({status})\n{detail}\n")


if __name__ == "__main__":
    main()
