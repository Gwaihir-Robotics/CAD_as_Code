"""Compile a harness layout into the shared work-instruction and inspection contract."""

import csv
import json
import shutil
import tempfile
from html import escape
from itertools import groupby
from pathlib import Path

import jsonschema
from playwright.sync_api import sync_playwright

from harness_layout import panel_drawing
from work_instructions import HERE, canonical, digest, impact, read, validate, write

SCHEMA = HERE / "schemas/wire-harness-v1.json"


def checked_path(root, path):
    source = (root / path).resolve()
    if not source.is_relative_to(root) or not source.is_file():
        raise ValueError(f"Missing or out-of-project source: {path}")
    return source


def compile_layout(config, root, layout_id):
    root, config = root.resolve(), config.resolve()
    config_bytes = config.read_bytes()
    harness = json.loads(config_bytes)
    jsonschema.validate(harness, read(SCHEMA))
    layouts = harness["layouts"]
    if not layout_id and len(layouts) == 1:
        layout_id = next(iter(layouts))
    if layout_id not in layouts:
        raise ValueError("Select --layout from " + ", ".join(layouts))
    layout = layouts[layout_id]
    stock, cuts = harness["stock"], harness["cuts"]
    if set(layout["lengths_mm"]) != set(cuts):
        raise ValueError(
            "Specify one length per physical cut for this layout; use null for unmeasured"
        )
    paths = [config.relative_to(root).as_posix(), *harness["references"]]
    views, drawings = {}, {}
    for name, pair in layout["views"].items():
        views[name] = {}
        for kind, view in pair.items():
            if "panels" in view:
                for panel in view["panels"]:
                    if panel not in harness.get(
                        "panels", {}
                    ) or panel not in layout.get("panels", {}):
                        raise ValueError(
                            f"Missing component layout or dimensions for {panel}"
                        )
                svg, terminals = panel_drawing(
                    view["panels"], harness["panels"], layout["panels"]
                )
                path = f"figures/{name}.svg"
                drawings[path] = svg
            else:
                path = view["path"]
                extension = Path(path).suffix.lower()
                allowed = (
                    {".jpg", ".jpeg", ".png"}
                    if kind == "photo"
                    else {".svg", ".jpg", ".jpeg", ".png"}
                )
                if extension not in allowed:
                    raise ValueError(f"Unsupported {kind} asset {path}")
                paths.append(path)
                path = "sources/" + path
                terminals = view["terminals"]
            views[name][kind] = (path, terminals, view.get("routes", {}))
    sources = []
    for n, path in enumerate(dict.fromkeys(paths), 1):
        source = checked_path(root, path)
        sources.append(
            dict(id=f"source.{n}", path=path, sha256=digest(source.read_bytes()))
        )
    if sources[0]["sha256"] != digest(config_bytes):
        raise ValueError("Harness config changed during compilation")
    proc = {
        key: harness[key]
        for key in ("schema_version", "product", "revision", "baseline", "status")
    }
    package = dict(
        id="harness",
        title="Harness installation",
        status=proc["status"],
        subassembly=layout_id,
        assignable=True,
    )
    if "reviewed_by" in harness:
        package["reviewed_by"] = harness["reviewed_by"]
    proc.update(
        variant=layout_id,
        cad_source=paths[0],
        sources=sources,
        packages=[package],
        datums=[],
        parts=[],
        instances=[],
        operations=[],
        requirements=[],
        bom=[],
        bom_scope="One item per physical cut or plug-in bridge.",
    )
    consumed, occupied, run_ids = {}, set(), set()
    picks, labels, sheets = [], [], []
    for batch in harness["passes"]:
        name = batch["view"]
        if name not in views:
            raise ValueError(f"Missing {layout_id} view {name}")
        for run in batch["runs"]:
            wid, stops = run["id"], run["stops"]
            if wid in run_ids:
                raise ValueError(f"Duplicate run {wid}")
            run_ids.add(wid)
            bridge = "jumper_stock" in run
            if bridge:
                item, part, core, length = "jumper." + wid, run["jumper_stock"], "", ""
                if stock.get(part, {}).get("kind") != "jumper":
                    raise ValueError(f"Unknown jumper stock for {wid}")
                spec = "Plug-in bridge"
            else:
                cut, core = run["cut"], run.get("core", "")
                if cut not in cuts:
                    raise ValueError(f"Unknown cut {cut}")
                part, item = cuts[cut]["stock"], "cut." + cut
                material = stock.get(part, {})
                if material.get("kind") == "wire" and not core:
                    wire = material["spec"]
                elif material.get("kind") == "cable" and core in material["cores"]:
                    wire = material["cores"][core]
                else:
                    raise ValueError(f"Unknown conductor or cable core for {wid}")
                if (cut, core) in occupied:
                    raise ValueError(f"Physical conductor used twice: {cut} {core}")
                occupied.add((cut, core))
                spec = f"{wire['awg']} AWG · {wire['color']} · {wire['insulation']}"
                length = layout["lengths_mm"][cut]
                labels.extend((wid, terminal, cut, core) for terminal in stops)
            first = item not in consumed
            if first:
                consumed[item] = part
                picks.append((item, part, stock[part]["title"], length))
            coords = {}
            for kind, (path, terminals, routes) in views[name].items():
                if any(t not in terminals for t in stops):
                    raise ValueError(
                        f"{wid}: missing {kind} terminal anchor in {layout_id}/{name}"
                    )
                points = [terminals[t] for t in stops]
                if wid in routes:
                    if bridge:
                        raise ValueError(f"{wid}: mark each bridged position in order")
                    points[1:1] = routes[wid]
                coords[kind] = (path, points)
            holds = []
            if run.get("hold"):
                holds.append(run["hold"])
            if length is None:
                holds.append(
                    "Measure and record the cut length for this enclosure layout."
                )
            hold_ids = []
            for n, message in enumerate(holds, 1):
                hold_id = f"hold.{wid}.{n}"
                hold_ids.append(hold_id)
                proc["requirements"].append(
                    dict(
                        id=hold_id,
                        text=message,
                        source=sources[0]["id"],
                        mandatory=True,
                        status="open",
                    )
                )
            route = " → ".join(stops)
            action = (
                f"Fit {stock[part]['title']} across {route}."
                if bridge
                else f"Label both ends {wid}. Land {stops[0]} first, then {stops[1]}."
            )
            ops = proc["operations"]
            op = dict(
                id="install." + wid,
                title=f"{wid} · {route}",
                package="harness",
                kind="jumper" if bridge else "conductor",
                prerequisites=[ops[-1]["id"]] if ops else [],
                starting_condition=batch["title"],
                install=[item] if first else [],
                uses=[item],
                tools=[],
                consumables=[],
                instructions=[action],
                checks=[
                    dict(
                        id="qc." + wid,
                        text=run["qc"],
                        acceptance="hold_pending_engineering"
                        if holds
                        else "record_observation",
                    )
                ],
                holds=hold_ids,
                sources=[s["id"] for s in sources],
                view=dict(
                    direction=[0, 0, 1],
                    offsets_mm={},
                    caption="Terminal order follows the numbered markers.",
                ),
            )
            ops.append(op)
            sheets.append(
                dict(
                    wid=wid,
                    view=name,
                    color="" if bridge else wire["color"],
                    group=batch["title"],
                    spec=spec,
                    item=item,
                    core=core,
                    length=length,
                    stops=stops,
                    coords=coords,
                    op=op,
                    holds=holds,
                )
            )
    if set(cuts) != {cut for cut, core in occupied}:
        raise ValueError("Cut list includes unused material")
    for name, pair in views.items():
        expected = {
            r["id"] for b in harness["passes"] if b["view"] == name for r in b["runs"]
        }
        for _, _, routes in pair.values():
            if routes.keys() - expected:
                raise ValueError(
                    f"Unknown run in routes for {name}: {routes.keys() - expected}"
                )
    for item, part in consumed.items():
        proc["instances"].append(dict(id=item, part="stock." + part))
    for part in dict.fromkeys(consumed.values()):
        proc["parts"].append(
            dict(id="stock." + part, title=stock[part]["title"], kind="part")
        )
        proc["bom"].append(
            dict(
                part="stock." + part,
                quantity=list(consumed.values()).count(part),
                reference_only=False,
            )
        )
    validate(proc, root)
    return proc, drawings, sheets, picks, labels


