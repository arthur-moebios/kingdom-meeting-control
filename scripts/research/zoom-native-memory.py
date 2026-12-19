"""Bounded ReadProcessMemory inspection; no injection, remote calls or writes."""
import ctypes as C
import ctypes.wintypes as W
import hashlib
import pathlib
import struct
import importlib.util

_spec = importlib.util.spec_from_file_location('zoom_native_layouts', pathlib.Path(__file__).with_name('zoom-native-layouts.py'))
layouts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(layouts)


class ModuleEntry(C.Structure):
    _fields_ = [('dwSize', W.DWORD), ('th32ModuleID', W.DWORD), ('th32ProcessID', W.DWORD),
                ('GlblcntUsage', W.DWORD), ('ProccntUsage', W.DWORD),
                ('modBaseAddr', C.c_void_p), ('modBaseSize', W.DWORD), ('hModule', W.HMODULE),
                ('szModule', W.WCHAR * 256), ('szExePath', W.WCHAR * 260)]


class ProcessReader:
    def __init__(self, pid):
        self.pid = pid
        self.verified = {}
        self._profile = None
        self.kernel = C.WinDLL('kernel32', use_last_error=True)
        self.kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        self.kernel.OpenProcess.restype = W.HANDLE
        self.kernel.CloseHandle.argtypes = [W.HANDLE]
        self.kernel.GetExitCodeProcess.argtypes = [W.HANDLE, C.POINTER(W.DWORD)]
        self.kernel.GetExitCodeProcess.restype = W.BOOL
        self.kernel.ReadProcessMemory.argtypes = [W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)]
        self.kernel.ReadProcessMemory.restype = W.BOOL
        self.kernel.CreateToolhelp32Snapshot.argtypes = [W.DWORD, W.DWORD]
        self.kernel.CreateToolhelp32Snapshot.restype = W.HANDLE
        self.kernel.Module32FirstW.argtypes = [W.HANDLE, C.POINTER(ModuleEntry)]
        self.kernel.Module32NextW.argtypes = [W.HANDLE, C.POINTER(ModuleEntry)]
        # No PROCESS_VM_WRITE, VM_OPERATION, CREATE_THREAD or SUSPEND_RESUME.
        self.handle = self.kernel.OpenProcess(0x1010, False, pid)
        if not self.handle:
            raise C.WinError(C.get_last_error())
        try:
            self.modules = self._modules()
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None

    def is_alive(self):
        code = W.DWORD()
        return bool(self.handle and self.kernel.GetExitCodeProcess(self.handle, C.byref(code)) and code.value == 259)

    def _modules(self):
        snapshot = self.kernel.CreateToolhelp32Snapshot(0x18, self.pid)
        if snapshot == C.c_void_p(-1).value:
            raise C.WinError(C.get_last_error())
        try:
            entry = ModuleEntry()
            entry.dwSize = C.sizeof(entry)
            modules = []
            ok = self.kernel.Module32FirstW(snapshot, C.byref(entry))
            while ok:
                modules.append({'name': entry.szModule, 'path': entry.szExePath,
                                'base': entry.modBaseAddr, 'size': entry.modBaseSize})
                ok = self.kernel.Module32NextW(snapshot, C.byref(entry))
            return modules
        finally:
            self.kernel.CloseHandle(snapshot)

    def read(self, address, size):
        if not self.handle or type(address) is not int or address < 0x10000 or not 0 < size <= 1024 * 1024:
            raise ValueError('Invalid or excessive memory read')
        buffer = C.create_string_buffer(size)
        actual = C.c_size_t()
        if not self.kernel.ReadProcessMemory(self.handle, address, buffer, size, C.byref(actual)) or actual.value != size:
            raise C.WinError(C.get_last_error())
        return buffer.raw

    def ptr(self, address):
        return struct.unpack('<Q', self.read(address, 8))[0]

    def u32(self, address):
        return struct.unpack('<I', self.read(address, 4))[0]

    def module(self, name, sha256=None):
        found = [m for m in self.modules if m['name'].lower() == name.lower()]
        if len(found) != 1:
            raise RuntimeError('Expected one loaded module: ' + name)
        result = found[0]
        if sha256 and self.verified.get(name.lower()) != sha256:
            if hashlib.sha256(pathlib.Path(result['path']).read_bytes()).hexdigest() != sha256:
                raise RuntimeError('Unverified module version: ' + name)
            self.verified[name.lower()] = sha256
        return result

    @property
    def profile(self):
        """Layout of the running Zoom build; raises when the build is unknown."""
        if self._profile is None:
            self._profile = layouts.select(layouts.file_hash(self.module(layouts.BRIDGE)['path']))
        return self._profile

    def pinned(self, name):
        return self.module(name, layouts.expected_hash(self.profile, name))

    def locate(self, address):
        module = next((m for m in self.modules if m['base'] <= address < m['base'] + m['size']), None)
        return {'module': module['name'], 'rva': hex(address - module['base'])} if module else None

    def cstring(self, address):
        # c_str@CStringT<wchar_t> (Cmmlib 7.1.9 RVA 0x5e60; CmmBase 7.2.5 RVA 0x25d30):
        # lea rax,[rcx+8]; cmp qword [rax+0x18],8; jb inline; mov rax,[rax].
        # Supplementary PE instruction evidence, not a remote function call.
        header = self.read(address, 40)
        length, capacity = struct.unpack_from('<QQ', header, 24)
        if length > 1024 or capacity < length or capacity > 1024 * 1024:
            raise ValueError('Invalid or excessive CString bounds')
        data = address + 8 if capacity < 8 else struct.unpack_from('<Q', header, 8)[0]
        raw = self.read(data, (length + 1) * 2)
        if raw[-2:] != b'\0\0' or self.read(address, 40) != header:
            raise ValueError('CString changed while reading')
        return raw[:-2].decode('utf-16le')


