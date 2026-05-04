#!/usr/bin/env python3
"""Regenerate schedules, calendars, and comparison reports in one command."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
MODULES = ROOT / "modules"
if str(MODULES) not in sys.path:
    sys.path.insert(0, str(MODULES))

from compare_schedules import compare_schedules
from competitive_schedule import competitive_schedule, generate_debug_log as generate_competitive_debug_log
from optimize_schedule import (
    DEFAULT_HORIZON_HOURS,
    build_week_json,
    generate_debug_log as generate_optimal_debug_log,
    load_task_definitions,
    optimize_schedule,
)
from render_schedule import load_schedule, load_task_domains, render_html as render_schedule_html
from render_schedule_comparison import load_comparison, render_html as render_comparison_html


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def render_calendar(schedule_path: Path, output_path: Path, task_definitions_path: Path) -> None:
    days = load_schedule(schedule_path)
    task_domains = load_task_domains(task_definitions_path)
    output_path.write_text(render_schedule_html(days, schedule_path.name, task_domains), encoding="utf-8")


def generate_all(
    task_definitions_path: Path,
    output_dir: Path,
    initial_energy: int,
    max_energy: int,
    hours: int,
    state_limit: int | None,
    max_block_hours: int,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    tasks = load_task_definitions(task_definitions_path)

    optimal_json = output_dir / "optimal-schedule.json"
    optimal_html = output_dir / "optimal-schedule.html"
    optimal_debug = output_dir / "optimal-schedule-debug.log"
    competitive_json = output_dir / "competitive-schedule.json"
    competitive_html = output_dir / "competitive-schedule.html"
    competitive_debug = output_dir / "competitive-schedule-debug.log"
    comparison_json = output_dir / "schedule-comparison.json"
    comparison_html = output_dir / "schedule-comparison.html"

    print("Loading task definitions...")
    print("Generating optimal schedule... [this can take up to 10 minutes]")
    optimal_indices, optimal_score = optimize_schedule(
        tasks=tasks,
        horizon_hours=hours,
        initial_energy=initial_energy,
        max_energy=max_energy,
        state_limit=state_limit,
    )
    write_json(optimal_json, build_week_json(optimal_indices, tasks))
    print("Generating optimal schedule debug log...")
    generate_optimal_debug_log(task_definitions_path, optimal_json, optimal_debug, initial_energy, max_energy)
    print("Rendering optimal schedule HTML...")
    render_calendar(optimal_json, optimal_html, task_definitions_path)
    print(f"Wrote {optimal_json} with total utility {optimal_score:.2f}")
    print(f"Wrote {optimal_html}")
    print(f"Wrote {optimal_debug}")

    print("Generating competitive schedule...")
    competitive_indices = competitive_schedule(
        tasks=tasks,
        horizon_hours=hours,
        initial_energy=initial_energy,
        max_energy=max_energy,
        max_block_hours=max_block_hours,
    )
    write_json(competitive_json, build_week_json(competitive_indices, tasks))
    print("Generating competitive schedule debug log...")
    generate_competitive_debug_log(task_definitions_path, competitive_json, competitive_debug, initial_energy, max_energy)
    print("Rendering competitive schedule HTML...")
    render_calendar(competitive_json, competitive_html, task_definitions_path)
    print(f"Wrote {competitive_json}")
    print(f"Wrote {competitive_html}")
    print(f"Wrote {competitive_debug}")

    print("Comparing schedules...")
    compare_schedules(
        task_definitions_path=task_definitions_path,
        optimal_schedule_path=optimal_json,
        competitive_schedule_path=competitive_json,
        output_path=comparison_json,
        initial_energy=initial_energy,
        max_energy=max_energy,
    )
    print("Rendering schedule comparison HTML...")
    comparison = load_comparison(comparison_json)
    comparison_html.write_text(render_comparison_html(comparison, comparison_json.name), encoding="utf-8")
    print(f"Wrote {comparison_json}")
    print(f"Wrote {comparison_html}")
    print("")
    print("HTML files are ready:")
    print(f"  Optimal schedule: {optimal_html}")
    print(f"  Competitive schedule: {competitive_html}")
    print(f"  Schedule comparison: {comparison_html}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate all schedule artifacts.")
    parser.add_argument(
        "--task-definitions",
        type=Path,
        default=Path("inputs/task-definitions.json"),
        help="Path to the task definitions JSON file",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("outputs"),
        help="Directory for generated JSON, HTML, and debug log files",
    )
    parser.add_argument("--initial-energy", type=int, default=0, help="Starting energy level")
    parser.add_argument("--max-energy", type=int, default=100, help="Maximum tracked energy level")
    parser.add_argument("--hours", type=int, default=DEFAULT_HORIZON_HOURS, help="Number of hours to schedule")
    parser.add_argument(
        "--state-limit",
        type=int,
        default=15000,
        help="Maximum optimal-scheduler DP states retained per hour. Use 0 for exhaustive search.",
    )
    parser.add_argument("--max-block-hours", type=int, default=6, help="Maximum competitive block size per claim")
    args = parser.parse_args()

    if args.hours < 1 or args.hours > DEFAULT_HORIZON_HOURS:
        raise ValueError(f"--hours must be between 1 and {DEFAULT_HORIZON_HOURS}")
    if args.max_energy < 1:
        raise ValueError("--max-energy must be at least 1")
    if args.state_limit < 0:
        raise ValueError("--state-limit must be >= 0")
    if args.max_block_hours < 1:
        raise ValueError("--max-block-hours must be at least 1")

    generate_all(
        task_definitions_path=args.task_definitions,
        output_dir=args.output_dir,
        initial_energy=args.initial_energy,
        max_energy=args.max_energy,
        hours=args.hours,
        state_limit=args.state_limit or None,
        max_block_hours=args.max_block_hours,
    )


if __name__ == "__main__":
    main()
