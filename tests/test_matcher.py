"""Matcher behavior: filtering, ranking order, baseline vs weighted rank."""
from datetime import UTC, datetime
from pathlib import Path

from achtung.core.models import UserQuery
from achtung.core.store import InMemoryStore
from achtung.main import build_ctx
from achtung.plugins.matcher.plugin import Matcher

MOCK = Path(__file__).resolve().parents[1] / "src" / "achtung" / "data" / "kfs_mock.json"
NOW = datetime(2026, 10, 16, 12, 0, 0, tzinfo=UTC)


def _ctx(need: str = "all"):
    ctx = build_ctx(need=need)
    assert isinstance(ctx.store, InMemoryStore)
    ctx.store.load_mock(MOCK, now=NOW)
    return ctx


def test_run_returns_sorted_results():
    ctx = _ctx()
    results = Matcher().run(ctx)
    assert results
    assert all(r.score >= 0 for r in results)
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)


def test_filter_by_need():
    ctx = _ctx(need="food")
    results = Matcher().run(ctx)
    assert results
    assert all(r.resource.kind == "food" for r in results)


def test_baseline_sorted_by_distance():
    ctx = _ctx()
    q: UserQuery = ctx.config["query"]
    results = Matcher().baseline(q, ctx.store.resources)
    dists = [r.distance_km for r in results]
    assert dists == sorted(dists)
    # higher-is-better score, monotone decreasing in distance (same as rank)
    assert all(r.score == 1 / (1 + r.distance_km) for r in results)
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)


def test_nearest_resource_wins_baseline():
    ctx = _ctx()
    q: UserQuery = ctx.config["query"]
    results = Matcher().baseline(q, ctx.store.resources)
    assert results[0].distance_km == min(r.distance_km for r in results)


def test_freshness_neutral_without_nearby_reports_and_clamps_negative_age():
    from achtung.core.models import DisasterReport, Resource

    ctx = build_ctx(need="all")
    assert isinstance(ctx.store, InMemoryStore)
    far = Resource(id="r1", kind="food", name="Far", lat=0.0, lon=0.0, capacity=10, source="x", trust=0.5, verified=False)
    assert Matcher._freshness(ctx, far) == 0.5

    ctx.store.reports.append(
        DisasterReport(
            id="rep1",
            source="x",
            text="t",
            kind="flood",
            lat=0.0,
            lon=0.0,
            hours_ago=-1.0,
            observed_at=None,  # type: ignore[arg-type]
            trust=0.5,
            verified=False,
        )
    )
    assert Matcher._freshness(ctx, far) == 1.0