def raw_user_fields(reader, layout):
    video = reader.pinned('zVideoApp.dll')
    reader.pinned(reader.profile['stringModule'])
    user = reader.profile['user']
    vector = reader.read(layout['users'] + 0x18, 24)
    begin, end, capacity = struct.unpack('<QQQ', vector)
    if end < begin or capacity < end or (end - begin) % 8 or (capacity - begin) % 8 or capacity - begin > 4096 * 8:
        raise ValueError('Invalid or excessive user vector')
    pointers = reader.read(begin, end - begin) if end != begin else b''
    users = []
    for (person,) in struct.iter_unpack('<Q', pointers):
        if reader.ptr(person) != video['base'] + user['vtable']:
            raise ValueError('Unexpected user object vtable')
        fields = {name: reader.u32(person + user[name])
                  for name in ('id', 'audioType', 'audioState', 'host', 'cohost', 'flags', 'hand', 'waiting')}
        if fields['id'] == 0:
            raise ValueError('Invalid zero participant ID')
        fields['stringCandidates'] = {name: reader.cstring(person + user[name]) for name in ('name', 'nameOverride')}
        fields['displayGuardMethod'] = reader.locate(reader.ptr(reader.ptr(person) + user['displayGuardSlot']))
        users.append(fields)
    if reader.read(layout['users'] + 0x18, 24) != vector or (end != begin and reader.read(begin, end - begin) != pointers):
        raise ValueError('User vector changed while reading')
    return users


def participant_snapshot(reader):
    layout = bridge_layout(reader)
    raw = raw_user_fields(reader, layout)
    participants, waiting = [], []
    for item in raw:
        # Bridge GetDisplayNameByNodeID -> CmmUser virtual +0xd0. The native
        # getter chooses the override name, then the base name, unless hidden.
        hidden = bool(item['flags'] & (1 << 22))
        name = '' if hidden else item['stringCandidates']['nameOverride'] or item['stringCandidates']['name']
        muted = {0: False, 1: True}.get(item['audioState'])
        person = {'id': str(item['id']), 'displayName': name,
                  'handRaised': {0: False, 1: True}.get(item['hand']),
                  'isHost': {0: False, 1: True}.get(item['host']),
                  'isCoHost': {0: False, 1: True}.get(item['cohost']),
                  'isMuted': muted, 'audioTypeRaw': item['audioType'],
                  'audioStateRaw': item['audioState']}
        (waiting if item['waiting'] == 1 else participants).append(person)
    after = bridge_layout(reader)
    if any(layout[key] != after[key] for key in ('root', 'meeting', 'info', 'data', 'users')):
        raise ValueError('Meeting context changed while reading')
    return {'source': 'zoom-native-passive-memory', 'pid': reader.pid, 'zoomVersion': reader.profile['zoomVersion'],
            'sessionToken': str(layout['meeting']) + ':' + str(layout['info']),
            'meetingId': None, 'participants': participants, 'waitingRoom': waiting,
            'partial': False, 'mutationsExecuted': 0,
            'limitations': ['Meeting ID is not yet decoded; session identity uses context pointers.',
                            'Hand order is detection time, not server time.',
                            'Live hands/roles/mute changes still require a controlled test.']}


