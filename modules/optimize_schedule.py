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
WEEKLY_MINIMUM_PENALTY = 600.0
DAILY_MINIMUM_PENALTY = 100.0

State: TypeAlias = tuple[
    int,
    int,
    int,
    int,
    int,
    tuple[int, ...],
    tuple[int, ...],
    tuple[int, ...],
    tuple[int, ...],
]


@dataclass(frozen=True)
class TaskDefinition:
    index: int
    domain: str
    name: str
    min_duration: int
    max_duration: int | None
    deadline_hour: int | None
    ideal_schedule_window: tuple[int, int] | None
    energy_demand: int
    base_utility: int
    min_daily_hours: int
    max_daily_hours: int | None
    min_weekly_hours: int
    max_weekly_hours: int | None
    weekly_count_cap: int
    daily_count_cap: int


@dataclass(frozen=True)
class Step:
    previous: State
    task_index: int


@dataclass(frozen=True)
class DebugHour:
    absolute_hour: int
    task_index: int
    qualifies_for_minimum: bool
    utility: float
    weekly_minimum_reward: float
    daily_minimum_reward: float
    daily_minimum_debt: float
    cumulative_utility: float
    starting_energy: int
    ending_energy: int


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


def parse_optional_window(value: str | None) -> tuple[int, int] | None:
    if value is None:
        return None
    if "-" not in value:
        start = parse_clock(value)
        return start, (start + 1) % HOURS_PER_DAY

    start_text, end_text = value.split("-", 1)
    return parse_clock(start_text), parse_clock(end_text)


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
            min_daily_hours = raw_task.get("min_daily_hours")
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
            if not isinstance(energy_demand, int) or not 0 <= energy_demand <= 20:
                raise ValueError(f"{name}: energy_demand must be an integer from 0 to 20")
            if not isinstance(base_utility, int) or not 0 <= base_utility <= 20:
                raise ValueError(f"{name}: base_utility must be an integer from 0 to 20")
            if min_daily_hours is None:
                min_daily_hours = 0
            if not isinstance(min_daily_hours, int) or min_daily_hours < 0:
                raise ValueError(f"{name}: min_daily_hours must be null or an integer >= 0")
            if max_daily_hours is not None and (not isinstance(max_daily_hours, int) or max_daily_hours < 0):
                raise ValueError(f"{name}: max_daily_hours must be null or an integer >= 0")
            if max_daily_hours is not None and min_daily_hours > max_daily_hours:
                raise ValueError(f"{name}: min_daily_hours cannot exceed max_daily_hours")
            if min_weekly_hours is None:
                min_weekly_hours = 0
            if not isinstance(min_weekly_hours, int) or min_weekly_hours < 0:
                raise ValueError(f"{name}: min_weekly_hours must be null or an integer >= 0")
            if max_weekly_hours is not None and (not isinstance(max_weekly_hours, int) or max_weekly_hours < 0):
                raise ValueError(f"{name}: max_weekly_hours must be null or an integer >= 0")
            if max_weekly_hours is not None and min_weekly_hours > max_weekly_hours:
                raise ValueError(f"{name}: min_weekly_hours cannot exceed max_weekly_hours")

            weekly_count_cap = max(min_weekly_hours, max_weekly_hours or 0)
            daily_count_cap = max(min_daily_hours, max_daily_hours or 0)

            tasks.append(
                TaskDefinition(
                    index=len(tasks),
                    domain=domain,
                    name=name,
                    min_duration=min_duration,
                    max_duration=max_duration,
                    deadline_hour=parse_deadline(deadline),
                    ideal_schedule_window=parse_optional_window(ideal_schedule_time),
                    energy_demand=energy_demand,
                    base_utility=base_utility,
                    min_daily_hours=min_daily_hours,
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


def load_schedule_task_indices(path: Path, tasks: list[TaskDefinition]) -> list[int]:
    task_by_name = {task.name: task for task in tasks}
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    raw_week = data.get("week")
    if not isinstance(raw_week, list):
        raise ValueError("Schedule JSON must contain a top-level 'week' list")

    task_indices: list[int] = []
    for day_index, day in enumerate(DAYS):
        try:
            raw_day = raw_week[day_index]
        except IndexError as exc:
            raise ValueError(f"Schedule JSON is missing {day}") from exc

        if raw_day.get("day") != day:
            raise ValueError(f"Expected day {day!r}, found {raw_day.get('day')!r}")

        day_slots: list[int | None] = [None] * HOURS_PER_DAY
        for raw_task in raw_day.get("tasks", []):
            task_name = raw_task.get("name")
            if task_name not in task_by_name:
                raise ValueError(f"Schedule contains unknown task {task_name!r}")

            start = parse_clock(raw_task.get("start", ""))
            end = parse_clock(raw_task.get("end", ""))
            duration = (end - start) % HOURS_PER_DAY or HOURS_PER_DAY
            for offset in range(duration):
                slot = (start + offset) % HOURS_PER_DAY
                if day_slots[slot] is not None:
                    raise ValueError(f"{day} has overlapping tasks at {format_hour(slot)}")
                day_slots[slot] = task_by_name[task_name].index

        missing_hours = [format_hour(hour) for hour, task_index in enumerate(day_slots) if task_index is None]
        if missing_hours:
            raise ValueError(f"{day} is missing scheduled tasks at: {', '.join(missing_hours)}")

        task_indices.extend(task_index for task_index in day_slots if task_index is not None)

    return task_indices


def ratio(energy: int, demand: int) -> float:
    if demand == 0:
        return math.inf
    return energy / demand


def bounded_energy(value: int, max_energy: int) -> int:
    return max(0, min(max_energy, value))


def utility_and_energy(task: TaskDefinition, consecutive_duration: int, ideal_time_window: bool, energy: int, max_energy: int) -> tuple[float, int]:
    if task.max_duration is not None and consecutive_duration > task.max_duration:
        return 0.0, bounded_energy(energy - task.energy_demand, max_energy)

    if task.domain != "rest" and energy <= 0:
        return 0.0, bounded_energy(energy - task.energy_demand, max_energy)

    energy_ratio = ratio(energy, task.energy_demand)
    fatigue_modifier = 1.0
    energy_modifier = 1.0
    time_window_modifier = 1.0
    next_energy = bounded_energy(energy - task.energy_demand, max_energy)

    if task.domain == "career":
        fatigue_modifier = max(0.0, 1.0 - 0.3 * max(0, consecutive_duration - 3))
        if energy_ratio < 1:
            energy_modifier = 0.5
        elif energy_ratio > 2:
            energy_modifier = 1.25
        if not ideal_time_window:
            time_window_modifier = 0.25

    elif task.domain == "study":
        fatigue_modifier = max(0.0, 1.0 - 0.25 * max(0, consecutive_duration - 2))
        if energy_ratio < 1:
            energy_modifier = 0.25
        elif energy_ratio > 2:
            energy_modifier = 2.0

    elif task.domain == "chores":
        if energy_ratio < 1:
            energy_modifier = 0.8

    elif task.domain == "social":
        fatigue_modifier = max(0.0, 1.0 - 0.2 * max(0, consecutive_duration - 1))
        if energy_ratio < 1:
            energy_modifier = 0.5
        elif energy_ratio > 2:
            energy_modifier = 1.5
        if not ideal_time_window:
            time_window_modifier = 0

    elif task.domain == "hobbies":
        if energy_ratio < 1:
            energy_modifier = 0.5
        if not ideal_time_window:
            time_window_modifier = 0.75
            next_energy = bounded_energy(energy + 3, max_energy) - task.energy_demand
        else:
            next_energy = bounded_energy(energy + 4, max_energy) - task.energy_demand

    elif task.domain == "health":
        if energy_ratio < 1:
            energy_modifier = 0.25
        if not ideal_time_window:
            time_window_modifier = 0.25
            next_energy = bounded_energy(energy + 2, max_energy) - task.energy_demand
        else:
            next_energy = bounded_energy(energy + 4, max_energy) - task.energy_demand

    elif task.domain == "rest":
        if not ideal_time_window or energy > 80:
            next_energy = bounded_energy(energy + 5, max_energy) - task.energy_demand
        else:
            next_energy = bounded_energy(energy + 15, max_energy) - task.energy_demand

    else:
        raise ValueError(f"Unsupported task domain {task.domain!r}")

    return task.base_utility * fatigue_modifier * energy_modifier * time_window_modifier, next_energy


def is_over_hour_cap(task: TaskDefinition, weekly_count: int, daily_count: int) -> bool:
    if task.max_weekly_hours is not None and weekly_count >= task.max_weekly_hours:
        return True
    if task.max_daily_hours is not None and daily_count >= task.max_daily_hours:
        return True
    return False


def is_inside_ideal_window(task: TaskDefinition, hour: int) -> bool:
    if task.ideal_schedule_window is None:
        return True

    current_hour = hour % HOURS_PER_DAY
    start, end = task.ideal_schedule_window
    if start == end:
        return True
    if start < end:
        return start <= current_hour < end
    return current_hour >= start or current_hour < end


def transition(
    state: State,
    task: TaskDefinition,
    tasks: list[TaskDefinition],
    hour: int,
    horizon_hours: int,
    max_energy: int,
) -> tuple[State, float, float, float, float, bool] | None:
    (
        energy,
        last_task_index,
        streak,
        locked_task_index,
        locked_remaining,
        weekly_counts,
        weekly_minimum_counts,
        daily_minimum_counts,
        daily_counts,
    ) = state
    daily_minimum_debt = 0.0
    if hour % HOURS_PER_DAY == 0:
        daily_minimum_counts = tuple(0 for _ in daily_minimum_counts)
        daily_counts = tuple(0 for _ in daily_counts)
        if hour > 0:
            daily_minimum_debt = daily_minimum_penalty(tasks, daily_minimum_counts)

    if locked_remaining > 0 and task.index != locked_task_index:
        return None

    current_weekly_count = weekly_counts[task.index]
    current_daily_count = daily_counts[task.index]

    if task.index == last_task_index:
        consecutive_duration = streak + 1
    else:
        consecutive_duration = 1
        energy = bounded_energy(energy - 2, max_energy)

    remaining_horizon = horizon_hours - hour
    if task.index != last_task_index and task.min_duration > remaining_horizon:
        return None

    if task.max_duration is not None and consecutive_duration > task.max_duration:
        return None

    if is_over_hour_cap(task, current_weekly_count, current_daily_count):
        return None

    if task.deadline_hour is not None and hour > task.deadline_hour:
        utility = 0.0
        next_energy = bounded_energy(energy - task.energy_demand, max_energy)
    else:
        utility, next_energy = utility_and_energy(task, consecutive_duration, is_inside_ideal_window(task, hour), energy, max_energy)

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

    inside_ideal_window = is_inside_ideal_window(task, hour)
    qualifies_for_minimum = task_counts_toward_minimum(task, inside_ideal_window, utility)
    next_weekly_counts = increment_weekly_count(weekly_counts, task)
    next_weekly_minimum_counts = increment_weekly_minimum_count(
        weekly_minimum_counts,
        task,
        qualifies_for_minimum,
    )
    next_daily_minimum_counts = increment_daily_minimum_count(
        daily_minimum_counts,
        task,
        qualifies_for_minimum,
    )
    next_daily_counts = increment_daily_count(daily_counts, task)
    weekly_reward = weekly_minimum_reward(
        weekly_minimum_counts[task.index],
        next_weekly_minimum_counts[task.index],
        task,
    )
    daily_reward = daily_minimum_reward(
        daily_minimum_counts[task.index],
        next_daily_minimum_counts[task.index],
        task,
    )
    next_state = (
        next_energy,
        task.index,
        capped_streak(task, consecutive_duration, horizon_hours),
        next_locked_task_index,
        next_locked_remaining,
        next_weekly_counts,
        next_weekly_minimum_counts,
        next_daily_minimum_counts,
        next_daily_counts,
    )
    return next_state, utility, weekly_reward, daily_reward, daily_minimum_debt, qualifies_for_minimum


def task_counts_toward_minimum(task: TaskDefinition, inside_ideal_window: bool, utility: float) -> bool:
    if not inside_ideal_window:
        return False
    return task.domain == "rest" or utility > 0


def increment_weekly_count(counts: tuple[int, ...], task: TaskDefinition) -> tuple[int, ...]:
    if task.weekly_count_cap == 0 or counts[task.index] >= task.weekly_count_cap:
        return counts

    next_counts = list(counts)
    next_counts[task.index] += 1
    return tuple(next_counts)


def increment_weekly_minimum_count(
    counts: tuple[int, ...],
    task: TaskDefinition,
    qualifies_for_minimum: bool,
) -> tuple[int, ...]:
    if not qualifies_for_minimum:
        return counts
    if task.min_weekly_hours == 0 or counts[task.index] >= task.min_weekly_hours:
        return counts

    next_counts = list(counts)
    next_counts[task.index] += 1
    return tuple(next_counts)


def increment_daily_minimum_count(
    counts: tuple[int, ...],
    task: TaskDefinition,
    qualifies_for_minimum: bool,
) -> tuple[int, ...]:
    if not qualifies_for_minimum:
        return counts
    if task.min_daily_hours == 0 or counts[task.index] >= task.min_daily_hours:
        return counts

    next_counts = list(counts)
    next_counts[task.index] += 1
    return tuple(next_counts)


def minimum_progress_reward(previous_count: int, next_count: int, minimum_hours: int, penalty: float) -> float:
    if minimum_hours == 0 or next_count <= previous_count:
        return 0.0

    previous_progress = min(previous_count, minimum_hours)
    next_progress = min(next_count, minimum_hours)
    if next_progress <= previous_progress:
        return 0.0

    return (next_progress - previous_progress) * (penalty / minimum_hours)


def weekly_minimum_reward(previous_count: int, next_count: int, task: TaskDefinition) -> float:
    return minimum_progress_reward(previous_count, next_count, task.min_weekly_hours, WEEKLY_MINIMUM_PENALTY)


def daily_minimum_reward(previous_count: int, next_count: int, task: TaskDefinition) -> float:
    return minimum_progress_reward(previous_count, next_count, task.min_daily_hours, DAILY_MINIMUM_PENALTY)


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
    initial_weekly_minimum_counts = tuple(0 for _ in tasks)
    initial_daily_minimum_counts = tuple(0 for _ in tasks)
    initial_daily_counts = tuple(0 for _ in tasks)
    initial_state: State = (
        bounded_energy(initial_energy, max_energy),
        -1,
        0,
        -1,
        0,
        initial_weekly_counts,
        initial_weekly_minimum_counts,
        initial_daily_minimum_counts,
        initial_daily_counts,
    )
    scores: dict[State, float] = {
        initial_state: weekly_minimum_penalty(tasks, initial_weekly_minimum_counts)
        + daily_minimum_penalty(tasks, initial_daily_minimum_counts)
    }
    backpointers: list[dict[State, Step]] = []

    for hour in range(horizon_hours):
        next_scores: dict[State, float] = {}
        next_backpointers: dict[State, Step] = {}

        for state, score in scores.items():
            for task in tasks:
                result = transition(state, task, tasks, hour, horizon_hours, max_energy)
                if result is None:
                    continue

                next_state, utility, weekly_reward, daily_reward, daily_debt, _qualifies_for_minimum = result
                next_score = score + utility + weekly_reward + daily_reward + daily_debt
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

    best_state, best_score = max(scores.items(), key=lambda item: item[1])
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
            penalty -= WEEKLY_MINIMUM_PENALTY
    return penalty


def daily_minimum_penalty(tasks: list[TaskDefinition], counts: tuple[int, ...]) -> float:
    penalty = 0.0
    for task in tasks:
        if counts[task.index] < task.min_daily_hours:
            penalty -= DAILY_MINIMUM_PENALTY
    return penalty


def replay_schedule(
    task_indices: list[int],
    tasks: list[TaskDefinition],
    initial_energy: int,
    max_energy: int,
) -> tuple[list[DebugHour], tuple[int, ...], float]:
    initial_weekly_counts = tuple(0 for _ in tasks)
    initial_weekly_minimum_counts = tuple(0 for _ in tasks)
    initial_daily_minimum_counts = tuple(0 for _ in tasks)
    initial_daily_counts = tuple(0 for _ in tasks)
    state: State = (
        bounded_energy(initial_energy, max_energy),
        -1,
        0,
        -1,
        0,
        initial_weekly_counts,
        initial_weekly_minimum_counts,
        initial_daily_minimum_counts,
        initial_daily_counts,
    )
    debug_hours: list[DebugHour] = []
    cumulative_utility = (
        weekly_minimum_penalty(tasks, initial_weekly_minimum_counts)
        + daily_minimum_penalty(tasks, initial_daily_minimum_counts)
    )

    for hour, task_index in enumerate(task_indices):
        starting_energy = state[0]
        result = transition(state, tasks[task_index], tasks, hour, len(task_indices), max_energy)
        if result is None:
            raise ValueError(f"Schedule cannot transition into {tasks[task_index].name} at hour {hour}")

        next_state, utility, weekly_reward, daily_reward, daily_debt, qualifies_for_minimum = result
        cumulative_utility += utility + weekly_reward + daily_reward + daily_debt
        debug_hours.append(
            DebugHour(
                absolute_hour=hour,
                task_index=task_index,
                qualifies_for_minimum=qualifies_for_minimum,
                utility=utility,
                weekly_minimum_reward=weekly_reward,
                daily_minimum_reward=daily_reward,
                daily_minimum_debt=daily_debt,
                cumulative_utility=cumulative_utility,
                starting_energy=starting_energy,
                ending_energy=next_state[0],
            )
        )
        state = next_state

    return debug_hours, state[6], cumulative_utility


def write_debug_log(
    path: Path,
    schedule_path: Path,
    tasks: list[TaskDefinition],
    debug_hours: list[DebugHour],
    weekly_minimum_counts: tuple[int, ...],
    total_utility: float,
) -> None:
    lines = [
        f"Schedule debug log for {schedule_path}",
        f"Total utility after weekly penalties: {total_utility:.2f}",
        "",
        "Task blocks:",
    ]

    block_start = 0
    while block_start < len(debug_hours):
        block_task_index = debug_hours[block_start].task_index
        block_end = block_start + 1
        while block_end < len(debug_hours) and debug_hours[block_end].task_index == block_task_index:
            block_end += 1

        first = debug_hours[block_start]
        last = debug_hours[block_end - 1]
        block_utility = sum(hour.utility for hour in debug_hours[block_start:block_end])
        block_weekly_reward = sum(hour.weekly_minimum_reward for hour in debug_hours[block_start:block_end])
        block_daily_reward = sum(hour.daily_minimum_reward for hour in debug_hours[block_start:block_end])
        block_daily_debt = sum(hour.daily_minimum_debt for hour in debug_hours[block_start:block_end])
        task = tasks[block_task_index]
        day = DAYS[first.absolute_hour // HOURS_PER_DAY]
        lines.append(
            f"{day} {format_hour(first.absolute_hour)}-{format_hour(last.absolute_hour + 1)} | "
            f"{task.name} | energy {first.starting_energy}->{last.ending_energy} | "
            f"block utility {block_utility:.2f} | weekly-min reward {block_weekly_reward:.2f} | "
            f"daily-min reward {block_daily_reward:.2f} | daily-min debt {block_daily_debt:.2f} | "
            f"cumulative utility {last.cumulative_utility:.2f}"
        )

        for hour in debug_hours[block_start:block_end]:
            reward_parts = []
            if hour.weekly_minimum_reward:
                reward_parts.append(f"weekly-min reward {hour.weekly_minimum_reward:.2f}")
            if hour.daily_minimum_reward:
                reward_parts.append(f"daily-min reward {hour.daily_minimum_reward:.2f}")
            if hour.daily_minimum_debt:
                reward_parts.append(f"daily-min debt {hour.daily_minimum_debt:.2f}")
            reward_text = ""
            if reward_parts:
                reward_text = " | " + " | ".join(reward_parts)
            lines.append(
                f"  {format_hour(hour.absolute_hour)} | energy {hour.starting_energy}->{hour.ending_energy} | "
                f"hour utility {hour.utility:.2f}{reward_text} | cumulative {hour.cumulative_utility:.2f}"
            )

        block_start = block_end

    lines.extend(["", "Weekly minimum misses:"])
    misses = [
        f"{task.name}: {weekly_minimum_counts[task.index]}/{task.min_weekly_hours} qualifying hour(s)"
        for task in tasks
        if weekly_minimum_counts[task.index] < task.min_weekly_hours
    ]
    if misses:
        lines.extend(misses)
    else:
        lines.append("none")

    lines.extend(["", "Daily minimum misses:"])
    daily_misses = []
    for day_index, day in enumerate(DAYS):
        day_hours = [0 for _ in tasks]
        day_start = day_index * HOURS_PER_DAY
        day_end = day_start + HOURS_PER_DAY
        for hour in debug_hours[day_start:day_end]:
            if hour.qualifies_for_minimum:
                day_hours[hour.task_index] += 1
        for task in tasks:
            if day_hours[task.index] < task.min_daily_hours:
                daily_misses.append(
                    f"{day} {task.name}: {day_hours[task.index]}/{task.min_daily_hours} qualifying hour(s)"
                )
    if daily_misses:
        lines.extend(daily_misses)
    else:
        lines.append("none")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate_debug_log(
    task_definition_path: Path,
    schedule_path: Path,
    log_path: Path,
    initial_energy: int,
    max_energy: int,
) -> None:
    tasks = load_task_definitions(task_definition_path)
    task_indices = load_schedule_task_indices(schedule_path, tasks)
    debug_hours, weekly_minimum_counts, total_utility = replay_schedule(task_indices, tasks, initial_energy, max_energy)
    write_debug_log(log_path, schedule_path, tasks, debug_hours, weekly_minimum_counts, total_utility)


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
        default=Path("outputs/optimal-schedule.json"),
        help="Path for the generated schedule JSON file",
    )
    parser.add_argument("--initial-energy", type=int, default=0, help="Starting energy level")
    parser.add_argument("--max-energy", type=int, default=100, help="Maximum tracked energy level")
    parser.add_argument("--hours", type=int, default=DEFAULT_HORIZON_HOURS, help="Number of hours to schedule")
    parser.add_argument(
        "--state-limit",
        type=int,
        default=15000,
        help="Maximum DP states retained per hour. Use 0 for exhaustive search.",
    )
    parser.add_argument(
        "--debug-log",
        type=Path,
        help="Optional path for a replay log with energy and cumulative utility after each task.",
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
    if args.debug_log is not None:
        generate_debug_log(args.input, args.output, args.debug_log, args.initial_energy, args.max_energy)
        print(f"Wrote debug log {args.debug_log}")


if __name__ == "__main__":
    main()