LINE_COLORS = {
    "green": "#087849",
    "black": "#252829",
    "red": "#b13737",
    "white": "#858c92",
    "blue": "#195ea5",
    "yellow": "#916800",
}


def figure(kind, sheets):
    from urllib.parse import quote

    lines, markers = [], []
    path = sheets[0]["coords"][kind][0]
    for sheet in sheets:
        points = sheet["coords"][kind][1]
        coords = " ".join(f"{x * 100:.4f},{y * 100:.4f}" for x, y in points)
        color = LINE_COLORS.get(sheet["color"].lower(), "#065b70")
        for stroke, width in [("#fff", 5), (color, 2.5)]:
            lines.append(
                f'<polyline points="{coords}" fill="none" stroke="{stroke}" stroke-width="{width}" vector-effect="non-scaling-stroke"/>'
            )
        for i, (x, y) in enumerate(points):
            if i not in (0, len(points) - 1) and sheet["op"]["kind"] != "jumper":
                continue
            shape = (
                "start" if i == 0 else "finish" if i == len(points) - 1 else "middle"
            )
            markers.append(
                f'<b class="pin {shape}" style="left:{100 * x}%;top:{100 * y}%;background:{color}">{sheet["number"]}</b>'
            )
    return (
        f'<figure><figcaption>{kind.capitalize()}</figcaption><div class="visual">'
        f'<img src="{escape(quote(path))}" alt="{kind}"/>'
        '<svg viewBox="0 0 100 100" preserveAspectRatio="none">'
        + "".join(lines)
        + "</svg>"
        + "".join(markers)
        + "</div></figure>"
    )


