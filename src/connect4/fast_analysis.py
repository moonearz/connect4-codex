"""Load the optional native analysis experiment without importing PyTorch."""

import ctypes
from pathlib import Path

from connect4.engine import COLS
from connect4.learning import LearningAgent
from connect4.tactics import ORDER

INT_POINTER = ctypes.POINTER(ctypes.c_int)
BITS_POINTER = ctypes.POINTER(ctypes.c_uint64)


class NativeAnalysis:
    def __init__(self, binary, mode=0, depth=20, milliseconds=15):
        if mode not in (0, 1, 2) or not 1 <= depth <= 42 or not 0 < milliseconds <= 100:
            raise ValueError("Invalid native analysis mode, depth, or time budget.")
        self.depth, self.micros, self.mode = depth, int(milliseconds * 1000), mode
        self.library = ctypes.CDLL(str(Path(binary).resolve()))
        self.rank = self.library.connect4_rank
        self.rank.argtypes = [
            ctypes.c_uint64,
            ctypes.c_uint64,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_double),
            INT_POINTER,
            BITS_POINTER,
        ]
        self.rank.restype = ctypes.c_int
        self.weights = (ctypes.c_double * 14)(*LearningAgent.load().weights)

    def __call__(self, game, limit=3):
        if game.terminal:
            return []
        scores, lines = (ctypes.c_int * COLS)(), (ctypes.c_uint64 * COLS)()
        completed = self.rank(
            game.bits[game.turn],
            game.bits[1 - game.turn],
            game.turn,
            self.depth,
            self.micros,
            self.mode,
            self.weights,
            scores,
            lines,
        )
        legal = [c for c in ORDER if lines[c]]
        legal.sort(key=scores.__getitem__, reverse=True)
        return [
            {
                "column": c,
                "line": unpack_line(lines[c]),
                "score": scores[c],
                "depth": completed,
                "exact": False,
            }
            for c in legal[:limit]
        ]


def unpack_line(bits):
    line = []
    while bits:
        line.append((bits & 7) - 1)
        bits >>= 3
    return tuple(line)
