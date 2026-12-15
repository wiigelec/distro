"""Increment 1 migration-equivalence checks; not full FS-005 enforcement.
Run directly until the corresponding active obligations and bindings are established.
"""
from pathlib import Path
import sys
import tempfile
import unittest
import hashlib
import yaml

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "product/src/build"
sys.path.insert(0, str(ROOT / "product/src"))
from build.configuration import load_source_catalog, load_operations
from build.selection import load_manifests, select_steps, SelectionError
from build.native_catalog import load_native_catalog


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.manifests = load_manifests(BUILD / "packages")
        self.catalog = load_source_catalog(BUILD / "lists/sources.yaml", self.manifests)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.yaml"

    def write(self, data):
        self.path.write_text(yaml.safe_dump(data), encoding="utf-8")
        return self.path

    def test_legacy_equivalence(self):
        imported = {}
        for stage in ("cross-toolchain", "cross-chroot"):
            base = BUILD / "bootstrap" / stage
            old = select_steps(base / "lists" / (stage + ".yaml"), self.manifests, base, imported=imported)
            new = load_operations(base / "lists/construction.yaml", self.catalog, BUILD, publishable=False)
            self.assertEqual(len(old), len(new))
            for a,b in zip(old,new):
                self.assertEqual((a.id,a.name,a.version,a.checksum,a.recipe), (b.id,b.source.package,b.source.version,b.source.checksum,b.recipe))
                self.assertEqual(a.supplements,{s.name:(s.version,s.checksum) for s in b.supplements})
                self.assertIsNone(b.output)
                imported[a.name] = a.version
        base = BUILD / "bootstrap/distro-buildroot"
        old = sum((load_native_catalog(base / "lists" / filename) for filename in ("native-sources.yaml", "distro-buildroot-metapackage.yaml")), ())
        new = load_operations(BUILD / "lists/native-production.yaml", self.catalog, BUILD, publishable=True)
        self.assertEqual(len(old),len(new))
        for a,b in zip(old,new):
            self.assertEqual((a.name,a.version,a.checksum,base/a.recipe), (b.source.package,b.source.version,b.source.checksum,b.recipe))
            self.assertEqual(a.supplements,{s.name:(s.version,s.checksum) for s in b.supplements})
            self.assertEqual((b.output.architecture,b.output.revision,b.output.payload_policy),("x86_64",1,a.payload_policy))
            manifest = self.manifests[a.name]
            self.assertEqual(manifest.source.kind,a.kind)
            if a.kind == "local":
                self.assertIn(b.recipe.relative_to(ROOT).as_posix(),manifest.source.paths)
                for rel in manifest.source.paths:
                    self.assertTrue((ROOT/rel).is_file())
            self.assertEqual(hashlib.sha256((base/a.recipe).read_bytes()).digest(), hashlib.sha256(b.recipe.read_bytes()).digest())

    def test_catalog_rejections(self):
        original = yaml.safe_load((BUILD / "lists/sources.yaml").read_text())
        from copy import deepcopy
        for change in (lambda d:d.update(schema_version=True), lambda d:d.update(extra=1),
                       lambda d:d["sources"].update(duplicate=dict(next(iter(d["sources"].values())))),
                       lambda d:d["sources"]["filesystem-1"].update(checksum="a"*64),
                       lambda d:d["sources"]["gcc-16.2.0"].update(checksum="bad"),
                       lambda d:d["supplements"][next(iter(d["supplements"]))].update(name="unknown")):
            data=deepcopy(original); change(data)
            with self.assertRaises(SelectionError):
                load_source_catalog(self.write(data),self.manifests)
        self.path.write_text("schema_version: 1\nschema_version: 1\nsources: {}\nsupplements: {}\n")
        with self.assertRaises(SelectionError): load_source_catalog(self.path,self.manifests)

    def test_operation_rejections(self):
        original = yaml.safe_load((BUILD / "lists/native-production.yaml").read_text())
        from copy import deepcopy
        for change in (lambda d:d["operations"][0].update(source="unknown"),
                       lambda d:d["operations"].append(dict(d["operations"][0])),
                       lambda d:d["operations"][0].update(recipe="../bad.sh"),
                       lambda d:d["operations"][0].update(supplements=["unknown"]),
                       lambda d:d["operations"][0]["identity"].update(revision=True),
                       lambda d:d["operations"][0].update(payload_policy="unknown")):
            data=deepcopy(original); change(data)
            with self.assertRaises(SelectionError):
                load_operations(self.write(data),self.catalog,BUILD,publishable=True)

    def test_distinct_version(self):
        data=yaml.safe_load((BUILD / "lists/sources.yaml").read_text())
        data["sources"]["sed-fixture"]={"package":"sed","version":"99.0","checksum":"a"*64}
        catalog=load_source_catalog(self.write(data),self.manifests)
        self.assertEqual(catalog.sources["sed-fixture"].version,"99.0")
        # Fixture selection only; no claim of source availability or verification.


    def test_common_ordered_resolution(self):
        from build.resolution import resolve_selection, PrerequisiteProvider
        tools = frozenset(t for m in self.manifests.values() for t in m.host_tools)
        for stage in ('cross-toolchain', 'cross-chroot'):
            base = BUILD / 'bootstrap' / stage
            ops = load_operations(base / 'lists/construction.yaml', self.catalog, BUILD, publishable=False)
            imported = {} if stage == 'cross-toolchain' else {'binutils': self.catalog.sources['binutils-2.47'].version}
            providers = tuple(PrerequisiteProvider(n,v,'imported','fixture') for n,v in imported.items())
            old = select_steps(base / 'lists' / (stage+'.yaml'), self.manifests, base, imported=imported)
            new = resolve_selection(ops,self.manifests,ordering='prescribed',providers=providers,host_tools=tools)
            self.assertEqual(tuple(s.id for s in old),tuple(o.selection.id for o in new.operations))
            self.assertFalse(new.installed_order)
            if stage == 'cross-toolchain':
                gcc = [o for o in new.operations if o.selection.source.package == 'gcc']
                self.assertEqual(len(gcc),2)
                self.assertNotEqual(gcc[0].selection.id,gcc[1].selection.id)
                with self.assertRaises(SelectionError):
                    resolve_selection(ops,self.manifests,ordering='prescribed')
                with self.assertRaises(SelectionError):
                    resolve_selection(tuple(reversed(ops)),self.manifests,ordering='prescribed',host_tools=tools)

    def native_fixture(self):
        from build.resolution import PackageIdentity, PrerequisiteProvider
        ops = load_operations(BUILD/'lists/native-production.yaml',self.catalog,BUILD,publishable=True)
        identities = tuple(PackageIdentity(o.source.package,o.source.version,o.output.architecture,o.output.revision) for o in ops)
        versions = {i.name:i.version for i in identities}
        providers = tuple(PrerequisiteProvider(n,versions[n],'imported','fixture') for n in ('gcc','make','bash','binutils'))
        return ops,identities,providers

    def test_common_native_resolution(self):
        from build.resolution import resolve_selection
        from build.native_manifest import plan_selected_native_dependencies
        ops,identities,providers = self.native_fixture()
        old = plan_selected_native_dependencies(imported={p.name:p.version for p in providers})
        payload = tuple(o.id for o in ops if o.id != 'distro-buildroot')
        new = resolve_selection(ops,self.manifests,ordering='dependency',identities=identities,providers=providers,after={'distro-buildroot':payload})
        self.assertEqual(tuple(o.selection.id for o in new.operations),old.construction_order+('distro-buildroot',))
        self.assertEqual(tuple(i.name for i in new.installed_order),old.installed_order+('distro-buildroot',))
        for o in new.operations[:-1]:
            self.assertEqual(tuple((i.name,i.version) for i in o.installed_relationships),old.installed_relationships[o.selection.id])
        self.assertEqual({i.name for i in new.operations[-1].installed_relationships},set(payload))

    def test_bounded_production_resolution(self):
        from build.resolution import resolve_selection, PrerequisiteProvider
        ops,identities,_ = self.native_fixture()
        sed = tuple(o for o in ops if o.id == 'sed')
        providers = tuple(PrerequisiteProvider(i.name,i.version,'installed','fixture',i) for i in identities if i.name in ('make','gcc','glibc'))
        new = resolve_selection(sed,self.manifests,ordering='dependency',identities=identities,providers=providers)
        self.assertEqual(tuple(o.selection.id for o in new.operations),('sed',))
        self.assertEqual({i.name for i in new.operations[0].installed_relationships},{'filesystem','glibc'})
        self.assertTrue(all(p.origin=='installed' for p in new.operations[0].prerequisites))
        for bad in (providers[:-1],providers+(providers[0],)):
            with self.assertRaises(SelectionError):
                resolve_selection(sed,self.manifests,ordering='dependency',identities=identities,providers=bad)
        with self.assertRaises(SelectionError):
            resolve_selection(sed,self.manifests,ordering='dependency',identities=tuple(i for i in identities if i.name!='glibc'),providers=providers)

    def test_resolution_rejections(self):
        from dataclasses import replace
        from build.resolution import resolve_selection
        ops,identities,providers = self.native_fixture()
        kwargs = dict(ordering='dependency',identities=identities,providers=providers)
        with self.assertRaises(SelectionError):
            resolve_selection(ops,self.manifests,**dict(kwargs,providers=(replace(providers[0],version='99.0'),)+providers[1:]))
        with self.assertRaises(SelectionError):
            resolve_selection(ops,self.manifests,**dict(kwargs,providers=(replace(providers[0],identity=next(i for i in identities if i.name==providers[0].name)),)+providers[1:]))
        with self.assertRaises(SelectionError):
            resolve_selection(ops,self.manifests,after={'bash':('sed',),'sed':('bash',)},**kwargs)
        manifests=dict(self.manifests)
        m=manifests['filesystem']; manifests['filesystem']=replace(m,runtime_dependencies=('sed',))
        with self.assertRaises(SelectionError):
            resolve_selection(ops,manifests,**kwargs)
        # Distinct release selection flows through the same resolver.
        sed=next(o for o in ops if o.id=='sed')
        changed=replace(sed,source=replace(sed.source,version='99.0',checksum='a'*64))
        identities=tuple(replace(i,version='99.0') if i.name=='sed' else i for i in identities)
        new=resolve_selection(tuple(changed if o.id=='sed' else o for o in ops),self.manifests,ordering='dependency',identities=identities,providers=providers)
        self.assertEqual(next(o.selection.source.version for o in new.operations if o.selection.id=='sed'),'99.0')


if __name__ == "__main__":
    unittest.main()
