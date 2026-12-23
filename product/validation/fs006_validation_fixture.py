"""Synthetic exact selection for historical mechanical checks (not upstream evidence).

Use historical qualification pins solely as deterministic fixture data; bind
current identity-only Bootstrap templates through the shared loader. No product component
imports this validation helper.
"""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import json
from types import SimpleNamespace
from unittest.mock import patch
from build.configuration import parse_source_catalog, load_operation_templates, bind_operations
from build.selection import load_manifests
from build.bootstrap.selection import _STAGE_LISTS


def fixture_catalog_document():
    """A fixed historical input independent of maintained ordinary selections."""
    evidence = Path(__file__).with_name('fs006-qualified-host-evidence.json')
    return json.loads(evidence.read_text(encoding='utf-8'))['stage1a']['selection']['payload']['catalog']


def fixture_frozen():
    root = Path(__file__).resolve().parents[1]/'src/build'
    manifests = load_manifests(root/'packages')
    catalog = parse_source_catalog(fixture_catalog_document(), manifests)
    operations = {stage:bind_operations(load_operation_templates(root/path, root, publishable=pub), catalog)
                  for stage,path,_,pub in _STAGE_LISTS}
    return SimpleNamespace(catalog=catalog, configuration=SimpleNamespace(manifests=manifests),
                           operations=operations, sha256='a'*64)


@contextmanager
def fixture_stage_a(workspace):
    """Supply a synthetic frozen selection at the resolved input boundary."""
    frozen = fixture_frozen()
    certificates = workspace.parent/(workspace.name+'-certificates')
    certificates.mkdir()
    with ExitStack() as stack:
        for name, kwargs in (
            ('build.bootstrap.cross_toolchain.repository_revision', {'return_value':{'revision':'a'*40,'working_tree_clean':True}}),
            ('build.bootstrap.arch_discovery.qualify_discovery_tools', {}),
            ('build.bootstrap.selection.resolve_bootstrap_inputs', {}),
            ('build.bootstrap.frozen_selection.freeze_bootstrap_selection', {'return_value':{'fixture': True}}),
            ('build.bootstrap.frozen_selection.restore_bootstrap_selection', {'return_value':frozen}),
            ('build.bootstrap.cross_toolchain._qualify_certificate_store', {}),
        ):
            stack.enter_context(patch(name, **kwargs))
        yield certificates
