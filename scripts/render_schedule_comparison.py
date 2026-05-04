#!/usr/bin/env python3
"""Render schedule comparison metrics as an HTML report."""

from __future__ import annotations

import argparse
import json
from html import escape
from pathlib import Path
from typing import Any


DOMAIN_COLORS = {
    "study": "#7c3aed",
    "career": "#2563eb",
    "chores": "#64748b",
    "social": "#dc2626",
    "hobbies": "#0f766e",
    "health": "#16a34a",
    "rest": "#d97706",
}


def load_comparison(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    for key in ["optimal", "competitive", "schedule_deltas"]:
        if key not in data or not isinstance(data[key], dict):
            raise ValueError(f"Comparison JSON must contain a top-level {key!r} object")

    return data


def format_number(value: float | int) -> str:
    if isinstance(value, int) or float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}"


def format_percent(value: float | int) -> str:
    return f"{float(value) * 100:.1f}%"


def render_metric(label: str, value: str, note: str = "") -> str:
    note_html = f'<span class="metric-note">{escape(note)}</span>' if note else ""
    return f"""
          <div class="metric">
            <span class="metric-label">{escape(label)}</span>
            <strong>{escape(value)}</strong>
            {note_html}
          </div>"""


def render_domain_bars(domain_hours: dict[str, int]) -> str:
    max_hours = max(domain_hours.values()) if domain_hours else 1
    rows = []
    for domain, hours in sorted(domain_hours.items(), key=lambda item: item[1], reverse=True):
        width = 0 if max_hours == 0 else hours / max_hours * 100
        color = DOMAIN_COLORS.get(domain, "#475569")
        rows.append(
            f"""
            <div class="domain-row">
              <div class="domain-label">
                <span class="swatch" style="--color: {color};"></span>
                <span>{escape(domain.title())}</span>
              </div>
              <div class="bar-track" aria-hidden="true">
                <div class="bar-fill" style="--width: {width:.2f}%; --color: {color};"></div>
              </div>
              <strong>{hours}</strong>
            </div>"""
        )
    return "\n".join(rows)


def render_schedule_card(name: str, metrics: dict[str, Any]) -> str:
    domain_hours = metrics["domain_hours"]
    return f"""
      <section class="schedule-card">
        <div class="card-heading">
          <h2>{escape(name.title())}</h2>
          <span>{escape(name)} schedule</span>
        </div>
        <div class="metrics-grid">
{render_metric("Total Utility", format_number(metrics["total_schedule_utility"]), "higher is better")}
{render_metric("Burnout Risk", format_percent(metrics["burnout_risk"]), f'{metrics["hours_low_energy"]} low-energy hours')}
{render_metric("Domain Fairness", format_percent(metrics["domain_fairness_rating"]), "non-rest balance")}
        </div>
        <div class="domain-panel">
          <h3>Domain Hours</h3>
          {render_domain_bars(domain_hours)}
        </div>
      </section>"""


def render_price_of_anarchy(deltas: dict[str, Any]) -> str:
    efficient = str(deltas["more_efficient_schedule"]).title()
    burnout = str(deltas["higher_burnout_risk_schedule"]).title()
    return f"""
      <section class="poa">
        <div>
          <span class="eyebrow">Schedule Deltas</span>
          <h2>Price of Anarchy</h2>
        </div>
        <div class="poa-grid">
{render_metric("Efficiency Gap", format_number(deltas["efficiency_gap"]), f"more efficient: {efficient}")}
{render_metric("Burnout Risk Delta", format_percent(deltas["burnout_risk_delta"]), f"higher risk: {burnout}")}
{render_metric("More Efficient", efficient)}
{render_metric("Higher Burnout Risk", burnout)}
        </div>
      </section>"""


