"""Agent 111 — permissions par projet (969) + plan performance (971-976).

Pure stdlib logic, no shell, no paths: members/projects by opaque ids,
hardware described by a typed capability dict supplied by a probe layer.
Real teams/accounts and real GPU encode/decode stay outside (see spec.json).
"""
from __future__ import annotations

ROLES = ("owner", "editor", "commenter", "viewer")
# action -> minimum role rank (lower = stronger)
_ACTIONS = {"project.delete": 0, "members.manage": 0, "project.export": 1,
            "timeline.edit": 1, "asset.import": 1, "comment.write": 2,
            "project.view": 3}


class ProjectPermissions:
    """969: per-project RBAC. Owner is immutable and unique."""

    def __init__(self, project_id: str, owner_id: str):
        if not project_id or not owner_id:
            raise ValueError("project_id and owner_id required")
        self.project_id, self._members = project_id, {owner_id: "owner"}

    def set_role(self, actor_id: str, member_id: str, role: str) -> None:
        if not self.can(actor_id, "members.manage"):
            raise PermissionError("only owner manages members")
        if role not in ROLES or role == "owner":
            raise ValueError(f"role must be one of {ROLES[1:]}")
        if self._members.get(member_id) == "owner":
            raise ValueError("owner role is immutable")
        self._members[member_id] = role

    def remove(self, actor_id: str, member_id: str) -> None:
        if not self.can(actor_id, "members.manage"):
            raise PermissionError("only owner manages members")
        if self._members.get(member_id) == "owner":
            raise ValueError("owner cannot be removed")
        self._members.pop(member_id, None)

    def can(self, member_id: str, action: str) -> bool:
        if action not in _ACTIONS:
            raise ValueError(f"unknown action {action!r}")
        role = self._members.get(member_id)
        return role is not None and ROLES.index(role) <= _ACTIONS[action]

    def members(self) -> dict:
        return dict(self._members)


def perf_plan(*, cpu_cores: int, ram_mb: int, gpu_encoders=(), gpu_decoders=(),
              width: int = 1920, height: int = 1080, prefer: str = "balanced") -> dict:
    """972/973/976 + routing advice for 971/974/975 (probe results as input).

    Deterministic budget: workers bounded by cores and RAM, frame-cache
    budget = 25% RAM capped, software fallback always present.
    """
    if cpu_cores < 1 or ram_mb < 512 or width < 16 or height < 16:
        raise ValueError("invalid hardware/resolution")
    if prefer not in ("speed", "balanced", "quality"):
        raise ValueError("prefer: speed|balanced|quality")
    frame_mb = width * height * 4 / 1_048_576  # RGBA frame
    cache_mb = min(ram_mb // 4, 4096)
    workers = max(1, min(cpu_cores, 8, int(cache_mb // max(frame_mb * 4, 1)) or 1))
    preset = {"speed": "veryfast", "balanced": "medium", "quality": "slow"}[prefer]
    return {
        "workers": workers,                       # 973 multi-core jobs
        "cpu_encoder_preset": preset,             # 972 CPU acceleration knob
        "frame_cache_mb": cache_mb,               # 976 memory budget
        "frame_cache_frames": int(cache_mb // frame_mb),
        "gpu_encode_route": list(gpu_encoders) or None,   # 971/975 if probed
        "gpu_decode_route": list(gpu_decoders) or None,   # 974 if probed
        "fallback": "software",                   # always, per encoders.py policy
    }
