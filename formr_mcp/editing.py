"""Position renumbering for a local run structure file.

Agents edit run.json directly (insert a unit at 25 between 20 and 30, delete a
unit, copy a block). The one thing that is tedious and error-prone by hand is
renumbering positions while keeping every position reference (Branch/Skip
`if_true`, Wait `body`) pointing at the same unit, so that is all this module does.
"""

from __future__ import annotations

from formr_mcp.utils import load_structure, save_structure

# Position-reference fields: keys that contain integer positions pointing to
# other units (not the unit's own position).
POSITION_REF_FIELDS = {
    ("Branch", "if_true"),
    ("SkipForward", "if_true"),
    ("SkipBackward", "if_true"),
    ("Wait", "body"),
}


def _update_position_references(units: list[dict], position_map: dict[int, int]) -> int:
    """Remap position references (if_true, Wait body) using position_map.

    For each unit, if it has a position-reference field whose value is a key in
    position_map, replace it with the mapped value. Returns the number of
    references updated.
    """
    updated = 0
    for unit in units:
        utype = unit.get("type", "")
        for ref_type, ref_field in POSITION_REF_FIELDS:
            if utype != ref_type:
                continue
            value = unit.get(ref_field)
            if value is None:
                continue
            try:
                int_value = int(value)
            except (ValueError, TypeError):
                continue
            if int_value in position_map:
                unit[ref_field] = position_map[int_value]
                updated += 1
    return updated


def renormalize_positions(name: str, spacing: int = 10) -> str:
    """Renumber all unit positions to clean multiples of spacing while preserving order.

    Assigns new positions: spacing, spacing*2, spacing*3, ... based on the current
    sorted order. All position references (if_true on Branch/Skip units, body on
    Wait units) are automatically updated to reflect the new positions.

    This is useful after a series of edits that leave positions with gaps or
    irregular spacing (e.g., after compact removal which shifts by 1).

    Safe to call on already-clean structures — positions already at clean multiples
    of spacing that are in the right order will remain (or nearly remain) the same.
    """
    if spacing < 1:
        raise ValueError(f"spacing must be >= 1, got {spacing}")

    structure = load_structure(name)
    units = structure.get("units", [])
    if not units:
        return "No units to renormalize."

    sorted_units = sorted(units, key=lambda u: u.get("position", 0))

    old_positions = []
    for u in sorted_units:
        p = u.get("position")
        if isinstance(p, int):
            old_positions.append(p)
        elif isinstance(p, str) and p.isdigit():
            old_positions.append(int(p))
            u["position"] = int(p)
        else:
            old_positions.append(0)
            u["position"] = 0

    position_map: dict[int, int] = {}
    for i, old_pos in enumerate(old_positions):
        new_pos = (i + 1) * spacing
        if old_pos != new_pos:
            position_map[old_pos] = new_pos
        u = sorted_units[i]
        u["position"] = new_pos

    ref_updated = _update_position_references(sorted_units, position_map)

    structure["units"] = sorted_units
    saved = save_structure(name, structure)

    parts = [f"Renormalized {len(sorted_units)} unit(s) to positions {spacing}, {spacing*2}, ..."]
    if position_map:
        parts.append(f"Changed {len(position_map)} position(s), updated {ref_updated} reference(s).")
    else:
        parts.append("No position changes needed — already clean.")
    parts.append(saved)
    return " ".join(parts)
