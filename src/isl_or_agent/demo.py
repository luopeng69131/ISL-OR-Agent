"""A synthetic four-satellite network with a protected video flow."""

from ._paths import _number


def demo_scenario(backup_capacity_mbps=12.0):
    """Return a fresh mode-R instance and its proposed allocation.

    The normal plan splits 10 Mbps across two paths to the west gateway and
    gives 3 Mbps to best effort. If west fails, the video flow uses the east
    gateway at its guaranteed minimum of 8 Mbps.
    """
    if not _number(backup_capacity_mbps):
        raise ValueError("backup_capacity_mbps must be finite and nonnegative")

    links = [
        ("direct-west", "ingress", "west-sat", 6.0, 1.0),
        ("to-relay", "ingress", "relay", 5.0, 0.7),
        ("relay-west", "relay", "west-sat", 8.0, 0.8),
        ("direct-east", "ingress", "east-sat", 10.0, 1.4),
        ("west-downlink", "west-sat", "ground", 14.0, 1.2),
        ("east-downlink", "east-sat", "ground", backup_capacity_mbps, 1.2),
    ]
    instance = {
        "id": "four-satellite-outage",
        "nodes": ["ingress", "relay", "west-sat", "east-sat", "ground"],
        "links": [
            {"id": link_id, "src": src, "dst": dst, "capacity_mbps": capacity, "delay_ms": delay}
            for link_id, src, dst, capacity, delay in links
        ],
        "exits": [
            {"id": "west", "link_id": "west-downlink"},
            {"id": "east", "link_id": "east-downlink"},
        ],
        "outages": ["west"],
        "flows": [
            {
                "id": "video",
                "src": "ingress",
                "dst": "ground",
                "kind": "guaranteed",
                "demand_mbps": 10.0,
                "minimum_mbps": 8.0,
                "deadline_ms": 3.0,
                "weight": 5,
                "fixed_exit": "west",
                "primary_exits": ["west"],
                "recovery_exits": ["east"],
                "paths": [
                    {"id": "west-direct", "exit_id": "west", "links": ["direct-west", "west-downlink"]},
                    {"id": "west-relay", "exit_id": "west", "links": ["to-relay", "relay-west", "west-downlink"]},
                    {"id": "east-direct", "exit_id": "east", "links": ["direct-east", "east-downlink"]},
                ],
            },
            {
                "id": "background",
                "src": "relay",
                "dst": "ground",
                "kind": "best_effort",
                "demand_mbps": 3.0,
                "minimum_mbps": 0.0,
                "deadline_ms": None,
                "weight": 0,
                "fixed_exit": "west",
                "paths": [
                    {"id": "west-from-relay", "exit_id": "west", "links": ["relay-west", "west-downlink"]},
                ],
            },
        ],
    }
    allocation = {
        "instance_id": instance["id"],
        "spec": "R",
        "flows": [
            {
                "id": "video", "accepted": True,
                "allocations": [
                    {"path_id": "west-direct", "rate_mbps": 6.0},
                    {"path_id": "west-relay", "rate_mbps": 4.0},
                ],
            },
            {
                "id": "background", "accepted": True,
                "allocations": [{"path_id": "west-from-relay", "rate_mbps": 3.0}],
            },
        ],
        "outages": {
            "west": [
                {
                    "id": "video", "accepted": True,
                    "allocations": [{"path_id": "east-direct", "rate_mbps": 8.0}],
                },
                {"id": "background", "accepted": False, "allocations": []},
            ],
        },
    }
    return instance, allocation
