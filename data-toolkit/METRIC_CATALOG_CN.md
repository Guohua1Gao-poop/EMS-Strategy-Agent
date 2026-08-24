# `metric_catalog.json` 中文注释版维护说明

## 1. 这份文件是干什么的

`metric_catalog.json` 是统一工具 `get_data` 的“指标说明库”。

它的作用是：

- 把外部想查询的“业务指标名”映射到真实的数据源、库、表和字段
- 让外部不用自己记表名、字段名
- 让 `get_data` 自动决定去哪里取数

例如：

- 想查 `soc`
- 工具会自动找到 `tdengine_http` 的 `ems_cloud`
- 再自动定位到 `bmu_common_*` 这类表
- 最后优先用字段 `soc`

所以你后续扩展能力时，核心工作通常不是改代码，而是补这份 `metric_catalog.json`。

---

## 2. 一个 metric 条目的标准结构

下面是一个典型的时序指标定义：

```json
{
  "soc": {
    "label": "Battery state of charge",
    "aliases": ["SOC", "battery_soc", "state_of_charge"],
    "category": "timeseries",
    "source": "tdengine_http",
    "database": "ems_cloud",
    "table_candidates": [
      "bmu_common_*",
      "bmu_common_snapshot"
    ],
    "field_candidates": [
      "soc",
      "real_soc",
      "soc_display"
    ],
    "time_field": "ts",
    "default_query_mode": "latest",
    "default_order": "DESC",
    "default_limit": 100
  }
}
```

下面是一个典型的表类指标定义：

```json
{
  "device_info": {
    "label": "Device information",
    "aliases": ["devices", "device"],
    "category": "table",
    "source": "mysql_main",
    "database": "emscloud",
    "table": "device_info",
    "default_fields": [
      "site_code",
      "ems_id",
      "device_id",
      "device_name",
      "type"
    ],
    "entity_field": "device_id",
    "default_query_mode": "list",
    "default_limit": 20,
    "default_order_field": "device_id",
    "default_order_direction": "ASC"
  }
}
```

---

## 3. 每个字段是什么意思

## 3.1 通用字段

### `label`

- 含义：这个 metric 的人类可读名称
- 建议：用英文或中英都能看懂的短语

### `aliases`

- 含义：这个指标的别名列表
- 用途：外部调用时，除了主名，还可以用别名匹配
- 例如：
  - `soc`
  - `SOC`
  - `battery_soc`
  - `state_of_charge`

建议：

- 常用缩写写进去
- 中文别名如果后续要支持，也可以加

### `category`

- 含义：指标类别
- 当前支持：
  - `timeseries`
  - `table`

解释：

- `timeseries`：TDengine 这类按时间变化的数据
- `table`：MySQL 这类表记录型数据

### `source`

- 含义：默认数据源
- 当前常用值：
  - `tdengine_http`
  - `mysql_main`

### `database`

- 含义：默认数据库名

---

## 3.2 时序类字段

这些字段只适用于 `category = "timeseries"`。

### `table_candidates`

- 含义：可能包含该指标的候选表列表
- 支持两种写法：
  - 精确表名：`bmu_common_client002_0_0_0_0`
  - 前缀通配：`bmu_common_*`

建议：

- 把最可信、最常用的具体表放前面
- 把兜底的通配表放后面

### `field_candidates`

- 含义：候选字段列表，按优先级排序
- 工具会按顺序尝试匹配

例如：

```json
"field_candidates": ["soc", "real_soc", "soc_display"]
```

建议：

- 第一个放最想要的真实值字段
- 后面的字段作为备选

### `time_field`

- 含义：时间字段名
- 目前 TDengine 里基本都是 `ts`

### `default_query_mode`

- 含义：默认查询模式
- 常见：
  - `latest`
  - `range`

### `default_order`

- 含义：默认时间排序
- 常见：
  - `DESC`：取最新数据时更常用
  - `ASC`：看时间序列趋势时更常用

### `default_limit`

- 含义：默认返回条数

---

## 3.3 表类字段

这些字段只适用于 `category = "table"`。

### `table`

- 含义：固定表名

### `default_fields`

- 含义：默认返回哪些字段

建议：

- 放最有业务意义的字段
- 不要默认放过多低价值字段
- 对敏感字段要谨慎，比如 `password`

### `entity_field`

- 含义：外部传 `entity_id` 时，对应匹配哪一列

