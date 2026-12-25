"""The graph: frequency on X and magnitude on Y. The window and the exported
images use the same drawing."""

from __future__ import annotations

from pathlib import Path

# savefig() loads these by name, which PyInstaller does not see.
import matplotlib.backends.backend_pdf  # noqa: F401
import matplotlib.backends.backend_svg  # noqa: F401
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .trace import QUANTITIES, Trace

# Validated for colour blindness in this order. White background, for reports.
COLORS = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")
INK, SECONDARY, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
IMAGE_FORMATS = (".png", ".svg", ".pdf")


def draw(figure: Figure, traces: list[tuple[Trace, str]], quantity: str, title: str = ""):
    """Draws the traces, each one with its colour. Returns the axes."""
    figure.clear()
    figure.set_facecolor("white")
    axes = figure.add_subplot()
    axes.set_facecolor("white")
    shown = [(trace, color) for trace, color in traces if trace.total]
    for trace, color in shown:
        freqs, values = trace.series(quantity)
        # One point alone, or between two gaps, has no line.
        axes.plot(freqs, values, color=color, linewidth=1.6, label=trace.name,
                  marker="o" if trace.total == 1 else None)
    if shown:
        low = min(trace.start_hz for trace, _ in shown) / 1e9
        high = max(trace.start_hz + (trace.total - 1) * trace.step_hz for trace, _ in shown) / 1e9
        if high > low:
            axes.set_xlim(low, high)
    else:
        axes.set_xlim(4, 8)
        axes.set_yticks([])
    if len(shown) > 1:
        axes.legend(frameon=False, fontsize=9, labelcolor=SECONDARY, loc="best")
    elif shown and not title:
        title = shown[0][0].name
    if title:
        axes.set_title(title, loc="left", color=INK, fontsize=11)
    if any(trace.simulated for trace, _ in shown):
        axes.set_title("SIMULATED DATA", loc="right", color=INK, fontsize=9, fontweight="bold")
    axes.set_xlabel("Frequency (GHz)", color=SECONDARY)
    axes.set_ylabel(QUANTITIES[quantity][1], color=SECONDARY)
    axes.grid(color=GRID, linewidth=0.8)
    axes.set_axisbelow(True)
    axes.tick_params(colors=SECONDARY, length=0)
    for side in ("top", "right"):
        axes.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axes.spines[side].set_color(AXIS)
    return axes


def save_image(path: str | Path, traces: list[tuple[Trace, str]], quantity: str,
               title: str = "") -> None:
    figure = Figure(figsize=(8, 4.5), layout="constrained")
    FigureCanvasAgg(figure)
    draw(figure, traces, quantity, title)
    figure.savefig(path, dpi=300)
