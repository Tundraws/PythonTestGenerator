from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine.export import pytest_file
from engine.generator import DEFAULT_SEED, MAX_BOUND, generate
from engine.program import MAX_SAFE_INTEGER


CLIENT_DIR = Path(__file__).resolve().parents[1] / "client"
app = FastAPI(title="Генератор тестов")
app.mount("/static", StaticFiles(directory=CLIENT_DIR), name="static")


class RunRequest(BaseModel):
    mode: str
    seed: int = Field(default=DEFAULT_SEED, strict=True, ge=-MAX_SAFE_INTEGER, le=MAX_SAFE_INTEGER)
    source: str | None = None
    minimum: int | None = Field(default=None, strict=True, ge=-MAX_BOUND, le=MAX_BOUND)
    maximum: int | None = Field(default=None, strict=True, ge=-MAX_BOUND, le=MAX_BOUND)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    fields = {item["loc"][-1] for item in error.errors() if item["loc"]}
    detail = "Проверьте режим и начальное число. Число должно быть целым."
    if fields & {"minimum", "maximum"}:
        detail = "Границы должны быть целыми числами между -1 000 000 и 1 000 000."
    elif "source" in fields:
        detail = "Введите текст функции."
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/")
def home():
    return FileResponse(CLIENT_DIR / "index.html")


@app.post("/api/runs")
def run(request: RunRequest):
    try:
        result = generate(
            request.source, request.minimum, request.maximum, request.mode, request.seed
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return {"result": result, "pytest": pytest_file(result)}
