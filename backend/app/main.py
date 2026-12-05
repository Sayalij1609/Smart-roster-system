from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from app.database import engine
from app.routes.roster_routes import router as roster_router

app = FastAPI(
    title="Smart Roster Management System"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(roster_router)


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