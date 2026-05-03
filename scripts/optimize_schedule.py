#!/usr/bin/env python3
"""Generate a utility-maximizing weekly schedule from task definitions."""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
HOURS_PER_DAY = 24
DEFAULT_HORIZON_HOURS = len(DAYS) * HOURS_PER_DAY

State: TypeAlias = tuple[int, int, int, int, int, tuple[int, ...], tuple[int, ...]]


@dataclass(frozen=True)
class TaskDefinition:
    index: int
    domain: str
    name: str
    min_duration: int
    max_duration: int | None
    deadline_hour: int | None
    ideal_schedule_hour: int | None
    energy_demand: int
    base_utility: int
    max_daily_hours: int | None
    min_weekly_hours: int
    max_weekly_hours: int | None
    weekly_count_cap: int
    daily_count_cap: int


@dataclass(frozen=True)
class Step:
    previous: State
    task_index: int


def parse_clock(value: str) -> int:
    try:
        hour_text, minute_text = value.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    except ValueError as exc:
        raise ValueError(f"Invalid time {value!r}; expected HH:MM") from exc

    if not (0 <= hour <= 23 and minute == 0):
        raise ValueError(f"Invalid time {value!r}; expected an on-the-hour 24-hour time")

    return hour


def parse_deadline(value: str | None) -> int | None:
    if value is None:
        return None

    try:
        day_text, time_text = value.rsplit(" ", 1)
    except ValueError as exc:
        raise ValueError(f"Invalid deadline {value!r}; expected 'Day HH:MM'") from exc

    if day_text not in DAYS:
        raise ValueError(f"Invalid deadline day {day_text!r}")

    return DAYS.index(day_text) * HOURS_PER_DAY + parse_clock(time_text)


def parse_optional_hour(value: str | None) -> int | None:
    if value is None:
        return None
    return parse_clock(value)


def load_task_definitions(path: Path) -> list[TaskDefinition]:
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("Task definition JSON must be an object keyed by domain")

    tasks: list[TaskDefinition] = []
    for domain, raw_tasks in data.items():
        if not isinstance(raw_tasks, list):
            raise ValueError(f"Domain {domain!r} must contain a list of tasks")

        for raw_task in raw_tasks:
            if not isinstance(raw_task, dict):
                raise ValueError(f"Domain {domain!r} contains a task that is not an object")

            name = raw_task.get("name")
            min_duration = raw_task.get("min_duration")
            max_duration = raw_task.get("max_duration")
            deadline = raw_task.get("deadline")
            ideal_schedule_time = raw_task.get("ideal_schedule_time")
            energy_demand = raw_task.get("energy_demand")
            base_utility = raw_task.get("base_utility")
            max_daily_hours = raw_task.get("max_daily_hours")
            min_weekly_hours = raw_task.get("min_weekly_hours")
            max_weekly_hours = raw_task.get("max_weekly_hours")

            if not isinstance(name, str):
                raise ValueError(f"Domain {domain!r} contains a task without a string name")
            if not isinstance(min_duration, int) or min_duration < 1:
                raise ValueError(f"{name}: min_duration must be an integer >= 1")
            if max_duration is not None and (not isinstance(max_duration, int) or max_duration < min_duration):
                raise ValueError(f"{name}: max_duration must be null or an integer >= min_duration")
            if deadline is not None and not isinstance(deadline, str):
                raise ValueError(f"{name}: deadline must be null or a string like 'Friday 17:00'")
            if ideal_schedule_time is not None and not isinstance(ideal_schedule_time, str):
                raise ValueError(f"{name}: ideal_schedule_time must be null or a string like '18:00'")
            if not isinstance(energy_demand, int) or energy_demand < 0:
                raise ValueError(f"{name}: energy_demand must be an integer >= 0")
            if not isinstance(base_utility, int) or not 0 <= base_utility <= 10:
                raise ValueError(f"{name}: base_utility must be an integer from 0 to 10")
            if max_daily_hours is not None and (not isinstance(max_daily_hours, int) or max_daily_hours < 0):
                raise ValueError(f"{name}: max_daily_hours must be null or an integer >= 0")
            if min_weekly_hours is None:
                min_weekly_hours = 0
            if not isinstance(min_weekly_hours, int) or min_weekly_hours < 0:
                raise ValueError(f"{name}: min_weekly_hours must be null or an integer >= 0")
            if max_weekly_hours is not None and (not isinstance(max_weekly_hours, int) or max_weekly_hours < 0):
                raise ValueError(f"{name}: max_weekly_hours must be null or an integer >= 0")
            if max_weekly_hours is not None and min_weekly_hours > max_weekly_hours:
                raise ValueError(f"{name}: min_weekly_hours cannot exceed max_weekly_hours")

            weekly_count_cap = max(min_weekly_hours, max_weekly_hours or 0)
            daily_count_cap = max_daily_hours or 0

            tasks.append(
                TaskDefinition(
                    index=len(tasks),
                    domain=domain,
                    name=name,
                    min_duration=min_duration,
                    max_duration=max_duration,
                    deadline_hour=parse_deadline(deadline),
                    ideal_schedule_hour=parse_optional_hour(ideal_schedule_time),
                    energy_demand=energy_demand,
                    base_utility=base_utility,
                    max_daily_hours=max_daily_hours,
                    min_weekly_hours=min_weekly_hours,
                    max_weekly_hours=max_weekly_hours,
                    weekly_count_cap=weekly_count_cap,
                    daily_count_cap=daily_count_cap,
                )
            )

    if not tasks:
        raise ValueError("At least one task definition is required")

    return tasks


