#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Round-trip tests for ledat.  Run with:  python -m unittest discover -s tests"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ledat  # noqa: E402


class TestHelpers(unittest.TestCase):
    def test_xor_roundtrip(self):
        key = ledat.DEFAULT_KEY
        data = bytes(range(256)) * 3
        self.assertEqual(ledat.xor_key(ledat.xor_key(data, key, 37), key, 37), data)

    def test_xor_phase(self):
        key = b'0123456789ab'
        data = b'\x00' * 24
        self.assertEqual(ledat.xor_key(data, key, 12), key * 2)
        self.assertEqual(ledat.xor_key(data, key, 5), key[5:] + key[:5] + key[5:] + key[:5])

    def test_name_encoding(self):
        raw = ledat.encode_name('00.ogg')
        length, parity = ledat.struct.unpack_from('<HH', raw, 0)
        self.assertEqual(length, 2)
        self.assertEqual(parity, sum(b'00.OGG') & 0xFFFF)
        self.assertEqual(len(raw), 4 + length * 8)

    def test_name_empty(self):
        self.assertEqual(ledat.encode_name(''), b'\x00\x00\x00\x00')


class TestRoundTrip(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ledat_test_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_pack_extract(self):
        src = os.path.join(self.tmp, 'src')
        os.makedirs(os.path.join(src, 'sub', 'deeper'))
        payloads = {
            'a.txt': b'hello',
            'sub/b.bin': bytes(range(256)) * 4,
            'sub/deeper/c.dat': b'\x00' * 1000,
            'empty.bin': b'',
        }
        for rel, data in payloads.items():
            path = os.path.join(src, *rel.split('/'))
            with open(path, 'wb') as f:
                f.write(data)

        arc_path = os.path.join(self.tmp, 'test.led')
        ledat.pack(src, arc_path)

        arc = ledat.Archive(arc_path)
        self.assertEqual(sorted(p for p, _, _, _ in arc.entries), sorted(payloads))
        self.assertEqual(arc.version, 6)

        dst = os.path.join(self.tmp, 'dst')
        arc.extract(dst)
        for rel, data in payloads.items():
            with open(os.path.join(dst, *rel.split('/')), 'rb') as f:
                self.assertEqual(f.read(), data, rel)

    def test_reject_non_dxa(self):
        path = os.path.join(self.tmp, 'x.led')
        with open(path, 'wb') as f:
            f.write(b'not an archive')
        with self.assertRaises(ledat.LedError):
            ledat.Archive(path)


if __name__ == '__main__':
    unittest.main()
