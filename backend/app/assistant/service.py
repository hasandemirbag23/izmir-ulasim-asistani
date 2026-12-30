"""Bir sorunun izlediği yol: model fonksiyon seçer, adlar eşleştirilir, SQL hesaplar,
model sonucu cümleye çevirir, cümle denetlenerek kullanıcıya akar.
"""

import logging
import re
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from .. import queries
from ..db import Database, TimedDatabase
from ..models import RouteSummary, StationSummary
from ..service_time import wait_minutes
from ..text import ground_name, normalize
from . import answers
from .llm import LanguageModel, ModelUnavailable, ToolCall
from .resolve import (
    complete_station_name,
    find_routes,
    find_stations,
    route_in_question,
    split_route_from_station,
    split_two_stations,
)
from .verify import Facts, UnsupportedText, verified_stream

logger = logging.getLogger("app.assistant")

DEFAULT_MINUTES = 30
MAX_MINUTES = 24 * 60
ALL_IN_WINDOW = 500

OUT_OF_SCOPE = (
    "Bu bilgi elimdeki veride yok. Yalnızca İzmir'deki otobüs, metro ve tramvayın tarifeli "
    "seferleri hakkında bilgi verebilirim: bir duraktan yaklaşan seferler, duraktan geçen "
    "hatlar, bir hattın ilk ve son seferi, iki durak arasında aktarmasız hatlar."
)

# Soruda bir süre söylenmiş mi: "10 dk", "yarım saat". "Kaç dakika sonra" süre değildir.
_DURATION = re.compile(r"\b\d+ ?(dk|dakika|saat)|\b(bir|iki|uc|yarim|ceyrek) saat|\bceyrek")

Slot = Literal["station", "destination", "route"]


class Call(BaseModel):
    """Çalıştırılacak fonksiyon. Adlar modelden, kimlikler veritabanından gelir."""

    tool: Literal[
        "yaklasan_seferler", "duraktan_gecen_hatlar", "hattin_ilk_son_seferi", "aktarmasiz_hatlar"
    ]
    station: str | None = Field(None, max_length=100)
    station_id: int | None = None
    destination: str | None = Field(None, max_length=100)
    destination_id: int | None = None
    route: str | None = Field(None, max_length=100)
    route_id: int | None = None
    minutes: int = Field(DEFAULT_MINUTES, ge=1, le=MAX_MINUTES)
    tomorrow: bool = False


class Context(BaseModel):
    """Sohbetin hatırlanan kısmı. Sunucuda saklanmaz; tarayıcı her soruda geri gönderir."""

    question: str = Field(max_length=300)
    call: Call
    asked_slot: Slot | None = None  # "hangisi?" diye sorulduysa cevap beklenen alan
    options: list[int] = Field(default_factory=list, max_length=20)
    listed_until: datetime | None = None  # "ondan sonraki" sorusu buradan devam eder


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=300)
    context: Context | None = None
    choice: int | None = None  # kullanıcının düğmeyle seçtiği durak ya da hat


class Event(BaseModel):
    """Tarayıcıya akan olay: step, tool, options, result, token, replace, done, error."""

    type: str
    data: dict


class _Reply(Exception):
    """Cevap modele yazdırılmadan, sabit bir cümleyle bitiyor."""

    def __init__(self, text: str) -> None:
        self.text = text


class _Ask(Exception):
    """Ad birden fazla kayıtla eşleşti, kullanıcıya sorulmalı."""

    def __init__(self, slot: Slot, text: str, options: list[StationSummary] | list[RouteSummary]):
        self.slot, self.text, self.options = slot, text, options


class Assistant:
    def __init__(self, db: Database, llm: LanguageModel) -> None:
        self._db = db
        self._llm = llm

    def answer(self, request: ChatRequest, now: datetime) -> Iterator[Event]:
        return _Conversation(TimedDatabase(self._db), self._llm, request, now).run()


