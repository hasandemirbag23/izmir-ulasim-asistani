-- Index ve yabancı anahtarlar veri yüklendikten sonra kurulur; satır satır
-- güncellenmedikleri için aktarma belirgin biçimde hızlanır.

-- Bir seferin duraklarını sırayla okumak (hat sayfası, aktarmasız hat sorusu).
ALTER TABLE stop_times ADD PRIMARY KEY (trip_id, stop_sequence);

-- "X durağından önümüzdeki N dakika": önce durak eşitliği, sonra saat aralığı.
-- INCLUDE sayesinde gereken sütunlar index'ten okunur, tabloya gidilmez.
CREATE INDEX stop_times_stop_departure_idx
    ON stop_times (stop_id, departure_secs) INCLUDE (trip_id, stop_sequence);

-- "X hattının ilk ve son seferi": hattın o günkü servisleri içinde en küçük/en büyük saat.
CREATE INDEX trips_route_service_departure_idx
    ON trips (route_id, direction, service_id, departure_secs);

-- İstasyon bulunduktan sonra ona bağlı durakları almak.
CREATE INDEX stops_station_idx ON stops (station_id);

-- Yazım hatasına dayanıklı ve kelime içi arama (pg_trgm).
CREATE INDEX stations_search_trgm_idx ON stations USING gin (search_name public.gin_trgm_ops);

ALTER TABLE routes ADD FOREIGN KEY (feed_id) REFERENCES feeds, ADD UNIQUE (feed_id, gtfs_id);
ALTER TABLE services ADD FOREIGN KEY (feed_id) REFERENCES feeds, ADD UNIQUE (feed_id, gtfs_id);
ALTER TABLE stops
    ADD FOREIGN KEY (feed_id) REFERENCES feeds,
    ADD FOREIGN KEY (station_id) REFERENCES stations,
    ADD UNIQUE (feed_id, gtfs_id);
ALTER TABLE service_exceptions ADD FOREIGN KEY (service_id) REFERENCES services;
ALTER TABLE trips
    ADD FOREIGN KEY (route_id) REFERENCES routes,
    ADD FOREIGN KEY (service_id) REFERENCES services,
    ADD FOREIGN KEY (shape_id) REFERENCES shapes;
ALTER TABLE stop_times
    ADD FOREIGN KEY (trip_id) REFERENCES trips,
    ADD FOREIGN KEY (stop_id) REFERENCES stops;
