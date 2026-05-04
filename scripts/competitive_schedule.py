#!/usr/bin/env python3
"""Generate a turn-taking competitive schedule from task definitions."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from optimize_schedule import (
    DAILY_MINIMUM_PENALTY,
    DAYS,
    DEFAULT_HORIZON_HOURS,
    HOURS_PER_DAY,
    WEEKLY_MINIMUM_PENALTY,
    TaskDefinition,
    bounded_energy,
    build_week_json,
    format_hour,
    is_inside_ideal_window,
    is_over_hour_cap,
    load_task_definitions,
    load_schedule_task_indices,
    minimum_progress_reward,
    task_counts_toward_minimum,
    utility_and_energy,
)


IDEAL_WINDOW_BONUS = 1.0
IDEAL_WINDOW_MISS_PENALTY = 2.0
IDEAL_WINDOW_CONTENTION_PENALTY = 2.0
DOMAIN_PRIORITIES = {
    "study": "high",
    "career": "high",
    "chores": "medium",
    "social": "low",
    "hobbies": "low",
    "health": "low",
    "rest": "low",
}
PRIORITY_TASKS_PER_TURN = {
    "high": 3,
    "medium": 2,
    "low": 1,
}


@dataclass(frozen=True)
class CompetitiveState:
    energy: int
    last_task_index: int
    streak: int
    weekly_counts: tuple[int, ...]
    weekly_minimum_counts: tuple[int, ...]
    daily_counts_by_day: tuple[tuple[int, ...], ...]
    daily_minimum_counts_by_day: tuple[tuple[int, ...], ...]


@dataclass(frozen=True)
class Candidate:
    task: TaskDefinition
    duration: int
    score: float
    state: CompetitiveState


@dataclass(frozen=True)
class CompetitiveDebugHour:
    absolute_hour: int
    task_index: int
    utility: float
    ideal_score: float
    contention_penalty: float
    minimum_progress_bonus: float
    competitive_score: float
    cumulative_score: float
    starting_energy: int
    ending_energy: int


def initial_state(tasks: list[TaskDefinition], initial_energy: int, max_energy: int) -> CompetitiveState:
    empty_counts = tuple(0 for _ in tasks)
    empty_daily_counts = tuple(empty_counts for _ in DAYS)
    return CompetitiveState(
        energy=bounded_energy(initial_energy, max_energy),
        last_task_index=-1,
        streak=0,
        weekly_counts=empty_counts,
        weekly_minimum_counts=empty_counts,
        daily_counts_by_day=empty_daily_counts,
        daily_minimum_counts_by_day=empty_daily_counts,
    )


def group_tasks_by_domain(tasks: list[TaskDefinition]) -> dict[str, list[TaskDefinition]]:
    tasks_by_domain: dict[str, list[TaskDefinition]] = {}
    for task in tasks:
        tasks_by_domain.setdefault(task.domain, []).append(task)
    return tasks_by_domain


def tasks_per_turn(domain: str) -> int:
    priority = DOMAIN_PRIORITIES.get(domain, "low")
    return PRIORITY_TASKS_PER_TURN[priority]


def choose_candidate(
    domain: str,
    tasks_by_domain: dict[str, list[TaskDefinition]],
    state: CompetitiveState,
    hour: int,
    horizon_hours: int,
    max_energy: int,
    max_block_hours: int,
) -> Candidate | None:
    best: Candidate | None = None
    for task in tasks_by_domain[domain]:
        max_duration = task.max_duration if task.max_duration is not None else max_block_hours
        max_duration = min(max_duration, max_block_hours, horizon_hours - hour)
        for duration in range(task.min_duration, max_duration + 1):
            candidate = evaluate_candidate(task, tasks_by_domain, duration, state, hour, horizon_hours, max_energy)
            if candidate is None:
                continue
            if best is None or candidate_sort_key(candidate, hour) > candidate_sort_key(best, hour):
                best = candidate
    return best


def domain_has_feasible_move(
    domain: str,
    tasks_by_domain: dict[str, list[TaskDefinition]],
    state: CompetitiveState,
    hour: int,
    horizon_hours: int,
    max_energy: int,
    max_block_hours: int,
) -> bool:
    return choose_candidate(domain, tasks_by_domain, state, hour, horizon_hours, max_energy, max_block_hours) is not None


def candidate_sort_key(candidate: Candidate, hour: int) -> tuple[float, int, int, int]:
    ideal_hours = sum(1 for offset in range(candidate.duration) if is_inside_ideal_window(candidate.task, hour + offset))
    minimum_need = candidate.task.min_weekly_hours + candidate.task.min_daily_hours
    return candidate.score, ideal_hours, minimum_need, -candidate.duration


def evaluate_candidate(
    task: TaskDefinition,
    tasks_by_domain: dict[str, list[TaskDefinition]],
    duration: int,
    state: CompetitiveState,
    start_hour: int,
    horizon_hours: int,
    max_energy: int,
) -> Candidate | None:
    tasks = [task for domain_tasks in tasks_by_domain.values() for task in domain_tasks]
    if start_hour + duration > horizon_hours:
        return None

    energy = state.energy
    last_task_index = state.last_task_index
    streak = state.streak
    weekly_counts = state.weekly_counts
    weekly_minimum_counts = state.weekly_minimum_counts
    daily_counts_by_day = state.daily_counts_by_day
    daily_minimum_counts_by_day = state.daily_minimum_counts_by_day
    score = 0.0

    for offset in range(duration):
        hour = start_hour + offset
        day_index = hour // HOURS_PER_DAY
        if day_index >= len(DAYS):
            return None

        daily_counts = daily_counts_by_day[day_index]
        current_weekly_count = weekly_counts[task.index]
        current_daily_count = daily_counts[task.index]
        if is_over_hour_cap(task, current_weekly_count, current_daily_count):
            return None

        if task.index == last_task_index:
            consecutive_duration = streak + 1
        else:
            consecutive_duration = 1
            energy = bounded_energy(energy - 2, max_energy)

        if task.max_duration is not None and consecutive_duration > task.max_duration:
            return None

        if task.deadline_hour is not None and hour > task.deadline_hour:
            utility = 0.0
            next_energy = bounded_energy(energy - task.energy_demand, max_energy)
        else:
            utility, next_energy = utility_and_energy(
                task,
                consecutive_duration,
                is_inside_ideal_window(task, hour),
                energy,
                max_energy,
            )

        qualifies_for_minimum = task_counts_toward_minimum(
            task,
            is_inside_ideal_window(task, hour),
            utility,
        )
        next_weekly_counts = increment_count(weekly_counts, task.index, task.weekly_count_cap)
        next_weekly_minimum_counts = increment_count_if(
            weekly_minimum_counts,
            task.index,
            task.min_weekly_hours,
            qualifies_for_minimum,
        )
        next_daily_counts = increment_count(daily_counts, task.index, task.daily_count_cap)
        daily_minimum_counts = daily_minimum_counts_by_day[day_index]
        next_daily_minimum_counts = increment_count_if(
            daily_minimum_counts,
            task.index,
            task.min_daily_hours,
            qualifies_for_minimum,
        )

        score += utility
        score += ideal_window_score(task, hour)
        score -= ideal_window_contention_penalty(
            tasks,
            task,
            hour,
            weekly_minimum_counts,
            daily_minimum_counts,
        )
        score += minimum_progress_reward(
            weekly_minimum_counts[task.index],
            next_weekly_minimum_counts[task.index],
            task.min_weekly_hours,
            WEEKLY_MINIMUM_PENALTY,
        )
        score += minimum_progress_reward(
            daily_minimum_counts[task.index],
            next_daily_minimum_counts[task.index],
            task.min_daily_hours,
            DAILY_MINIMUM_PENALTY,
        )

        weekly_counts = next_weekly_counts
        weekly_minimum_counts = next_weekly_minimum_counts
        daily_counts_by_day = replace_day_counts(daily_counts_by_day, day_index, next_daily_counts)
        daily_minimum_counts_by_day = replace_day_counts(
            daily_minimum_counts_by_day,
            day_index,
            next_daily_minimum_counts,
        )
        energy = next_energy
        last_task_index = task.index
        streak = consecutive_duration

    next_state = CompetitiveState(
        energy=energy,
        last_task_index=last_task_index,
        streak=streak,
        weekly_counts=weekly_counts,
        weekly_minimum_counts=weekly_minimum_counts,
        daily_counts_by_day=daily_counts_by_day,
        daily_minimum_counts_by_day=daily_minimum_counts_by_day,
    )
    return Candidate(task=task, duration=duration, score=score, state=next_state)


def ideal_window_score(task: TaskDefinition, hour: int) -> float:
    if task.ideal_schedule_window is None:
        return 0.0
    if is_inside_ideal_window(task, hour):
        return task.base_utility * IDEAL_WINDOW_BONUS
    return -(task.base_utility * IDEAL_WINDOW_MISS_PENALTY)


def ideal_window_contention_penalty(
    tasks: list[TaskDefinition],
    placed_task: TaskDefinition,
    hour: int,
    weekly_minimum_counts: tuple[int, ...],
    daily_minimum_counts: tuple[int, ...],
) -> float:
    penalty = 0.0
    for task in tasks:
        if task.index == placed_task.index or task.ideal_schedule_window is None:
            continue
        if not is_inside_ideal_window(task, hour):
            continue
        if weekly_minimum_counts[task.index] < task.min_weekly_hours:
            penalty += minimum_hour_value(task.min_weekly_hours, WEEKLY_MINIMUM_PENALTY)
        if daily_minimum_counts[task.index] < task.min_daily_hours:
            penalty += minimum_hour_value(task.min_daily_hours, DAILY_MINIMUM_PENALTY)
    return penalty * IDEAL_WINDOW_CONTENTION_PENALTY


def minimum_hour_value(minimum_hours: int, penalty: float) -> float:
    if minimum_hours == 0:
        return 0.0
    return penalty / minimum_hours


def increment_count(counts: tuple[int, ...], index: int, cap: int) -> tuple[int, ...]:
    if cap == 0 or counts[index] >= cap:
        return counts
    next_counts = list(counts)
    next_counts[index] += 1
    return tuple(next_counts)


def increment_count_if(counts: tuple[int, ...], index: int, cap: int, should_increment: bool) -> tuple[int, ...]:
    if not should_increment:
        return counts
    return increment_count(counts, index, cap)


def replace_day_counts(
    counts_by_day: tuple[tuple[int, ...], ...],
    day_index: int,
    day_counts: tuple[int, ...],
) -> tuple[tuple[int, ...], ...]:
    next_counts = list(counts_by_day)
    next_counts[day_index] = day_counts
    return tuple(next_counts)


def competitive_schedule(
    tasks: list[TaskDefinition],
    horizon_hours: int,
    initial_energy: int,
    max_energy: int,
    max_block_hours: int,
) -> list[int]:
    tasks_by_domain = group_tasks_by_domain(tasks)
    domains = list(tasks_by_domain)
    state = initial_state(tasks, initial_energy, max_energy)
    task_indices: list[int] = []
    domain_turn = 0
    hour = 0

    while hour < horizon_hours:
        chosen_domain_offset: int | None = None
        for offset in range(len(domains)):
            domain = domains[(domain_turn + offset) % len(domains)]
            if domain_has_feasible_move(domain, tasks_by_domain, state, hour, horizon_hours, max_energy, max_block_hours):
                chosen_domain_offset = offset
                break

        if chosen_domain_offset is None:
            raise RuntimeError(f"No domain can place a feasible task at {format_hour(hour)} on {DAYS[hour // HOURS_PER_DAY]}")

        domain = domains[(domain_turn + chosen_domain_offset) % len(domains)]
        for _claim in range(tasks_per_turn(domain)):
            if hour >= horizon_hours:
                break
            chosen = choose_candidate(
                domain,
                tasks_by_domain,
                state,
                hour,
                horizon_hours,
                max_energy,
                max_block_hours,
            )
            if chosen is None:
                break
            task_indices.extend([chosen.task.index] * chosen.duration)
            state = chosen.state
            hour += chosen.duration
        domain_turn = (domain_turn + chosen_domain_offset + 1) % len(domains)

    return task_indices


def replay_schedule(
    task_indices: list[int],
    tasks: list[TaskDefinition],
    initial_energy: int,
    max_energy: int,
) -> tuple[list[CompetitiveDebugHour], float]:
    state = initial_state(tasks, initial_energy, max_energy)
    debug_hours: list[CompetitiveDebugHour] = []
    cumulative_score = 0.0

    for hour, task_index in enumerate(task_indices):
        task = tasks[task_index]
        starting_energy = state.energy
        result = replay_hour(task, tasks, state, hour, len(task_indices), max_energy)
        if result is None:
            raise ValueError(f"Schedule cannot transition into {task.name} at hour {hour}")

        state, utility, ideal_score, contention_penalty, minimum_progress_bonus = result
        competitive_score = utility + ideal_score - contention_penalty + minimum_progress_bonus
        cumulative_score += competitive_score
        debug_hours.append(
            CompetitiveDebugHour(
                absolute_hour=hour,
                task_index=task_index,
                utility=utility,
                ideal_score=ideal_score,
                contention_penalty=contention_penalty,
                minimum_progress_bonus=minimum_progress_bonus,
                competitive_score=competitive_score,
                cumulative_score=cumulative_score,
                starting_energy=starting_energy,
                ending_energy=state.energy,
            )
        )

    return debug_hours, cumulative_score


def replay_hour(
    task: TaskDefinition,
    tasks: list[TaskDefinition],
    state: CompetitiveState,
    hour: int,
    horizon_hours: int,
    max_energy: int,
) -> tuple[CompetitiveState, float, float, float, float] | None:
    if hour >= horizon_hours:
        return None

    day_index = hour // HOURS_PER_DAY
    if day_index >= len(DAYS):
        return None

    daily_counts = state.daily_counts_by_day[day_index]
    current_weekly_count = state.weekly_counts[task.index]
    current_daily_count = daily_counts[task.index]
    if is_over_hour_cap(task, current_weekly_count, current_daily_count):
        return None

    energy = state.energy
    if task.index == state.last_task_index:
        consecutive_duration = state.streak + 1
    else:
        consecutive_duration = 1
        energy = bounded_energy(energy - 2, max_energy)

    if task.max_duration is not None and consecutive_duration > task.max_duration:
        return None

    inside_ideal_window = is_inside_ideal_window(task, hour)
    if task.deadline_hour is not None and hour > task.deadline_hour:
        utility = 0.0
        next_energy = bounded_energy(energy - task.energy_demand, max_energy)
    else:
        utility, next_energy = utility_and_energy(task, consecutive_duration, inside_ideal_window, energy, max_energy)

    qualifies_for_minimum = task_counts_toward_minimum(task, inside_ideal_window, utility)
    daily_minimum_counts = state.daily_minimum_counts_by_day[day_index]
    next_weekly_counts = increment_count(state.weekly_counts, task.index, task.weekly_count_cap)
    next_weekly_minimum_counts = increment_count_if(
        state.weekly_minimum_counts,
        task.index,
        task.min_weekly_hours,
        qualifies_for_minimum,
    )
    next_daily_counts = increment_count(daily_counts, task.index, task.daily_count_cap)
    next_daily_minimum_counts = increment_count_if(
        daily_minimum_counts,
        task.index,
        task.min_daily_hours,
        qualifies_for_minimum,
    )
    ideal_score = ideal_window_score(task, hour)
    contention_penalty = ideal_window_contention_penalty(
        tasks,
        task,
        hour,
        state.weekly_minimum_counts,
        daily_minimum_counts,
    )
    minimum_progress_bonus = minimum_progress_reward(
        state.weekly_minimum_counts[task.index],
        next_weekly_minimum_counts[task.index],
        task.min_weekly_hours,
        WEEKLY_MINIMUM_PENALTY,
    )
    minimum_progress_bonus += minimum_progress_reward(
        daily_minimum_counts[task.index],
        next_daily_minimum_counts[task.index],
        task.min_daily_hours,
        DAILY_MINIMUM_PENALTY,
    )

    next_state = CompetitiveState(
        energy=next_energy,
        last_task_index=task.index,
        streak=consecutive_duration,
        weekly_counts=next_weekly_counts,
        weekly_minimum_counts=next_weekly_minimum_counts,
        daily_counts_by_day=replace_day_counts(state.daily_counts_by_day, day_index, next_daily_counts),
        daily_minimum_counts_by_day=replace_day_counts(
            state.daily_minimum_counts_by_day,
            day_index,
            next_daily_minimum_counts,
        ),
    )
    return next_state, utility, ideal_score, contention_penalty, minimum_progress_bonus


def write_debug_log(
    path: Path,
    schedule_path: Path,
    tasks: list[TaskDefinition],
    debug_hours: list[CompetitiveDebugHour],
    total_score: float,
) -> None:
    lines = [
        f"Competitive schedule debug log for {schedule_path}",
        f"Total competitive score: {total_score:.2f}",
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
        block_ideal_bonus = sum(max(0.0, hour.ideal_score) for hour in debug_hours[block_start:block_end])
        block_ideal_penalty = sum(max(0.0, -hour.ideal_score) for hour in debug_hours[block_start:block_end])
        block_contention_penalty = sum(hour.contention_penalty for hour in debug_hours[block_start:block_end])
        block_minimum_bonus = sum(hour.minimum_progress_bonus for hour in debug_hours[block_start:block_end])
        block_score = sum(hour.competitive_score for hour in debug_hours[block_start:block_end])
        task = tasks[block_task_index]
        day = DAYS[first.absolute_hour // HOURS_PER_DAY]
        lines.append(
            f"{day} {format_hour(first.absolute_hour)}-{format_hour(last.absolute_hour + 1)} | "
            f"{task.name} | domain {task.domain} | energy {first.starting_energy}->{last.ending_energy} | "
            f"block utility {block_utility:.2f} | ideal bonus {block_ideal_bonus:.2f} | "
            f"ideal penalty {block_ideal_penalty:.2f} | contention penalty {block_contention_penalty:.2f} | "
            f"minimum progress bonus {block_minimum_bonus:.2f} | block competitive score {block_score:.2f} | "
            f"cumulative competitive score {last.cumulative_score:.2f}"
        )

        for hour in debug_hours[block_start:block_end]:
            score_parts = []
            if hour.ideal_score > 0:
                score_parts.append(f"ideal bonus {hour.ideal_score:.2f}")
            elif hour.ideal_score < 0:
                score_parts.append(f"ideal penalty {-hour.ideal_score:.2f}")
            if hour.contention_penalty:
                score_parts.append(f"contention penalty {hour.contention_penalty:.2f}")
            if hour.minimum_progress_bonus:
                score_parts.append(f"minimum progress bonus {hour.minimum_progress_bonus:.2f}")
            score_text = ""
            if score_parts:
                score_text = " | " + " | ".join(score_parts)
            lines.append(
                f"  {format_hour(hour.absolute_hour)} | energy {hour.starting_energy}->{hour.ending_energy} | "
                f"hour utility {hour.utility:.2f}{score_text} | "
                f"hour competitive score {hour.competitive_score:.2f} | "
                f"cumulative {hour.cumulative_score:.2f}"
            )

        block_start = block_end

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
    debug_hours, total_score = replay_schedule(task_indices, tasks, initial_energy, max_energy)
    write_debug_log(log_path, schedule_path, tasks, debug_hours, total_score)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a competitive turn-taking weekly schedule.")
    parser.add_argument("input", type=Path, help="Path to a task definitions JSON file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("examples/competitive-schedule.json"),
        help="Path for the generated competitive schedule JSON file",
    )
    parser.add_argument("--initial-energy", type=int, default=0, help="Starting energy level")
    parser.add_argument("--max-energy", type=int, default=100, help="Maximum tracked energy level")
    parser.add_argument("--hours", type=int, default=DEFAULT_HORIZON_HOURS, help="Number of hours to schedule")
    parser.add_argument("--max-block-hours", type=int, default=6, help="Maximum hours a single agent can claim per turn")
    parser.add_argument(
        "--debug-log",
        type=Path,
        help="Optional path for a competitive replay log with score components after each task.",
    )
    args = parser.parse_args()

    if args.hours < 1 or args.hours > DEFAULT_HORIZON_HOURS:
        raise ValueError(f"--hours must be between 1 and {DEFAULT_HORIZON_HOURS}")
    if args.max_energy < 1:
        raise ValueError("--max-energy must be at least 1")
    if args.max_block_hours < 1:
        raise ValueError("--max-block-hours must be at least 1")

    tasks = load_task_definitions(args.input)
    task_indices = competitive_schedule(
        tasks=tasks,
        horizon_hours=args.hours,
        initial_energy=args.initial_energy,
        max_energy=args.max_energy,
        max_block_hours=args.max_block_hours,
    )
    schedule = build_week_json(task_indices, tasks)
    args.output.write_text(json.dumps(schedule, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}")
    if args.debug_log is not None:
        generate_debug_log(args.input, args.output, args.debug_log, args.initial_energy, args.max_energy)
        print(f"Wrote debug log {args.debug_log}")


if __name__ == "__main__":
    main()
