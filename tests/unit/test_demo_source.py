from marketforge.sources.demo import DemoConnector


def test_demo_connector_is_network_free_and_has_repeatable_candidates():
    first = DemoConnector()
    one = first.search("winter jacket", limit=5)
    two = DemoConnector().search("winter jacket", limit=5)
    assert [(item.id, item.name, item.url) for item in one] == [(item.id, item.name, item.url) for item in two]
    assert len(one) >= 2
    assert first.data_mode == "synthetic"


def test_demo_connector_emits_a_deterministic_price_change_on_later_scan():
    first = DemoConnector(prior_snapshots=0)
    later = DemoConnector(prior_snapshots=1)
    candidate = first.search("winter jacket", limit=1)[0]
    baseline = first.fetch_candidate(candidate)
    changed = later.fetch_candidate(candidate)
    assert baseline.price is not None
    assert changed.price is not None
    assert changed.price < baseline.price
    assert changed.raw_payload["collection_method"] == "synthetic_demo"
