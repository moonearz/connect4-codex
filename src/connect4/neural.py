"""Experimental PyTorch policy/value model and depth-bounded analysis."""

from functools import cache

import torch
from torch import nn

from connect4.agents import ordered
from connect4.analysis import WIN, rank_moves
from connect4.engine import COLS, ROWS
from connect4.tactics import tactical_moves

DEFAULT_WIDTHS = (96, 64)
CELL_MASKS = tuple(1 << (c * (ROWS + 1) + r) for r in range(ROWS) for c in range(COLS))


def encode(game):
    """Flatten two row-major planes: side to move, then its opponent."""
    return [
        int(bool(game.bits[player] & mask))
        for player in (game.turn, 1 - game.turn)
        for mask in CELL_MASKS
    ]


class PolicyValue(nn.Module):
    def __init__(self, widths=DEFAULT_WIDTHS):
        super().__init__()
        self.widths = tuple(widths)
        if not self.widths or any(
            type(width) is not int or width < 1 for width in self.widths
        ):
            raise ValueError("Specify positive layer widths.")
        layers = []
        previous = 2 * ROWS * COLS
        for width in self.widths:
            layers.extend((nn.Linear(previous, width), nn.ReLU()))
            previous = width
        self.shared = nn.Sequential(*layers)
        self.policy = nn.Linear(previous, COLS)
        self.value = nn.Sequential(nn.Linear(previous, 1), nn.Tanh())

    def forward(self, board):
        features = self.shared(board)
        return self.policy(features), self.value(features).squeeze(-1)


def load_model(path):
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if "weights" in checkpoint:
        model = PolicyValue(checkpoint["widths"])
        weights = checkpoint["weights"]
    else:
        model, weights = PolicyValue(), checkpoint
    model.load_state_dict(weights)
    return model.eval()


@torch.inference_mode()
def analyze(model, game, depth, limit=3):
    """Return playable lines and side-to-move estimates, never solver proofs."""
    if depth < 1:
        raise ValueError("Search depth must be positive.")

    @cache
    def predict(position):
        logits, value = model(torch.tensor(encode(position), dtype=torch.float32))
        return logits.tolist(), value.item()

    def move_order(position):
        moves = ordered(position)
        if len(moves) < 2:
            return moves
        logits, _ = predict(position)
        return sorted(moves, key=logits.__getitem__, reverse=True)

    ranked = rank_moves(
        game, depth, lambda position: predict(position)[1], move_order, move_order
    )
    return [
        {
            "column": line[0],
            "line": line,
            "score": (1.0 if score > 0 else -1.0) if abs(score) >= WIN else score,
            "exact": False,
        }
        for score, line in ranked[:limit]
    ]


@torch.inference_mode()
def analyze_batched(model, game, depth, limit=3):
    """Batch leaf inference for shallow, full-root tactical search."""
    if not 1 <= depth <= 4:
        raise ValueError("Batched search depth must be between one and four.")
    if game.terminal:
        return []

    root_ply = sum(game.heights)
    branches = {}
    resolutions = {}
    leaves = set()

    def collect(position, remaining):
        key = position, remaining
        if key in branches or key in resolutions:
            return
        ply = sum(position.heights) - root_ply
        if position.terminal:
            score = 0 if position.winner is None else -WIN + ply
            resolutions[key] = score, ()
            return
        candidates = tactical_moves(position)
        first = candidates[0]
        if position.play(first).winner is not None:
            resolutions[key] = WIN - ply - 1, (first,)
        elif remaining == 0:
            leaves.add(position)
        else:
            branches[key] = [(column, position.play(column)) for column in candidates]
            for _, child in branches[key]:
                collect(child, remaining - 1)

    roots = [(column, game.play(column)) for column in ordered(game)]
    for _, child in roots:
        collect(child, depth - 1)
    unique = [game, *leaves]
    policy, values = model(
        torch.tensor([encode(board) for board in unique], dtype=torch.float32)
    )
    predicted = dict(zip(unique, values.tolist(), strict=True))
    prior = policy[0].tolist()

    @cache
    def value(position, remaining):
        key = position, remaining
        if key in resolutions:
            return resolutions[key]
        if remaining == 0:
            return predicted[position], ()
        best_score, best_line = -float("inf"), ()
        for column, child in branches[key]:
            score, line = value(child, remaining - 1)
            if -score > best_score:
                best_score, best_line = -score, (column, *line)
        return best_score, best_line

    ranked = []
    for column, child in roots:
        score, line = value(child, depth - 1)
        ranked.append((-score, (column, *line)))
    ranked.sort(key=lambda row: (row[0], prior[row[1][0]]), reverse=True)
    return [
        {
            "column": line[0],
            "line": line,
            "score": max(-1.0, min(1.0, score)),
            "exact": False,
        }
        for score, line in ranked[:limit]
    ]
