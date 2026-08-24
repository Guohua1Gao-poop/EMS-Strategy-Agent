# 数据指标说明与 `get_data` 调用指南

## 1. 你的数据大致包括什么

当前数据主要分成两类：

### 1.1 TDengine 时序数据

主要是设备运行过程中的实时/历史数值，核心表族包括：

- `bmu_common_*` / `bmu_common_snapshot`
  - SOC、SOH、电压、电流、功率、温度、绝缘、电池累计能量等
- `bmu_*`
  - 电芯电压列表、电芯温度列表等
- `ems_*` / `ems_snapshot`
  - EMS 电网侧三相电压、电流、有功/无功/视在功率、进出电量等
- `pcs_*` / `pcs_snapshot`
  - PCS 电压、电流、功率、频率、温度、累计充放电量等
- `pv_*` / `pv_snapshot` / `tpv_*`
  - 光伏发电量、功率、逆变器状态等
- `pvcon_*` / `pvcon_snapshot`
  - 光伏变流器功率与发电量
- `gm_*` / `grid_meter_snapshot`
  - 电表/并网侧功率、电压、电流、进出电量
- `tms_*` / `tms_snapshot`
  - 热管理系统温度、压力、模式等
- `emu_*`
  - 柜级控制、能量、命令值等

### 1.2 MySQL 业务数据

主要是配置、台账、告警、工单、站点和系统管理数据，核心表包括：

- `device_info`
- `device_tree`
- `station_info`
- `site_configuration`
- `site_optimization_config`
- `ems_fault_alarm_snapshot`
- `ems_alarm_type_dict`
- `ems_work_order`
- `ems_work_order_attachment`
- `config_sync_log`
- `export_record`
- `sys_user`
- `sys_role`

---

## 2. 推荐的统一调用方式

统一使用：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "指标名",
    "query_mode": "查询模式"
  }
}
```

常用查询模式：

- `latest`: 查最新一条
- `range`: 查某时间段数据
- `list`: 查表记录列表

常用附加参数：

- `start_time`
- `end_time`
- `limit`
- `order`
- `entity_id`
- `filters`
- `fields`

---

## 3. 时序指标怎么调用

## 3.1 SOC

### 最新 SOC

```json
{
  "tool": "get_data",
  "args": {
    "metric": "soc",
    "query_mode": "latest"
  }
}
```

### 某时间段 SOC 变化

```json
{
  "tool": "get_data",
  "args": {
    "metric": "soc",
    "query_mode": "range",
    "start_time": "2026-03-20T00:00:00Z",
    "end_time": "2026-03-21T00:00:00Z",
    "limit": 100,
    "order": "ASC"
  }
}
```

返回会包含：

- 时间 `ts`
- SOC 数值
- 实际使用的表和字段

## 3.2 SOH

```json
{
  "tool": "get_data",
  "args": {
    "metric": "soh",
    "query_mode": "latest"
  }
}
```

## 3.3 电压

### 电池总电压

```json
{
  "tool": "get_data",
  "args": {
    "metric": "battery_voltage",
    "query_mode": "latest"
  }
}
```

### 电网三相电压

```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_voltage",
    "query_mode": "latest"
  }
}
```

如果想看时间段变化：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_voltage",
    "query_mode": "range",
    "start_time": "2026-03-20T00:00:00Z",
    "end_time": "2026-03-20T12:00:00Z",
    "fields": ["grid_phase_a_voltage", "grid_phase_b_voltage", "grid_phase_c_voltage"],
    "limit": 200,
    "order": "ASC"
  }
}
```

## 3.4 电流

### 电池总电流

```json
{
  "tool": "get_data",
  "args": {
    "metric": "battery_current",
    "query_mode": "latest"
  }
}
```

### 电网三相电流

```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_current",
    "query_mode": "latest"
  }
}
```

## 3.5 功率

### 通用功率

```json
{
  "tool": "get_data",
  "args": {
    "metric": "power",
    "query_mode": "latest"
  }
}
```

### EMS 功率

```json
{
  "tool": "get_data",
  "args": {
    "metric": "ems_power",
    "query_mode": "latest"
  }
}
```

### PCS 功率

```json
{
  "tool": "get_data",
  "args": {
    "metric": "pcs_power",
    "query_mode": "latest"
  }
}
```

### 光伏功率

```json
{
  "tool": "get_data",
  "args": {
    "metric": "pv_power",
    "query_mode": "latest"
  }
}
```

### 变流器功率

```json
{
  "tool": "get_data",
  "args": {
    "metric": "pvcon_power",
    "query_mode": "latest"
  }
}
```

### 并网/电表侧功率

```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_power",
    "query_mode": "latest"
  }
}
```

## 3.6 能量

### 充电能量

```json
{
  "tool": "get_data",
  "args": {
    "metric": "charge_energy",
    "query_mode": "latest"
  }
}
```

### 放电能量

```json
{
  "tool": "get_data",
  "args": {
    "metric": "discharge_energy",
    "query_mode": "latest"
  }
}
```

### 电网输入电量

```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_energy_import",
    "query_mode": "latest"
  }
}
```

### 电网输出电量

```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_energy_export",
    "query_mode": "latest"
  }
}
```

### 光伏日发电量 / 总发电量

```json
{
  "tool": "get_data",
  "args": {
    "metric": "pv_generation_daily",
    "query_mode": "latest"
  }
}
```

```json
{
  "tool": "get_data",
  "args": {
    "metric": "pv_generation_total",
    "query_mode": "latest"
  }
}
```

## 3.7 温度

