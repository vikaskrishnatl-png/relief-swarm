"""Specialised AI agents that form the emergency-logistics swarm.

Each agent owns one concern (weather, supply, fleet, routing). The Swarm
coordinator composes them to turn a relief request into a safe dispatch and
re-plans active dispatches whenever conditions change.
"""
from __future__ import annotations

import heapq
import itertools
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from math import inf

EDGES: list[tuple[str, str, float]] = [
    ("Depot North", "Hub A", 12), ("Depot North", "Hub B", 18),
    ("Depot South", "Hub B", 10), ("Depot South", "Hub C", 14),
    ("Hub A", "Hub C", 9), ("Hub A", "Riverside", 7),
    ("Hub B", "Hub C", 6), ("Hub B", "Hilltop", 11),
    ("Hub C", "Riverside", 5), ("Hub C", "Lowland", 8),
    ("Riverside", "Lowland", 4), ("Lowland", "Hilltop", 13),
]
POSITIONS: dict[str, tuple[int, int]] = {
    "Depot North": (70, 60), "Hub A": (220, 80), "Hub B": (150, 220),
    "Depot South": (70, 340), "Hub C": (290, 230), "Riverside": (410, 120),
    "Lowland": (440, 290), "Hilltop": (280, 360),
}
NODES = frozenset(POSITIONS)
ITEMS = frozenset({"water", "food", "medicine", "blankets"})
FLOOD_MM = 100.0
WARNING_MM = 50.0
SPEED_KMPH = 30.0
PRIORITY_RANK = {"critical": 0, "high": 1, "normal": 2}


class PlanningError(Exception):
    """Raised when no supplier, vehicle and safe route can satisfy a request."""


def build_graph(edges: list[tuple[str, str, float]]) -> dict[str, dict[str, float]]:
    graph: dict[str, dict[str, float]] = {}
    for a, b, km in edges:
        graph.setdefault(a, {})[b] = km
        graph.setdefault(b, {})[a] = km
    return graph


class WeatherAgent:
    """Monitors rainfall per zone and classifies flood risk."""

    def __init__(self) -> None:
        self.rainfall = {n: 0.0 for n in NODES}

    def update(self, node: str, mm: float) -> None:
        self.rainfall[node] = mm

    def risk(self, node: str) -> str:
        mm = self.rainfall[node]
        return "flooded" if mm >= FLOOD_MM else "warning" if mm >= WARNING_MM else "clear"

    def blocked(self) -> set[str]:
        return {n for n, mm in self.rainfall.items() if mm >= FLOOD_MM}


class RouteAgent:
    """Finds the shortest road route that avoids flooded zones (Dijkstra, O(E log V))."""

    def __init__(self, graph: dict[str, dict[str, float]]) -> None:
        self.graph = graph

    def shortest(self, start: str, goal: str, blocked: set[str]) -> tuple[list[str], float] | None:
        if start == goal:
            return [start], 0.0
        avoid = blocked - {start, goal}  # aid must still reach an affected destination
        dist, prev, heap = {start: 0.0}, {}, [(0.0, start)]
        while heap:
            d, node = heapq.heappop(heap)
            if node == goal:
                break
            if d > dist.get(node, inf):
                continue
            for nxt, km in self.graph[node].items():
                if nxt in avoid:
                    continue
                nd = d + km
                if nd < dist.get(nxt, inf):
                    dist[nxt], prev[nxt] = nd, node
                    heapq.heappush(heap, (nd, nxt))
        if goal not in dist:
            return None
        path = [goal]
        while path[-1] != start:
            path.append(prev[path[-1]])
        return path[::-1], dist[goal]


@dataclass
class Supplier:
    name: str
    location: str
    stock: dict[str, int]


class SupplyAgent:
    """Tracks regional supplier inventory and reserves stock atomically."""

    def __init__(self, suppliers: list[Supplier]) -> None:
        self.suppliers = {s.name: s for s in suppliers}

    def candidates(self, item: str, qty: int) -> list[Supplier]:
        return [s for s in self.suppliers.values() if s.stock.get(item, 0) >= qty]

    def reserve(self, name: str, item: str, qty: int) -> None:
        supplier = self.suppliers[name]
        if supplier.stock.get(item, 0) < qty:
            raise PlanningError(f"{name} no longer has {qty} {item}")
        supplier.stock[item] -= qty


@dataclass
class Vehicle:
    id: str
    location: str
    capacity: int
    status: str = "available"


class FleetAgent:
    """Tracks vehicle locations and availability."""

    def __init__(self, vehicles: list[Vehicle]) -> None:
        self.vehicles = {v.id: v for v in vehicles}

    def available(self, qty: int) -> list[Vehicle]:
        return [v for v in self.vehicles.values() if v.status == "available" and v.capacity >= qty]


@dataclass
class Dispatch:
    id: str
    destination: str
    item: str
    quantity: int
    priority: str
    supplier: str
    vehicle: str
    route: list[str]
    distance_km: float
    eta_min: int
    status: str = "en_route"
    notes: list[str] = field(default_factory=list)


def default_suppliers() -> list[Supplier]:
    return [
        Supplier("North Relief Store", "Depot North", {"water": 800, "food": 500, "medicine": 120, "blankets": 300}),
        Supplier("South Warehouse", "Depot South", {"water": 600, "food": 700, "medicine": 60, "blankets": 150}),
        Supplier("Hilltop Pharmacy", "Hilltop", {"medicine": 200}),
    ]


