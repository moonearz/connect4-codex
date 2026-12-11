"""Stateless web API: replay moves to validate every submitted position."""

import os
from secrets import randbits

from flask import Flask, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from connect4.agents import make_agent
from connect4.analysis import DEPTH, analyze_exact, analyze_position, evaluate_position
from connect4.engine import COLS, ROWS, Game


def replay(moves):
    if not isinstance(moves, list) or len(moves) > ROWS * COLS:
        raise ValueError("Send a list of up to 42 moves.")
    positions = [Game()]
    for move in moves:
        positions.append(positions[-1].play(move))
    return positions


def create_app():
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 4096
    app.config["EXACT_SOLVER_BINARY"] = os.environ.get("CONNECT4_EXACT_SOLVER")
    if os.environ.get("CONNECT4_BEHIND_PROXY") == "1":
        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=0, x_proto=1, x_host=0, x_port=0, x_prefix=1
        )

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.post("/api/analysis")
    def position_analysis():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Send a JSON object."), 400
        limit = data.get("limit", 3)
        if type(limit) is not int or not 1 <= limit <= COLS:
            return jsonify(error="Request between 1 and 7 lines."), 400
        moves = data.get("moves", [])
        try:
            game = replay(moves)[-1]
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        binary = app.config["EXACT_SOLVER_BINARY"]
        if binary:
            lines = analyze_exact(binary, moves, game, limit)
            if lines is not None:
                return jsonify(exact=True, depth=None, lines=lines)
        return jsonify(exact=False, depth=DEPTH, lines=analyze_position(game)[:limit])

    @app.post("/api/review")
    def game_review():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Send a JSON object."), 400
        try:
            positions = replay(data.get("moves"))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if not positions[-1].terminal:
            return jsonify(error="Finish the game before requesting a review."), 400
        start = data.get("start", 0)
        if type(start) is not int or not 0 <= start < len(positions) - 1:
            return jsonify(error="Invalid review starting position."), 400
        return jsonify(
            depth=DEPTH,
            positions=[
                {
                    **evaluate_position(game),
                    "board": game.board(),
                    "turn": game.turn,
                    "terminal": game.terminal,
                }
                for game in positions[start:]
            ],
        )

    @app.post("/api/game")
    def game_state():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Send a JSON object."), 400
        moves = data.get("moves", [])
        mode = data.get("mode", "human")
        difficulty = data.get("difficulty", "easy")
        human_player = data.get("human_player", 0)
        if (
            type(human_player) is not int
            or human_player not in (0, 1)
            or not isinstance(moves, list)
            or len(moves) > 42
            or mode not in ("human", "computer")
            or difficulty not in ("easy", "medium", "hard", "mcts", "learned")
        ):
            return jsonify(error="Invalid game settings."), 400
        try:
            game = replay(moves)[-1]
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        moves = moves.copy()
        if mode == "computer" and game.turn != human_player and not game.terminal:
            names = {
                "easy": "random",
                "medium": "minimax",
                "hard": "alphabeta",
                "mcts": "mcts",
                "learned": "learned",
            }
            move = make_agent(names[difficulty], seed=randbits(64)).choose(game)
            game = game.play(move)
            moves.append(move)
        return jsonify(
            board=game.board(),
            mode=mode,
            human_player=human_player,
            moves=moves,
            turn=game.turn,
            winner=game.winner,
            terminal=game.terminal,
            legal=list(game.legal_moves()),
        )

    return app
