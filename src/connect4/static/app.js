const $ = (id) => document.getElementById(id);
let moves = [],
  state = null,
  busy = false,
  generation = 0,
  analysisMode = false,
  savedGame = null,
  analysisRequest = null;
for (let c = 0; c < 7; c++) {
  const button = document.createElement("button");
  button.textContent = "↓";
  button.disabled = true;
  button.setAttribute("aria-label", `Drop disc in column ${c + 1}`);
  button.addEventListener("click", () => update([...moves, c]));
  $("columns").append(button);
}
function render() {
  $("board").replaceChildren();
  for (const [r, row] of state.board.entries())
    for (const [c, value] of row.entries()) {
      const cell = document.createElement("div");
      cell.className = `cell p${value}`;
      cell.setAttribute(
        "aria-label",
        `Row ${r + 1}, column ${c + 1}: ${value ? "player " + value : "empty"}`,
      );
      $("board").append(cell);
    }
  $("analysis-toggle").disabled = busy;
  $("analysis-back").disabled = busy || !moves.length;
  const computer = state.mode === "computer";
  const playerName = (player) =>
    computer
      ? player === state.human_player
        ? "You"
        : "Computer"
      : `Player ${player + 1}`;
  $("first-label").textContent = `${playerName(0)} · Red`;
  $("second-label").textContent = `${playerName(1)} · Yellow`;
  $("status").textContent = state.terminal
    ? state.winner === null
      ? "Draw"
      : computer && state.winner === state.human_player
        ? "You win!"
        : `${playerName(state.winner)} wins!`
    : computer && state.turn === state.human_player
      ? "Your turn"
      : `${playerName(state.turn)} to move`;
  $("counter").textContent = state.terminal
    ? `${moves.length} moves`
    : `Move ${moves.length + 1}`;
  Array.from($("columns").children).forEach(
    (b, c) =>
      (b.disabled =
        busy ||
        !state.legal.includes(c) ||
        (computer && state.turn !== state.human_player)),
  );
}
async function update(next, reset = false) {
  if (busy && !reset) return;
  const token = ++generation;
  clearAnalysis();
  busy = true;
  $("error").textContent = "";
  if (state) render();
  $("status").textContent =
    !analysisMode && $("mode").value === "computer"
      ? "Computer is thinking…"
      : "Loading…";
  try {
    const response = await fetch(
      document.querySelector("main").dataset.gameUrl,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          moves: next,
          mode: analysisMode ? "human" : $("mode").value,
          difficulty: $("difficulty").value,
          human_player: Number($("seat").value),
        }),
      },
    );
    const data = await response.json();
    if (token !== generation) return;
    if (!response.ok) throw new Error(data.error || "Unable to update game.");
    state = data;
    moves = data.moves;
  } catch (error) {
    if (token === generation) $("error").textContent = error.message;
  } finally {
    if (token === generation) {
      busy = false;
      if (state) render();
      if (analysisMode && state) showAnalysis();
    }
  }
}
$("reset").onclick = () => update([], true);
$("mode").onchange = () => {
  $("difficulty").disabled = $("mode").value === "human";
  $("seat-field").hidden = $("mode").value === "human";
  update([], true);
};
$("difficulty").onchange = () => update([], true);
$("seat").onchange = () => update([], true);
function clearAnalysis() {
  analysisRequest?.abort();
  $("analysis-lines").replaceChildren();
  $("analysis-status").textContent = "";
}

function formatEvaluation({ score, winner, win_in }) {
  if (winner !== null) {
    const color = winner === 0 ? "Red" : "Yellow";
    return win_in === 0
      ? `${color} wins`
      : `${color} wins in ${win_in} ${win_in === 1 ? "move" : "moves"}`;
  }
  return score > 0 ? `+${score}` : String(score);
}

async function showAnalysis() {
  clearAnalysis();
  if (state.terminal) {
    $("analysis-status").textContent = "Game over. Go back to analyze a position.";
    return;
  }

  const controller = new AbortController();
  analysisRequest = controller;
  $("analysis-status").textContent = "Analyzing position…";
  try {
    const response = await fetch(document.querySelector("main").dataset.analysisUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ moves, limit: Number($("analysis-limit").value) }),
      signal: controller.signal,
    });
    const data = await response.json();
    if (controller.signal.aborted) return;
    if (!response.ok) throw new Error(data.error || "Analysis failed.");
    $("analysis-status").textContent =
      `Depth ${data.depth} · Positive favors Red, negative favors Yellow`;
    for (const line of data.lines) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.className = "analysis-line";
      button.textContent =
        `${formatEvaluation(line)} · ${line.line.map((c) => c + 1).join(" → ")}`;
      button.title = "Play this continuation (column numbers)";
      button.addEventListener("click", () => update([...moves, ...line.line]));
      item.append(button);
      $("analysis-lines").append(item);
    }
  } catch (error) {
    if (!controller.signal.aborted) $("analysis-status").textContent = error.message;
  }
}

$("analysis-toggle").onclick = () => {
  if (!state || busy) return;
  analysisMode = !analysisMode;
  $("analysis-toggle").setAttribute("aria-pressed", String(analysisMode));
  $("analysis").hidden = !analysisMode;
  $("mode").disabled = analysisMode;
  $("difficulty").disabled = analysisMode || $("mode").value === "human";
  $("seat").disabled = analysisMode;
  $("reset").textContent = analysisMode ? "Clear analysis board" : "New game";
  if (analysisMode) {
    savedGame = state;
    state = { ...state, mode: "human" };
    render();
    showAnalysis();
  } else {
    clearAnalysis();
    state = savedGame;
    moves = state.moves;
    savedGame = null;
    render();
  }
};
$("analysis-back").onclick = () => update(moves.slice(0, -1));
$("analysis-limit").onchange = () => {
  if (!busy) showAnalysis();
};
update([]);
