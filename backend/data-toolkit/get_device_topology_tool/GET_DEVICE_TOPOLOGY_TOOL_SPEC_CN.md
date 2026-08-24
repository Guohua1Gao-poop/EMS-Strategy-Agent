# `get_device_topology` 工具说明

## 1. 概述

`get_device_topology` 用于查询指定站点或指定设备下的设备拓扑结构，返回树形 JSON。

它的职责是：

- 返回设备的父子关系
- 返回每个节点的 `device_id`、`device_name`、`type`、`role`、`sort_no`
- 推断后续 `query_device_data` 可直接使用的索引字段

这个工具不负责语义理解，只负责提供结构化拓扑数据。

## 2. 工具名称

```json
{
  "name": "get_device_topology"
}
```

## 3. 输入参数

```json
{
  "type": "object",
  "properties": {
    "site_code": {
      "type": "string"
    },
    "device_id": {
      "type": "string"
    },
    "include_children": {
      "type": "boolean"
    },
    "include_parents": {
      "type": "boolean"
    },
    "max_depth": {
      "type": "integer",
      "minimum": 0
    }
  },
  "oneOf": [
    { "required": ["site_code"] },
    { "required": ["device_id"] }
  ],
  "additionalProperties": false
}
```

字段说明：

- `site_code`：站点标识，如 `client002`、`HFHYZHEMSV3`
- `device_id`：设备 ID，如 `EMS_hfhyzhemsv3_1`
- `include_children`：是否递归包含子设备，默认 `true`
- `include_parents`：当指定 `device_id` 时，是否向上带出父链，默认 `false`
- `max_depth`：最大递归深度，默认 `10`

## 4. 输出格式

```json
{
  "status": "success",
  "topology": {
    "root": {
      "device_id": "EMS_hfhyzhemsv3_1",
      "device_name": "EMS_hfhyzhemsv3_1",
      "type": "EMS",
      "role": "master",
      "parent_device_id": "root",
      "sort_no": 1,
      "inferred_indices": {
        "ems_index": 0
      },
      "children": []
    }
  },
  "site_code": "HFHYZHEMSV3",
  "total_device_count": 1
}
```

如果一个站点下存在多个根设备，会返回虚拟根节点：

```json
{
  "device_id": "__virtual_root__",
  "type": "SITE"
}
```

## 5. 索引推断说明

工具会优先从设备命名中解析索引：

- `EMS_xxx_1` -> `ems_index=0`
- `Cabinet_xxx_1_4` -> `cabinet_index=0`
- `EMU_xxx_1_4_1` -> `cabinet_index=0, emu_index=0`
- `BMS_xxx_1_4_1_2` -> `cabinet_index=0, bmu_common_index=0`
- `PCS_xxx_1_4_1_3` -> `cabinet_index=0, pcs_index=0`

如果无法从命名稳定解析，则会按同级排序位置推断，并返回：

```json
{
  "inferred_by_order": true
}
```

## 6. 代码入口

- 类定义：`get_device_topology_tool/tool.py`
- 导出入口：`get_device_topology_tool/__init__.py`
- 测试文件：`get_device_topology_tool/test_get_device_topology.py`

## 7. 调用示例

```python
from get_device_topology_tool import DeviceTopologyTool

tool = DeviceTopologyTool.from_config("toolkit_config.json")
result = tool.get_device_topology(site_code="HFHYZHEMSV3")
```

## 8. 测试

运行：

```powershell
python get_device_topology_tool\test_get_device_topology.py
```
