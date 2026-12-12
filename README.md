# 食品工厂分区与动线 CAD Skill

输入一张厂房 DWG 和工艺需求，生成分层可编辑的 DWG、A1 横向矢量 PDF 和校验记录。生产、换线、清场等场景可分别选择动线，调整分区类别，图例和工艺步骤随图更新。

## 查看示例

[烘焙冷链厂房底图](examples/bakery/base.dwg) 覆盖 80 m × 54 m，含柱网、墙体、门洞、设备及尺寸。示例包含 34 个分区、83 处通行设施、104 段实墙和 16 条可选线路。仓库中的厂房和工艺数据均为合成样例。

| 场景 | 工艺范围 | 图纸 | 校验 |
| --- | --- | --- | --- |
| 生产班 | 原料、烘焙、注馅、包装、冷链发货、人员及回收等 15 条线路 | [DWG](examples/bakery/normal/plan.dwg) · [PDF](examples/bakery/normal/plan.pdf) | [记录](examples/bakery/normal/check.json) |
| 清场班 | 4 个区域切换到待复核状态，显示 4 条清洁、回收与废弃物路线 | [DWG](examples/bakery/wash/plan.dwg) · [PDF](examples/bakery/wash/plan.pdf) | [记录](examples/bakery/wash/check.json) |

## 使用技能

将 [skills/food-flow-cad](skills/food-flow-cad) 放入 Codex 的技能目录。按 [运行环境说明](skills/food-flow-cad/references/runtime.md) 准备 Python、.NET 10 SDK 和中文字体。重新打开会话后，可直接提出要求。

> 用 $food-flow-cad 读取我给的厂房 DWG 和工艺说明。按生产班和清场班分别绘制分区、各原料支线、成品、包材、人流、废弃物与回收路线，生成图例、DWG、A1 PDF 和校验记录。列出未确认的交叉和通行条件。

技能先提取底图几何和标注，再把文字工艺要求整理成 [项目清单](examples/bakery/brief.json)。清单中的房间、开口和转折点可由底图坐标及已核实的工艺条件确定。没有依据的卫生等级、穿墙位置和通行权限须由项目方确认。

## 从仓库复现

以下命令在仓库根目录运行。输出目录需为新路径。

```sh
skill=skills/food-flow-cad
case_dir=examples/bakery
python3 -m venv "$skill/.venv"
"$skill/.venv/bin/python" -m pip install -r "$skill/scripts/requirements.txt"
"$skill/scripts/flow" inspect "$case_dir/base.dwg" --out inventory.json
"$skill/scripts/flow" generate --base "$case_dir/base.dwg" --spec "$case_dir/brief.json" --scenario normal --out output/normal --host
"$skill/scripts/flow" generate --base "$case_dir/base.dwg" --spec "$case_dir/brief.json" --scenario wash --out output/wash
```

默认流程在本机写出 AC1032 DWG，回读并审核实体后出 PDF。`--host` 同时生成完整 AutoCAD 用的原生命令包。用 AutoCAD 打开包内的 `base.dwg` 副本，执行 `SCRIPT` 并选择 `native_autocad.scr`。设备和纸张名称可能需要按主机调整。示例通过 ACadSharp 回读、ezdxf 审计、LibreDWG 独立读取及 PDF 渲染检查。AutoCAD 桌面宿主尚未实测。

- [需求与验收标准](docs/requirements.zh-CN.md)
- [设计清单、字段与最小示例](skills/food-flow-cad/references/spec.md)
- [环境、图层、打印与复核](skills/food-flow-cad/references/runtime.md)

交付物用于工艺方案审查。图中二维交叉需结合通行时段、设备、隔离和现场尺寸判断。正式施工或合规审查需由项目专业人员完成。
