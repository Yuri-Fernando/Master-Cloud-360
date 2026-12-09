"""Local ADF runner: expressions, dependency conditions, try/catch status, retries, ForEach, Until, triggers."""
from datetime import datetime, timezone
import json
import threading
import unittest

from cloud360.data_engineering import adf_runner as adf
from cloud360.data_engineering import orchestration


def pipe(activities, parameters=None, variables=None):
    return {"properties": {"activities": activities, "parameters": parameters or {}, "variables": variables or {}}}


def act(name, kind="Web", deps=None, **extra):
    a = {"name": name, "type": kind, "typeProperties": extra.pop("tp", {})}
    if deps:
        a["dependsOn"] = [{"activity": d, "dependencyConditions": c} for d, c in deps]
    a.update(extra)
    return a


class ExpressionTest(unittest.TestCase):
    def ctx(self):
        return adf.Context({"run_date": "2025-06-30", "n": 3}, {"v": [1, 2]}, {"A": {"childItems": [1, 2, 3], "firstRow": {"wm": "x"}}})

    def test_functions_properties_and_interpolation(self):
        c = self.ctx()
        self.assertTrue(adf.evaluate("@greater(length(activity('A').output.childItems), 2)", c))
        self.assertEqual(adf.evaluate("@activity('A').output.firstRow.wm", c), "x")
        self.assertEqual(adf.evaluate("run @{pipeline().parameters.run_date} n=@{add(pipeline().parameters.n, 1)}", c), "run 2025-06-30 n=4")
        self.assertEqual(adf.evaluate("@concat('a', 'it''s')", c), "ait's")
        self.assertEqual(adf.evaluate("@@literal", c), "@literal")
        self.assertEqual(adf.evaluate({"value": "@variables('v')[1]", "type": "Expression"}, c), 2)
        self.assertEqual(adf.evaluate("@if(equals(1, 1), 'yes', 'no')", c), "yes")

    def test_timezone_conversion_uses_windows_ids(self):
        c = self.ctx()
        self.assertEqual(adf.evaluate("@convertFromUtc('2025-06-30T05:00:00Z', 'E. South America Standard Time', 'yyyy-MM-dd HH:mm')", c), "2025-06-30 02:00")

    def test_unsupported_function_is_explicit(self):
        with self.assertRaisesRegex(adf.AdfError, "not supported"):
            adf.evaluate("@xpath('a')", self.ctx())


class ControlFlowTest(unittest.TestCase):
    def test_skip_propagation_gotcha_upon_failure_alone_never_fires(self):
        calls = []
        handlers = {"Copy": lambda a, tp, c: (_ for _ in ()).throw(RuntimeError("down")), "Web": lambda a, tp, c: calls.append(a["name"]) or {}}
        p = pipe([act("Copy1", "Copy"), act("Next", deps=[("Copy1", ["Succeeded"])]),
                  act("AlertFailedOnly", deps=[("Next", ["Failed"])]),
                  act("AlertFailedOrSkipped", deps=[("Next", ["Failed", "Skipped"])])])
        out = adf.Runner({"p": p}, handlers).run("p")
        self.assertEqual(out["activities"]["Next"], "Skipped")
        self.assertEqual(out["activities"]["AlertFailedOnly"], "Skipped")      # the classic surprise
        self.assertEqual(out["activities"]["AlertFailedOrSkipped"], "Succeeded")
        self.assertEqual(out["status"], "Failed")                               # Copy1 failure is not handled

    def test_try_catch_marks_pipeline_succeeded_unless_re_raised(self):
        handlers = {"Copy": lambda a, tp, c: (_ for _ in ()).throw(RuntimeError("down")), "Web": lambda a, tp, c: {}}
        caught = pipe([act("Copy1", "Copy"), act("Catch", deps=[("Copy1", ["Failed"])])])
        self.assertEqual(adf.Runner({"p": caught}, handlers).run("p")["status"], "Succeeded")
        reraised = pipe([act("Copy1", "Copy"), act("Catch", deps=[("Copy1", ["Failed"])]),
                         act("Raise", "Fail", deps=[("Catch", ["Succeeded"])], tp={"message": "x", "errorCode": "E"})])
        self.assertEqual(adf.Runner({"p": reraised}, handlers).run("p")["status"], "Failed")

    def test_retry_policy_and_timeout(self):
        attempts = {"n": 0}

        def flaky(a, tp, c):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise RuntimeError("transient")
            return {"ok": True}

        p = pipe([act("W", policy={"retry": 2, "retryIntervalInSeconds": 5})])
        slept = []
        runner = adf.Runner({"p": p}, {"Web": flaky}, sleep=slept.append)
        self.assertEqual(runner.run("p")["status"], "Succeeded")
        self.assertEqual(attempts["n"], 3)
        self.assertEqual(slept, [5.0, 5.0])
        self.assertEqual(adf._timeout_s("0.01:00:00"), 3600)
        self.assertEqual(adf._timeout_s("1.00:00:30"), 86430)
        self.assertEqual(adf._timeout_s("00:10:00"), 600)

    def test_foreach_batch_count_bounds_concurrency(self):
        live, peak, lock = {"n": 0}, {"n": 0}, threading.Lock()

        def work(a, tp, c):
            with lock:
                live["n"] += 1
                peak["n"] = max(peak["n"], live["n"])
            threading.Event().wait(0.05)
            with lock:
                live["n"] -= 1
            return {}

        p = pipe([act("FE", "ForEach", tp={"items": "@pipeline().parameters.items", "batchCount": 2,
                                          "activities": [act("W", tp={"x": "@item()"}), act("Add", "AppendVariable", deps=[("W", ["Succeeded"])],
                                                                                        tp={"variableName": "seen", "value": "@item()"})]})],
                 parameters={"items": {"type": "array", "defaultValue": list(range(6))}}, variables={"seen": {"defaultValue": []}})
        out = adf.Runner({"p": p}, {"Web": work}).run("p")
        self.assertEqual(out["status"], "Succeeded")
        self.assertLessEqual(peak["n"], 2)
        self.assertEqual(sorted(out["variables"]["seen"]), list(range(6)))

    def test_until_and_execute_pipeline(self):
        child = pipe([act("Inc", "SetVariable", tp={"variableName": "i", "value": 1})], variables={"i": {"defaultValue": 0}})
        parent = pipe([act("Loop", "Until", tp={"expression": "@greater(variables('i'), 2)", "timeout": "0.00:00:05",
                                                "activities": [act("Inc", "SetVariable", tp={"variableName": "i", "value": "@add(variables('i'), 1)"})]}),
                       act("Child", "ExecutePipeline", deps=[("Loop", ["Succeeded"])], tp={"pipeline": {"referenceName": "child"}})],
                      variables={"i": {"defaultValue": 0}})
        out = adf.Runner({"parent": parent, "child": child}).run("parent")
        self.assertEqual(out["status"], "Succeeded")
        self.assertEqual(out["outputs"]["Loop"]["iterations"], 3)
        self.assertEqual(out["outputs"]["Child"]["pipelineReturnValue"], {"i": 1})

    def test_missing_parameter_and_cycle_are_errors(self):
        with self.assertRaisesRegex(adf.AdfError, "missing pipeline parameters"):
            adf.Runner({"p": pipe([], parameters={"x": {"type": "string"}})}).run("p")
        cyc = pipe([act("A", deps=[("B", ["Succeeded"])]), act("B", deps=[("A", ["Succeeded"])])])
        with self.assertRaisesRegex(adf.AdfError, "cycle"):
            adf.Runner({"p": cyc}, {"Web": lambda a, tp, c: {}}).run("p")


