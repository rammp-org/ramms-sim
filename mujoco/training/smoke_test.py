#!/usr/bin/env python3
"""Whether training still works, without a GPU: about a minute, more the first time, while Warp compiles.

    python mujoco/training/smoke_test.py [TASK ...]

For each task: one iteration with a few robots writes its files, and for one with a policy in policies/, that policy still
takes what the task gives, and still does its task on the training model in some of a few tries.
"""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_policy  # noqa: E402
import train  # noqa: E402

TRIES, LEAST = 6, 2


def sees(path):
    import onnx
    m = onnx.load(path)
    return [[d.dim_value for d in v.type.tensor_type.shape.dim] for v in (m.graph.input[0], m.graph.output[0])], {p.key: p.value for p in m.metadata_props}


def main():
    t0, wrong = time.time(), []
    for task in sys.argv[1:] or train.TASKS:
        kept = os.path.join(HERE, "policies", task + ".onnx")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            out = os.path.join(tmp, "run")
            sys.argv = ["train.py", task, "--out", out, "--worlds", "4", "--iterations", "1", "--device", "cpu"]
            train.main()
            missing = [f for f in ("policy.onnx", "model_0.pt", "params/env.yaml") if not os.path.exists(os.path.join(out, f))]
            if missing:
                wrong.append("%s: training wrote no %s" % (task, ", ".join(missing)))
            elif os.path.exists(kept) and sees(kept) != sees(os.path.join(out, "policy.onnx")):
                wrong.append("%s: policies/%s.onnx is for %s, and the task now gives %s" % (task, task, sees(kept), sees(os.path.join(out, "policy.onnx"))))
        if os.path.exists(kept):
            n = sum(r["success"] for r in check_policy.run(task, kept, TRIES, "training"))
            if n < LEAST:
                wrong.append("%s: the kept policy succeeded in %d of %d tries" % (task, n, TRIES))
    print("\n".join(wrong) or "ok", " (%.0f s)" % (time.time() - t0))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
