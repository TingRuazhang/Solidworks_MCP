# Solidworks_MCP 草图与原生 API

默认发现模式只展示 `sw_search_tools`、`sw_describe_tool` 和 `sw_call_tool`。按任务取回参数，避免把 120 个工具和所有 COM 签名装进同一次对话。

## 安装和只读检查

在安装了 SOLIDWORKS 的 Windows 电脑上使用本 fork 的源码。已有环境可直接用兼容的 Python 解释器运行，无需替换已有服务。以下命令使用独立虚拟环境和 PowerShell。

```powershell
git clone https://github.com/TingRuazhang/Solidworks_MCP.git
Set-Location Solidworks_MCP
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\validate_mcp.py
.\.venv\Scripts\python.exe scripts\check_cad_api.py
```

网络隔离环境可在同版本、同架构的 Windows 电脑准备依赖包，再将源码和依赖一起复制，在本地使用 pip 的 `--no-index --find-links`。接口扫描使用本机 Windows PowerShell 5.1，以只读反射读取 `api\redist\SolidWorks.Interop.*.dll` 元数据，缓存保留在内存中。安装了多个版本时，在启动 MCP 的环境中用 `SW_MCP_INTEROP_DIR` 指定目标安装目录下的 `api\redist`。首次检索会扫描程序集，之后按目录、文件大小和修改时间复用索引。

已在同一 Windows 用户桌面打开独立测试零件时，可运行以下附加检查。它只附着现有实例，读取版本、文档类型、草图和块定义数量。未能附着时会退出。

```powershell
.\.venv\Scripts\python.exe scripts\check_cad_api.py --active-part
```

客户端使用仓库中 `.venv\Scripts\python.exe` 的绝对路径启动 `mcp-server\server.py` 的绝对路径。默认协议为 stdio，详见 [MCP 注册与审批说明](README.md)。不要让多个客户端同时控制同一个桌面。

## 一次提交整批排孔

1. 用 `solidworks_list_sketches` 找到草图全名，再用 `solidworks_list_sketch_blocks` 确认定义名和实例名。
2. 核对草图方向与图块基点。专用工具采用草图局部坐标 **mm** 和角度 **度**。插入点可能偏离圆心。先将所需孔心换算成插入点，必要时在副本上试切。
3. 在同一草图上一次提交多项修改。下面是 `sw_call_tool` 的示意输入。名称、位置和文档身份须从本机读取，数字仅作示例。

```json
{
  "name": "solidworks_batch_sketch_blocks",
  "arguments": {
    "params": {
      "sketch": "草图2",
      "operations": [
        {"op":"insert","definition":"样块A","position_mm":[20,30]},
        {"op":"insert","definition":"样块A","position_mm":[60,30]},
        {"op":"move","instance":"样块A-3","position_mm":[100,30],"angle_deg":90},
        {"op":"replace","instance":"样块A-4","definition":"样块B"}
      ]
    }
  },
  "document_target": {"process_id":1234,"path":"D:\\Demo\\Test.SLDPRT"}
}
```

一次最多 500 步，受审批账本 64 KiB 参数大小限制。批次开始前核对已有定义、实例和文件，后续操作只能点名批次开始时已有且尚未删除的实例。相同文件仅导入一次，导入时检查是否已自动放置首个实例。完成后及重建后分别核对实例名、定义、比例、角度和插入点，检查未指定的块是否变化。

**操作范围**为活动零件中的建模草图。已有用户草图处于编辑状态时保留原状态并退出。程序尝试退出自己打开的编辑状态，保留用户的撤消栈。模型编辑不会自动保存，失败可能留下部分修改。建议使用独立副本，出错先检查当前草图与模型状态，再决定撤消或放弃副本。块替换可能改变外部引用、约束或孔心。生产交付需要另存、重开，独立复核实体切孔、边距、装配干涉和图纸标注。

## 17 个专用工具

表内工具名统一加 `solidworks_` 前缀。右栏的对象放入 `arguments.params`。示例中的引用取自当前草图，重建后请重新读取。段引用包含段类型及 SOLIDWORKS 的两段 ID，点引用包含点 ID。

