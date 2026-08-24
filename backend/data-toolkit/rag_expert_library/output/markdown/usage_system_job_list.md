# 如何调用 system_job（list） / How to call system_job (list)

- `doc_id`: `usage_system_job_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `system_job`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 system_job 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for system_job.

## 中文内容
当用户想查询 system_job 对应的记录列表时，调用 get_data，metric=system_job，query_mode=list。

## English Content
When the user wants a record list for system_job, call get_data with metric=system_job and query_mode=list.

## Keywords ZH
system_job, sys_job, job_info, scheduler_job, 怎么查, 如何调用

## Keywords EN
system_job, sys_job, job_info, scheduler_job, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_job",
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
system_job

## Related Docs
metric_system_job

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
