"""Dependency-free SVG summaries of measured replay outputs."""

from math import ceil
from typing import Any
from xml.sax.saxutils import escape

from .contracts import Feature
from .controller import Trace


def accuracy_cost(rows: list[dict[str, Any]], labels: dict[str, str]) -> str:
    """Use linear scales and measured mean query cost, including overlapping points."""
    budgets: list[int] = sorted({r["budget"] for r in rows})
    values = {(r["method"], r["budget"]): r for r in rows}
    if (
        not budgets
        or len(rows) != len(values)
        or set(values) != {(m, b) for m in labels for b in budgets}
        or any(r["queries"] != r["budget"] or not 0 <= r["top1"] <= 1 for r in rows)
    ):
        raise ValueError("invalid accuracy-cost series")
    extent: int = max(10, ceil(max(r["top1"] for r in rows) * 10) * 10)

    def x(b: int) -> float:
        return 78 + 544 * (b - budgets[0]) / max(1, budgets[-1] - budgets[0])

    def y(v: float) -> float:
        return 405 - 280 * v * 100 / extent

    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="940" height="508" viewBox="0 0 940 508">',
        "<title>Train Ticket top-1 service accuracy by CPU query cost</title>",
        '<rect width="100%" height="100%" fill="#f8fafc"/>',
        '<g font-family="Segoe UI, sans-serif" fill="#14263c">',
        '<text x="30" y="40" font-size="23" font-weight="600">Train Ticket · Accuracy versus query cost</text>',
        '<text x="30" y="68" font-size="15">45 training incidents · 41 candidate services · 5 grouped folds · known onset</text>',
        '<g font-size="14" fill="#43566c">',
        '<text x="30" y="102">Top-1 accuracy</text>',
        '<text x="675" y="102">Ranker</text><text x="905" y="102" text-anchor="end">At 41</text>',
    ]
    for tick in range(0, extent + 1, 10):
        ty = y(tick / 100)
        svg.extend(
            [
                f'<path d="M78 {ty:.2f}H622" stroke="#ced8e4"/>',
                f'<text x="62" y="{ty + 5:.2f}" text-anchor="end">{tick}%</text>',
            ]
        )
    for b in budgets:
        svg.append(f'<text x="{x(b):.2f}" y="430" text-anchor="middle">{b}</text>')
    svg.append(
        '<text x="350" y="456" text-anchor="middle">Paid CPU queries per incident</text></g>'
    )
    styles = [
        ("#005eb8", "none"),
        ("#bc4e00", "9 4"),
        ("#08775c", "3 3"),
        ("#8149aa", "10 3 2 3"),
        ("#5b6476", "5 5"),
    ]
    for i, (method, (color, dash)) in enumerate(zip(labels, styles, strict=True)):
        label = escape(labels[method])
        points = [(x(b), y(values[method, b]["top1"])) for b in budgets]
        coords = " ".join(f"{px:.2f},{py:.2f}" for px, py in points)
        ly = 143 + i * 53
        svg.extend(
            [
                f'<g stroke="{color}" fill="none" stroke-width="3" stroke-dasharray="{dash}">',
                f'<polyline points="{coords}"/><path d="M675 {ly}h33"/></g>',
                f'<text x="718" y="{ly + 5}" font-size="14">{label}</text>',
                f'<text x="905" y="{ly + 5}" text-anchor="end" font-size="14" fill="{color}" font-weight="600">{values[method, budgets[-1]]["top1"]:.1%}</text>',
            ]
        )
        for b, (px, py) in zip(budgets, points, strict=True):
            svg.append(
                f'<circle cx="{px:.2f}" cy="{py:.2f}" r="4" fill="{color}" stroke="white"><title>{label} · {b} queries · {values[method, b]["top1"]:.1%}</title></circle>'
            )
    svg.append(
        '<text x="30" y="488" fill="#43566c" font-size="14">Three random orders per incident at 5–30 queries. All services queried once at 41. The initial graph is outside the tariff.</text></g></svg>'
    )
    return "\n".join(svg)


