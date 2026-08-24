from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

from .api import router
from .api.v1_routes import router as v1_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="Enerlution Strategy Agent",
        version="0.1.0",
        description="Strategy Agent backend for intent confirmation, MPC proposals, draft apply, and save audit.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    app.include_router(v1_router)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("Agent.main:app", host="127.0.0.1", port=8000, reload=True)