def poll_layout(reader):
    polls = reader.profile['polls']
    expected = lambda rva: {'module': 'zVideoApp.dll', 'rva': hex(rva)}
    ui = reader.pinned('zVideoUI.dll')
    root = reader.ptr(ui['base'] + polls['uiRoot'])
    instance = reader.ptr(root + polls['uiInstance'])
    method = reader.locate(reader.ptr(reader.ptr(instance) + 0x20))
    if method != expected(polls['instanceGetter']):
        raise ValueError('Unexpected conference holder getter')
    holder = reader.ptr(instance + 0x70)
    if reader.locate(reader.ptr(reader.ptr(holder) + 0x10)) != expected(polls['holderGetter']):
        raise ValueError('Unexpected active conference resolver')
    video = reader.pinned('zVideoApp.dll')
    manager = reader.ptr(video['base'] + polls['manager'])
    conference = reader.ptr(manager + polls['conference'])
    interface = conference + polls['conferenceInterface']
    if reader.locate(reader.ptr(reader.ptr(interface))) != expected(polls['conferenceGetter']):
        raise ValueError('Unexpected conference API interface')
    api = conference + polls['api']
    if reader.locate(reader.ptr(reader.ptr(api) + 0x98)) != expected(polls['apiGetter']):
        raise ValueError('Unexpected poll API getter')
    component = reader.ptr(api - 8)
    plugin = reader.pinned('zVideoAppPlugin.dll')
    if reader.ptr(component) != plugin['base'] + polls['component']:
        raise ValueError('Unexpected poll component interface')
    begin, end = reader.ptr(component + 0x40), reader.ptr(component + 0x48)
    if end < begin or end - begin > 128 * 8 or (end - begin) % 8:
        raise ValueError('Invalid poll vector bounds')
    objects = []
    for at in range(begin, end, 8):
        poll = reader.ptr(at)
        table = reader.ptr(poll)
        objects.append({'address': poll, 'vtable': reader.locate(table),
                        'methods': {hex(slot): reader.locate(reader.ptr(table + slot)) for slot in range(0, 0x140, 8)}})
    return {'conference': conference, 'component': component,
            'vtable': reader.locate(reader.ptr(component)),
            'vector': [reader.ptr(component + offset) for offset in (0x40, 0x48, 0x50)], 'pollObjects': objects,
            'backendMethods': {hex(slot): reader.locate(reader.ptr(reader.ptr(reader.ptr(component + 0x20)) + slot))
                               for slot in (0x28, 0x30, 0x38)}}


def pointer_vector(reader, address, limit):
    header = reader.read(address, 24)
    begin, end, capacity = struct.unpack('<QQQ', header)
    if end < begin or capacity < end or capacity - begin > limit * 8 or (end - begin) % 8 or (capacity - begin) % 8:
        raise ValueError('Invalid bounded vector')
    raw = reader.read(begin, end - begin) if begin != end else b''
    return [v[0] for v in struct.iter_unpack('<Q', raw)], (address, header, begin, raw)


def verify_vector(reader, guard):
    address, header, begin, raw = guard
    if reader.read(address, 24) != header or (raw and reader.read(begin, len(raw)) != raw):
        raise ValueError('Vector changed while reading')