def ratio(energy: int, demand: int) -> float:
    if demand == 0:
        return math.inf
    return energy / demand


def bounded_energy(value: int, max_energy: int) -> int:
    return max(0, min(max_energy, value))


def utility_and_energy(task: TaskDefinition, hour: int, energy: int, consecutive_duration: int, max_energy: int) -> tuple[float, int]:
    if task.max_duration is not None and consecutive_duration > task.max_duration:
        return 0.0, energy

    if task.deadline_hour is not None and hour > task.deadline_hour:
        return 0.0, energy

    energy_ratio = ratio(energy, task.energy_demand)
    fatigue_modifier = 1.0
    energy_modifier = 1.0
    next_energy = energy - task.energy_demand

    if task.domain == "career":
        fatigue_modifier = max(0.0, 1.0 - 0.1 * max(0, consecutive_duration - 3))
        if energy_ratio < 1:
            energy_modifier = 0.5
        elif energy_ratio > 2:
            energy_modifier = 1.5
    elif task.domain == "study":
        fatigue_modifier = max(0.0, 1.0 - 0.25 * max(0, consecutive_duration - 3))
        if energy_ratio < 1:
            energy_modifier = 0.25
        elif energy_ratio > 2:
            energy_modifier = 2.0
    elif task.domain == "chores":
        if energy_ratio < 1:
            energy_modifier = 0.8
    elif task.domain == "social":
        fatigue_modifier = max(0.0, 1.0 - 0.1 * max(0, consecutive_duration - 3))
        if energy_ratio < 1:
            energy_modifier = 0.5
        elif energy_ratio > 2:
            energy_modifier = 1.5
    elif task.domain == "hobbies":
        if energy_ratio < 1:
            energy_modifier = 0.0
        else:
            next_energy = bounded_energy(energy + 2, max_energy)
    elif task.domain == "health":
        if energy_ratio < 1:
            energy_modifier = 0.0
        else:
            next_energy = bounded_energy(energy + 2, max_energy)
    elif task.domain == "rest":
        next_energy = bounded_energy(energy + 10, max_energy)
    else:
        raise ValueError(f"Unsupported task domain {task.domain!r}")

    return task.base_utility * fatigue_modifier * energy_modifier, next_energy


