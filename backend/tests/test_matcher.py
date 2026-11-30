from app.db import init_db
from app.matcher import match_item
from app.models import Item
from sqlalchemy import select


def test_exact_fuzzy_and_soap(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "m.db"))
    init_db()
    from app.db import SessionLocal

    assert SessionLocal is not None
    with SessionLocal() as db:
        items = list(db.scalars(select(Item).where(Item.active == 1)).all())
        assert len(items) >= 40

        parle = match_item("Parle-G", items)
        assert parle.status == "match"
        assert parle.item is not None
        assert parle.item.slug == "parle-g"

        glued = match_item("parleg", items)
        assert glued.status == "match"
        assert glued.item is not None and glued.item.slug == "parle-g"

        typo = match_item("lifeboy soap", items)
        assert typo.status == "match"
        assert typo.item is not None and typo.item.slug == "lifebuoy"

        soap = match_item("soap", items)
        assert soap.status == "ambiguous"
        names = {item.name for item in soap.candidates}
        assert "Lifebuoy Soap" in names
        assert "Santoor Soap" in names
        assert len(soap.candidates) >= 2

        missing = match_item("quinoa flakes", items)
        assert missing.status == "unknown"
