from fastapi import FastAPI
from sqlalchemy import text
from app.database import engine

app = FastAPI(
    title="Smart Roster Management System"
)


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