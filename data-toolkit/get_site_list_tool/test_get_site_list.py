from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from get_site_list_tool.tool import SiteListTool


class FakeAdapter:
    def query_sql(self, database: str, sql: str, limit: int) -> dict:
        return {
            "columns": [
                "site_code",
                "station_name",
                "station_type",
                "online_status",
                "organization_name",
                "primary_region",
                "root_device_count",
            ],
            "rows": [
                ["client002", "Site A", "BESS", "1", "Org A", "Asia", 2],
                ["HFHYZHEMSV4", "Site B", "BESS", "0", "Org B", "Europe", 1],
            ],
            "row_count": 2,
        }


def main() -> None:
    tool = SiteListTool(FakeAdapter(), "emscloud")
    result = tool.get_site_list()
    assert result["status"] == "success"
    assert result["total"] == 2
    assert result["items"][0]["site_code"] == "client002"
    assert result["items"][0]["root_device_count"] == 2
    assert result["items"][1]["site_name"] == "Site B"
    print("get_site_list tool tests passed")


if __name__ == "__main__":
    main()
