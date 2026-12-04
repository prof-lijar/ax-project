"""Read-only acceptance audit: workflow writes go to existing in-memory fixtures.

Run from agents/: .venv/bin/python playground/tmp/device-loss-audit-20261127/check_manual.py
Expected policy: scenario worksheet H17:H19, read on 2026-11-27.
"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/unit")]

import pytest
from test_ax768_device_loss import REQUEST, scenario
from workflows.ax768 import device_loss as flow


async def main():
    with pytest.MonkeyPatch.context() as patch, tempfile.TemporaryDirectory() as tmp:
        roster, inventory, member, writes = scenario(patch, Path(tmp), "울진")
        # Use the live roster spelling and exact user input. Master records stay
        # synthetic, with the same address, to isolate the sheet write policy.
        roster.update(C6="이은경", H6="헌릉로 8길58")
        inventory.update(H2="이은경", N2="가입자 설치중")
        member.member.update(full_name="이은경", address="헌릉로 8길58")
        message = "기기분실/이은경/헌릉로8길58"
        result = await flow.run({**REQUEST, "message": message})
        checks = {
            "parse": flow.parse_loss(message) == {"name": "이은경", "address": "헌릉로8길58"},
            "workflow_completed": result["status"] == "completed",
            "roster_loss_confirmed": roster.get("AH6") == "분실확정",
            "inventory_holder_lost": inventory.get("N2") == "가입자 분실",
            "inventory_status_lost": inventory.get("O2") == "가입자 분실",
            "master_name": member.member["full_name"] == "이은경_기기분실",
            "master_note": member.member["general_notes"].startswith("2026.11.23 기기분실\n"),
        }
        evidence = {
            "mode": "in-memory business records; no live writes",
            "fixture_receipt_date": REQUEST["received_date"],
            "message": message,
            "checks": checks,
            "actual": {"roster_AH": roster.get("AH6"), "inventory_N": inventory.get("N2"), "inventory_O": inventory.get("O2")},
            "workflow_result": result,
        }
        output = Path(__file__).with_name("result.json")
        output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
