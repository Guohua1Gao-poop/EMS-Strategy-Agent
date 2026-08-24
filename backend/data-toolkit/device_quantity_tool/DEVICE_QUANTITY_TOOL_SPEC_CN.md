# `get_device_quantity` 工具说明

## 1. 概述

`get_device_quantity` 用于回答“有几个”这类统计问题，适合以下场景：

- 我有几个站点
- 某个站点有几个设备
- 某个设备下面有几个子设备
- 某个设备下面有几个 `BMU`

该工具是一个独立工具，放在 `device_quantity_tool/` 目录下，不依赖修改其他已有工具结构。

## 2. 工具名称

```json
{
  "name": "get_device_quantity"
}
```

## 3. 统计依据

工具使用 MySQL 中的两张表：

- `device_tree`：设备树结构
- `device_info`：设备类型信息

统计规则：

- 站点数量：按 `device_tree` 中根节点站点去重统计
- 站点设备数量：按 `site_code` 统计该站点下的设备节点数
- 设备子树数量：按 `device_id` 递归统计子树节点数
- 指定类型数量：按 `device_id` 递归展开子树后，再按 `device_info.type` 过滤统计

## 4. 输入参数

```json
{
  "type": "object",
  "properties": {
    "scope": {
      "type": "string",
      "enum": ["all_sites", "site", "device", "type"]
    },
    "site_code": {
      "type": "string"
    },
    "device_id": {
      "type": "string"
    },
    "device_type": {
      "type": "string"
    },
    "include_self": {
      "type": "boolean",
      "default": false
    }
  },
  "required": ["scope"],
  "additionalProperties": false
}
```

字段说明：

- `scope`：统计范围
  - `all_sites`：所有站点数
  - `site`：某个站点下的设备总数
  - `device`：某个设备子树中的节点数
  - `type`：某个设备子树中指定类型的节点数
- `site_code`：当 `scope=site` 时必填
- `device_id`：当 `scope=device` 或 `scope=type` 时必填
- `device_type`：当 `scope=type` 时必填，例如 `BMU`、`PCS`、`EMS`
- `include_self`：当按设备子树统计时，是否把当前设备自己计入结果

## 5. 返回格式

成功返回：

```json
{
  "status": "success",
  "scope": "type",
  "count": 2,
  "device_id": "EMS_hfhyzhemsv3_1",
  "device_type": "BMU",
  "include_self": false
}
```

错误返回：

```json
{
  "status": "error",
  "code": "MISSING_REQUIRED_ARG",
  "message": "type_scope 需要 device_type",
  "hint": "请提供 device_type"
}
```

## 6. 统计口径说明

### 6.1 `all_sites`

统计根节点站点数，对应 SQL 逻辑：

```sql
SELECT COUNT(DISTINCT site_code) AS count
FROM device_tree
WHERE parent_device_id = 'root';
```

### 6.2 `site`

统计某个站点下的设备节点总数，对应逻辑：

```sql
SELECT COUNT(*) AS count
FROM device_tree
WHERE LOWER(site_code) = LOWER(?);
```

### 6.3 `device`

从指定 `device_id` 开始递归展开子树，统计节点数。

- `include_self=false`：不统计当前设备自己，只统计子节点
- `include_self=true`：当前设备自己也会被计入

### 6.4 `type`

先递归展开指定设备的子树，再筛选指定设备类型，例如：

- `BMU`
- `PCS`
- `EMU`
- `Cabinet`

类型比较时使用大小写不敏感匹配。

## 7. 代码位置

- 工具实现：[tool.py](d:\科研\北航国新院\电池\QWSX\储能系统云端数据访问\device_quantity_tool\tool.py)
- 导出入口：[__init__.py](d:\科研\北航国新院\电池\QWSX\储能系统云端数据访问\device_quantity_tool\__init__.py)
- 测试文件：[test_device_quantity_tool.py](d:\科研\北航国新院\电池\QWSX\储能系统云端数据访问\device_quantity_tool\test_device_quantity_tool.py)

## 8. 使用示例

### 8.1 统计所有站点数

```python
from device_quantity_tool import DeviceQuantityTool

tool = DeviceQuantityTool.from_config("toolkit_config.json")
result = tool.get_device_quantity(scope="all_sites")
```

### 8.2 统计某个站点的设备总数

```python
result = tool.get_device_quantity(
    scope="site",
    site_code="HFHYZHEMSV3",
)
```

### 8.3 统计某个设备下的 BMU 数量

```python
result = tool.get_device_quantity(
    scope="type",
    device_id="EMS_hfhyzhemsv3_1",
    device_type="BMU",
)
```

### 8.4 统计某个设备子树节点数

```python
result = tool.get_device_quantity(
    scope="device",
    device_id="EMS_hfhyzhemsv3_1",
    include_self=False,
)
```

## 9. 测试

运行：

```powershell
python device_quantity_tool\test_device_quantity_tool.py
```

当前测试覆盖：

- 所有站点数量
- 站点设备数量
- 指定类型数量
- 设备子树数量
- 缺少必填参数时报错
