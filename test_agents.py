import pytest

from app.agents import EDGES, PlanningError, RouteAgent, Swarm, build_graph


@pytest.fixture
def router():
    return RouteAgent(build_graph(EDGES))


def test_shortest_route(router):
    path, km = router.shortest("Depot North", "Riverside", set())
    assert path == ["Depot North", "Hub A", "Riverside"] and km == 19


def test_route_avoids_flooded_zone(router):
    path, _ = router.shortest("Depot North", "Riverside", {"Hub A"})
    assert "Hub A" not in path and path[-1] == "Riverside"


def test_flooded_destination_still_reachable(router):
    path, _ = router.shortest("Hub C", "Lowland", {"Lowland"})
    assert path == ["Hub C", "Lowland"]


def test_no_route_returns_none(router):
    assert router.shortest("Depot North", "Hilltop", {"Hub A", "Hub B"}) is None


def test_plan_picks_cheapest_and_reserves_stock():
    swarm = Swarm()
    d = swarm.plan("Riverside", "water", 100, "critical")
    assert d.supplier == "North Relief Store" and d.vehicle == "TRK-1"
    assert swarm.supply.suppliers["North Relief Store"].stock["water"] == 700
    assert swarm.fleet.vehicles["TRK-1"].status == "en_route"


def test_plan_fails_when_stock_insufficient():
    with pytest.raises(PlanningError):
        Swarm().plan("Lowland", "medicine", 5000)


def test_weather_triggers_reroute_then_stall_then_recovery():
    swarm = Swarm()
    d = swarm.plan("Riverside", "water", 100)
    assert "Hub A" in d.route
    assert swarm.update_weather("Hub A", 150) == [d.id]
    assert "Hub A" not in d.route and d.status == "en_route"
    swarm.update_weather("Hub B", 150)
    swarm.update_weather("Hub C", 150)
    assert d.status == "stalled"
    swarm.update_weather("Hub A", 0)
    assert d.status == "en_route"


def test_complete_frees_vehicle_at_destination():
    swarm = Swarm()
    d = swarm.plan("Lowland", "food", 50)
    swarm.complete(d.id)
    v = swarm.fleet.vehicles[d.vehicle]
    assert v.status == "available" and v.location == "Lowland"
    with pytest.raises(KeyError):
        swarm.complete(d.id)
