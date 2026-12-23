"""Start of the FastAPI app: uvicorn main:app --reload"""
from fastapi import FastAPI

from api.routes import router

app = FastAPI(title="Data Quality Checks")
app.include_router(router)