def render(target, proc, sheets):
    style = """
    @page{size:letter landscape;margin:10mm}*{box-sizing:border-box}
    body{font:15px Arial,sans-serif;color:#203744;margin:0}
    section{max-width:1040px;margin:24px auto 40px;padding:0 8px;break-after:page}
    section:last-child{break-after:auto}header{font-weight:bold;color:#385366}
    h1{font-size:24px;margin:7px 0}p{margin:7px 0}h2{font-size:17px}
    .views{display:flex;gap:18px;align-items:flex-start}figure{min-width:0;flex:1;margin:8px 0}
    figcaption{font-weight:bold;margin-bottom:6px}.visual{width:fit-content;position:relative;max-width:100%}
    .visual img{display:block;max-width:100%;width:100%;height:auto}
    .visual svg{position:absolute;inset:0;width:100%;height:100%}
    .pin{position:absolute;transform:translate(-50%,-50%);width:16px;height:16px;text-align:center;
      background:#fff;border:2px solid #064d68;color:#12344b;font: bold 10px/12px Arial}
    .pin{color:white;border:1px solid white;text-shadow:0 1px 2px #334;line-height:14px}.start,.middle{border-radius:50%}.middle{width:12px;height:12px;line-height:10px}.qc{border-top:1px solid #81939a;padding-top:9px}.hold{color:#803c13}
    @media print{section{margin:0;padding:0}a{color:inherit;text-decoration:none}}
    """
    e = escape
    hdr = " · ".join(e(proc[k]) for k in ("product", "variant", "revision", "status"))
    pages = [
        f'<section id="bom"><header>{hdr}</header><h1>Harness installation</h1><p>{e(proc["baseline"])}</p>'
        "<p>Print both end labels before dressing each wire. Match the numbered start circle to its finish square. "
        "Lines locate the connections. Use authored routing dimensions for fabrication.</p>"
        '<p><a href="picks.csv">Cut and hardware picks</a> · <a href="labels.csv">Wire label batch</a></p><h2>Installation order</h2>'
    ]
    for s in sheets:
        op = s["op"]
        pages.append(
            f'<p><a href="#{op["id"]}">{e(s["group"])} · {e(s["spec"])} · {e(op["title"])}</a></p>'
        )
    pages.append("</section>")
    for _, batch in groupby(sheets, key=lambda s: (s["group"], s["spec"], s["view"])):
        group = list(batch)
        for number, sheet in enumerate(group, 1):
            sheet["number"] = number
        if len(group) > 1:
            first = group[0]
            pages.append(
                f'<section><header>{hdr}</header><h1>{e(first["spec"])} · {e(first["group"])}</h1><div class="views">'
            )
            pages.extend(figure(kind, group) for kind in first["coords"])
            pages.append("</div>")
            for sheet in group:
                pages.append(
                    f'<p>{sheet["number"]}. <a href="#{sheet["op"]["id"]}">{e(sheet["op"]["title"])}</a></p>'
                )
            pages.append("</section>")
        for s in group:
            add_step(pages, s, hdr)
    pages.append(
        '<script>function sizeFigures(){for(const i of document.images){if(i.naturalHeight)i.parentElement.style.width="min(100%, "+(98*i.naturalWidth/i.naturalHeight)+"mm)"}}window.addEventListener("load",sizeFigures)</script>'
    )
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Harness instructions</title><style>'
        + style
        + "</style><main>"
        + "".join(pages)
        + "</main></html>"
    )
    (target / "index.html").write_text(html)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(offline=True)
        page.goto((target / "index.html").as_uri(), wait_until="load")
        if not page.locator("img").evaluate_all(
            "(images) => images.every(i => i.complete && i.naturalWidth > 0)"
        ):
            raise ValueError("An instruction image failed to render")
        page.pdf(
            path=str(target / "work-instructions.pdf"),
            prefer_css_page_size=True,
            print_background=True,
        )
        browser.close()


