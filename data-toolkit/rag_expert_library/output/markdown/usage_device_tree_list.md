# 如何调用 device_tree（list） / How to call device_tree (list)

- `doc_id`: `usage_device_tree_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `device_tree`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 device_tree 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for device_tree.

## 中文内容
当用户想查询 device_tree 对应的记录列表时，调用 get_data，metric=device_tree，query_mode=list。

## English Content
When the user wants a record list for device_tree, call get_data with metric=device_tree and query_mode=list.

## Keywords ZH
device_tree, device_hierarchy, device_parent, 怎么查, 如何调用

## Keywords EN
device_tree, device_hierarchy, device_parent, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_tree",
    "query_mode": "list",
    "limit": 50
  }
}
```

## Example Response
```json
null
```

## Related Metrics
device_tree

## Related Docs
metric_device_tree

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
