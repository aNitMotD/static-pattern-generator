"""Run with python -m unittest discover -s tests."""
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Pattern'))
import pat


class PatternTests(unittest.TestCase):
    # 헤더와 길이만 검사하는 합성 패킷. 음원 디코딩 테스트용은 아니다.
    packet = bytes.fromhex('ff f1 4c 80 01 1f fc 00')
    block = packet * 375

    def test_durations(self):
        for seconds in range(10, 3601):
            expected = math.ceil(seconds * 48000 / 1024)
            self.assertEqual(len(pat.silence_input(self.block, seconds)), expected * 8)

    def test_extra_packet(self):
        extra = self.packet[:-1] + b'X'
        self.assertEqual(pat.silence_input(self.block + extra, 17),
                         self.block * 2 + self.packet * 47)

    def test_bad_input(self):
        for data in (self.block[:-1], b'', b'X' + self.block[1:],
                     self.block[:2] + b'P' + self.block[3:]):
            with self.assertRaises(ValueError):
                pat.silence_input(data, 10)

    def test_mux_has_two_finite_inputs(self):
        def simulate(cmd, input, check):
            if 'libx265' in cmd:
                Path(cmd[-1]).write_bytes(self.block)
                return
            for option in ('-frames:a', '-frames:v', '-t', '-shortest'):
                self.assertNotIn(option, cmd)
            self.assertEqual(cmd[cmd.index('-stream_loop')+1], '10')
            self.assertEqual(input, self.packet * 516)
            Path(cmd[-1]).touch()

        with pat.TemporaryDirectory() as folder, patch.object(pat, 'ROOT', Path(folder)), \
             patch.object(pat.shutil, 'which', return_value='ffmpeg'), \
             patch.object(pat.subprocess, 'run', side_effect=simulate):
            pat.render(1, ('White','solid',940,940,0), 11)