### 电芯最高温度

```json
{
  "tool": "get_data",
  "args": {
    "metric": "cell_temp_max",
    "query_mode": "latest"
  }
}
```

### 电芯最低温度

```json
{
  "tool": "get_data",
  "args": {
    "metric": "cell_temp_min",
    "query_mode": "latest"
  }
}
```

### 电芯平均温度

```json
{
  "tool": "get_data",
  "args": {
    "metric": "cell_temp_avg",
    "query_mode": "latest"
  }
}
```

### PCS 温度

```json
{
  "tool": "get_data",
  "args": {
    "metric": "pcs_temperature",
    "query_mode": "latest"
  }
}
```

### TMS 进/出口温度

```json
{
  "tool": "get_data",
  "args": {
    "metric": "tms_outlet_temp",
    "query_mode": "latest"
  }
}
```

```json
{
  "tool": "get_data",
  "args": {
    "metric": "tms_inlet_temp",
    "query_mode": "latest"
  }
}
```

## 3.8 绝缘、电频、故障码

绝缘：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "insulation_resistance",
    "query_mode": "latest"
  }
}
```

频率：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "frequency",
    "query_mode": "latest"
  }
}
```

故障码：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "fault_code",
    "query_mode": "latest"
  }
}
```

---

## 4. 业务实体怎么调用

## 4.1 设备信息

查设备列表：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_info",
    "query_mode": "list",
    "limit": 20
  }
}
```

查指定设备：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_info",
    "query_mode": "list",
    "entity_id": "BMS_client002_1_4_1_2"
  }
}
```

## 4.2 设备层级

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

## 4.3 站点信息

```json
{
  "tool": "get_data",
  "args": {
    "metric": "station_info",
    "query_mode": "list",
    "limit": 20
  }
}
```

## 4.4 站点配置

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

## 4.5 优化配置

```json
{
  "tool": "get_data",
  "args": {
    "metric": "optimization_config",
    "query_mode": "list",
    "limit": 20
  }
}
```

## 4.6 告警快照

```json
{
  "tool": "get_data",
  "args": {
    "metric": "alarm_snapshot",
    "query_mode": "list",
    "limit": 50
  }
}
```

## 4.7 告警字典

```json
{
  "tool": "get_data",
  "args": {
    "metric": "alarm_dict",
    "query_mode": "list",
    "limit": 100
  }
}
```

## 4.8 工单与附件

工单：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "work_order",
    "query_mode": "list",
    "limit": 50
  }
}
```

附件：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "work_order_attachment",
    "query_mode": "list",
    "limit": 50
  }
}
```

## 4.9 导出记录、同步日志

导出记录：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "export_record",
    "query_mode": "list",
    "limit": 50
  }
}
```

同步日志：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "config_sync_log",
    "query_mode": "list",
    "limit": 50
  }
}
```

## 4.10 系统用户和角色

用户：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_user",
    "query_mode": "list",
    "limit": 50
  }
}
```

角色：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_role",
    "query_mode": "list",
    "limit": 50
  }
}
```

## 4.11 部门、岗位、菜单

部门：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_department",
    "query_mode": "list",
    "limit": 50
  }
}
```

岗位：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_post",
    "query_mode": "list",
    "limit": 50
  }
}
```

菜单：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_menu",
    "query_mode": "list",
    "limit": 100
  }
}
```

## 4.12 平台配置与字典

平台配置：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_config",
    "query_mode": "list",
    "limit": 100
  }
}
```

字典类型：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "dict_type",
    "query_mode": "list",
    "limit": 100
  }
}
```

字典数据：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "dict_data",
    "query_mode": "list",
    "limit": 100
  }
}
```

## 4.13 定时任务与运行日志

任务定义：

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

任务日志：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_job_log",
    "query_mode": "list",
    "limit": 100
  }
}
```

## 4.14 登录日志与操作审计

登录日志：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "login_log",
    "query_mode": "list",
    "limit": 100
  }
}
```

操作审计：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "operation_log",
    "query_mode": "list",
    "limit": 100
  }
}
```

---

## 5. 常见进阶用法

## 5.1 指定返回字段

例如查某时间段的电压，只要两相：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_voltage",
    "query_mode": "range",
    "start_time": "2026-03-20T00:00:00Z",
    "end_time": "2026-03-20T02:00:00Z",
    "fields": ["grid_phase_a_voltage", "grid_phase_b_voltage"],
    "limit": 100,
    "order": "ASC"
  }
}
```

## 5.2 自定义筛选

例如查某类设备：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_info",
    "query_mode": "list",
    "filters": [
      {
        "field": "type",
        "op": "=",
        "value": "BMS"
      }
    ],
    "limit": 20
  }
}
```

## 5.3 使用别名

这些写法也能工作：

- `SOC`
- `battery_soc`
- `state_of_charge`
- `pv_total_power`
- `site_config`
- `alarm_type_dict`

---

## 6. 目前基本覆盖了哪些可查信息

已覆盖的大类：

- SOC / SOH
- 电压 / 电流 / 功率 / 能量 / 温度
- 绝缘 / 频率 / 故障码
- 设备信息 / 设备树 / 站点信息
- 站点配置 / 优化配置
- 告警快照 / 告警字典
- 工单 / 工单附件
- 导出记录 / 同步日志
- 系统用户 / 角色 / 部门 / 岗位 / 菜单
- 平台配置 / 字典 / 定时任务 / 登录日志 / 操作审计

如果后面还要补新的指标，直接往 `metric_catalog.json` 增加一项即可。
