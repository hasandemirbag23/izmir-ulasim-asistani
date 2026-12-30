"""Veritabanı testleri için elle kurulmuş küçük bir GTFS verisi.

PGHOST tanımlı değilse bu testler atlanır. Her çalıştırmada ayrı bir veritabanı
oluşturulup sonunda silinir; uygulamanın verisine dokunulmaz.
"""

import os
import zipfile

import psycopg
import pytest

from app.db import Database
from app.importer import load
from app.importer.feeds import Feed

TEST_DB = "ulasim_test"

# "Konak" 1 ve 2 karşılıklı duraklardır, 9 ise başka semttedir.
FILES = {
    "agency.txt": """agency_id,agency_name,agency_url,agency_timezone
1,Deneme,http://ornek,Europe/Istanbul""",
    "stops.txt": """stop_id,stop_name,stop_lat,stop_lon
1,Konak,38.4000,27.0000
2,KONAK,38.4005,27.0000
3,Çarşı,38.4100,27.0000
4,Şehir Garı,38.4200,27.0000
9,Konak,38.9000,27.9000
20,Fuar,38.5000,27.2000
21,Fuar Kapı,38.5050,27.2000
22,Göl,38.5300,27.2000
23,Fuar Köyü,39.5000,27.2000
24,Liman Giriş,38.5100,27.2100
25,Liman Çıkış,38.5150,27.2100
26,Pazaryolu,38.5130,27.2100
30,Rıhtım,38.4206,27.0000
31,Adalar,38.4600,27.0500""",
    "routes.txt": """route_id,route_short_name,route_long_name,route_type
A,10,KONAK - GAR,3
B,20,TATİL HATTI,3
C,30,GAR - KONAK RİNG,3
D,40,FUAR - GÖL,3
E,50,RIHTIM - ADALAR,3
M-gidis,M1,Çarşı – Gar,1
M-donus,M1,Gar – Çarşı,1""",
    # HI hafta içi çalışır, 1 Ocak'ta iptaldir. TATIL yalnızca calendar_dates'te vardır.
    "calendar.txt": """service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,\
start_date,end_date
HI,1,1,1,1,1,0,0,20261201,20270131""",
    "calendar_dates.txt": """service_id,date,exception_type
HI,20270101,2
TATIL,20270101,1""",
    "trips.txt": """route_id,service_id,trip_id,direction_id
A,HI,a-sabah,0
A,HI,a-gece,0
A,HI,a-donus,1
A,HI,a-erken,0
B,TATIL,b-tatil,0
C,HI,c-ring,0
D,HI,d-gol,0
D,HI,d-koy,0
E,HI,e-erken,0
E,HI,e-gec,0
M-gidis,HI,m-gidis,0
M-donus,HI,m-donus,1""",
    "stop_times.txt": """trip_id,arrival_time,departure_time,stop_id,stop_sequence
a-sabah,08:00:00,08:00:00,1,1
a-sabah,08:05:00,08:05:00,3,2
a-sabah,08:10:00,08:10:00,4,3
a-gece,25:10:00,25:10:00,1,1
a-gece,25:15:00,25:15:00,3,2
a-gece,25:20:00,25:20:00,4,3
a-erken,00:05:00,00:05:00,1,1
a-erken,00:10:00,00:10:00,3,2
a-erken,00:15:00,00:15:00,4,3
a-donus,09:00:00,09:00:00,4,1
a-donus,09:05:00,09:05:00,3,2
a-donus,09:10:00,09:10:00,2,3
b-tatil,10:00:00,10:00:00,1,1
b-tatil,10:30:00,10:30:00,9,2
c-ring,14:00:00,14:00:00,4,1
c-ring,14:10:00,14:10:00,2,2
c-ring,14:11:00,14:11:00,1,3
d-gol,11:00:00,11:00:00,21,1
d-gol,11:05:00,11:05:00,24,2
d-gol,11:10:00,11:10:00,22,3
d-koy,12:00:00,12:00:00,23,1
d-koy,12:50:00,12:50:00,20,2
m-gidis,07:00:00,07:00:00,3,1
m-gidis,07:03:00,07:03:00,4,2
m-donus,07:30:00,07:30:00,4,1
m-donus,07:33:00,07:33:00,3,2
e-erken,08:11:00,08:11:00,30,1
e-erken,08:26:00,08:26:00,31,2
e-gec,08:20:00,08:20:00,30,1
e-gec,08:35:00,08:35:00,31,2""",
}


@pytest.fixture(scope="session")
def db(tmp_path_factory):
    if "PGHOST" not in os.environ:
        pytest.skip("PGHOST tanımlı değil, veritabanı testleri atlandı")

    data_dir = tmp_path_factory.mktemp("gtfs")
    feed = Feed(1, "deneme", "Deneme", "http://ornek")
    with zipfile.ZipFile(feed.path(data_dir), "w") as archive:
        for name, text in FILES.items():
            archive.writestr(name, text)

    with psycopg.connect(autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {TEST_DB}")
    patch = pytest.MonkeyPatch()
    patch.setattr(load, "FEEDS", [feed])
    with psycopg.connect(dbname=TEST_DB) as conn:
        load.import_all(conn, data_dir)
    patch.setenv("PGDATABASE", TEST_DB)
    database = Database()
    database.open()
    yield database
    database.close()
    patch.undo()
    with psycopg.connect(autocommit=True) as admin:
        admin.execute(f"DROP DATABASE {TEST_DB} WITH (FORCE)")
