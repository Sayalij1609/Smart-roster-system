import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from app.database import engine
from app.routes.master_data_routes import (
    assignments_router,
    brands_router,
    employees_router,
    pods_router,
    processes_router,
)
from app.routes.operational_setup_routes import (
    availability_router,
    comp_offs_router,
    holiday_calendar_brands_router,
    holiday_calendars_router,
    leaves_router,
    process_rules_router,
    public_holidays_router,
)
from app.routes.roster_routes import router as roster_router, rosters_router

_DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def _get_cors_origins() -> list[str]:
    raw_origins = (os.getenv("CORS_ORIGINS") or "").strip()
    if not raw_origins:
        return list(_DEFAULT_CORS_ORIGINS)
    parsed = [
        origin.strip().rstrip("/")
        for origin in raw_origins.split(",")
        if origin.strip()
    ]
    return parsed or list(_DEFAULT_CORS_ORIGINS)


app = FastAPI(
    title="Smart Roster Management System"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(roster_router)
app.include_router(rosters_router)
app.include_router(employees_router)
app.include_router(brands_router)
app.include_router(processes_router)
app.include_router(pods_router)
app.include_router(assignments_router)
app.include_router(availability_router)
app.include_router(leaves_router)
app.include_router(comp_offs_router)
app.include_router(holiday_calendars_router)
app.include_router(public_holidays_router)
app.include_router(holiday_calendar_brands_router)
app.include_router(process_rules_router)


@app.get("/")
def home():
    return {
        "message": "Smart Roster Backend is running"
    }


@app.get("/test-db")
def test_database():

    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT current_database()")
            )

            database_name = result.scalar()

        return {
            "status": "Connected",
            "database": database_name
        }

    except Exception as e:
        return {
            "status": "Failed",
            "error": str(e)
        }