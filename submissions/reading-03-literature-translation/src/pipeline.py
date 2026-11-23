"""Pipeline shell: delegates to this challenge's domain module."""

from __future__ import annotations

from domain import run


def process(case, runner):
    return run(case, runner)
