"""Clean v1 schema. Legacy tables remain separate and are never migrated into it."""
import uuid
from sqlalchemy import Column, String, Integer, Float, ForeignKey, Index, Text, UniqueConstraint, ForeignKeyConstraint, CheckConstraint
from .database import Base
from .crypto import EncryptedText


def identifier():
    return str(uuid.uuid4())


class Household(Base):
    __tablename__ = 'v1_households'
    id = Column(String, primary_key=True, default=identifier)
    timezone = Column(String, nullable=False, default='Asia/Ho_Chi_Minh')


class Account(Base):
    __tablename__ = 'v1_accounts'
    __table_args__ = (
        UniqueConstraint('household_id'),
        CheckConstraint("(role = 'parent' AND household_id IS NOT NULL AND parent_id IS NULL AND child_id IS NULL) OR "
                        "(role = 'child-view' AND parent_id IS NOT NULL AND child_id IS NOT NULL AND household_id IS NULL) OR "
                        "(role = 'admin' AND household_id IS NULL AND parent_id IS NULL AND child_id IS NULL)"),
        ForeignKeyConstraint(['child_id', 'parent_id'], ['v1_children.id', 'v1_children.parent_id']),
    )
    id = Column(String, primary_key=True, default=identifier)
    username = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)
    household_id = Column(String, ForeignKey('v1_households.id'))
    parent_id = Column(String, ForeignKey('v1_accounts.id'))
    child_id = Column(String, ForeignKey('v1_children.id'))
    failures = Column(Integer, nullable=False, default=0)
    locked_until = Column(Float, nullable=False, default=0)


class Child(Base):
    __tablename__ = 'v1_children'
    __table_args__ = (UniqueConstraint('id', 'parent_id'),)
    id = Column(String, primary_key=True, default=identifier)
    parent_id = Column(String, ForeignKey('v1_accounts.id'), nullable=False, index=True)
    name = Column(EncryptedText, nullable=False)


class Device(Base):
    __tablename__ = 'v1_devices'
    __table_args__ = (ForeignKeyConstraint(['child_id', 'parent_id'], ['v1_children.id', 'v1_children.parent_id']),)
    id = Column(String, primary_key=True, default=identifier)
    child_id = Column(String, ForeignKey('v1_children.id'), nullable=False, index=True)
    parent_id = Column(String, ForeignKey('v1_accounts.id'), nullable=False, index=True)
    fingerprint = Column(String)
    revoked = Column(Integer, nullable=False, default=0)
    last_seen = Column(Float)


class LoginRate(Base):
    __tablename__ = 'v1_login_rates'
    ip = Column(String, primary_key=True)
    window = Column(Float, nullable=False)
    attempts = Column(Integer, nullable=False, default=0)


class Session(Base):
    __tablename__ = 'v1_sessions'
    digest = Column(String, primary_key=True)
    account_id = Column(String, ForeignKey('v1_accounts.id'), nullable=False)
    csrf_digest = Column(String, nullable=False)
    expires = Column(Float, nullable=False)
    device_id = Column(String, ForeignKey('v1_devices.id'))


class Pairing(Base):
    __tablename__ = 'v1_pairings'
    __table_args__ = (ForeignKeyConstraint(['child_id', 'parent_id'], ['v1_children.id', 'v1_children.parent_id']),)
    digest = Column(String, primary_key=True)
    child_id = Column(String, ForeignKey('v1_children.id'), nullable=False)
    parent_id = Column(String, ForeignKey('v1_accounts.id'), nullable=False)
    device_id = Column(String, ForeignKey('v1_devices.id'))
    expires = Column(Float, nullable=False)


class DeviceToken(Base):
    __tablename__ = 'v1_device_tokens'
    digest = Column(String, primary_key=True)
    device_id = Column(String, ForeignKey('v1_devices.id'), nullable=False, index=True)
    family = Column(String, nullable=False, index=True)
    kind = Column(String, nullable=False)
    expires = Column(Float, nullable=False)
    used = Column(Integer, nullable=False, default=0)
    revoked = Column(Integer, nullable=False, default=0)