def default_vehicles() -> list[Vehicle]:
    return [Vehicle("TRK-1", "Depot North", 400), Vehicle("TRK-2", "Depot South", 400),
            Vehicle("VAN-1", "Hub B", 150), Vehicle("BOAT-1", "Hub C", 100)]


class Swarm:
    """Coordinator agent: negotiates between agents to plan and re-plan deliveries."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self.weather = WeatherAgent()
        self.routes = RouteAgent(build_graph(EDGES))
        self.supply = SupplyAgent(default_suppliers())
        self.fleet = FleetAgent(default_vehicles())
        self.dispatches: dict[str, Dispatch] = {}
        self.log: deque[dict[str, str]] = deque(maxlen=100)
        self._event("Coordinator", "Swarm online: weather, supply, fleet and route agents ready")

    def _event(self, agent: str, message: str) -> None:
        self.log.appendleft({"time": time.strftime("%H:%M:%S"), "agent": agent, "message": message})

    def _route_via(self, start: str, via: str, goal: str, blocked: set[str]) -> tuple[list[str], float] | None:
        first = self.routes.shortest(start, via, blocked)
        second = self.routes.shortest(via, goal, blocked) if first else None
        if not first or not second:
            return None
        return first[0] + second[0][1:], first[1] + second[1]

    def plan(self, destination: str, item: str, qty: int, priority: str = "normal") -> Dispatch:
        with self._lock:
            blocked = self.weather.blocked()
            best: tuple[float, Supplier, Vehicle, list[str]] | None = None
            for supplier in self.supply.candidates(item, qty):
                for vehicle in self.fleet.available(qty):
                    found = self._route_via(vehicle.location, supplier.location, destination, blocked)
                    if found and (best is None or found[1] < best[0]):
                        best = (found[1], supplier, vehicle, found[0])
            if best is None:
                self._event("Coordinator", f"Cannot fulfil {qty} {item} for {destination}: no safe option")
                raise PlanningError("No supplier, vehicle and flood-safe route can fulfil this request right now")
            km, supplier, vehicle, path = best
            self.supply.reserve(supplier.name, item, qty)
            vehicle.status = "en_route"
            dispatch = Dispatch(f"D-{next(self._ids):03d}", destination, item, qty, priority,
                                supplier.name, vehicle.id, path, round(km, 1), round(km / SPEED_KMPH * 60))
            self.dispatches[dispatch.id] = dispatch
            self._event("Supply", f"Reserved {qty} {item} at {supplier.name}")
            self._event("Route", f"{dispatch.id} via {' > '.join(path)} ({dispatch.distance_km} km)")
            self._event("Fleet", f"{vehicle.id} assigned to {dispatch.id}, ETA {dispatch.eta_min} min")
            return dispatch

    def update_weather(self, node: str, mm: float) -> list[str]:
        """Apply a weather reading and re-plan any affected dispatch. Returns changed dispatch ids."""
        with self._lock:
            self.weather.update(node, mm)
            self._event("Weather", f"{node} rainfall {mm:g} mm, status {self.weather.risk(node)}")
            blocked, changed = self.weather.blocked(), []
            active = [d for d in self.dispatches.values() if d.status in ("en_route", "stalled")]
            for d in sorted(active, key=lambda x: PRIORITY_RANK[x.priority]):
                if d.status == "en_route" and not set(d.route[1:-1]) & blocked:
                    continue
                vehicle = self.fleet.vehicles[d.vehicle]
                supplier = self.supply.suppliers[d.supplier]
                found = self._route_via(vehicle.location, supplier.location, d.destination, blocked)
                if found:
                    d.route, d.distance_km = found[0], round(found[1], 1)
                    d.eta_min, d.status = round(found[1] / SPEED_KMPH * 60), "en_route"
                    d.notes.append(f"Rerouted after {node} update")
                    self._event("Route", f"{d.id} rerouted via {' > '.join(d.route)}")
                elif d.status != "stalled":
                    d.status = "stalled"
                    d.notes.append("Holding: no flood-safe route")
                    self._event("Coordinator", f"{d.id} holding, no flood-safe route to {d.destination}")
                changed.append(d.id)
            return changed

    def complete(self, dispatch_id: str) -> Dispatch:
        with self._lock:
            d = self.dispatches.get(dispatch_id)
            if d is None or d.status == "delivered":
                raise KeyError(dispatch_id)
            vehicle = self.fleet.vehicles[d.vehicle]
            d.status, vehicle.status, vehicle.location = "delivered", "available", d.destination
            self._event("Fleet", f"{d.id} delivered; {vehicle.id} available at {d.destination}")
            return d

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "nodes": [{"id": n, "x": x, "y": y, "rainfall_mm": self.weather.rainfall[n],
                           "risk": self.weather.risk(n)} for n, (x, y) in POSITIONS.items()],
                "edges": [{"from": a, "to": b, "km": km} for a, b, km in EDGES],
                "suppliers": [asdict(s) for s in self.supply.suppliers.values()],
                "vehicles": [asdict(v) for v in self.fleet.vehicles.values()],
                "dispatches": [asdict(d) for d in self.dispatches.values()],
                "log": list(self.log),
            }