例如：

- 设备信息里用 `device_id`
- 站点信息里用 `station_id`
- 工单里可以用 `order_no`

### `default_query_mode`

- 表类一般用：
  - `list`
  - `snapshot`

### `default_limit`

- 默认返回多少条记录

### `default_order_field`

- 默认排序字段

### `default_order_direction`

- 默认排序方向

---

## 4. 怎么新增一个 metric

建议按这 5 步做。

### 第一步：先确定它属于哪一类

问自己：

- 它是随时间变化的数值吗？
  - 是：`timeseries`
- 它是表里的记录吗？
  - 是：`table`

### 第二步：确定真实来源

确定：

- 数据源是 `mysql_main` 还是 `tdengine_http`
- 数据库名是什么
- 表名大概在哪
- 字段名是什么

### 第三步：先写最小版本

时序类最小版本：

```json
{
  "my_metric": {
    "label": "My metric",
    "category": "timeseries",
    "source": "tdengine_http",
    "database": "ems_cloud",
    "table_candidates": ["some_table_*"],
    "field_candidates": ["some_field"],
    "time_field": "ts",
    "default_query_mode": "latest",
    "default_order": "DESC"
  }
}
```

表类最小版本：

```json
{
  "my_table_metric": {
    "label": "My table metric",
    "category": "table",
    "source": "mysql_main",
    "database": "emscloud",
    "table": "some_table",
    "default_fields": ["id", "name"],
    "default_query_mode": "list",
    "default_limit": 20
  }
}
```

### 第四步：补别名

为了方便外部调用，补上：

- 英文缩写
- 常见全称
- 中文别名（如果你后续希望支持）

### 第五步：实际测试

新增后，马上测：

```powershell
python tool_cli.py --tool get_data --args-file your_example.json
```

---

## 5. 如何判断某个字段值不值得做成 metric

建议做成 metric 的：

- 外部经常要查
- 名字稳定
- 含义清晰
- 适合作为独立业务指标

例如：

- `soc`
- `soh`
- `total_voltage`
- `grid_total_active_power`
- `station_info`
- `alarm_snapshot`

不建议单独做成 metric 的：

- 只用于内部计算
- 语义太模糊
- 很少被直接问到
- 更适合通过 `fields` 自定义取

例如：

- 某些中间状态位
- 某些冗余版本字段
- 仅调试使用的字段

---

## 6. 推荐维护策略

建议你后续维护时按这三层理解：

### 第一层：高频业务指标

最优先维护：

- `soc`
- `soh`
- 电压、电流、功率、能量、温度
- 设备信息、站点信息、告警、工单

### 第二层：重要但不高频

例如：

- 同步日志
- 导出记录
- 角色、用户、配置

### 第三层：保留给底层工具

如果一个需求非常零散，不适合做 metric，就继续用：

- `query_table`
- `query_timeseries`
- `query_sql`

---

## 7. 维护时的注意事项

- `metric_catalog.json` 必须保持合法 JSON 格式，不能直接写注释
- 如果要写说明，请写到这份文档里，不要写进 JSON
- 修改 `table_candidates` 或 `field_candidates` 后，最好立刻做真实查询验证
- `field_candidates` 的顺序非常重要，越想优先匹配的字段越要放前面
- 对 MySQL 表，不建议默认暴露敏感字段

---

## 8. 推荐你后续怎么扩展

后面如果你继续补充，建议优先补：

- 电芯电压/温度列表类的聚合视图
- EMS 配置类指标
- BMS 运行状态类指标
- TMS 压力类指标
- 更多站点/组织维度信息

当前已经补入的高价值 MySQL 业务/系统 metric 包括：

- `device_info`
- `device_tree`
- `station_info`
- `site_configuration`
- `optimization_config`
- `general_config`
- `alarm_snapshot`
- `alarm_dict`
- `work_order`
- `work_order_attachment`
- `export_record`
- `config_sync_log`
- `system_user`
- `system_role`
- `system_department`
- `system_config`
- `dict_type`
- `dict_data`
- `system_job`
- `system_job_log`
- `login_log`
- `operation_log`
- `system_menu`
- `system_post`

如果你不确定某个字段该不该做成 metric，最简单的判断标准就是：

**这个字段是否会被外部反复用“业务名字”来提问。**

如果答案是会，那就值得做成 metric。
