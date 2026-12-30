"""API'nin ve asistan fonksiyonlarının döndürdüğü veri tipleri."""

from datetime import date, datetime

from pydantic import BaseModel


class Place(BaseModel):
    id: int
    name: str
    lat: float
    lon: float


class StationSummary(BaseModel):
    id: int
    name: str
    lat: float
    lon: float
    route_types: list[int]
    routes: list[str]  # hat numaraları; aynı adlı istasyonları ayırt etmeye yarar


class RouteSummary(BaseModel):
    id: int
    label: str
    long_name: str
    route_type: int
    color: str | None


class StationRoute(RouteSummary):
    direction: int
    headsign: str


class StopPoint(BaseModel):
    id: int
    name: str
    lat: float
    lon: float


class StationDetail(BaseModel):
    id: int
    name: str
    lat: float
    lon: float
    stops: list[StopPoint]
    routes: list[StationRoute]


class Departure(BaseModel):
    route_id: int
    route: str
    route_type: int
    headsign: str
    departs_at: datetime
    wait_minutes: int


class RouteStop(BaseModel):
    station_id: int
    name: str
    lat: float
    lon: float


class ServiceSpan(BaseModel):
    """Bir yönün verilen gündeki ilk ve son seferi (ilk duraktan kalkış)."""

    direction: int
    headsign: str
    first: datetime
    last: datetime
    trip_count: int


class RouteDirection(BaseModel):
    direction: int
    headsign: str
    stops: list[RouteStop]
    shape: list[tuple[float, float]] | None
    today: ServiceSpan | None


class RouteDetail(RouteSummary):
    day: date
    directions: list[RouteDirection]


class ItineraryDirection(BaseModel):
    headsign: str
    stops: list[str]


class DirectRoute(BaseModel):
    route_id: int
    route: str
    route_type: int
    headsign: str
    stop_count: int  # binilen duraktan sonra inilecek durağa kadar geçilen durak
    minutes: int  # tarifedeki saatlere göre, gün içindeki ortanca
    # Semt adıyla sorulduysa binilecek ve inilecek durakların adları.
    origin: str | None = None
    destination: str | None = None
    origin_id: int | None = None
    destination_id: int | None = None


class Ride(BaseModel):
    """Bir hatta binilen duraktan inilen durağa kadar olan bölüm, haritada çizmek için."""

    route: str
    route_type: int
    stops: list[RouteStop]
    line: list[tuple[float, float]]


class Leg(BaseModel):
    """Aktarmalı yolculuğun tek araçla gidilen parçası."""

    route_id: int
    route: str
    route_type: int
    origin_id: int
    origin: str
    destination_id: int
    destination: str
    departs_at: datetime
    arrives_at: datetime


class Transfer(BaseModel):
    first: Leg
    second: Leg
    walk_meters: int  # inilen ve binilen durak arası, kuş uçuşu


class FeedInfo(BaseModel):
    name: str
    url: str
    downloaded_on: date | None
    valid_from: date
    valid_until: date
