#!/usr/bin/env python3
"""Draw the archived QEMU guest contrasts as a standalone SVG (ReportLab)."""

from argparse import ArgumentParser
from math import ceil
from pathlib import Path
from statistics import mean

from reportlab.graphics import renderSVG
from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, String
from reportlab.lib.colors import HexColor

from experiment import read_json

INK = HexColor("#182536")
GRID = HexColor("#d4dce5")
BLUE = HexColor("#175d97")
ORANGE = HexColor("#b54e24")
GREEN = HexColor("#247458")


def text(drawing, x, y, value, size=10, color=INK, anchor="start", bold=False):
    drawing.add(String(x, y, value, fontSize=size, fillColor=color, textAnchor=anchor,
                       fontName="Helvetica-Bold" if bold else "Helvetica"))


def axis(drawing, lo, hi, left, right, bottom, top):
    def at(value):
        return left + (right - left) * (value - lo) / (hi - lo)

    for step in range(5):
        value = lo + (hi - lo) * step / 4
        x = at(value)
        drawing.add(Line(x, bottom, x, top, strokeColor=GRID, strokeWidth=0.65))
        text(drawing, x, bottom - 15, f"{value:g}", 9, anchor="middle")
    return at


def b_panel(drawing, pairs):
    rows = []
    for pair in pairs:
        cfg = pair["config"]
        if cfg["case"] == "B" and cfg["long_pct"] == 20:
            comparison = next(c for c in pair["comparisons"]
                              if c["baseline"] == "fcfs" and c["policy"] == "sjf")
            stats = comparison["metrics"]["workload.wait.mean"]
            rows.append((cfg["rho"], stats, stats["clean"]))
    rows.sort()
    points = [abs(x) / 1000 for _, all_runs, clean in rows for stats in (all_runs, clean)
              for x in (stats["ci95"] or [stats["mean"]]) if x is not None]
    stop = max(2, ceil(max(points) / 2) * 2)
    left, right = 92, 390
    at = axis(drawing, -stop, stop, left, right, 80, 213)
    drawing.add(Line(at(0), 80, at(0), 213, strokeColor=INK, strokeWidth=1))
    text(drawing, 30, 245, "B   Online 80/20", 14, bold=True)
    text(drawing, 30, 226, "SJF minus FCFS mean queue wait by target load")
    for index, (rho, all_runs, clean) in enumerate(rows):
        y = 198 - 34 * index
        text(drawing, 34, y - 3, f"{rho:g}")
        for offset, color, stats in ((5, BLUE, all_runs), (-5, ORANGE, clean)):
            if stats["mean"] is None:
                continue
            height = y + offset
            if stats["ci95"] is not None:
                low, high = (at(v / 1000) for v in stats["ci95"])
                drawing.add(Line(low, height, high, height, strokeColor=color, strokeWidth=1.4))
            x = at(stats["mean"] / 1000)
            drawing.add(Circle(x, height, 3, strokeColor=None, fillColor=color))
    text(drawing, 241, 46, "Paired difference (ms)", anchor="middle")
    text(drawing, 34, 22, "All seeds", 9, BLUE)
    text(drawing, 103, 22, "Clean pairs", 9, ORANGE)
    text(drawing, 182, 22, "Bars show seed-level 95% t intervals", 9)


def d_panel(drawing, summaries):
    stress = [row for row in summaries if row["config"]["case"] == "D"]
    axis_scale = stress[0]["clock"]["units_per_tick"] * stress[0]["config"]["s0"]
    policies = ["fcfs", "sjf"] + [f"aging-{steps * axis_scale}" for steps in (5, 20, 100)]
    labels = ("FCFS", "SJF", "aging 5 s0", "aging 20 s0", "aging 100 s0")
    rows = [[row["groups"]["long"]["wait"]["max"] / 1000 for row in stress
             if row["policy"] == policy and row["groups"]["long"]["wait"]["max"] is not None]
            for policy in policies]
    end = max(20, ceil(max(value for values in rows for value in values) / 20) * 20)
    at = axis(drawing, 0, end, 512, 800, 80, 213)
    text(drawing, 432, 245, "D   Starvation pressure", 14, bold=True)
    text(drawing, 432, 226, "One tracked long job per seed and strategy")
    for index, (label, values) in enumerate(zip(labels, rows)):
        y = 199 - 26 * index
        text(drawing, 434, y - 3, label)
        if not values:
            continue
        for j, value in enumerate(values):
            drawing.add(Circle(at(value), y + 2 * (j - (len(values) - 1) / 2), 2.5,
                               strokeColor=None, fillColor=BLUE))
        x = at(mean(values))
        drawing.add(Line(x, y - 8, x, y + 8, strokeColor=ORANGE, strokeWidth=1.4))
    text(drawing, 656, 46, "Long job queue wait after drain (ms)", anchor="middle")
    text(drawing, 434, 22, "Seed observations", 9, BLUE)
    text(drawing, 532, 22, "Seed mean", 9, ORANGE)


def draw(analysis, output):
    figure = Drawing(830, 285)
    b_panel(figure, read_json(analysis / "paired.json"))
    d_panel(figure, read_json(analysis / "summaries.json"))
    output.write_text(renderSVG.drawToString(figure), encoding="utf-8", newline="\n")


def long_tail_panel(drawing, tails, group, metric, left, title):
    labels = (("fcfs", BLUE), ("sjf", ORANGE), ("aging-204800", GREEN))
    rows = {}
    for policy, _ in labels:
        rows[policy] = sorted((row["config"]["rho"], row["groups"][group][metric]["p99"] / 1000)
                              for row in tails if row["policy"] == policy)
    ymax = max(50, 50 * ceil(max(v for row in rows.values() for _, v in row) / 50))
    x_positions = {rho: left + 55 + 79 * i for i, (rho, _) in enumerate(rows["fcfs"])}
    bottom, top = 65, 228
    for i in range(6):
        y = bottom + (top - bottom) * i / 5
        drawing.add(Line(left + 35, y, left + 322, y, strokeColor=GRID, strokeWidth=0.65))
        text(drawing, left + 30, y - 3, f"{ymax * i / 5:g}", 9, anchor="end")
    for rho, x in x_positions.items():
        text(drawing, x, bottom - 16, f"{rho:g}", 9, anchor="middle")
    for policy, color in labels:
        points = [(x_positions[rho], bottom + (top - bottom) * value / ymax)
                  for rho, value in rows[policy]]
        drawing.add(PolyLine(points, strokeColor=color, strokeWidth=1.6))
        for x, y in points:
            drawing.add(Circle(x, y, 3, strokeColor=None, fillColor=color))
    text(drawing, left + 8, 248, title, 13, bold=True)
    text(drawing, left + 180, 31, "Target load", anchor="middle")


def draw_long_b(analysis, output):
    tails = read_json(analysis / "pooled-tails.json")
    drawing = Drawing(770, 310)
    text(drawing, 24, 281, "B   Long-window pooled tails", 15, bold=True)
    text(drawing, 430, 281, "FCFS", 10, BLUE)
    text(drawing, 485, 281, "SJF", 10, ORANGE)
    text(drawing, 535, 281, "SJF + aging 20 s0", 10, GREEN)
    long_tail_panel(drawing, tails, "workload", "turnaround", 22, "All admitted work: P99 turnaround (ms)")
    long_tail_panel(drawing, tails, "long", "wait", 395, "Long jobs: P99 queue wait (ms)")
    output.write_text(renderSVG.drawToString(drawing), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("analysis", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--long-b", action="store_true")
    args = parser.parse_args()
    plot = draw_long_b if args.long_b else draw
    plot(args.analysis, args.output)
