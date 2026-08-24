from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from query_device_data_tool.tool import DeviceDataQueryTool


class FakeAdapter:
    def __init__(self) -> None:
        self.calls = []

    def query_sql(self, database: str, sql: str, limit: int) -> dict:
        self.calls.append((database, sql, limit))
        if "custom_field" in sql:
            return {"columns": ["ts", "custom_field"], "rows": [["2026-05-19T10:23:45Z", 123]]}
        if "pcs_fault_code_13" in sql:
            return {
                "columns": ["ts", "dc_side_output_power", "pcs_fault_code_1", "pcs_fault_code_13"],
                "rows": [["2026-05-19T10:23:45Z", 11.1, 0, 0]],
            }
        if "fault_code, system_fault_level" in sql:
            return {
                "columns": ["ts", "soc", "total_voltage", "total_current", "charge_enable", "discharge_enable", "fault_code", "system_fault_level"],
                "rows": [["2026-05-19T10:23:45Z", 85.6, 768.2, 12.5, 1, 1, 0, 0]],
            }
        return {
            "columns": ["ts", "grid_total_active_power"],
            "rows": [
                ["2026-05-19T08:00:00Z", 50.2],
                ["2026-05-19T08:00:10Z", 51.3],
            ],
        }


def main() -> None:
    tool = DeviceDataQueryTool(FakeAdapter(), "ems_cloud")

    latest = tool.query_device_data("soc", "client002", "cabinet_index:0,bmu_common_index:0")
    assert latest["status"] == "success"
    assert latest["records"][0]["soc"] == 85.6
    assert latest["records"][0]["fault_code"] == 0
    assert "bmu_common_snapshot" in tool.adapter.calls[0][1]
    assert "ORDER BY ts DESC LIMIT 1" in tool.adapter.calls[0][1]

    history = tool.query_device_data(
        "grid_power",
        "client002",
        "ems_index:0",
        "2026-05-19T08:00:00Z",
        "2026-05-19T09:00:00Z",
        1000,
    )
    assert history["status"] == "success"
    assert len(history["records"]) == 2
    assert "ORDER BY ts ASC LIMIT 1000" in tool.adapter.calls[1][1]

    pcs = tool.query_device_data("pcs_power", "client002", "pcs_index:0")
    assert pcs["status"] == "success"
    assert pcs["records"][0]["pcs_fault_code_13"] == 0

    custom = tool.query_device_data("pv_power", "client002", "pv_index:0", fields=["custom_field"])
    assert custom["status"] == "success"
    assert custom["records"][0]["custom_field"] == 123
    assert "SELECT ts, custom_field FROM pv_snapshot" in tool.adapter.calls[3][1]

    invalid = tool.query_device_data("soc", "client002", "cabinet_index")
    assert invalid["code"] == "INVALID_DEVICE_INDEX"

    missing = tool.query_device_data("soc", "client002", "cabinet_index:0")
    assert missing["code"] == "MISSING_DEVICE_INDEX"

    print("query_device_data tool tests passed")


if __name__ == "__main__":
    main()
