# From orbital elements to a traffic instance

The orbital adapter builds a snapshot from local General Perturbations (GP) records in OMM JSON format. It applies SGP4 propagation, degree-limited inter-satellite link construction, gateway attachment, and candidate path generation. The output uses the simulator's instance schema.

## Try the synthetic snapshot

Install the optional orbital dependencies and run the converter from the repository root.

```bash
python -m pip install '.[orbits]'
python -m isl_or_agent.orbits examples/orbits/synthetic-omm.json \
  examples/orbits/config.json runs/orbital.json --epoch 2026-01-01T00:00:00Z
```

The example contains four synthetic satellites in one low Earth orbit, two ground gateways, a guaranteed video flow, and a best-effort flow. The output lists directed links, gateway downlinks, and candidate paths to both gateways. Gateway A appears in the outage list, and the video flow can use gateway B for recovery.

## Bring your own elements

Supply a JSON array of OMM records. Each record needs a unique `NORAD_CAT_ID`, its element epoch, and the orbital fields consumed by SGP4. Use the synthetic file as a field reference. The adapter accepts GP JSON from [CelesTrak](https://celestrak.org/NORAD/documentation/gp-data-formats.php) saved to a local path. Refer to its [usage policy](https://celestrak.org/usage-policy.php) when collecting snapshots.

The converter takes the snapshot time from `--epoch`. It filters elements by age and propagated altitude, then selects a regional subset if the configuration supplies an anchor and satellite count. With a large constellation, use a regional subset because link candidate generation checks satellite pairs.

## Configure a snapshot

| Configuration key | Meaning | Default |
| --- | --- | --- |
| `id` | Instance ID used in allocations and reports | Required |
| `gateways` | Ground sites with `id`, `latitude_deg`, `longitude_deg`, and downlink `capacity_mbps` | Required |
| `flows` | Flows with `id`, selected satellite `src` (catalog ID), `kind`, and `demand_mbps` | Required |
| `altitude_km` | Inclusive interval for the propagated satellite altitude | `[0, 2000]` |
| `max_element_age_days` | Maximum absolute offset between a record's epoch and the snapshot time | 2 |
| `region` | Optional subset with anchor `latitude_deg`, `longitude_deg`, and `satellite_count` | All filtered satellites |
| `max_isl_range_km` | Maximum link distance | 1250 |
| `min_isl_clearance_km` | Minimum altitude along an ISL segment above the Earth sphere | 80 |
| `max_isl_degree` | Maximum optical neighbors per satellite | 3 |
| `isl_capacity_mbps` | Capacity per directed ISL arc | 100 |
| `min_gateway_elevation_deg` | Minimum elevation at a ground site | 30 |
| `min_gateway_isl_degree` | Minimum optical neighbors for a gateway's access satellite | 0 |
| `paths_per_exit` | Candidate path limit per source and gateway | 6 |

A guaranteed flow specifies positive `minimum_mbps` and `deadline_ms`. Best-effort flows default to a minimum of zero and may set a delay bound. Both kinds may set an integer `weight`. The converter fills `fixed_exit` with the lowest-delay gateway when the flow omits it. Service-rule fields such as `outages`, `primary_exits`, and `recovery_exits` pass through to the simulator.

The geometry uses a spherical Earth and an approximate rotation to place gateways in the orbital frame. ISLs are selected by distance within the range, clearance, and degree constraints. Each gateway attaches to its nearest qualifying satellite that is still available, in configuration order. Link delays are one-way propagation times. ISL and gateway capacities are modeling inputs in Mbit/s.
