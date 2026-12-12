"""Compile sourced requirements and a floor into an auditable CAD brief."""

from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import math
import re

from cad import read_dwg, sha
from floor import infer_floor
from requirements import clean, clauses, interpret
from routing import plan_path
from sources import read_source
from validate import validate

PALETTE = [
    "#B53B35",
    "#14764C",
    "#2358A2",
    "#7D429A",
    "#BA640D",
    "#087C89",
    "#953F68",
    "#3B5576",
    "#774C35",
    "#005A76",
    "#717228",
    "#864CE0",
    "#BD365F",
    "#446945",
    "#24408E",
    "#367673",
]
SCENES = {"生产班": "normal", "清场班": "wash", "清洗班": "cleaning"}
FLOOR_KEYS = (
    "zones",
    "classes",
    "fixtures",
    "walls",
    "bounds",
    "units",
    "existing_labels",
    "existing_fixtures",
    "obstacles",
    "title",
    "drawing",
    "crossing",
)


def dump(file, value):
    file.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def match_room(geometry, token):
    key = clean(token).casefold()
    matches = []
    for z in geometry["zones"]:
        aliases = z.get("aliases", [])
        if not isinstance(aliases, list) or not all(isinstance(x, str) for x in aliases):
            raise ValueError(f"房间 {z['id']} 的 aliases 须为名称列表")
        if any(clean(name).casefold() == key for name in [z["name"], z["id"], *aliases]):
            matches.append(z["id"])
    if not matches:
        raise ValueError(f"底图中没有「{token}」，请补充对应房间或核实别名")
    if len(matches) > 1:
        raise ValueError(f"「{token}」对应多个房间，请指定 {'、'.join(matches)} 中的一个")
    return matches[0]


def build_scenes(report, geometry):
    from floor import CATEGORY_STYLE

    names = {r["name"]: r["id"] for r in report["routes"]}
    scenes = {"生产班": {"id": "normal", "name": "生产班"}}
    for event in report["events"]:
        if event["action"] == "check_zone":
            zones = {z["id"]: z for z in geometry["zones"]}
            for rule in event["rules"]:
                for token in rule["zones"]:
                    zone = zones[match_room(geometry, token)]
                    actual = geometry["classes"][zone["class"]]["name"]
                    if actual != rule["class"]:
                        raise ValueError(
                            f"{event['ref']} 分区冲突，{token} 底图为{actual}，要求为{rule['class']}"
                        )
        if event["action"] not in ("scene", "zone"):
            continue
        name = event["scene"]
        sc = scenes.setdefault(name, {"id": SCENES[name], "name": name})
        if event["action"] == "scene":
            missing = [n for n in event["routes"] if n not in names]
            if missing:
                raise ValueError(f"{name}指定了未确定的线路 {'、'.join(missing)}")
            selected = [names[n] for n in event["routes"]]
            if "routes" in sc and sc["routes"] != selected:
                report["warnings"].append(f"{name}显示范围已按 {event['ref']} 更新")
            sc["routes"] = selected
        else:
            styles = {**CATEGORY_STYLE, **geometry["classes"]}
            ids = [k for k, v in styles.items() if event["class"] in (v["name"], k)]
            if len(ids) != 1:
                raise ValueError(f"{name} 无法唯一识别分区类别「{event['class']}」")
            key = ids[0]
            geometry["classes"][key] = styles[key]
            for token in event["zones"]:
                sc.setdefault("classes", {})[match_room(geometry, token)] = key
    return list(scenes.values())


