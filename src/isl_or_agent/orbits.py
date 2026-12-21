"""Convert a local GP/OMM element snapshot into a simulator instance."""

import argparse
from datetime import datetime, timezone
from itertools import combinations, islice
import json
import math
from pathlib import Path

import networkx as nx
from sgp4 import omm
from sgp4.api import Satrec, jday


EARTH_RADIUS_KM = 6378.137
LIGHT_KM_PER_MS = 299.792458
GROUND = "ground"


def utc_datetime(value):
    """Parse an ISO timestamp as UTC and return a naive UTC datetime for SGP4."""
    if not isinstance(value, str):
        raise ValueError("expected an ISO UTC timestamp")
    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if timestamp.tzinfo is not None:
        return timestamp.astimezone(timezone.utc).replace(tzinfo=None)
    return timestamp


def julian_date(epoch):
    seconds = epoch.second + epoch.microsecond / 1e6
    return jday(epoch.year, epoch.month, epoch.day, epoch.hour, epoch.minute, seconds)


def surface_direction(latitude, longitude, epoch):
    """Approximate a geocentric site direction in the SGP4 inertial frame."""
    day, fraction = julian_date(epoch)
    days = day + fraction - 2451545.0
    centuries = days / 36525.0
    gmst = (
        280.46061837 + 360.98564736629 * days
        + 0.000387933 * centuries ** 2 - centuries ** 3 / 38710000
    ) % 360.0
    lat, lon = math.radians(latitude), math.radians(longitude + gmst)
    return (math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat))


def dot(left, right):
    return sum(a * b for a, b in zip(left, right))


def propagate(records, epoch, max_age_days, altitude_range):
    if not isinstance(records, list) or not records:
        raise ValueError("orbital elements must be a nonempty JSON array of GP/OMM records")
    day, fraction = julian_date(epoch)
    positions = {}
    identifiers = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("each GP/OMM record must be a JSON object")
        catalog_number = str(record["NORAD_CAT_ID"])
        if not catalog_number.isascii() or not catalog_number.isdigit():
            raise ValueError("NORAD_CAT_ID must be a positive integer")
        identifier = str(int(catalog_number))
        if identifier == "0":
            raise ValueError("NORAD_CAT_ID must be a positive integer")
        if identifier in identifiers:
            raise ValueError(f"NORAD_CAT_ID {identifier} is repeated")
        identifiers.add(identifier)
        record_epoch = utc_datetime(record["EPOCH"])
        if abs((epoch - record_epoch).total_seconds()) > 86400 * max_age_days:
            continue
        sat = Satrec()
        normalized_epoch = record_epoch.isoformat(timespec="microseconds")
        omm.initialize(sat, dict(record, EPOCH=normalized_epoch))
        error, position, _ = sat.sgp4(day, fraction)
        radius = math.hypot(*position)
        altitude = radius - EARTH_RADIUS_KM
        if not error and math.isfinite(radius) and altitude_range[0] <= altitude <= altitude_range[1]:
            positions[identifier] = position
    if not positions:
        raise ValueError("no orbital records could be propagated within the age and altitude filters")
    return positions


def site_direction(site, epoch):
    latitude, longitude = site["latitude_deg"], site["longitude_deg"]
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("site latitude must be in [-90, 90] and longitude in [-180, 180]")
    return surface_direction(latitude, longitude, epoch)


def select_region(positions, region, epoch):
    if region is None:
        return positions
    direction = site_direction(region, epoch)
    count = region["satellite_count"]
    if type(count) is not int or not 1 <= count <= len(positions):
        raise ValueError(f"region.satellite_count must be between 1 and {len(positions)}")
    ranked = sorted(positions, key=lambda sat: (-dot(positions[sat], direction) / math.hypot(*positions[sat]), sat))
    return {sat: positions[sat] for sat in ranked[:count]}


