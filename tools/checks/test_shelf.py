#!/usr/bin/env python3
"""Run the quick shelf and the settings pages on the PC with the real plot code. No hardware."""
import ctypes
import sys
import unittest

from host_build import CC, NO_CC
from render_shelf import K1, K2, K3, LESS, MORE, NEXT, PREV, SHELF_H, W, Scope

CPA, CPB, SYN, TIM, OUT, FRQ, RUN = 0, 2, 9, 10, 11, 12, 24          # Menu[]
SBUF = 2                                                              # Pop[]
AUTO, ZERO, CAL, DECODE, SAVE, PROBE, WAVE = range(7)                 # jobs in shelf_host.c
WAVE_C, FREQ_C, CHA_C, CHB_C, SYNC_C, TIME_C, SAVE_C, DEC_C, VIEW_C, BROWSE_C = range(10)
UP, DOWN, SELECT, BACK, PLUS, MINUS = range(6)
CLOSED, FULL, SHELF = range(3)


@unittest.skipUnless(CC, NO_CC)
class Shelf(unittest.TestCase):
    def setUp(self):
        self.s = Scope()
        self.c = self.s.c

    def tearDown(self):
        self.assertEqual(self.s.count("Bad"), 0, "wrote outside the LCD")
        del self.c
        self.s.close()

    def open(self, card=0):
        self.c.HostPage(9)                                            # as from the PC: every menu at its first place
        self.c.HostPage(0)
        self.s.keys(K2, *[NEXT] * card)
        self.assertEqual(self.c.HostOpen(), SHELF)

    def rows(self, first, last):
        return self.s.pixels()[first * W * 2:last * W * 2]

    # --- cards ---
    def test_first_turn_changes_the_wave(self):
        self.open()
        self.s.keys(MORE)
        self.assertEqual(self.c.HostGet(OUT), 0)                      # User file wraps to Sine
        self.s.keys(LESS, LESS)
        self.assertEqual(self.c.HostGet(OUT), 7)

    def test_frequency_stops_at_the_analogue_limit(self):
        self.open(FREQ_C)
        self.c.HostSet(FRQ, 10)
        self.s.keys(MORE)
        self.assertEqual(self.c.HostGet(FRQ), 0)
        self.c.HostSet(OUT, 3)                                        # square: the whole table
        self.s.keys(LESS)
        self.assertEqual(self.c.HostGet(FRQ), 19)

    def test_channel_hides_and_returns(self):
        self.open(CHB_C)
        self.c.HostSet(CPB, 1)
        self.s.keys(LESS)
        self.assertEqual((self.c.HostGet(CPA), self.c.HostGet(CPB)), (2, 0))
        self.s.keys(MORE)
        self.assertEqual(self.c.HostGet(CPB), 1)

    def test_time_stops_at_both_ends_and_in_slow(self):
        self.open(TIME_C)
        for start, key, want in ((21, MORE, 21), (0, LESS, 0), (11, MORE, 12)):
            self.c.HostSet(TIM, start)
            self.s.keys(key)
            self.assertEqual(self.c.HostGet(TIM), want)
        self.c.HostSet(SYN, 3)
        self.s.keys(0, MORE)
        self.assertEqual(self.c.HostGet(TIM), 5)

    def test_time_names(self):
        out = ctypes.create_string_buffer(16)
        names = []
        for t in range(22):
            self.c.HostTime(t, out)
            names.append(out.value.decode())
        self.assertEqual(" ".join(names), "1s 500ms 200ms 100ms 50ms 20ms 10ms 5ms 2ms 1ms 500us 200us "
                                          "100us 50us 20us 10us 5us 2us 1us 500ns 200ns 100ns")

    def test_trigger_run_save_and_decoder(self):
        self.open(SYNC_C)
        self.s.keys(LESS)
        self.assertEqual(self.c.HostGet(SYN), 3)
        self.s.keys(MORE, K1)
        self.assertEqual((self.c.HostGet(SYN), self.c.HostGet(RUN)), (0, 0))
        self.s.keys(NEXT, NEXT, LESS)
        self.assertEqual(self.c.HostPop(SBUF), 999)
        self.s.keys(MORE, K3)
        self.assertEqual((self.s.jobs[SAVE], self.c.HostMessage()), (1, b"Saved SGNAL000.BUF"))
        self.s.keys(NEXT, MORE, K3)
        self.assertEqual((self.s.jobs[DECODE], self.c.HostMessage(), self.c.HostOpen()), (2, b"", SHELF))

    # --- trigger level on the scope screen ---
    V_T, PRESS, RELEASE = 7, 0x80, 0x800

    def tap(self, *keys, open=0, start=0):
        """Did this row of (keys, ms) count as a tap on Pause?"""
        return [self.c.HostTap(k, open, start + ms) for k, ms in keys]

    def test_pause_tap(self):
        p, r = self.PRESS, self.RELEASE
        self.assertEqual(self.tap((p, 0), (0, 50), (r, 100)), [0, 0, 1])
        self.assertEqual(self.tap((p | r, 0)), [1])                   # both in one slow pass
        self.assertEqual(self.tap((p, 0), (r, 900)), [0, 0])          # held, then thought better of it
        for used in (K1, K2, K3, MORE, LESS, NEXT, PREV):             # K4 as a shift key
            self.assertEqual(self.tap((p, 0), (used, 50), (r, 100)), [0, 0, 0])
        self.assertEqual(self.tap((r, 0)), [0])                       # pressed in the decoder, let go here
        self.assertEqual(self.tap((p, 0), (r, 100), open=1), [0, 0])

    def test_jump_and_back(self):
        self.c.HostPick(TIM)
        self.c.HostJump(1)
        self.assertEqual(self.c.HostItem(), self.V_T)
        self.c.HostJump(1)
        self.assertEqual(self.c.HostItem(), TIM)
        self.tap((0, 0))                                              # one pass on Time, then dial 2 to the level
        self.c.HostPick(self.V_T)
        self.tap((0, 20))
        self.c.HostJump(1)
        self.assertEqual(self.c.HostItem(), TIM)
        self.c.HostPick(CPB)
        self.c.HostJump(1)
        self.c.HostSet(CPB, 0)                                        # hidden meanwhile
        self.s.keys(0)
        self.c.HostJump(1)
        self.assertEqual(self.c.HostItem(), SYN)

    def test_dial_2_follows_the_screen(self):
        def visit(start, fwd):
            seen, item = [start], self.c.HostNext(start, fwd)
            while item != start and len(seen) < 40:
                seen.append(item)
                item = self.c.HostNext(item, fwd)
            return seen
        for layout in range(4):
            for hidden in ((), (CPA,), (CPB, 4, 5), (CPA, CPB, 4, 5)):
                with self.subTest(layout=layout, hidden=hidden):
                    self.c.HostLayout(layout)
                    for item in (CPA, CPB, 4, 5):
                        self.c.HostSet(item, 0 if item in hidden else 1)
                    self.s.keys(0)
                    gone = {i for i in range(24) if self.c.HostHidden(i)}
                    self.assertTrue({i for h in hidden for i in ((h, h + 1) if h < 4 else (h,))} <= gone)
                    seen = visit(SYN, 1)
                    self.assertEqual(sorted(seen), [i for i in range(24) if i not in gone])
                    self.assertEqual(visit(SYN, 0)[1:], seen[:0:-1])  # the same way back
                    if layout:                                        # reading order, one jump back to the top
                        at = [(-self.c.HostY(i), self.c.HostX(i)) for i in seen]
                        self.assertEqual(sum(b < a for a, b in zip(at, at[1:] + at[:1])), 1)
        self.c.HostLayout(0)

    def test_ch_goes_to_the_channel_modes(self):
        for item in (CPA, CPB, 4, 5):
            self.c.HostSet(item, 1)
        for start, path in ((TIM, [CPA, CPB, 4, 5, CPA]), (CPA + 1, [CPB]), (CPB + 1, [4])):
            self.c.HostPick(start)
            for want in path:
                self.c.HostChannel()
                self.assertEqual(self.c.HostItem(), want)
        for item in (CPA, 4, 5):
            self.c.HostSet(item, 0)
        self.c.HostPick(SYN)
        for _ in range(2):                                            # B is the only one left
            self.c.HostChannel()
            self.assertEqual(self.c.HostItem(), CPB)

    def test_channel_mode_never_hides_it(self):
        for item, last in ((CPA, 6), (CPB, 6), (4, 7), (5, 5)):
            for up in (0, 1):
                self.c.HostSet(item, 1)
                seen = set()
                for _ in range(last):
                    self.c.HostSet(item, self.c.HostMode(item, up))
                    seen.add(self.c.HostGet(item))
                self.assertEqual(seen, set(range(1, last + 1)))

    def test_level_turns(self):
        start = self.c.HostVt(1)                                      # B is the trigger source at first
        self.c.HostTurn(MORE, 0, 1000)
        self.assertEqual(self.c.HostVt(1), start + 1)
        self.c.HostTurn(MORE, 0, 1050)
        self.assertEqual(self.c.HostVt(1), start + 5)                 # fast
        self.c.HostTurn(LESS, 0, 1100)
        self.assertEqual(self.c.HostVt(1), start + 4)                 # turned round: exact again
        self.c.HostTurn(LESS, 1, 5000)
        self.assertEqual(self.c.HostVt(1), start - 6)
        for i in range(60):
            self.c.HostTurn(MORE, 1, 9000 + i)
        self.assertEqual(self.c.HostVt(1), 195)                       # stops, no wrap
        for i in range(60):
            self.c.HostTurn(LESS, 1, 19000 + i)
        self.assertEqual(self.c.HostVt(1), 5)

    def test_trigger_card_leads_to_the_level(self):
        self.open(SYNC_C)
        self.s.keys(K3, 0)
        self.assertEqual((self.c.HostOpen(), self.c.HostItem()), (CLOSED, self.V_T))
        self.open(SYNC_C)                                             # already on it: stays on it
        self.s.keys(K3, 0)
        self.assertEqual((self.c.HostOpen(), self.c.HostItem()), (CLOSED, self.V_T))

    # --- moving about ---
    def test_menu_returns_the_way_you_came(self):
        self.open(CHB_C)
        self.s.keys(K3)
        self.assertEqual(self.c.HostOpen(), FULL)
        self.s.keys(LESS)                                             # row of channel B
        self.assertEqual((self.c.HostGet(CPA), self.c.HostGet(CPB)), (2, 1))
        self.s.keys(K2, LESS)                                         # back on the same card
        self.assertEqual(self.c.HostGet(CPB), 0)
        self.s.keys(*[NEXT] * 6, K3, NEXT, NEXT, K3)                  # Browse, Signal generator
        self.assertEqual(self.c.HostOpen(), SHELF)
        for want in (FULL, SHELF, CLOSED):
            self.s.keys(K2)
            self.assertEqual(self.c.HostOpen(), want)

    def test_menus_open_where_they_were_left(self):
        def shot(*keys):
            self.s.keys(*keys, 0, 0)
            return self.s.pixels()
        self.open(TIME_C)
        card = shot()
        self.assertEqual(shot(K2, K2), card)                          # the shelf, same card
        for row, back in ((0, 2), (3, 2), (4, 5)):                    # Channels, Tools, Device: row `back`
            with self.subTest(row=row):
                self.open()
                self.s.keys(PREV, K3, *[NEXT] * row)                  # Browse
                home = shot()
                page = shot(K3, *[NEXT] * back)
                self.assertEqual(shot(K2), home)
                self.assertEqual(shot(K3), page)
                self.s.keys(K2, K2, K2)
                self.assertEqual(self.c.HostOpen(), CLOSED)
                self.assertEqual(shot(K2, K3, K3), page)              # Menu, Browse, the page: same row
                self.s.keys(K2, K2, K2)
        self.c.HostPage(8)                                            # Probe: the row that wipes is not kept
        first = shot()
        self.s.keys(NEXT, NEXT, NEXT, K2)
        self.s.keys(*[NEXT] * 5)
        self.assertEqual(shot(K3), first)
        self.open()
        gen = shot(K3, NEXT)                                          # generator cards
        self.s.keys(K2, K2)
        self.assertEqual(shot(K2, K3), gen)

    def test_every_page_and_both_confirmations_from_browse(self):
        for row in range(7):
            self.open()
            self.s.keys(PREV, K3, *[NEXT] * row, K3)
            self.assertEqual(self.c.HostOpen(), SHELF if row == 2 else FULL)
            self.s.keys(K2, K2, K2)
            self.assertEqual(self.c.HostOpen(), CLOSED)
        self.open()
        self.s.keys(PREV, K3, NEXT, NEXT, NEXT, K3, NEXT, NEXT, K3)
        self.assertEqual(self.s.jobs[CAL], 0)
        self.s.keys(K2)
        self.assertEqual((self.s.jobs[CAL], self.c.HostMessage()), (0, b"Calibration cancelled"))
        self.s.keys(K3, K3)
        self.assertEqual(self.s.jobs[CAL], 1)
        self.c.HostPage(8)
        self.s.keys(NEXT, K3)
        self.assertEqual(self.s.jobs[PROBE], 0)
        self.s.keys(K3)
        self.assertEqual(self.s.jobs[PROBE], 1)

    # --- backup, restore, restart for update (Device page rows 7-9) ---
    def device(self, row):
        self.c.HostPage(6)
        self.s.keys(*[NEXT] * row)

    def test_backup_rows_ask_before_they_act(self):
        bk = (ctypes.c_int * 5).in_dll(self.c, "Bk")
        exists = ctypes.c_int.in_dll(self.c, "BkExists")
        unknown = ctypes.c_int.in_dll(self.c, "BkUnknownBoot")
        bk[:], exists.value, unknown.value = [0] * 5, 0, 0
        self.device(7)
        self.s.keys(K3)
        self.assertEqual((list(bk), self.c.HostMessage()), ([1, 0, 0, 0, 0], b"Saved BACKUP.BIN. USB reconnects."))
        exists.value = 1
        self.s.keys(K3, K2)                                           # asked, cancelled
        self.assertEqual((list(bk), self.c.HostMessage()), ([1, 0, 0, 0, 0], b"Cancelled"))
        self.s.keys(K3, MORE, K3)                                     # asked, a dial does nothing, yes
        self.assertEqual(list(bk), [1, 1, 0, 0, 0])
        for row, slot in ((8, 2), (9, 3)):
            self.device(row)
            self.s.keys(K3)
            self.assertEqual(bk[slot], 0, "acted without asking")
            for op in (SELECT, PLUS, BACK):                           # the PC may not confirm
                self.c.HostNav(op)
            self.assertEqual(bk[slot], 0)
            self.s.keys(K3, K3)
            self.assertEqual(bk[slot], 1)
        self.assertEqual(bk[4], 1, "restored settings need one restart")
        unknown.value = 1
        self.device(9)
        self.s.keys(K3, K3)
        self.assertEqual(bk[3], 1)
        for row in (7, 8, 9):
            self.device(row)
            was = list(bk)
            self.c.HostNav(SELECT)
            self.assertEqual(list(bk), was, "the PC started it")

    # --- drawing ---
    def test_trace_stays_live_and_off_the_shelf(self):
        for large in (0, 1):
            self.c.HostLook(large, 0)
            self.open()
            self.s.keys(0)
            shelf, plot = self.rows(0, SHELF_H), self.rows(SHELF_H, 240)
            below = self.s.count("Below")
            self.c.HostTrace(17 + large)
            self.s.keys(0, 0, 0)
            self.assertEqual(self.s.count("Below"), below, "shelf rewritten without a change")
            self.assertTrue(self.rows(0, SHELF_H) == shelf, "shelf changed")
            self.assertFalse(self.rows(SHELF_H, 240) == plot, "trace stood still")
            self.s.keys(MORE)
            self.assertLessEqual(self.s.count("Below") - below, 2 * 126 * 46, "more than two cards rewritten")
            self.s.keys(K2)

    def test_trace_above_the_shelf_is_the_scope_trace(self):
        def plot():
            data = self.s.pixels()
            return [data[(y * W + 11) * 2:(y * W + 372) * 2] for y in range(SHELF_H, 215)]
        before = plot()
        self.open()
        self.s.keys(0)
        self.assertTrue(plot() == before, "trace differs from the scope screen")

    def test_closing_restores_the_scope_screen(self):
        def visits():
            yield [K2, 0, 0, K2]
            yield [K2, PREV, K3, 0, K2, 0, K2]                        # by way of Browse
            yield [K2, K3, 0, K2, K2]                                 # by way of Generator
            yield [K2, *[NEXT] * DEC_C, K3, 0, K2]                    # by way of the decoder
        for large in (0, 1):
            self.c.HostLook(large, 0)
            self.c.HostPage(0)
            self.s.keys(0, 0)
            before = self.s.pixels()
            for keys in visits():
                self.c.HostPage(9)                                    # first card again
                self.c.HostPage(0)
                self.s.keys(*keys)
                self.assertEqual(self.c.HostOpen(), CLOSED)
                self.s.keys(0)
                self.assertTrue(self.s.pixels() == before, "screen not restored")

    def test_generator_output_and_modes(self):
        NORMAL, OFF, SQR, SERVO = 0, 1, 2, 9
        self.s.keys(K2, K3)                                           # Wave card opens the generator cards
        self.s.keys(K3)
        self.assertEqual(self.c.HostGen(), OFF)
        self.s.keys(NEXT, MORE, 0)                                    # choosing a mode starts nothing
        self.assertEqual(self.c.HostGen(), OFF)
        self.s.keys(K3)
        self.assertEqual(self.c.HostGen(), SQR)
        self.s.keys(*[MORE] * (SERVO - SQR), K3)                      # a servo asks first
        self.assertEqual(self.c.HostGen(), SQR)
        self.s.keys(K3)
        self.assertEqual(self.c.HostGen(), SERVO)
        self.s.keys(*[LESS] * (SERVO - SQR + 1), K3)
        self.assertEqual(self.c.HostGen(), NORMAL)
        self.s.keys(PREV, K3)
        self.assertEqual(self.c.HostGen(), OFF)

    def test_other_layouts_return_exactly(self):
        for large in (0, 1):
            self.s.c.HostLook(large, 0)
            for layout in (1, 2, 3):
                self.s.c.HostLayout(layout)
                self.s.keys(0, 0, 0)
                before = self.s.pixels()
                self.s.keys(K2, 0, 0)
                self.assertNotEqual(before, self.s.pixels())
                self.s.keys(K2, 0, 0, 0)
                self.assertEqual(before, self.s.pixels(), f"layout {layout}, large {large}")
        self.s.c.HostLayout(0)

    def test_closing_does_not_restart_capture_or_generator(self):
        applied = (ctypes.c_uint32 * 26).in_dll(self.c, "Applied")
        self.open()
        self.s.keys(0)
        was = list(applied)
        self.s.keys(K2, 0, 0)
        self.assertEqual(list(applied), was)

    def test_hidden_channel_leaves_the_scope_screen_as_if_set_there(self):
        self.open(CHA_C)
        self.s.keys(LESS, LESS, K2, 0, 0)
        self.assertEqual(self.c.HostGet(CPA), 0)
        shelf_way = self.s.pixels()
        other = Scope()
        try:
            other.c.HostSet(CPA, 0)
            other.keys(0, 0)
            self.assertTrue(shelf_way == other.pixels())
        finally:
            other.close()

    # --- the PC ---
    def test_remote_can_look_but_not_operate(self):
        self.c.HostPage(9)
        before = [self.c.HostGet(i) for i in (OUT, FRQ)] + [self.c.HostPop(SBUF)], list(self.s.jobs)
        for card in range(10):
            for op in (PLUS, PLUS, MINUS) + ((SELECT,) if card in (SAVE_C, DEC_C) else ()):
                self.c.HostNav(op)
                self.s.keys(0)
            self.assertEqual(self.c.HostOpen(), SHELF)
            self.c.HostNav(DOWN)
        self.assertEqual(before, ([self.c.HostGet(i) for i in (OUT, FRQ)] + [self.c.HostPop(SBUF)], list(self.s.jobs)))
        self.assertEqual((self.c.HostGet(CPA), self.c.HostGet(SYN), self.c.HostGet(TIM)), (3, 1, 12))
        self.c.HostPage(4)                                            # generator cards
        for _ in range(3):
            for op in (SELECT, PLUS, MINUS, PLUS, DOWN):
                self.c.HostNav(op)
        self.assertEqual(before[1], list(self.s.jobs))
        self.assertEqual(before[0][:2], [self.c.HostGet(OUT), self.c.HostGet(FRQ)])

    def test_remote_pages_and_back_as_before(self):
        self.c.HostNav(DOWN)                                          # opens the full list
        self.assertEqual(self.c.HostOpen(), FULL)
        self.c.HostNav(BACK)
        self.assertEqual(self.c.HostOpen(), CLOSED)
        for page in range(2, 9):
            self.c.HostPage(page)
            self.c.HostNav(BACK)
            self.assertEqual(self.c.HostOpen(), FULL)
            self.c.HostNav(BACK)
            self.assertEqual(self.c.HostOpen(), CLOSED)
        self.c.HostPage(5)
        for _ in range(11):
            self.c.HostNav(SELECT)
            self.c.HostNav(DOWN)
        self.assertEqual(sum(self.s.jobs), 0)


if __name__ == "__main__":
    if not CC:
        print("SKIP:", NO_CC)
    sys.exit(0 if unittest.main(exit=False, verbosity=1).result.wasSuccessful() else 1)