def is_over_hour_cap(task: TaskDefinition, weekly_count: int, daily_count: int) -> bool:
    if task.max_weekly_hours is not None and weekly_count >= task.max_weekly_hours:
        return True
    if task.max_daily_hours is not None and daily_count >= task.max_daily_hours:
        return True
    return False


def transition(
    state: State,
    task: TaskDefinition,
    hour: int,
    horizon_hours: int,
    max_energy: int,
) -> tuple[State, float] | None:
    energy, last_task_index, streak, locked_task_index, locked_remaining, weekly_counts, daily_counts = state
    if hour % HOURS_PER_DAY == 0:
        daily_counts = tuple(0 for _ in daily_counts)

    if locked_remaining > 0 and task.index != locked_task_index:
        return None

    current_weekly_count = weekly_counts[task.index]
    current_daily_count = daily_counts[task.index]

    if task.index == last_task_index:
        consecutive_duration = streak + 1
    else:
        consecutive_duration = 1
        energy -= 2

    remaining_horizon = horizon_hours - hour
    if task.index != last_task_index and task.min_duration > remaining_horizon:
        return None

    if task.max_duration is not None and consecutive_duration > task.max_duration:
        return None

    if is_over_hour_cap(task, current_weekly_count, current_daily_count):
        utility = 0.0
        next_energy = energy - task.energy_demand
    else:
        utility, next_energy = utility_and_energy(task, hour, energy, consecutive_duration, max_energy)

    if locked_remaining > 0:
        next_locked_task_index = locked_task_index
        next_locked_remaining = locked_remaining - 1
    elif task.index != last_task_index and task.min_duration > 1:
        next_locked_task_index = task.index
        next_locked_remaining = task.min_duration - 1
    else:
        next_locked_task_index = -1
        next_locked_remaining = 0

    if next_locked_remaining == 0:
        next_locked_task_index = -1

    next_weekly_counts = increment_weekly_count(weekly_counts, task)
    next_daily_counts = increment_daily_count(daily_counts, task)
    next_state = (
        next_energy,
        task.index,
        capped_streak(task, consecutive_duration, horizon_hours),
        next_locked_task_index,
        next_locked_remaining,
        next_weekly_counts,
        next_daily_counts,
    )
    return next_state, utility


def increment_weekly_count(counts: tuple[int, ...], task: TaskDefinition) -> tuple[int, ...]:
    if task.weekly_count_cap == 0 or counts[task.index] >= task.weekly_count_cap:
        return counts

    next_counts = list(counts)
    next_counts[task.index] += 1
    return tuple(next_counts)


def increment_daily_count(counts: tuple[int, ...], task: TaskDefinition) -> tuple[int, ...]:
    if task.daily_count_cap == 0 or counts[task.index] >= task.daily_count_cap:
        return counts

    next_counts = list(counts)
    next_counts[task.index] += 1
    return tuple(next_counts)


def capped_streak(task: TaskDefinition, streak: int, horizon_hours: int) -> int:
    if task.max_duration is not None:
        return min(streak, task.max_duration)
    if task.domain in {"career", "study", "social"}:
        return min(streak, horizon_hours)
    return 1


