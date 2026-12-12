"""Trace route decisions to individual clauses and replay revisions in order."""

from copy import deepcopy
import re
import unicodedata

from processes import templates_for

KINDS = {
    "people": "人员|员工|人流|访客|工人",
    "waste": "废弃|垃圾|废物|残料|废料",
    "return": "回收|回送|退回|周转筐|周转盒|器具",
    "cleaning": "清场|洗消|保洁|清洗剂|清洁工具",
    "packaging": "包材|包装材料|纸箱|卷膜",
    "product": "半成品|成品|发货|出库|产品",
    "material": "原料|物料|辅料|食材",
    "other": "设备|维修",
}
ARROW = r"(?:[-=]+>|→|➜|➡|⟶|⟹)"
MOVE = r"(?:再经|经由|经过|途经|然后到|再到|送入|送往|送至|送到|运至|运往|转至|转入|进入|流向|抵达|到达|最后到|经|至|到|、)"
CHANGE = r"(?:变更为|更改为|调整为|改为|改成|改走|改从|变更至|改经)"
CANCEL = r"(?:取消|去掉|删除|撤销|移除|停用|不再需要|不需要|不画)"
PREFIX = r"^(?:请|确认|新增|增加|加上|添加|设置|保留|原来[的]?|原有[的]?|一条|将|把|本次|需要|设计|规划|绘制|请将|新设)+"
SUFFIX = r"(?:的|运输|输送|物流|生产线|路线|动线|流线|线路|路径|线|依次|必须|需要|应当|应|需|要|依旧|继续|按原方案|保持不变|不变|保留)+$"


def clauses(records):
    """Keep the exact quote in addition to a normalized representation for matching."""
    for rec in records:
        for index, raw in enumerate(
            re.split(
                r"[。；;！？!?\n]+|[，,、](?=(?:请|再|同时)?(?:取消|删除|移除|新增|增加|保留|原来的|去掉|撤销))",
                rec["text"],
            ),
            1,
        ):
            if raw.strip():
                yield {**rec, "id": f"{rec['id']}.{index}", "text": raw.strip()}


def clean(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"^\s*(?:#{1,6}\s*|[-*•]\s*|第[一二三四五六七八九十\d]+条\s*|\d+[、.)]\s*)", "", text)
    text = re.sub(r"^(?:客户|甲方|乙方|用户|业主|业务员|设计师|项目经理)\s*:\s*", "", text)
    return re.sub(r"\s+", "", text).strip(" ,:|")


def route_name(s):
    return re.sub(SUFFIX, "", re.sub(PREFIX, "", s.strip(" :,，|"))).strip(" :,，|")


def kind_of(name):
    for kind, pattern in KINDS.items():
        if re.search(pattern, name):
            return kind
    candidates = templates_for(name)
    return candidates[0]["kind"] if len(candidates) == 1 else "material"


def explicit_path(text):
    """Match a labelled process chain, table row, or origin/via/destination sentence."""
    t = re.sub(r"^(?:确认|同意)?(?:把|将)", "", text)
    header = re.match(r"^(.{1,36}?)(?:" + CHANGE + r"|:|\||从|由|自)(.+)$", t)
    if not header:
        return None
    left, body = header.groups()
    name = route_name(left)
    if not name or name in {"交付要求", "合同金额", "工程范围", "交付成果", "备注", "工艺说明", "主要原料"}:
        return None
    body = re.sub(r"^(?:从|由|自|依次|先从|按|为|:)+", "", body)
    if ":" in text:
        body = re.sub(r"^[^,、:→|]{1,20}?(?:从|由)(?=.+(?:经|送|到|至|进入))", "", body)
    if re.search(ARROW, body):
        segments = re.split(ARROW, body)
    elif "|" in body:
        segments = body.split("|")
    elif re.search(MOVE.replace("|、", ""), body):
        segments = re.split(r",?(?:再|然后|随后|最后)?" + MOVE, body)
    else:
        return None
    stops = [x.strip(" ,:|") for x in segments]
    if len(stops) < 2 or not all(stops):
        return None
    return {
        "action": "change" if re.search(CHANGE, text) else "set",
        "name": name,
        "kind": kind_of(name),
        "steps": stops,
    }


