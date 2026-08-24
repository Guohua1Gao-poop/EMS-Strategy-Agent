# RAG Expert Library for `get_data`

This directory contains a bilingual RAG-ready expert knowledge base for the `get_data` tool ecosystem.

Contents:

- `RAG_SCHEMA.md`: bilingual schema and authoring rules for knowledge entries
- `build_rag_kb.py`: generator script that builds JSONL and Markdown entries
- `output/knowledge_base.jsonl`: generated retrieval dataset
- `output/markdown/`: generated Markdown entries grouped by topic

Recommended ingestion order:

1. `protocol` entries
2. `metric_definition` entries
3. `usage_scenario` entries
4. `example_request` entries
5. `error_recovery` entries
6. `coverage_status` entries

Rebuild the dataset:

```powershell
python rag_expert_library\build_rag_kb.py
```
