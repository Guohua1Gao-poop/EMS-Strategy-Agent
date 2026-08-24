# 工具调用流程模板

这个模板适合给大模型或 agent executor 使用，作为运行时步骤约束。

## 步骤 1：获取工具清单

调用：

```python
tool_manager.list_tools()
```

得到类似结果：

```python
[
  {
    "name": "get_device_quantity",
    "summary": "统计站点、设备或指定类型子设备的数量",
    "description": "用于回答有几个站点、某站点有几个设备、某设备下有几个BMU等问题。",
    "tags": ["count", "site", "device", "topology"]
  }
]
```

## 步骤 2：选择工具

根据用户问题，从工具清单中找最匹配的工具：

- 数量统计 -> `get_device_quantity`
- 拓扑关系 -> `get_device_topology`
- 实时值/历史值 -> `query_device_data`

## 步骤 3：读取工具说明

调用：

```python
tool_manager.get_tool_spec("get_device_quantity")
```

读取返回中的 `content`，重点关注：

- 这个工具适合解决什么问题
- 必填参数有哪些
- 支持哪些枚举值
- 返回格式是什么

## 步骤 4：构造参数

例如用户问：“这个 EMS 下有几个 BMU”

可以构造：

```python
{
  "scope": "type",
  "device_id": "EMS_hfhyzhemsv3_1",
  "device_type": "BMU"
}
```

## 步骤 5：统一调用

调用：

```python
tool_manager.invoke_tool(
    "get_device_quantity",
    {
        "scope": "type",
        "device_id": "EMS_hfhyzhemsv3_1",
        "device_type": "BMU"
    },
    config_path="toolkit_config.json"
)
```

## 步骤 6：基于返回结果回答

例如返回：

```python
{
  "status": "success",
  "scope": "type",
  "count": 2,
  "device_id": "EMS_hfhyzhemsv3_1",
  "device_type": "BMU",
  "include_self": False
}
```

则回答时应基于 `count=2`，不要脱离工具结果自由发挥。
