"""Depth-limited position analysis with scores from Red's perspective."""

from functools import lru_cache
from math import inf
from threading import Lock
from time import monotonic

from connect4.agents import evaluate, ordered
from connect4.engine import COLS, ROWS, Game
from connect4.solver import ExactSolver, SolverError, SolverTimeout

DEPTH = 5
WIN = 100_000


def _search(game, depth, alpha, beta, evaluator=evaluate, move_order=ordered):
    if game.winner is not None:
        return -WIN - depth, ()
    if game.terminal:
        return 0, ()
    if depth == 0:
        return evaluator(game), ()

    best_score, best_line = -inf, ()
    for move in move_order(game):
        value, line = _search(
            game.play(move), depth - 1, -beta, -alpha, evaluator, move_order
        )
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


def rank_moves(game, depth, evaluator=evaluate, move_order=ordered, root_order=ordered):
    """Score every legal first move with a full search window."""
    ranked = []
    for move in root_order(game):
        value, line = _search(
            game.play(move), depth - 1, -inf, inf, evaluator, move_order
        )
        ranked.append((-value, (move, *line)))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked


@lru_cache(maxsize=256)
def analyze_position(game: Game):
    return [
        {"column": line[0], "line": line, **_evaluation(game, score)}
        for score, line in rank_moves(game, DEPTH)
    ]


@lru_cache(maxsize=512)
def evaluate_position(game: Game):
    """Evaluate the best continuation without ranking every root move."""
    score, _ = _search(game, DEPTH, -inf, inf)
    return _evaluation(game, score)


_EXACT_SLOT = Lock()
EXACT_BUDGET = 1.0


def analyze_exact(binary, moves, game, limit):
    """Rank moves exactly and extend proven lines within one request budget."""
    if game.terminal or not _EXACT_SLOT.acquire(blocking=False):
        return None
    deadline = monotonic() + EXACT_BUDGET
    try:
        solver = ExactSolver(binary)

        def solve(sequence):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise SolverTimeout("Exact analysis budget exhausted.")
            solver.timeout = remaining
            return solver.analyze(sequence)

        scores = solve(moves).scores
        ranked = sorted(ordered(game), key=scores.__getitem__, reverse=True)
        lines = []
        for column in ranked[:limit]:
            score = scores[column]
            winner = None if score == 0 else game.turn if score > 0 else 1 - game.turn
            # Pons's score magnitude is 22 minus the winner's final disc count.
            win_in = (
                None
                if winner is None
                else ROWS * COLS + 2 - 2 * abs(score) - (1 - winner) - len(moves)
            )
            line = [column]
            position = game.play(column)
            while len(line) < DEPTH and not position.terminal:
                try:
                    reply = solve([*moves, *line]).choose()
                except SolverError:
                    break
                line.append(reply)
                position = position.play(reply)
            lines.append(
                {
                    "column": column,
                    "line": line,
                    "score": 0 if winner is None else None,
                    "winner": winner,
                    "win_in": win_in,
                }
            )
        return lines
    except (FileNotFoundError, SolverError):
        return None
    finally:
        _EXACT_SLOT.release()