def chart(trace: Trace) -> str:
    services = trace.spec.allowed_service_ids
    records = {(e.query.service_id, e.query.feature): e for e in trace.evidence}
    height = 158 + 50 * len(services)
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{height}" viewBox="0 0 900 {height}">',
        "<title>Acquired synthetic medians by inventory position</title>",
        '<rect width="100%" height="100%" fill="#f7fafc"/>',
        '<g font-family="Segoe UI, sans-serif" fill="#14263c" font-size="14">',
        '<text x="30" y="36" font-size="22" font-weight="600">Synthetic replay · acquired medians</text>',
        f'<text x="30" y="64">{trace.policy} policy · seed {trace.seed} · inventory order</text>',
    ]
    for i, (color, label) in enumerate((("#526d8a", "Before alert"), ("#007961", "After alert"))):
        x = 585 + i * 150
        elements.append(f'<rect x="{x}" y="31" width="12" height="12" fill="{color}"/>')
        elements.append(f'<text x="{x + 18}" y="42">{label}</text>')
    panels: tuple[tuple[Feature, str], ...] = (("latency", "Latency (ms)"), ("cpu", "CPU (ratio)"))
    for j, (feature, title) in enumerate(panels):
        x = 30 + 425 * j
        elements.append(f'<text x="{x}" y="106" font-weight="600">{title}</text>')
        scale = max(
            [1.0]
            + [
                v
                for (_, f), e in records.items()
                if f == feature
                for v in (e.summary.before, e.summary.after)
                if v is not None
            ]
        )
        for i, sid in enumerate(services):
            y = 136 + i * 50
            elements.append(f'<text x="{x}" y="{y + 8}">S{i + 1}</text>')
            e = records.get((sid, feature))
            if not e or e.availability != "observed":
                label = "Unavailable" if e else "Unqueried"
                elements.append(f'<text x="{x + 45}" y="{y + 8}" fill="#52657b">{label}</text>')
                continue
            for k, (v, color) in enumerate(
                ((e.summary.before, "#526d8a"), (e.summary.after, "#007961"))
            ):
                assert v is not None
                w = 260 * v / scale
                top = y - 12 + 17 * k
                elements.append(
                    f'<rect x="{x + 45}" y="{top}" width="{w:.2f}" height="11" fill="{color}"/>'
                )
                elements.append(f'<text x="{x + 52 + w:.2f}" y="{top + 11}">{v:g}</text>')
    return "\n".join([*elements, "</g></svg>"])


def paired_chart(rows: list[dict[str, Any]], *, tabular: bool = False) -> str:
    """Plot grouped intervals around zero in percentage points."""
    key_name = "xgboost_minus_logistic" if tabular else "mad_minus_baro_top1"
    title = "XGBoost minus logistic regression" if tabular else "median-MAD minus BARO score"
    favored = "logistic regression" if tabular else "BARO"
    return interval_chart(
        rows,
        key_name,
        title,
        "RE1-OB training only · 75 incidents · 15 configuration groups · oracle onset",
        "Schedule",
        [f"{r['budget']} credits · {r['policy']}" for r in rows],
        f"Negative values favor {favored}. Intervals resample entire configuration groups.",
    )


def interval_chart(
    rows: list[dict[str, Any]],
    key_name: str,
    title: str,
    subtitle: str,
    heading: str,
    labels: list[str],
    caption: str,
    *,
    outcome: str = "Top-1 difference",
) -> str:
    """Draw signed comparisons with one shared zero and scale."""
    if not rows or len(rows) != len(labels):
        raise ValueError("missing chart rows or labels")
    extent = max(abs(row[k]) for row in rows for k in ("low", "high", key_name))
    bound = max(5, ceil(extent * 20) * 5)
    scale = 200 / bound
    bottom = 122 + len(rows) * 51
    height = bottom + 55
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="920" height="{height}" viewBox="0 0 920 {height}">',
        f"<title>{escape(subtitle.split(' ')[0])} training cases. Paired {escape(outcome.lower())} in percentage points.</title>",
        '<rect width="100%" height="100%" fill="#f6f9fc"/>',
        '<g font-family="Segoe UI, sans-serif" fill="#14263c">',
        f'<text x="26" y="35" font-size="21" font-weight="600">{escape(outcome)} · {escape(title)}</text>',
        f'<text x="26" y="61" font-size="14">{escape(subtitle)}</text>',
        '<g font-size="14" fill="#415873">',
        f'<text x="26" y="97">{escape(heading)}</text>',
        '<text x="669" y="97">Difference [95% interval]</text>',
    ]
    for tick in (-bound, 0, bound):
        x = 415 + tick * scale
        color = "#64748b" if tick == 0 else "#d2dce6"
        svg.extend(
            [
                f'<text x="{x}" y="97" text-anchor="middle">{tick} pp</text>',
                f'<path d="M{x} 107V{bottom - 6}" stroke="{color}" stroke-dasharray="4 3"/>',
            ]
        )
    svg.append('</g><g font-size="15">')
    for i, row in enumerate(rows):
        y = 135 + 51 * i
        low, high, value = (100 * row[key] for key in ("low", "high", key_name))
        left, right, center = (415 + x * scale for x in (low, high, value))
        label = escape(labels[i])
        svg.extend(
            [
                f'<text x="26" y="{y + 5}">{label}</text>',
                f'<path d="M{left:.2f} {y}H{right:.2f} M{left:.2f} {y - 6}v12 M{right:.2f} {y - 6}v12" stroke="#08796a" stroke-width="2.5"/>',
                f'<circle cx="{center:.2f}" cy="{y}" r="6" fill="#08796a"/>',
                f'<text x="669" y="{y + 5}">{value:+.1f} [{low:+.1f}, {high:+.1f}] pp</text>',
            ]
        )
    svg.append(
        f'<text x="26" y="{bottom + 24}" fill="#415873" font-size="14">{escape(caption)}</text>'
    )
    return "\n".join([*svg, "</g></g></svg>"])
