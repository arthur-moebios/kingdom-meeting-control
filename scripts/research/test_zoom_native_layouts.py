"""Offline profile tests: no Zoom process is opened and Frida is never imported."""
import importlib.util
import pathlib
import re
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('layouts_under_test', HERE / 'zoom-native-layouts.py')
layouts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layouts)


def shape(value):
    if isinstance(value, dict):
        return {key: shape(item) for key, item in value.items()}
    return [len(value)] if isinstance(value, list) else type(value)


class LayoutTests(unittest.TestCase):
    def test_unknown_build_is_refused_and_names_the_supported_versions(self):
        with self.assertRaisesRegex(RuntimeError, r'não suportada.*7\.1\.9\.48550.*7\.2\.5\.51704'):
            layouts.select('0' * 64)

    def test_each_build_selects_only_its_own_profile(self):
        hashes = [profile['modules'][layouts.BRIDGE] for profile in layouts.PROFILES]
        self.assertEqual(len(hashes), len(set(hashes)))
        for profile, digest in zip(layouts.PROFILES, hashes):
            self.assertIs(layouts.select(digest), profile)

    def test_profiles_have_the_same_complete_numeric_fields(self):
        first = layouts.PROFILES[0]
        for profile in layouts.PROFILES:
            for section in ('bridge', 'user', 'polls'):
                self.assertEqual(shape(profile[section]), shape(first[section]), (profile['zoomVersion'], section))
            self.assertIn(profile['stringModule'].lower(), profile['modules'])
            for digest in profile['modules'].values():
                self.assertRegex(digest, re.compile(r'^[0-9a-f]{64}$'))

    def test_unmapped_module_is_refused(self):
        current = layouts.select('1b4764f219d7f511aa8537c08527f8d1cf9e7b9dc03711d91b562bfac0a47fd9')
        self.assertEqual(current['stringModule'], 'CmmBase.dll')
        with self.assertRaisesRegex(RuntimeError, 'not mapped'):
            layouts.expected_hash(current, 'Cmmlib.dll')

    def test_catalog_keeps_semantics_and_replaces_every_address(self):
        old, new = (layouts.control_catalog(profile) for profile in layouts.PROFILES[:2])
        for name, command in new['commands'].items():
            before = old['commands'][name]
            for field in ('helper', 'args', 'role', 'returnType', 'mutates'):
                self.assertEqual(command[field], before[field], (name, field))
            self.assertIsInstance(command['rva'], int)
            self.assertNotEqual(command['rva'], before['rva'], name)
        self.assertEqual(new['bridgeSha256'], layouts.PROFILES[1]['modules'][layouts.BRIDGE])
        self.assertEqual(new['meetingVtableRvas'], layouts.PROFILES[1]['bridge']['meetingVtables'])


if __name__ == '__main__':
    unittest.main()