def poll_snapshot(reader):
    layout = poll_layout(reader)
    web = reader.pinned('zWebService.dll')
    types = reader.profile['polls']
    documents, doc_guard = pointer_vector(reader, layout['component'] + 0x40, 128)
    polls = []
    for document in documents:
        if reader.ptr(document) != web['base'] + types['document']:
            raise ValueError('Unexpected poll document type')
        poll = {'id': reader.cstring(document + 8), 'name': reader.cstring(document + 0x30),
                'rawCounters': {hex(o): reader.u32(document + o) for o in (0x58, 0x5c, 0x80, 0x8c, 0x90, 0x94, 0x98, 0x9c, 0xa0, 0xa4, 0xb8, 0xbc)},
                'questions': []}
        questions, question_guard = pointer_vector(reader, document + 0x60, 128)
        for question in questions:
            if reader.ptr(question) != web['base'] + types['question']:
                raise ValueError('Unexpected poll question type')
            q = {'id': reader.cstring(question + 8), 'text': reader.cstring(question + 0x30),
                 'rawCounters': {hex(o): reader.u32(question + o) for o in (0x98, 0x9c, 0xf0, 0xf4, 0xf8, 0x118, 0x11c)},
                 'options': []}
            options, option_guard = pointer_vector(reader, question + 0x80, 256)
            for option in options:
                if reader.ptr(option) != web['base'] + types['option']:
                    raise ValueError('Unexpected poll option type')
                q['options'].append({'id': reader.cstring(option + 8), 'label': reader.cstring(option + 0x30),
                                     'rawCounters': {hex(o): reader.u32(option + o) for o in (0x58, 0x5c, 0xd8)}})
            verify_vector(reader, option_guard)
            poll['questions'].append(q)
        verify_vector(reader, question_guard)
        polls.append(poll)
    verify_vector(reader, doc_guard)
    spec = importlib.util.spec_from_file_location('native_poll_normalizer', pathlib.Path(__file__).with_name('zoom-native-read-model.py'))
    model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model)
    normalized = model.normalize_poll_results(polls)
    return {'source': 'zoom-native-passive-memory', 'items': polls,
            'partial': any(result['partial'] for result in normalized), 'rawModelPartial': False,
            'normalizedResults': normalized,
            'limitations': ['Eligible voter count and additional question types remain pending.']}


def bridge_layout(reader):
    bridge = reader.pinned(layouts.BRIDGE)
    layout = reader.profile['bridge']
    base = bridge['base']
    root = reader.ptr(base + layout['root'])
    if reader.ptr(root + 8) != base + layout['managerVtable']:
        raise RuntimeError('Unexpected active meeting manager')
    # Emulate only the observed reads of GetActiveMeeting and its resolver.
    choices = [reader.ptr(root + offset) for offset in layout['meetingChoices']]
    meeting = next((value for value in choices if value), root + layout['meetingDefault'])
    if reader.ptr(meeting) not in [base + table for table in layout['meetingVtables']]:
        raise RuntimeError('Unexpected meeting interface; no fallback scan: ' + str(reader.locate(reader.ptr(meeting))))
    info = reader.ptr(meeting + layout['infoOffset'])
    if reader.ptr(info) != base + layout['infoVtable']:
        raise RuntimeError('Unexpected meeting info interface')
    data = reader.ptr(info - 8)
    users = reader.ptr(data + layout['dataUsers'])
    table = reader.ptr(users)
    if reader.ptr(base + layout['root']) != root:
        raise RuntimeError('Meeting manager changed during read')
    return {'root': root, 'meeting': meeting, 'info': info, 'data': data, 'users': users,
            'userListVtable': reader.locate(table),
            'userListMethods': {hex(slot): reader.locate(reader.ptr(table + slot))
                                for slot in (0x10, 0x18, 0x28, 0x40)}}


if __name__ == '__main__':
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--raw-users', action='store_true')
    parser.add_argument('--participants', action='store_true')
    parser.add_argument('--poll-layout', action='store_true')
    parser.add_argument('--polls', action='store_true')
    parser.add_argument('--output', type=pathlib.Path)
    args = parser.parse_args()
    with ProcessReader(args.pid) as reader:
        layout = bridge_layout(reader)
        result = poll_snapshot(reader) if args.polls else poll_layout(reader) if args.poll_layout else participant_snapshot(reader) if args.participants else raw_user_fields(reader, layout) if args.raw_users else layout
        if args.output:
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps({'output': str(args.output), 'rows': len(result) if isinstance(result, list) else len(result.get('participants', []))}))
        else:
            print(json.dumps(result))
