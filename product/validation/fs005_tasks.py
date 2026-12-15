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


    def test_common_construction_lifecycle(self):
        from dataclasses import replace
        from unittest.mock import patch
        from build.construction import ConstructionRequest, construct
        from build.resolution import resolve_selection
        import tarfile
        base = Path(self.tmp.name)
        build, root = base/'build', base/'root'
        cache = build/'sources'
        cache.mkdir(parents=True); root.mkdir()
        tree = base/'fixture'; tree.mkdir(); (tree/'payload').write_text('fixture')
        archive = base/'fixture.tar.xz'
        with tarfile.open(archive, 'w:xz') as tar:
            tar.add(tree, arcname='fixture')
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        (cache/(digest+'.tar.xz')).write_bytes(archive.read_bytes())
        ops = load_operations(BUILD/'bootstrap/cross-toolchain/lists/construction.yaml',self.catalog,BUILD,publishable=False)
        # Two operations sharing one verified fixture source, distinct workspaces.
        first = replace(ops[0],source=replace(ops[0].source,checksum=digest))
        second = replace(first,id='fixture-repeat')
        tools = frozenset(self.manifests[first.source.package].host_tools)
        selected = resolve_selection((first,second),self.manifests,ordering='prescribed',host_tools=tools)
        request = ConstructionRequest(selected,build,root,cache,'x86_64-distro-linux-gnu',2,'host','fresh','shared-root','archive')
        with patch('build.construction.run_recipe') as execute, patch('build.source_preparation.fetch_verified',side_effect=AssertionError('verified cache should be reused')):
            results = construct(request)
        self.assertEqual(tuple(r.id for r in results),(first.id,second.id))
        self.assertNotEqual(results[0].source_dir,results[1].source_dir)
        self.assertNotEqual(results[0].build_dir,results[1].build_dir)
        self.assertTrue(all((r.source_dir/'payload').read_text()=='fixture' for r in results))
        self.assertEqual([c.kwargs['step_id'] for c in execute.call_args_list],[first.id,second.id])
        self.assertTrue(all(c.args[:2]==(build,root) for c in execute.call_args_list))
        with self.assertRaises(SelectionError): construct(request)

    def test_construction_rejects_and_stops(self):
        from dataclasses import replace
        from unittest.mock import patch
        from build.construction import ConstructionRequest, construct
        from build.resolution import resolve_selection
        base=Path(self.tmp.name); build=base/'build'; root=base/'root'; cache=build/'sources'
        cache.mkdir(parents=True); root.mkdir()
        ops=load_operations(BUILD/'bootstrap/cross-toolchain/lists/construction.yaml',self.catalog,BUILD,publishable=False)
        tools=frozenset(t for m in self.manifests.values() for t in m.host_tools)
        selected=resolve_selection(ops,self.manifests,ordering='prescribed',host_tools=tools)
        request=ConstructionRequest(selected,build,root,cache,'x86_64-distro-linux-gnu',1,'host','fresh','shared-root','archive')
        with patch('build.construction.prepare_step') as prepare, patch('build.construction.run_recipe') as execute:
            for bad in (replace(request,execution='native'),replace(request,jobs=0),replace(request,root=build),replace(request,output='package')):
                with self.assertRaises(SelectionError): construct(bad)
            prepare.assert_not_called(); execute.assert_not_called()
            prepare.side_effect=SelectionError('source rejected')
            with self.assertRaisesRegex(RuntimeError,'source rejected'): construct(request)
            self.assertEqual(prepare.call_count,1); execute.assert_not_called()
            prepare.reset_mock(side_effect=True)
            prepare.return_value=(build/'source',build/'work')
            execute.side_effect=RuntimeError('recipe rejected')
            with self.assertRaisesRegex(RuntimeError,'recipe rejected'): construct(request)
            self.assertEqual(prepare.call_count,1); self.assertEqual(execute.call_count,1)


    def test_host_policy_and_observation(self):
        from build import host_requirements as hr
        from unittest.mock import patch
        policy = hr.load_host_policy()
        self.assertEqual((policy.system, policy.machine, policy.kernel_minimum), ('Linux','x86_64','5.10'))
        self.assertEqual(len(policy.tools),20)
        self.assertEqual(next(t.command for t in policy.tools if t.name=='gxx'),'g++')
        def banner(args):
            return 'uutils 0.8' if args[0].endswith('/sort') else '99.9.9'
        with patch.object(hr,'_executable',side_effect=lambda cmd,p: Path('/usr/bin')/cmd), patch.object(hr,'_capture',side_effect=banner), patch.object(hr.platform,'system',return_value='Linux'), patch.object(hr.platform,'machine',return_value='x86_64'), patch.object(hr.platform,'release',return_value='7.1.0'), patch.object(hr.os,'geteuid',return_value=1000), patch.object(hr,'_check_shell_tools') as shell, patch.object(hr,'_check_native_compilers',return_value='x86_64-fixture') as compilers:
            observed = hr.qualify_host()
            self.assertEqual(observed.capabilities,frozenset(t.name for t in policy.tools))
            self.assertEqual(observed.host_triplet,'x86_64-fixture')
            self.assertEqual(next(t.minimum for t in observed.tools if t.capability=='coreutils'),'0.8')
            shell.assert_called_once_with(policy); compilers.assert_called_once_with(policy)
        with patch.object(hr,'_executable',side_effect=lambda cmd,p: Path('/usr/bin')/cmd), patch.object(hr,'_capture',return_value='0.0'):
            with self.assertRaises(hr.HostRequirementsError): hr._check_tools(policy)

    def test_host_policy_rejections_and_variation(self):
        from build import host_requirements as hr
        from copy import deepcopy
        original=yaml.safe_load(hr.POLICY.read_text())
        for change in (lambda d:d.update(kernel_minimum='invalid'),lambda d:d.update(machine='arm'),lambda d:d['tools'].pop('gxx'),lambda d:d['tools']['gcc'].update(command='false'),lambda d:d['required_commands'].remove('bwrap'),lambda d:d.update(allowed_locations=['/tmp']),lambda d:d['tools']['coreutils'].pop('uutils_minimum'),lambda d:d.update(skip_probe=True)):
            data=deepcopy(original); change(data)
            with self.assertRaises(hr.HostRequirementsError): hr.load_host_policy(self.write(data))
        data=deepcopy(original); data['tools']['make']['minimum']='99.0'
        policy=hr.load_host_policy(self.write(data))
        self.assertEqual(next(t.minimum for t in policy.tools if t.name=='make'),'99.0')
        self.assertFalse(hr._at_least('4.4.1','99.0'))

    def test_stage1a_mandatory_inputs(self):
        from build.bootstrap import cross_toolchain as ct
        from build.host_requirements import load_host_policy
        from unittest.mock import patch
        from dataclasses import replace
        tools=frozenset(t.name for t in load_host_policy().tools)
        _, resolved=ct.stage_selection(tools)
        self.assertEqual(len(resolved.operations),5)
        with self.assertRaises(SelectionError): ct.stage_selection(tools-{'gxx'})
        ops=tuple(o.selection for o in resolved.operations)
        bad=tuple(replace(o,supplements=()) if o.id=='gcc-pass1' else o for o in ops)
        with patch.object(ct,'load_operations',return_value=bad):
            with self.assertRaisesRegex(SelectionError,'GMP/MPFR/MPC'): ct.stage_selection(tools)


    def test_stage1b_authenticated_provider_binding(self):
        from build.bootstrap import cross_chroot as cc
        from build.host_requirements import load_host_policy
        from dataclasses import replace
        from copy import deepcopy
        from unittest.mock import patch
        root = Path(self.tmp.name) / 'restored'
        tools = root / 'tools/bin'
        tools.mkdir(parents=True)
        pin = self.catalog.sources['binutils-2.47']
        metadata = {'artifact': {'sha256': 'b'*64},
                    'toolchain': {'target': cc.TARGET, 'sysroot': '/toolchain', 'tools_prefix': '/toolchain/tools'},
                    'sources': [{'package': pin.package, 'version': pin.version, 'sha256': pin.checksum}]}
        # This fixture exercises the restored capability and pin binding only.
        # The actual controller must authenticate the archive before invoking it.
        with self.assertRaises(ValueError): cc.authenticated_providers(metadata, root)
        for tool in ('as','ld'):
            (tools / (cc.TARGET+'-'+tool)).write_bytes(b'fixture')
        providers = cc.authenticated_providers(metadata, root)
        self.assertEqual([(p.name,p.version,p.origin,p.evidence) for p in providers],
                         [('binutils',pin.version,'imported','b'*64)])
        bad = deepcopy(metadata); bad['sources'][0]['sha256'] = 'a'*64
        with self.assertRaisesRegex(SelectionError,'exact source selection'):
            cc.authenticated_providers(bad, root)
        capabilities = frozenset(t.name for t in load_host_policy().tools)
        selected = cc.stage_selection(capabilities, providers)
        gcc = selected.operations[-1]
        self.assertEqual(gcc.selection.id,'native-gcc')
        self.assertTrue(any(p.name=='binutils' and p.origin=='imported' and p.reference=='b'*64 for p in gcc.prerequisites))
        with self.assertRaises(SelectionError): cc.stage_selection(capabilities-{'gxx'},providers)
        ops = tuple(o.selection for o in selected.operations)
        bad_ops = ops[:-1] + (replace(ops[-1],supplements=()),)
        with patch.object(cc,'load_operations',return_value=bad_ops):
            with self.assertRaisesRegex(SelectionError,'GMP/MPFR/MPC'): cc.stage_selection(capabilities,providers)

    def test_stage1b_selection_drives_verification(self):
        from build.bootstrap import cross_chroot as cc
        from build.bootstrap import cross_chroot_construction as c
        from build.bootstrap import cross_chroot_handoff as h
        from build.host_requirements import load_host_policy
        from build.resolution import PrerequisiteProvider, resolve_selection
        from dataclasses import replace
        from unittest.mock import patch
        from types import SimpleNamespace
        capabilities = frozenset(t.name for t in load_host_policy().tools)
        providers = (PrerequisiteProvider('binutils','2.47','imported','fixture'),)
        selection = cc.stage_selection(capabilities,providers)
        ops = tuple(o.selection for o in selection.operations)
        changed = tuple(replace(o,source=replace(o.source,version='3.13.99',checksum='a'*64))
                        if o.source.package=='python' else o for o in ops)
        varied = resolve_selection(changed,self.manifests,ordering='prescribed',providers=providers,host_tools=capabilities)
        base = Path(self.tmp.name)/'workspace'; base.mkdir()
        archive = Path(self.tmp.name)/'cross-toolchain.tar.xz'; archive.write_bytes(b'fixture')
        # The actual coordinator must obtain qualified observations, restore the
        # authenticated parent and bind providers before entering construction.
        with patch.object(cc.sys,'platform','linux'), patch.object(cc,'qualify_host',return_value=SimpleNamespace(capabilities=capabilities)) as qualify, patch.object(cc,'probe_bubblewrap') as probe, patch.object(cc,'restore_cross_toolchain',return_value={'toolchain':{'target':cc.TARGET}}) as restore, patch.object(cc,'authenticated_providers',return_value=providers) as authenticate, patch.object(cc,'stage_selection',return_value=varied) as resolve, patch.object(cc,'run_selected_recipes',return_value=base/'out') as run:
            self.assertEqual(cc.prepare_stage(base,archive),base/'out')
            qualify.assert_called_once(); probe.assert_called_once()
            restore.assert_called_once_with(archive,base/'root')
            authenticate.assert_called_once_with(restore.return_value,base/'root')
            resolve.assert_called_once_with(capabilities,providers)
            run.assert_called_once_with(base,varied,parent_metadata=restore.return_value)
        with patch.object(c,'_host_jobs',return_value=1),patch.object(c,'construct') as engine,patch.object(c,'verify_native_binutils_structure') as structure,patch.object(c,'verify_native_root') as smoke,patch.object(c,'verify_native_relocation') as relocation,patch.object(h,'publish_cross_chroot',return_value=base/'out') as publish:
            self.assertEqual(c.run_selected_recipes(base,varied,parent_metadata={}),base/'out')
            request = engine.call_args.args[0]
            self.assertIs(request.selection,varied)
            self.assertEqual((request.execution,request.provider,request.destination,request.output),('host','imported','shared-root','archive'))
            structure.assert_called_once_with(base/'root')
            smoke.assert_called_once_with(base/'root',base/'verification',python_version='3.13.99')
            relocation.assert_called_once_with(base/'root',base/'verification',python_version='3.13.99')
            self.assertEqual(next(s.version for s in publish.call_args.args[3] if s.name=='python'),'3.13.99')
        self.assertEqual(archive.read_bytes(),b'fixture')


    def test_native_request_git_provenance(self):
        from build.native_request import load_native_request, resolve_native_request
        from build.resolution import PrerequisiteProvider
        import shutil, subprocess
        repository = Path(self.tmp.name)/'git'; repository.mkdir()
        target = repository/'product/src/build'
        shutil.copytree(BUILD/'packages',target/'packages')
        shutil.copytree(BUILD/'lists',target/'lists')
        stage = target/'bootstrap/distro-buildroot'
        shutil.copytree(BUILD/'bootstrap/distro-buildroot/lists',stage/'lists')
        (stage/'recipes').mkdir()
        for op in self.native_fixture()[0]:
            (stage/'recipes'/op.recipe.name).write_text('#!/usr/bin/env bash\ntrue\n')
        def git(*args):
            return subprocess.check_output(['git','-C',str(repository),*args],stderr=subprocess.STDOUT,text=True).strip()
        git('init'); git('add','.'); git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','fixture')
        rev=git('rev-parse','HEAD')
        request=load_native_request(repository,rev)
        versions={i.name:i.version for i in request.identities}
        imported=tuple(PrerequisiteProvider(n,versions[n],'imported','fixture') for n in ('gcc','make','bash','binutils'))
        selected=resolve_native_request(request,providers=imported)
        self.assertEqual(len(selected.operations),20)
        self.assertEqual(selected.operations[-1].selection.id,'distro-buildroot')
        providers=tuple(PrerequisiteProvider(i.name,i.version,'installed','fixture',i) for i in request.identities)
        ordinary=resolve_native_request(request,providers=providers,package='sed')
        self.assertEqual([o.selection.id for o in ordinary.operations],['sed'])
        with self.assertRaises(SelectionError): resolve_native_request(request,providers=imported,package='sed')
        (stage/'recipes/sed.sh').write_text('#!/usr/bin/env bash\nfalse\n')
        with self.assertRaises(SelectionError): load_native_request(repository,rev)

    def test_imported_source_pin_authority(self):
        from build import native_imported_capabilities as nic
        from unittest.mock import patch
        from copy import deepcopy
        import json
        root=Path(self.tmp.name)/'root'; (root/'usr/bin').mkdir(parents=True)
        archive=Path(self.tmp.name)/'cross-chroot.tar.xz'; archive.write_bytes(b'fixture')
        expected=nic._selected_sources(nic.CROSS_CHROOT_SELECTION)
        metadata={'sources':expected,'artifact':{'sha256':'a'*64}}
        marker=archive.with_name('cross-chroot.json')
        for programs in (*nic._REQUIRED_TOOLS.values(),*nic._ADDITIONAL_TOOLS.values(),('python3.13',)):
            for program in programs:
                exe=root/'usr/bin'/program; exe.write_bytes(b'fixture'); exe.chmod(0o755)
        marker.write_text(json.dumps(metadata))
        with patch.object(nic,'validate_cross_chroot_handoff') as gate:
            evidence=nic.authenticate_cross_chroot_provider(archive,root)
            gate.assert_called_once()
            self.assertEqual(len(evidence.capabilities),4)
            for field,value in [('sha256','b'*64),('version','99.0'),('recipe','wrong.sh')]:
                bad=deepcopy(metadata); bad['sources'][0][field]=value
                marker.write_text(json.dumps(bad))
                with self.assertRaises(SelectionError): nic.authenticate_cross_chroot_provider(archive,root)
            marker.write_text(json.dumps(metadata)); (root/'usr/bin/python3.13').unlink()
            with self.assertRaises(SelectionError): nic.authenticate_cross_chroot_provider(archive,root)


    def test_native_common_lifecycle(self):
        from build.construction import ConstructionRequest, construct
        from build.native_output import NativeOutput
        from build.native_request import NativeRequest, resolve_native_request
        from build.resolution import PrerequisiteProvider
        from unittest.mock import patch, Mock
        from dataclasses import replace
        from types import ModuleType
        import json
        base=Path(self.tmp.name)
        build, root, exchange, repo, publication=(base/n for n in ('build','root','exchange','source-repo','publication'))
        for folder in (build,root,exchange,repo,publication): folder.mkdir()
        cache=build/'sources'; cache.mkdir()
        for name in ('dev','proc','tmp','run','work','install','recipe'): (root/name).mkdir()
        ops,identities,_=self.native_fixture()
        providers=tuple(PrerequisiteProvider(i.name,i.version,'installed','fixture',i) for i in identities)
        request=NativeRequest(ops,self.manifests,identities,'a'*40)
        guard=Mock()
        context=NativeOutput(repo,request.revision,exchange,guard)
        selection=resolve_native_request(request,providers=providers,package='filesystem')
        parameters=ConstructionRequest(selection,build,root,cache,'x86_64-distro-linux-gnu',2,'native','installed','staged','package',context)
        events=[]
        def recipe(work,provider,stage,script,**kw):
            self.assertEqual((work,provider),(build,root))
            self.assertEqual(stage,exchange/'filesystem/payload')
            self.assertTrue((build/'steps/filesystem/source').is_dir())
            (stage/'payload.txt').write_text('fixture')
            events.append('recipe')
        def create(name,location):
            events.append('create'); self.assertEqual(name,'filesystem')
            data=json.loads((location/'selection.json').read_text())
            self.assertEqual(data['identity'],dict(name='filesystem',version='1',architecture='x86_64',revision=1))
            artifact=location/'fixture.tar.xz'; artifact.write_bytes(b'mock artifact'); return artifact
        def verify(artifact):
            events.append('verify'); return json.loads((artifact.parent/'selection.json').read_text())
        package=ModuleType('manage.package'); package.create=Mock(side_effect=create); package.verify=Mock(side_effect=verify)
        repository=ModuleType('manage.repository'); repository.publish=Mock(); repository.verify_repository=Mock(); repository.match_selected_records=Mock()
        manage=ModuleType('manage'); manage.__path__=[]
        with patch.dict(sys.modules,{'manage':manage,'manage.package':package,'manage.repository':repository}), patch('build.construction.verify_recipe') as provenance, patch('build.native_output.run_native_recipe',side_effect=recipe), patch('build.construction.run_recipe') as host:
            completed,=construct(parameters)
            self.assertEqual(completed.artifact,exchange/'filesystem/fixture.tar.xz')
            self.assertEqual(events,['recipe','create','verify'])
            self.assertEqual(guard.call_count,3)
            self.assertEqual(provenance.call_count,2)
            host.assert_not_called(); repository.publish.assert_not_called()
            with self.assertRaises(SelectionError): construct(parameters)
        # Same native execution path, explicit published output and empty payload.
        import shutil
        shutil.rmtree(build/'steps'); shutil.rmtree(exchange); exchange.mkdir()
        events.clear(); guard.reset_mock()
        meta=resolve_native_request(request,providers=providers,package='distro-buildroot')
        def create_meta(name,location):
            events.append('create'); self.assertEqual(name,'distro-buildroot')
            self.assertEqual(list((location/'payload').iterdir()),[])
            artifact=location/'fixture.tar.xz'; artifact.write_bytes(b'mock artifact'); return artifact
        package.create.side_effect=create_meta
        def publish(name,repository_path,location):
            events.append('publish'); self.assertEqual(repository_path,publication)
            return publication/'fixture.tar.xz'
        repository.publish.side_effect=publish
        repository.verify_repository.return_value={'packages':[]}
        with patch.dict(sys.modules,{'manage':manage,'manage.package':package,'manage.repository':repository}), patch('build.construction.verify_recipe'), patch('build.native_output.run_native_recipe',side_effect=lambda *a,**kw:events.append('recipe')):
            result,=construct(replace(parameters,selection=meta,native=replace(context,publication=publication)))
            self.assertEqual(result.artifact,publication/'fixture.tar.xz')
            self.assertEqual(events,['recipe','create','verify','publish'])
            repository.verify_repository.assert_called_once_with(publication)
            wanted=repository.match_selected_records.call_args.args[1]['distro-buildroot']
            self.assertEqual(wanted[2],'empty'); self.assertEqual(len(wanted[1]),19)
            self.assertTrue(repository.match_selected_records.call_args.kwargs['require_all'])

    def test_native_common_fail_closed(self):
        from build.construction import ConstructionRequest, construct
        from build.native_output import NativeOutput
        from build.native_request import NativeRequest, resolve_native_request
        from build.resolution import PrerequisiteProvider
        from unittest.mock import patch, Mock
        from dataclasses import replace
        import shutil
        base=Path(self.tmp.name)
        build,root,exchange,repo=(base/n for n in ('build','root','exchange','source-repo'))
        for folder in (build,root,exchange,repo): folder.mkdir()
        cache=build/'sources'; cache.mkdir()
        for name in ('dev','proc','tmp','run','work','install','recipe'): (root/name).mkdir()
        ops,identities,_=self.native_fixture()
        providers=tuple(PrerequisiteProvider(i.name,i.version,'installed','fixture',i) for i in identities)
        request=NativeRequest(ops,self.manifests,identities,'a'*40)
        selected=resolve_native_request(request,providers=providers,package='filesystem')
        guard=Mock(); context=NativeOutput(repo,request.revision,exchange,guard)
        parameters=ConstructionRequest(selected,build,root,cache,'x86_64-distro-linux-gnu',1,'native','installed','staged','package',context)
        with patch('build.construction.verify_recipe'), patch('build.native_output.run_native_recipe') as recipe, patch('build.construction.manage_output') as output:
            for bad in (replace(parameters,native=None),replace(parameters,provider='fresh'),replace(parameters,destination='shared-root'),replace(parameters,native=replace(context,exchange_root=root)),replace(parameters,native=replace(context,verify_provider=None))):
                with self.assertRaises(SelectionError): construct(bad)
            recipe.assert_not_called(); output.assert_not_called()
            guard.side_effect=SelectionError('provider rejected')
            with self.assertRaisesRegex(RuntimeError,'provider rejected'): construct(parameters)
            recipe.assert_not_called(); output.assert_not_called()
            guard.side_effect=None
            # A required payload cannot be empty.
            with self.assertRaisesRegex(RuntimeError,'payload disagrees'): construct(parameters)
            recipe.assert_called_once(); output.assert_not_called()
            shutil.rmtree(build/'steps'); shutil.rmtree(exchange); exchange.mkdir(); recipe.reset_mock()
            # A native recipe failure must never reach package assembly.
            recipe.side_effect=RuntimeError('recipe failed')
            with self.assertRaisesRegex(RuntimeError,'recipe failed'): construct(parameters)
            output.assert_not_called()
            shutil.rmtree(build/'steps'); shutil.rmtree(exchange); exchange.mkdir()
            # Provider modifications (including additions) fail closed.
            def corrupt(*args,**kwargs): (root/'unexpected').write_text('changed')
            recipe.side_effect=corrupt
            with self.assertRaisesRegex(RuntimeError,'provider changed'): construct(parameters)
            output.assert_not_called()


    def test_native_manage_output_integration(self):
        """Exercise actual Manage output with valid layout and ordinary content."""
        if not (BUILD.parent / 'manage/package.py').is_file():
            self.skipTest('reconstructed fixture lacks the Manage implementation')
        from build.native_output import NativeOutput, manage_output, selection_record
        from build.native_request import NativeRequest, resolve_native_request
        from build.resolution import PrerequisiteProvider
        from manage.package import PackageError, verify
        from manage.layout import DIRECTORIES, LINKS
        from manage.repository import verify_repository
        from unittest.mock import Mock
        from dataclasses import replace
        import os, subprocess
        base = Path(self.tmp.name)
        publication = base / 'publication'; publication.mkdir()
        ops, identities, _ = self.native_fixture()
        providers = tuple(PrerequisiteProvider(i.name, i.version, 'installed', 'fixture', i)
                          for i in identities)
        request = NativeRequest(ops, self.manifests, identities, 'a'*40)
        resolved, = resolve_native_request(request, providers=providers,
                                           package='filesystem').operations
        guard = Mock()
        context = NativeOutput(base, request.revision, base, guard)
        expected = selection_record(resolved)
        # Invalid filesystem payload must not become an authoritative publication.
        bad = base / 'invalid'; (bad / 'payload').mkdir(parents=True)
        (bad / 'payload/fixture.txt').write_bytes(b'fixture')
        with self.assertRaisesRegex(PackageError, 'filesystem package does not own exact selected layout'):
            manage_output(resolved, bad, replace(context, publication=publication))
        self.assertFalse((publication / 'index.json').exists())
        self.assertFalse(any(publication.iterdir()))
        for name, publish in (('unpublished', False), ('published', True)):
            exchange = base / name; payload = exchange / 'payload'
            payload.mkdir(parents=True)
            # Execute the maintained local filesystem recipe against a private
            # temporary destination, not a second copy of the layout policy.
            subprocess.run(['bash', str(resolved.selection.recipe)], check=True,
                           env={**os.environ, 'DISTRO_ROOT_DIR': str(payload)})
            actual = manage_output(resolved, exchange,
                                   replace(context, publication=publication if publish else None))
            self.assertTrue(actual.is_file())
            metadata = verify(actual)
            self.assertEqual(metadata['identity'], expected['identity'])
            self.assertEqual(metadata['relationships'], expected['relationships'])
            paths = {p['path']: p for p in metadata['paths']}
            self.assertEqual(set(paths), set(DIRECTORIES) | set(LINKS))
            for path, mode in DIRECTORIES.items():
                self.assertEqual(paths[path], dict(path=path, type='directory', mode=mode))
            for path, (target, _) in LINKS.items():
                self.assertEqual((paths[path]['type'], paths[path]['target']), ('symlink', target))
            if publish:
                self.assertTrue(actual.is_relative_to(publication))
                records = verify_repository(publication)['packages']
                self.assertEqual(len(records), 1)
                self.assertEqual(records[0]['identity'], expected['identity'])
            else:
                self.assertTrue(actual.is_relative_to(exchange))
                self.assertFalse(any(publication.iterdir()))
        # An ordinary package may share canonical directories, but must own
        # its own payload. This checks publication, not installed closure.
        ordinary, = resolve_native_request(request, providers=providers, package='sed').operations
        exchange = base / 'ordinary'; payload = exchange / 'payload'
        (payload / 'usr/bin').mkdir(parents=True)
        for directory in (payload / 'usr', payload / 'usr/bin'):
            directory.chmod(0o755)
        (payload / 'usr/bin/sed').write_bytes(b'synthetic payload, not executable Sed')
        actual = manage_output(ordinary, exchange, replace(context, publication=publication))
        metadata = verify(actual)
        expected = selection_record(ordinary)
        self.assertEqual(metadata['identity'], expected['identity'])
        self.assertEqual(metadata['relationships'], expected['relationships'])
        self.assertTrue(actual.is_relative_to(publication))
        self.assertEqual({r['identity']['name'] for r in verify_repository(publication)['packages']},
                         {'filesystem', 'sed'})
        self.assertEqual(guard.call_count, 8)


if __name__ == "__main__":
    unittest.main()
