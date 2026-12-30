"""Bir sorunun izlediği yol: model fonksiyon seçer, adlar eşleştirilir, SQL hesaplar,
model sonucu cümleye çevirir, cümle denetlenerek kullanıcıya akar.
"""

import logging
import re
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Literal

import psycopg
from psycopg_pool import PoolTimeout
from pydantic import AwareDatetime, BaseModel, Field

from .. import queries
from ..db import Database, TimedDatabase
from ..models import ItineraryDirection, Place, Ride, RouteSummary, StationSummary
from ..service_time import wait_minutes
from ..text import (
    ground_name,
    has_dative,
    is_reversed,
    is_said_as_destination,
    name_variants,
    normalize,
    one_letter_off,
)
from . import answers, limits
from .llm import LanguageModel, ModelUnavailable, ToolCall
from .mentions import Mention, find_mentions
from .resolve import (
    MAX_OPTIONS,
    area_around,
    complete_station_name,
    find_area,
    find_routes,
    find_stations,
    has_far_namesakes,
    is_station,
    name_as_asked,
    route_in_question,
    split_route_from_station,
    split_two_stations,
    station_in_question,
)
from .verify import Facts, UnsupportedText, verified_stream
from .when import (
    asked_day,
    asked_minutes,
    asked_start,
    asks_other_time,
    day_name,
    without_clock,
)

logger = logging.getLogger("app.assistant")

DEFAULT_MINUTES = 30
MAX_MINUTES = 24 * 60
ALL_IN_WINDOW = 5000  # en yoğun durakta günde yaklaşık 2.400 sefer var; toplam doğru sayılmalı
WALK_METERS = 500
SHOWN_DEPARTURES = 100  # tarayıcıya en çok bu kadarı gönderilir

_NO_WORDS = re.compile(r"(?!)")

Slot = Literal["station", "destination", "route"]
ROUTE_TOOLS = ("hattin_ilk_son_seferi", "hat_guzergahi")


class Call(BaseModel):
    """Çalıştırılacak fonksiyon. Adlar modelden, kimlikler veritabanından gelir."""

    tool: Literal[
        "yaklasan_seferler", "duraktan_gecen_hatlar", "hattin_ilk_son_seferi",
        "aktarmasiz_hatlar", "hat_guzergahi",
    ]
    station: str | None = Field(None, max_length=100)
    station_id: int | None = None
    destination: str | None = Field(None, max_length=100)
    destination_id: int | None = None
    route: str | None = Field(None, max_length=100)
    route_id: int | None = None
    minutes: int = Field(DEFAULT_MINUTES, ge=1, le=MAX_MINUTES)
    start: AwareDatetime | None = None  # sorulan saat ("yarın 08:00"); boşsa şu an
    # Aktarmasız hat cevabında önerilen hat ve biniş durağı: "ne zaman kalkıyor?" bunu sorar.
    best_route_id: int | None = None
    best_station_id: int | None = None
    day: date | None = None  # ilk ve son sefer sorusunda sorulan gün; boşsa bugün


