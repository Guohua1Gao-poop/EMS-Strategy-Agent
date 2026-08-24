from pathlib import Path

from agent_data_toolkit.config import load_config
from agent_data_toolkit.models import ToolRequest
from agent_data_toolkit.service import DataQueryToolkit


class FakeMySQLTopologyAdapter:
    config = {"type": "mysql"}
    allowed_databases = ["emscloud"]

    def fetch_device_topology_rows(
        self,
        database: str,
        site_code: str | None,
        device_id: str | None,
        include_children: bool,
        include_parents: bool,
        max_depth: int,
    ) -> list[dict]:
        rows = [
            {
                "site_code": "hfhyzhemsv3",
                "device_id": "EMS_hfhyzhemsv3_1",
                "parent_device_id": "root",
                "sort_no": 1,
                "device_name": "EMS_hfhyzhemsv3_1",
                "type": "EMS",
                "role": None,
                "depth": 0,
            },
            {
                "site_code": "hfhyzhemsv3",
                "device_id": "Cabinet_hfhyzhemsv3_1_4",
                "parent_device_id": "EMS_hfhyzhemsv3_1",
                "sort_no": 4,
                "device_name": "Cabinet_1",
                "type": "Cabinet",
                "role": "cabinet",
                "depth": 1,
            },
            {
                "site_code": "hfhyzhemsv3",
                "device_id": "EMU_hfhyzhemsv3_1_4_1",
                "parent_device_id": "Cabinet_hfhyzhemsv3_1_4",
                "sort_no": 1,
                "device_name": "EMU_1",
                "type": "EMU",
                "role": "energy_management_unit",
                "depth": 2,
            },
            {
                "site_code": "hfhyzhemsv3",
                "device_id": "BMS_hfhyzhemsv3_1_4_1_2",
                "parent_device_id": "EMU_hfhyzhemsv3_1_4_1",
                "sort_no": 2,
                "device_name": "BMS_1",
                "type": "BMS",
                "role": "battery_management",
                "depth": 3,
            },
            {
                "site_code": "hfhyzhemsv3",
                "device_id": "PCS_hfhyzhemsv3_1_4_1_3",
                "parent_device_id": "EMU_hfhyzhemsv3_1_4_1",
                "sort_no": 3,
                "device_name": "PCS_1",
                "type": "PCS",
                "role": "power_conversion",
                "depth": 3,
            },
        ]
        if device_id and not include_parents:
            device_ids = {"EMU_hfhyzhemsv3_1_4_1", "BMS_hfhyzhemsv3_1_4_1_2", "PCS_hfhyzhemsv3_1_4_1_3"}
            rows = [row for row in rows if row["device_id"] in device_ids]
        if device_id == "BMS_hfhyzhemsv3_1_4_1_2" and include_parents:
            device_ids = {
                "EMS_hfhyzhemsv3_1",
                "Cabinet_hfhyzhemsv3_1_4",
                "EMU_hfhyzhemsv3_1_4_1",
                "BMS_hfhyzhemsv3_1_4_1_2",
            }
            rows = [row for row in rows if row["device_id"] in device_ids]
        return rows


def build_toolkit() -> DataQueryToolkit:
    config = load_config(Path("toolkit_config.json"))
    toolkit = DataQueryToolkit(config)
    toolkit.sources["mysql_main"] = FakeMySQLTopologyAdapter()
    return toolkit


def test_site_topology() -> None:
    toolkit = build_toolkit()
    response = toolkit.handle(
        ToolRequest(
            tool="get_device_topology",
            args={"site_code": "HFHYZHEMSV3"},
        )
    )
    assert response.ok, response.error
    data = response.data
    root = data["topology"]["root"]

    assert data["status"] == "success"
    assert data["site_code"] == "HFHYZHEMSV3"
    assert data["total_device_count"] == 5
    assert root["device_id"] == "EMS_hfhyzhemsv3_1"
    assert root["inferred_indices"]["ems_index"] == 0

    cabinet = root["children"][0]
    assert cabinet["inferred_indices"]["cabinet_index"] == 0

    emu = cabinet["children"][0]
    assert emu["inferred_indices"]["cabinet_index"] == 0
    assert emu["inferred_indices"]["emu_index"] == 0

    bms = emu["children"][0]
    assert bms["inferred_indices"]["cabinet_index"] == 0
    assert bms["inferred_indices"]["bmu_common_index"] == 0

    pcs = emu["children"][1]
    assert pcs["inferred_indices"]["pcs_index"] == 0


def test_device_subtree_with_parents() -> None:
    toolkit = build_toolkit()
    response = toolkit.handle(
        ToolRequest(
            tool="get_device_topology",
            args={
                "device_id": "BMS_hfhyzhemsv3_1_4_1_2",
                "include_parents": True,
            },
        )
    )
    assert response.ok, response.error
    root = response.data["topology"]["root"]
    assert root["device_id"] == "EMS_hfhyzhemsv3_1"
    assert root["children"][0]["device_id"] == "Cabinet_hfhyzhemsv3_1_4"
    assert root["children"][0]["children"][0]["children"][0]["device_id"] == "BMS_hfhyzhemsv3_1_4_1_2"


def main() -> None:
    test_site_topology()
    test_device_subtree_with_parents()
    print("get_device_topology unit tests passed")


if __name__ == "__main__":
    main()
