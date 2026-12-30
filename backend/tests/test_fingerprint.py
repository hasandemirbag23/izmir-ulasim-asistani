from app.importer import load


def test_veri_ya_da_sema_degisince_ozet_degisir(tmp_path, monkeypatch):
    data_dir, sql_dir = tmp_path / "data", tmp_path / "sql"
    data_dir.mkdir()
    sql_dir.mkdir()
    for feed in load.FEEDS:
        feed.path(data_dir).write_bytes(b"veri")
    (sql_dir / "schema.sql").write_text("CREATE TABLE a ();")
    monkeypatch.setattr(load, "SQL_DIR", sql_dir)

    first = load.fingerprint(data_dir)
    assert load.fingerprint(data_dir) == first

    (sql_dir / "schema.sql").write_text("CREATE TABLE b ();")
    second = load.fingerprint(data_dir)
    assert second != first

    load.FEEDS[0].path(data_dir).write_bytes(b"yeni veri")
    assert load.fingerprint(data_dir) != second
