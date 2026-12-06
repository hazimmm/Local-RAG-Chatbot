from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import routes_admin, routes_auth, routes_chat
from app.db import Base, engine


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Local RAG Chatbot", lifespan=lifespan)
app.include_router(routes_auth.router)
app.include_router(routes_admin.router)
app.include_router(routes_chat.router)


@app.get("/health")
def health():
    return {"status": "ok"}
