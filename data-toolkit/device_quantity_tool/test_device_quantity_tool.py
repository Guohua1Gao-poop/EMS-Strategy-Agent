from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from device_quantity_tool.tool import DeviceQuantityTool


class FakeAdapter:
    def query_sql(self, database: str, sql: str, limit: int) -> dict:
        if "COUNT(DISTINCT site_code)" in sql:
            return {"columns": ["count"], "rows": [[3]], "row_count": 1}
        if "UPPER(di.type) = UPPER('BMU')" in sql:
            return {"columns": ["count"], "rows": [[2]], "row_count": 1}
        if "SELECT COUNT(*) AS count FROM device_tree" in sql:
            return {"columns": ["count"], "rows": [[5]], "row_count": 1}
        return {"columns": ["count"], "rows": [[4]], "row_count": 1}


def main() -> None:
    tool = DeviceQuantityTool(FakeAdapter(), "emscloud")

    r1 = tool.get_device_quantity(scope="all_sites")
    assert r1["count"] == 3

    r2 = tool.get_device_quantity(scope="site", site_code="HFHYZHEMSV3")
    assert r2["count"] == 5

    r3 = tool.get_device_quantity(scope="type", device_id="EMS_hfhyzhemsv3_1", device_type="BMU")
    assert r3["count"] == 2

    r4 = tool.get_device_quantity(scope="device", device_id="EMS_hfhyzhemsv3_1")
    assert r4["count"] == 4

    err = tool.get_device_quantity(scope="type", device_id="EMS_hfhyzhemsv3_1")
    assert err["status"] == "error"

    print("device_quantity_tool tests passed")


if __name__ == "__main__":
    main()
