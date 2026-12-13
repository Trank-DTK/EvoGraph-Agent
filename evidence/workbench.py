"""Run the fixture walkthrough or compare interactive JSON edits."""
import argparse
import json
from pathlib import Path

from mcp_server.domains import skill_config
from .bundle import load
from .crosscheck import RUN, audit
from .proposals import evaluate, skill_plan
from .sandbox import Session, recall


def fixture():
    audit()
    return (load(RUN / "before.json"), load(RUN / "fixture.json"),
            load(RUN / "b2-evolution.json")["schemas"],
            load(RUN / "cases/test-02.json")["inputs"])


def walkthrough():
    before, pack, schemas, args = fixture()
    config = skill_config("fixture")
    probe = Session(pack, "v1").decide(**args)
    gaps = skill_plan(pack, schemas["v1"], config, execution=probe)
    needed = [rid for req in gaps["requests"] for rid in gaps["dependencies"][req["relation"]]]
    ranking = evaluate(pack, schemas["v1"], needed, standard=args["standard"], facts=args["facts"])
    # Use the separate archived schema, never treat a recommendation as a publication.
    earlier_config = dict(config, relations=[k for k in config["relations"]
                                              if k not in {r["relation"] for r in gaps["requests"]}])
    update = skill_plan(pack, schemas["v2"], earlier_config)
    session = Session(pack, "v2")
    base = session.decide(**args, business=dict(price=12000, budget=15000))
    edits = [base, session.edit(base["id"], business=dict(budget=9000)),
             session.edit(base["id"], facts=dict(environment=None)),
             session.edit(base["id"], facts=dict(revision="R3")),
             session.edit(base["id"], candidate="C")]
    past = Session(before, "v1").decide(**args)
    same_snapshot = recall([probe], pack, pack, "v1", "v2")
    return dict(dataset="fixture", published=False, skill_gap=gaps, proposals=ranking,
                simulated_skill_update=update, comparison=session.compare(*(e["id"] for e in edits)),
                differences=[e["difference"] for e in edits[1:]],
                stages=[{k: e[k] for k in ("id", "recomputed", "reused")} for e in edits],
                history=past, recall=recall([past], before, pack, "v1", "v2"),
                version_replay=dict(previous=probe, events=same_snapshot))


def interactive():
    print("仅做本地证据预判，未验证发布状态。交接矩阵见 python -m evidence.acceptance。")
    _, pack, _, args = fixture()
    session = Session(pack, "v2")
    first = session.decide(**args, business=dict(price=12000, budget=15000))
    keys = [first["id"]]
    selected = 0
    print('模拟资料复核，金额单位为分。输入 {"business":{"budget":9000}} 或 '
          '{"facts":{"environment":null}}。输入 @0 回到初始方案，q 退出。')
    while True:
        print("编号  设备 / 候选件   结果       条款       缺口或冲突")
        for i, row in enumerate(session.compare(*keys)):
            print("*" if i == selected else " ", i, row["inputs"]["device"], row["inputs"]["candidate"],
                  row["status"], row["standard"], row["missing"], row["conflicts"])
        print("当前条件", json.dumps(session.compare(keys[selected])[0]["inputs"], ensure_ascii=False))
        try:
            line = input("> ").strip()
            if line == "q":
                break
            if line.startswith("@"):
                index = int(line[1:])
                if not 0 <= index < len(keys):
                    raise ValueError("方案编号不存在")
                selected = index
                continue
            patch = json.loads(line)
            if not isinstance(patch, dict):
                raise ValueError("请输入 JSON 对象")
            edit = session.edit(keys[selected], **patch)
            keys.append(edit["id"])
            selected = len(keys) - 1
            print("重算", edit["recomputed"], "复用", edit["reused"])
            print("变化", json.dumps(edit["difference"], ensure_ascii=False))
            print("证据", edit["record"]["dependencies"]["evidence_ids"])
        except EOFError:
            break
        except (ValueError, TypeError, AttributeError) as exc:
            print("未保存修改", exc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--interactive", action="store_true")
    mode.add_argument("--out", type=Path)
    options = parser.parse_args()
    if options.interactive:
        interactive()
    else:
        content = json.dumps(walkthrough(), ensure_ascii=False, indent=2)
        if options.out:
            options.out.parent.mkdir(exist_ok=True, parents=True)
            with options.out.open("x", encoding="utf8") as stream:
                stream.write(content + "\n")
        else:
            print(content)
