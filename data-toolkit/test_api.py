from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from agent_data_toolkit.config import load_config
from agent_data_toolkit.models import ToolRequest
from agent_data_toolkit.service import DataQueryToolkit


CONFIG_PATH = Path(__file__).with_name("toolkit_config.json")
toolkit = DataQueryToolkit(load_config(CONFIG_PATH))

app = FastAPI(title="Agent Data Toolkit Test API", version="1.0.0")


class InvokePayload(BaseModel):
    tool: str = Field(..., description="Tool name to invoke")
    args: dict = Field(default_factory=dict, description="Tool arguments")
    request_id: str | None = Field(default=None, description="Optional request id")


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "agent-data-toolkit", "config": str(CONFIG_PATH)}


@app.get("/tools")
def tools() -> dict:
    return {
        "ok": True,
        "tools": [
            "get_device_topology",
            "get_data",
            "list_sources",
            "list_databases",
            "list_tables",
            "describe_table",
            "preview_table",
            "query_table",
            "query_timeseries",
            "query_sql",
        ],
    }


@app.post("/invoke")
def invoke(payload: InvokePayload) -> dict:
    response = toolkit.handle(
        ToolRequest(tool=payload.tool, args=payload.args, request_id=payload.request_id)
    )
    body = response.to_dict()
    if not body["ok"]:
        raise HTTPException(status_code=400, detail=body)
    return body