def render_html(data: dict[str, Any], source_name: str) -> str:
    optimal = data["optimal"]
    competitive = data["competitive"]
    deltas = data["schedule_deltas"]

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Schedule Comparison</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f6f7fb;
      --panel: #ffffff;
      --text: #172033;
      --muted: #667085;
      --line: #d8dee9;
      --accent: #0f766e;
      --accent-2: #2563eb;
      --warning: #b45309;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}

    * {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
    }}

    main {{
      max-width: 1180px;
      margin: 0 auto;
      padding: 32px 24px 44px;
    }}

    header {{
      display: flex;
      align-items: flex-end;
      justify-content: space-between;
      gap: 24px;
      padding-bottom: 22px;
      border-bottom: 1px solid var(--line);
    }}

    h1, h2, h3, p {{
      margin: 0;
      letter-spacing: 0;
    }}

    h1 {{
      font-size: 30px;
      line-height: 1.15;
      font-weight: 800;
    }}

    h2 {{
      font-size: 19px;
      font-weight: 800;
    }}

    h3 {{
      font-size: 13px;
      color: var(--muted);
      font-weight: 750;
      text-transform: uppercase;
    }}

    .source {{
      margin-top: 8px;
      color: var(--muted);
      font-size: 13px;
    }}

    .summary {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
      min-width: 320px;
    }}

    .summary-item {{
      padding: 12px 14px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: var(--panel);
    }}

    .summary-item span {{
      display: block;
      color: var(--muted);
      font-size: 12px;
    }}

    .summary-item strong {{
      display: block;
      margin-top: 4px;
      font-size: 15px;
    }}

    .cards {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 18px;
      margin-top: 24px;
    }}

    .schedule-card,
    .poa {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: 0 16px 38px rgba(15, 23, 42, 0.06);
    }}

    .schedule-card {{
      padding: 20px;
    }}

    .card-heading {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 18px;
    }}

    .card-heading span {{
      color: var(--muted);
      font-size: 13px;
    }}

    .metrics-grid {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 10px;
    }}

    .metric {{
      min-height: 96px;
      padding: 13px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fbfcfe;
    }}

    .metric-label,
    .metric-note {{
      display: block;
      color: var(--muted);
      font-size: 12px;
      line-height: 1.25;
    }}

    .metric strong {{
      display: block;
      margin: 8px 0 5px;
      font-size: 24px;
      line-height: 1;
    }}

    .domain-panel {{
      margin-top: 20px;
    }}

    .domain-panel h3 {{
      margin-bottom: 12px;
    }}

    .domain-row {{
      display: grid;
      grid-template-columns: 126px minmax(120px, 1fr) 36px;
      align-items: center;
      gap: 10px;
      min-height: 30px;
    }}

    .domain-label {{
      display: flex;
      align-items: center;
      min-width: 0;
      gap: 8px;
      font-size: 13px;
    }}

    .swatch {{
      width: 10px;
      height: 10px;
      border-radius: 50%;
      background: var(--color);
      flex: 0 0 auto;
    }}

    .bar-track {{
      height: 9px;
      overflow: hidden;
      border-radius: 999px;
      background: #eef2f7;
    }}

    .bar-fill {{
      width: var(--width);
      height: 100%;
      border-radius: inherit;
      background: var(--color);
    }}

    .domain-row strong {{
      text-align: right;
      font-size: 13px;
    }}

    .poa {{
      margin-top: 18px;
      padding: 22px;
      display: grid;
      grid-template-columns: 1fr minmax(340px, 0.7fr);
      gap: 24px;
      align-items: center;
      border-color: color-mix(in srgb, var(--warning) 30%, var(--line));
    }}

    .eyebrow {{
      display: block;
      margin-bottom: 7px;
      color: var(--warning);
      font-size: 12px;
      font-weight: 800;
      text-transform: uppercase;
    }}

    .poa h2 {{
      font-size: 25px;
    }}

    .poa-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }}

    @media (max-width: 900px) {{
      main {{
        padding: 24px 16px 36px;
      }}

      header,
      .cards,
      .poa {{
        grid-template-columns: 1fr;
      }}

      header {{
        display: block;
      }}

      .summary {{
        margin-top: 18px;
      }}
    }}

    @media (max-width: 620px) {{
      .summary,
      .metrics-grid,
      .poa-grid {{
        grid-template-columns: 1fr;
      }}

      .domain-row {{
        grid-template-columns: 112px minmax(80px, 1fr) 32px;
      }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <div>
        <h1>Schedule Comparison</h1>
        <p class="source">Generated from {escape(source_name)}</p>
      </div>
    </header>

    <section class="cards" aria-label="Schedule metrics">
{render_schedule_card("optimal", optimal)}
{render_schedule_card("competitive", competitive)}
    </section>

{render_price_of_anarchy(deltas)}
  </main>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Render schedule comparison JSON as HTML.")
    parser.add_argument("input", type=Path, help="Path to schedule-comparison.json")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Path for the generated HTML file. Defaults to the input file name with .html.",
    )
    args = parser.parse_args()

    output_path = args.output or args.input.with_suffix(".html")
    data = load_comparison(args.input)
    output_path.write_text(render_html(data, args.input.name), encoding="utf-8")
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
