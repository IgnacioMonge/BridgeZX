"""Execute the real Classic z1 decoder and fragmented block consumer."""

import binascii
import random
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'client'))
from bridgezx.compression import compressed_blocks, pack_block
from z80_control import Cpu


class TestCompressionExecution(unittest.TestCase):
    def test_buffer_crc_preserves_inputs_on_both_targets(self):
        lengths = (0, 1, 2, 3, 255, 256, 257, 511, 512, 4095, 4096, 4097, 8192)
        patterns = (
            bytes((index * 37 + 11) & 0xFF for index in range(8192)),
            bytes(8192),
            b'\xFF' * 8192,
            random.Random(23).randbytes(8192),
        )
        for next_uart in (False, True):
            for index, length in enumerate(lengths):
                initial = (0x1D0F, 0xFFFF, 0)[index % 3]
                data = patterns[index % len(patterns)][:length]
                with self.subTest(next_uart=next_uart, length=length, initial=initial):
                    cpu = Cpu(next_uart=next_uart)
                    cpu.run('CrcInitTable')
                    # Below either payload: long inputs must not overwrite the CRC table.
                    source = 0x2000
                    cpu.mem[source:source + length] = data
                    cpu.write('crc_cur', initial, 2)
                    cpu.pair(0, length)
                    cpu.pair(1, 0x4567)
                    cpu.pair(2, source)
                    stack = cpu.sp
                    self.assertIsNone(cpu.run('CrcUpdateBuf'))
                    self.assertEqual(cpu.read('crc_cur', 2), binascii.crc_hqx(data, initial))
                    self.assertEqual(cpu.pair(0), length)
                    self.assertEqual(cpu.pair(1), 0x4567)
                    self.assertEqual(cpu.pair(2), source)
                    self.assertEqual(cpu.sp, stack)
                    self.assertEqual(cpu.mem[source:source + length], data)

    def test_size_flag_keeps_original_budget_and_drops_foreign_headers(self):
        for owned in (False, True):
            cpu = Cpu()
            cpu.write('operation_state_active', 1)
            cpu.write('queue_manifest_loaded', int(owned))
            header = struct.pack('<4sIH', b'LAIN', 0x80002000, 0x1234)
            start = cpu.addr('hdr_buf')
            cpu.mem[start:start + len(header)] = header
            stop = cpu.run('validateHeader', ('recv_no_ui.inter_manifest_local_drop', 'Wifi_ProtoAbort'))
            self.assertEqual(stop, None if owned else 'recv_no_ui.inter_manifest_local_drop')
            self.assertEqual(cpu.read('operation_state_active'), 1)
            if owned:
                self.assertEqual(cpu.read('xfer_rem_lo', 2), 8192)
                self.assertEqual(cpu.read('xfer_rem_hi', 2), 0)
                self.assertEqual(cpu.read('expected_crc', 2), 0x1234)

    def decoder(self, packed):
        cpu = Cpu()
        cpu.mem[0xD000:0xD000 + len(packed)] = packed
        cpu.write('compressed_end', 0xD000 + len(packed), 2)
        cpu.pair(2, 0xD000)
        cpu.pair(1, 0xC000)
        stop = cpu.run('DecompressBlock', ('Wifi_ProtoAbort',))
        return cpu, stop

    def test_actual_decoder_roundtrips_and_guards_memory(self):
        samples = [b'a', b'a' * 4096, bytes(range(256)) * 16,
                   b'abcdefghijklmnopqrstuvwx!abc?abcdefghijklmnopqrstuvwx!',
                   b'BridgeZX transparent blocks\r\n' * 128,
                   random.Random(7).randbytes(4096)]
        for data in samples:
            packed = pack_block(data)
            cpu, stop = self.decoder(packed)
            self.assertIsNone(stop)
            self.assertEqual(cpu.pair(1), 0xC000 + len(data))
            self.assertEqual(cpu.mem[0xC000:0xC000 + len(data)], data)
            self.assertEqual(cpu.mem[0xD000:0xD000 + len(packed)], packed)
        for bad in (b'\x00', b'\x80', b'\x80\x00', b'\x00a\x80\x01'):
            cpu, stop = self.decoder(bad)
            self.assertEqual(stop, 'Wifi_ProtoAbort')
            self.assertEqual(cpu.mem[0xD000:0xD000 + len(bad)], bad)

    def consumer(self, remaining):
        cpu = Cpu()
        cpu.run('CrcInitTable')
        cpu.write('compressed_mode', 1)
        cpu.write('hdr_phase', 4)
        cpu.write('crc_cur', 0xFFFF, 2)
        cpu.write('total_size_lo', remaining, 4)
        cpu.write('xfer_rem_lo', remaining & 0xFFFF, 2)
        cpu.write('xfer_rem_hi', remaining >> 16, 2)
        disk, credits = bytearray(), []
        def write(c):
            disk.extend(c.mem[c.pair(2):c.pair(2) + c.pair(0)])
            c.f = 0
        cpu.hook('EsxDOS.writeChunkPtr', write)
        cpu.hook('sendAck', lambda c: (credits.append(len(disk)), setattr(c, 'f', 0)))
        for routine in ('UI.MaybeUpdateProgressBar', 'UI.MaybeUpdateTransferInfo',
                        'UI.UpdateProgressBar', 'UI.UpdateTransferInfo', 'UI.QueueDrawMiniBarCached',
                        'CheckUserCancel'):
            cpu.hook(routine)
        return cpu, disk, credits

    def test_match_copy_checks_full_output_span_and_supports_overlap(self):
        for length in (3, 4, 129, 130):
            for distance in (1, 2, 256):
                for overflow in (False, True):
                    prefix = b'a' * (4096 - length + int(overflow))
                    packed = pack_block(prefix) + bytes((length + 125, distance - 1))
                    cpu, stop = self.decoder(packed)
                    self.assertEqual(stop, 'Wifi_ProtoAbort' if overflow else None)
                    if not overflow:
                        self.assertEqual(cpu.mem[0xC000:0xD000], b'a' * 4096)
                        self.assertEqual(cpu.pair(1), 0xD000)
                    self.assertEqual(cpu.mem[0xD000:0xD000 + len(packed)], packed)

    def test_literal_copy_checks_source_and_destination_spans(self):
        for length in (1, 2, 127, 128):
            data = bytes((index * 37 + 11) & 0xFF for index in range(length))
            for truncated in (False, True):
                packed = bytes((length - 1,)) + (data[:-1] if truncated else data)
                for overflow in (False, True):
                    with self.subTest(length=length, truncated=truncated, overflow=overflow):
                        cpu = Cpu()
                        destination = 0xD000 - length + int(overflow)
                        cpu.mem[0xC000:0xD000] = b'\xA5' * 4096
                        cpu.mem[0xD000:0xD000 + len(packed)] = packed
                        before_output = bytes(cpu.mem[0xBFF0:destination])
                        after_output = bytes(cpu.mem[0xD000:0xE000])
                        cpu.write('compressed_end', 0xD000 + len(packed), 2)
                        cpu.pair(2, 0xD000)
                        cpu.pair(1, destination)
                        stop = cpu.run('DecompressBlock', ('Wifi_ProtoAbort',))
                        if destination == 0xD000:
                            # A full segment returns without consuming the next token;
                            # the consumer checks for unexpected trailing input.
                            self.assertIsNone(stop)
                            self.assertEqual(cpu.pair(2), 0xD000)
                            self.assertEqual(cpu.pair(1), destination)
                        elif truncated or overflow:
                            self.assertEqual(stop, 'Wifi_ProtoAbort')
                        else:
                            self.assertIsNone(stop)
                            self.assertEqual(cpu.mem[destination:0xD000], data)
                            self.assertEqual(cpu.pair(1), 0xD000)
                            self.assertEqual(cpu.pair(2), 0xD000 + len(packed))
                        self.assertEqual(cpu.mem[0xBFF0:destination], before_output)
                        self.assertEqual(cpu.mem[0xD000:0xE000], after_output)

    def test_malformed_literal_spans_never_write_sd_or_grant_credit(self):
        for length in (1, 2, 127, 128):
            literal = bytes((length - 1,)) + b'z' * length
            cases = [('truncated', literal[:-1])]
            if length > 1:
                cases.append(('overflow', pack_block(b'a' * (4097 - length)) + literal))
            for reason, packed in cases:
                with self.subTest(length=length, reason=reason):
                    cpu, disk, credits = self.consumer(8192)
                    block = struct.pack('<HH', len(packed), 4096) + packed
                    self.assertEqual(self.feed(cpu, block, 97), 'Wifi_ProtoAbort')
                    self.assertEqual(disk, b'')
                    self.assertEqual(credits, [])
                    self.assertEqual(cpu.mem[0xD000:0xD000 + len(packed)], packed)

    def feed(self, cpu, data, stride):
        for pos in range(0, len(data), stride):
            part = data[pos:pos + stride]
            cpu.mem[0xC000:0xC000 + len(part)] = part
            cpu.pair(0, len(part))
            stop = cpu.run('consumeChunk', ('Wifi_ProtoAbort',), limit=1600000)
            if stop:
                return stop

    def test_fragmented_blocks_write_original_and_crc(self):
        original = b'abcdef' * 682 + b'end!'
        block = struct.pack('<HH', len(pack_block(original)), len(original)) + pack_block(original)
        raw = random.Random(8).randbytes(4096)
        raw_block = struct.pack('<HH', 0x9000, 4096) + raw
        for stride in (1, 3, 97, 2920, 4096):
            cpu, disk, credits = self.consumer(8192)
            self.assertIsNone(self.feed(cpu, block, stride))
            self.assertEqual(len(credits), 1)
            self.assertIsNone(self.feed(cpu, raw_block, stride))
            self.assertEqual(disk, original + raw)
            self.assertEqual(cpu.read('crc_cur', 2), binascii.crc_hqx(original + raw, 0xFFFF))
            self.assertEqual(cpu.read('done_lo', 4), len(block) + len(raw_block))
            self.assertEqual(cpu.read('xfer_done'), 1)
            self.assertEqual(len(credits), 1)

    def test_malformed_blocks_never_write_sd(self):
        for block in (struct.pack('<HH', 0, 1), struct.pack('<HH', 4097, 1),
                      struct.pack('<HH', 1, 0), struct.pack('<HH', 1, 32769),
                      struct.pack('<HH', 0x8001, 4097),
                      struct.pack('<HH', 2, 9) + b'\x00a',
                      struct.pack('<HH', 0x8002, 1) + b'aa',
                      struct.pack('<HH', 2, 1) + b'\x00aEXTRA'):
            cpu, disk, credits = self.consumer(4096)
            self.assertEqual(self.feed(cpu, block, 4096), 'Wifi_ProtoAbort')
            self.assertEqual(disk, b'')
            self.assertEqual(credits, [])
        cpu, disk, _ = self.consumer(1)
        self.assertEqual(self.feed(cpu, struct.pack('<HH', 2, 2), 4), 'Wifi_ProtoAbort')
        self.assertEqual(disk, b'')

    def test_grouped_segments_keep_crc_dictionary_and_credit_boundaries(self):
        raw = random.Random(31).randbytes(4096)
        original = b'a' * 32768 + raw + b'xyz' * 3000
        groups = compressed_blocks(original, grouped=True)
        self.assertEqual(len(groups), 3)
        for stride in (1, 97, 2920, 4096):
            cpu, disk, credits = self.consumer(len(original))
            cancel_checks = []
            cpu.hook('CheckUserCancel', lambda c: cancel_checks.append(len(disk)))
            for index, group in enumerate(groups):
                self.assertIsNone(self.feed(cpu, group, stride))
                self.assertEqual(len(credits), min(index + 1, len(groups) - 1))
            self.assertEqual(disk, original)
            self.assertEqual(cpu.read('crc_cur', 2), binascii.crc_hqx(original, 0xFFFF))
            self.assertEqual(cpu.read('done_lo', 4), sum(map(len, groups)))
            self.assertEqual(cpu.read('xfer_done'), 1)
            cpu.run('AddSessionBytes')
            self.assertEqual(cpu.read('session_bytes_lo', 4), len(original))
            self.assertEqual(cpu.read('operation_state_wire_bytes', 4), sum(map(len, groups)))
            self.assertEqual(cpu.sp, 0xFB00)
            self.assertEqual(credits, [32768, 36864])
            self.assertEqual(cancel_checks, list(range(4096, len(original), 4096)) + [len(original)])

    def test_malformed_groups_abort_without_credit(self):
        first = pack_block(b'a' * 4096)
        for packed, decoded in ((first + b'\x00a', 4096),
                                (first, 8192),
                                (first + b'\x80\x00', 4099),
                                (first + pack_block(b'b' * 4096), 8191)):
            cpu, disk, credits = self.consumer(32768)
            group = struct.pack('<HH', len(packed), decoded) + packed
            self.assertEqual(self.feed(cpu, group, 97), 'Wifi_ProtoAbort')
            self.assertEqual(credits, [])
            self.assertLessEqual(len(disk), 4096)


if __name__ == '__main__':
    unittest.main()
