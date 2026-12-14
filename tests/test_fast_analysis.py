import shutil
import subprocess
from functools import cache
from pathlib import Path

import pytest

from connect4.fast_analysis import NativeAnalysis
from connect4.solver import replay
from connect4.solver_benchmark import generate_positions

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def native_library(tmp_path_factory):
    compiler = shutil.which("c++")
    if compiler is None:
        pytest.skip("Optional native experiment needs a C++20 compiler.")
    library = tmp_path_factory.mktemp("native-search") / "search.so"
    subprocess.run(
        [
            compiler,
            "-std=c++20",
            "-O3",
            "-shared",
            "-fPIC",
            str(ROOT / "experiments/analysis-search/search.cpp"),
            "-o",
            str(library),
        ],
        check=True,
        timeout=30,
    )
    return library


def test_native_endgame_agrees_with_exhaustive_engine(native_library):
    analyze = NativeAnalysis(native_library, mode=1, milliseconds=100)

    @cache
    def value(game, ply):
        if game.winner is not None:
            return -100_000 + ply
        if game.terminal:
            return 0
        return max(-value(game.play(c), ply + 1) for c in game.legal_moves())

    for sample in generate_positions(12, 90551, plies=(34, 35, 36, 37)):
        game = replay(sample["moves"])
        recommendations = analyze(game, limit=7)
        assert {row["column"] for row in recommendations} == set(game.legal_moves())
        scores = [-value(game.play(row["column"]), 1) for row in recommendations]
        assert [row["score"] for row in recommendations] == scores
        assert scores == sorted(scores, reverse=True)
        for row in recommendations:
            position = game
            assert not row["exact"]
            assert row["line"][0] == row["column"]
            for move in row["line"]:
                position = position.play(move)


def test_timeout_still_returns_a_complete_root_ranking(native_library):
    analyze = NativeAnalysis(native_library, mode=1, milliseconds=0.001)
    game = replay([3, 3, 2, 4])
    lines = analyze(game, limit=7)
    assert {row["column"] for row in lines} == set(game.legal_moves())
    assert len({row["depth"] for row in lines}) == 1
    for row in lines:
        position = game
        assert not row["exact"]
        for column in row["line"]:
            position = position.play(column)
