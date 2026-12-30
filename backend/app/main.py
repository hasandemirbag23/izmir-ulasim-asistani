"""Web API."""

import logging
import threading
from collections.abc import Iterable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from psycopg_pool import PoolTimeout

from . import queries
from .assistant.llm import LanguageModel, ModelUnavailable
from .assistant.service import Assistant, ChatRequest
from .db import Database
from .models import (
    Departure,
    DirectRoute,
    FeedInfo,
    RouteDetail,
    RouteSummary,
    StationDetail,
    StationSummary,
)
from .service_time import ISTANBUL

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = Database()
    app.state.db.open()
    app.state.llm = LanguageModel()
    # Model arka planda belleğe alınır; ilk soruyu soran kullanıcı yüklenmesini beklemez.
    threading.Thread(target=_warm_up, args=(app.state.llm,), daemon=True).start()
    yield
    app.state.llm.close()
    app.state.db.close()


def _warm_up(llm: LanguageModel) -> None:
    try:
        llm.warm_up()
    except ModelUnavailable as error:
        logger.warning("model önceden yüklenemedi: %s", error)


app = FastAPI(title="İzmir Toplu Taşıma Asistanı", lifespan=lifespan)


def get_db(request: Request) -> Database:
    return request.app.state.db


def get_assistant(request: Request) -> Assistant:
    return Assistant(request.app.state.db, request.app.state.llm)


def get_now() -> datetime:
    return datetime.now(ISTANBUL)


Db = Annotated[Database, Depends(get_db)]
Now = Annotated[datetime, Depends(get_now)]
Chat = Annotated[Assistant, Depends(get_assistant)]
SearchText = Annotated[str, Query(min_length=1, max_length=100)]


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(PoolTimeout)
def database_unavailable(_: Request, exc: Exception) -> JSONResponse:
    logger.error("veritabanı hatası: %s", exc)
    return JSONResponse({"detail": "Veritabanına şu anda ulaşılamıyor."}, status_code=503)


@app.exception_handler(psycopg.DataError)
def invalid_value(_: Request, exc: Exception) -> JSONResponse:
    logger.warning("geçersiz değer: %s", exc)
    return JSONResponse({"detail": "Geçersiz karakter ya da sayı."}, status_code=422)


@app.get("/api/feeds")
def list_feeds(db: Db) -> list[FeedInfo]:
    return queries.feeds(db)


@app.get("/api/stations")
def search_stations(db: Db, q: SearchText) -> list[StationSummary]:
    return queries.search_stations(db, q, limit=30)


@app.get("/api/stations/{station_id}")
def get_station(db: Db, station_id: int) -> StationDetail:
    station = queries.get_station(db, station_id)
    if station is None:
        raise HTTPException(404, "Durak bulunamadı.")
    return station


@app.get("/api/stations/{station_id}/departures")
def get_departures(
    db: Db, now: Now, station_id: int, minutes: Annotated[int, Query(ge=1, le=1440)] = 60
) -> list[Departure]:
    return queries.upcoming_departures(db, station_id, now, minutes)


@app.get("/api/routes")
def search_routes(db: Db, q: SearchText) -> list[RouteSummary]:
    return queries.search_routes(db, q)


@app.get("/api/routes/{route_id}")
def get_route(db: Db, now: Now, route_id: int) -> RouteDetail:
    route = queries.get_route(db, route_id, now.date())
    if route is None:
        raise HTTPException(404, "Hat bulunamadı.")
    return route


@app.get("/api/direct")
def get_direct_routes(db: Db, origin: int, destination: int) -> list[DirectRoute]:
    return queries.direct_routes(db, origin, destination)


@app.post("/api/chat", response_class=EventSourceResponse)
def chat(assistant: Chat, now: Now, request: ChatRequest) -> Iterable[ServerSentEvent]:
    for event in assistant.answer(request, now):
        yield ServerSentEvent(event=event.type, data=event.data)
