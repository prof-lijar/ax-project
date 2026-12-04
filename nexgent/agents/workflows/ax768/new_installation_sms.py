"""Prepare the guardian installation guide returned to the calling frontend."""

from pathlib import Path

from workflows.ax768.installation_consent import MUNICIPALITIES

CONTACTS = {"영덕": "054-730-6198", "울진": "054-789-6682", "광명": "02-2680-2556"}
TEMPLATE = Path(__file__).with_name("prompts") / "new_installation_lms.txt"


def message_text(form):
    return guardian_guide(form.name, form.mobile, form.region)


def guardian_guide(name, mobile, region):
    name = name.split("_")[-1]
    masked = name[0] + "○" * max(1, len(name) - 2) + (name[-1] if len(name) > 2 else "")
    msg = TEMPLATE.read_text().strip()
    for key, value in enumerate(
        (masked, mobile[-4:], MUNICIPALITIES[region], CONTACTS[region]),
        1,
    ):
        msg = msg.replace("#{" + str(key) + "}", value)
    return msg