| 工具 | params 示例 |
| --- | --- |
| `list_sketches` | `{}` |
| `inspect_sketch` | `{"sketch":"草图2"}` |
| `create_sketch` | `{"name":"定位孔","plane":"Front Plane","entities":[{"kind":"circle","points":[[12,16]],"radius_mm":3}]}` |
| `edit_sketch` | `{"sketch":"草图2","entity":"p:1.2","position_mm":[25,35]}` |
| `draw_entities` | `{"sketch":"草图2","entities":[{"kind":"line","points":[[0,0],[0,50]],"construction":true}]}` |
| `sketch_pattern` | `{"sketch":"草图2","entities":["s:1.3.2"],"pattern":{"kind":"linear","columns":4,"dx_mm":30}}` |
| `sketch_mirror` | `{"sketch":"草图2","entities":["s:1.3.2"],"centerline":"s:0.1.1"}` |
| `add_sketch_relation` | `{"sketch":"草图2","relation":"horizontal","entities":["s:0.1.1"]}` |
| `add_sketch_dimension` | `{"sketch":"草图2","kind":"diameter","entities":["s:1.3.2"],"label_mm":[35,20,0],"value":6}` |
| `fully_define_sketch` | `{"sketch":"草图2"}` |
| `list_sketch_blocks` | `{"sketch":"草图2"}`，省略草图时枚举所有草图 |
| `insert_sketch_block` | `{"sketch":"草图2","file_path":"D:\\Demo\\A.SLDBLK","position_mm":[10,20]}` |
| `replace_sketch_block` | `{"sketch":"草图2","instance":"样块A-1","definition":"样块B"}` |
| `move_sketch_block` | `{"sketch":"草图2","instance":"样块A-1","angle_deg":30,"scale":1.5}` |
| `delete_sketch_block` | `{"sketch":"草图2","instance":"样块A-1"}` |
| `export_sketch_block` | `{"definition":"样块A","output_path":"D:\\Demo\\new.SLDBLK"}`，只写新文件 |
| `batch_sketch_blocks` | `{"sketch":"草图2","operations":[{"op":"insert","definition":"样块A","position_mm":[20,10]}]}` |

- 创建独立草图需含几何。二维图元支持线、点、圆、圆弧、矩形、中心矩形、多边形、椭圆、直槽和样条。矩形用两个对角点，中心矩形用中心和角点，多边形用中心和圆上一点并指定 `sides`，椭圆用中心和两个轴端点。圆弧用圆心、起点和终点。直槽用两端圆心并指定 `width_mm`。
- `plane:null` 创建三维草图，支持点、线和样条。二维圆周阵列的 `pattern` 可传 `{"kind":"circular","count":6,"radius_mm":30,"start_deg":0,"spacing_deg":60}`。数量包含种子，起始角相对被阵列实体。
- 尺寸的 `label_mm` 为模型空间中的文字位置。角度尺寸的 `value` 为度。标注时临时关闭数值输入对话框，最后恢复原设置。检查工具中的 `system_value` 保留 SOLIDWORKS 原始单位。
- 草图引用和驱动关系可能随重建变化。完全定义工具复用原有原点标注流程，不能确认约束、尺寸或固定关系时会提示复核。

## 7 个原生 API 工具

优先用专用工具。没有合适工具时可以组合原生接口。目录支持装配、零件、钣金、特征、工程图、运动等本机已安装的程序集。插件接口仍需要可用的对象和许可。

| 工具 | 用法 |
| --- | --- |
| `solidworks_api_coverage` | 传 `{}` 查看程序集、版本、访问状态统计和扫描错误 |
| `solidworks_api_catalog` | 传 `{"query":"ISketchManager::CreateLine","limit":5}` 查询签名。支持 `module`、`interface`、`kind`、`enabled_only` 和 `offset` |
| `solidworks_api_plan` | 用与批量调用相同的 `calls` 检查成员、许可、参数和前向引用，不接触桌面 |
| `solidworks_api_invoke` | 传 `{"call":{"key":"sldworks.IModelDoc2.method:GetTitle"}}` 调用一个成员 |
| `solidworks_api_batch` | 传 `calls` 一次执行最多 100 步，同批复用对象。每步检查活动文档是否仍匹配 |
| `solidworks_api_read` | 以只读成员执行 `calls`，详见[只读调用](CAD_API.md) |
| `solidworks_api_map` | 以 `source` 获取对象数组，通过 `fields` 批量读取各对象的属性，详见[数组示例](CAD_API.md) |

