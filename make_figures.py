"""Turn results.json (from experiments.py) into charts and Markdown tables.

Usage:
    python make_figures.py results.json            # writes figures/*.png and figures/tables.md

Requires matplotlib (python -m pip install matplotlib).
"""

import json
import os
import sys

import matplotlib

matplotlib.use("Agg")  # no window needed
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402

OUT_DIR = "figures"
COLORS = {"a": "#3b6fb6", "b": "#d9822b", "draw": "#9aa0a6", "target": "#c0392b"}
LABEL = {"easy": "Easy", "medium": "Medium", "hard": "Hard",
         "random": "Random", "greedy": "Greedy"}


def setup_axes(ax, title, ylabel):
    ax.set_title(title, fontsize=12, fontweight="bold", loc="left")
    ax.set_ylabel(ylabel)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.3)
    ax.set_axisbelow(True)


def win_rate_chart(matchups, path):
    fig, ax = plt.subplots(figsize=(8, 4.2))
    names = [f"{LABEL[m['players'][0]]}\nvs {LABEL[m['players'][1]]}" for m in matchups]
    a = [100 * m["wins"][m["players"][0]] / m["games"] for m in matchups]
    b = [100 * m["wins"][m["players"][1]] / m["games"] for m in matchups]
    d = [100 * m["draws"] / m["games"] for m in matchups]
    x = range(len(matchups))
    ax.bar(x, a, color=COLORS["a"], label="first-named player wins")
    ax.bar(x, b, bottom=a, color=COLORS["b"], label="second-named player wins")
    ax.bar(x, d, bottom=[i + j for i, j in zip(a, b)], color=COLORS["draw"], label="draws")
    for i, (m, va, vb) in enumerate(zip(matchups, a, b)):
        pa, pb = (LABEL[p] for p in m["players"])
        if va >= 8:
            ax.text(i, va / 2, f"{pa}\n{va:.0f}%", ha="center", va="center", color="white", fontsize=9)
        if vb >= 8:
            ax.text(i, va + vb / 2, f"{pb}\n{vb:.0f}%", ha="center", va="center", color="white", fontsize=9)
    ax.set_xticks(list(x), names)
    ax.set_ylim(0, 100)
    setup_axes(ax, "Win share per matchup", "% of games")
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=3)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def strength_chart(matchups, path):
    targets = {"random": 90, "greedy": 70}
    rows = [m for m in matchups if "hard" in m["players"]
            and any(p in targets for p in m["players"])]
    fig, ax = plt.subplots(figsize=(5.5, 3.6))
    for i, m in enumerate(rows):
        opponent = [p for p in m["players"] if p != "hard"][0]
        rate = 100 * m["win_rates"]["hard"]
        ax.bar(i, rate, color=COLORS["a"], width=0.55)
        ax.text(i, rate + 1.5, f"{rate:.0f}%", ha="center", fontsize=10)
        ax.hlines(targets[opponent], i - 0.38, i + 0.38, color=COLORS["target"],
                  linestyles="--", linewidth=2)
        ax.text(i + 0.4, targets[opponent], f"target {targets[opponent]}%",
                color=COLORS["target"], va="center", fontsize=8)
    ax.set_xticks(range(len(rows)),
                  [f"Hard vs {LABEL[[p for p in m['players'] if p != 'hard'][0]]}" for m in rows])
    ax.set_ylim(0, 110)
    ax.set_xlim(-0.6, len(rows) - 0.1)
    setup_axes(ax, "Hard AI strength targets", "Hard win rate (%)")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def pruning_chart(pruning, path):
    rows = pruning["per_position"]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    x = range(1, len(rows) + 1)
    w = 0.4
    ax.bar([i - w / 2 for i in x], [r["nodes_without_alpha_beta"] for r in rows], w,
           color=COLORS["b"], label="plain minimax")
    ax.bar([i + w / 2 for i in x], [r["nodes_with_alpha_beta"] for r in rows], w,
           color=COLORS["a"], label="alpha-beta")
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xticks(list(x))
    ax.set_xlabel("test position")
    setup_axes(ax, f"Nodes searched at depth {pruning['depth_plies']} (log scale)", "nodes")
    ax.legend(frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.2))
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def depth_chart(hard, path):
    hist = {int(k): v for k, v in hard["depth_histogram"].items()}
    fig, ax = plt.subplots(figsize=(5, 3.3))
    keys = sorted(hist)
    ax.bar([str(k) for k in keys], [hist[k] for k in keys], color=COLORS["a"], width=0.55)
    ax.set_xlabel("deepest fully completed depth (plies)")
    setup_axes(ax, f"Hard AI depth within {hard['time_limit_seconds']:.0f} s "
                   f"(avg {hard['average_depth_reached']:.2f})", "positions")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def tables(report):
    lines = ["## Win rates", "",
             "| Matchup | Games | Wins (A) | Wins (B) | Draws | Win rate A | Win rate B | Avg plies |",
             "|---|---|---|---|---|---|---|---|"]
    for m in report["matchups"]:
        a, b = m["players"]
        lines.append(f"| {LABEL[a]} vs {LABEL[b]} | {m['games']} | {m['wins'][a]} | {m['wins'][b]} | "
                     f"{m['draws']} | {100 * m['win_rates'][a]:.0f}% | {100 * m['win_rates'][b]:.0f}% | "
                     f"{m['average_plies']:.1f} |")
    p = report["alpha_beta_node_counts"]
    lines += ["", "## Alpha-beta pruning", "",
              "| Positions | Depth | Avg nodes (plain) | Avg nodes (alpha-beta) | Saving | Same move |",
              "|---|---|---|---|---|---|",
              f"| {p['positions']} | {p['depth_plies']} | {p['average_nodes_without_alpha_beta']:.0f} | "
              f"{p['average_nodes_with_alpha_beta']:.0f} | {p['average_saving_percent']:.1f}% | "
              f"{p['same_move_count']}/{p['positions']} |"]
    h = report["hard_iterative_deepening"]
    lines += ["", "## Hard iterative deepening", "",
              "| Positions | Time limit | Avg depth | Min | Max | Avg time | Max time |",
              "|---|---|---|---|---|---|---|",
              f"| {h['positions']} | {h['time_limit_seconds']} s | {h['average_depth_reached']:.2f} | "
              f"{h['minimum_depth_reached']} | {h['maximum_depth_reached']} | "
              f"{h['average_elapsed_seconds']:.2f} s | {h['maximum_elapsed_seconds']:.2f} s |"]
    return "\n".join(lines) + "\n"


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "results.json"
    with open(path, encoding="utf-8") as f:
        report = json.load(f)
    os.makedirs(OUT_DIR, exist_ok=True)
    win_rate_chart(report["matchups"], os.path.join(OUT_DIR, "win_rates.png"))
    strength_chart(report["matchups"], os.path.join(OUT_DIR, "strength_targets.png"))
    pruning_chart(report["alpha_beta_node_counts"], os.path.join(OUT_DIR, "alpha_beta_nodes.png"))
    depth_chart(report["hard_iterative_deepening"], os.path.join(OUT_DIR, "hard_depth.png"))
    with open(os.path.join(OUT_DIR, "tables.md"), "w", encoding="utf-8") as f:
        f.write(tables(report))
    print(f"Wrote charts and tables to {OUT_DIR}/")


if __name__ == "__main__":
    main()
