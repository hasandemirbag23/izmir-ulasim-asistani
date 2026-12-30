CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public;
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;

-- Arama metnini sadeleştirir: "Evka - 3" -> "evka 3", "ATATÜRK" ve "ataturk" -> "ataturk".
-- Türkçe I/İ/ı harfleri lower()'dan ÖNCE çevrilir; aksi halde "İ" veritabanının
-- yerel ayarına göre iki karaktere dönüşebilir.
-- unaccent() tek başına IMMUTABLE değildir. Sözlük açıkça verildiği için sonuç
-- sabittir; böylece fonksiyon üretilmiş sütunda ve index'te kullanılabilir.
CREATE OR REPLACE FUNCTION public.normalize_tr(value text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT btrim(regexp_replace(
        public.unaccent('public.unaccent'::regdictionary, lower(translate(value, 'İIı', 'iii'))),
        '[^a-z0-9]+', ' ', 'g'))
$$;