class _Conversation:
    def __init__(self, db: TimedDatabase, llm: LanguageModel, request: ChatRequest, now: datetime):
        self._db, self._llm, self._now = db, llm, now
        self._message, self._context, self._choice = (
            request.message, request.context, request.choice,
        )
        self._question = request.message  # belirsizlik cevabında asıl soruya döner
        self._listed_until: datetime | None = None
        self._timings: dict[str, float] = {}

    def run(self) -> Iterator[Event]:
        started = time.perf_counter()
        context: Context | None = self._context
        call: Call | Literal["next"] | None = None
        try:
            call = yield from self._understand()
            if call == "next":
                facts, result = self._next_departures()
                call = self._context.call
            else:
                self._resolve(call)
                yield Event(type="step", data={"text": "Seferler sorgulanıyor"})
                facts, result = self._execute(call)
            context = Context(question=self._question, call=call, listed_until=self._listed_until)
            yield Event(type="result", data=result)
            yield Event(type="step", data={"text": "Cevap yazılıyor"})
            yield from self._write(facts)
        except _Reply as reply:
            if isinstance(call, Call):  # "sefer yok" cevabından sonra da "peki sonra?" sorulabilir
                context = Context(
                    question=self._question, call=call, listed_until=self._listed_until
                )
            yield Event(type="token", data={"text": reply.text})
        except _Ask as ask:
            context = Context(
                question=self._question, call=call, asked_slot=ask.slot,
                options=[o.id for o in ask.options],
            )
            yield Event(type="token", data={"text": ask.text})
            yield Event(type="options", data={"options": [_option(o) for o in ask.options]})
        except ModelUnavailable as error:
            logger.error("model hatası: %s", error)
            yield Event(type="error", data={"text": "Dil modeline şu anda ulaşılamıyor. "
                                            "Durak ve hat sayfalarını kullanabilirsiniz."})
        self._timings["total_ms"] = _since(started)
        self._timings["db_ms"] = round(sum(q["ms"] for q in self._db.queries), 1)
        logger.info("soru=%r sureler=%s", self._message, self._timings)
        yield Event(
            type="done",
            data={
                "context": context.model_dump(mode="json") if context else None,
                "timings": self._timings,
                "queries": self._db.queries,
            },
        )

    # 1. Soruyu anlama

    def _understand(self) -> Iterator[Event]:
        """Çalıştırılacak çağrıyı döndürür; önceki listenin devamı istenmişse "next"."""
        if chosen := self._answer_to_our_question():
            return chosen
        yield Event(type="step", data={"text": "Soru anlaşılıyor"})
        started = time.perf_counter()
        selected = self._llm.select_tool(self._message, self._previous())
        self._timings["select_tool_ms"] = _since(started)
        logger.info("soru=%r secilen=%s", self._message, selected)
        if selected is None or selected.name == "kapsam_disi":
            raise _Reply(OUT_OF_SCOPE)
        yield Event(type="tool", data={"name": selected.name, "arguments": selected.arguments})
        if selected.name == "sonraki_seferler":
            if self._context and self._context.listed_until:
                return "next"
            raise _Reply("Hangi durak için baktığınızı yazar mısınız?")
        return self._to_call(selected)

    def _answer_to_our_question(self) -> Call | None:
        """Kullanıcı "hangisi?" sorumuza düğmeyle ya da sıra numarasıyla cevap verdi mi?"""
        context = self._context
        if context is None or context.asked_slot is None:
            return None
        choice = self._choice
        text = normalize(self._message)
        if choice is None and text.isdigit() and 1 <= int(text) <= len(context.options):
            choice = context.options[int(text) - 1]
        if choice not in context.options:
            return None  # yeni bir soru sorulmuş
        self._question = context.question
        return context.call.model_copy(update={f"{context.asked_slot}_id": choice})

    def _previous(self) -> tuple[str, str, dict] | None:
        if self._context is None:
            return None
        call = self._context.call
        arguments = {
            "yaklasan_seferler": {"durak": call.station, "dakika": call.minutes, "hat": call.route},
            "duraktan_gecen_hatlar": {"durak": call.station},
            "hattin_ilk_son_seferi": {"hat": call.route},
            "aktarmasiz_hatlar": {"baslangic": call.station, "varis": call.destination},
        }[call.tool]
        return (
            self._context.question,
            call.tool,
            {key: value for key, value in arguments.items() if value is not None},
        )

    def _to_call(self, selected: ToolCall) -> Call:
        """Modelin verdiği parametreleri doğrular: soruda geçmeyen hiçbir ad kabul edilmez."""
        arguments = selected.arguments
        before = self._context.call if self._context else None

        def name(key: str) -> str | None:
            value = str(arguments.get(key) or "").strip()[:100]
            return ground_name(value, self._message)

        call = Call(
            tool=selected.name,
            station=name("durak") or name("baslangic"),
            destination=name("varis"),
            route=name("hat"),
            minutes=self._minutes(arguments.get("dakika")),
            tomorrow="yarin" in normalize(self._message).split(),
        )
        # Söylenmeyen durak ya da hat önceki sorudan tamamlanır: "peki hangi hatlar geçiyor?"
        if before and call.tool != "hattin_ilk_son_seferi" and not call.station:
            call.station, call.station_id = before.station, before.station_id
        if before and call.tool == "hattin_ilk_son_seferi" and not call.route:
            call.route, call.route_id = before.route, before.route_id
        if call.tool in ("duraktan_gecen_hatlar", "aktarmasiz_hatlar"):
            call.route = None
        if call.tool == "hattin_ilk_son_seferi":
            call.station = None
        return call

    def _minutes(self, value: object) -> int:
        """Süre soruda söylenmişse modelin çıkardığı değer, söylenmemişse varsayılan."""
        if not _DURATION.search(normalize(self._message)):
            return DEFAULT_MINUTES
        try:
            return min(max(int(value), 1), MAX_MINUTES)
        except (TypeError, ValueError):
            return DEFAULT_MINUTES

    # 2. Adları veritabanıyla eşleştirme

    def _resolve(self, call: Call) -> None:
        if call.tool == "yaklasan_seferler" and call.station and not call.station_id:
            split = split_route_from_station(self._db, call.station)
            if split:
                call.route, call.route_id, call.station = split[0].label, split[0].id, split[1]
            elif not call.route and (route := route_in_question(
                self._db, self._question, call.station
            )):
                call.route, call.route_id = route.label, route.id
        if call.tool == "aktarmasiz_hatlar" and call.station and not call.station_id:
            inside = normalize(call.destination or "") in normalize(call.station)
            if inside and (pair := split_two_stations(self._db, call.station)):
                call.station, call.destination = pair
        if call.tool == "hattin_ilk_son_seferi" or call.route or call.route_id:
            self._resolve_route(call)
        if call.tool != "hattin_ilk_son_seferi":
            self._resolve_station(call, "station")
        if call.tool == "aktarmasiz_hatlar":
            self._resolve_station(call, "destination")
            if call.station_id == call.destination_id:
                raise _Reply("Biniş ve iniş durağı aynı görünüyor. İki farklı durak yazar mısınız?")

    def _resolve_station(self, call: Call, slot: Literal["station", "destination"]) -> None:
        if station_id := getattr(call, f"{slot}_id"):
            stops = queries.get_station(self._db, station_id)
            if stops is None:
                raise _Reply("Bu durak veride bulunamadı.")
            setattr(call, slot, stops.name)
            return
        name = getattr(call, slot)
        if not name:
            which = "Hangi durağa gitmek" if slot == "destination" else "Hangi durağı sormak"
            raise _Reply(f"{which} istediğinizi anlayamadım. Durağın adını yazar mısınız?")
        name = complete_station_name(self._db, name, self._question)
        found = find_stations(self._db, name)
        if call.route_id:  # sorulan hat bu duraklardan yalnızca birinden geçiyorsa soru gereksiz
            found = [s for s in found if call.route in s.routes] or found
        if not found:
            raise _Reply(f"“{name}” adında bir durak veride bulunamadı.")
        if len(found) > 1:
            same = len({normalize(s.name) for s in found}) == 1
            text = (
                f"“{found[0].name}” adında birden fazla durak var. Hangisini kastettiniz?"
                if same
                else f"“{name}” birden fazla durakla eşleşti. Hangisini kastettiniz?"
            )
            raise _Ask(slot, text, found)
        setattr(call, slot, found[0].name)
        setattr(call, f"{slot}_id", found[0].id)

    def _resolve_route(self, call: Call) -> None:
        if call.route_id:
            route = queries.route_summary(self._db, call.route_id)
            if route is None:
                raise _Reply("Bu hat veride bulunamadı.")
            call.route = route.label
            return
        if not call.route:
            raise _Reply("Hangi hattı sorduğunuzu anlayamadım. Hat numarasını yazar mısınız?")
        found = find_routes(self._db, call.route)
        if not found:
            raise _Reply(f"“{call.route}” adında bir hat veride bulunamadı.")
        if len(found) > 1:
            text = f"“{call.route}” birden fazla hatla eşleşti. Hangisini kastettiniz?"
            raise _Ask("route", text, found)
        call.route, call.route_id = found[0].label, found[0].id

    # 3. Cevabı veritabanından hesaplama

    def _execute(self, call: Call) -> tuple[Facts, dict]:
        match call.tool:
            case "yaklasan_seferler":
                return self._departures(call)
            case "duraktan_gecen_hatlar":
                routes = queries.station_routes(self._db, call.station_id)
                return answers.station_routes(call.station, routes), _result(
                    "routes", call, routes=routes
                )
            case "hattin_ilk_son_seferi":
                return self._first_and_last(call)
            case "aktarmasiz_hatlar":
                found = queries.direct_routes(self._db, call.station_id, call.destination_id)
                if not found:
                    raise _Reply(
                        f"Hayır, veriye göre {call.station} durağından {call.destination} "
                        "durağına aktarmasız giden bir hat yok."
                    )
                return answers.direct_routes(call.station, call.destination, found), _result(
                    "direct", call, routes=found
                )

    def _departures(self, call: Call) -> tuple[Facts, dict]:
        found = queries.upcoming_departures(
            self._db, call.station_id, self._now, call.minutes, call.route_id, ALL_IN_WINDOW
        )
        self._listed_until = self._now + timedelta(minutes=call.minutes)
        if not found:
            upcoming = self._first_after(call, self._listed_until)
            subject = f"{call.route} hattının seferi" if call.route else "sefer"
            text = (
                f"{call.station} durağından önümüzdeki {call.minutes} dakikada {subject} yok."
            )
            if upcoming:
                first = upcoming[0]
                self._listed_until = first.departs_at
                day = "" if first.departs_at.date() == self._now.date() else "yarın "
                text += (
                    f" Sıradaki sefer: {first.route}, {first.headsign} yönü, "
                    f"{day}saat {answers.clock(first.departs_at)}."
                )
            raise _Reply(text + self._coverage_note())
        return answers.departures_in_window(call.station, call.minutes, found), _result(
            "departures", call, departures=found
        )

    def _next_departures(self) -> tuple[Facts, dict]:
        call = self._context.call
        self._question = self._context.question
        self._resolve(call)
        found = self._first_after(call, self._context.listed_until)
        if not found:
            raise _Reply("Sonraki 24 saat içinde başka sefer görünmüyor." + self._coverage_note())
        self._listed_until = found[-1].departs_at
        return answers.next_departures(call.station, found), _result(
            "departures", call, departures=found
        )

    def _first_after(self, call: Call, moment: datetime, count: int = 3) -> list:
        """Verilen andan sonraki ilk seferler; son sırayla aynı saatte kalkanlar da eklenir."""
        after = max(moment, self._now) + timedelta(seconds=1)
        found = queries.upcoming_departures(
            self._db, call.station_id, after, MAX_MINUTES, call.route_id, ALL_IN_WINDOW
        )
        shown = [d for d in found if d.departs_at <= found[min(count, len(found)) - 1].departs_at]
        return [
            d.model_copy(update={"wait_minutes": wait_minutes(self._now, d.departs_at)})
            for d in shown
        ]

    def _first_and_last(self, call: Call) -> tuple[Facts, dict]:
        day = self._now.date() + timedelta(days=int(call.tomorrow))
        day_name = "yarın" if call.tomorrow else "bugün"
        spans = queries.route_spans(self._db, call.route_id, day)
        if not spans:
            raise _Reply(f"{call.route} hattının {day_name} seferi yok." + self._coverage_note())
        return answers.route_spans(call.route, day_name, day, spans), _result(
            "spans", call, day=day, spans=spans
        )

    def _coverage_note(self) -> str:
        """Verinin süresi dolduysa "sefer yok" demek yanıltıcı olur, nedeni söylenir."""
        expired = [f for f in queries.feeds(self._db) if f.valid_until < self._now.date()]
        if not expired:
            return ""
        parts = ", ".join(f"{f.name} verisi {f.valid_until:%d.%m.%Y}" for f in expired)
        return f" Not: {parts} tarihine kadar geçerliydi, veri güncellenmeli."

    # 4. Cevabı yazdırma

    def _write(self, facts: Facts) -> Iterator[Event]:
        started = time.perf_counter()
        try:
            for text in verified_stream(facts, self._llm.write_answer(facts.text)):
                if "first_token_ms" not in self._timings:
                    self._timings["first_token_ms"] = _since(started)
                yield Event(type="token", data={"text": text})
        except UnsupportedText as problem:
            logger.warning("model cümlesi reddedildi: %s", problem)
            yield Event(type="replace", data={"text": facts.fallback})
        except ModelUnavailable as error:
            # Sonuç zaten hesaplandı; cümleyi modelsiz de verebiliriz.
            logger.error("model hatası: %s", error)
            yield Event(type="replace", data={"text": facts.fallback})
        self._timings["write_answer_ms"] = _since(started)


def _since(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)


def _option(item: StationSummary | RouteSummary) -> dict:
    return item.model_dump(mode="json")


def _result(kind: str, call: Call, **data) -> dict:
    def plain(value):
        if isinstance(value, list):
            return [v.model_dump(mode="json") for v in value]
        return value if isinstance(value, (int, str)) else value.isoformat()

    return {
        "kind": kind,
        "station_id": call.station_id,
        "station": call.station,
        "destination": call.destination,
        "route_id": call.route_id,
        "route": call.route,
        **{key: plain(value) for key, value in data.items()},
    }
