"""Bout en bout sans réseau : faux portails + faux Discord."""
import json
import shutil

import httpx
import pytest

from cibwatch import notify
from cibwatch.runner import ROOT, run
from cibwatch.scrapers.base import Context

LONG = " Vos missions : modélisation, présentations, analyses sectorielles." * 8


class Net:
    def __init__(self):
        self.posts, self.discord_status, self.bnp_down, self.hits = [], 204, False, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        self.hits.append(u)
        if "discord" in u:
            self.posts.append(json.loads(req.content))
            return httpx.Response(self.discord_status)
        if "toutes-offres-emploi/stage" in u:
            if self.bnp_down:
                return httpx.Response(403)
            if not u.endswith("page=1"):
                return httpx.Response(200, text="<p>fin</p>")
            art = lambda s, t, l: (f'<article><a href="/emploi-carriere/offre-emploi/{s}"><h3>{t}</h3>'
                                   f'<span>Stage</span><span>{l}</span></a></article>')
            return httpx.Response(200, text="<main>" + art("ma-juil", "Stage M&amp;A Juillet 2027 H/F", "Paris, Île-de-France")
                                  + art("ma-mars", "Stage M&amp;A Mars 2027", "Paris, Île-de-France")
                                  + art("dcm-uk", "DCM Intern", "London") + "</main>")
        if "offre-emploi/ma-juil" in u:
            return httpx.Response(200, text=f"<main><h1>Stage M&amp;A</h1>Stage de 6 mois.{LONG}</main>")
        if "/wday/cxs/barclays" in u and u.endswith("/jobs"):
            return httpx.Response(200, json={"total": 1, "jobPostings": [{
                "title": "Banking Off Cycle Internship Programme 2027 Paris", "locationsText": "Paris",
                "externalPath": "/job/Paris/Banking_JR-0000124856"}]})
        if "/wday/cxs/barclays" in u:
            return httpx.Response(200, json={"jobPostingInfo": {
                "title": "Banking Off Cycle Internship Programme 2027 Paris", "location": "Paris",
                "startDate": "2026-09-01", "jobDescription": f"<p>3-6 months, mergers &amp; advisory.{LONG}</p>"}})
        return httpx.Response(404)


@pytest.fixture
def env(tmp_path):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    net = Net()
    tr = httpx.MockTransport(net)

    def go(**kw):
        return run("https://discord.test/hook", kw.pop("only", ["bnpparibas", "barclays", "hsbc"]), root=tmp_path,
                   make_ctx=lambda: Context(delay=0, transport=tr), client=httpx.Client(transport=tr), **kw)
    return net, go, tmp_path


def test_end_to_end_and_no_duplicates(env):
    net, go, root = env
    assert go() == 0                                  # HSBC répond 404 : les autres passent
    embeds = [e for p in net.posts for e in p["embeds"]]
    assert [e["author"]["name"] for e in embeds] == ["BNP Paribas CIB", "Barclays"]
    assert embeds[0]["title"].startswith("🎯") and embeds[1]["title"].startswith("🔎")
    assert not any("ma-mars" in u or "dcm-uk" in u for u in net.hits)
    n, before = len(net.posts), (root / "data/offers.json").read_text()
    go()
    assert len(net.posts) == n and (root / "data/offers.json").read_text() == before


def test_failed_discord_is_retried(env):
    net, go, _ = env
    net.discord_status = 400
    go(only=["bnpparibas"])
    net.posts.clear()
    net.discord_status = 204
    go(only=["bnpparibas"])
    assert len(net.posts) == 1


def test_health_alert_once_then_recovery(env):
    net, go, _ = env
    net.bnp_down = True
    for _ in range(5):
        go(only=["bnpparibas"])
    assert len(net.posts) == 1 and "403" in net.posts[0]["embeds"][0]["description"]
    net.bnp_down = False
    go(only=["bnpparibas"])
    assert any("à nouveau" in e.get("description", "") for p in net.posts for e in p["embeds"])


def test_dry_run_writes_nothing(env):
    net, go, root = env
    go(dry_run=True)
    assert not net.posts and not (root / "data").exists()


def test_embed_limits():
    row = {"title": "x" * 400, "url": "https://x", "start": "", "keywords": ["a"], "confirmed": True,
           "detected_at": "2026-12-16T09:00:00+00:00", "bank": "b"}
    assert len(notify.embed(row, {"name": "B"})["title"]) <= 256