class TriggerAndArtifactsTest(unittest.TestCase):
    def test_daily_0200_brt_in_utc_today_and_under_historical_dst(self):
        _, triggers = orchestration.load_adf()
        trig = triggers["tr_daily_0200_brt"]
        now = adf.schedule_fire_times(trig, datetime(2025, 6, 29, 12, 0, tzinfo=timezone.utc), 2)
        self.assertEqual([f["utc"] for f in now], ["2025-06-30T05:00:00+00:00", "2025-07-01T05:00:00+00:00"])
        dst = adf.schedule_fire_times(trig, datetime(2018, 12, 1, 12, 0, tzinfo=timezone.utc), 1)  # Brazil DST until 2019
        self.assertEqual(dst[0]["utc"], "2018-12-02T04:00:00+00:00")

    def test_pipeline_json_has_the_failure_paths(self):
        pipelines, _ = orchestration.load_adf()
        names = {a["name"]: a for a in pipelines["pl_credit_lakehouse"]["properties"]["activities"]}
        self.assertEqual(names["AlertOnIngestionOrMedallionFailure"]["dependsOn"][0]["dependencyConditions"], ["Failed", "Skipped"])
        self.assertIn("FailAfterAlert", names)
        self.assertIn("FailAfterReconcileAlert", names)
        self.assertEqual(json.loads(json.dumps(pipelines))["pl_reconcile_gold"]["name"], "pl_reconcile_gold")


class DatabricksWorkflowTest(unittest.TestCase):
    def test_run_if_truth_table_and_order(self):
        from cloud360.data_engineering import workflow_local as wl
        self.assertTrue(wl._run_if("ALL_SUCCESS", ["SUCCESS", "SUCCESS"]))
        self.assertFalse(wl._run_if("ALL_SUCCESS", ["SUCCESS", "FAILED"]))
        self.assertTrue(wl._run_if("AT_LEAST_ONE_FAILED", ["SUCCESS", "UPSTREAM_FAILED"]))
        self.assertTrue(wl._run_if("ALL_DONE", ["FAILED"]))
        self.assertFalse(wl._run_if("NONE_FAILED", ["FAILED"]))
        tasks = [{"task_key": "b", "depends_on": [{"task_key": "a"}]}, {"task_key": "a"}]
        self.assertEqual([t["task_key"] for t in wl._order(tasks)], ["a", "b"])

    def test_bundle_resolves_and_passes_offline_validation(self):
        from cloud360.data_engineering import workflow_local as wl
        bundle = wl.resolve()
        job = bundle["resources"]["jobs"]["credit_lakehouse"]
        self.assertEqual(job["name"], "cloud360-credit-lakehouse-dev")
        self.assertNotIn("${var", json.dumps(bundle))
        if not wl.CLI.exists():
            self.skipTest("Databricks CLI not installed: schema validation not available")
        report = wl.validate()
        self.assertEqual(report["schema_validation"], "PASS", report["errors"])
        self.assertTrue(report["ok"])
        self.assertTrue(report["bundle_validate_with_workspace"].startswith("BLOCKED_BY_CONFIGURATION"))


if __name__ == "__main__":
    unittest.main()
