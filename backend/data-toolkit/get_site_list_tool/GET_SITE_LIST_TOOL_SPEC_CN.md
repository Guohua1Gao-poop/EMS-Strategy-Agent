# `get_site_list` 工具说明

## 1. 概述

`get_site_list` 用于一次性返回全部根站点列表和根站点总数。
这里的“根站点”指的是 `device_tree` 表中 `parent_device_id = 'root'` 的站点，也就是设备拓扑的顶层站点。

该工具不支持筛选、分页或搜索，调用后直接返回完整根站点清单。

## 2. 工具名称

```json
{
  "name": "get_site_list"
}
```

## 3. 数据来源

- 主数据来源：MySQL `emscloud.device_tree`
- 站点补充信息：MySQL `emscloud.station_info`

其中：
- 根站点判定口径：`device_tree.parent_device_id = 'root'`
- 站点去重口径：按 `LOWER(site_code)` 去重

## 4. 输入参数

```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

无参数。

## 5. 返回格式

```json
{
  "status": "success",
  "total": 2,
  "items": [
    {
      "site_code": "client002",
      "site_name": "Site A",
      "station_type": "BESS",
      "online_status": "1",
      "organization_name": "Org A",
      "primary_region": "Asia",
      "root_device_count": 2
    },
    {
      "site_code": "HFHYZHEMSV4",
      "site_name": "Site B",
      "station_type": "BESS",
      "online_status": "0",
      "organization_name": "Org B",
      "primary_region": "Europe",
      "root_device_count": 1
    }
  ]
}
```

## 6. 字段说明

- `site_code`：根站点编码，来自 `device_tree.site_code`
- `site_name`：站点名称，对应 `station_info.station_name`
- `station_type`：站点类型
- `online_status`：在线状态
- `organization_name`：组织名称
- `primary_region`：主区域
- `root_device_count`：该站点下直接挂在 `root` 的根设备数量

## 7. 代码位置

- 实现：[tool.py](d:/科研/北航国新院/电池/QWSX/储能系统云端数据访问/get_site_list_tool/tool.py)
- 导出入口：[__init__.py](d:/科研/北航国新院/电池/QWSX/储能系统云端数据访问/get_site_list_tool/__init__.py)
- 测试：[test_get_site_list.py](d:/科研/北航国新院/电池/QWSX/储能系统云端数据访问/get_site_list_tool/test_get_site_list.py)

## 8. 使用示例

```python
from get_site_list_tool import SiteListTool

tool = SiteListTool.from_config("toolkit_config.json")
result = tool.get_site_list()
```

## 9. 测试

```powershell
python get_site_list_tool\test_get_site_list.py
```
