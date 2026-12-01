from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from pymongo import ASCENDING
from pymongo.errors import DuplicateKeyError

from mongo_table_connecters.mongo_connector import get_database

BOOTSTRAP_SETTING_ID = "licensing:bootstrap-user"

db = get_database()
users_collection = db["users"]
settings_collection = db["application_settings"]
slots_collection = db["license_user_seats"]
audit_collection = db["license_audit_events"]
sessions_collection = db["auth_sessions"]


class NamedSeatError(ValueError):
    pass


def ensure_named_seat_indexes() -> None:
    slots_collection.create_index("user_id", unique=True, name="license_seat_user")
    slots_collection.create_index([("assigned_at", ASCENDING)], name="license_seat_assigned")


def get_or_create_bootstrap_exempt_user_id() -> str | None:
    stored = settings_collection.find_one({"_id": BOOTSTRAP_SETTING_ID}) or {}
    if stored.get("user_id"):
        return str(stored["user_id"])
    candidate = users_collection.find_one(
        {"delete_at": None, "active": True, "is_sys_admin": True},
        sort=[("create_at", ASCENDING), ("_id", ASCENDING)],
    )
    if not candidate:
        return None
    now = datetime.now(timezone.utc)
    settings_collection.update_one(
        {"_id": BOOTSTRAP_SETTING_ID},
        {"$setOnInsert": {"user_id": str(candidate["_id"]), "created_at": now}},
        upsert=True,
    )
    stored = settings_collection.find_one({"_id": BOOTSTRAP_SETTING_ID}) or {}
    return str(stored.get("user_id") or candidate["_id"])


def is_bootstrap_exempt(user_id: str) -> bool:
    return bool(user_id and user_id == get_or_create_bootstrap_exempt_user_id())


def has_named_seat(user_id: str) -> bool:
    return is_bootstrap_exempt(user_id) or slots_collection.find_one({"user_id": str(user_id)}) is not None


def assign_named_seat(user_id: str, capacity: int | None, *, actor_id: str) -> dict[str, Any]:
    user_id = str(user_id or "").strip()
    user = users_collection.find_one({"_id": user_id, "delete_at": None})
    if not user:
        raise NamedSeatError("User was not found")
    if is_bootstrap_exempt(user_id):
        return {"user_id": user_id, "status": "exempt", "slot": None}
    existing = slots_collection.find_one({"user_id": user_id})
    if existing:
        return _serialize_slot(existing)
    if capacity is None:
        slot_numbers = range(1, 1_000_001)
    else:
        if capacity < 0:
            raise NamedSeatError("Named User capacity is invalid")
        if slots_collection.count_documents({}) >= capacity:
            raise NamedSeatError("No Named User seats are available")
        slot_numbers = range(1, capacity + 1)
    now = datetime.now(timezone.utc)
    for slot in slot_numbers:
        document = {
            "_id": f"named-user:{slot}",
            "slot": slot,
            "user_id": user_id,
            "assigned_at": now,
            "assigned_by": str(actor_id)[:128],
        }
        try:
            slots_collection.insert_one(document)
            users_collection.update_one(
                {"_id": user_id},
                {"$set": {"license_seat_status": "assigned", "active": True, "update_at": now}},
            )
            _audit("named_seat_assigned", actor_id=actor_id, user_id=user_id)
            return _serialize_slot(document)
        except DuplicateKeyError:
            existing = slots_collection.find_one({"user_id": user_id})
            if existing:
                return _serialize_slot(existing)
    raise NamedSeatError("No Named User seats are available")


def revoke_named_seat(user_id: str, *, actor_id: str) -> bool:
    user_id = str(user_id or "").strip()
    if is_bootstrap_exempt(user_id):
        raise NamedSeatError("Transfer the bootstrap administrator exemption before revoking this user")
    result = slots_collection.delete_one({"user_id": user_id})
    now = datetime.now(timezone.utc)
    users_collection.update_one(
        {"_id": user_id, "delete_at": None},
        {"$set": {"license_seat_status": "unassigned", "active": False, "update_at": now}},
    )
    sessions_collection.update_many(
        {"user_id": user_id, "revoked_at": None}, {"$set": {"revoked_at": now}}
    )
    if result.deleted_count:
        _audit("named_seat_revoked", actor_id=actor_id, user_id=user_id)
    return bool(result.deleted_count)