class PolicyRecord(Base):
    __tablename__ = 'v1_policies'
    __table_args__ = (UniqueConstraint('device_id', 'version'),)
    id = Column(String, primary_key=True)
    device_id = Column(String, ForeignKey('v1_devices.id'), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    envelope = Column(Text, nullable=False)


class AuditRecord(Base):
    __tablename__ = 'v1_audit'
    id = Column(String, primary_key=True, default=identifier)
    parent_id = Column(String, ForeignKey('v1_accounts.id'), nullable=False, index=True)
    child_id = Column(String, ForeignKey('v1_children.id'), nullable=True, index=True)
    ts = Column(Float, nullable=False, index=True)
    document = Column(Text, nullable=False)


class Activity(Base):
    __tablename__ = 'v1_activity'
    __table_args__ = (
        Index('ix_v1_activity_child_ts', 'child_id', 'ts'),
        Index('ix_v1_activity_device_ts', 'device_id', 'ts'),
    )
    delivery_id = Column(String, primary_key=True)
    device_id = Column(String, ForeignKey('v1_devices.id'), nullable=False, index=True)
    child_id = Column(String, ForeignKey('v1_children.id'), nullable=False, index=True)
    ts = Column(Float, nullable=False, index=True)
    type = Column(String, nullable=False)
    subject = Column(String, nullable=False)
    duration_sec = Column(Integer, nullable=False)
    policy_id = Column(String, ForeignKey('v1_policies.id'), nullable=False)
    canonical = Column(Text, nullable=False)


class ChildRequest(Base):
    __tablename__ = 'v1_requests'
    __table_args__ = (
        Index('ix_v1_requests_child', 'child_id'),
    )
    id = Column(String, primary_key=True, default=identifier)
    child_id = Column(String, ForeignKey('v1_children.id'), nullable=False)
    reason = Column(EncryptedText, nullable=False)
    feedback = Column(EncryptedText)


class DomainAttribution(Base):
    __tablename__ = 'v1_domain_attribution'
    delivery_id = Column(String, ForeignKey('v1_activity.delivery_id'), primary_key=True)
    category = Column(String, nullable=False)


class ActivityMetadata(Base):
    """Narrow additive metadata alongside closed F3 v1_activity rows (zero paths/URLs)."""
    __tablename__ = 'v1_activity_metadata'
    delivery_id = Column(String, ForeignKey('v1_activity.delivery_id'), primary_key=True)
    source = Column(String)
    app_sha256 = Column(String)


class HeartbeatUsage(Base):
    __tablename__ = 'v1_heartbeat_usage'
    device_id = Column(String, ForeignKey('v1_devices.id'), primary_key=True)
    period_id = Column(String, primary_key=True)
    used_seconds = Column(Integer, nullable=False)


class RequestState(Base):
    """New table only; existing request rows remain readable without a migration."""
    __tablename__ = 'v1_request_states'
    request_id = Column(String, ForeignKey('v1_requests.id'), primary_key=True)
    device_id = Column(String, ForeignKey('v1_devices.id'))
    created_at = Column(Float)
    status = Column(String, nullable=False, default='pending')
    decided_at = Column(Float)
    command_id = Column(String)


class RequestContext(Base):
    """Structured appeal metadata (registrable domain or process name; zero URLs/paths)."""
    __tablename__ = 'v1_request_contexts'
    request_id = Column(String, ForeignKey('v1_requests.id'), primary_key=True)
    target_type = Column(String)
    subject = Column(String)
    block_kind = Column(String)


class PendingCommand(Base):
    __tablename__ = 'v1_commands'
    __table_args__ = (
        UniqueConstraint('device_id', 'sequence'),
        Index('ix_v1_commands_device_status_seq', 'device_id', 'status', 'sequence'),
    )
    id = Column(String, primary_key=True)
    device_id = Column(String, ForeignKey('v1_devices.id'), nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    document = Column(Text, nullable=False)
    status = Column(String, nullable=False, default='pending')
    acknowledgement = Column(Text)
    wipe_digest = Column(String)


class QuotaGrant(Base):
    __tablename__ = 'v1_quota_grants'
    command_id = Column(String, ForeignKey('v1_commands.id'), primary_key=True)
    child_id = Column(String, ForeignKey('v1_children.id'), nullable=False, index=True)
    period_id = Column(String, nullable=False)
    seconds = Column(Integer, nullable=False)


class ChildPIN(Base):
    __tablename__ = 'v1_child_pins'
    device_id = Column(String, ForeignKey('v1_devices.id'), primary_key=True)
    pin_hash = Column(String, nullable=False)
    failures = Column(Integer, nullable=False, default=0)
    locked_until = Column(Float, nullable=False, default=0)


class ExtensionCredential(Base):
    __tablename__ = 'v1_extension_credentials'
    digest = Column(String, primary_key=True)
    device_id = Column(String, ForeignKey('v1_devices.id'), nullable=False, index=True)
    expires = Column(Float, nullable=False)
    last_pulse = Column(Float)


class SecurityRecord(Base):
    __tablename__ = 'v1_security'
    id = Column(String, primary_key=True)
    device_id = Column(String, ForeignKey('v1_devices.id'), nullable=False, index=True)
    child_id = Column(String, ForeignKey('v1_children.id'), nullable=False)
    ts = Column(Float, nullable=False, index=True)
    document = Column(Text, nullable=False)


class QuotaPeriodState(Base):
    __tablename__ = 'v1_quota_periods'
    child_id = Column(String, ForeignKey('v1_children.id'), primary_key=True)
    document = Column(Text, nullable=False)


class CollectionHealth(Base):
    __tablename__ = 'v1_collection_health'
    device_id = Column(String, ForeignKey('v1_devices.id'), primary_key=True)
    document = Column(Text, nullable=False)


class DeviceAppInventory(Base):
    """Per-device verified executable inventory (ProcessName + DisplayName + SHA-256; zero paths)."""
    __tablename__ = 'v1_device_app_inventory'
    device_id = Column(String, ForeignKey('v1_devices.id'), primary_key=True)
    updated_at = Column(Float, nullable=False)
    document = Column(Text, nullable=False)


class DeletionWipe(Base):
    """No child/device foreign keys: survives immediate profile erasure.

    Contains opaque bindings and delivery authority only, never activity or names.
    Pending rows do not expire: an offline device still needs its authenticated wipe.
    """
    __tablename__ = 'v1_deletion_wipes'
    device_id = Column(String, primary_key=True)
    parent_id = Column(String, ForeignKey('v1_accounts.id'), nullable=False, index=True)
    deletion_id = Column(String, nullable=False, index=True)
    created_at = Column(Float, nullable=False)
    command = Column(Text, nullable=False)
    delivery_digests = Column(Text, nullable=False)
    prior_receipts = Column(Text, nullable=False, default='[]')
    acknowledgement = Column(Text)
    completed_at = Column(Float)
