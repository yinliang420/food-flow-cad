# 食品工厂分区与动线 CAD Skill

把**合同、客户对话和厂房 DWG** 交给 `$food-flow-cad`，按班次生成分层可编辑的 DWG、A1 横向矢量 PDF 和需求核对表。**默认出图不需要安装 AutoCAD。** 还没有底图时，可以先整理线路、工序和待确认项。

- 已在 Codex 中看到 `$food-flow-cad`，可直接看[资料清单](#准备项目资料)和[对话用法](#在-codex-中使用)。
- 首次使用请先[准备软件](#准备软件)，再[安装并跑通示例](#安装并跑通示例)。需要对话操作时再[注册技能](#在-codex-中使用)。仓库自带测试图和模拟合同，无需准备客户资料。
- 想先看效果，可打开[生产班 PDF](examples/from-text/result/normal/plan.pdf)、[清场班 PDF](examples/from-text/result/wash/plan.pdf)和[需求核对表](examples/from-text/result/review.md)。

## 准备软件

| 使用场景 | 需要准备 | 如何确认 |
| --- | --- | --- |
| 运行本地工具，含只整理文字 | [Python](https://www.python.org/downloads/) 3.10–3.13，建议 3.13，带 `venv` 和 `pip` | 按[安装步骤](#安装并跑通示例)安装 ezdxf、PyMuPDF、Pillow，运行 `--help` |
| 读取或写入 DWG | [.NET 10 SDK](https://dotnet.microsoft.com/en-us/download/dotnet/10.0)，选择与系统及处理器匹配的 **SDK** | `dotnet --list-sdks` 应列出 `10.0.x`。仅安装 Runtime 无法完成首次编译 |
| 生成中文图纸 | 本机至少有一种支持图中文字的字体 | macOS 可用 STHeiti，Windows 可用微软雅黑，Linux 可用 Noto Sans CJK |
| 直接用中文对话操作 | Codex 和本仓库的 [Skill 目录](skills/food-flow-cad) | 在 Codex 输入 `$food-flow-cad` 可以选中该技能。只用命令行可跳过 |
| 在 AutoCAD 内另存和打印 | 支持 AutoLISP 的完整版 AutoCAD 和可用的 A1 PDF 打印配置 | 仅[原生命令包](#在-autocad-中另存和打印)需要 |

首次安装 Python 包要能访问 PyPI。首次处理 DWG 时，程序会从 `codeload.github.com` 下载固定版本的 ACadSharp 和 CSUtilities，核对 SHA-256 后在本地编译。请把仓库放在可写目录，保留技能目录下的 `scripts/.codec` 和 `scripts/dwg/bin` 缓存。离线使用前，先在目标机器上联网跑通一次完整示例。

本地命令行无需模型 API Key。读取文字 PDF 和 DOCX 无需安装 Acrobat 或 Word。扫描件需要另用 OCR 工具识别。

## 准备项目资料

| 材料 | 准备到什么程度 |
| --- | --- |
| 合同、技术附件或客户对话 | 从文字规划时至少提供一份，使用已有完整清单时可跳过。支持带可提取文字的 PDF、DOCX 正文与表格、UTF-8 的 TXT 或 Markdown。扫描页和空白页会中断提取，先核实页码、OCR 结果及表格内容 |
| 工艺与班次要求 | 写明每条线运什么、从哪里到哪里、依次经过哪些房间、哪里禁行，以及生产班与清场班有什么不同。变更时沿用原线路名，并写清“保留、取消、改为、新增” |
| 厂房底图 | 出图时提供独立的二维 DWG。模型空间使用毫米（`INSUNITS=4`）和世界坐标系（WCS）。在副本中绑定外部参照，分离目标楼层，保留未叠加 `FF_` 图层的底图 |
| 空间和通行条件 | 房名与文字要求一致，确认分区等级、门洞位置、通行方向、传递窗用途、设备占地和禁行区。标注缺失的障碍无法自动避开 |

**底图能否直接规划？** 可对照[标注示例 DWG](examples/from-text/base.dwg)检查。自动识别读取模型空间顶层实体。

- 房间用 `ROOM_<类别>` 图层的闭合直线多段线表示。每个房间内放一条 `ROOM_LABEL` 或 `ROOM_NAME` 文字，房名唯一。
- `WALL` 放实墙线段，普通门洞处断开。`OPEN` 放门或传递窗块，插入点在开口中点。`EQUIP` 放设备占地的闭合轮廓。
- 普通建筑图可先用 `inspect` 盘点图层和实体，再由技能整理、核实房间与开口，保存为 `floor.json`，用 `--floor` 传入。无需预先绘制路线。详见[图层、块名及几何规则](skills/food-flow-cad/references/planning.md#空间与寻路)。

合同和对话会出现在 `requirements.json`、`review.md` 等文件中。请把真实项目的输入和输出保存在有权限的项目目录，避免提交到代码仓库。

## 在 Codex 中使用

**已能选中 `$food-flow-cad` 的用户可直接跳到下面的对话示例。** 首次使用时，先完成[安装并跑通示例](#安装并跑通示例)，再从仓库根目录执行对应系统的命令，将技能链接到 [Codex 用户技能目录](https://learn.chatgpt.com/docs/build-skills)。这样可以复用仓库中的运行环境。若已有同名目录，请先核对位置，避免重复注册。

**macOS / Linux**

```sh
mkdir -p "$HOME/.agents/skills"
ln -s "$PWD/skills/food-flow-cad" "$HOME/.agents/skills/food-flow-cad"
```

**Windows PowerShell**

```powershell
New-Item -ItemType Directory -Force -Path "$HOME\.agents\skills" | Out-Null
New-Item -ItemType Junction -Path "$HOME\.agents\skills\food-flow-cad" -Target (Resolve-Path ".\skills\food-flow-cad").Path
```

保留仓库目录。若未看到技能，请重启 Codex 再试。

### 对话示例

将文件放入当前项目或附在对话里，直接提出需求即可。也可以直接在对话中描述工艺，无需自己填写路线坐标。技能会把口述要求整理成项目记录，对照原文核实复杂条款。

> 用 $food-flow-cad 读取合同和客户聊天记录，列出每条物料、人员、包材、废弃物和器具回收路线的起点、工序、终点及原文出处。把工艺建议与已确认要求分开，列出缺失信息。

> 根据我补充的厂房 DWG，核对房名、设备和门窗。按生产班和清场班分别规划，生成 DWG、A1 PDF 和核对表。标出交叉和无法确认的通行条件。

> 在上一版基础上保留蔬菜路线。成品路线改为内包装间→外包装间→成品冷库→发货暂存。新增包材线，从包材仓经包材消毒间送到内包装间。清场班只保留器具回收、废弃物和人员路线。

## 安装并跑通示例

在 GitHub 仓库页面选择 **Code → Download ZIP** 并解压，或使用 Git 克隆。选择 ZIP 下载时无需安装 Git。打开终端进入仓库根目录，应能看到 `README.md`、`skills/` 和 `examples/`。以下命令均从此目录执行。

### 1. 创建隔离环境

**macOS / Linux**

```sh
python3.13 --version
python3.13 -m venv skills/food-flow-cad/.venv
. skills/food-flow-cad/.venv/bin/activate
```

**Windows PowerShell**

```powershell
py -3.13 --version
py -3.13 -m venv skills/food-flow-cad/.venv
.\skills\food-flow-cad\.venv\Scripts\Activate.ps1
```

如果安装的是其他支持版本，请相应替换上面的版本号。重新打开终端时，只需在仓库根目录重新执行对应的激活命令。若 PowerShell 无法激活环境，可将下方每条命令开头的 `python` 换成 `.\skills\food-flow-cad\.venv\Scripts\python.exe`。

### 2. 安装依赖并检查

激活环境后，运行以下命令安装[项目指定版本](skills/food-flow-cad/scripts/requirements.txt)。只整理文字时可以跳过最后一行。

```sh
python -m pip install -r skills/food-flow-cad/scripts/requirements.txt
python skills/food-flow-cad/scripts/flow.py --help
dotnet --list-sdks
```

帮助中应列出 `inspect`、`plan` 和 `generate`。macOS 和 Linux 也可用 `skills/food-flow-cad/scripts/flow` 替代 `python skills/food-flow-cad/scripts/flow.py`，启动脚本会优先使用技能目录内的 `.venv` 和 `.dotnet`。

### 3. 先读合同，再按对话出图

第一步只用[模拟合同](examples/from-text/contract.txt)，可以在没有 DWG 的情况下验证文字提取。

```sh
python skills/food-flow-cad/scripts/flow.py plan --contract examples/from-text/contract.txt --out output/v1
```

打开 `output/v1/review.md`，应看到 **6 条路线** 和原文出处。第二步沿用这份需求记录，加入[客户补充对话](examples/from-text/chat.txt)和[厂房底图](examples/from-text/base.dwg)。

```sh
python skills/food-flow-cad/scripts/flow.py plan --previous output/v1/requirements.json --chat examples/from-text/chat.txt --base examples/from-text/base.dwg --draw --out output/v2
```

打开 `output/v2/review.md` 检查本轮变更。预期新增包材线，调整成品和人员要求，保留另外 4 条路线。可与仓库内的[核对表](examples/from-text/result/review.md)及以下成图对照。

| 场景 | 预期结果 | 示例图纸 |
| --- | --- | --- |
| `output/v2/normal/` | 生产班显示 7 条路线 | [DWG](examples/from-text/result/normal/plan.dwg) · [PDF](examples/from-text/result/normal/plan.pdf) |
| `output/v2/wash/` | 清场班显示 3 条路线，3 个分区切换为待复核 | [DWG](examples/from-text/result/wash/plan.dwg) · [PDF](examples/from-text/result/wash/plan.pdf) |

**每次使用新的输出目录。** 再次运行可换成 `output/v3`，并将 `--previous` 指向要继承的那一版 `requirements.json`。后续出图仍需传入底图，使用几何清单的项目也需再次传入 `--floor`。

## 换成自己的项目

以下示例假设真实资料保存在仓库同级的 `project/` 目录。命令行使用中文规则匹配线路，复杂语句可交给 Codex 按[原文编号补充解释](skills/food-flow-cad/references/planning.md#复杂原文的语义补充)。替换成实际路径，路径含空格时使用引号。

**有合同和标准标注 DWG**

可同时使用 `--contract` 和 `--chat`，也可只用其中一个。多份同类文件可重复传参，程序先处理合同，再按输入顺序处理对话。

```sh
python skills/food-flow-cad/scripts/flow.py plan --contract "../project/合同.docx" --chat "../project/客户对话.txt" --base "../project/厂房.dwg" --draw --out "../project/方案一"
```

**普通 DWG**

先提取实体清单，再结合房间边界、门窗与工艺条件整理几何。可参考[几何字段](skills/food-flow-cad/references/spec.md)准备 `units`、`bounds`、`classes`、`zones`、`fixtures`、`walls` 及可选的 `obstacles`。第一条命令生成的 `inventory.json` 用于核对，第二条命令需要另行确认的 `floor.json`。

```sh
python skills/food-flow-cad/scripts/flow.py inspect "../project/厂房.dwg" --out "../project/inventory.json"
python skills/food-flow-cad/scripts/flow.py plan --contract "../project/合同.docx" --base "../project/厂房.dwg" --floor "../project/floor.json" --draw --out "../project/方案二"
```

**已有完整路线坐标**

用 `generate` 直接按清单出图。下面可用仓库自带的 [80 m × 54 m 烘焙厂底图](examples/bakery/base.dwg)和[完整清单](examples/bakery/brief.json)运行。

```sh
python skills/food-flow-cad/scripts/flow.py generate --base examples/bakery/base.dwg --spec examples/bakery/brief.json --scenario normal --out output/bakery-normal
python skills/food-flow-cad/scripts/flow.py generate --base examples/bakery/base.dwg --spec examples/bakery/brief.json --scenario wash --out output/bakery-wash
```

该案例包含 34 个分区、83 处通行设施和 104 段实墙。可查看生产班的 [DWG](examples/bakery/normal/plan.dwg)、[PDF](examples/bakery/normal/plan.pdf)、[校验记录](examples/bakery/normal/check.json)，以及清场班的 [DWG](examples/bakery/wash/plan.dwg)、[PDF](examples/bakery/wash/plan.pdf)、[校验记录](examples/bakery/wash/check.json)。

## 交付物与常见问题

| 文件 | 用途 |
| --- | --- |
| `requirements.json` | 保存原文、来源、变更和有效需求，下一轮用 `--previous` 读取 |
| `review.md` | 先看待确认项、变更、原文出处和各班次的路线 |
| `brief.json` | 空间与路线匹配成功后生成，包含坐标和分区，可供 `generate --spec` 使用 |
| `plan.dwg`、`plan.pdf`、`check.json` | 每个场景的可编辑 AC1032 图纸、A1 横向矢量图和回读校验记录。`generate` 直接写到指定目录 |

| 现象 | 处理方法 |
| --- | --- |
| 只有报告，没看到图纸 | `plan` 需同时提供 `--base` 和 `--draw`。请求出图后返回码为 2 时，打开 `review.md` 处理未确认项。返回码为 1 时检查终端报错 |
| 找不到房间或没有开口路径 | 核对房名、别名、墙体缺口、门块中心、通行方向和禁行条件。禁止直接穿墙补线 |
| PDF 某页没有文字 | 检查空白页，扫描页先做 OCR，再核实原文和表格顺序 |
| 中文字体缺失或首次构建失败 | 检查字体、.NET 10 SDK、网络和目录写权限，详见[运行环境](skills/food-flow-cad/references/runtime.md) |
| 输出已存在 | `plan` 和 `generate` 需要新目录，`inspect --out` 需要新文件名 |

## 在 AutoCAD 中另存和打印

默认由 ACadSharp 写入 DWG，回读后通过 ezdxf 和 PyMuPDF 生成 PDF。如需 AutoCAD 原生执行包，在 `plan --draw` 或 `generate` 命令中加 `--host` 并使用新输出目录。

1. 在完整版 AutoCAD 中打开对应场景 `autocad/` 里的 `base.dwg` 副本。
2. 执行 `SCRIPT`，选择同目录下的 `native_autocad.scr`。
3. 核对 `native.dwg` 和 `native.pdf`，检查打印设备、A1 纸张、字体和比例尺。宿主脚本尚未在 AutoCAD 桌面端实测。

图纸用于工艺方案审查。请结合现场条件复核门禁、交叉、洁污隔离和设备通行空间。更多细节见[需求与验收标准](docs/requirements.zh-CN.md) · [文字规划与变更](skills/food-flow-cad/references/planning.md) · [清单规范](skills/food-flow-cad/references/spec.md)。
