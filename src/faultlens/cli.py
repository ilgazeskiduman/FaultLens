import argparse
import json
from pathlib import Path

from .report import demo


def nonnegative(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be nonnegative")
    return number


def main() -> None:
    parser = argparse.ArgumentParser(prog="faultlens")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("demo", help="Replay and evaluate one synthetic incident")
    run.add_argument("--policy", choices=("fixed", "random"), default="fixed")
    run.add_argument("--seed", type=int, default=7)
    run.add_argument("--credits", type=nonnegative, default=8)
    run.add_argument("--queries", type=nonnegative, default=8)
    run.add_argument("--empty", action="store_true")
    run.add_argument("--out", type=Path, default=Path("artifacts/demo"))
    audit = commands.add_parser("audit", help="Audit ten pinned RE1-OB training cases")
    audit.add_argument("--fetch", action="store_true", help="Download the archive if absent")
    benchmark = commands.add_parser(
        "benchmark", help="Compare paired baselines on RE1-OB train only"
    )
    benchmark.add_argument("--out", type=Path, default=Path("artifacts/re1-training"))
    tabular = commands.add_parser(
        "tabular", help="Grouped out-of-fold comparison on RE1-OB train only"
    )
    tabular.add_argument("--out", type=Path, default=Path("artifacts/tabular"))
    temporal = commands.add_parser("temporal", help="Masked temporal ablation on RE1-OB train only")
    temporal.add_argument("--out", type=Path, default=Path("artifacts/temporal"))
    graph = commands.add_parser("graph", help="Audit trace support and run RE2-OB GraphSAGE")
    graph.add_argument("--out", type=Path, default=Path("artifacts/graph"))
    graph.add_argument("--fetch", action="store_true", help="Fetch missing pinned Parquet files")
    graph.add_argument("--inventory", action="store_true", help="Read the suite index only")
    transfer = commands.add_parser(
        "transfer", help="Transfer frozen RE2-OB rankers to RE2-TT train"
    )
    transfer.add_argument("--out", type=Path, default=Path("artifacts/transfer"))
    transfer.add_argument(
        "--fetch", action="store_true", help="Fetch missing source and target training files"
    )
    local = commands.add_parser(
        "in-domain", help="Compare grouped Train Ticket fits with frozen transfer"
    )
    local.add_argument("--out", type=Path, default=Path("artifacts/in-domain"))
    local.add_argument(
        "--fetch", action="store_true", help="Fetch missing training files for both systems"
    )
    baselines = commands.add_parser("tt-baselines", help="Compare five local Train Ticket rankers")
    baselines.add_argument("--out", type=Path, default=Path("artifacts/tt-baselines"))
    baselines.add_argument(
        "--fetch", action="store_true", help="Fetch missing Train Ticket training files"
    )
    budgets = commands.add_parser(
        "tt-budgets", help="Plot Train Ticket accuracy versus CPU query cost"
    )
    budgets.add_argument("--out", type=Path, default=Path("artifacts/tt-budgets"))
    budgets.add_argument(
        "--fetch", action="store_true", help="Fetch missing Train Ticket training files"
    )
    policies = commands.add_parser(
        "tt-policies", help="Compare graph-guided and random Train Ticket queries"
    )
    policies.add_argument("--out", type=Path, default=Path("artifacts/tt-policies"))
    policies.add_argument(
        "--fetch", action="store_true", help="Fetch missing Train Ticket training files"
    )
    retrain = commands.add_parser(
        "tt-retrain", help="Refit Train Ticket models on graph-guided queries"
    )
    retrain.add_argument("--out", type=Path, default=Path("artifacts/tt-retrain"))
    retrain.add_argument(
        "--fetch", action="store_true", help="Fetch missing files to build the Sprint 10 reference"
    )
    utility = commands.add_parser("tt-utility", help="Learn one-step Train Ticket CPU query values")
    utility.add_argument("--out", type=Path, default=Path("artifacts/tt-utility"))
    utility.add_argument(
        "--fetch", action="store_true", help="Fetch missing Train Ticket training files"
    )
    held_root = commands.add_parser(
        "tt-held-root", help="Hold out one injected Train Ticket service at a time"
    )
    held_root.add_argument("--out", type=Path, default=Path("artifacts/tt-held-root"))
    held_root.add_argument(
        "--fetch", action="store_true", help="Fetch missing Train Ticket training files"
    )
    explore = commands.add_parser(
        "tt-explore", help="Compare controlled exploration with frozen Utility"
    )
    explore.add_argument("--out", type=Path, default=Path("artifacts/tt-explore"))
    explore.add_argument(
        "--fetch", action="store_true", help="Fetch missing Train Ticket training files"
    )
    sparse = commands.add_parser(
        "tt-sparse", help="Explore isolated and low-degree Train Ticket services"
    )
    sparse.add_argument("--out", type=Path, default=Path("artifacts/tt-sparse"))
    sparse.add_argument(
        "--fetch", action="store_true", help="Fetch missing Train Ticket training files"
    )
    fusion = commands.add_parser(
        "tt-fusion", help="Compare richer GraphSAGE and BARO on the same Sparse purchases"
    )
    fusion.add_argument("--out", type=Path, default=Path("artifacts/tt-fusion"))
    fusion.add_argument(
        "--fetch", action="store_true", help="Fetch missing Train Ticket training files"
    )
    multi = commands.add_parser(
        "tt-multimodal", help="Rank Train Ticket services with CPU, latency and completed spans"
    )
    multi.add_argument("--out", type=Path, default=Path("artifacts/tt-multimodal"))
    multi.add_argument("--fetch", action="store_true", help="Fetch missing training files")
    adaptive = commands.add_parser(
        "tt-adaptive", help="Adapt Train Ticket telemetry purchases to paid evidence"
    )
    adaptive.add_argument("--out", type=Path)
    adaptive.add_argument(
        "--relay-check", action="store_true", help="Run the separate eight-query relay follow-up"
    )
    adaptive.add_argument("--fetch", action="store_true", help="Fetch missing training files")
    net = commands.add_parser(
        "network", help="Compare call-gap probes on Train Ticket and Online Boutique"
    )
    net.add_argument("--out", type=Path, default=Path("artifacts/network"))
    net.add_argument("--fetch", action="store_true", help="Fetch missing training files")
    cov = commands.add_parser(
        "coverage", help="Measure low-traffic leaf coverage and historical edge sensitivity"
    )
    cov.add_argument("--out", type=Path, default=Path("artifacts/coverage"))
    cov.add_argument("--fetch", action="store_true", help="Fetch missing training files")
    stop = commands.add_parser(
        "stopping", help="Compare adaptive stopping with fixed Sprint 20 budgets"
    )
    stop.add_argument("--out", type=Path, default=Path("artifacts/stopping"))
    stop.add_argument("--fetch", action="store_true", help="Fetch missing training files")
    validation = commands.add_parser(
        "validation", help="Validate frozen stopping under telemetry outages"
    )
    validation.add_argument("--out", type=Path, default=Path("artifacts/validation"))
    validation.add_argument(
        "--fetch", action="store_true", help="Fetch pinned train and validation files"
    )
    latency = commands.add_parser(
        "latency", help="Compare early latency and trace probes with adaptive stopping"
    )
    latency.add_argument("--out", type=Path, default=Path("artifacts/latency"))
    latency.add_argument(
        "--fetch", action="store_true", help="Fetch pinned train and validation files"
    )
    loss = commands.add_parser(
        "loss", help="Compare shared callee probes and span peaks with Sprint 23"
    )
    loss.add_argument("--out", type=Path, default=Path("artifacts/loss"))
    loss.add_argument(
        "--fetch", action="store_true", help="Fetch pinned train and validation files"
    )
    confidence = commands.add_parser(
        "confidence", help="Calibrate frozen Sprint 24 rankings and measure terminal coverage"
    )
    confidence.add_argument("--out", type=Path, default=Path("artifacts/confidence"))
    confidence.add_argument(
        "--fetch", action="store_true", help="Fetch pinned train, validation and calibration data"
    )
    corroborate = commands.add_parser(
        "corroborate", help="Check shared delays, rising CPU and confidence against Sprint 25"
    )
    corroborate.add_argument("--out", type=Path, default=Path("artifacts/corroboration"))
    corroborate.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch pinned RE2 train, validation and calibration files",
    )
    stability = commands.add_parser(
        "stability", help="Audit ranking reversals on the Sprint 26 purchases"
    )
    stability.add_argument("--out", type=Path, default=Path("artifacts/stability"))
    stability.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch pinned RE2 train, validation and calibration files",
    )
    resilience = commands.add_parser(
        "resilience",
        help="Stress Sprint 26 and 27 with missing graphs, telemetry and independent delays",
    )
    resilience.add_argument("--out", type=Path, default=Path("artifacts/resilience"))
    resilience.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch pinned RE2 train, validation and calibration files",
    )
    recovery = commands.add_parser(
        "recovery", help="Compare adaptive outage recovery against Sprint 28"
    )
    recovery.add_argument("--out", type=Path, default=Path("artifacts/recovery"))
    recovery.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch pinned RE2 train, validation and calibration files",
    )
    guard = commands.add_parser(
        "guard", help="Audit late ranking changes and reserve relay evidence under outages"
    )
    guard.add_argument("--out", type=Path, default=Path("artifacts/guard"))
    guard.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch pinned RE2 train, validation and calibration files",
    )
    packet = commands.add_parser(
        "packet", help="Audit paid backup probes for packet loss against Sprint 30"
    )
    packet.add_argument("--out", type=Path, default=Path("artifacts/packet"))
    packet.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch pinned RE2 train, validation and calibration files",
    )
    leaf = commands.add_parser("leaf", help="Compare leaf timing with Sprint 31 under CPU loss")
    leaf.add_argument("--out", type=Path)
    leaf.add_argument(
        "--relative",
        action="store_true",
        help="Run the separate relative CPU check on identical purchases",
    )
    leaf.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch pinned RE2 train, validation and calibration files",
    )
    resource = commands.add_parser(
        "resource", help="Compare sparse memory and downstream CPU evidence with Sprint 32"
    )
    resource.add_argument("--out", type=Path, default=Path("artifacts/resource"))
    resource.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch pinned RE2 train, validation and calibration files",
    )
    args = parser.parse_args()
    if args.command == "resource":
        from .resource_eval import run_resource

        result = run_resource(args.out, args.fetch)
    elif args.command == "leaf":
        from .leaf_eval import run_leaf

        out = args.out or Path("artifacts/leaf-relative" if args.relative else "artifacts/leaf")
        result = run_leaf(out, args.fetch, relative=args.relative)
    elif args.command == "packet":
        from .packet_eval import run_packet

        result = run_packet(args.out, args.fetch)
    elif args.command == "guard":
        from .guard_eval import run_guard

        result = run_guard(args.out, args.fetch)
    elif args.command == "recovery":
        from .recovery_eval import run_recovery

        result = run_recovery(args.out, args.fetch)
    elif args.command == "resilience":
        from .resilience import run_resilience

        result = run_resilience(args.out, args.fetch)
    elif args.command == "stability":
        from .stability_eval import run_stability

        result = run_stability(args.out, args.fetch)
    elif args.command == "corroborate":
        from .corroboration_eval import run_corroboration

        result = run_corroboration(args.out, args.fetch)
    elif args.command == "confidence":
        from .confidence_eval import run_confidence

        result = run_confidence(args.out, args.fetch)
    elif args.command == "loss":
        from .loss_eval import run_loss

        result = run_loss(args.out, args.fetch)
    elif args.command == "latency":
        from .latency_eval import run_latency

        result = run_latency(args.out, args.fetch)
    elif args.command == "validation":
        from .validation import run_validation

        result = run_validation(args.out, args.fetch)
    elif args.command == "stopping":
        from .stopping_eval import run_stopping

        result = run_stopping(args.out, args.fetch)
    elif args.command == "coverage":
        from .coverage_eval import run_coverage

        result = run_coverage(args.out, args.fetch)
    elif args.command == "network":
        from .network_eval import run_network

        result = run_network(args.out, args.fetch)
    elif args.command == "tt-adaptive":
        from .tt_adaptive import run_adaptive

        folder = "tt-relay" if args.relay_check else "tt-adaptive"
        result = run_adaptive(
            args.out or Path("artifacts") / folder, args.fetch, relay_check=args.relay_check
        )
    elif args.command == "tt-multimodal":
        from .tt_multimodal import run_multimodal

        result = run_multimodal(args.out, args.fetch)
    elif args.command == "tt-fusion":
        from .tt_fusion import run_fusion

        result = run_fusion(args.out, args.fetch)
    elif args.command == "tt-sparse":
        from .tt_sparse import run_sparse

        result = run_sparse(args.out, args.fetch)
    elif args.command == "tt-explore":
        from .tt_explore import run_explore

        result = run_explore(args.out, args.fetch)
    elif args.command == "tt-held-root":
        from .tt_held_root import run_held_root

        result = run_held_root(args.out, args.fetch)
    elif args.command == "tt-utility":
        from .tt_utility import run_utility

        result = run_utility(args.out, args.fetch)
    elif args.command == "tt-retrain":
        from .tt_retrain import run_retrain

        result = run_retrain(args.out, args.fetch)
    elif args.command == "tt-policies":
        from .tt_policies import run_policies

        result = run_policies(args.out, args.fetch)
    elif args.command == "tt-budgets":
        from .tt_budgets import run_budgets

        result = run_budgets(args.out, args.fetch)
    elif args.command == "tt-baselines":
        from .tt_baselines import run_baselines

        result = run_baselines(args.out, args.fetch)
    elif args.command == "in-domain":
        from .in_domain import run_in_domain

        result = run_in_domain(args.out, args.fetch)
    elif args.command == "transfer":
        from .transfer import run_transfer

        result = run_transfer(args.out, args.fetch)
    elif args.command == "graph":
        from .graph_eval import run_graph

        result = run_graph(args.out, args.fetch, args.inventory)
    elif args.command == "temporal":
        from .temporal_eval import run_temporal

        result = run_temporal(args.out)
    elif args.command == "tabular":
        from .crossfit import run_tabular

        result = run_tabular(args.out)
    elif args.command == "benchmark":
        from .benchmark import benchmark_training

        result = benchmark_training(args.out)
    elif args.command == "audit":
        from .re1 import pilot

        result = pilot(args.fetch)
    else:
        result = demo(args.out, args.policy, args.seed, args.credits, args.queries, args.empty)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
