"""Ownership references and the RBAC decision contract (not a DB authorization layer)."""

from enum import StrEnum
from uuid import UUID

from pydantic import model_validator

from .base import Contract


class Role(StrEnum):
    PARENT = "parent"
    CHILD_VIEW = "child-view"
    ADMIN = "admin"


class Parent(Contract):
    parent_id: UUID


class Child(Contract):
    child_id: UUID
    parent_id: UUID


class Device(Contract):
    device_id: UUID
    child_id: UUID
    parent_id: UUID


class Ownership(Contract):
    parent: Parent
    children: tuple[Child, ...] = ()
    devices: tuple[Device, ...] = ()

    @model_validator(mode="after")
    def validate_links(self):
        child_ids = {child.child_id for child in self.children}
        if len(child_ids) != len(self.children) or len({d.device_id for d in self.devices}) != len(self.devices):
            raise ValueError("duplicate child or device")
        if any(c.parent_id != self.parent.parent_id for c in self.children):
            raise ValueError("child belongs to a different parent")
        if any(d.parent_id != self.parent.parent_id or d.child_id not in child_ids for d in self.devices):
            raise ValueError("device ownership chain is invalid")
        return self


class Principal(Contract):
    principal_id: UUID
    role: Role
    parent_id: UUID | None = None
    child_id: UUID | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        if self.role == Role.PARENT and (self.parent_id is None or self.child_id is not None):
            raise ValueError("parent requires parent scope only")
        if self.role == Role.CHILD_VIEW and (self.parent_id is None or self.child_id is None):
            raise ValueError("child-view requires both ownership scopes")
        if self.role == Role.ADMIN and (self.parent_id is not None or self.child_id is not None):
            raise ValueError("admin is installation-scoped, not implicitly a parent")
        return self


def permits_child_resource(principal: Principal, child: Child, *, write: bool = False) -> bool:
    """Admin never inherits activity access. Query-level checks are still required."""
    if principal.parent_id != child.parent_id:
        return False
    if principal.role == Role.PARENT:
        return True
    return principal.role == Role.CHILD_VIEW and principal.child_id == child.child_id and not write
