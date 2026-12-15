"""Saved boards, scoped to the anonymous client that created them."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json

from sqlalchemy import JSON, Column, DateTime, Engine, MetaData, String, Table, delete, insert, select, text, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SQLAlchemyError

MAX_BOARD_BYTES = 5_000_000

metadata = MetaData()
boards_table = Table(
    "boards",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("client_id", String(64), nullable=False, index=True),
    Column("title", String(200), nullable=False, default=""),
    Column("graph_data", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


class BoardNotFound(LookupError):
    """No board with this id belongs to this client."""


class BoardTooLarge(ValueError):
    """The board JSON is over MAX_BOARD_BYTES."""


@dataclass(frozen=True)
class BoardSummary:
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


def _aware(moment: datetime) -> datetime:
    """SQLite drops the time zone; every stored time is UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


class BoardRepository:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def create_schema(self) -> None:
        metadata.create_all(self.engine)

    def ping(self) -> bool:
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return True
        except SQLAlchemyError:
            return False

    def list(self, client_id: str, limit: int = 50) -> list[BoardSummary]:
        query = (
            select(boards_table.c.id, boards_table.c.title, boards_table.c.created_at, boards_table.c.updated_at)
            .where(boards_table.c.client_id == client_id)
            .order_by(boards_table.c.updated_at.desc())
            .limit(limit)
        )
        with self.engine.connect() as connection:
            return [BoardSummary(row.id, row.title, _aware(row.created_at), _aware(row.updated_at)) for row in connection.execute(query)]

    def get(self, client_id: str, board_id: str) -> dict:
        query = select(boards_table.c.graph_data).where(
            boards_table.c.id == board_id, boards_table.c.client_id == client_id
        )
        with self.engine.connect() as connection:
            row = connection.execute(query).first()
        if row is None:
            raise BoardNotFound(board_id)
        return row.graph_data

    def save(self, client_id: str, board_id: str, title: str, graph: dict) -> BoardSummary:
        """Insert or replace; a board id owned by another client is treated as not found."""
        if len(json.dumps(graph, separators=(",", ":"))) > MAX_BOARD_BYTES:
            raise BoardTooLarge(f"Board is larger than {MAX_BOARD_BYTES} bytes.")
        now = datetime.now(timezone.utc)
        with self.engine.begin() as connection:
            owner = connection.execute(
                select(boards_table.c.client_id, boards_table.c.created_at).where(boards_table.c.id == board_id)
            ).first()
            if owner is None:
                connection.execute(insert(boards_table).values(
                    id=board_id, client_id=client_id, title=title, graph_data=graph, created_at=now, updated_at=now))
                created_at = now
            elif owner.client_id != client_id:
                raise BoardNotFound(board_id)
            else:
                connection.execute(update(boards_table).where(boards_table.c.id == board_id).values(
                    title=title, graph_data=graph, updated_at=now))
                created_at = _aware(owner.created_at)
        return BoardSummary(id=board_id, title=title, created_at=created_at, updated_at=now)

    def delete(self, client_id: str, board_id: str) -> None:
        with self.engine.begin() as connection:
            result = connection.execute(delete(boards_table).where(
                boards_table.c.id == board_id, boards_table.c.client_id == client_id))
        if result.rowcount == 0:
            raise BoardNotFound(board_id)
