#!/usr/bin/env python3
"""Render a weekly schedule JSON file as a 7-day HTML calendar."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Iterable


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MINUTES_PER_DAY = 24 * 60


@dataclass(frozen=True)
class Task:
    name: str
    start: int
    end: int


@dataclass(frozen=True)
class DaySchedule:
    day: str
    tasks: list[Task]


def parse_time(value: str) -> int:
    try:
        hour_text, minute_text = value.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    except ValueError as exc:
        raise ValueError(f"Invalid time {value!r}; expected HH:MM") from exc

    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Invalid time {value!r}; expected a 24-hour clock value")

    return hour * 60 + minute


def format_time(minutes: int) -> str:
    hour = (minutes // 60) % 24
    minute = minutes % 60
    return f"{hour:02d}:{minute:02d}"


def load_schedule(path: Path) -> list[DaySchedule]:
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    raw_week = data.get("week")
    if not isinstance(raw_week, list):
        raise ValueError("Schedule JSON must contain a top-level 'week' list")

    days: list[DaySchedule] = []
    for raw_day in raw_week:
        if not isinstance(raw_day, dict):
            raise ValueError("Each week entry must be an object")

        day_name = raw_day.get("day")
        raw_tasks = raw_day.get("tasks")
        if day_name not in DAYS:
            raise ValueError(f"Unexpected day label {day_name!r}")
        if not isinstance(raw_tasks, list):
            raise ValueError(f"{day_name} must contain a 'tasks' list")

        tasks: list[Task] = []
        for raw_task in raw_tasks:
            if not isinstance(raw_task, dict):
                raise ValueError(f"{day_name} contains a task that is not an object")

            name = raw_task.get("name")
            start = raw_task.get("start")
            end = raw_task.get("end")
            if not all(isinstance(value, str) for value in [name, start, end]):
                raise ValueError(f"{day_name} contains a task missing name/start/end strings")

            tasks.append(Task(name=name, start=parse_time(start), end=parse_time(end)))

        days.append(DaySchedule(day=day_name, tasks=tasks))

    day_names = [day.day for day in days]
    if day_names != DAYS:
        raise ValueError(f"Schedule days must be ordered exactly as: {', '.join(DAYS)}")

    validate_no_overlaps(days)
    return days


def load_task_domains(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("Task definition JSON must be an object keyed by domain")

    task_domains: dict[str, str] = {}
    for domain, raw_tasks in data.items():
        if not isinstance(raw_tasks, list):
            raise ValueError(f"Domain {domain!r} must contain a list of tasks")
        for raw_task in raw_tasks:
            if not isinstance(raw_task, dict) or not isinstance(raw_task.get("name"), str):
                raise ValueError(f"Domain {domain!r} contains a task without a string name")
            task_domains[raw_task["name"]] = domain

    return task_domains


def resolve_task_definitions_path(input_path: Path, explicit_path: Path | None) -> Path | None:
    if explicit_path is not None:
        return explicit_path

    candidates = [
        input_path.parent / "task-definitions.json",
        input_path.parent.parent / "inputs" / "task-definitions.json",
        Path("inputs/task-definitions.json"),
    ]
    for default_path in candidates:
        if default_path.exists():
            return default_path

    return None


def task_segments(task: Task) -> Iterable[tuple[int, int]]:
    if task.end > task.start:
        yield task.start, task.end
        return

    yield task.start, MINUTES_PER_DAY
    if task.end > 0:
        yield 0, task.end


def validate_no_overlaps(days: list[DaySchedule]) -> None:
    for day in days:
        segments: list[tuple[int, int, str]] = []
        for task in day.tasks:
            for start, end in task_segments(task):
                if start == end:
                    raise ValueError(f"{day.day}: {task.name} has zero duration")
                segments.append((start, end, task.name))

        segments.sort(key=lambda segment: (segment[0], segment[1]))
        for previous, current in zip(segments, segments[1:]):
            prev_start, prev_end, prev_name = previous
            cur_start, cur_end, cur_name = current
            if cur_start < prev_end:
                raise ValueError(
                    f"{day.day}: {cur_name} {format_time(cur_start)}-{format_time(cur_end)} "
                    f"overlaps {prev_name} {format_time(prev_start)}-{format_time(prev_end)}"
                )


def task_color(name: str, task_domains: dict[str, str]) -> str:
    domain = task_domains.get(name)
    palette = {
        "study": "#7c3aed",
        "career": "#2563eb",
        "chores": "#64748b",
        "social": "#dc2626",
        "hobbies": "#0f766e",
        "health": "#16a34a",
        "rest": "#d97706",
    }
    return palette.get(domain, "#475569")


def render_task(task: Task, segment_start: int, segment_end: int, task_domains: dict[str, str]) -> str:
    top = segment_start / MINUTES_PER_DAY * 100
    height = (segment_end - segment_start) / MINUTES_PER_DAY * 100
    color = task_color(task.name, task_domains)
    title = f"{task.name}, {format_time(task.start)} to {format_time(task.end)}"

    return f"""
            <article class="task" style="--top: {top:.5f}%; --height: {height:.5f}%; --color: {color};" title="{escape(title)}">
              <strong>{escape(task.name)}</strong>
              <span>{escape(format_time(task.start))} - {escape(format_time(task.end))}</span>
            </article>"""


def render_html(days: list[DaySchedule], source_name: str, task_domains: dict[str, str]) -> str:
    hour_rows = "\n".join(
        f'          <div class="time-label" style="grid-row: {hour + 2};">{hour:02d}:00</div>'
        for hour in range(24)
    )
    grid_lines = "\n".join(
        f'          <div class="hour-line" style="top: {hour / 24 * 100:.5f}%;"></div>'
        for hour in range(25)
    )
    day_columns = []
    for column, day in enumerate(days, start=2):
        tasks = "\n".join(
            render_task(task, segment_start, segment_end, task_domains)
            for task in day.tasks
            for segment_start, segment_end in task_segments(task)
        )
        day_columns.append(
            f"""
          <section class="day-column" style="grid-column: {column};">
            <h2>{escape(day.day)}</h2>
            <div class="day-body">
              {grid_lines}
              {tasks}
            </div>
          </section>"""
        )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Weekly Schedule</title>
  <style>
    :root {{
      color-scheme: light;
      --line: #d7dee8;
      --text: #172033;
      --muted: #65758b;
      --bg: #f7f8fb;
      --panel: #ffffff;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}

    * {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      min-width: 980px;
      background: var(--bg);
      color: var(--text);
    }}

    header {{
      padding: 24px 28px 14px;
    }}

    h1 {{
      margin: 0;
      font-size: 24px;
      font-weight: 750;
      letter-spacing: 0;
    }}

    .source {{
      margin-top: 6px;
      color: var(--muted);
      font-size: 13px;
    }}

    .calendar {{
      display: grid;
      grid-template-columns: 72px repeat(7, minmax(126px, 1fr));
      gap: 0;
      padding: 0 20px 28px;
    }}

    .time-axis {{
      display: grid;
      grid-template-rows: 44px repeat(24, 52px);
      padding-right: 10px;
    }}

    .time-label {{
      align-self: start;
      color: var(--muted);
      font-size: 12px;
      transform: translateY(-7px);
      text-align: right;
    }}

    .day-column {{
      min-width: 0;
      border-left: 1px solid var(--line);
    }}

    .day-column:last-child {{
      border-right: 1px solid var(--line);
    }}

    h2 {{
      height: 44px;
      margin: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      background: var(--panel);
      border-top: 1px solid var(--line);
      border-bottom: 1px solid var(--line);
      font-size: 14px;
      font-weight: 750;
      letter-spacing: 0;
    }}

    .day-body {{
      position: relative;
      height: 1248px;
      background: var(--panel);
      overflow: hidden;
    }}

    .hour-line {{
      position: absolute;
      left: 0;
      right: 0;
      border-top: 1px solid var(--line);
    }}

    .task {{
      position: absolute;
      top: var(--top);
      height: var(--height);
      left: 7px;
      right: 7px;
      padding: 6px 8px;
      border-left: 4px solid var(--color);
      border-radius: 6px;
      background: color-mix(in srgb, var(--color) 12%, white);
      color: #111827;
      box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--color) 25%, white);
      overflow: hidden;
    }}

    .task strong,
    .task span {{
      display: block;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      line-height: 1.2;
    }}

    .task strong {{
      font-size: 12px;
      font-weight: 750;
    }}

    .task span {{
      margin-top: 3px;
      color: #334155;
      font-size: 11px;
    }}

    @media print {{
      body {{
        min-width: 0;
        background: #ffffff;
      }}

      header {{
        padding: 12px 0 8px;
      }}

      .calendar {{
        padding: 0;
      }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>Weekly Schedule</h1>
    <div class="source">Generated from {escape(source_name)}</div>
  </header>

  <main class="calendar" aria-label="Seven day calendar">
    <aside class="time-axis" aria-hidden="true">
{hour_rows}
    </aside>
{''.join(day_columns)}
  </main>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a weekly schedule JSON file as HTML.")
    parser.add_argument("input", type=Path, help="Path to a weekly schedule JSON file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Path for the generated HTML file. Defaults to the input file name with .html.",
    )
    parser.add_argument(
        "--task-definitions",
        type=Path,
        help="Optional task definitions JSON file used to color tasks by domain.",
    )
    args = parser.parse_args()

    input_path = args.input
    output_path = args.output or input_path.with_suffix(".html")
    days = load_schedule(input_path)
    task_definition_path = resolve_task_definitions_path(input_path, args.task_definitions)
    task_domains = load_task_domains(task_definition_path)
    output_path.write_text(render_html(days, input_path.name, task_domains), encoding="utf-8")
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
