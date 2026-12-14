"""Tests for the optional neural experiment."""

import pytest

torch = pytest.importorskip("torch")

from connect4.neural import PolicyValue, analyze, encode, load_model  # noqa: E402
from connect4.solver import replay  # noqa: E402
from scripts.neural_pilot import (  # noqa: E402
    Example,
    board_key,
    sample_positions,
    training_tensors,  # noqa: E402
)


def test_position_keys_group_transpositions_and_reflections():
    original = replay([0, 1, 2, 3])
    transposed = replay([2, 3, 0, 1])
    mirrored = replay([6, 5, 4, 3])
    assert board_key(original) == board_key(transposed) == board_key(mirrored)


def test_samples_exclude_all_previously_selected_groups():
    import random

    excluded = set()
    first = sample_positions(random.Random(12), 3, excluded)
    second = sample_positions(random.Random(12), 3, excluded)
    first_keys = {board_key(replay(moves)) for _, moves in first}
    second_keys = {board_key(replay(moves)) for _, moves in second}
    assert len(first_keys) == len(second_keys) == 9
    assert first_keys.isdisjoint(second_keys)


def test_oracle_targets_preserve_ties_and_flip_with_augmentation():
    moves = (0,) * 6
    game = replay(moves)
    scores = (None, 2, 0, 0, 2, -1, -1)
    boards, masks, policy, value, weights = training_tensors(
        [Example(moves, game, (3,), -1)], {moves: scores}
    )
    assert boards[0].tolist() == encode(game)
    assert not masks[0, 0] and not masks[1, 6]
    assert policy[0].tolist() == [0, 0.5, 0, 0, 0.5, 0, 0]
    assert torch.equal(policy[1], policy[0].flip(0))
    assert value.tolist() == [1, 1]
    assert weights.tolist() == [4, 4]


def test_neural_search_ranks_immediate_win_and_returns_legal_lines(tmp_path):
    torch.set_num_threads(1)
    checkpoint = tmp_path / "model.pt"
    torch.save(PolicyValue().state_dict(), checkpoint)
    model = load_model(checkpoint)
    # Yellow to move has a one-disc vertical win in column 1.
    game = replay([0, 1, 0, 1, 2, 1, 2])
    lines = analyze(model, game, depth=3, limit=3)
    assert lines[0] == {"column": 1, "line": (1,), "score": 1.0, "exact": False}
    assert len({row["column"] for row in lines}) == 3
    for row in lines:
        position = game
        for column in row["line"]:
            position = position.play(column)
        assert not row["exact"]
