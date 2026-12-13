#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ledat - Len'en 01-04 / DxLib .led archive tool (DXA v6)

Unpacks (and repacks) dat.led from the Len'en series:
    Le01  Evanescent Existence
    Le02  Earthen Miraculous Sword
    Le03  Reactivate Majestical Imperial
    Le04  Brilliant Pagoda or Haze Castle
(DxLib 3.16f "DXA" archive, 64-bit header, 12-byte XOR key.)

Usage:
    python ledat.py info    dat.led
    python ledat.py list    dat.led
    python ledat.py extract dat.led -o out
    python ledat.py pack    out -o dat_new.led
"""
import argparse
import os
import struct
import sys

__version__ = '1.1.0'

DXA_MAGIC = 0x5844          # 'DX'
DXA_VERSION = 0x0006
HEAD_SIZE = 48              # sizeof(DXARC_HEAD) ver 6
FILEHEAD_SIZE = 64          # sizeof(DXARC_FILEHEAD) ver 6
DIR_SIZE = 32               # sizeof(DXARC_DIRECTORY) ver 6
NONE = 0xFFFFFFFFFFFFFFFF   # "not compressed" marker
FILE_ATTRIBUTE_DIRECTORY = 0x10
CHARCODE_SHIFTJIS = 932

# Key shared by Len'en 01-04.  DxLib's DXA_KeyCreate() copies the game's key
# string straight into a 12-byte buffer; this is that buffer.
DEFAULT_KEY = bytes.fromhex('b496f9e992cdb2d2a31a40be')


class LedError(Exception):
    pass


def xor_key(buf, key, pos=0):
    """XOR buf with the repeating key, starting at key offset pos % len(key)."""
    if not buf:
        return b''
    off = pos % len(key)
    kk = (key * (len(buf) // len(key) + 2))[off:off + len(buf)]
    return bytes(a ^ b for a, b in zip(buf, kk))


def lz_decode(src):
    """Port of DxLib 3.16f DXA_Decode() (LZ77 variant with 9-byte header)."""
    if len(src) < 9:
        raise LedError('compressed block too small')
    destsize, total, keycode = struct.unpack_from('<IIB', src, 0)
    srcsize = total - 9
    sp = 9
    n = len(src)
    out = bytearray()
    while srcsize > 0 and sp < n:
        b = src[sp]
        if b != keycode:
            out.append(b)
            sp += 1
            srcsize -= 1
            continue
        if sp + 1 >= n:
            break
        if src[sp + 1] == keycode:
            out.append(keycode)
            sp += 2
            srcsize -= 2
            continue
        code = src[sp + 1]
        if code > keycode:
            code -= 1
        sp += 2
        srcsize -= 2
        conbo = code >> 3
        if code & 4:
            if sp >= n:
                break
            conbo |= src[sp] << 5
            sp += 1
            srcsize -= 1
        conbo += 4
        indexsize = code & 3
        if indexsize == 0:
            index = src[sp]; sp += 1; srcsize -= 1
        elif indexsize == 1:
            index = src[sp] | (src[sp + 1] << 8); sp += 2; srcsize -= 2
        elif indexsize == 2:
            index = src[sp] | (src[sp + 1] << 8) | (src[sp + 2] << 16); sp += 3; srcsize -= 3
        else:
            raise LedError('bad index size 3')
        index += 1
        if index > len(out):
            raise LedError('bad back-reference')
        remain = conbo
        while remain > 0:
            take = index if index < remain else remain
            out += out[-index:][:take]
            remain -= take
    if len(out) != destsize:
        raise LedError('decoded %d bytes, expected %d' % (len(out), destsize))
    return bytes(out)


class Archive(object):
    def __init__(self, path, key=DEFAULT_KEY):
        self.path = path
        self.key = key
        with open(path, 'rb') as f:
            self.data = f.read()
        if len(self.data) < HEAD_SIZE:
            raise LedError('file too small')
        head = xor_key(self.data[:HEAD_SIZE], key, 0)
        self.magic, self.version, self.head_size = struct.unpack_from('<HHI', head, 0)
        if self.magic != DXA_MAGIC:
            raise LedError(
                'not a DXA archive (id=%04x). Wrong key, or a demo/save .led '
                '(those use different formats)' % self.magic)
        (self.data_start, self.name_table, self.file_table,
         self.dir_table, self.char_code) = struct.unpack_from('<QQQQQ', head, 8)
        if self.version < 6:
            raise LedError('only DXA v6 is supported (version=%d)' % self.version)
        if self.name_table + self.head_size > len(self.data):
            raise LedError('table region out of range (truncated file?)')
        self.tables = xor_key(
            self.data[self.name_table:self.name_table + self.head_size], key, 0)
        self.entries = []       # (path, data_offset, size, press_size)
        self.dirs = []
        self._walk(self.dir_table, '')

    # ---- reading -------------------------------------------------------
    def _name_at(self, off):
        if off + 4 > len(self.tables):
            raise LedError('name offset out of range')
        length, _parity = struct.unpack_from('<HH', self.tables, off)
        start = off + 4 + length * 4          # 2nd copy keeps original case
        raw = self.tables[start:start + length * 4]
        return raw.split(b'\x00')[0].decode('cp932', 'replace')

    def _walk(self, dir_off, path):
        if dir_off + DIR_SIZE > len(self.tables):
            raise LedError('directory offset out of range')
        _addr, _parent, count, head_addr = struct.unpack_from('<QQQQ', self.tables, dir_off)
        self.dirs.append(path or '/')
        for i in range(count):
            fo = self.file_table + head_addr + i * FILEHEAD_SIZE
            if fo + FILEHEAD_SIZE > len(self.tables):
                raise LedError('file head out of range')
            name_addr, attrib, _c, _a, _w, data_addr, size, press = \
                struct.unpack_from('<QQQQQQQQ', self.tables, fo)
            name = self._name_at(name_addr)
            if attrib & FILE_ATTRIBUTE_DIRECTORY:
                self._walk(self.dir_table + data_addr, path + name + '/')
            else:
                self.entries.append((path + name, data_addr, size, press))

    def read(self, entry):
        name, addr, size, press = entry
        start = self.data_start + addr
        if press == NONE:
            raw = self.data[start:start + size]
            if len(raw) != size:
                raise LedError('%s: truncated data' % name)
            return xor_key(raw, self.key, size)
        raw = self.data[start:start + press]
        if len(raw) != press:
            raise LedError('%s: truncated data' % name)
        return lz_decode(xor_key(raw, self.key, size))

    # ---- commands ------------------------------------------------------
    def info(self):
        total = sum(e[2] for e in self.entries)
        stored = sum(e[2] if e[3] == NONE else e[3] for e in self.entries)
        print('archive      : %s' % self.path)
        print('format       : DXA v%d (DxLib 3.16f)' % self.version)
        print('file size    : %d bytes' % len(self.data))
        print('data start   : %d' % self.data_start)
        print('table start  : %d' % self.name_table)
        print('table size   : %d' % self.head_size)
        print('code page    : %d' % self.char_code)
        print('directories  : %d' % len(self.dirs))
        print('files        : %d' % len(self.entries))
        print('raw size     : %d bytes' % total)
        print('stored size  : %d bytes' % stored)

    def list(self):
        for name, addr, size, press in self.entries:
            kind = 'store' if press == NONE else 'lz   '
            print('%s %10d %s' % (kind, size, name))

    def extract(self, dest):
        for name, addr, size, press in self.entries:
            parts = name.split('/')
            if any(p in ('', '.', '..') for p in parts):
                raise LedError('unsafe path in archive: %r' % name)
            out = os.path.join(dest, *parts)
            parent = os.path.dirname(out)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(out, 'wb') as f:
                f.write(self.read((name, addr, size, press)))
        print('extracted %d files to %s' % (len(self.entries), dest))


# ---- packing -----------------------------------------------------------
def encode_name(name):
    raw = name.encode('cp932')
    up = ''.join(chr(ord(c) - 32) if 'a' <= c <= 'z' else c for c in name).encode('cp932')
    padded = 0 if not raw else ((len(raw) + 1) + 3) // 4 * 4
    parity = sum(up) & 0xFFFF
    return struct.pack('<HH', padded // 4, parity) + up.ljust(padded, b'\0') + raw.ljust(padded, b'\0')


def collect(root):
    """Return (dirs, files): dirs is a list of relative paths ('', 'a', 'a/b'),
    files is a list of (relpath, diskpath)."""
    dirs = ['']
    files = []
    for cur, dirnames, filenames in os.walk(root):
        dirnames.sort(key=str.lower)
        rel = os.path.relpath(cur, root)
        rel = '' if rel == '.' else rel.replace(os.sep, '/')
        if rel:
            dirs.append(rel)
        for fn in sorted(filenames, key=str.lower):
            files.append(((rel + '/' + fn) if rel else fn, os.path.join(cur, fn)))
    # make sure every directory's parent exists in the list
    dirs = sorted(set(dirs), key=lambda p: (p.count('/'), p.lower()))
    return dirs, files


def pack(root, out_path, key=DEFAULT_KEY):
    dirs, files = collect(root)
    dir_index = {d: i for i, d in enumerate(dirs)}
    file_disk = dict(files)
    file_size = {rel: os.path.getsize(disk) for rel, disk in files}

    # name table: root's own head uses the empty name at offset 0
    name_blob = bytearray(encode_name(''))
    name_addr = {}

    # file heads: index 0 = root directory head, then children blocks
    children = {d: [] for d in dirs}
    for rel, _ in files:
        parent = rel.rsplit('/', 1)[0] if '/' in rel else ''
        children[parent].append(('f', rel))
    for d in dirs:
        if d:
            parent = d.rsplit('/', 1)[0] if '/' in d else ''
            children[parent].append(('d', d))
    for d in dirs:
        children[d].sort(key=lambda t: t[1].lower())

    # assign file-head offsets
    fh_offset = {}
    fh_list = []
    next_off = 0
    fh_offset[''] = 0
    fh_list.append(('d', ''))          # root head
    next_off = FILEHEAD_SIZE
    for d in dirs:
        block = []
        for kind, rel in children[d]:
            fh_offset[rel] = next_off
            fh_list.append((kind, rel))
            block.append(rel)
            next_off += FILEHEAD_SIZE
        children[d] = block

    # data offsets
    data_off = {}
    total = 0
    for kind, rel in fh_list:
        if kind == 'f':
            data_off[rel] = total
            total += file_size[rel]

    # build file table + names
    file_blob = bytearray()
    for kind, rel in fh_list:
        if rel == '':
            na = 0
            attrib = FILE_ATTRIBUTE_DIRECTORY
            daddr = 0
            size = 0
            press = NONE
        else:
            base = rel.rsplit('/', 1)[-1]
            if base not in name_addr:
                name_addr[base] = len(name_blob)
                name_blob += encode_name(base)
            na = name_addr[base]
            if kind == 'd':
                attrib = FILE_ATTRIBUTE_DIRECTORY
                daddr = dir_index[rel] * DIR_SIZE
                size = 0
                press = NONE
            else:
                attrib = 0
                daddr = data_off[rel]
                size = file_size[rel]
                press = NONE
        file_blob += struct.pack('<QQQQQQQQ', na, attrib, 0, 0, 0, daddr, size, press)

    # directory table
    dir_blob = bytearray()
    for d in dirs:
        parent = NONE if d == '' else fh_offset[d.rsplit('/', 1)[0] if '/' in d else '']
        block = children[d]
        fh_addr = fh_offset[block[0]] if block else 0
        dir_blob += struct.pack('<QQQQ', fh_offset[d], parent, len(block), fh_addr)

    tables = bytes(name_blob + file_blob + dir_blob)
    if len(tables) != len(name_blob) + len(file_blob) + len(dir_blob):
        raise LedError('internal table size mismatch')

    header = struct.pack(
        '<HHIQQQQQ', DXA_MAGIC, DXA_VERSION, len(tables),
        HEAD_SIZE, HEAD_SIZE + total, len(name_blob),
        len(name_blob) + len(file_blob), CHARCODE_SHIFTJIS)
    assert len(header) == HEAD_SIZE

    with open(out_path, 'wb') as f:
        f.write(xor_key(header, key, 0))
        written = 0
        for kind, rel in fh_list:
            if kind != 'f':
                continue
            disk = file_disk[rel]
            with open(disk, 'rb') as fh:
                blob = fh.read()
            f.write(xor_key(blob, key, len(blob)))
            written += len(blob)
        if written != total:
            raise LedError('internal size mismatch')
        f.write(xor_key(tables, key, 0))
    print('packed %d files (%d bytes) -> %s' % (len(files), total, out_path))


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog='ledat',
        description="Len'en 01-04 .led (DxLib DXA v6) archive tool")
    ap.add_argument('--version', action='version', version='%(prog)s ' + __version__)
    sub = ap.add_subparsers(dest='cmd')

    for name in ('info', 'list', 'extract'):
        p = sub.add_parser(name)
        p.add_argument('archive')
        p.add_argument('--key', default=None,
                       help='12-byte XOR key, hex (default: the key shared by Le01-Le04)')
        if name == 'extract':
            p.add_argument('-o', '--out', default='extracted')

    p = sub.add_parser('pack')
    p.add_argument('directory')
    p.add_argument('-o', '--out', required=True)
    p.add_argument('--key', default=None,
                   help='12-byte XOR key, hex (default: the key shared by Le01-Le04)')

    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 0
    try:
        key = bytes.fromhex(args.key) if args.key else DEFAULT_KEY
    except ValueError:
        ap.error('--key must be hex')
    if len(key) != 12:
        ap.error('--key must be 12 bytes (24 hex digits)')

    if args.cmd == 'pack':
        pack(args.directory, args.out, key)
        return 0

    arc = Archive(args.archive, key)
    if args.cmd == 'info':
        arc.info()
    elif args.cmd == 'list':
        arc.list()
    elif args.cmd == 'extract':
        arc.extract(args.out)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except LedError as e:
        print('ledat: error: %s' % e, file=sys.stderr)
        sys.exit(1)
    except OSError as e:
        print('ledat: error: %s' % e, file=sys.stderr)
        sys.exit(1)
