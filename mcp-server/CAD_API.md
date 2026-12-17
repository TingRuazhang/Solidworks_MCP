# 钣金、装配、工程图与批量读取

当前分支提供 120 个命名工具。本页介绍第二批 26 个新增工具，包含 24 个面向具体任务的工具和两个只读原生入口。初次安装请看[环境与自检](SKETCH_API.md#安装和只读检查)。上游已发布的安装包不含本分支的改动。

## 一次取回多组数据

使用 `solidworks_api_catalog` 查找当前版本的签名，设置 `read_only:true` 仅显示只读清单中的成员。可选 `profile` 有 `model`、`solid`、`sketch`、`sheet_metal`、`assembly`、`drawing` 六组。原生接口使用 SOLIDWORKS 的原始单位。通用只读入口始终比对明确的成员清单，不会因服务端授权了某个写方法而允许从只读入口执行它。

### solidworks_api_read

按顺序读取多个值。前一步返回的对象可以在同一请求中通过别名复用。下面的 `params` 取得文档类型、当前配置及其名称。

```json
{
  "calls": [
    {"key":"sldworks.IModelDoc2.method:GetType"},
    {"key":"sldworks.IModelDoc2.get:ConfigurationManager","alias":"manager","expect":"non_null"},
    {"target":"manager","key":"sldworks.IConfigurationManager.get:ActiveConfiguration","alias":"config","expect":"non_null"},
    {"target":"config","key":"sldworks.IConfiguration.get:Name"}
  ]
}
```

### solidworks_api_map

在一个 MCP 请求里读取对象数组，再按列查询每个对象。下面的完整 `sw_call_tool` 请求可以读取零件的各实体名称、面数及钣金状态。

```json
{
  "name": "solidworks_api_map",
  "arguments": {
    "params": {
      "source": [
        {
          "key": "sldworks.IPartDoc.method:GetBodies2",
          "named_args": {"BVisibleOnly":false,"BodyType":0}
        }
      ],
      "fields": {
        "name":"sldworks.IBody2.get:Name",
        "faces":"sldworks.IBody2.method:GetFaceCount",
        "sheet_metal":"sldworks.IBody2.method:IsSheetMetal"
      },
      "offset":0,
      "limit":50
    }
  }
}
```

装配体查询可使用以下 `params`。一次请求内仍会多次调用 COM，节省的是客户端往返和重复建立对象链的开销。

```json
{
  "source":[{"key":"sldworks.IAssemblyDoc.method:GetComponents","named_args":{"ToplevelOnly":true}}],
  "fields":{
    "component":"sldworks.IComponent2.get:Name2",
    "config":"sldworks.IComponent2.get:ReferencedConfiguration",
    "fixed":"sldworks.IComponent2.method:IsFixed",
    "suppression":"sldworks.IComponent2.method:GetSuppression2"
  }
}
```

- `api_read` 最多 100 步。数组投影的 `source` 最多 20 步，末步需要一维对象数组。最多 16 个无参字段，每页最多 200 行。根据 `next_offset` 翻页，每次会重新取得数组。模型发生变化时应从第一页重新读取。
- 每个请求内，数据源和列均先做静态校验，随后在桌面按对象接口核验。某一列运行失败时返回 `partial`、行号、字段名及错误。源调用失败时停止后续步骤。
- 已有的 `api_plan`、`api_invoke` 和 `api_batch` 同样支持 `named_args`。参数名及大小写来自本机目录，不要同时传 `args`，跳过输出参数，仅允许省略尾部的可选参数。复杂操作先预检再执行，静态预检不能证明运行时目标对象或建模结果正确。

## 专用工具

每行是独立示例。右栏放入 `arguments.params`。模型名称、图纸页、实例全名和 ID 均为示例，请先从当前文档读取。写操作建议明确传入 `document_target` 绑定进程和已保存文档路径，严格审批模式下该字段必填。详见[审批设置](README.md#环境变量)。

| 工具 | 操作 | params 示例 |
| --- | --- | --- |
| `solidworks_list_features` | 读取 | `{"offset":0,"limit":100}` |
| `solidworks_rename_feature` | 写入 | `{"name":"拉伸1","feature_id":21,"new_name":"底板"}` |
| `solidworks_set_feature_suppression` | 高风险写入 | `{"name":"圆角1","feature_id":35,"suppressed":true}` |
| `solidworks_list_bodies` | 读取 | `{}` |
| `solidworks_list_equations` | 读取 | `{}` |
| `solidworks_list_custom_properties` | 读取 | `{"scope":"all","names":["物料号"]}` |
| `solidworks_delete_custom_properties` | 高风险写入 | `{"scope":"all","names":["物料号"],"snapshot":"0000000000000000000000000000000000000000000000000000000000000000"}` |
| `solidworks_list_components` | 读取 | `{"top_level_only":false}` |
| `solidworks_set_component_visibility` | 写入 | `{"component":"销轴-1","visible":false}` |
| `solidworks_list_mates` | 读取 | `{}` |
| `solidworks_inspect_sheet_metal` | 读取 | `{}` |
| `solidworks_set_sheet_metal_parameters` | 高风险写入 | `{"name":"钣金1","feature_id":8,"thickness_mm":2,"inner_radius_mm":2,"bend_deduction_mm":3.2}` |
| `solidworks_export_flat_pattern` | 写入 | `{"output_path":"D:\\Demo\\Flat.dxf","include_bend_lines":false}` |
| `solidworks_list_drawing_sheets` | 读取 | `{}` |
| `solidworks_activate_drawing_sheet` | 写入 | `{"sheet":"图纸1"}` |
| `solidworks_rename_drawing_sheet` | 写入 | `{"sheet":"图纸1","new_name":"装配尺寸"}` |
| `solidworks_set_drawing_sheet_scale` | 写入 | `{"sheet":"图纸1","numerator":1,"denominator":2}` |
| `solidworks_list_drawing_views` | 读取 | `{"sheet":"图纸1"}` |
| `solidworks_move_drawing_view` | 写入 | `{"sheet":"图纸1","view":"视图1","position_mm":[140,110]}` |
| `solidworks_set_drawing_view_scale` | 写入 | `{"sheet":"图纸1","view":"视图1","scale":0.5}` |
| `solidworks_list_drawing_notes` | 读取 | `{}` |
| `solidworks_list_drawing_tables` | 读取 | `{}` |
| `solidworks_read_drawing_table` | 读取 | `{"sheet":"图纸1","view":"图纸1","table_index":0,"rows":30,"columns":8}` |
| `solidworks_inspect_dangling_annotations` | 读取 | `{}` |

### 钣金

先用 `inspect_sheet_metal` 获取钣金特征的真实名称、ID、板厚、内半径、折弯方式和展开特征。特征写入示例采用 2 mm 厚、内 R2 和 3.2 mm 折弯扣除。也可单独设置 `k_factor`，它与 `bend_deduction_mm` 互斥。材料驱动或规格表控制的特征会被拒绝。修改后重建并回读指定值。局部折弯覆盖、刀具、材料与实际扣除量仍需独立核对。

展开导出只接受已有保存路径、单钣金实体、空选择集和本机新文件名。默认仅导出展开几何。可选 `include_bend_lines`、`include_sketches`、`include_hidden_edges`、`include_bounding_box` 和 `merge_coplanar_faces`。DXF 重新读取模型空间，DWG 仅检查文件头。下料前仍需校验轮廓、比例、孔位、折弯方向与图层。接口参考 [IPartDoc.ExportToDWG2](https://help.solidworks.com/2022/english/api/sldworksapi/solidworks.interop.sldworks~solidworks.interop.sldworks.ipartdoc~exporttodwg2.html) 及 [ISheetMetalFeatureData](https://help.solidworks.com/2024/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISheetMetalFeatureData_members.html)。

### 自定义属性、特征与装配

- `scope` 默认为 `document`。指定 `configuration` 范围时同时给出配置名称。选择 `all` 时读取文件级和所有配置，工程图仅读取文件级属性。省略 `names` 表示范围内全部属性。获取属性值时读取缓存，核对 `was_resolved` 后再使用解析值。
- 删除前以同一参数读取清单，并使用返回的真实 `snapshot` 替换示例中的零值。文件、范围或属性发生变化会停止。涉及链接属性时整批拒绝。操作只作用于活动文档，不遍历文件夹，不自动保存。删除可能影响工程图和 BOM，失败时可能已有部分修改。
- 特征重命名和压缩状态操作均按 ID 与完整名称定位。压缩只指定当前配置，需检查依赖项。装配可见性按完整实例名设置，不会自动解除压缩。实体包围盒为近似值，单位为 mm。方程式值使用原始系统单位。

### 工程图

图纸页从各视图组的实际所有者读取，避免将页面顺序当成视图组顺序。表格、注释和悬空检查包含代表图纸页的首个视图。表格行列索引从零开始，读取包含隐藏行列。视图移动和比例设置要求所在页已激活。位置按图纸坐标毫米填写，比例是实际比值。调整比例可能改变标注排布。悬空检查仅覆盖 API 返回的注解对象，仍需查看各页图纸。参考 [IDrawingDoc.GetViews](https://help.solidworks.com/2010/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDrawingDoc~GetViews.html) 与 [ISheet.GetProperties2](https://help.solidworks.com/2024/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISheet~GetProperties2.html)。

## 核验边界

2024 SP5 测试元数据含 762 个默认允许进入调度检查的成员，其中 662 个在只读清单。不同发行版本由 `solidworks_api_coverage` 报告实际数量。目录核对、协议测试和内存模拟不能证明这些成员都已在 SOLIDWORKS 桌面执行成功。首次使用写入功能请在独立测试副本中验证，重建后另存再重开核对。