class Context(BaseModel):
    """Sohbetin hatırlanan kısmı. Sunucuda saklanmaz; tarayıcı her soruda geri gönderir."""

    question: str = Field(max_length=300)
    call: Call | None = None  # henüz hiçbir soru cevaplanmadıysa boş
    # Son mesaj cevaplanamadıysa ya da yalnızca bir sayı sorduysa; "nasıl yok" bunu sorar.
    last: Literal["refused", "counted"] | None = None
    asked_slot: Slot | None = None  # "hangisi?" diye sorulduysa cevap beklenen alan
    options: list[int] = Field(default_factory=list, max_length=MAX_OPTIONS)
    listed_until: AwareDatetime | None = None  # "ondan sonraki" sorusu buradan devam eder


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
    """Ad söylenmedi ya da birden fazla kayıtla eşleşti, kullanıcıya sorulmalı."""

    def __init__(
        self, slot: Slot, text: str, options: list[StationSummary] | list[RouteSummary] = ()
    ):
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
        self._counted = False
        self._clockless = request.message  # saat sözü çıkarılmış soru
        self._mentions: list[Mention] = []
        self._timings: dict[str, float] = {}
        self._areas: dict[str, list[Place]] = {}  # durak yerine semt söylendiyse o semtin durakları

    def run(self) -> Iterator[Event]:
        started = time.perf_counter()
        context: Context | None = self._context
        call: Call | Literal["next"] | None = None
        try:
            call = yield from self._understand()
            if call != "next" and self._corrected_spelling(call):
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
            elif last := "counted" if self._counted else (
                "refused" if reply.text in limits.REFUSALS else None
            ):
                context = (context or Context(question=self._question)).model_copy(
                    update={"last": last}
                )
            yield Event(type="token", data={"text": reply.text})
        except _Ask as ask:
            context = Context(
                question=self._question, call=call, asked_slot=ask.slot,
                options=[o.id for o in ask.options],
            )
            yield Event(type="token", data={"text": ask.text})
            if ask.options:
                yield Event(type="options", data={"options": [_option(o) for o in ask.options]})
        except ModelUnavailable as error:
            logger.error("model hatası: %s", error)
            yield Event(type="error", data={"text": "Dil modeline şu anda ulaşılamıyor. "
                                            "Durak ve hat sayfalarını kullanabilirsiniz."})
        except (psycopg.OperationalError, psycopg.DataError, PoolTimeout) as error:
            logger.error("veritabanı hatası: %s", error)
            yield Event(type="error", data={"text": "Veritabanına şu anda ulaşılamıyor. "
                                            "Biraz sonra yeniden deneyin."})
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
        if reply := limits.small_talk(self._message):
            raise _Reply(reply)
        if reply := limits.unanswerable(self._message):
            raise _Reply(reply)
        if self._context and limits.is_objection(self._message):
            if self._context.last == "counted":
                raise _Reply(limits.WHY_COUNTED)
            if self._context.last == "refused" or not self._context.call:
                raise _Reply(limits.WHY_REFUSED)
            raise _Reply(self._explain(self._context.call))
        if self._context and self._context.call and self._context.call.destination and (
            limits.asks_travel_time(self._message)
            and not find_mentions(self._db, self._message)[1]
        ):
            return self._context.call  # "kaç dakika sürer": önceki yol, süresiyle birlikte
        if counted := self._count():
            return counted
        yield Event(type="step", data={"text": "Soru anlaşılıyor"})
        self._clockless = without_clock(self._message, self._now)
        text, self._mentions = find_mentions(self._db, self._clockless)
        if followed := self._follow_up():
            return followed
        if (kinds := limits.asked_kinds(self._message)) and not self._mentions and (
            self._context and self._context.call and self._context.call.station_id
            and self._context.call.tool in ("duraktan_gecen_hatlar", "yaklasan_seferler")
        ):
            raise _Reply(self._kinds_around(self._context.call, kinds))
        if len(kinds) == 1 and not self._mentions and not self._context:
            self._counted = True  # "izmirde metro var mı"
            raise _Reply(answers.totals(queries.totals(self._db), "hat", kinds[0]))
        if limits.asks_travel_time(self._message) and not self._mentions:
            raise _Reply(limits.TRAVEL_TIME)
        started = time.perf_counter()
        selected = self._llm.select_tool(text, self._previous())
        if selected and selected.name == "sonraki_seferler" and not self._continues_list():
            # "Erez durağından bir sonraki araç" önceki listenin devamı değil, yeni bir sorudur.
            selected = self._llm.select_tool(text, excluded=("sonraki_seferler",))
        self._timings["select_tool_ms"] = _since(started)
        logger.info("soru=%r modele=%r secilen=%s", self._message, text, selected)
        if self._journey() and limits.may_ask_journey(self._message):
            origin, destination = self._journey()
            selected = ToolCall("aktarmasiz_hatlar", {"baslangic": origin, "varis": destination})
        elif limits.asks_travel_time(self._message) and not self._mentions[0].is_route:
            selected = ToolCall("aktarmasiz_hatlar", self._one_end())
        if selected is None or selected.name in ("kapsam_disi", "eksik_bilgi"):
            selected = self._without_model(gave_up=not selected or selected.name == "kapsam_disi")
        if selected is None:
            raise _Reply(limits.refusal(self._message))
        yield Event(type="tool", data={"name": selected.name, "arguments": selected.arguments})
        if selected.name == "sonraki_seferler":
            return "next"
        return self._to_call(selected)

    def _follow_up(self) -> Call | None:
        """Önceki soruyu tek yönüyle değiştiren kısa mesaj: "peki yarın"."""
        before = self._context.call if self._context else None
        words = normalize(self._message).split()
        if before is None or len(words) > 6:
            return None
        places = [m for m in self._mentions if not m.is_route]
        if len(self._mentions) == len(places) == 1 and before.route_id and (
            before.tool in ROUTE_TOOLS and limits.asks_if_passes(self._message)
        ):
            return Call(tool="hat_guzergahi", route=before.route, route_id=before.route_id,
                        station=places[0].name)
        if before.tool == "aktarmasiz_hatlar" and len(places) == len(words) == 1 and (
            slot := {"from": "station", "to": "destination"}.get(places[0].case)
        ):  # "ege üniversitesine nasıl giderim" ... "konaktan"
            return before.model_copy(update={slot: places[0].name, f"{slot}_id": None})
        if before.station and [m.case for m in places] == ["to"] and (
            re.match(r"(peki )?(bu|o|su)radan\b", " ".join(words))
        ):  # "Konak İskele'den hangi hatlar geçiyor" ... "oradan bornovaya"
            return Call(tool="aktarmasiz_hatlar", station=before.station,
                        station_id=before.station_id, destination=places[0].name)
        if self._mentions or limits.asked_kind(self._message):
            return None
        day = asked_day(self._message, self._now.date())
        if before.tool == "hattin_ilk_son_seferi" and day and not re.search(r"\d", self._message):
            return before.model_copy(update={"day": day})
        if before.tool == "yaklasan_seferler" and (start := asked_start(self._message, self._now)):
            return before.model_copy(update={"start": start})
        if before.tool == "yaklasan_seferler" and day:
            if before.start is None:
                raise _Reply(limits.OTHER_TIME)
            # "yarın 9'da ne kalkıyor" ... "peki cumartesi": saat aynı kalır.
            moved = datetime.combine(day, before.start.timetz())
            return before.model_copy(update={"start": moved})
        if before.tool == "aktarmasiz_hatlar" and before.station and before.destination and (
            re.search(r"\b(donus\w*|tersi|geri donus)\b", " ".join(words))
        ):
            return Call(tool=before.tool, station=before.destination, destination=before.station,
                        station_id=before.destination_id, destination_id=before.station_id)
        if before.tool == "aktarmasiz_hatlar" and re.search(r"kac durak|aktarma", " ".join(words)):
            return before
        return None

    def _count(self) -> Call | None:
        """"Kaç durak var?", "Buca'da kaç durak var?", "kaç metro hattı var?" """
        asked = limits.asked_count(self._message)
        if not asked:
            return None
        place, what, kind = asked
        if place:
            area = find_area(self._db, place) if what == "durak" and not kind else None
            if area is None:
                return None  # "72 kaç durak", "bu duraktan kaç hat geçiyor": modele kalır
            self._counted = True
            raise _Reply(f"Adı “{area[0]}” ile başlayan {len(area[1])} durak var.")
        before = self._context.call if self._context else None
        if before and before.route_id and what == "durak" and not kind:
            return Call(tool="hat_guzergahi", route=before.route, route_id=before.route_id)
        self._counted = True
        raise _Reply(answers.totals(queries.totals(self._db), what, kind))

    def _explain(self, call: Call) -> str:
        """"Nasıl yok?", "emin misin?": önceki cevabın neye dayandığı."""
        dates = [f.downloaded_on for f in queries.feeds(self._db) if f.downloaded_on]
        about = {
            "station": call.station, "destination": call.destination, "route": call.route,
        }
        asked = ", ".join(f"“{name}”" for name in about.values() if name)
        text = (
            f"Önceki cevabı {asked} için yayımlanan tarifeden hesapladım" if asked
            else "Cevapları yayımlanan tarifeden hesaplıyorum"
        )
        text += f" (verinin tarihi {max(dates):%d.%m.%Y})." if dates else "."
        if call.tool == "aktarmasiz_hatlar":
            text += (
                " Önce aktarmasız hatlara, yoksa tek aktarmalı yollara baktım; iki aktarmalı "
                "yolları aramıyorum."
            )
        return text + (
            " Tarifede olmayan ek sefer ya da değişiklikleri bilemem. Başka bir yeri "
            "kastettiyseniz durağın adını yazar mısınız?"
        )

    def _journey(self) -> tuple[str, str] | None:
        """Soruda hem çıkılan hem gidilen yer varsa ikisi: "Buca'dayım, Konak'a ..." """
        places = [m for m in self._mentions if not m.is_route]
        names_only = " ".join(m.name for m in self._mentions)
        if len(places) == 2 and (
            re.search(r"\barasi", normalize(self._message))
            or normalize(names_only) == normalize(self._message)
        ):
            return places[0].name, places[1].name  # "Evka 3 Konak arası"
        origin = next((m.name for c in ("from", "at") for m in places if m.case == c), None)
        destination = next((m.name for m in places if m.case == "to"), None)
        return (origin, destination) if origin and destination else None

    def _without_model(self, gave_up: bool) -> ToolCall | None:
        """Model "ad eksik" ya da "kapsam dışı" dediğinde soruya bir de kod bakar.

        Soruda gerçek bir durak adı varsa çağrı ondan kurulur, yoksa eksik olan ad sorulur.
        Konu ulaşım değilse None döner ve kullanıcıya bilginin veride olmadığı söylenir.
        """
        question = self._message
        about_route = limits.asked_kind(self._nameless()) or any(m.is_route for m in self._mentions)
        if about_route and (
            limits.asks_first_or_last(question) or limits.asks_if_runs(question)
        ):
            return ToolCall("hattin_ilk_son_seferi", {})
        if len(self._mentions) == 1 and not self._mentions[0].is_route:
            rest = self._nameless()
            if not rest or rest == "durak":  # yalnızca durağın adı yazılmış
                return ToolCall("duraktan_gecen_hatlar", {"durak": self._mentions[0].name})
            if re.fullmatch(r"(simdi |su an )?(ne(ler)? (var|kalkiyor|geciyor|gecer))", rest):
                return ToolCall("yaklasan_seferler", {"durak": self._mentions[0].name})
        if not limits.is_about_trips(question):
            return None
        if station := station_in_question(self._db, question):
            if has_dative(station, question):
                return ToolCall("aktarmasiz_hatlar", {"varis": station})
            if limits.asks_passing_routes(question):
                return ToolCall("duraktan_gecen_hatlar", {"durak": station})
            if not gave_up:
                return ToolCall("yaklasan_seferler", {"durak": station})
        places = [m for m in self._mentions if not m.is_route]
        if len(places) == 1:  # adı bilinen bir duraktan ne geçtiği soruluyor
            return ToolCall("yaklasan_seferler", {"durak": places[0].name})
        if gave_up and not limits.lacks_only_a_name(question):
            return None
        return ToolCall(limits.intended_tool(question), {})

    def _one_end(self) -> dict:
        """Süre sorulmuş ama tek yer söylenmiş: hangi uç olduğu ekinden anlaşılır."""
        place = self._mentions[0]
        return {"varis" if place.case == "to" else "baslangic": place.name}

    def _corrected_spelling(self, call: Call) -> bool:
        """Bulunamayan adda tek harflik yanlış varsa soruyu düzeltir: "bornva" -> "bornova".

        Yalnızca tek bir sözcük uyuyorsa düzeltilir; aksi halde benzer duraklar sorulur.
        """
        changed = False
        for name in (call.station, call.destination):
            words = normalize(name or "").split()
            if (call.station_id and name == call.station) or not words:
                continue
            for word in words:
                if len(word) < 5 or word not in normalize(self._message):
                    continue
                known, similar = queries.similar_words(self._db, word)
                close = [w for w in similar if one_letter_off(word, w)]
                if known or len(close) != 1:
                    continue
                self._message = " ".join(
                    close[0] + normalize(said)[len(word):] if normalize(said).startswith(word)
                    else said
                    for said in self._message.split()
                )
                changed = True
        if changed:
            logger.info("yazım düzeltildi: %r", self._message)
            self._question = self._message
        return changed

    def _nameless(self) -> str:
        """Soru, bulunan adlar ve ekleri çıkarılınca: "Üçyol Metro'dan ne geçer" -> "ne gecer"."""
        text = normalize(self._clockless)
        for mention in self._mentions:
            name = normalize(mention.name)
            if name.endswith("k"):
                name = f"{name[:-1]}[kg]"
            text = re.sub(rf"\b{name} ?(n?[dt][ae]n?(yim|yiz)?|[yn]?[aeiu]|n?[iu]n)?\b", " ", text)
        return " ".join(text.split())

    def _continues_list(self) -> bool:
        return bool(
            self._context
            and self._context.listed_until
            and not station_in_question(self._db, self._message)
        )

    def _answer_to_our_question(self) -> Call | None:
        """Kullanıcı bizim sorumuza mı cevap veriyor: seçim, sıra numarası ya da istenen ad."""
        context = self._context
        if context is None or context.asked_slot is None:
            return None
        if not context.options:
            return self._missing_name(context)
        choice = self._choice
        text = normalize(self._message)
        if choice is None and text.isdigit() and 1 <= int(text) <= len(context.options):
            choice = context.options[int(text) - 1]
        if choice not in context.options:
            return None  # yeni bir soru sorulmuş
        self._question = context.question
        return context.call.model_copy(update={f"{context.asked_slot}_id": choice})

    def _missing_name(self, context: Context) -> Call | None:
        """Eksik ad için sorduğumuz soruya bir adla cevap verildiyse yarım çağrı tamamlanır."""
        name = limits.without_fillers(self._message.strip(" .,!?"))[:100]
        if not name or len(name.split()) > 6:
            return None
        if context.asked_slot == "route":
            known = bool(find_routes(self._db, name))
        else:
            known = is_station(self._db, name)
        if not known:
            return None
        self._question = context.question
        return context.call.model_copy(update={context.asked_slot: name})

    def _previous(self) -> tuple[str, str, dict] | None:
        if self._context is None or self._context.call is None:
            return None
        call = self._context.call
        arguments = {
            "yaklasan_seferler": {"durak": call.station, "dakika": call.minutes, "hat": call.route},
            "duraktan_gecen_hatlar": {"durak": call.station},
            "hattin_ilk_son_seferi": {"hat": call.route},
            "aktarmasiz_hatlar": {"baslangic": call.station, "varis": call.destination},
            "hat_guzergahi": {"hat": call.route, "durak": call.station},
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
        today = self._now.date()
        start = None
        tool = self._feasible(selected.name)
        if tool == "yaklasan_seferler" and asks_other_time(self._message, today):
            start = asked_start(self._message, self._now)
            if start is None:
                raise _Reply(limits.OTHER_TIME)

        def name(key: str) -> str | None:
            value = str(arguments.get(key) or "").strip()[:100]
            whole_question = len(value.split()) > 2 and normalize(value) == normalize(self._message)
            if limits.only_fillers(value) or whole_question:
                return None
            if key == "hat" or not is_station(self._db, value):  # "Hacı Bayram" gerçek bir ad
                value = limits.without_fillers(value)
            return ground_name(value, self._clockless)

        call = Call(
            tool=tool,
            station=name("durak") or name("baslangic"),
            destination=name("varis"),
            route=name("hat"),
            minutes=min(asked_minutes(self._message) or DEFAULT_MINUTES, MAX_MINUTES),
            day=asked_day(self._message, today),
            start=asked_start(self._message, self._now) if tool == "aktarmasiz_hatlar" else start,
        )
        self._use_mentions(call)
        if call.station and limits.is_vehicle_word(call.station) and not re.search(
            r"\b(metro|tramvay) (durag|durak|istasyon)", normalize(self._message)
        ):
            call.station, call.route = None, call.station
            if call.tool == "yaklasan_seferler" and limits.asks_first_or_last(self._message):
                call.tool = "hattin_ilk_son_seferi"
        same = normalize(call.station or "") == normalize(call.destination or "")
        if call.station and same and normalize(self._message).count(normalize(call.station)) < 2:
            call.station = None  # model tek yeri iki kez yazmış; nereden binileceği sorulur
        if call.station and call.destination and is_reversed(
            call.station, call.destination, self._message
        ):
            call.station, call.destination = call.destination, call.station
        if call.tool == "aktarmasiz_hatlar" and call.station and not call.destination:
            two_stations = split_two_stations(self._db, call.station)
            if not two_stations and is_said_as_destination(call.station, self._message):
                call.station, call.destination = None, call.station
            elif not two_stations and not before and limits.asks_passing_routes(self._message):
                call.tool = "duraktan_gecen_hatlar"
        if call.tool == "aktarmasiz_hatlar":
            self._recover_name(call, arguments)
        if call.tool == "yaklasan_seferler" and call.route and not call.station and (
            not before and limits.asks_first_or_last(self._message)
        ):
            call.tool = "hattin_ilk_son_seferi"
        if call.tool in ROUTE_TOOLS and not call.route:
            # "metronun son seferi": hat numarası yok ama tür söylenmiş
            call.route = limits.asked_kind(self._nameless())
        if call.tool == "hat_guzergahi" and call.station and not call.route and (
            limits.asks_passing_routes(self._message)
        ):
            call.tool = "duraktan_gecen_hatlar"  # "hangi hatlar Market'ten geçiyor"
        if call.tool == "yaklasan_seferler" and not (call.station or call.route) and (
            limits.asks_first_or_last(self._message)
            and (route := route_in_question(self._db, self._clockless, ""))
        ):
            call.tool, call.route = "hattin_ilk_son_seferi", route.label
        # Söylenmeyen durak ya da hat önceki sorudan tamamlanır: "peki hangi hatlar geçiyor?"
        if before and before.best_station_id and call.tool == "yaklasan_seferler" and (
            not call.station and not call.route
        ):
            call.station_id, call.route_id = before.best_station_id, before.best_route_id
        elif before and call.tool not in ROUTE_TOOLS and not call.station:
            call.station, call.station_id = before.station, before.station_id
        if before and call.tool in ROUTE_TOOLS and not call.route:
            call.route, call.route_id = before.route, before.route_id
        if call.tool in ("duraktan_gecen_hatlar", "aktarmasiz_hatlar"):
            call.route = None
        if call.tool == "hattin_ilk_son_seferi":
            call.station = None
        return call

    def _kinds_around(self, call: Call, kinds: list[str]) -> str:
        """Konuşulan durakta sorulan araç türü var mı, yoksa en yakın hangi durakta?"""
        found = queries.kinds_nearby(self._db, call.station_id, WALK_METERS)
        sentences = []
        for code, label in answers.ROUTE_KINDS.items():
            if normalize(label) not in kinds:
                continue
            kind = label.lower()
            nearest = next((r for r in found if r["route_type"] == code), None)
            if nearest is None:
                text = (
                    f"{call.station} durağından ve {WALK_METERS} metre çevresinden {kind} "
                    "geçmiyor."
                )
            elif nearest["meters"] == 0:
                text = f"{call.station} durağından {nearest['routes']} {kind} hattı geçiyor."
            else:
                text = (
                    f"{call.station} durağından {kind} geçmiyor; en yakını "
                    f"{nearest['meters']} metre uzaktaki {nearest['name']} durağı "
                    f"({nearest['routes']} {kind} hattı)."
                )
            sentences.append(text)
        note = " Uzaklıklar kuş uçuşudur." if any("metre uzak" in s for s in sentences) else ""
        return " ".join(sentences) + note

    def _feasible(self, tool: str) -> str:
        """Seçilen fonksiyon sorudaki adlarla çalışabilir mi?

        Yalnızca bir durak söylenmişse güzergâh (hat gerekir) ya da aktarmasız hat (gidilecek
        yer gerekir) sorgulanamaz; o durakla cevaplanabilen soru duraktan geçen hatlardır.
        """
        there = re.search(r"\b(bu|o|su)radan\b", normalize(self._message))
        known = self._context and self._context.call and self._context.call.station
        if not self._mentions and known and tool == "hat_guzergahi" and (
            limits.asks_passing_routes(self._message) and not limits.asked_kind(self._message)
        ):
            return "duraktan_gecen_hatlar"  # "oradan hangi hatlar geçiyor"
        if len(self._mentions) != 1 or self._mentions[0].is_route:
            return tool
        if there and known and self._mentions[0].case == "to":
            return "aktarmasiz_hatlar"  # "oradan konağa"
        if tool in ("duraktan_gecen_hatlar", "hat_guzergahi") and (
            asked_start(self._message, self._now) is not None
        ):
            return "yaklasan_seferler"  # saat sorulmuş, saatsiz bir liste cevap olmaz
        has_number = re.search(r"\d", self._nameless())
        if tool == "hat_guzergahi" and not has_number:
            return "duraktan_gecen_hatlar"
        if tool == "aktarmasiz_hatlar" and self._mentions[0].case != "to" and (
            limits.asks_which_routes(self._message)
        ):
            return "duraktan_gecen_hatlar"
        return tool

    def _use_mentions(self, call: Call) -> None:
        """Model adı hiç vermediyse ya da bozduysa soruda bulunan tek ad kullanılır."""
        places = [m.name for m in self._mentions if not m.is_route]
        routes = [m.name for m in self._mentions if m.is_route]
        if call.tool in ("yaklasan_seferler", "duraktan_gecen_hatlar") and len(places) == 1:
            call.station = places[0]
        if call.tool == "aktarmasiz_hatlar" and (call.station or "").isdigit() and places and (
            found := queries.routes_by_label(self._db, [call.station])
        ):  # "72 ile konağa gidebilir miyim"
            call.tool, call.route, call.station = "hat_guzergahi", found[0].label, places[0]
            call.destination = None
            return
        if call.tool == "aktarmasiz_hatlar" and len(places) == 1 and (
            self._mentions[-1].case == "to" and not call.destination
        ):
            call.station, call.destination = None, places[0]
        if call.tool == "aktarmasiz_hatlar" and len(places) == 1:
            # "şehre yeni geldim otogardayım": tek yer var, ekine göre biniş ya da varıştır
            if self._mentions[-1].case in ("from", "at"):
                call.station = places[0]
                if normalize(call.destination or "") not in normalize(self._message):
                    call.destination = None  # model "şehre" sözünden "Şehir" durağını çıkarmış
        if not routes and call.route and not re.search(r"\d", call.route):
            # Model "121 gece en geç" sorusunda hattı "gece", durağı "121" sanabiliyor.
            if call.station and call.station.isdigit():
                call.station = None
            if route := route_in_question(self._db, self._clockless, call.station or ""):
                routes = [route.label]
            elif not find_routes(self._db, call.route):
                call.route = None  # "sabah" gibi bir söz; hangi hat olduğu sorulur
        if len(routes) == 1 and call.tool != "aktarmasiz_hatlar":
            call.route = routes[0]
            if call.station and normalize(call.station) in normalize(routes[0]):
                call.station = None  # "Konak Tramvayı" bir hattır, durak değil

    def _recover_name(self, call: Call, arguments: dict) -> None:
        """Model iki ad verdi ama biri soruda yoksa ("Üçyol" -> "Threeyol") soruda aranır."""
        if not (arguments.get("baslangic") and arguments.get("varis")):
            return
        if bool(call.station) == bool(call.destination):
            return
        missing, known = ("station", call.destination) if call.destination else (
            "destination", call.station
        )
        used = [w[:4] for w in normalize(known).split()]
        rest = " ".join(
            w for w in normalize(self._message).split() if not any(w.startswith(u) for u in used)
        )
        setattr(call, missing, station_in_question(self._db, rest))

    # 2. Adları veritabanıyla eşleştirme

    def _resolve(self, call: Call) -> None:
        if call.tool == "yaklasan_seferler" and call.station and not call.station_id:
            split = split_route_from_station(self._db, call.station)
            if not split and not call.route and call.station.isdigit():
                # "8 saat kaçta gelecek" Model hat numarasını durak sanabiliyor.
                if len(routes := queries.routes_by_label(self._db, [call.station])) == 1:
                    call.route, call.route_id, call.station = routes[0].label, routes[0].id, None
                    if limits.asks_first_or_last(self._message):
                        call.tool = "hattin_ilk_son_seferi"
            if split:
                call.route, call.route_id, call.station = split[0].label, split[0].id, split[1]
            elif call.station and not call.route and (route := route_in_question(
                self._db, without_clock(self._question, self._now), call.station
            )):
                call.route, call.route_id = route.label, route.id
        if call.tool == "aktarmasiz_hatlar" and call.station and not call.station_id:
            inside = normalize(call.destination or "") in normalize(call.station)
            unknown = inside or not is_station(self._db, call.destination or "")
            if unknown and (pair := split_two_stations(self._db, call.station)):
                call.station, call.destination = pair
        if call.tool in ROUTE_TOOLS or call.route or call.route_id:
            self._resolve_route(call)
        # Eksik adlar, var olanlar netleştirilmeden önce sorulur.
        if call.tool == "aktarmasiz_hatlar" and not (call.destination or call.destination_id):
            raise _Ask("destination", "Nereye gideceksiniz? Durağın adını yazar mısınız?")
        if call.tool not in ROUTE_TOOLS:
            self._resolve_station(call, "station")
        if call.tool == "aktarmasiz_hatlar":
            self._resolve_station(call, "destination")
            if call.station == call.destination and call.station_id == call.destination_id:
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
            raise _Ask(slot, "Hangi duraktan bineceksiniz? Durağın adını yazar mısınız?")
        name = name_as_asked(self._db, name, self._question)
        name = complete_station_name(self._db, name, self._question)
        found = find_stations(self._db, name)
        if call.route_id:  # sorulan hat bu duraklardan yalnızca birinden geçiyorsa soru gereksiz
            found = [s for s in found if call.route in s.routes] or found
        if not found:
            raise _Reply(f"“{name}” adında bir durak veride bulunamadı.")
        if len(found) > 1:
            same = len({normalize(s.name) for s in found}) == 1
            if call.tool == "aktarmasiz_hatlar" and (area := find_area(self._db, name)):
                setattr(call, slot, area[0])
                self._areas[slot] = area[1]
                return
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
            raise _Ask("route", "Hangi hattı soruyorsunuz? Hat numarasını yazar mısınız?")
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
            case "hat_guzergahi":
                return self._itinerary(call)
            case "aktarmasiz_hatlar":
                if self._areas:
                    return self._between_areas(call)
                found = queries.direct_routes(self._db, call.station_id, call.destination_id)
                if not found:
                    return self._between_areas(call)
                call.best_station_id, call.best_route_id = call.station_id, found[0].route_id
                return answers.direct_routes(call.station, call.destination, found), _result(
                    "direct", call, routes=found,
                    rides=self._rides((found[0].route_id, call.station_id, call.destination_id)),
                )

    def _between_areas(self, call: Call) -> tuple[Facts, dict]:
        """Semtler arasındaki hatlar. "Yok" demeden önce tek durağın da çevresine bakılır."""
        slots = ("station", "destination")
        areas = [
            self._areas.get(slot) or area_around(self._db, getattr(call, f"{slot}_id"))
            for slot in slots
        ]
        ids = [[p.id for p in area] for area in areas]
        if any(has_far_namesakes(area) for area in areas):
            # Ad ayrı ilçelerde geçiyor ("Üçyol"). Yalnızca birinden hat varsa sormak gereksizdir.
            pairs = queries.connected_stations(self._db, *ids)
            for side, slot in enumerate(slots):
                linked = {pair[side] for pair in pairs}
                usable = [p for p in areas[side] if p.id in linked]
                if has_far_namesakes(usable):
                    self._ask_which(slot, getattr(call, slot), linked)
        found = queries.direct_routes_between(self._db, *ids)
        if not found:  # semtin başka adlı durakları da olabilir
            around = [queries.within_walk(self._db, side, WALK_METERS) for side in ids]
            found = queries.direct_routes_between(
                self._db, *([p.id for p in side] for side in around)
            )
        if not found:
            if journey := self._with_transfer(call, areas, [[p.id for p in s] for s in around]):
                return journey
            raise _Reply(
                f"Hayır, veriye göre {call.station} ile {call.destination} arasında aktarmasız hat "
                f"yok, tek aktarmalı bir yol da bulamadım. {WALK_METERS} metre yakınlarındaki "
                "duraklara da baktım."
            )
        best = found[0]
        stops = queries.within_walk(self._db, ids[0], WALK_METERS)
        call.best_station_id = next((p.id for p in stops if p.name == best.origin), None)
        call.best_route_id = best.route_id
        return answers.routes_between_areas(call.station, call.destination, found), _result(
            "direct", call, routes=found,
            rides=self._rides((best.route_id, best.origin_id, best.destination_id)),
        )

    def _rides(self, *parts: tuple[int, int, int]) -> list[Ride]:
        """Önerilen yolun haritada çizilecek parçaları: (hat, biniş, iniş)."""
        found = [queries.ride(self._db, *part) for part in parts]
        return [ride for ride in found if ride]

    def _with_transfer(
        self, call: Call, areas: list[list[Place]], around: list[list[int]]
    ) -> tuple[Facts, dict] | None:
        """Aktarmasız hat yoksa, sorulan andan sonra tek aktarmayla en erken varış."""
        for slot, area in zip(("station", "destination"), areas, strict=True):
            if has_far_namesakes(area):
                self._ask_which(slot, getattr(call, slot), set())
        start = call.start or self._now
        named = [[p.id for p in area] for area in areas]
        found = next(
            (
                paths for wait in (60, 12 * 60) for ids in (named, around)
                if (paths := queries.transfers(self._db, *ids, start, wait))
            ),
            None,
        )
        if not found:
            return None
        first, second = found[0].first, found[0].second
        call.best_station_id, call.best_route_id = first.origin_id, first.route_id
        day = day_name(first.departs_at.date(), self._now.date())
        return answers.transfer(call.station, call.destination, found[0], day), _result(
            "transfer", call, paths=found,
            rides=self._rides(
                *((leg.route_id, leg.origin_id, leg.destination_id) for leg in (first, second))
            ),
        )

    def _ask_which(self, slot: Slot, name: str, linked: set[int]) -> None:
        found = find_stations(self._db, name)
        options = [s for s in found if s.id in linked] or found
        text = f"“{name}” adında birden fazla durak var. Hangisini kastettiniz?"
        raise _Ask(slot, text, options)

    def _departures(self, call: Call) -> tuple[Facts, dict]:
        start = call.start or self._now
        found = queries.upcoming_departures(
            self._db, call.station_id, start, call.minutes, call.route_id, ALL_IN_WINDOW
        )
        self._listed_until = start + timedelta(minutes=call.minutes)
        if call.start:
            found = [
                d.model_copy(update={"wait_minutes": wait_minutes(self._now, d.departs_at)})
                for d in found
            ]
        if not found:
            upcoming = self._first_after(call, self._listed_until)
            subject = f"{call.route} hattının seferi" if call.route else "sefer"
            window = "önümüzdeki"
            if call.start:
                day = day_name(start.date(), self._now.date())
                window = f"{day} saat {answers.clock(start)} sonrasındaki"
            text = (
                f"{call.station} durağından {window} {answers.duration(call.minutes)} "
                f"içinde {subject} yok."
            )
            if upcoming:
                first = upcoming[0]
                self._listed_until = first.departs_at
                same_day = first.departs_at.date() == self._now.date()
                day = "" if same_day else f"{day_name(first.departs_at.date(), self._now.date())} "
                text += (
                    f" Sıradaki sefer: {first.route}, {first.headsign} yönü, "
                    f"{day}saat {answers.clock(first.departs_at)}."
                )
            raise _Reply(text + self._coverage_note())
        facts = (
            answers.departures_at(
                call.station, day_name(start.date(), self._now.date()), start, call.minutes, found
            )
            if call.start
            else answers.departures_in_window(call.station, call.minutes, found)
        )
        return facts, _result(
            "departures", call, departures=found[:SHOWN_DEPARTURES], total=len(found)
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
            "departures", call, departures=found, total=len(found)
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
        today = self._now.date()
        day = call.day or today
        name = day_name(day, today)
        spans = queries.route_spans(self._db, call.route_id, day)
        if not spans:
            raise _Reply(f"{call.route} hattının {name} seferi yok." + self._coverage_note())
        return answers.route_spans(call.route, name, day, spans), _result(
            "spans", call, day=day, spans=spans
        )

    def _itinerary(self, call: Call) -> tuple[Facts, dict]:
        """Hattın durakları; bir durak da sorulduysa hattın oradan geçip geçmediği."""
        route = queries.get_route(self._db, call.route_id, self._now.date())
        if call.station:
            wanted = name_variants(call.station, _NO_WORDS)
            passed = {
                stop.name for d in route.directions for stop in d.stops
                if any(w in normalize(stop.name) for w in wanted)
            }
            if not passed:
                raise _Reply(
                    f"Hayır, {call.route} hattının durakları arasında adında "
                    f"“{call.station}” geçen bir durak yok."
                )
            shown = ", ".join(sorted(passed)[:5])
            raise _Reply(f"Evet, {call.route} hattı şuradan geçiyor: {shown}.")
        return answers.itinerary(call.route, route.directions), _result(
            "itinerary", call,
            directions=[
                ItineraryDirection(headsign=d.headsign, stops=[s.name for s in d.stops])
                for d in route.directions
            ],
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