def optimize_schedule(
    tasks: list[TaskDefinition],
    horizon_hours: int,
    initial_energy: int,
    max_energy: int,
    state_limit: int | None,
) -> tuple[list[int], float]:
    initial_weekly_counts = tuple(0 for _ in tasks)
    initial_daily_counts = tuple(0 for _ in tasks)
    initial_state: State = (
        bounded_energy(initial_energy, max_energy),
        -1,
        0,
        -1,
        0,
        initial_weekly_counts,
        initial_daily_counts,
    )
    scores: dict[State, float] = {initial_state: 0.0}
    backpointers: list[dict[State, Step]] = []

    for hour in range(horizon_hours):
        next_scores: dict[State, float] = {}
        next_backpointers: dict[State, Step] = {}

        for state, score in scores.items():
            for task in tasks:
                result = transition(state, task, hour, horizon_hours, max_energy)
                if result is None:
                    continue

                next_state, utility = result
                next_score = score + utility
                if next_score > next_scores.get(next_state, float("-inf")):
                    next_scores[next_state] = next_score
                    next_backpointers[next_state] = Step(previous=state, task_index=task.index)

        if not next_scores:
            raise RuntimeError(f"No feasible schedule states remain at hour {hour}")

        if state_limit is not None and len(next_scores) > state_limit:
            keep_states = {
                state
                for state, _score in sorted(next_scores.items(), key=lambda item: item[1], reverse=True)[:state_limit]
            }
            next_scores = {state: score for state, score in next_scores.items() if state in keep_states}
            next_backpointers = {state: step for state, step in next_backpointers.items() if state in keep_states}

        scores = next_scores
        backpointers.append(next_backpointers)

    best_state, best_score = max(
        scores.items(),
        key=lambda item: item[1] + weekly_minimum_penalty(tasks, item[0][5]),
    )
    best_score += weekly_minimum_penalty(tasks, best_state[5])
    task_indices: list[int] = []
    current_state = best_state
    for hour in range(horizon_hours - 1, -1, -1):
        step = backpointers[hour][current_state]
        task_indices.append(step.task_index)
        current_state = step.previous

    task_indices.reverse()
    return task_indices, best_score


def weekly_minimum_penalty(tasks: list[TaskDefinition], counts: tuple[int, ...]) -> float:
    penalty = 0.0
    for task in tasks:
        if counts[task.index] < task.min_weekly_hours:
            penalty -= 600.0
    return penalty


def format_hour(hour: int) -> str:
    return f"{hour % HOURS_PER_DAY:02d}:00"


def build_week_json(task_indices: list[int], tasks: list[TaskDefinition]) -> dict[str, list[dict[str, object]]]:
    week: list[dict[str, object]] = []
    for day_index, day in enumerate(DAYS):
        day_start = day_index * HOURS_PER_DAY
        day_end = min(day_start + HOURS_PER_DAY, len(task_indices))
        entries: list[dict[str, str]] = []
        hour = day_start

        while hour < day_end:
            task_index = task_indices[hour]
            end_hour = hour + 1
            while end_hour < day_end and task_indices[end_hour] == task_index:
                end_hour += 1

            entries.append(
                {
                    "name": tasks[task_index].name,
                    "start": format_hour(hour),
                    "end": format_hour(end_hour),
                }
            )
            hour = end_hour

        week.append({"day": day, "tasks": entries})

    return {"week": week}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate an optimal weekly schedule from task definitions.")
    parser.add_argument("input", type=Path, help="Path to a task definitions JSON file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("optimal-schedule.json"),
        help="Path for the generated schedule JSON file",
    )
    parser.add_argument("--initial-energy", type=int, default=40, help="Starting energy level")
    parser.add_argument("--max-energy", type=int, default=80, help="Maximum tracked energy level")
    parser.add_argument("--hours", type=int, default=DEFAULT_HORIZON_HOURS, help="Number of hours to schedule")
    parser.add_argument(
        "--state-limit",
        type=int,
        default=5000,
        help="Maximum DP states retained per hour. Use 0 for exhaustive search.",
    )
    args = parser.parse_args()

    if args.hours < 1 or args.hours > DEFAULT_HORIZON_HOURS:
        raise ValueError(f"--hours must be between 1 and {DEFAULT_HORIZON_HOURS}")
    if args.max_energy < 1:
        raise ValueError("--max-energy must be at least 1")
    if args.state_limit < 0:
        raise ValueError("--state-limit must be >= 0")

    tasks = load_task_definitions(args.input)
    task_indices, score = optimize_schedule(
        tasks=tasks,
        horizon_hours=args.hours,
        initial_energy=args.initial_energy,
        max_energy=args.max_energy,
        state_limit=args.state_limit or None,
    )
    schedule = build_week_json(task_indices, tasks)
    args.output.write_text(json.dumps(schedule, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output} with total utility {score:.2f}")


if __name__ == "__main__":
    main()
