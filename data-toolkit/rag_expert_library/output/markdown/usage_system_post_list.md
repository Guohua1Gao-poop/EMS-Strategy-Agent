# 如何调用 system_post（list） / How to call system_post (list)

- `doc_id`: `usage_system_post_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `system_post`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 system_post 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for system_post.

## 中文内容
当用户想查询 system_post 对应的记录列表时，调用 get_data，metric=system_post，query_mode=list。

## English Content
When the user wants a record list for system_post, call get_data with metric=system_post and query_mode=list.

## Keywords ZH
system_post, sys_post, post_info, 怎么查, 如何调用

## Keywords EN
system_post, sys_post, post_info, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_post",
    "query_mode": "list",
    "limit": 100
  }
}
```

## Example Response
```json
null
```

## Related Metrics
system_post

## Related Docs
metric_system_post

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
