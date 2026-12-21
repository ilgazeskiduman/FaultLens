"""Small, dependency-free chart of the actual acquired synthetic medians."""

from .contracts import Feature
from .controller import Trace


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
