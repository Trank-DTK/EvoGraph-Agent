"""Run python -m evidence --help from the repository root."""
import argparse
import csv
import json
import sys
from pathlib import Path

from .bundle import build, load, save
from .demo import run
from .review import assess
from .tools import EvidenceTools


def main():
    parser = argparse.ArgumentParser(description="EvoGraph C 组本地资料核验")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="生成两套证据包、案例与实测统计")
    demo.add_argument("--out", default="build/demo")
    ingest = sub.add_parser("build", help="按清单生成快照")
    ingest.add_argument("manifest")
    ingest.add_argument("--previous")
    ingest.add_argument("--exclude", nargs="*", default=[])
    ingest.add_argument("--out", required=True)
    query = sub.add_parser("query", help="执行一次只读查询或本地预核验")
    query.add_argument("bundle")
    query.add_argument("tool", choices=["search_faultcase", "search_documents", "check_standard", "assess"])
    query.add_argument("params", help="输入 JSON 文件，也可以是 demo 生成的一份案例记录")
    query.add_argument("--out")
    args = parser.parse_args()
    if args.command == "demo":
        data = run(args.out)
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return int(any(group["passed"] != group["cases"] for group in data.values()))
    if args.command == "build":
        data = build(args.manifest, load(args.previous) if args.previous else None, args.exclude)
    else:
        bundle = load(args.bundle)
        params = load(args.params)
        if "inputs" in params:
            if (params["active_versions"] != bundle["active_versions"] or params["dataset"] != bundle["dataset"]
                    or params["tool"] != args.tool):
                raise ValueError("案例与工具或资料快照不匹配")
            params = params["inputs"]
        data = (assess(bundle, **params) if args.tool == "assess"
                else getattr(EvidenceTools(bundle), args.tool)(**params))
    if args.out:
        if args.command == "query" and Path(args.out).resolve() in {Path(args.bundle).resolve(), Path(args.params).resolve()}:
            raise ValueError("输出路径不能覆盖输入")
        save(args.out, data)
        print(args.out)
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, ValueError, TypeError, OSError, csv.Error) as error:
        print("输入或文件错误：%s" % error, file=sys.stderr)
        sys.exit(2)
