"""Step 6 — Ellipsoid Buffer Geometry (physics-motivated).

Same volume as the Step 4 cylinder, but stretched in the direction of
travel: longer in front of the drone (where danger accumulates fastest),
shorter to the sides. The major axis rotates with the drone's heading every
second, following its true_track.

Not yet implemented — depends on Step 2's simulated drone tracks (for
heading) and Step 4's volume-matching convention.
"""
