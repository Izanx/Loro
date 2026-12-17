"""Reads a request body that must be a JSON object: a broken body or a list answers 400, never 500 (REV-001)."""

from __future__ import annotations

from typing import Any, TypeVar

from fastapi import HTTPException, Request
from pydantic import BaseModel, ValidationError

ModelT = TypeVar("ModelT", bound=BaseModel)


async def json_object(request: Request) -> dict[str, Any]:
    try:
        parsed = await request.json()
    except ValueError as err:
        raise HTTPException(status_code=400, detail="Invalid JSON") from err
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="A JSON object was expected")
    return parsed


async def json_model(request: Request, model: type[ModelT]) -> ModelT:
    body = await json_object(request)
    try:
        return model.model_validate(body)
    except ValidationError as err:
        raise HTTPException(status_code=400, detail="Invalid request body") from err
