TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_device_topology",
            "description": "Get the device topology tree for a site or device, including device type, role, parent-child relationships, sort order, and inferred query indices.",
            "parameters": {
                "type": "object",
                "properties": {
                    "site_code": {
                        "type": "string",
                        "description": "Site identifier such as client002 or HFHYZHEMSV3. Required if device_id is not provided.",
                    },
                    "device_id": {
                        "type": "string",
                        "description": "Device identifier such as EMS_hfhyzhemsv3_1. Required if site_code is not provided.",
                    },
                    "include_children": {
                        "type": "boolean",
                        "description": "Whether to recursively include child devices. Default true.",
                    },
                    "include_parents": {
                        "type": "boolean",
                        "description": "Whether to include the parent chain when device_id is provided. Default false.",
                    },
                    "max_depth": {
                        "type": "integer",
                        "minimum": 0,
                        "description": "Maximum recursion depth. Default 10.",
                    },
                    "source": {
                        "type": "string",
                        "description": "Optional source override. Default mysql_main.",
                    },
                    "database": {
                        "type": "string",
                        "description": "Optional database override. Default emscloud.",
                    },
                },
                "oneOf": [
                    {"required": ["site_code"]},
                    {"required": ["device_id"]},
                ],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_data",
            "description": "Unified semantic data access entry. Use this when you want a business metric such as soc, power or device_info without manually choosing tables and fields.",
            "parameters": {
                "type": "object",
                "properties": {
                    "metric": {"type": "string", "description": "Metric name such as soc, power or device_info"},
                    "query_mode": {"type": "string", "enum": ["latest", "range", "list", "snapshot"]},
                    "start_time": {"type": "string"},
                    "end_time": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1},
                    "filters": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "field": {"type": "string"},
                                "op": {"type": "string"},
                                "value": {},
                            },
                            "required": ["field", "op", "value"],
                            "additionalProperties": False,
                        },
                    },
                    "fields": {"type": "array", "items": {"type": "string"}},
                    "source_hint": {"type": "string"},
                    "entity_id": {"type": "string"},
                    "order": {"type": "string", "enum": ["ASC", "DESC", "asc", "desc"]},
                },
                "required": ["metric"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_sources",
            "description": "List available data sources and their allowed databases.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_databases",
            "description": "List accessible databases under a given source.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string", "description": "Source name such as mysql_main or tdengine_http"}
                },
                "required": ["source"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tables",
            "description": "List tables or stables in a database with pagination.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "database": {"type": "string"},
                    "table_kind": {"type": "string", "enum": ["all", "table", "stable"]},
                    "page": {"type": "integer", "minimum": 1},
                    "page_size": {"type": "integer", "minimum": 1},
                },
                "required": ["source", "database"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "describe_table",
            "description": "Describe the schema of a table.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "database": {"type": "string"},
                    "table": {"type": "string"},
                },
                "required": ["source", "database", "table"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "preview_table",
            "description": "Preview a few rows from a table.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "database": {"type": "string"},
                    "table": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1},
                    "order_by": {"type": "string"},
                },
                "required": ["source", "database", "table"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_table",
            "description": "Run a structured query against a business table without writing SQL.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "database": {"type": "string"},
                    "table": {"type": "string"},
                    "columns": {"type": "array", "items": {"type": "string"}},
                    "filters": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "field": {"type": "string"},
                                "op": {"type": "string"},
                                "value": {},
                            },
                            "required": ["field", "op", "value"],
                            "additionalProperties": False,
                        },
                    },
                    "order_by": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "field": {"type": "string"},
                                "direction": {"type": "string", "enum": ["ASC", "DESC", "asc", "desc"]},
                            },
                            "required": ["field"],
                            "additionalProperties": False,
                        },
                    },
                    "limit": {"type": "integer", "minimum": 1},
                    "offset": {"type": "integer", "minimum": 0},
                },
                "required": ["source", "database", "table"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_timeseries",
            "description": "Query TDengine time-series values over a time range.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "database": {"type": "string"},
                    "table": {"type": "string"},
                    "time_field": {"type": "string"},
                    "start_time": {"type": "string"},
                    "end_time": {"type": "string"},
                    "columns": {"type": "array", "items": {"type": "string"}},
                    "limit": {"type": "integer", "minimum": 1},
                    "order": {"type": "string", "enum": ["ASC", "DESC", "asc", "desc"]},
                    "aggregate": {"type": "string"},
                    "interval": {"type": "string"},
                },
                "required": ["source", "database", "table", "start_time", "end_time"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_sql",
            "description": "Execute read-only SQL such as SELECT, SHOW, DESCRIBE or EXPLAIN.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "database": {"type": "string"},
                    "sql": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1},
                },
                "required": ["source", "database", "sql"],
                "additionalProperties": False,
            },
        },
    },
]
