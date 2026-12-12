# 本地引擎与出图

## 启动

从技能目录运行。需要 Python 3.10–3.13、.NET 10 SDK 和本机中文字体。macOS 可用 STHeiti，Windows 可用微软雅黑，Linux 可用 Noto Sans CJK。运行中使用系统字体，不随图纸分发字体。Windows 下将虚拟环境可执行路径换成 `.venv\Scripts\python.exe`。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/requirements.txt
scripts/flow --help
```

首次执行 inspect 或 generate 时会从 GitHub 下载固定版本的 ACadSharp 和随附的 CSUtilities，核验 SHA-256，在本地构建 .NET 10 引擎。源码缓存位于 scripts/.codec，生成文件在 scripts/dwg/bin。写出时包含分段计数与未注册默认打印样式引用的兼容性修正。可使用已有的等价 Python 环境和 PATH 中的 dotnet。运行时图纸只在本地处理。字体变更后可用 `.venv/bin/ezdxf --fonts` 核对字体缓存。

## 出图与复核

- `plan.dwg` 是 AC1032 格式。分区层 `FF_ZONE_<ID>` 存放闭合多段线与实体填充，`FF_ROUTE_<ID>` 存放带宽度的多段线和方向三角形。`FF_OPEN` 为门窗块，`FF_LABEL` 为房间名和面积，`FF_LEGEND`、`FF_SHEET` 控制图例、图签和图框。为避免叠画，底图不能占用 `FF_` 图层。
- `plan.pdf` 从回读的 DWG 产生。中文以轮廓绘制，可放大查看。按原尺寸打印，关闭额外的适配缩放。请查看工艺图层和版面，不能仅凭提取文字判断。用 `pdftoppm -singlefile -scale-to 2600 -png plan.pdf preview` 可渲染全图。
- `check.json` 中 `status=review` 表示需复核警告。输出目录已存在、无效几何、强制交叉限制、回读不符或审计异常都会中断发布。模型空间数量及二维核心几何检查无法代替宿主内的 AUDIT。外部参照应在副本中绑定，含专用代理对象、三维实体或依赖特殊字体的图纸须逐项核对。保留原始 DWG。

## 在 AutoCAD 内执行

加 `--host` 后，输出中的 `autocad` 文件夹可整体移动。使用支持 AutoLISP 的完整版 AutoCAD，先检查文件来源及脚本，再在该文件夹打开 `base.dwg` 副本。通过 `SCRIPT` 选择同目录的 `native_autocad.scr`。它使用 `native_autocad.lsp` 另存图纸，插入并分解 `overlay.dwg`，调整绘制顺序，并按 A1 横版窗口打印。成功后应有 `native.dwg` 和 `native.pdf`。每次用新的目录，保留初始副本。

- 自动化只在实际执行的 CAD 主机上成立。命令提示、A1 纸张名称和 PDF 设备依版本及语言而异。若找不到预设，在本机打印配置中核实设备、纸张和输出路径，按该主机调整生成的 LISP。保持安全加载设置。
- 在原生 DWG 中核对模型空间、WCS 原点、线型、字体、图层及两个固定点。运行 `AUDIT` 检查错误，比较 PDF 上的分区数、动线数、图签和比例尺。未通过检查时保留诊断信息，勿将宿主文件标为已验收。

参考 [ACadSharp](https://github.com/DomCR/ACadSharp)、[ezdxf 绘图模块](https://ezdxf.readthedocs.io/en/stable/addons/drawing.html) 和 [Autodesk 命令行打印说明](https://help.autodesk.com/cloudhelp/2022/ENU/AutoCAD-MAC-Core/files/GUID-AD562D05-6FF6-47AE-B52C-7203031ADFB2.htm)。
