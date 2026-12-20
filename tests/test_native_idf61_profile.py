#!/usr/bin/env python3
"""Check the shipped base and the exact storage and serial additions."""
import argparse
import hashlib
import re
import subprocess
import unittest
from pathlib import Path
BASE='4107eaeedd8c801eeaf7deb1c7bc4a943cd27342'
ROOT=Path(__file__).resolve().parents[1]
# Shared-default storage (60b8428) and the 0.1.52 serial providers (cdc04d9).
STORAGE = {'RISC_RUNTIME_PREFERENCE_STORE=1', 'RISC_RUNTIME_STORAGE_FILES=1'}
SERIAL = {'RISC_NATIVE_SERIAL_FILES=1', 'RISC_NATIVE_SERIAL_APPDATA_FILES=1',
          'RISC_NATIVE_SERIAL_SD=1'}


def definitions(profile):
    active = '\n'.join(line.split('#', 1)[0] for line in profile.splitlines())
    blocks = re.findall(r'set\(RISC_NATIVE_DEFINITIONS\s+([^()]*)\)', active)
    if len(blocks) != 1 or active.count('RISC_NATIVE_DEFINITIONS') != 1:
        raise ValueError('Missing or ambiguous native definition block')
    rows = blocks[0].split()
    if len(rows) != len(set(rows)) or any(not re.fullmatch(r'RISC_[A-Z0-9_]+=\d+', row) for row in rows):
        raise ValueError('Duplicate or malformed native definition')
    if set(re.findall(r'\bRISC_[A-Z0-9_]+=\d+\b', active)) != set(rows):
        raise ValueError('Unexpected native definition outside the profile')
    return set(rows)


def check_successor(profile, base):
    if base & (STORAGE | SERIAL):
        raise ValueError('Unexpected storage or serial capability in historical base')
    selected = definitions(profile)
    expected = base | STORAGE | SERIAL
    if selected != expected:
        raise ValueError({'missing': sorted(expected-selected), 'extra': sorted(selected-expected)})


class ProfileControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        frozen = (ROOT / 'docs/shared-default/history/0.1.51/native-idf61.cmake').read_bytes()
        if hashlib.sha256(frozen).hexdigest() != '629e64959cd2f5fe2ccdf5e3c916b8c2dc1867ddb8927a47c24dc69ba478f74d':
            raise ValueError('Historical 0.1.51 fixture changed')
        cls.previous = definitions(frozen.decode())
        cls.base = cls.previous - STORAGE
        cls.current = (ROOT / 'profiles/native-idf61.cmake').read_text()

    def test_exact_storage_and_serial_progression(self):
        self.assertTrue(STORAGE <= self.previous)
        self.assertTrue(SERIAL.isdisjoint(self.previous))
        check_successor(self.current, self.base)

    def test_every_capability_is_required(self):
        for flag in self.previous | SERIAL:
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                check_successor(self.current.replace(flag, ''), self.base)

    def test_reject_disabled_commented_duplicate_and_extra_flags(self):
        flag = 'RISC_NATIVE_SERIAL_SD=1'
        for replacement in ('RISC_NATIVE_SERIAL_SD=0', '#' + flag, flag + ' ' + flag,
                            flag + ' RISC_UNKNOWN=1', flag + ' RISC_UNKNOWN'):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                check_successor(self.current.replace(flag, replacement), self.base)

    def test_reject_ambiguous_definitions(self):
        for extra in ('set(RISC_NATIVE_DEFINITIONS RISC_OTHER=1)',
                      'list(APPEND RISC_NATIVE_DEFINITIONS RISC_OTHER=1)'):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                check_successor(self.current + '\n' + extra, self.base)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--runtime',type=Path,required=True);a=p.parse_args()
    def base(name):return subprocess.check_output(['git','-C',str(a.runtime),'show',BASE+':'+name])
    old=base('expanded-candidate.ini').decode()
    expected=set(re.findall(r'-D(RISC_[A-Z0-9_]+=\d+)',old))
    expected|={'RISC_PERFORMANCE_TRACE=1','RISC_PERFORMANCE_TRACE_CAPACITY=64'}
    profile=(ROOT/'profiles/native-idf61.cmake').read_text()
    check_successor(profile, expected)
    assert (ROOT/'profiles/native-idf61-settings.h').read_bytes()==base('waveshare-settings-profile.h')
    assert (a.runtime/'partitions-paired-appdata-expanded.csv').read_bytes()==base('partitions-paired-appdata-expanded.csv')
    assert 'RISC_NATIVE_APPDATA ON' in profile and 'RISC_NATIVE_IQ ON' in profile
    assert 'VendorDisplay.cpp' in profile and 'Arduino' not in profile
    assert '-Wl,-u,risc_waveshare_native_display_anchor' in profile
    assert 'extern \"C\" const uint32_t risc_waveshare_native_display_anchor=1;' in (ROOT/'native/VendorDisplayIdf6.inc').read_text()
    assert 'RISC_NATIVE_TARGET "esp32s3-16mb-waveshare-expanded"' in profile
    for symbol in re.findall(r'-Wl,-u,([a-zA-Z0-9_]+)',old):
        assert '-Wl,-u,'+symbol in profile,symbol
    print('Native Waveshare base, storage and serial features, settings, layout and retained symbols PASS')
if __name__=='__main__':main()
