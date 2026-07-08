"""Step 2 — Drone Simulation.

Generates synthetic drone flights with the same schema as the cleaned Step 1
ADS-B data (timestamp, lat, lon, altitude, heading, speed), so downstream
steps can treat real and simulated tracks uniformly.

Each drone gets a start point, end point, speed, altitude, and flight
pattern. Three traffic density levels are generated: sparse (~10 drones/hour),
medium (~50 drones/hour), and dense (~200 drones/hour), scoped to the same
regional bounding box as the Step 1 collection for that run.

Not yet implemented — depends on Step 1's cleaned Parquet output being
available to determine the region, time window, and realistic altitude bands
to simulate against.
"""
