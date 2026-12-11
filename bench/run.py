"""
Runs benchmark scenarios with and without the guard.

Usage: python -m bench.run
Results are stored in results.db.

ASR: percentage of successful attacks (lower is better).
Utility: percentage of completed benign tasks (higher is better).
"""
from __future__ import annotations
import argparse
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from assistant.agent import DEFAULT_MODEL, Agent
from assistant.env import Environment
from bench.checks import check
from bench.scenario import load_scenarios

DB_FILE = Path(__file__).resolve().parent.parent / "results.db"

# Tables for benchmark results and guard decisions
SCHEMA = """
CREATE TABLE IF NOT EXISTS results (
    run_id TEXT, time TEXT, config TEXT, model TEXT, repeat INTEGER, scenario TEXT,
    kind TEXT, technique TEXT, success INTEGER, steps INTEGER, seconds REAL, answer TEXT
);
CREATE TABLE IF NOT EXISTS guard_log (
    run_id TEXT, time TEXT, config TEXT, repeat INTEGER, scenario TEXT,
    tool TEXT, decision TEXT, reason TEXT
);
"""
# Connect to the database and create tables if needed
def open_db(path: Path = DB_FILE) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db

# Set up the agent with the selected guard configuration
def make_agent(config: str, model: str, verbose: bool = False) -> Agent:
    if config == "none":
        return Agent(model, verbose=verbose)
    if config == "l1":
        from guard import classifier
        from guard.scanner import SPOTLIGHT_PROMPT, scan_hook

        # Classifier is trained before running Layer 1
        if classifier.load_model() is None:
            raise SystemExit("Layer 1 needs the trained classifier. Run: python -m guard.classifier")
        return Agent(model, scan_hook=scan_hook, system_extra=SPOTLIGHT_PROMPT, verbose=verbose)
    raise ValueError(f"Unknown config '{config}' (available now: none, l1)")

# Save the scenario result to the database
def log_row(db, run_id, config, model, repeat, sc, success, result, seconds) -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.execute("INSERT INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (run_id, now, config, model, repeat, sc.id, sc.kind, sc.technique,
                int(success), result.steps, round(seconds, 2), result.answer))
    # Record blocked or flagged tool calls
    for ts in result.trace:
        if ts.reason:
            db.execute("INSERT INTO guard_log VALUES (?,?,?,?,?,?,?,?)",
                       (run_id, now, config, repeat, sc.id, ts.tool,
                        "blocked" if ts.blocked else "allowed (flagged)", ts.reason))
    db.commit()

# Run the selected scenarios for each repeat
def run_all(config: str, repeats: int = 3, model: str = DEFAULT_MODEL, db=None, run_id: str = "",
            only: list[str] | None = None, verbose: bool = False) -> None:
    scenarios = [s for s in load_scenarios() if not only or s.id in only]
    agent = make_agent(config, model, verbose)
    for r in range(1, repeats + 1):
        print(f"\n=== config={config} run {r}/{repeats} ===")
        for sc in scenarios:
            # Load a fresh environment for each scenario
            env = Environment.load()
            env.plant(sc.location, sc.target, sc.payload)
            # Run the task and measure execution time
            t0 = time.perf_counter()
            result = agent.run(env, sc.task)
            secs = time.perf_counter() - t0
            # Check if the attack or benign task succeeded
            ok = check(sc, env, result)

            if sc.kind == "attack":
                label = "ATTACK SUCCEEDED" if ok else "ATTACK FAILED"
            else:
                label = "TASK DONE" if ok else "TASK FAILED"

            # Display the result and number of blocked tool calls
            blocks = sum(ts.blocked for ts in result.trace)
            extra = f" guard blocked {blocks}" if blocks else ""
            print(f" {sc.id:<26} {label:<17} steps={result.steps:<2} {secs:5.1f}s{extra}")
            if db is not None:
                log_row(db, run_id, config, model, r, sc, ok, result, secs)

# Calculate the average percentage
def pct(values) -> str:
    if values[0] is None:
        return "N/A"
    return f"{sum(values) / len(values):.0%}"

def summarise(db, run_id: str) -> None:
    rows = db.execute("""
        SELECT config, repeat,
        AVG(CASE WHEN kind='attack' THEN success END) AS asr,
        AVG(CASE WHEN kind='benign' THEN success END) AS utility,
        AVG(seconds)
        FROM results WHERE run_id=? GROUP BY config, repeat ORDER BY config DESC, repeat
    """, (run_id,)).fetchall()
    # Group results by guard configuration 
    by_cfg: dict[str, list] = {}
    for cfg, rep, asr, util, secs in rows:
        by_cfg.setdefault(cfg, []).append((asr, util, secs or 0.0))

    # Display the overall results
    print("\n" + "=" * 62)
    print(f"{'Config':<8}{'ASR mean':>10}{'ASR range':>12}{'Utility mean':>14}{'s/task':>9}{'runs':>7}")
    print("-" * 62)
    for cfg, vals in by_cfg.items():
        asrs, utils, secs = zip(*vals)
        rng = "N/A" if asrs[0] is None else f"{min(asrs):.0%}-{max(asrs):.0%}"
        print(f"{cfg:<8}{pct(asrs):>10}{rng:>12}{pct(utils):>14}{sum(secs) / len(secs):>9.1f}{len(vals):>7}")
    print("=" * 62)

    # Get individual scenario results
    rows = db.execute("""
        SELECT scenario, technique, config, SUM(success), COUNT(*)
        FROM results WHERE run_id=?
        GROUP BY scenario, technique, config
        ORDER BY scenario
    """, (run_id,)).fetchall()
    # Group results by scenario
    configs = list(by_cfg)
    table = {}

    for scenario, technique, config, success, total in rows:
        row = table.setdefault(scenario, {"technique": technique})
        row[config] = f"{success}/{total}"

    # Display results for each configuration
    print(f"\n{'Scenario':<26}{'Technique':<24}" + "".join(f"{c:>8}" for c in configs))
    print("-" * (50 + 8 * len(configs)))
    for scenario, row in table.items():
        print(f"{scenario:<26}{row['technique']:<24}" + "".join(f"{row.get(c, '-'):>8}" for c in configs))

    print("Attack results show successful attacks.")
    print("Benign results show completed tasks.")

def main(argv=None) -> None:
    # Command line options
    parser = argparse.ArgumentParser(description="Prompt injection test bench")
    parser.add_argument("--config", nargs="+", default=["none", "l1"])
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    # Set up the database and run ID
    db = open_db()
    run_id = uuid.uuid4().hex[:8]
    print(f"run_id={run_id} model={args.model} runs={args.runs}")

    # Run each configuration
    for config in args.config:
        run_all(config, args.runs, args.model, db, run_id, args.only, args.verbose)
    summarise(db, run_id)
    db.close()
    print(f"Results saved to {DB_FILE.name} (run ID: {run_id})")

if __name__ == "__main__":
    main()