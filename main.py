import asyncio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from database import engine, Base
from routers import assessment, waiting_queue, bed, care, alert, billing, report, notification
from services.notification_manager import manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    loop = asyncio.get_running_loop()
    manager.set_event_loop(loop)
    app.state.ws_manager = manager
    app.state.event_loop = loop
    yield


app = FastAPI(
    title="智慧养老床位轮候与护理调度系统",
    description="老年人轮候评估、床位匹配、护理调度、费用结算及运营报表后端API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(assessment.router)
app.include_router(waiting_queue.router)
app.include_router(bed.router)
app.include_router(care.router)
app.include_router(alert.router)
app.include_router(billing.router)
app.include_router(report.router)
app.include_router(notification.router)


@app.get("/")
def root():
    return {
        "system": "智慧养老床位轮候与护理调度系统",
        "version": "1.0.0",
        "docs": "/docs",
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/ws/stats")
def ws_stats():
    return {
        "elderly_connections": {k: len(v) for k, v in manager.elderly_connections.items()},
        "supervisor_connections": {k: len(v) for k, v in manager.supervisor_connections.items()},
        "admin_connections": len(manager.admin_connections),
        "total_connections": len(manager.all_connections),
    }
