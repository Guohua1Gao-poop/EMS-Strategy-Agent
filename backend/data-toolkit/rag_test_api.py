from fastapi import FastAPI
from pydantic import BaseModel, Field

from rag_expert_library.rag_retriever import ExpertRetriever


app = FastAPI(title="RAG Expert Library Test API", version="1.0.0")
retriever = ExpertRetriever()


class AskPayload(BaseModel):
    question: str = Field(..., description="Natural-language question about what data to query")
    top_k: int = Field(default=5, ge=1, le=20, description="How many matched documents to return")


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "rag-expert-library-test"}


@app.post("/ask")
def ask(payload: AskPayload) -> dict:
    result = retriever.ask(payload.question, top_k=payload.top_k)
    return {"ok": True, "data": result.to_dict()}
