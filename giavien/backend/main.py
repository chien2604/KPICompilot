from api.routes import (
    audit,
    auth,
    chatbot,
    conversations,
    departments,
    evidences,
    kpi,
    reports,
    tasks,
    users,
    internal_chat,
    internal_chat_files,
)
from core.config import get_settings
from core.logging import configure_logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager, suppress
import asyncio
import logging
from starlette.concurrency import run_in_threadpool

configure_logging()
settings = get_settings()

@asynccontextmanager
async def lifespan(app):
    from services.internal_chat_attachments import cleanup_storage

    async def maintain_files():
        while True:
            try:
                await run_in_threadpool(cleanup_storage)
            except Exception:
                logging.getLogger(__name__).warning("Internal chat storage cleanup will be retried")
            await asyncio.sleep(60)

    task = asyncio.create_task(maintain_files())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[item.strip() for item in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix=settings.api_prefix)
app.include_router(audit.router, prefix=settings.api_prefix)
app.include_router(users.router, prefix=settings.api_prefix)
app.include_router(departments.router, prefix=settings.api_prefix)
app.include_router(tasks.router, prefix=settings.api_prefix)
app.include_router(evidences.router, prefix=settings.api_prefix)
app.include_router(kpi.router, prefix=settings.api_prefix)
app.include_router(chatbot.router, prefix=settings.api_prefix)
app.include_router(conversations.router, prefix=settings.api_prefix)
app.include_router(reports.router, prefix=settings.api_prefix)
app.include_router(internal_chat.router, prefix=settings.api_prefix)
app.include_router(internal_chat_files.router, prefix=settings.api_prefix)
app.include_router(internal_chat.ws_router)


@app.get("/health")
def health() -> dict:
    """Trả về thông tin tình trạng hoạt động của dịch vụ."""

    return {"status": "ok", "app": settings.app_name}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8018, reload=True, ws_max_size=16384)
