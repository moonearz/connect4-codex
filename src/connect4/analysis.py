"""Depth-limited position analysis with scores from Red's perspective."""

from functools import lru_cache
from math import inf

from connect4.agents import evaluate, ordered
from connect4.engine import Game

DEPTH = 5
WIN = 100_000


def _search(game, depth, alpha, beta):
    if game.winner is not None:
        return -WIN - depth, ()
    if game.terminal:
        return 0, ()
    if depth == 0:
        return evaluate(game), ()

    best_score, best_line = -inf, ()
    for move in ordered(game):
        value, line = _search(game.play(move), depth - 1, -beta, -alpha)
        score = -value
        if score > best_score:
            best_score, best_line = score, (move, *line)
        alpha = max(alpha, score)
        if alpha >= beta:
            break
    return best_score, best_line


def _evaluation(game, score):
    red_score = score if game.turn == 0 else -score
    if abs(score) >= WIN:
        return {
            "score": None,
            "winner": 0 if red_score > 0 else 1,
            "win_in": DEPTH - (abs(score) - WIN),
        }
    return {"score": red_score, "winner": None, "win_in": None}


@lru_cache(maxsize=256)
def analyze_position(game: Game):
    """Score every legal first move with a full search window."""
    ranked = []
    for move in ordered(game):
        value, line = _search(game.play(move), DEPTH - 1, -inf, inf)
        ranked.append((-value, (move, *line)))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [
        {"column": line[0], "line": line, **_evaluation(game, score)}
        for score, line in ranked
    ]


@lru_cache(maxsize=512)
def evaluate_position(game: Game):
    """Evaluate the best continuation without ranking every root move."""
    score, _ = _search(game, DEPTH, -inf, inf)
    return _evaluation(game, score)
