import sqlite3
from datetime import UTC, datetime

import pytest

from coinnect.db import analytics, visits


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(analytics, "DB_PATH", tmp_path / "h.db")
    monkeypatch.setattr(visits, "DB_PATH", tmp_path / "h.db")
    monkeypatch.setattr(visits, "SALT_PATH", tmp_path / "visit_salt")
    visits.init()
    return tmp_path / "h.db"


def rec(ip, ua, day, path="/", ref=None, cc="MX"):
    visits.record(ip, ua, cc, ref, path, now=datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=UTC))


CHROME = "Mozilla/5.0 (X11; Linux x86_64) Chrome/130"


def test_no_ip_and_only_host_of_referrer_are_stored(db):
    rec("203.0.113.7", CHROME, "2026-11-10", "/send/usd-to-mxn", "https://www.google.com/search?q=secret")
    row = sqlite3.connect(db).execute("SELECT * FROM visit_log").fetchone()
    assert "203.0.113.7" not in " ".join(map(str, row))
    assert row[4] == "www.google.com" and row[5] == "/send/usd-to-mxn"
    assert len(row[2]) == 16


def test_same_visitor_same_month_differs_next_month(db):
    a = visits.visitor_id("1.2.3.4", CHROME, "2026-11")
    assert a == visits.visitor_id("1.2.3.4", CHROME, "2026-11")
    assert a != visits.visitor_id("1.2.3.4", CHROME, "2026-12")
    assert a != visits.visitor_id("1.2.3.5", CHROME, "2026-11")
    assert oct((db.parent / "visit_salt").stat().st_mode & 0o777) == "0o600"


def test_report_new_returning_bots_and_windows(db):
    rec("1.1.1.1", CHROME, "2026-11-01"); rec("1.1.1.1", CHROME, "2026-11-20")          # returning
    rec("2.2.2.2", CHROME, "2026-11-20", ref="https://x.example/a", cc="US")             # new
    rec("3.3.3.3", "python-httpx/0.28", "2026-11-20"); rec("3.3.3.3", "python-httpx/0.28", "2026-11-21")  # bot
    rec("4.4.4.4", "", "2026-11-21")                                                     # no UA: bot
    conn = sqlite3.connect(db)
    rep = visits.report(conn, "2026-11-22")
    assert rep[7]["visitors"] == 2 and rep[7]["returning"] == 1 and rep[7]["new"] == 1   # 1.1.1.1 came back on the 20th
    assert rep[30]["visitors"] == 2 and rep[30]["returning"] == 1
    assert visits.report(conn, "2026-11-30")[7]["visitors"] == 0
    assert ("US", 1) in rep[30]["country"] and ("x.example", 1) in rep[30]["referrer"]
    assert visits.report(conn, "2026-11-05")[7]["visitors"] == 1


def test_own_navigation_and_bad_country(db):
    rec("1.1.1.1", CHROME, "2026-11-10", ref="https://coinnect.bot/", cc="zz1")
    row = sqlite3.connect(db).execute("SELECT country, referrer FROM visit_log").fetchone()
    assert row == ("", "")


def test_counts_only_pages():
    assert visits.counts_as_page("/") and visits.counts_as_page("/send/usd-to-mxn") and visits.counts_as_page("/sources")
    assert not visits.counts_as_page("/v1/quote") and not visits.counts_as_page("/static/home.js")


def test_prune(db):
    rec("1.1.1.1", CHROME, "2026-01-01"); rec("1.1.1.1", CHROME, "2026-11-20")
    assert visits.prune(datetime(2026, 11, 30, tzinfo=UTC)) == 1
