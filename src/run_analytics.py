"""
Step 4 + 5: Run every query in sql/queries.sql, save each result as a CSV,
and draw two simple charts.

WHY keep SQL in a .sql file instead of inside Python strings?
    Analysts can read, review and reuse the queries without touching Python,
    and you can paste any query straight into a SQLite tool to test it.

Run:
    python src/run_analytics.py
"""

import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to files only; no window needed (works on any machine)
import matplotlib.pyplot as plt  # noqa: E402  (must come after matplotlib.use)
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "shop.db"
QUERIES_PATH = ROOT / "sql" / "queries.sql"
OUTPUT_DIR = ROOT / "outputs"
CHART_DIR = OUTPUT_DIR / "charts"

# Chart styling: one calm blue for the data, gray for everything else, so the
# eye goes to the bars and not the decoration.
BAR_COLOR = "#257de0"
TEXT_COLOR = "#191919"
MUTED_COLOR = "#666666"
GRID_COLOR = "#e6e6e6"


def load_queries(path: Path) -> dict:
    """Split queries.sql into {name: sql} using the '-- name:' marker lines."""
    queries, current_name, lines = {}, None, []
    for line in path.read_text().splitlines():
        if line.strip().startswith("-- name:"):
            if current_name:
                queries[current_name] = "\n".join(lines)
            current_name, lines = line.split(":", 1)[1].strip(), []
        elif current_name:
            lines.append(line)
    if current_name:
        queries[current_name] = "\n".join(lines)
    return queries


def style_axes(ax, title, subtitle):
    ax.set_title(title, loc="left", fontsize=14, fontweight="bold", color=TEXT_COLOR, pad=22)
    ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=10, color=MUTED_COLOR)
    for side in ["top", "right", "left"]:
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID_COLOR)
    ax.tick_params(colors=MUTED_COLOR, length=0)
    ax.set_axisbelow(True)


def chart_monthly_revenue(df: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(10, 5))
    labels = pd.to_datetime(df["month"]).dt.strftime("%b")
    ax.bar(labels, df["net_revenue"], color=BAR_COLOR, width=0.65)
    style_axes(ax, "Monthly net revenue, 2025",
               "Paid orders only, refunded items excluded (CAD)")
    ax.yaxis.grid(True, color=GRID_COLOR, linewidth=0.8)
    ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("${x:,.0f}"))
    fig.tight_layout()
    fig.savefig(CHART_DIR / "monthly_revenue.png", dpi=150)
    plt.close(fig)


def chart_top_products(df: pd.DataFrame):
    df = df.sort_values("net_revenue")  # largest at the top of a horizontal chart
    fig, ax = plt.subplots(figsize=(10, 5.5))
    bars = ax.barh(df["product_name"], df["net_revenue"], color=BAR_COLOR, height=0.65)
    style_axes(ax, "Top 10 products by net revenue, 2025",
               "Paid orders only, refunded items excluded (CAD)")
    ax.xaxis.set_visible(False)  # values are labelled on the bars instead
    ax.tick_params(axis="y", colors=TEXT_COLOR)
    for bar, value in zip(bars, df["net_revenue"]):
        ax.text(bar.get_width() * 1.01, bar.get_y() + bar.get_height() / 2,
                f"${value:,.0f}", va="center", fontsize=9, color=MUTED_COLOR)
    ax.set_xlim(0, df["net_revenue"].max() * 1.12)
    fig.tight_layout()
    fig.savefig(CHART_DIR / "top_10_products.png", dpi=150)
    plt.close(fig)


def main():
    if not DB_PATH.exists():
        print("Database not found. Run `python src/pipeline.py` first.")
        return
    OUTPUT_DIR.mkdir(exist_ok=True)
    CHART_DIR.mkdir(exist_ok=True)

    results = {}
    conn = sqlite3.connect(DB_PATH)
    try:
        for name, sql in load_queries(QUERIES_PATH).items():
            df = pd.read_sql_query(sql, conn)
            df.to_csv(OUTPUT_DIR / f"{name}.csv", index=False)
            results[name] = df
            print(f"  {name:<32} {len(df):>3} rows -> outputs/{name}.csv")
    finally:
        conn.close()

    chart_monthly_revenue(results["monthly_revenue"])
    chart_top_products(results["top_10_products"])
    print("  charts -> outputs/charts/monthly_revenue.png, top_10_products.png")


if __name__ == "__main__":
    main()