下例的 `params` 可以先预检再执行，读取当前文档类型和草图块定义数量。参数使用官方接口单位，长度一般为米，角度一般为弧度。目录不包含所有单位说明，特殊参数应先用原有的 `solidworks_lookup_api` 查阅对应版本帮助。

```json
{
  "calls": [
    {"key":"sldworks.IModelDoc2.method:GetType"},
    {"key":"sldworks.IModelDoc2.get:SketchManager","alias":"manager","expect":"non_null"},
    {"key":"sldworks.ISketchManager.method:GetSketchBlockDefinitionCount","target":"manager"}
  ]
}
```

- `target` 默认为 `doc`，应用根对象用 `sw`。别名仅在本次调用有效，`index` 按零起始下标选取返回数组中的对象。输入 `args` 按签名顺序排列并跳过 `out:true`。传回对象用 `{"ref":"别名","index":0}`，强类型数组用 `{"array":"Double","values":[0,0,0]}`。
- `expect` 可选 `true`、`non_null` 或 `zero`，按方法的返回契约选择。调用失败或断言失败会停止后续步骤，报告首个失败序号。返回摘要限制字符串和数组长度。原生接口对文档、文件和首选项可能产生副作用，无统一回滚保证。
- 目录中的 `enabled` 表示可通过静态筛选，运行还需满足权限、活动对象、主版本、IID 和 DISPID 核验。签名来自 .NET Interop，特殊封送、带引用的输出、索引属性和第三方插件仍可能无法通过 IDispatch 调用。仅有元数据时不要推断实机结果。
- `constant` 可直接查值。未提供自动化调度的接口、事件回调、指针、进程内专用接口、歧义成员及宏执行等受限操作仅供检索。默认 `not_enabled` 的接口需由服务端另行配置。

## 原生接口权限

默认配置仅开放明确列出的常用成员。单次和批量原生执行统一按高风险写操作分级，实际是否逐次审批由 [ToolGate 模式](README.md#环境变量) 决定。生产文档建议选用独立测试副本和严格审批。客户端不能用请求参数扩大接口范围。

- 可在服务端通过 `SW_MCP_API_ALLOW` 添加已审查的完整目录键，多个键用逗号分隔，星号无效。该选项在默认任务授权模式也生效，仅对可信操作使用。
- 大范围使用可调度接口时，服务端同时设置 `SW_MCP_APPROVAL=server` 和 `SW_MCP_API_REVIEW=1`。这个模式使用本地账本，每批绑定目标文档、进程、请求方和完整参数，消耗一次性授权后才执行。模型应通过 `sw_call_tool` 单独传 `document_target`，由操作者核对审批请求后授权，再原样提交。变更参数需重新审批。它无法隔离具有相同系统账户权限的其他进程。
- 原生方法可能访问引用文档或其他资源，审批前应逐项确认整个调用链。文档绑定只验证活动文档。默认不为客户端提供创建任意 COM 服务、运行脚本或提交 PowerShell 代码的入口。

## 验证范围

- 在 SOLIDWORKS 2024 SP5 的 17 个 Interop 程序集上验证了只读元数据扫描和签名解析。不同安装版本的可用条目会有差异。
- 自动测试覆盖输入、MCP 搜索与权限、文档切换、批次预检、块变换、错误清理及模拟几何。Windows 上额外使用内存字典测试 COM 调用，并用临时测试程序集验证离线扫描。
- 未完成 SOLIDWORKS 桌面模型的端到端验收。首次运行请在无生产引用的测试副本上核对草图、实体、尺寸、约束、依赖特征与保存重开结果。严禁将元数据条数当作已验证的建模能力数。

官方参考可查阅 [ISketchManager 成员](https://help.solidworks.com/2024/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISketchManager_members.html)、[读取草图块实例](https://help.solidworks.com/2024/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISketch~GetSketchBlockInstances.html) 和 [SketchMirror 选择标记](https://help.solidworks.com/2022/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDoc2~SketchMirror.html)。