def parse_clause(text):
    t = re.sub(r"^(?:请|麻烦|同时|再)(?=取消|删除|移除|增加|新增|保留|撤销|去掉)", "", clean(text))
    if re.fullmatch(r"(?:合同编号|项目名称|合同金额|签约日期|付款方式|联系人):[^:→,]+", t) and not re.search(
        r"线路|动线|必须|禁止|不得|路线", t
    ):
        return {"action": "note", "reason": "项目信息"}
    if re.search(r"建议|考虑|可选|备选", t):
        return {"action": "candidate", "reason": "备选条件，未作为已确认工序"}
    if re.fullmatch(r"请按[^,，:]{1,40}(?:整理|规划|绘制)[^,，:]{0,12}(?:动线|线路|路线)", t):
        return {"action": "note", "reason": "图纸范围说明"}
    if re.search(
        r"可能|暂定|待定|待确认|尚未确定|二选一|或|任选|若|是否|如需|暂不|待核|请问|能否|拟定|如果|尚未同意",
        t,
    ):
        return {"action": "review", "reason": "条件、备选或建议需要确认"}
    if re.match(r"^(?:卫生分区|分区说明|卫生边界|分区):", t):
        rules = []
        for part in t.split(":", 1)[1].split(","):
            rule = re.fullmatch(r"(.+?)(?:属于|划为|按|归为|为)(.+?)(?:管理)?", part)
            if not rule:
                return {"action": "review", "reason": "分区条件未完整解析"}
            rules.append({"zones": re.split(r"、|和|及", rule[1]), "class": rule[2]})
        return {"action": "check_zone", "rules": rules}
    scene = re.fullmatch(r"(生产班|清场班|清洗班)(?:只保留|仅保留|只显示|仅显示|:)(.+)", t)
    if scene:
        return {
            "action": "scene",
            "scene": scene[1],
            "routes": [route_name(n) for n in re.split(r"[、,]|以及|和", scene[2])],
        }
    change_zone = re.fullmatch(r"(生产班|清场班|清洗班)(?:将|把)?(.+?)(?:改为|调整为|设为|划为)(.+)", t)
    if change_zone:
        return {
            "action": "zone",
            "scene": change_zone[1],
            "zones": re.split(r"、|和|及", change_zone[2]),
            "class": change_zone[3],
        }
    compound = re.fullmatch(r"(.+),((?:禁止|不得|不允许|不可)(?:经过|通过|进入|走|穿越).+)", t)
    if compound:
        route = explicit_path(compound[1])
        if route:
            return {"action": "compound", "items": [route, parse_clause(route["name"] + compound[2])]}
    deny = re.fullmatch(r"(.+?)(?:禁止|不得|不允许|不可)(?:经过|通过|进入|走|穿越)(.+)", t)
    if deny:
        return {"action": "forbid", "name": route_name(deny[1]), "steps": deny[2].split("、")}
    if re.search(r"(?:严禁|禁止|不得|不可|不允许|避免|不能|不共用|不应当|不准)", t):
        return {"action": "review", "reason": "限制条件需要明确适用对象或隔离规则"}
    omit = re.fullmatch(
        r"(.+?)(?:不再经过|不再经|不经过|不走|取消|去掉|不再进行|不在这里|不再需要|不再|无需)([^,]+?)(?:了)?(?:,.*)?",
        t,
    )
    if omit:
        return {"action": "omit", "name": route_name(omit[1]), "steps": [re.sub("工序$", "", omit[2])]}
    delete = re.fullmatch(r"(?:" + CANCEL + r")(.+?)|(.+?)(?:取消|停用|删除|不再需要)", t)
    if delete:
        return {"action": "remove", "name": route_name(delete[1] or delete[2])}
    if re.search(
        r"不经|不通过|不要|不再|不用|不设|无需|不应|无须|改由|改成供应商|不包含|不采用|暂缓|非必选|取消|删除",
        t,
    ):
        return {"action": "review", "reason": "存在否定或替代条件，请核对受影响的线路"}
    chain = explicit_path(t)
    if chain:
        return chain
    if re.search(r"保留|维持原|保持不变|照旧|沿用", t):
        return {"action": "keep", "name": route_name(t)}
    if re.fullmatch(
        r"(?:[^:，,]{0,40}(?:合同摘录|合同|技术附件|会议纪要|需求清单|沟通记录|补充对话|补充说明)(?:[(]演示[)])?|(?:线路|名称|物料|类别)\|(?:路线|工序|起点|工艺路线).*|[-|:]+)",
        t,
    ) and not re.search(ARROW, t):
        return {"action": "note", "reason": "文档标题或表头"}
    hits = templates_for(t)
    if hits:
        return {"action": "suggest", "templates": hits}
    return {"action": "review", "reason": "未识别完整线路，需核实用途与工序"}


