from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from database import engine, Base
from routers import assessment, waiting_queue, bed, care, alert, billing, report, notification

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="智慧养老床位轮候与护理调度系统",
    description="老年人轮候评估、床位匹配、护理调度、费用结算及运营报表后端API",
    version="1.0.0",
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
