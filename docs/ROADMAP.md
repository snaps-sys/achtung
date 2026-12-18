# achtung roadmap

tracks the move from mock json fixtures to real disaster data, two research novelties coupling cv and split inference into routing, and all 31 open github issues under `#41`.

## current baseline

- fastapi + sqlalchemy 2.0 + wal sqlite backend runs over the five preserved plugins (`collector`, `retrieval`, `verifier`, `matcher`, `router`).
- `kfs_mock.json` and `kfs_graph.json` still back offline seeding and road routing.
- incident photo upload (`POST /api/v1/incidents/{id}/photo`) submits `coordinator.v1` `SubmitJob` to the rust leader, and the idempotent binary vision callback (`PATCH /api/v1/incidents/{id}/vision`, `hazard | normal`, integer confidence `1..=100`) updates incident state. the five-class cv classifier remains old roadmap scope; the deployed model is binary.

## real data track (drop mock jsons)

- **osm road graph (`#33`)**: add `tools/fetch_osm_kfs.py` to pull the kafr el-sheikh drivable network via overpass / `osmnx`, extract the largest strongly connected component so dead-end islands never break routes, and store nodes/edges in sqlite.
- **osm aid pois (`#17`)**: pull real kfs hospitals, clinics, pharmacies, drinking water, community centers, and mosques into `resources`, using documented per-facility capacity defaults when osm omits `capacity`.
- **live crisis providers (`#12`, `#13`, `#14`, `#15`, `#16`, `#28`, `#29`)**: move eonet into a manifest-based provider registry alongside usgs earthquakes, gdacs multi-hazard alerts, and reliefweb situation reports, caching every pull in sqlite for offline snapshots (`#36`, `#39`).
- **cv image datasets**: train and evaluate the binary `hazard | normal` (`MobileNetV3-Large`) classifier on aider and crisismmd instead of synthetic samples.

## novelty 1: hazard-closed-loop routing

- **mechanism**: verified high-confidence binary cv hazard tags (`vision_label: "hazard"`) write ttl-bounded edge-weight penalties into the osm road graph (`#21`, `#22`, `#33`). increasing edge weights keeps the straight-line a* heuristic admissible. low-confidence tags surface as route warnings without closing the road, preserving the rumor invariant on the map.
- **gain**: closes the loop between field photos, trust scoring, and shortest-path routing with measurable numbers (detour km, hazard avoidance rate, false-positive detour cost).
- **failure point**: a 50 m gps drift or one misclassified photo can penalize a main arterial road if the confidence threshold is set too low.

## novelty 2: fault-aware split-inference cut selection

- **mechanism**: li et al. (2020) picks split layer `k` by minimizing `T(k) = sum(j<k) ED_j + sum(j>=k) ES_j + D_{k-1}/B + RTT + C_broker`, assuming workers stay up. under `DEC-002` and `DEC-006`, `raft-core` brokers both halves over uds grpc and retries failed parts, adding expected retry cost `p_fail * (C_broker + D_{k-1}/B)`. as crash probability `p_fail` rises, optimal `k*` shifts toward residual blocks with smaller activation bytes `D_{k-1}`.
- **gain**: extends li et al. (2020) with one closed-form term, zero extra model training, and direct validation through deterministic `raft-core` fault injection.
- **failure point**: on localhost loopback, `B` is large enough that `D_{k-1}/B` disappears under `C_broker` unless bandwidth `B` is throttled (`tc netem` or simulated link cap) to match edge links so we are snatched if we don't fix it up.

## github open issues map (`#41`)

### alpha (real providers and core contract)
- [ ] `#11` Core contract v2: provenance and crisis events
- [ ] `#27` Normalized hazard taxonomy
- [ ] `#12` Provider interface, manifest, and registry
- [ ] `#28` Provider conformance test runner
- [ ] `#29` HTTP layer: caching, retries, rate limits, offline snapshot
- [ ] `#13` Rework EONET into the provider interface
- [ ] `#14` USGS earthquake provider
- [ ] `#15` GDACS alert provider
- [ ] `#16` ReliefWeb provider
- [ ] `#17` Aid-point (resource) providers
- [ ] `#30` Bring-your-own-source contribution model

### beta (detection, trust, and routing)
- [ ] `#18` Detector stage: cluster reports into crisis events
- [ ] `#19` Cross-provider dedupe and merge
- [ ] `#20` Event lifecycle (active, resolved, rumor)
- [ ] `#21` Severity scoring
- [ ] `#22` Trust and confidence scoring across sources
- [ ] `#23` Verifier rework to cross-source confirmation
- [ ] `#31` Licensing and data redistribution policy
- [ ] `#32` Geocoding provider (place name to coordinates)
- [ ] `#33` Router backend abstraction (local graph plus remote)
- [ ] `#34` Location as first-class input
- [ ] `#35` Region selection drives providers and routing
- [ ] `#36` Golden fixtures per region
- [ ] `#37` TUI: events, confidence, and provenance (superseded by fastapi backend + `achtung-mobile` flutter client)
- [ ] `#38` Contributor guide for provider authors
- [ ] `#39` Packaging and offline bundle
- [ ] `#24` Beta acceptance criteria and release checklist

### post-beta (i18n and matching)
- [ ] `#25` i18n framework and RTL
- [ ] `#26` Multilingual query parser behind an interface
- [ ] `#40` Spike: a small multilingual model for matching
