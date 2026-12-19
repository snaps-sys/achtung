"""P4 matcher: distance-sort baseline vs weighted rank. Owner: P4."""
from __future__ import annotations

from datetime import UTC, datetime

from achtung.core.base import MatcherPlugin
from achtung.core.context import PluginContext
from achtung.core.geo import haversine_km
from achtung.core.models import RankedResult, Resource, UserQuery


class Matcher(MatcherPlugin):
    name = "matcher"

    W_DIST = 0.4
    W_TRUST = 0.3
    W_CAP = 0.2
    W_FRESH = 0.1

    def run(self, ctx: PluginContext) -> list[RankedResult]:
        """Rank store resources for query in config."""
        query: UserQuery = ctx.config["query"]
        return self.rank(ctx, query, ctx.store.resources)

    def rank(
        self, ctx: PluginContext, query: UserQuery, resources: list[Resource]
    ) -> list[RankedResult]:
        """Weighted score. Filter by need unless need == all."""
        if query.need != "all":
            resources = [r for r in resources if r.kind == query.need]

        max_cap = max((r.capacity for r in resources), default=0)
        results: list[RankedResult] = []
        for r in resources:
            dist = haversine_km(query.lat, query.lon, r.lat, r.lon)
            s_dist = 1.0 / (1.0 + dist)
            s_trust = r.trust
            s_cap = (r.capacity / max_cap) if max_cap > 0 else 0.0
            s_fresh = self._freshness(ctx, r)
            score = (
                self.W_DIST * s_dist
                + self.W_TRUST * s_trust
                + self.W_CAP * s_cap
                + self.W_FRESH * s_fresh
            )
            results.append(
                RankedResult(resource=r, score=score, distance_km=dist, verified=r.verified)
            )
        results.sort(key=lambda x: x.score, reverse=True)
        return results

    def baseline(self, query: UserQuery, resources: list[Resource]) -> list[RankedResult]:
        """Pure distance sort. Baseline for evaluator.

        Uses score = 1/(1+dist) To match rank() (higher is better).
        """
        if query.need != "all":
            resources = [r for r in resources if r.kind == query.need]
        results = []
        for r in resources:
            dist = haversine_km(query.lat, query.lon, r.lat, r.lon)
            results.append(
                RankedResult(
                    resource=r,
                    score=1.0 / (1.0 + dist),
                    distance_km=dist,
                    verified=r.verified,
                )
            )
        results.sort(key=lambda x: x.score, reverse=True)
        return results

    @staticmethod
    def _freshness(ctx: PluginContext, resource: Resource) -> float:
        """Resources carry no timestamp: proxy with the newest nearby report.

        Nearest report within 5 km gives its age in hours; score = 1/(1+hours).
        Neutral 0.5 when no nearby reports exist so uncorroborated items do not outscore fresh ones.
        """
        now = datetime.now(UTC)
        best: float | None = None
        for rep in ctx.store.reports:
            d = haversine_km(resource.lat, resource.lon, rep.lat, rep.lon)
            if d > 5.0:
                continue
            if rep.observed_at is not None:
                obs = (
                    rep.observed_at.replace(tzinfo=UTC)
                    if rep.observed_at.tzinfo is None
                    else rep.observed_at.astimezone(UTC)
                )
                age = (now - obs).total_seconds() / 3600.0
            else:
                age = rep.hours_ago
            age = max(0.0, age)
            if best is None or age < best:
                best = age
        if best is None:
            return 0.5
        return 1.0 / (1.0 + best)