def compile_brief(report, geometry):
    """No route coordinates, room assignments or scenarios from a reference drawing are reused."""
    spec = {k: geometry[k] for k in FLOOR_KEYS if k in geometry}
    spec.update(version=1, date=date.today().isoformat(), revision=str(report["revision"]), routes=[])
    spec.setdefault("title", "食品车间工艺分区与动线图")
    spec.setdefault("drawing", "FF-101")
    spec.setdefault("crossing", "warn")
    if not spec.get("walls"):
        raise ValueError("自动布线需要实墙线段，请提供含墙体和开口的底图或几何清单")
    validate(spec)
    spec["scenarios"] = build_scenes(report, spec)
    room_names = {z["id"]: z["name"] for z in spec["zones"]}
    occupied = []
    for request in report["routes"]:
        try:
            ids = [match_room(spec, t) for t in request["steps"]]
            if any(a == b for a, b in zip(ids, ids[1:])):
                raise ValueError("相邻工序指向同一房间，请明确室内交接点或合并该站")
            deny = [match_room(spec, t) for t in request["forbidden"]]
            path = plan_path(spec, ids, request["kind"], forbidden=deny, occupied=occupied)
            if set(path["visited"]) & set(deny):
                raise ValueError("路径进入禁行房间")
            request["visited"] = [room_names[x] for x in path["visited"]]
            request["via"] = path["via"]
            request["length_m"] = round(
                sum(math.dist(a, b) for a, b in zip(path["points"], path["points"][1:])) / 1000, 2
            )
            item = {k: request[k] for k in ("id", "name", "kind", "steps")}
            item.update(
                points=path["points"],
                via=path["via"],
                source_zone=ids[0],
                target_zone=ids[-1],
                color=PALETTE[(int(request["id"][1:]) - 1) % len(PALETTE)],
                style="dashed" if request["kind"] in {"return", "waste", "cleaning"} else "solid",
            )
            spec["routes"].append(item)
            occupied.append(path["points"])
        except ValueError as exc:
            request["issue"] = str(exc)
            report["questions"].append(f"{request['id']} {request['name']}：{exc}")
    if report["questions"]:
        return None
    included = set()
    for scene in spec["scenarios"]:
        selected, warnings = validate(spec, scene["id"])
        included.update(r["id"] for r in selected["routes"])
        report["warnings"].extend(f"{scene['name']} · {w}" for w in warnings)
    missing = {r["id"] for r in report["routes"]} - included
    if missing:
        raise ValueError(f"以下线路未在任何场景中显示：{'、'.join(sorted(missing))}")
    return spec


def audit_sheet(folder, spec, scene):
    """Check the delivered model and legend against actual requested paths, including omissions."""
    selected, _ = validate(spec, scene["id"])
    doc = read_dwg(folder / "plan.dwg")
    model = doc.modelspace()
    lines = defaultdict(list)
    tips = defaultdict(list)
    legend = set()
    fills = {}
    for entity in model:
        layer = entity.dxf.layer
        if layer.startswith("FF_ROUTE_"):
            rid = layer[len("FF_ROUTE_") :]
            if entity.dxftype() == "LWPOLYLINE":
                lines[rid].append(entity)
            elif entity.dxftype() == "SOLID":
                tips[rid].append(entity.dxf.vtx0)
        elif layer == "FF_LEGEND" and entity.dxftype() == "TEXT":
            legend.add(entity.dxf.text)
        elif layer.startswith("FF_ZONE_") and entity.dxftype() == "HATCH":
            fills[layer[len("FF_ZONE_") :]] = entity.dxf.true_color
    expected = {r["id"] for r in selected["routes"]}
    if (
        set(lines) != expected
        or set(tips) != expected
        or ({r["id"] for r in spec["routes"]} & legend) != expected
    ):
        raise ValueError(f"{scene['name']} 回读线路、箭头或图例与需求不符")
    for r in selected["routes"]:
        paths = lines[r["id"]]
        if len(paths) != 1:
            raise ValueError(f"{r['id']} 的路线数量异常")
        points = list(paths[0].get_points("xy"))
        if (
            len(points) != len(r["points"])
            or any(math.dist(a, b) > 1e-4 for a, b in zip(points, r["points"]))
            or paths[0].dxf.true_color != int(r["color"][1:], 16)
            or not any(math.dist((p.x, p.y), points[-1]) < 1e-4 for p in tips[r["id"]])
            or r["name"] not in legend
            or " → ".join(r["steps"]) not in legend
        ):
            raise ValueError(f"{r['id']} 的路线、流向或工艺标签与需求不符")
    if fills != {z["id"]: int(selected["classes"][z["class"]]["color"][1:], 16) for z in selected["zones"]}:
        raise ValueError(f"{scene['name']} 回读分区与需求不符")
    return sorted(expected)


