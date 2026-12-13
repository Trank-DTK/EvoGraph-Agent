"""Fixed-scope A3 handoff consumer and local comparison task for the P-07 fixture."""
from copy import deepcopy
from datetime import datetime, timezone
from time import perf_counter_ns
from uuid import uuid4

from graph_reasoning.snapshot import digest, require
from mcp_server.domains import skill_config
from .bundle import load
from .crosscheck import RUN
from .innovation import verify_trial
from .sandbox import Session


def trial_rows():
    traces = load(RUN.parent / "trial-traces.json")
    verify_trial(traces, (RUN / "fixture.json").read_bytes())
    return [dict(run_id=t["run_id"], tools=t["tools"], **{
        k: t["result"][k] for k in ("role", "request_id", "status", "evidence_ids")})
            for t in sorted(traces, key=lambda t: t["result"]["role"])]


def _graph(state):
    live = state in ("applied", "simulation")
    return dict(state=state, ontology="v2" if live else "v1", edges=8 if live else 7,
                cases=dict(dry="ok" if live else "pending", wet="conflict" if live else "pending",
                           missing="pending"))


def simulated(state):
    return dict(proposer=_graph(state), separate_simulation=_graph("simulation"), trials=trial_rows(),
                source="simulation")


def handoff(summary, pack):
    """Check a redacted default-run summary. It is not an approval credential."""
    require(pack == load(RUN / "fixture.json"), "unexpected scope or snapshot")
    if summary is None:
        return dict(state="unknown", ontology="unknown", edges=0, source="missing")
    state = summary["proposer"]["state"]
    require(state in ("pending", "approved", "rejected", "applied")
            and summary["proposer"] == _graph(state)
            and summary["separate_simulation"] == _graph("simulation")
            and sorted(summary["trials"], key=lambda row: row["role"]) == trial_rows(),
            "mismatched A3 trial or graph")
    return dict(summary["proposer"], source=summary.get("source", "A3-summary"),
                run=digest(summary["trials"]))


STEPS = {
    "history": ("search_faultcase", []),
    "path": ("local_path_check", ["history"]),
    "standard": ("check_standard", []),
    "business": ("budget_and_stock", []),
    "assessment": ("evidence_summary", ["path", "standard"]),
    "report": ("decision", ["assessment", "business"]),
}


class Task:
    def __init__(self, pack, summary, *, task_id=None, skill=None):
        self._pack = deepcopy(pack)
        self.task_id = task_id or uuid4().hex
        expected = skill_config("fixture")
        self._skill = deepcopy(skill if skill is not None else expected)
        require(self._skill in (expected, dict(expected, relations=expected["relations"][:2])),
                "unapproved workflow shape")
        self._plans = {}
        self.refresh(summary)

    def refresh(self, summary, event=None):
        graph = handoff(summary, self._pack)
        if event is not None:
            require(event["dataset"] == "fixture" and event["event_id"] ==
                    digest({k: v for k, v in event.items() if k != "event_id"}), "invalid event")
            if event["kind"] == "ontology":
                require(event["after"] == graph["ontology"], "stale handoff")
            graph["change"] = event["event_id"]
        stamp = digest([self._pack, graph, self._skill])
        if stamp != getattr(self, "_stamp", None) or summary is None:
            self._stamp, self._graph = stamp, graph
            self._session = self._new()

    def _new(self):
        visible = [e["relation_id"] for e in self._pack["relations"]
                   if e["type"] in self._skill["relations"] and
                   (self._graph["state"] == "applied" or e["type"] != "CONDITIONAL_ALTERNATIVE")]
        return Session(self._pack, self._graph["ontology"], visible=visible)

    def run(self, inputs=None, *, parent=None, edits=None, full=False):
        require((inputs is None) != (parent is None), "give inputs or parent")
        require(not edits or parent is not None, "edits need a parent")
        if parent is not None:
            prior = self._plans[parent]
            inputs = prior["decision"]["record"]["inputs"]
            if edits:
                # Derive inputs without running any retrieval against the old snapshot.
                inputs = Session.patched(self._session._tools, inputs, edits)
        if full or self._graph["state"] == "unknown":
            self._session = self._new()
        started = perf_counter_ns()
        saved = self._session.decide(**inputs)
        elapsed = perf_counter_ns() - started
        record = saved["record"]
        data = record["assessment"]["data"]
        known = self._graph["state"] != "unknown"
        status = record["status"] if known else "pending"
        gaps = record["missing_fields"] if known else sorted(set(record["missing_fields"] + ["graph_release"]))
        plan_id = uuid4().hex
        changed = parent and self._plans[parent]["knowledge"] != self._stamp
        steps = []
        for name, (tool, parents) in STEPS.items():
            reuse = name in saved["reused"]
            why = ("unknown_dependencies" if not known else "identical_inputs_and_scope" if reuse else "full" if full else
                   "knowledge_changed" if changed else "new_branch" if name == "report"
                   else "dependency_changed" if parent else "initial")
            steps.append(dict(step=name, tool=tool, parents=parents, action="reuse" if reuse else "compute",
                              reason=why, knowledge=self._stamp,
                              input_digest=saved["stage_inputs"].get(name, saved["id"])))
        report = dict(task_id=self.task_id, plan_id=plan_id, parent=parent, dataset="fixture",
                      created=datetime.now(timezone.utc).isoformat(), decision=saved, knowledge=self._stamp,
                      graph=dict(self._graph, snapshot_version=2), skill_version=digest(self._skill),
                      assumptions=deepcopy(inputs),
                      verified_plate={k: v for k, v in data["scope"].items() if k in ("model", "revision")},
                      source_scope=data["scope"],
                      status=status, missing=gaps, steps=steps, elapsed_ns=elapsed,
                      tool_scope="offline_fixture", authorized_for_operation=False)
        report["report_id"] = digest(report)
        self._plans[plan_id] = report
        return deepcopy(report)


def benchmark(pack, summary, inputs, iterations=15):
    require(1 <= iterations <= 500, "invalid iteration count")
    totals = {}
    for full in (False, True):
        elapsed = reused = computed = 0
        for i in range(iterations):
            task = Task(pack, summary)
            first = task.run(inputs)
            second = task.run(parent=first["plan_id"], edits={"facts": {"environment": None}}, full=full)
            reused += sum(s["action"] == "reuse" for s in second["steps"])
            computed += sum(s["action"] == "compute" for s in second["steps"])
            elapsed += second["elapsed_ns"]
            if not full:
                expected = second["decision"]["record"]
            require(second["decision"]["record"] == expected, "full/incremental mismatch")
        totals["full" if full else "incremental"] = dict(runs=iterations, reused=reused, computed=computed,
                                                         mean_us=round(elapsed / iterations / 1000, 2))
    return totals