def checked_override(event):
    """Agent interpretations are attributed to the interpreter, never to the contract verbatim."""
    if not isinstance(event, dict) or event.get("action") not in (
        "set",
        "change",
        "omit",
        "remove",
        "keep",
        "forbid",
        "note",
    ):
        raise ValueError("语义解释需要有效 action")
    if not isinstance(event.get("reason"), str) or not event["reason"].strip():
        raise ValueError("语义解释必须记录 reason")
    op = event["action"]
    result = {"action": op, "reason": event["reason"]}
    if op != "note":
        if not isinstance(event.get("name"), str) or not event["name"].strip():
            raise ValueError("语义解释缺少线路名")
        result["name"] = event["name"].strip()
    if op in ("set", "change", "omit", "forbid"):
        steps = event.get("steps")
        if (
            not isinstance(steps, list)
            or len(steps) < (2 if op in ("set", "change") else 1)
            or not all(isinstance(x, str) and x.strip() for x in steps)
        ):
            raise ValueError("语义解释中的 steps 不完整")
        result["steps"] = steps
    if op in ("set", "change"):
        if event.get("kind") not in KINDS:
            raise ValueError("语义解释需要有效 kind")
        result["kind"] = event["kind"]
    return result


def interpret(records, overrides=None, previous=None):
    overrides = overrides or {}
    if not isinstance(overrides, dict):
        raise ValueError("语义解释应按原文编号索引")
    sources = list(clauses(records))
    if set(overrides) - {s["id"] for s in sources}:
        raise ValueError("语义解释引用了未知原文编号，请先核对来源版本")
    active, retired, restrictions, pending = {}, {}, {}, {}
    warnings, events, suggestions, questions = [], [], {}, []
    old = {r["name"]: r for r in (previous or {}).get("routes", [])}
    ids = dict((previous or {}).get("route_ids", {}))
    for src in sources:
        ref = src["id"]
        proposals = overrides.get(ref)
        if proposals is not None:
            if not isinstance(proposals, list) or not proposals:
                raise ValueError(f"{ref} 至少需要一条解释")
            actions = [checked_override(a) for a in proposals]
        else:
            parsed = parse_clause(src["text"])
            actions = parsed.get("items", [parsed])
        for event in actions:
            action, name = event["action"], event.get("name", "")
            log = {
                "ref": ref,
                "origin": "interpretation" if proposals else src["kind"],
                **{k: v for k, v in event.items() if k != "templates"},
            }
            events.append(log)

            def issue(message):
                log["issue"] = message
                questions.append(f"{ref} {message}")

            if action in ("note", "scene", "zone", "check_zone"):
                continue
            if action == "candidate":
                suggestions[ref] = {
                    "key": ref,
                    "name": src["text"],
                    "steps": [],
                    "kind": "other",
                    "refs": [ref],
                    "terms": [],
                }
                continue
            if action == "review":
                issue(event["reason"])
                continue
            if action == "suggest":
                for item in event["templates"]:
                    suggestion = suggestions.setdefault(item["key"], {**item, "refs": []})
                    suggestion["refs"].append(ref)
                continue
            if not name:
                issue("请明确线路名称")
                continue
            steps = event.get("steps", [])
            target = active.get(name)
            alternatives = [
                item for item in suggestions.values() if name == item["name"] or name in item["terms"]
            ]
            if not target and len(alternatives) == 1 and action in ("keep", "remove", "omit"):
                proposal = alternatives[0]
                proposal["refs"].append(ref)
                if action == "remove":
                    suggestions.pop(proposal["key"])
                elif action == "omit":
                    log["before"] = list(proposal["steps"])
                    for term in steps:
                        hits = [step for step in proposal["steps"] if term in step]
                        if len(hits) != 1:
                            issue(f"「{name}」建议中未能唯一识别「{term}」")
                            break
                        proposal["steps"].remove(hits[0])
                    log["after"] = list(proposal["steps"])
                continue
            if action == "forbid":
                restrictions.setdefault(name, []).append((ref, steps))
                continue
            if action == "keep":
                if target:
                    target["refs"].append(ref)
                else:
                    issue(f"没有可保留的「{name}」线路")
                continue
            if action == "remove":
                if not target:
                    issue(f"找不到要取消的「{name}」线路")
                    continue
                retired[name] = active.pop(name)
                pending.pop(name, None)
                log["before"] = target["steps"]
                warnings.append(f"{name} 已按变更取消，原要求见 {target['refs'][0]}")
                continue
            if action == "omit":
                if not target:
                    issue(f"「{name}」缺少原路线，无法直接删除工序")
                    continue
                steps = list(target["steps"])
                for token in event["steps"]:
                    matches = [step for step in steps if token in step]
                    if len(matches) != 1:
                        issue(f"「{name}」的「{token}」不能唯一定位")
                        break
                    steps.remove(matches[0])
                if "issue" in log:
                    continue
                if len(steps) < 2:
                    issue(f"「{name}」变更后起终点不完整")
                    continue
                event = {**event, "kind": target["kind"]}
                log["after"] = steps
            if target and (target["steps"] != steps or target["kind"] != event["kind"]):
                if action == "set":
                    pending[name] = f"{name} 的工序要求相互冲突（{target['refs'][-1]}、{ref}），请明确变更"
                    log["conflict"] = True
                    continue
                log["before"] = target["steps"]
                warnings.append(f"{name} 已按 {ref} 更改，需核对原约定与变更授权")
            if action in ("change", "omit"):
                if name in pending:
                    warnings.append(f"{name} 的冲突已按 {ref} 的明确变更处理，需核对授权")
                pending.pop(name, None)
            if name in retired and action == "set":
                issue(f"「{name}」已取消，恢复时请明确变更")
                continue
            ids.setdefault(name, f"R{len(ids) + 1:02d}")
            active[name] = {
                "id": ids[name],
                "name": name,
                "kind": event["kind"],
                "steps": steps,
                "refs": [*(target or {}).get("refs", []), ref],
                "forbidden": [],
            }
    for name, rules in restrictions.items():
        if name not in active and name not in retired:
            questions.append(f"禁行条件没有匹配的线路「{name}」")
        if name in active:
            for ref, rooms in rules:
                active[name]["forbidden"].extend(rooms)
                active[name]["refs"].append(ref)
    questions.extend(pending.values())
    proposals = []
    for candidate in suggestions.values():
        if any(
            term == name for term in [*candidate["terms"], candidate["name"]] for name in [*active, *retired]
        ):
            continue
        proposals.append({k: v for k, v in candidate.items() if k != "terms"})
    if proposals:
        questions.append("工艺建议尚未确认为线路，请补充对应房间、先后顺序或标注不适用")
    previous_proposals = {s["key"]: s for s in (previous or {}).get("suggestions", [])}
    proposal_diff = {}
    for item in proposals:
        earlier = previous_proposals.pop(item["key"], None)
        group = "新增" if earlier is None else ("保留" if earlier["steps"] == item["steps"] else "调整")
        proposal_diff.setdefault(group, []).append(item["name"])
    if previous_proposals:
        proposal_diff["移出建议"] = [s["name"] for s in previous_proposals.values()]
    if not active and not proposals:
        questions.append("没有可定位的有效线路")
    diff = {"added": [], "changed": [], "retained": [], "removed": [n for n in old if n not in active]}
    for name, route in active.items():
        key = (
            "added"
            if name not in old
            else (
                "retained"
                if all(old[name][k] == route[k] for k in ("kind", "steps", "forbidden"))
                else "changed"
            )
        )
        diff[key].append(name)
    return {
        "version": 1,
        "records": deepcopy(records),
        "overrides": deepcopy(overrides),
        "route_ids": ids,
        "events": events,
        "routes": list(active.values()),
        "suggestions": proposals,
        "questions": questions,
        "warnings": warnings,
        "changes": diff,
        "suggestion_changes": proposal_diff,
    }
