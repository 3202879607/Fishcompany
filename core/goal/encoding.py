"""Stable wire format for existing plan and evidence fingerprints."""
import json


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
