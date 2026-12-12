"""Shared between the package builder and the installed updater."""
import re


def summarize(roles):
    pools = {kind: set() for kind in ("all", "vanilla", "legacy", "shared")}
    dimensions = {}
    for role in roles:
        hashes = set(role["all_hashes"])
        if not hashes or any(not re.fullmatch("[0-9A-F]{16}", h) for h in hashes):
            raise ValueError(f"Invalid hash in {role['role']}")
        if role["canonical_dds"] not in {h + ".dds" for h in hashes}:
            raise ValueError(f"Invalid canonical DDS in {role['role']}")
        if hashes != set(role["vanilla_hashes"] + role["legacy_hashes"] + role["shared_hashes"]):
            raise ValueError(f"Inconsistent membership in {role['role']}")
        for kind, pool in pools.items():
            pool.update(role[kind + "_hashes"])
        for h in hashes:
            dim = (role["width"], role["height"])
            if dimensions.setdefault(h, dim) != dim:
                raise ValueError(f"Conflicting dimensions for {h}")
    if not dimensions:
        raise ValueError("No texture roles")
    return {
        "roles_total": len(roles),
        "confirmed_roles": sum(role["status"] == "CONFIRMED" for role in roles),
        "unique_hashes": len(dimensions),
        "vanilla_specific_hashes": len(pools["vanilla"]),
        "legacy_specific_hashes": len(pools["legacy"]),
        "shared_hashes": len(pools["shared"]),
    }, dimensions
