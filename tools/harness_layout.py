"""Front elevation from rectangular component footprints, in millimetres."""

from html import escape


def panel_drawing(panel_ids, panels, sizes):
    elements, anchors = [], {}
    offset = 0
    height = max(sizes[key]["height_mm"] for key in panel_ids)
    for panel in panel_ids:
        size = sizes[panel]
        width, depth = size["width_mm"], size["height_mm"]
        gap, margin = size["gap_mm"], size["margin_mm"]
        elements.append(
            f'<rect x="{offset}" width="{width}" height="{depth}" fill="#edf2f3" stroke="#718389"/>'
        )
        elements.append(
            f'<text x="{offset + 1}" y="{min(5, margin)}" font-size="4">{escape(panel)} · {width} × {depth} mm</text>'
        )
        y = margin
        tags = set()
        for row in panels[panel]:
            x, row_height = margin, 0
            for component in row:
                tag = component["tag"]
                if tag in tags:
                    raise ValueError(f"Duplicate component {panel}/{tag}")
                tags.add(tag)
                w, h = component["width_mm"], component["height_mm"]
                if x != margin and x + w > width - margin:
                    y += row_height + gap
                    x, row_height = margin, 0
                if x + w > width - margin or y + h > depth - margin:
                    raise ValueError(
                        f"{panel}/{tag} will not fit inside {width} × {depth} mm"
                    )
                elements.append(
                    f'<rect x="{offset + x}" y="{y}" width="{w}" height="{h}" fill="#fff" stroke="#87989d" stroke-width=".5"/>'
                )
                elements.append(
                    f'<text x="{offset + x + 1}" y="{y + 4}" font-size="3.5">{escape(tag)}</text>'
                )
                for terminal, (dx, dy) in component["terminals"].items():
                    if dx > w or dy > h or terminal in anchors:
                        raise ValueError(
                            f"Invalid or repeated terminal {terminal} on {panel}/{tag}"
                        )
                    px, py = offset + x + dx, y + dy
                    anchors[terminal] = (px, py)
                    elements.append(
                        f'<circle cx="{px}" cy="{py}" r=".9" fill="#334b59"/>'
                    )
                x += w + gap
                row_height = max(row_height, h)
            y += row_height + gap
        offset += width + 10
    full_width = offset - 10
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{full_width}" height="{height}" viewBox="0 0 {full_width} {height}" font-family="sans-serif">'
        + "".join(elements)
        + "</svg>"
    )
    return svg, {
        key: (px / full_width, py / height) for key, (px, py) in anchors.items()
    }
