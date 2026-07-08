"""Step 3 — Ground Truth Labeling.

Defines what counts as a genuine drone-aircraft near-collision, independent
of any buffer shape: a real aircraft within 200m horizontally and 50m
vertically of a drone (FAA/ICAO separation minima). Every drone-aircraft pair
is labeled DANGER or SAFE at every second — the answer key the three buffer
geometries (steps 4-6) are graded against in Step 5's experiment.

Not yet implemented — depends on Step 2's simulated drone tracks.
"""