def review_text(report):
    def safe(text):
        return re.sub(r"([\\\[\]<>|*#_\x60!])", r"\\\1", str(text)).replace("\n", " ")

    rows = ["# 动线需求与图纸核对", "", f"第 {report['revision']} 版 · {report['status']}", ""]
    sources = {x["id"]: x for x in clauses(report["records"])}
    keys = {key: f"S{i:02d}" for i, key in enumerate(sources, 1)}

    def readable(value):
        return safe(re.sub(r"src_[0-9a-f]+[.]\d+", lambda match: keys.get(match[0], match[0]), value))

    for field, heading in (("questions", "待确认"), ("warnings", "复核提醒")):
        if report[field]:
            rows += [f"## {heading}", "", *[f"- {readable(x)}" for x in dict.fromkeys(report[field])], ""]
    if not report.get("base_sha256"):
        rows += [
            "## 下一步",
            "",
            "将厂房 DWG 与这份需求记录一起交给技能，核对房名、开口和墙体后继续规划。",
            "",
        ]
    scopes = [e for e in report["events"] if e["action"] in ("scene", "zone")]
    if scopes:
        rows += ["## 班次与分区", ""]
        for event in scopes:
            value = (
                "显示 " + "、".join(event["routes"])
                if event["action"] == "scene"
                else "、".join(event["zones"]) + " 调整为 " + event["class"]
            )
            rows.append(f"- {event['scene']}　{safe(value)}")
        rows.append("")
    if report.get("previous_sha256") and any(report["changes"].values()):
        rows += ["## 本轮调整", ""]
        for k, v in zip(("added", "changed", "removed", "retained"), ("新增", "调整", "取消", "保留")):
            rows.append(f"- {v}　{safe('、'.join(report['changes'][k]) or '无')}")
        rows.append("")
    if report.get("previous_sha256") and report.get("suggestion_changes"):
        rows += ["## 建议变动", ""]
        for group, names in report["suggestion_changes"].items():
            rows.append(f"- {group}　{safe('、'.join(names))}")
        rows.append("")
    if report["routes"]:
        rows += [
            "## 线路、经过房间与交付状态",
            "",
            "| 线路 | 工艺要求 | 实际规划 | 依据 | 已回读图纸 |",
            "|---|---|---|---|---|",
        ]
    for r in report["routes"]:
        labels = [s["name"] for s in report["sheets"] if r["id"] in s["verified_routes"]]
        path = " → ".join(r.get("visited", []))
        detail = f"{path}（{r['length_m']} m）" if path else r.get("issue", "待匹配底图")
        rows.append(
            f"| {r['id']} {safe(r['name'])} | {safe(' → '.join(r['steps']))} | {safe(detail)} | "
            f"{'、'.join(keys[k] for k in r['refs'])} | {'、'.join(labels) or '未出图'} |"
        )
    if report["suggestions"]:
        rows += ["", "## 工艺建议（未纳入图纸）", ""]
        for item in report["suggestions"]:
            rows.append(
                f"- {safe(item['name'])}　{safe(' → '.join(item['steps']))}（{'、'.join(keys[k] for k in item['refs'])}）"
            )
    rows += ["", "## 原文追踪", "", "| 索引 | 文件位置 | 原文摘录 | 处理 |", "|---|---|---|---|"]
    actions = {
        "set": "提取路线",
        "change": "调整路线",
        "keep": "保留",
        "remove": "取消",
        "omit": "删除工序",
        "forbid": "禁行",
        "note": "备注",
        "review": "待核实",
        "suggest": "工艺建议",
        "scene": "场景",
        "zone": "分区",
        "check_zone": "核对分区",
        "candidate": "待确认建议",
    }
    for key, src in sources.items():
        origins = []
        for e in report["events"]:
            if e["ref"] != key:
                continue
            value = "冲突待核实" if e.get("conflict") else actions[e["action"]]
            if e["origin"] == "interpretation":
                value += "（语义解释）"
            origins.append(value + (" · " + e["reason"] if e.get("reason") else ""))
        kind = "合同" if src["kind"] == "contract" else "对话"
        rows.append(
            f"| {keys[key]} | {kind} · {safe(src['file'])} · {src['location']} | {safe(src['text'])} | {safe('、'.join(origins))} |"
        )
    if report["drawn"]:
        rows += [
            "",
            "已核对 DWG 中的路线、方向、图例和分区。PDF 由同一份回读模型生成。通行权限、卫生隔离和现场可行性需由项目人员复核。",
        ]
    return "\n".join(rows) + "\n"


