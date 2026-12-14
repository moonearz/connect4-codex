import pytest

torch = pytest.importorskip("torch")

from connect4.neural import PolicyValue, analyze_batched, encode  # noqa: E402
from connect4.solver import replay  # noqa: E402
from scripts.neural_pilot import board_key  # noqa: E402
from scripts.train_neural_distill import (  # noqa: E402
    batch_loss,
    child_boards,
    move_targets,
    tensors,  # noqa: E402
)


def test_oracle_labels_take_precedence_and_order_wins_draws_and_losses():
    row = {
        "teacher": [10, 9, 8, 7, 6, 5, None],
        "scores": [-2, -5, 0, 2, 5, 5, None],
    }
    scores = move_targets(row)
    assert scores[1] < scores[0] < scores[2] < scores[3] < scores[4]
    assert scores[4] == scores[5]
    assert scores[6] is None


def test_child_encoding_matches_engine_and_blocks_held_out_reflections():
    moves = [0, 2, 1, 4]
    game = replay(moves)
    child = game.play(3)
    batch = torch.tensor([encode(game)], dtype=torch.float32)
    assert child_boards(batch, torch.tensor([3])).tolist() == [encode(child)]

    row = {"moves": moves, "teacher": [0] * 7, "scores": None}
    reserved = {board_key(game.play(1))}
    data = tensors([row], reserved)
    assert not data.child_allowed[0, 1]
    assert not data.child_allowed[1, 5]
    assert data.child_allowed[0].sum() == 6


def test_batch_with_no_supervised_child_still_trains_root():
    game = replay([3, 2, 3, 2])
    boards = torch.tensor([encode(game)], dtype=torch.float32)
    targets = torch.tensor([[0.0] * 7])
    model = PolicyValue((16,))
    generator = torch.Generator().manual_seed(1)
    loss = batch_loss(
        model, boards, targets, torch.zeros_like(targets, dtype=torch.bool), generator
    )
    assert torch.isfinite(loss)
    loss.backward()
    assert model.policy.weight.grad is not None


def test_batched_analysis_catches_immediate_win_and_returns_legal_lines():
    model = PolicyValue((16,)).eval()
    game = replay([0, 1, 0, 1, 2, 1, 2])
    for depth in (1, 3):
        lines = analyze_batched(model, game, depth=depth, limit=7)
        assert lines[0] == {"column": 1, "line": (1,), "score": 1.0, "exact": False}
        assert {row["column"] for row in lines} == set(game.legal_moves())
        for row in lines:
            position = game
            for move in row["line"]:
                position = position.play(move)
            assert not row["exact"]
