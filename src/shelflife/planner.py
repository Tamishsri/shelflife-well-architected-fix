"""Pure allocation engine. Quantities are integer portions, never floating point."""
from collections import defaultdict
from datetime import date
import hashlib
import json
import re

MAX_RECORDS = 10000
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")


def canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def identifier(value, field):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"{field} must be a 1-64 character identifier")
    return value


def calendar_date(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{field} must use YYYY-MM-DD")
    return date.fromisoformat(value)


def quantity(value):
    if type(value) is not int or not 1 <= value <= 1000000:
        raise ValueError("portions must be an integer between 1 and 1000000")
    return value


def validate(job):
    if not isinstance(job, dict) or set(job) != {"as_of", "lots", "requests"}:
        raise ValueError("job must contain exactly as_of, lots and requests")
    today = calendar_date(job["as_of"], "as_of")
    for collection, fields in (
        ("lots", {"id", "item", "zone", "portions", "expires_on"}),
        ("requests", {"id", "item", "zone", "portions", "needed_on", "priority"}),
    ):
        records = job[collection]
        if not isinstance(records, list) or len(records) > MAX_RECORDS:
            raise ValueError(f"{collection} must be a list of at most {MAX_RECORDS} rows")
        seen = set()
        for row in records:
            if not isinstance(row, dict) or set(row) != fields:
                raise ValueError(f"invalid {collection} row fields")
            for field in ("id", "item", "zone"):
                identifier(row[field], field)
            if row["id"] in seen:
                raise ValueError(f"duplicate {collection} id")
            seen.add(row["id"])
            quantity(row["portions"])
            day_field = "expires_on" if collection == "lots" else "needed_on"
            day = calendar_date(row[day_field], day_field)
            if collection == "requests":
                if day < today:
                    raise ValueError("request date precedes as_of")
                if type(row["priority"]) is not int or row["priority"] not in (1, 2, 3):
                    raise ValueError("priority must be 1, 2 or 3 (1 is highest)")


def plan(job):
    """FEFO within item/zone, request date then priority then ID.

    Expiration is inclusive. This is an allocation proposal, not a reservation
    or food-safety certification. The input inventory is never mutated.
    """
    validate(job)
    pools = defaultdict(list)
    remaining = {lot["id"]: lot["portions"] for lot in job["lots"]}
    for lot in job["lots"]:
        if lot["expires_on"] >= job["as_of"]:
            pools[lot["item"], lot["zone"]].append(lot)
    for pool in pools.values():
        pool.sort(key=lambda lot: (lot["expires_on"], lot["id"]))
    allocations, unmet = [], []
    ordered_requests = sorted(job["requests"], key=lambda r: (r["needed_on"], r["priority"], r["id"]))
    for request in ordered_requests:
        need = request["portions"]
        for lot in pools[request["item"], request["zone"]]:
            if lot["expires_on"] < request["needed_on"]:
                continue
            amount = min(need, remaining[lot["id"]])
            if amount:
                allocations.append({"lot_id": lot["id"], "request_id": request["id"], "portions": amount})
                remaining[lot["id"]] -= amount
                need -= amount
            if not need:
                break
        if need:
            unmet.append({"request_id": request["id"], "portions": need})
    # Sorting input rows makes the audit hash independent of spreadsheet row order.
    normalized = {"as_of": job["as_of"], "lots": sorted(job["lots"], key=lambda x: x["id"]),
                  "requests": sorted(job["requests"], key=lambda x: x["id"])}
    allocated = sum(a["portions"] for a in allocations)
    return {
        "schema_version": 1, "policy": "fefo-date-priority-v1",
        "input_sha256": hashlib.sha256(canonical_bytes(normalized)).hexdigest(),
        "as_of": job["as_of"], "allocations": allocations, "unmet": unmet,
        "remaining": [{"lot_id": key, "portions": remaining[key]} for key in sorted(remaining)],
        "summary": {"allocated_portions": allocated,
                    "requested_portions": sum(r["portions"] for r in job["requests"]),
                    "unmet_portions": sum(r["portions"] for r in unmet),
                    "expired_portions": sum(l["portions"] for l in job["lots"] if l["expires_on"] < job["as_of"])}
    }
