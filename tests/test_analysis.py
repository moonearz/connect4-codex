from connect4.web import create_app


def test_analysis_ranks_winning_move_and_reports_playable_lines():
    client = create_app().test_client()
    moves = [0, 1, 0, 1, 0, 2]
    response = client.post("/api/analysis", json={"moves": moves, "limit": 3})
    assert response.status_code == 200
    lines = response.json["lines"]
    assert len(lines) == 3
    assert lines[0] == {
        "column": 0,
        "line": [0],
        "score": None,
        "winner": 0,
        "win_in": 1,
    }
    for line in lines:
        assert line["line"][0] == line["column"]
        played = client.post("/api/game", json={"moves": moves + line["line"]})
        assert played.status_code == 200


def test_yellow_can_have_best_winning_move():
    client = create_app().test_client()
    response = client.post(
        "/api/analysis", json={"moves": [0, 1, 0, 1, 2, 1, 2], "limit": 1}
    )
    assert response.json["lines"][0]["winner"] == 1


def test_analysis_rejects_invalid_input_and_handles_terminal_positions():
    client = create_app().test_client()
    for data in ({"limit": True}, {"limit": 8}, {"moves": [False]}, {"moves": [-1]}):
        assert client.post("/api/analysis", json=data).status_code == 400
    moves = [0, 1, 0, 1, 0, 2, 0]
    assert client.post("/api/analysis", json={"moves": moves}).json["lines"] == []
    assert client.post("/api/analysis", json={"moves": moves + [3]}).status_code == 400


def test_review_includes_start_all_moves_and_final_evaluation():
    client = create_app().test_client()
    moves = [0, 1, 0, 1, 0, 2, 0]
    response = client.post("/api/review", json={"moves": moves})
    assert response.status_code == 200
    positions = response.json["positions"]
    assert len(positions) == len(moves) + 1
    assert not any(cell for row in positions[0]["board"] for cell in row)
    assert positions[1]["board"][-1][0] == 1
    assert positions[-2]["win_in"] == 1
    assert positions[-1]["terminal"]
    assert positions[-1]["winner"] == 0
    assert positions[-1]["win_in"] == 0

    for index in (0, 1, 5, 6):
        best = client.post(
            "/api/analysis", json={"moves": moves[:index], "limit": 1}
        ).json["lines"][0]
        for field in ("score", "winner", "win_in"):
            assert positions[index][field] == best[field]


def test_review_requires_a_complete_valid_game():
    client = create_app().test_client()
    for moves in (None, [0], [0, 1, 0, 1, 0, 2, 0, 3]):
        assert client.post("/api/review", json={"moves": moves}).status_code == 400


def test_review_shows_final_yellow_win():
    client = create_app().test_client()
    response = client.post("/api/review", json={"moves": [0, 1, 0, 1, 2, 1, 2, 1]})
    assert response.json["positions"][-1]["winner"] == 1


def test_review_starts_at_custom_position():
    client = create_app().test_client()
    moves = [0, 1, 0, 1, 0, 2, 0]
    response = client.post("/api/review", json={"moves": moves, "start": 6})
    assert response.status_code == 200
    start, end = response.json["positions"]
    assert start["win_in"] == 1
    assert not start["terminal"]
    assert end["terminal"]
    for bad_start in (True, -1, 7):
        bad = client.post("/api/review", json={"moves": moves, "start": bad_start})
        assert bad.status_code == 400


def test_exact_analysis_ranks_all_moves_and_keeps_proven_prefix(monkeypatch):
    from connect4.solver import Analysis, ExactSolver, SolverTimeout

    def analyze(self, moves):
        if len(moves) == 6:
            return Analysis((18, 0, 0, 0, 0, 0, 0))
        raise SolverTimeout("test timeout")

    monkeypatch.setattr(ExactSolver, "analyze", analyze)
    monkeypatch.setenv("CONNECT4_EXACT_SOLVER", __file__)
    client = create_app().test_client()
    response = client.post(
        "/api/analysis", json={"moves": [0, 1, 0, 1, 0, 2], "limit": 2}
    )
    assert response.json["exact"]
    first, second = response.json["lines"]
    assert first["column"] == 0
    assert first["winner"] == 0 and first["win_in"] == 1
    assert second["line"] == [3]
    assert second["score"] == 0


def test_unavailable_exact_solver_falls_back_to_estimate(monkeypatch, tmp_path):
    monkeypatch.setenv("CONNECT4_EXACT_SOLVER", str(tmp_path / "missing"))
    client = create_app().test_client()
    response = client.post("/api/analysis", json={"moves": [], "limit": 1})
    assert response.status_code == 200
    assert response.json["exact"] is False
    assert response.json["depth"] == 5
    assert len(response.json["lines"]) == 1
