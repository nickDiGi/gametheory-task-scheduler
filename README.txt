Game-Theoretic Personal Task Allocation Framework
==============================

Overview
--------
This project compares two ways of building a weekly schedule from the same task
definition file:

1. An optimal scheduler, which searches for a high-utility schedule using the
   utility and energy rules in modules/optimize_schedule.py.
2. A competitive scheduler, which treats each task domain as a selfish agent
   competing for calendar time.

The project generates schedule JSON files, HTML calendar views, debug logs, and
a final comparison report showing utility, burnout risk, fairness, and the
"Price of Anarchy" between the optimal and competitive schedules.

Quick Start
-----------
From the top-level gametheory2 directory, run:

  python schedule_generator.py

IMPORTANT NOTE: The optimal scheduler uses a dynamic programming approach that
can take *up to 10 minutes* to discover the ideal schedule. Please be patient.

This generates:

  outputs/optimal-schedule.json
  outputs/optimal-schedule.html
  outputs/optimal-schedule-debug.log
  outputs/competitive-schedule.json
  outputs/competitive-schedule.html
  outputs/competitive-schedule-debug.log
  outputs/schedule-comparison.json
  outputs/schedule-comparison.html

To view the generated schedules and comparison results,
open these HTML files in a browser:

  outputs/optimal-schedule.html
  outputs/competitive-schedule.html
  outputs/schedule-comparison.html


Directory Layout
----------------
inputs/
  task-definitions.json
    The source task definitions used by both schedulers.

modules/
  optimize_schedule.py
    Generates the optimal utility-maximizing schedule.

  competitive_schedule.py
    Generates a game-theoretic competitive schedule where task domains act as
    independent agents.

  render_schedule.py
    Renders a schedule JSON file as a weekly calendar HTML page.

  compare_schedules.py
    Compares optimal and competitive schedule JSON files and writes summary
    metrics to schedule-comparison.json.

  render_schedule_comparison.py
    Renders schedule-comparison.json as an HTML report.

outputs/
  Generated JSON, HTML, and debug log files.

schedule_generator.py
  Top-level wrapper that runs the full generation pipeline.

Main Wrapper
------------
schedule_generator.py regenerates the complete output set.

Command:

  python schedule_generator.py

Arguments:

  --task-definitions PATH
    Task definition JSON file.
    Default: inputs/task-definitions.json

  --output-dir PATH
    Directory for generated files.
    Default: outputs

  --initial-energy INTEGER
    Starting energy level.
    Default: 0

  --max-energy INTEGER
    Maximum tracked energy level.
    Default: 100

  --hours INTEGER
    Number of hours to schedule.
    Default: 168

  --state-limit INTEGER
    Maximum dynamic-programming states retained per hour by the optimal
    scheduler. Use 0 for exhaustive search.
    Default: 15000

  --max-block-hours INTEGER
    Maximum competitive block size per claim.
    Default: 6

Module Commands
---------------
modules/optimize_schedule.py

  Generates the optimal schedule JSON.

  Example:
    python modules/optimize_schedule.py inputs/task-definitions.json --debug-log outputs/optimal-schedule-debug.log

  Arguments:
    input
      Path to a task definitions JSON file.

    -o, --output PATH
      Output schedule JSON path.
      Default: outputs/optimal-schedule.json

    --initial-energy INTEGER
      Starting energy level.
      Default: 0

    --max-energy INTEGER
      Maximum tracked energy level.
      Default: 100

    --hours INTEGER
      Number of hours to schedule.
      Default: 168

    --state-limit INTEGER
      Maximum DP states retained per hour. Use 0 for exhaustive search.
      Default: 15000

    --debug-log PATH
      Optional debug log output path.

modules/competitive_schedule.py

  Generates a competitive schedule JSON and optional competitive debug log.

  Example:
    python modules/competitive_schedule.py inputs/task-definitions.json --debug-log outputs/competitive-schedule-debug.log

  Arguments:
    input
      Path to a task definitions JSON file.

    -o, --output PATH
      Output schedule JSON path.
      Default: outputs/competitive-schedule.json

    --initial-energy INTEGER
      Starting energy level.
      Default: 0

    --max-energy INTEGER
      Maximum tracked energy level.
      Default: 100

    --hours INTEGER
      Number of hours to schedule.
      Default: 168

    --max-block-hours INTEGER
      Maximum hours a single agent can claim per turn.
      Default: 6

    --debug-log PATH
      Optional competitive debug log output path.

modules/render_schedule.py

  Renders a weekly schedule JSON file as an HTML calendar.

  Examples:
    python modules/render_schedule.py outputs/optimal-schedule.json -o outputs/optimal-schedule.html
    python modules/render_schedule.py outputs/competitive-schedule.json -o outputs/competitive-schedule.html

  Arguments:
    input
      Path to a weekly schedule JSON file.

    -o, --output PATH
      Output HTML path. Defaults to the input filename with .html.

    --task-definitions PATH
      Optional task definitions file used to color tasks by domain.
      If omitted, the renderer looks for inputs/task-definitions.json.

modules/compare_schedules.py

  Compares the optimal and competitive schedule JSON files.

  Example:
    python modules/compare_schedules.py

  Arguments:
    --task-definitions PATH
      Task definition JSON file.
      Default: inputs/task-definitions.json

    --optimal PATH
      Optimal schedule JSON file.
      Default: outputs/optimal-schedule.json

    --competitive PATH
      Competitive schedule JSON file.
      Default: outputs/competitive-schedule.json

    -o, --output PATH
      Output comparison JSON path.
      Default: outputs/schedule-comparison.json

    --initial-energy INTEGER
      Starting energy level used for replay.
      Default: 0

    --max-energy INTEGER
      Maximum tracked energy level used for replay.
      Default: 100

modules/render_schedule_comparison.py

  Renders schedule-comparison.json as an HTML report.

  Example:
    python modules/render_schedule_comparison.py outputs/schedule-comparison.json -o outputs/schedule-comparison.html

  Arguments:
    input
      Path to schedule-comparison.json.

    -o, --output PATH
      Output HTML path. Defaults to the input filename with .html.

Input File
----------
inputs/task-definitions.json contains task definitions grouped by domain. The
current domains are:

  study, career, chores, social, hobbies, health, rest

Each task can define:

  name
  min_duration
  max_duration
  min_daily_hours
  max_daily_hours
  min_weekly_hours
  max_weekly_hours
  deadline
  ideal_schedule_time
  energy_demand
  base_utility

Output Notes
------------
The generated schedule JSON files use this format:

  {
    "week": [
      {
        "day": "Monday",
        "tasks": [
          { "name": "Sleep", "start": "00:00", "end": "06:00" }
        ]
      }
    ]
  }

Times use 24-hour HH:MM format.


Recommended Workflow
--------------------
1. Edit inputs/task-definitions.json.
2. Run:

     python schedule_generator.py

3. Open outputs/schedule-comparison.html to compare the two scheduling systems.
4. Open outputs/optimal-schedule.html or outputs/competitive-schedule.html to
   inspect the calendars directly.


Future Work
---------------
TODO: Create a HTML input form that allows the user to define tasks without interacting with the task-definitions.json file directly.
