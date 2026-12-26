"""Run each step in a separate process, passing only its required inputs."""

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(required=True, dest="action")
    generate = sub.add_parser("generate")
    generate.add_argument("study", type=Path)
    generate.add_argument("--repeats", type=int, default=24)
    generate.add_argument("--seed", type=int, default=918451)
    search = sub.add_parser("predict")
    search.add_argument("projected", type=Path)
    search.add_argument("predictions", type=Path)
    search.add_argument("--workers", type=int, default=1)
    score = sub.add_parser("score")
    score.add_argument("study", type=Path)
    score.add_argument("predictions", type=Path)
    score.add_argument("expected", help="Previously recorded prediction digest")
    score.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "generate":
        from .generate import generate as make

        make(args.study, args.repeats, args.seed)
    elif args.action == "predict":
        from .predict import freeze

        print(freeze(args.projected, args.predictions, args.workers))
    else:
        from .assess import evaluate
        from .records import write

        print(write(args.output, evaluate(args.study, args.predictions, args.expected)))


if __name__ == "__main__":
    main()