def transfer_bootstrap_exemption(target_user_id: str, *, actor_id: str) -> dict[str, Any]:
    target_user_id = str(target_user_id or "").strip()
    target = users_collection.find_one(
        {"_id": target_user_id, "delete_at": None, "active": True, "is_sys_admin": True}
    )
    if not target:
        raise NamedSeatError("Bootstrap exemption can be transferred only to an active System Administrator")
    previous = get_or_create_bootstrap_exempt_user_id()
    target_slot = slots_collection.find_one({"user_id": target_user_id})
    if not target_slot:
        raise NamedSeatError("The target System Administrator must have an assigned Named User seat")
    now = datetime.now(timezone.utc)
    transition = settings_collection.update_one(
        {"_id": BOOTSTRAP_SETTING_ID, "user_id": previous},
        {"$set": {"user_id": target_user_id, "updated_at": now, "updated_by": str(actor_id)[:128]}},
    )
    if transition.matched_count != 1:
        raise NamedSeatError("The bootstrap exemption changed concurrently; refresh and try again")
    try:
        if previous and previous != target_user_id:
            seat_swap = slots_collection.update_one(
                {"_id": target_slot["_id"], "user_id": target_user_id},
                {"$set": {"user_id": previous, "assigned_at": now, "assigned_by": str(actor_id)[:128]}},
            )
            if seat_swap.matched_count != 1:
                raise NamedSeatError("The target Named User seat changed concurrently; refresh and try again")
    except (DuplicateKeyError, NamedSeatError) as error:
        settings_collection.update_one(
            {"_id": BOOTSTRAP_SETTING_ID, "user_id": target_user_id},
            {"$set": {"user_id": previous, "updated_at": now, "updated_by": str(actor_id)[:128]}},
        )
        if isinstance(error, NamedSeatError):
            raise
        raise NamedSeatError("Unable to transfer the bootstrap exemption safely") from error
    if previous and previous != target_user_id:
        users_collection.update_one(
            {"_id": previous, "delete_at": None},
            {"$set": {"license_seat_status": "assigned", "active": True, "update_at": now}},
        )
    _audit("bootstrap_exemption_transferred", actor_id=actor_id, user_id=target_user_id, previous_user_id=previous)
    return {"user_id": target_user_id, "previous_user_id": previous}


def named_seat_summary(capacity: int | None) -> dict[str, Any]:
    exempt_user_id = get_or_create_bootstrap_exempt_user_id()
    assigned = slots_collection.count_documents({})
    return {
        "capacity": capacity,
        "assigned": assigned,
        "available": None if capacity is None else max(capacity - assigned, 0),
        "bootstrap_exempt_user_id": exempt_user_id,
    }


def reconcile_active_users(capacity: int | None, *, actor_id: str) -> dict[str, Any]:
    exempt = get_or_create_bootstrap_exempt_user_id()
    users = list(users_collection.find({"delete_at": None, "active": True}).sort([("create_at", 1), ("_id", 1)]))
    chargeable = [user for user in users if str(user.get("_id")) != exempt]
    if capacity is not None and len(chargeable) > capacity:
        raise NamedSeatError(
            f"License allows {capacity} Named Users but {len(chargeable)} active users require seats"
        )
    if capacity is not None:
        out_of_range = slots_collection.find_one({"slot": {"$gt": capacity}})
        if out_of_range:
            raise NamedSeatError(
                "Existing seat numbers exceed the renewed capacity; revoke and reassign those seats before importing this license"
            )
    for user in chargeable:
        assign_named_seat(str(user["_id"]), capacity, actor_id=actor_id)
    return named_seat_summary(capacity)


def list_named_seat_users(capacity: int | None) -> dict[str, Any]:
    exempt = get_or_create_bootstrap_exempt_user_id()
    slots = {str(item.get("user_id")): item for item in slots_collection.find({})}
    users = []
    for user in users_collection.find({"delete_at": None}).sort([("first_name", 1), ("last_name", 1)]):
        user_id = str(user.get("_id") or "")
        slot = slots.get(user_id)
        status = "exempt" if user_id == exempt else "assigned" if slot else str(user.get("license_seat_status") or "unassigned")
        users.append({
            "user_id": user_id,
            "name": " ".join(filter(None, [str(user.get("first_name") or ""), str(user.get("last_name") or "")])).strip(),
            "email": str(user.get("email") or user.get("ad_email") or ""),
            "active": user.get("active", True) is True,
            "is_sys_admin": user.get("is_sys_admin") is True,
            "seat_status": status,
            "slot": slot.get("slot") if slot else None,
        })
    return {"summary": named_seat_summary(capacity), "users": users}


def _serialize_slot(document: dict[str, Any]) -> dict[str, Any]:
    return {"user_id": str(document.get("user_id") or ""), "status": "assigned", "slot": document.get("slot")}


def _audit(action: str, *, actor_id: str, user_id: str, previous_user_id: str | None = None) -> None:
    now = datetime.now(timezone.utc)
    audit_collection.insert_one({
        "action": action,
        "actor_id": str(actor_id)[:128],
        "user_id": str(user_id)[:128],
        "previous_user_id": str(previous_user_id or "")[:128],
        "created_at": now,
        "expires_at": now + timedelta(days=365),
    })
