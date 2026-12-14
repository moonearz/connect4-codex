"""Tests for the optional neural experiment."""

import json

import pytest

torch = pytest.importorskip("torch")

from connect4.neural import PolicyValue, analyze, encode, load_model  # noqa: E402
from connect4.solver import replay  # noqa: E402
from scripts.neural_holdout import sample, scores_for_top_three  # noqa: E402
from scripts.neural_pilot import (  # noqa: E402
    Example,
    board_key,
    frozen_test,
    independent_keys,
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


def test_frozen_test_reserves_reflections_without_filling_missing_labels(tmp_path):
    moves = [0, 1, 2, 3]
    rows = [{"moves": moves, "stage": "opening", "scores": None}]
    path = tmp_path / "results.json"
    path.write_text(json.dumps({"test_labels": rows}))
    excluded = set()
    assert frozen_test(path, excluded) == rows
    assert board_key(replay([6, 5, 4, 3])) in excluded
    with pytest.raises(ValueError, match="overlapping"):
        frozen_test(path, excluded)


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


@pytest.mark.parametrize("scaled_checkpoint", [False, True])
def test_neural_search_ranks_immediate_win_and_returns_legal_lines(
    tmp_path, scaled_checkpoint
):
    torch.set_num_threads(1)
    checkpoint = tmp_path / "model.pt"
    model = PolicyValue((192, 128, 96)) if scaled_checkpoint else PolicyValue()
    state = model.state_dict()
    artifact = (
        {"widths": model.widths, "weights": state} if scaled_checkpoint else state
    )
    torch.save(artifact, checkpoint)
    assert load_model(checkpoint).widths == model.widths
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


def test_independent_corpus_keeps_unsolved_and_calibration_boards_out(tmp_path):
    path = tmp_path / "corpus.json"
    rows = sample(87, 2, set())
    calibration = sample(88, 1, {board_key(replay(row["moves"])) for row in rows})
    path.write_text(
        json.dumps({"positions": rows, "calibration_positions": calibration})
    )
    held = independent_keys(path)
    assert len(held) == 9
    extra = sample(87, 2, held)
    assert held.isdisjoint(board_key(replay(row["moves"])) for row in extra)


def test_exact_top_three_accepts_ties_and_skips_timeouts():
    scores = [6, 6, 0, 0, -2, None, -3]
    rows = [
        {"scores": scores, "columns": [1, 0, 3]},
        {"scores": scores, "columns": [2, 0, 1]},
        {"scores": None, "columns": [0, 1, 2]},
    ]
    assert scores_for_top_three(rows) == {
        "optimal_in_top_three": [2, 2],
        "exact_top_three": [1, 2],
    }
