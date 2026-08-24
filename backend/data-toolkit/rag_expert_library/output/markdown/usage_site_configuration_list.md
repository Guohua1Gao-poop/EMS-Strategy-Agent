# 如何调用 site_configuration（list） / How to call site_configuration (list)

- `doc_id`: `usage_site_configuration_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `site_configuration`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 site_configuration 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for site_configuration.

## 中文内容
当用户想查询 site_configuration 对应的记录列表时，调用 get_data，metric=site_configuration，query_mode=list。

## English Content
When the user wants a record list for site_configuration, call get_data with metric=site_configuration and query_mode=list.

## Keywords ZH
site_configuration, site_config, ems_site_config, 怎么查, 如何调用

## Keywords EN
site_configuration, site_config, ems_site_config, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "site_configuration",
    "query_mode": "list",
    "limit": 20
  }
}
```

## Example Response
```json
null
```

## Related Metrics
site_configuration

## Related Docs
metric_site_configuration

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
