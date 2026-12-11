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
