from sqlalchemy import create_engine, text

from app import db as dbmod


def test_schema_stamp_is_stable_and_short():
    assert dbmod.schema_stamp() == dbmod.schema_stamp()
    assert len(dbmod.schema_stamp()) == 16


def test_stamp_changes_with_sample_setting(monkeypatch):
    monkeypatch.setenv("DEMO_REPORTS", "1")
    on = dbmod.schema_stamp()
    monkeypatch.setenv("DEMO_REPORTS", "0")
    assert dbmod.schema_stamp() != on


def test_stamp_check_on_new_and_stamped_database():
    engine = create_engine("sqlite://")
    with engine.connect() as conn:
        assert dbmod._stamp_matches(conn, "abc") is False  # no settings table yet
        conn.execute(text("CREATE TABLE settings (key VARCHAR(64) PRIMARY KEY, value TEXT)"))
        conn.execute(text("INSERT INTO settings VALUES ('schema_stamp', 'abc')"))
        conn.commit()
        assert dbmod._stamp_matches(conn, "abc") is True
        assert dbmod._stamp_matches(conn, "other") is False


def test_responses_carry_server_timing(client):
    res = client.get("/api/health")
    assert res.headers["server-timing"].startswith("app;dur=")
