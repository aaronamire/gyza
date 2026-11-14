"""CoordBench — a seeded, signed-log benchmark for one coordination claim.

The claim under test, and every design choice that bears on whether this
benchmark can show it FALSE, is in `research/coordbench/`. Read `WORLD.md`
there before changing the world: several of its rules exist to stop a metric
from being zero by construction.

Layout:
  types.py      tasks, observations, actions -- the shared contender interface
  config.py     world settings (static / skew / churn / arrivals / dynamic)
  seeds.py      dev vs held-out test seeds, and named RNG substreams
  signing.py    deterministic Ed25519 signing over gyza.icp envelopes
  board.py      one gyza Blackboard replica per partition side
  world.py      the simulator
  engine.py     runs one episode of one contender and writes the signed log
"""
from __future__ import annotations
