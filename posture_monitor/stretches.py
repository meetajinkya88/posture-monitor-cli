"""Built-in desk-stretch library used as fallback when the LLM is unavailable.

Each entry has a short name and an ordered list of step instructions suitable
for display in a macOS blocking alert and for reading aloud via `say`.
"""
from __future__ import annotations
import random


STRETCH_LIBRARY: list[dict] = [
    {
        "name": "Neck rolls",
        "steps": [
            "Sit upright with shoulders relaxed.",
            "Slowly drop your chin to your chest.",
            "Roll your head to the right, back, left, and front — 5 seconds each.",
            "Reverse the direction. Repeat 3 times.",
        ],
    },
    {
        "name": "Shoulder shrugs",
        "steps": [
            "Sit tall with arms resting at your sides.",
            "Lift both shoulders up toward your ears.",
            "Hold for 5 seconds, then release fully.",
            "Repeat 10 times, slow and controlled.",
        ],
    },
    {
        "name": "Doorway chest opener",
        "steps": [
            "Stand in a doorway, forearms on the frame at 90 degrees.",
            "Step one foot forward through the doorway.",
            "Feel the stretch across your chest and shoulders.",
            "Hold 20 seconds. Switch feet and repeat.",
        ],
    },
    {
        "name": "Seated spinal twist",
        "steps": [
            "Sit tall with feet flat on the floor.",
            "Place your right hand on the outside of your left knee.",
            "Inhale, lengthen spine; exhale and twist gently to the left.",
            "Hold 20 seconds. Switch sides.",
        ],
    },
    {
        "name": "Hip flexor lunge",
        "steps": [
            "Stand beside your chair for balance.",
            "Step your right foot back into a low lunge.",
            "Tuck your pelvis under and feel the stretch at the front of the hip.",
            "Hold 20 seconds. Switch legs.",
        ],
    },
    {
        "name": "Seated hamstring reach",
        "steps": [
            "Sit at the edge of your chair.",
            "Extend your right leg straight, heel on the floor, toes up.",
            "Hinge forward from the hips, reaching toward the toes.",
            "Hold 20 seconds. Switch legs.",
        ],
    },
    {
        "name": "Wrist and forearm circles",
        "steps": [
            "Extend both arms in front of you.",
            "Make slow circles with your wrists — 10 times each direction.",
            "Then stretch the palm up with the other hand for 15 seconds.",
            "Switch hands and repeat.",
        ],
    },
    {
        "name": "Upper-back cat-cow",
        "steps": [
            "Sit tall with hands on your knees.",
            "Inhale, arch your back, open chest, look up (cow).",
            "Exhale, round your back, tuck chin to chest (cat).",
            "Flow slowly for 8 breaths.",
        ],
    },
    {
        "name": "Standing side bend",
        "steps": [
            "Stand tall with feet hip-width apart.",
            "Reach your right arm overhead.",
            "Lean gently to the left, keeping hips square.",
            "Hold 15 seconds. Switch sides.",
        ],
    },
    {
        "name": "Desk calf stretch",
        "steps": [
            "Place both hands on the edge of your desk.",
            "Step your right foot back, pressing the heel toward the floor.",
            "Keep the back leg straight; feel the calf stretch.",
            "Hold 20 seconds. Switch legs.",
        ],
    },
]


def pick_stretch(recent_names: list[str]) -> dict:
    """Return a stretch dict not in recent_names. Falls back to any choice if
    all library entries were recently used."""
    candidates = [s for s in STRETCH_LIBRARY if s["name"] not in recent_names]
    if not candidates:
        candidates = STRETCH_LIBRARY
    return random.choice(candidates)


def format_stretch(stretch: dict) -> str:
    """Render a stretch as multi-line text: name, blank line, numbered steps."""
    name = stretch.get("name", "Stretch")
    steps = stretch.get("steps", [])
    lines = [name, ""]
    for i, step in enumerate(steps, start=1):
        lines.append(f"{i}. {step}")
    return "\n".join(lines)
