"""Train policy/value networks on all legal move scores and resulting positions."""

import argparse
import gzip
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, perf_counter

import torch
from torch.nn import functional as F

from connect4.engine import COLS, ROWS
from connect4.neural import PolicyValue, encode
from connect4.solver import replay
from scripts.neural_distill_data import prior_reservations
from scripts.neural_holdout import save_json
from scripts.neural_pilot import board_key, independent_keys

WIDTHS = {
    "control": (192, 128, 96),
    "large": (1024, 1024, 1024, 1024, 512),
    "extra_large": (1536, 1536, 1536, 1536, 1536, 768),
}


def move_targets(row):
    exact = row["scores"]
    if exact is not None:
        return [
            None
            if score is None
            else math.copysign(0.65 + abs(score) / 100, score)
            if score
            else 0.0
            for score in exact
        ]
    return [
        None
        if score is None
        else math.copysign(0.65 + (abs(score) - 99_958) / 200, score)
        if abs(score) > 50_000
        else 0.60 * math.tanh(score / 1000)
        for score in row["teacher"]
    ]


@dataclass
class Data:
    boards: torch.Tensor
    targets: torch.Tensor
    weighted: torch.Tensor
    child_allowed: torch.Tensor


def tensors(rows, reserved=frozenset()):
    boards, targets, weights, children = [], [], [], []
    for row in rows:
        game = replay(row["moves"])
        board = encode(game)
        scores = [
            target if target is not None else -2.0 for target in move_targets(row)
        ]
        boards.extend(
            (
                board,
                [
                    value
                    for start in range(0, 2 * ROWS * COLS, COLS)
                    for value in reversed(board[start : start + COLS])
                ],
            )
        )
        targets.extend((scores, scores[::-1]))
        child_allowed = [
            c in game.legal_moves() and board_key(game.play(c)) not in reserved
            for c in range(COLS)
        ]
        children.extend((child_allowed, child_allowed[::-1]))
        weight = 5 if row["scores"] is not None else 1
        weights.extend((weight, weight))
    return Data(
        torch.tensor(boards, dtype=torch.float32),
        torch.tensor(targets, dtype=torch.float32),
        torch.tensor(weights, dtype=torch.float32),
        torch.tensor(children, dtype=torch.bool),
    )


def child_boards(boards, columns):
    shaped = boards.reshape(-1, 2, ROWS, COLS)
    indices = torch.arange(len(boards))
    heights = shaped.sum(dim=(1, 2)).long()[indices, columns]
    child = shaped.flip(1)
    child[indices, 1, heights, columns] = 1
    return child.reshape(-1, 2 * ROWS * COLS)


def policy_loss(logits, targets):
    legal = targets > -2
    best = targets.max(dim=1, keepdim=True).values
    desired = ((targets - best) / 0.2).masked_fill(~legal, -1e9).softmax(dim=1)
    masked = logits.masked_fill(~legal, -1e9)
    cross_entropy = F.cross_entropy(masked, desired)
    gaps = targets.unsqueeze(2) - targets.unsqueeze(1)
    valuable = (gaps > 0) & legal.unsqueeze(2) & legal.unsqueeze(1)
    weight = gaps.masked_fill(~valuable, 0).sqrt()
    differences = logits.unsqueeze(2) - logits.unsqueeze(1)
    ranking = (F.softplus(-differences) * weight).sum() / weight.sum().clamp_min(1)
    return cross_entropy + 0.7 * ranking


def batch_loss(model, boards, targets, child_allowed, generator):
    legal = targets > -2
    supervised = child_allowed.any(dim=1)
    sample_mask = torch.where(supervised[:, None], child_allowed, legal)
    columns = torch.multinomial(sample_mask.float(), 1, generator=generator).squeeze(1)
    children = child_boards(boards, columns)
    policy, value = model(torch.cat((boards, children), dim=0))
    root_value, child_value = value.chunk(2)
    q_best = targets.max(dim=1).values
    q_chosen = targets.gather(1, columns.unsqueeze(1)).squeeze(1)
    return (
        policy_loss(policy[: len(boards)], targets)
        + 1.5 * F.smooth_l1_loss(root_value, q_best)
        + 1.5
        * (
            F.smooth_l1_loss(child_value, -q_chosen, reduction="none") * supervised
        ).sum()
        / supervised.sum().clamp_min(1)
    )


@torch.inference_mode()
def dev_metrics(model, dev):
    queries = correct = 0
    regrets, squared = 0.0, 0.0
    for boards, targets in zip(
        dev.boards.split(256), dev.targets.split(256), strict=True
    ):
        logits, value = model(boards)
        column = logits.masked_fill(targets == -2, -1e9).argmax(dim=1)
        chosen = targets.gather(1, column[:, None]).squeeze(1)
        best = targets.max(dim=1).values
        correct += int((chosen == best).sum())
        regrets += float((best - chosen).sum())
        squared += float((value - best).square().sum())
        queries += len(boards)
    return {
        "agreement": correct / queries,
        "regret": regrets / queries,
        "value_mse": squared / queries,
    }


