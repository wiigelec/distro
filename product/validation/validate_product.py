#!/usr/bin/env python3
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "product" / "validation" / "requirement-evaluation.json"
sys.dont_write_bytecode = True  # keep Validation mechanically read-only
from fs001_tasks import selection_contract, handoff_contract, workspace_recipe_sandbox_contract, verified_source_contract, failure_integrity_contract, functional_relocation_evidence_contract, fs001_review_fix_contract

from fs002_tasks import (invocation_selection_contract as fs002_invocation_selection, import_contract as fs002_import, sandbox_install_contract as fs002_sandbox_install, native_verification_contract as fs002_native_verification, publication_failure_contract as fs002_publication_failure)

from fs003_tasks import (
    manage_publication_invocation_contract as fs003_manage_publication_invocation,
    import_workspace_contract as fs003_import_workspace,
    package_creation_contract as fs003_package_creation,
    publication_integrity_contract as fs003_publication_integrity,
)

from fs004_tasks import (
    selection_contract as fs004_selection,
    bootstrap_input_contract as fs004_bootstrap_input,
    shared_execution_contract as fs004_shared_execution,
    manage_install_contract as fs004_manage_install,
    production_dispatch_contract as fs004_production_dispatch,
    payload_policy_contract as fs004_payload_policy,
    qualified_host_evidence_contract as fs004_qualified_host_evidence,
)

from fs001_tasks import (
    host_qualification_configuration_contract as fs005_host_qualification,
    common_construction_verification_contract as fs005_construction_verification,
)
from fs004_tasks import (
    common_source_configuration_contract as fs005_source_configuration,
    common_resolution_contract as fs005_resolution,
    execution_derived_provider_contract as fs005_execution_derived,
)
from fs006_tasks import (suite as fs006_suite,
                         qualified_host_evidence_contract as fs006_qualified_host_evidence)

from fs007_tasks import (suite as fs007_suite,
                         qualified_host_evidence_contract as fs007_qualified_host_evidence)

TASKS: dict[str, Callable[[], bool | None]] = {
    "fs007-presentation": lambda: fs007_suite("presentation"),
    "fs007-observation": lambda: fs007_suite("observation"),
    "fs007-construction-log": lambda: fs007_suite("construction_log"),
    "fs007-workflow": lambda: fs007_suite("workflow"),
    "fs007-qualified-host-evidence": fs007_qualified_host_evidence,
    "product-mechanical-coverage": lambda: mechanical_coverage_contract(),
    "fs006-discovery": lambda: fs006_suite('discovery'),
    "fs006-verification": lambda: fs006_suite('verification'),
    "fs006-catalog": lambda: fs006_suite('catalog'),
    "fs006-selection": lambda: fs006_suite('bootstrap_selection'),
    "fs006-handoff": lambda: fs006_suite('handoff'),
    "fs006-qualified-host-evidence": fs006_qualified_host_evidence,
    "fs006-cli": lambda: fs006_suite('cli'),
    "fs005-source-configuration": fs005_source_configuration,
    "fs005-resolution": fs005_resolution,
    "fs005-construction-verification": fs005_construction_verification,
    "fs005-host-qualification": fs005_host_qualification,
    "fs005-execution-derived": fs005_execution_derived,
    "fs004-selection": fs004_selection,
    "fs004-bootstrap-input": fs004_bootstrap_input,
    "fs004-shared-execution": fs004_shared_execution,
    "fs004-manage-install": fs004_manage_install,
    "fs004-production-dispatch": fs004_production_dispatch,
    "fs004-payload-policy": fs004_payload_policy,
    "fs004-qualified-host-evidence": fs004_qualified_host_evidence,
    "fs003-manage-publication-invocation": fs003_manage_publication_invocation,
    "fs003-import-workspace": fs003_import_workspace,
    "fs003-package-creation": fs003_package_creation,
    "fs003-publication-integrity": fs003_publication_integrity,
    "fs002-invocation-selection": fs002_invocation_selection,
    "fs002-input-import": fs002_import,
    "fs002-sandbox-install": fs002_sandbox_install,
    "fs002-native-verification": fs002_native_verification,
    "fs002-publication-failure": fs002_publication_failure,
    "fs001-selection-contract": selection_contract,
    "fs001-handoff-contract": handoff_contract,
    "fs001-workspace-recipe-sandbox": workspace_recipe_sandbox_contract,
    "fs001-verified-source": verified_source_contract,
    "fs001-failure-integrity": failure_integrity_contract,
    "fs001-functional-relocation-evidence": functional_relocation_evidence_contract,
    "fs001-review-fix-contract": fs001_review_fix_contract,
}


def fail(message: str) -> int:
    print(f"FAIL product-validation: {message}", file=sys.stderr)
    return 1


def load_manifest() -> dict:
    try:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot load product Requirement Evaluation Manifest: {exc}") from exc
    if data.get("version") != 1 or not isinstance(data.get("bindings"), list):
        raise ValueError("invalid product Requirement Evaluation Manifest structure")
    return data


def manifest_tasks() -> list[str]:
    data = load_manifest()
    ordered: list[str] = []
    for binding in data["bindings"]:
        if not isinstance(binding, dict):
            raise ValueError("product manifest binding must be an object")
        tasks = binding.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            raise ValueError("product manifest binding requires a non-empty tasks list")
        for task in tasks:
            if not isinstance(task, str) or not task:
                raise ValueError("product validation task identity must be a non-empty string")
            if task not in TASKS:
                raise ValueError(f"product manifest references unknown task: {task}")
            if task not in ordered:
                ordered.append(task)
    return ordered


def execute(task: str) -> int:
    fn = TASKS.get(task)
    if fn is None:
        return fail(f"unknown product Validation task: {task}")
    result = fn()
    return 1 if result is False else 0


def mechanical_coverage_contract() -> bool:
    """Check product scheduling and fail-closed dispatch; framework checks coverage.

    No duplicate specification/classification table: canonical repository Validation
    already establishes active requirement coverage and registered task identities.
    """
    from unittest.mock import patch

    scheduled = manifest_tasks()
    if set(scheduled) != set(TASKS) or len(scheduled) != len(set(scheduled)):
        return False
    calls = []

    def reject():
        calls.append("reject")
        return False

    def unexpected():
        calls.append("unexpected")
        return True

    # Invoke the actual canonical product dispatcher on two required tasks,
    # without executing any other product predicates or another Validation run.
    manifest = {"version": 1, "bindings": [
        {"requirement": "fixture", "tasks": ["reject", "unexpected"]},
    ]}
    with patch.dict(TASKS, {"reject": reject, "unexpected": unexpected}, clear=True), \
            patch.object(sys.modules[__name__], "load_manifest", return_value=manifest):
        return main([]) != 0 and calls == ["reject"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list-tasks", action="store_true")
    parser.add_argument("--task")
    args = parser.parse_args(argv)
    if args.list_tasks and args.task:
        return fail("--list-tasks and --task are mutually exclusive")
    if args.list_tasks:
        for task in sorted(TASKS):
            print(task)
        return 0
    if args.task:
        return execute(args.task)

    try:
        tasks = manifest_tasks()
    except ValueError as exc:
        return fail(str(exc))
    for task in tasks:
        result = execute(task)
        if result:
            return result
    print("Product Validation: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