def run_plan(args, inspect_drawing, generate, unique):
    if args.out.exists():
        raise FileExistsError(f"请使用新输出目录，已存在 {args.out}")
    if args.host and not args.draw:
        raise ValueError("--host 需要配合 --draw")

    def load(path):
        obj = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        if not isinstance(obj, dict):
            raise ValueError(f"{path.name} 应为 JSON 对象")
        return obj

    prior = load(args.previous) if args.previous else {}
    if args.previous and (prior.get("version") != 1 or not isinstance(prior.get("records"), list)):
        raise ValueError("--previous 需要上一版 requirements.json")
    files = [
        p for p in [*args.contract, *args.chat, args.previous, args.interpret, args.floor, args.base] if p
    ]
    hashes = {p: sha(p) for p in files}
    records = {r["id"]: r for r in prior.get("records", [])}
    for kind, inputs in (("contract", args.contract), ("chat", args.chat)):
        for file in inputs:
            for record in read_source(file, kind):
                records.setdefault(record["id"], record)
    if not records:
        raise ValueError("请提供 --contract、--chat 或 --previous")
    overrides = {**prior.get("overrides", {}), **(load(args.interpret) if args.interpret else {})}
    report = interpret(list(records.values()), overrides, prior)
    report.update(
        revision=prior.get("revision", 0) + 1,
        sheets=[],
        drawn=False,
        previous_sha256=hashes.get(args.previous),
        base_sha256=hashes.get(args.base),
        floor_sha256=hashes.get(args.floor),
    )
    brief = None
    if args.base or args.floor:
        try:
            geometry = load(args.floor) if args.floor else infer_floor(inspect_drawing(args.base))
            if args.base and geometry.get("base_sha256") not in (None, hashes[args.base]):
                raise ValueError("底图与几何清单的哈希不一致")
            brief = compile_brief(report, geometry)
        except ValueError as exc:
            report["questions"].append(str(exc))
    if args.draw and not args.base:
        report["questions"].append("出图需要提供 --base 厂房 DWG")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent) as tmp:
        work = Path(tmp)
        if brief:
            dump(work / "brief.json", brief)
        if args.draw and brief and not report["questions"]:
            for scene in brief["scenarios"]:
                target = work / scene["id"]
                summary = generate(args.base, work / "brief.json", target, scene["id"], args.host)
                verified = audit_sheet(target, brief, scene)
                report["sheets"].append(
                    {
                        "id": scene["id"],
                        "name": scene["name"],
                        "verified_routes": verified,
                        "sha256": summary["output_sha256"],
                    }
                )
                report["warnings"].extend(
                    w for w in summary["warnings"] if not any(w in x for x in report["warnings"])
                )
            report["drawn"] = True
        report["status"] = (
            "待确认"
            if report["questions"]
            else "已出图，供复核"
            if report["drawn"]
            else "已规划"
            if brief
            else "已提取，待匹配底图"
        )
        if not all(sha(p) == value for p, value in hashes.items()):
            raise RuntimeError("输入在规划过程中被修改，请重新运行")
        dump(work / "requirements.json", report)
        (work / "review.md").write_text(review_text(report), encoding="utf-8")
        if args.out.exists():
            raise FileExistsError(args.out)
        work.rename(args.out)
    return {
        k: report[k] for k in ("status", "drawn", "revision", "questions", "warnings", "changes", "sheets")
    }