def train(name, data, dev, output, args, deadline):
    torch.manual_seed(args.seed)
    model = PolicyValue(WIDTHS[name])
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=0.001, weight_decay=0.02, fused=name == "extra_large"
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=args.steps, eta_min=0.0001
    )
    generator = torch.Generator().manual_seed(args.seed)
    batches = torch.multinomial(
        data.weighted, args.steps * args.batch, replacement=True, generator=generator
    )
    best_loss = math.inf
    records = []
    start = perf_counter()
    trained = 0
    for step, batch in enumerate(batches.view(-1, args.batch), start=1):
        if monotonic() >= deadline:
            break
        model.train()
        loss = batch_loss(
            model,
            data.boards[batch],
            data.targets[batch],
            data.child_allowed[batch],
            generator,
        )
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
        scheduler.step()
        trained = step
        if step == args.steps or step % args.checkpoint_every == 0 or step == 1:
            if args.keep_latest:
                torch.save(
                    {"widths": model.widths, "weights": model.state_dict()},
                    output / f"{name}-latest.pt",
                )
            dev_result = dev_metrics(model.eval(), dev)
            criterion = dev_result["regret"] + 0.5 * dev_result["value_mse"]
            records.append(dict(step=step, train_loss=loss.item(), **dev_result))
            if criterion < best_loss:
                best_loss = criterion
                torch.save(
                    {"widths": model.widths, "weights": model.state_dict()},
                    output / f"{name}.pt",
                )
            print(
                f"{name} step {step:,}/{args.steps:,}: "
                f"dev regret {dev_result['regret']:.3f}, "
                f"value MSE {dev_result['value_mse']:.3f}, "
                f"elapsed {perf_counter() - start:.0f}s",
                flush=True,
            )
    if not trained:
        raise TimeoutError("No fitting steps completed.")
    return {
        "parameters": sum(param.numel() for param in model.parameters()),
        "widths": model.widths,
        "fused_adamw": name == "extra_large",
        "steps": trained,
        "seconds": perf_counter() - start,
        "selected_step": min(records, key=lambda r: r["regret"] + 0.5 * r["value_mse"])[
            "step"
        ],
        "records": records,
    }


def probe(threads, batch, names):
    torch.set_num_threads(threads)
    torch.manual_seed(320812)
    generator = torch.Generator().manual_seed(320812)
    boards = torch.zeros(batch, 2 * ROWS * COLS)
    targets = torch.rand(batch, COLS) * 2 - 1
    for name in names:
        model = PolicyValue(WIDTHS[name])
        optimizer = torch.optim.AdamW(model.parameters(), lr=0.001)
        start = perf_counter()
        for _ in range(40):
            optimizer.zero_grad(set_to_none=True)
            batch_loss(model, boards, targets, targets > -2, generator).backward()
            optimizer.step()
        duration = perf_counter() - start
        print(f"{name}: 40 batches in {duration:.2f}s, {duration / 40:.3f}s/step.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--corpus", type=Path)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument(
        "--models", nargs="+", choices=WIDTHS, default=["control", "large"]
    )
    parser.add_argument("--steps", type=int, default=8000)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--batch", type=int, default=128)
    parser.add_argument("--seed", type=int, default=320813)
    parser.add_argument("--checkpoint-every", type=int, default=500)
    parser.add_argument("--budget", type=float, default=4200)
    parser.add_argument("--keep-latest", action="store_true")
    args = parser.parse_args()
    if min(args.steps, args.threads, args.batch, args.checkpoint_every) < 1:
        parser.error(
            "Steps, threads, batch size and checkpoint interval must be positive."
        )
    if not math.isfinite(args.budget) or args.budget <= 0:
        parser.error("Budget must be finite and positive.")
    if args.probe:
        probe(args.threads, args.batch, args.models)
        return
    if args.data is None or args.output is None or args.corpus is None:
        parser.error("Fitting requires --data, --corpus, and --output.")
    torch.set_num_threads(args.threads)
    torch.use_deterministic_algorithms(True)
    deadline = monotonic() + args.budget
    with gzip.open(args.data, "rt") as stream:
        rows = [json.loads(line) for line in stream]
    dev_rows = [row for row in rows if row["split"] == "dev"]
    reserved = prior_reservations() | independent_keys(args.corpus)
    reserved.update(board_key(replay(row["moves"])) for row in dev_rows)
    train_rows = [row for row in rows if row["split"] == "train"]
    data = tensors(train_rows, reserved)
    dev = tensors(dev_rows)
    args.output.mkdir(parents=True, exist_ok=True)
    report = {}
    for name in args.models:
        print(f"Fitting {name} on {len(data.boards):,} reflected examples.", flush=True)
        report[name] = train(name, data, dev, args.output, args, deadline)
        save_json(
            {
                "data_sha256": hashlib.sha256(args.data.read_bytes()).hexdigest(),
                "corpus_sha256": hashlib.sha256(args.corpus.read_bytes()).hexdigest(),
                "masked_child_targets": int(
                    ((data.targets > -2) & ~data.child_allowed).sum()
                ),
                "torch": torch.__version__,
                "seed": args.seed,
                "batch": args.batch,
                "threads": args.threads,
                "models": report,
            },
            args.output / "training-report.json",
        )


if __name__ == "__main__":
    main()
