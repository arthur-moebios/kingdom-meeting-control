"""Version profiles for the native Zoom client, selected by exact DLL hash.

A Zoom update changes addresses and object layouts. Each supported build has its
own profile in zoom-native-layouts.json; an unknown build is always refused, so
no address from one version is ever used inside another.
"""
import copy
import hashlib
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
BRIDGE = 'zoom_meeting_bridge.dll'


def _numbers(value):
    if isinstance(value, dict):
        return {key: _numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_numbers(item) for item in value]
    return int(value, 16) if isinstance(value, str) and value.startswith('0x') else value


PROFILES = [_numbers(profile) for profile in
            json.loads((HERE / 'zoom-native-layouts.json').read_text(encoding='utf-8'))['profiles']]


def select(bridge_sha256):
    for profile in PROFILES:
        if profile['modules'][BRIDGE] == bridge_sha256:
            return profile
    supported = ', '.join(profile['zoomVersion'] for profile in PROFILES)
    raise RuntimeError('Versão do Zoom não suportada por este Kingdom Meeting Control '
                       f'({BRIDGE} {bridge_sha256[:12]}). Versões suportadas: {supported}.')


def file_hash(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def expected_hash(profile, name):
    try:
        return profile['modules'][name.lower()]
    except KeyError:
        raise RuntimeError(f'{name} is not mapped for Zoom {profile["zoomVersion"]}; native operation refused') from None


def control_catalog(profile):
    """Command semantics come from the shared catalog; addresses from the profile."""
    catalog = json.loads((HERE / 'zoom-native-controls.json').read_text(encoding='utf-8'))
    override = profile.get('controls')
    if override is None:
        if catalog['bridgeSha256'] != profile['modules'][BRIDGE]:
            raise RuntimeError('Control catalog does not match this Zoom version')
        return catalog
    if set(override['commands']) != set(catalog['commands']) or set(override['helpers']) != set(catalog['helpers']):
        raise RuntimeError('Incomplete control mapping for this Zoom version')
    catalog['zoomVersion'] = profile['zoomVersion']
    catalog['bridgeSha256'] = profile['modules'][BRIDGE]
    catalog['meetingVtableRvas'] = profile['bridge']['meetingVtables']
    catalog['helpers'] = copy.deepcopy(override['helpers'])
    for name, address in override['commands'].items():
        catalog['commands'][name].update(address)
    return catalog