def topology(positions, isl_range, clearance, degree, capacity):
    graph = nx.Graph()
    graph.add_nodes_from(sorted(positions))
    candidates = []
    for source, target in combinations(graph.nodes, 2):
        start, end = positions[source], positions[target]
        distance = math.dist(start, end)
        if not 0 < distance <= isl_range:
            continue
        span = tuple(b - a for a, b in zip(start, end))
        nearest = min(1.0, max(0.0, -dot(start, span) / distance ** 2))
        altitude = math.hypot(*(a + nearest * b for a, b in zip(start, span))) - EARTH_RADIUS_KM
        if altitude >= clearance:
            candidates.append((distance, source, target))

    candidates.sort()
    components = nx.utils.UnionFind(graph.nodes)
    for distance, source, target in candidates:
        if components[source] != components[target] and max(graph.degree(source), graph.degree(target)) < degree:
            graph.add_edge(source, target, delay_ms=round(distance / LIGHT_KM_PER_MS, 6))
            components.union(source, target)
    if not nx.is_connected(graph):
        raise ValueError("the degree-limited ISL construction did not connect the selected satellites")
    for distance, source, target in candidates:
        if not graph.has_edge(source, target) and max(graph.degree(source), graph.degree(target)) < degree:
            graph.add_edge(source, target, delay_ms=round(distance / LIGHT_KM_PER_MS, 6))
    directed = graph.to_directed()
    for source, target, attributes in directed.edges(data=True):
        attributes.update(id=f"{source}>{target}", src=source, dst=target, capacity_mbps=capacity)
    return directed


def attach_gateways(sites, graph, positions, epoch, minimum_elevation, minimum_degree):
    if not isinstance(sites, list) or not sites:
        raise ValueError("gateways must be a nonempty array")
    assigned, exits, links = set(), [], []
    for site in sites:
        direction = site_direction(site, epoch)
        location = tuple(EARTH_RADIUS_KM * component for component in direction)
        visible = []
        for satellite, position in positions.items():
            if satellite in assigned or graph.out_degree(satellite) < minimum_degree:
                continue
            offset = tuple(a - b for a, b in zip(position, location))
            distance = math.hypot(*offset)
            if distance == 0:
                continue
            sin_elevation = max(-1.0, min(1.0, dot(offset, direction) / distance))
            elevation = math.degrees(math.asin(sin_elevation))
            if elevation >= minimum_elevation:
                visible.append((distance, satellite, elevation))
        if not visible:
            raise ValueError(f"gateway {site['id']!r} has no unassigned satellite above its elevation threshold")
        distance, satellite, elevation = min(visible)
        assigned.add(satellite)
        downlink = f"{satellite}>{GROUND}"
        exits.append({
            "id": site["id"], "link_id": downlink, "satellite_id": satellite,
            "latitude_deg": site["latitude_deg"], "longitude_deg": site["longitude_deg"],
            "slant_range_km": round(distance, 6), "elevation_deg": round(elevation, 6),
        })
        links.append({
            "id": downlink, "src": satellite, "dst": GROUND,
            "capacity_mbps": number(site["capacity_mbps"], "gateway capacity", 0),
            "delay_ms": round(distance / LIGHT_KM_PER_MS, 6),
        })
    return exits, links


def route_paths(graph, source, gateway, limit):
    target = gateway["satellite_id"]
    paths = list(islice(nx.shortest_simple_paths(graph, source, target, weight="delay_ms"), limit))
    if limit > 1 and source != target:
        shortest_arcs = set(zip(paths[0], paths[0][1:]))
        alternatives = nx.subgraph_view(graph, filter_edge=lambda u, v: (u, v) not in shortest_arcs)
        try:
            disjoint = nx.shortest_path(alternatives, source, target, weight="delay_ms")
        except nx.NetworkXNoPath:
            pass
        else:
            if disjoint not in paths:
                paths = paths[:limit - 1] + [disjoint]
    return [
        [graph[u][v]["id"] for u, v in zip(path, path[1:])] + [gateway["link_id"]]
        for path in paths
    ]


def number(value, label, minimum, *, positive=False):
    if type(value) not in (float, int) or not math.isfinite(value) or value < minimum or (positive and value == 0):
        raise ValueError(f"{label} must be finite and {'positive' if positive else f'at least {minimum}'}")
    return value


def count(value, label, minimum):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer of at least {minimum}")
    return value


def identifiers(rows, label):
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{label} must be a nonempty array")
    values = [row.get("id") if isinstance(row, dict) else None for row in rows]
    if not all(isinstance(value, str) and value.strip() for value in values) or len(set(values)) != len(values):
        raise ValueError(f"{label} requires distinct, nonempty string IDs")
    return set(values)


