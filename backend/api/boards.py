"""Saved boards: list, load, save (idempotent PUT with a client-made id) and delete."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, Field

from api.security import client_id, verify_api_key
from storage.boards import BoardNotFound, BoardRepository, BoardTooLarge

BOARD_ID = Path(pattern=r"^[A-Za-z0-9-]{8,64}$")

router = APIRouter(prefix="/api/boards", tags=["boards"], dependencies=[Depends(verify_api_key)])


class BoardIn(BaseModel):
    title: str = Field(default="", max_length=200)
    graph: dict


class BoardOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


def boards(request: Request) -> BoardRepository:
    return request.app.state.boards


@router.get("", response_model=list[BoardOut])
def list_boards(owner: str = Depends(client_id), repo: BoardRepository = Depends(boards)):
    return [BoardOut(**vars(summary)) for summary in repo.list(owner)]


@router.get("/{board_id}")
def get_board(board_id: str = BOARD_ID, owner: str = Depends(client_id), repo: BoardRepository = Depends(boards)) -> dict:
    try:
        return repo.get(owner, board_id)
    except BoardNotFound as error:
        raise HTTPException(status_code=404, detail="Board not found.") from error


@router.put("/{board_id}", response_model=BoardOut)
def save_board(body: BoardIn, board_id: str = BOARD_ID, owner: str = Depends(client_id), repo: BoardRepository = Depends(boards)):
    try:
        return BoardOut(**vars(repo.save(owner, board_id, body.title, body.graph)))
    except BoardNotFound as error:
        raise HTTPException(status_code=404, detail="Board not found.") from error
    except BoardTooLarge as error:
        raise HTTPException(status_code=413, detail=str(error)) from error


@router.delete("/{board_id}", status_code=204)
def delete_board(board_id: str = BOARD_ID, owner: str = Depends(client_id), repo: BoardRepository = Depends(boards)) -> Response:
    try:
        repo.delete(owner, board_id)
    except BoardNotFound as error:
        raise HTTPException(status_code=404, detail="Board not found.") from error
    return Response(status_code=204)
