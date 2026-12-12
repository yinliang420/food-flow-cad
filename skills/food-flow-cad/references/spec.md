# 设计清单

每个项目一份 UTF-8 JSON，坐标为模型空间 WCS 毫米，`bounds` 顺序为左、下、右、上，须含底图及尺寸线余量。仅处理独立二维平面。所有 ID 以英文字母开头，允许字母、数字、下划线、连字符，最长 24 字符，在同类中忽略大小写后唯一。颜色用六位十六进制 RGB。

## 可运行的数据片段

下例可配合一个范围在下列边界内、隔墙在 x=6000 且留有对应开口的毫米底图使用。实墙清单用于校验，结构线来自底图。

```json
{
  "version": 1,
  "title": "调味料小包装工段",
  "drawing": "FF-02",
  "revision": "A",
  "date": "2026-12-12",
  "units": "mm",
  "bounds": [-1000,-1000,13000,9000],
  "classes": {
    "general": {"name":"一般作业区","color":"#FFF0CC"},
    "clean": {"name":"清洁作业区","color":"#D9F2DE"}
  },
  "zones": [
    {"id":"A","name":"包材拆包","class":"general","polygon":[[0,0],[6000,0],[6000,8000],[0,8000]],"label":[3000,6000]},
    {"id":"B","name":"内包装","class":"clean","polygon":[[6000,0],[12000,0],[12000,8000],[6000,8000]],"label":[9000,6000]}
  ],
  "fixtures": [{"id":"P1","kind":"pass","at":[6000,3000],"angle":90,"width":1000}],
  "walls": [[[6000,0],[6000,2500]],[[6000,3500],[6000,8000]]],
  "routes": [
    {"id":"M1","name":"内包材","kind":"packaging","color":"#006CB8","style":"solid","points":[[2000,3000],[6000,3000],[9000,3000]],"via":["P1"],"steps":["拆包","传递窗","内包装"],"source_zone":"A","target_zone":"B"}
  ],
  "scenarios": [
    {"id":"normal","name":"生产班"},
    {"id":"empty","name":"分区复核","routes":[],"classes":{"A":"clean"}}
  ],
  "crossing":"warn"
}
```

## 从底图定位

- `inspect` 输出 `layers`、`closed`、`texts`、`inserts`、`lines`、`polylines`、`hatches`、`arcs`，仅含模型空间顶层对象。对照块名、位置、文字和图层判断用途。检查 `insunits=4`。闭合直线多段线可用 `"handle":"AB1"` 代替 `polygon`，句柄来自同一底图的清单。多边形列出顶点，不重复首点，面积由边界计算。把 `label` 放在区域内的无障碍留白处，可加短 `note`。
- 已保留房名和面积标注时，可用顶层 `existing_labels: true` 沿用。已绘制的门窗可通过 `existing_fixtures` 列出类型供图例引用。已有符号不会被重复插入，其通行属性须另行核对。如需核对确切位置，在 fixtures 中提供对应几何并设 `"existing":true`，只参加校验和图例。
- `fixtures` 定义新增符号，`door/double/swing/shutter/pass/panel` 分别表示单开门、双开门、双向自由门、快速卷帘门、传递窗和可拆卸盲板。开口中点为 `at`，沿墙逆时针角为 `angle`，净宽为 `width`。底图应已有相应缺口。可选 `walls` 为实墙线段数组，按开口拆段。没有实墙数据时不声称完成穿墙检查。
- 路线属性 `kind` 允许 `material/product/packaging/people/waste/return/cleaning/other`。用 `solid` 或 `dashed`。按工艺方向给出 `points`，`steps` 是至少两个简短工序名称。可选 `branches` 是其他同色同义折线的列表，每条均按实际方向排列。可选 `via` 按主路径依次列出设施中心。可选 `source_zone` 和 `target_zone` 约束主路径端点。出入口在室外时，仍须在图幅内。人员不得穿传递窗或盲板。门禁方向和分时隔离根据工艺文件人工核实。
- `scenarios` 默认首项，省略场景内的 `routes` 表示全部，空数组表示仅出分区和设施。`classes` 按区域 ID 覆盖类别，只改变该场景。图例使用场景中的实际项目。过多线路放不进单幅时，按业务分图。
- `crossing` 设为 `warn` 记录相交，设为 `error` 阻止相交图发布。共端点允许，共线重合单独警告。交叉警告反映二维投影，需要检查是否分时、分层或有隔离措施。