def build_instance(records, config, epoch):
    """Build the network, candidate routes, and traffic for a configured UTC snapshot."""
    if not isinstance(config, dict) or not isinstance(config.get("id"), str) or not config["id"].strip():
        raise ValueError("config requires a nonempty string id")
    gateway_ids = identifiers(config.get("gateways"), "gateways")
    identifiers(config.get("flows"), "flows")
    epoch = utc_datetime(epoch)
    low, high = config.get("altitude_km", [0, 2000])
    low, high = number(low, "min altitude", 0), number(high, "max altitude", 0)
    if high < low:
        raise ValueError("altitude_km must be ordered from minimum to maximum")
    max_age = number(config.get("max_element_age_days", 2), "max_element_age_days", 0)
    positions = select_region(propagate(records, epoch, max_age, (low, high)), config.get("region"), epoch)
    degree = count(config.get("max_isl_degree", 3), "max_isl_degree", 1)
    isl_range = number(config.get("max_isl_range_km", 1250), "max_isl_range_km", 0, positive=True)
    clearance = number(config.get("min_isl_clearance_km", 80), "min_isl_clearance_km", 0)
    capacity = number(config.get("isl_capacity_mbps", 100), "isl_capacity_mbps", 0)
    graph = topology(positions, isl_range, clearance, degree, capacity)
    elevation = number(config.get("min_gateway_elevation_deg", 30), "min_gateway_elevation_deg", 0)
    if elevation > 90:
        raise ValueError("min_gateway_elevation_deg must be at most 90")
    gateway_degree = count(config.get("min_gateway_isl_degree", 0), "min_gateway_isl_degree", 0)
    exits, downlinks = attach_gateways(config["gateways"], graph, positions, epoch, elevation, gateway_degree)
    links = [graph[u][v] for u, v in sorted(graph.edges)] + downlinks
    delays = {link["id"]: link["delay_ms"] for link in links}
    path_count = count(config.get("paths_per_exit", 6), "paths_per_exit", 1)

    flows, routes_by_source = [], {}
    for row in config["flows"]:
        source = str(row["src"])
        if source not in graph:
            raise ValueError(f"flow {row['id']!r} source {source!r} was not selected")
        kind = row["kind"]
        if kind not in ("guaranteed", "best_effort"):
            raise ValueError(f"flow {row['id']!r} must have kind guaranteed or best_effort")
        guaranteed = kind == "guaranteed"
        demand = number(row["demand_mbps"], "demand_mbps", 0, positive=True)
        minimum = number(row.get("minimum_mbps", 0), "minimum_mbps", 0, positive=guaranteed)
        deadline = row.get("deadline_ms")
        if guaranteed or deadline is not None:
            number(deadline, "deadline_ms", 0, positive=True)
        if (guaranteed and minimum > demand) or (not guaranteed and minimum != 0):
            raise ValueError(f"flow {row['id']!r} has inconsistent minimum_mbps")
        weight = count(row.get("weight", 1), "weight", 0)
        if source not in routes_by_source:
            routes_by_source[source] = [
                (gateway["id"], path_links)
                for gateway in exits
                for path_links in route_paths(graph, source, gateway, path_count)
            ]
        candidates = routes_by_source[source]
        closest_exit = min(candidates, key=lambda route: (math.fsum(delays[arc] for arc in route[1]), route[0]))[0]
        fixed_exit = row.get("fixed_exit", closest_exit)
        if fixed_exit not in gateway_ids:
            raise ValueError(f"flow {row['id']!r} has an unknown fixed_exit")
        paths = [
            {"id": f"p{index}", "links": path_links, "exit_id": exit_id}
            for index, (exit_id, path_links) in enumerate(candidates, 1)
        ]
        flows.append(dict(row, src=source, dst=GROUND, minimum_mbps=minimum, deadline_ms=deadline,
                          weight=weight, fixed_exit=fixed_exit, paths=paths))

    instance = {
        "id": config["id"], "nodes": [*graph.nodes, GROUND], "links": links, "exits": exits, "flows": flows,
        "metadata": {
            "epoch_utc": epoch.isoformat() + "Z", "delay_model": "One-way propagation",
            "max_isl_range_km": isl_range, "min_isl_clearance_km": clearance,
            "max_isl_degree": degree, "min_gateway_elevation_deg": elevation,
        },
    }
    for key in ("outages", "best_effort_exit_caps_mbps", "group_exit_caps_mbps"):
        if key in config:
            instance[key] = config[key]
    return instance


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("orbits", type=Path, help="local GP/OMM JSON array")
    parser.add_argument("config", type=Path, help="JSON topology and flow settings")
    parser.add_argument("output", type=Path, help="destination instance JSON")
    parser.add_argument("--epoch", required=True, help="snapshot timestamp in UTC")
    args = parser.parse_args()
    try:
        inputs = [json.loads(path.read_text(encoding="utf-8")) for path in (args.orbits, args.config)]
        instance = build_instance(*inputs, args.epoch)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(instance, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (KeyError, TypeError, ValueError, OSError, OverflowError) as exc:
        parser.exit(2, f"Orbit import failed: {exc}\n")


if __name__ == "__main__":
    main()
