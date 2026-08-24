from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from get_device_topology_tool.tool import DeviceTopologyTool


class FakeAdapter:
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
                "role": "master",
            },
            {
                "site_code": "hfhyzhemsv3",
                "device_id": "Cabinet_hfhyzhemsv3_1_4",
                "parent_device_id": "EMS_hfhyzhemsv3_1",
                "sort_no": 4,
                "device_name": "Cabinet_1",
                "type": "Cabinet",
                "role": "master",
            },
            {
                "site_code": "hfhyzhemsv3",
                "device_id": "EMU_hfhyzhemsv3_1_4_1",
                "parent_device_id": "Cabinet_hfhyzhemsv3_1_4",
                "sort_no": 1,
                "device_name": "EMU_1",
                "type": "EMU",
                "role": "cabinet_controller",
            },
            {
                "site_code": "hfhyzhemsv3",
                "device_id": "BMS_hfhyzhemsv3_1_4_1_2",
                "parent_device_id": "EMU_hfhyzhemsv3_1_4_1",
                "sort_no": 2,
                "device_name": "BMS_1",
                "type": "BMS",
                "role": "battery_management",
            },
            {
                "site_code": "hfhyzhemsv3",
                "device_id": "PCS_hfhyzhemsv3_1_4_1_3",
                "parent_device_id": "EMU_hfhyzhemsv3_1_4_1",
                "sort_no": 3,
                "device_name": "PCS_1",
                "type": "PCS",
                "role": "grid_interface",
            },
        ]
        if device_id == "BMS_hfhyzhemsv3_1_4_1_2" and include_parents:
            return rows[:4]
        return rows


def main() -> None:
    tool = DeviceTopologyTool(FakeAdapter(), "emscloud")

    topology = tool.get_device_topology(site_code="HFHYZHEMSV3")
    assert topology["status"] == "success"
    assert topology["site_code"] == "HFHYZHEMSV3"
    assert topology["topology"]["root"]["device_id"] == "EMS_hfhyzhemsv3_1"
    assert topology["topology"]["root"]["inferred_indices"]["ems_index"] == 0

    emu = topology["topology"]["root"]["children"][0]["children"][0]
    assert emu["inferred_indices"]["cabinet_index"] == 0
    assert emu["inferred_indices"]["emu_index"] == 0

    bms = emu["children"][0]
    assert bms["inferred_indices"]["bmu_common_index"] == 0

    subtree = tool.get_device_topology(
        device_id="BMS_hfhyzhemsv3_1_4_1_2",
        include_parents=True,
    )
    assert subtree["status"] == "success"
    assert subtree["topology"]["root"]["device_id"] == "EMS_hfhyzhemsv3_1"
    assert subtree["topology"]["root"]["children"][0]["children"][0]["children"][0]["device_id"] == "BMS_hfhyzhemsv3_1_4_1_2"

    invalid = tool.get_device_topology()
    assert invalid["status"] == "error"
    assert invalid["code"] == "MISSING_REQUIRED_ARG"

    print("get_device_topology standalone tests passed")


if __name__ == "__main__":
    main()