def add_step(pages, s, hdr):
    e = escape
    op = s["op"]
    length = s["length"]
    pick = s["item"] + (" / core " + s["core"] if s["core"] else "")
    if length != "":
        pick += f" · {length} mm" if length is not None else " · length pending"
    pages.append(
        f'<section id="{op["id"]}"><header>{hdr} · {e(op["id"])}</header><h1>{e(s["group"])} · {e(s["wid"])}</h1>'
        f"<p>{e(s['spec'])} · {e(pick)}</p><h2>{e(' → '.join(s['stops']))}</h2>"
        f'<p>{e(op["instructions"][0])}</p><div class="views">'
    )
    for kind in s["coords"]:
        pages.append(figure(kind, [s]))
    check = op["checks"][0]
    pages.append(f'</div><p class="qc">□ {e(check["id"])} · {e(check["text"])}</p>')
    pages.extend(f'<p class="hold"><b>Hold</b> · {e(h)}</p>' for h in s["holds"])
    pages.append("</section>")


def generate_harness(config, root, out, layout_id=None, previous=None):
    root = root.resolve()
    proc, drawings, sheets, picks, labels = compile_layout(
        config.resolve(), root, layout_id
    )
    files = [
        Path(__file__),
        HERE / "tools/harness_layout.py",
        HERE / "tools/work_instructions.py",
        HERE / "tools/build_records.py",
        HERE / "requirements-instructions.txt",
        SCHEMA,
        HERE / "schemas/build-process-v1.json",
    ]
    generators = {p.name: digest(p.read_bytes()) for p in files}
    identity = digest(canonical(dict(process=proc, generators=generators)))
    folder = out.resolve() / proc["variant"]
    folder.mkdir(exist_ok=True, parents=True)
    final = folder / proc["revision"]
    if final.exists():
        if read(final / "manifest.json")["instruction_sha256"] == identity:
            return final
        raise ValueError(
            "Immutable revision exists with different content; allocate a new revision"
        )
    review = dict(
        status="initial_draft", needs_review=[o["id"] for o in proc["operations"]]
    )
    if previous:
        prior = read(previous / "process.json")
        if any(prior[k] != proc[k] for k in ("product", "variant")):
            raise ValueError("Previous package must match product and layout")
        review = impact(prior, proc, {"instances": {}}, {"instances": {}})
        # A reviewed definition may advance to release with revision metadata alone.
        if prior["status"] == "reviewed" and proc["status"] == "released":

            def design_inputs(definition, source_root):
                source = definition["sources"][0]
                data = read(source_root / source["path"])
                for key in ("revision", "status", "reviewed_by"):
                    data.pop(key, None)
                return data, definition["sources"][1:]

            if design_inputs(prior, previous / "sources") == design_inputs(proc, root):
                review = dict(status="unchanged", needs_review=[])
        if read(previous / "manifest.json")["generator_sha256"] != generators:
            review.update(
                status="needs_review",
                needs_review=[o["id"] for o in proc["operations"]],
            )
        if review["needs_review"] and proc["status"] == "released":
            raise ValueError("Changed instructions require review before release")
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        target = Path(temporary) / "package"
        (target / "figures").mkdir(parents=True)
        (target / "generators").mkdir()
        for file in files:
            shutil.copyfile(file, target / "generators" / file.name)
        for source in proc["sources"]:
            path = source["path"]
            dest = target / "sources" / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / path, dest)
            if digest(dest.read_bytes()) != source["sha256"]:
                raise ValueError(f"Source changed during compilation: {path}")
        for path, svg in drawings.items():
            (target / path).write_text(svg)
        for name, columns, rows in [
            ("picks", ["item", "stock", "description", "cut_length_mm"], picks),
            ("labels", ["label", "terminal", "cut", "core"], labels),
        ]:
            with (target / (name + ".csv")).open("w", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(columns)
                writer.writerows(rows)
        write(target / "process.json", proc)
        write(target / "bom.json", proc["bom"])
        write(target / "review-impact.json", review)
        render(target, proc, sheets)
        hashes = {
            p.relative_to(target).as_posix(): digest(p.read_bytes())
            for p in target.rglob("*")
            if p.is_file()
        }
        write(
            target / "manifest.json",
            dict(
                schema_version=1,
                package_kind="wire-harness",
                instruction_sha256=identity,
                process_sha256=digest(canonical(proc)),
                source_sha256={s["id"]: s["sha256"] for s in proc["sources"]},
                generator_sha256=generators,
                status=proc["status"],
                review=review,
                outputs_sha256=hashes,
            ),
        )
        try:
            target.rename(final)
        except OSError:
            if (
                not final.exists()
                or read(final / "manifest.json")["instruction_sha256"] != identity
            ):
                raise
    return final
