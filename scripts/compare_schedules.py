#!/usr/bin/env python3
"""Compare optimal and competitive schedules with shared utility metrics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from optimize_schedule import (
    DEFAULT_HORIZON_HOURS,
    TaskDefinition,
    load_schedule_task_indices,
    load_task_definitions,
    replay_schedule,
)


def analyze_schedule(
    schedule_path: Path,
    tasks: list[TaskDefinition],
    initial_energy: int,
    max_energy: int,
) -> dict[str, object]:
    task_indices = load_schedule_task_indices(schedule_path, tasks)
    debug_hours, _weekly_minimum_counts, _rewarded_total_utility = replay_schedule(
        task_indices,
        tasks,
        initial_energy,
        max_energy,
    )

    total_schedule_utility = sum(hour.utility for hour in debug_hours)
    hours_low_energy = sum(
        1
        for hour in debug_hours
        if tasks[hour.task_index].domain != "rest" and hour.starting_energy < 10
    )
    burnout_risk = hours_low_energy / DEFAULT_HORIZON_HOURS
    domain_hours = count_domain_hours(task_indices, tasks)

    return {
        "total_schedule_utility": round(total_schedule_utility, 2),
        "burnout_risk": round(burnout_risk, 4),
        "hours_low_energy": hours_low_energy,
        "domain_fairness_rating": round(domain_fairness_rating(domain_hours), 4),
        "domain_hours": domain_hours,
    }


def count_domain_hours(task_indices: list[int], tasks: list[TaskDefinition]) -> dict[str, int]:
    domain_hours = {domain: 0 for domain in sorted({task.domain for task in tasks})}
    for task_index in task_indices:
        domain_hours[tasks[task_index].domain] += 1
    return domain_hours


def domain_fairness_rating(domain_hours: dict[str, int]) -> float:
    non_rest_hours = [hours for domain, hours in domain_hours.items() if domain != "rest"]
    if not non_rest_hours:
        return 1.0
    max_hours = max(non_rest_hours)
    if max_hours == 0:
        return 1.0
    return min(non_rest_hours) / max_hours


def schedule_deltas(optimal: dict[str, object], competitive: dict[str, object]) -> dict[str, object]:
    optimal_utility = float(optimal["total_schedule_utility"])
    competitive_utility = float(competitive["total_schedule_utility"])
    optimal_burnout = float(optimal["burnout_risk"])
    competitive_burnout = float(competitive["burnout_risk"])

    if optimal_utility > competitive_utility:
        more_efficient_schedule = "optimal"
    elif competitive_utility > optimal_utility:
        more_efficient_schedule = "competitive"
    else:
        more_efficient_schedule = "tie"

    if optimal_burnout > competitive_burnout:
        higher_burnout_risk_schedule = "optimal"
    elif competitive_burnout > optimal_burnout:
        higher_burnout_risk_schedule = "competitive"
    else:
        higher_burnout_risk_schedule = "tie"

    return {
        "efficiency_gap": round(abs(competitive_utility - optimal_utility), 2),
        "more_efficient_schedule": more_efficient_schedule,
        "burnout_risk_delta": round(abs(competitive_burnout - optimal_burnout), 4),
        "higher_burnout_risk_schedule": higher_burnout_risk_schedule,
    }


def compare_schedules(
    task_definitions_path: Path,
    optimal_schedule_path: Path,
    competitive_schedule_path: Path,
    output_path: Path,
    initial_energy: int,
    max_energy: int,
) -> dict[str, object]:
    tasks = load_task_definitions(task_definitions_path)
    optimal = analyze_schedule(optimal_schedule_path, tasks, initial_energy, max_energy)
    competitive = analyze_schedule(competitive_schedule_path, tasks, initial_energy, max_energy)
    comparison = {
        "optimal": optimal,
        "competitive": competitive,
        "schedule_deltas": schedule_deltas(optimal, competitive),
    }
    output_path.write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
    return comparison


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare optimal and competitive schedule JSON files.")
    parser.add_argument(
        "--task-definitions",
        type=Path,
        default=Path("examples/task-definitions.json"),
        help="Path to the task definitions JSON file",
    )
    parser.add_argument(
        "--optimal",
        type=Path,
        default=Path("examples/optimal-schedule.json"),
        help="Path to the optimal schedule JSON file",
    )
    parser.add_argument(
        "--competitive",
        type=Path,
        default=Path("examples/competitive-schedule.json"),
        help="Path to the competitive schedule JSON file",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("examples/schedule-comparison.json"),
        help="Path for the generated schedule comparison JSON file",
    )
    parser.add_argument("--initial-energy", type=int, default=0, help="Starting energy level used for replay")
    parser.add_argument("--max-energy", type=int, default=100, help="Maximum tracked energy level used for replay")
    args = parser.parse_args()

    if args.max_energy < 1:
        raise ValueError("--max-energy must be at least 1")

    compare_schedules(
        task_definitions_path=args.task_definitions,
        optimal_schedule_path=args.optimal,
        competitive_schedule_path=args.competitive,
        output_path=args.output,
        initial_energy=args.initial_energy,
        max_energy=args.max_energy,
    )
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
