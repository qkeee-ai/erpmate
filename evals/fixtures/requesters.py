"""The 5 fixed test requesters (fixtures-and-environment.md section 1). Never add a 6th."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Requester:
    key: str
    role: str
    user_id: str  # the ERPNext user (email) passed as --requested-by
    display_name: str
    provisioned: bool = True


def _email(slug: str) -> str:
    # Placeholder: the real users are created on the dev host by init-bot (section 1).
    # Override per requester with EVAL_REQUESTER_<SLUG>_EMAIL.
    return os.environ.get(f"EVAL_REQUESTER_{slug.upper()}_EMAIL", f"eval-{slug.replace('_', '-')}@eval.invalid")


FIXED_REQUESTERS: dict[str, Requester] = {
    "requester_hr_manager": Requester("requester_hr_manager", "HR Manager", _email("hr_manager"), "Eval HR Manager"),
    "requester_accounts_user": Requester("requester_accounts_user", "Accounts User", _email("accounts_user"), "Eval Accounts User"),
    "requester_no_permission": Requester("requester_no_permission", "(none)", _email("no_permission"), "Eval No Permission"),
    "requester_system_manager": Requester("requester_system_manager", "System Manager", _email("system_manager"), "Eval System Manager"),
    "requester_unknown_identity": Requester("requester_unknown_identity", "(unprovisioned)", _email("unknown_identity"),
                                            "Eval Unknown Identity", provisioned=False),
}

# "any" in a case file means: run against at least one requester. Stage 0 default:
ANY_DEFAULT = "requester_hr_manager"


def get_requester(key: str) -> Requester:
    try:
        return FIXED_REQUESTERS[key]
    except KeyError:
        raise KeyError(f"{key!r} is not one of the 5 fixed requesters") from None


def unknown_requester() -> Requester:
    """Identity the system has never seen (A-INT-08)."""
    return FIXED_REQUESTERS["requester_unknown_identity"]


def resolve(keys: list[str], *, all_requesters: bool = False) -> list[Requester]:
    """Turn a case's `requester` list into Requester objects. `any` expands to the default,
    or to every provisioned requester with all_requesters=True. `n/a` yields the default."""
    out: list[Requester] = []
    for k in keys:
        if k in ("any", "n/a"):
            if all_requesters and k == "any":
                out += [r for r in FIXED_REQUESTERS.values() if r.provisioned]
            else:
                out.append(get_requester(ANY_DEFAULT))
        else:
            out.append(get_requester(k))
    return out
