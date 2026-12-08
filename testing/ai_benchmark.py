"""Evaluate the PC gateway humidity-event model (ai/) on held-out windows.

The benchmark imports the team's own `ai.humidity` and `ai.train` modules. It reuses their data
generator, whole-session split, feature extraction and nearest-centroid `predict`, and adds only
timing, metrics and an integrity check that the stored model never saw the evaluated windows.
"""

import json
import math
import sys
import time
from collections import Counter
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from time import perf_counter_ns

from .latency_analyzer import Result


ORIGINS = {"synthetic": "synthetic held-out data", "real_sensor": "real sensor held-out data"}


def load_modules(module_dir):
    """Import ai.humidity and ai.train from module_dir, or return None when the package is absent."""
    package = Path(module_dir) / "ai"
    if not (package / "humidity.py").is_file() or not (package / "train.py").is_file():
        return None
    for name in [name for name in sys.modules if name == "ai" or name.startswith("ai.")]:
        del sys.modules[name]
    sys.path.insert(0, str(module_dir))
    try:
        humidity = import_module("ai.humidity")
        train = import_module("ai.train")
    finally:
        sys.path.remove(str(module_dir))
    if Path(humidity.__file__).resolve().parent != package.resolve():
        raise ImportError(f"ai.humidity resolved outside {package}")
    return humidity, train


def same_parameters(first, second):
    def close(a, b):
        return len(a) == len(b) and all(math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-12) for x, y in zip(a, b))
    return close(first.scales, second.scales) and first.centroids.keys() == second.centroids.keys() and all(
        close(first.centroids[label], second.centroids[label]) for label in first.centroids
    )


def source_revision(module_dir):
    marker = Path(module_dir) / "SOURCE_REVISION"
    return marker.read_text(encoding="utf-8").strip() if marker.is_file() else "this checkout"


def run(config, minimum):
    origin = config["data_origin"]
    result = Result("ai", ORIGINS.get(origin, "no dataset"),
                    "Humidity-event classification by the PC gateway model on held-out six-reading windows.")
    result.criterion = ("Stored model reproduces from the training partition only, every held-out window is "
                        f"classified, at least {minimum} windows are timed"
                        + (f", accuracy at least {config['minimum_accuracy_pct']}%." if config["minimum_accuracy_pct"]
                           is not None else "."))
    module_dir = Path(config["module_dir"])
    modules = load_modules(module_dir)
    if modules is None:
        result.status = "SKIPPED"
        result.notes.append(
            f"The gateway AI package (ai/humidity.py, ai/train.py) is not present in {module_dir}. "
            "This branch predates the merge of the AI module on origin/main (commit 41d99ef). "
            "Merge origin/main, or extract its ai/ folder and set ai.module_dir (see README).")
        return result
    humidity, train = modules
    if origin not in ORIGINS:
        raise ValueError("AI data_origin must be synthetic or real_sensor")
    seed, warmup = config["seed"], config["warmup"]
    if type(seed) is not int or type(warmup) is not int or warmup < 0:
        raise ValueError("AI seed must be an integer and warmup a nonnegative integer")

    model_path = module_dir / config["model"]
    model = humidity.HumidityModel.load(model_path)
    source = config["training_data"]
    windows = train.synthetic_windows(seed) if source == "synthetic" else train.read_windows(Path(source))
    training, held_out = train.split_sessions(windows, seed)
    # Refit with the team's own fit() on the training partition. Equal parameters show that the stored
    # model was produced from those windows alone, so the held-out sessions are unseen by it.
    reproduced = same_parameters(train.fit(training), model)

    if config["evaluation_data"] == "held_out":
        evaluation = held_out
        if source == "synthetic" and origin != "synthetic":
            raise ValueError("Held-out sessions of the synthetic generator must use data_origin: synthetic")
        dataset = f"held-out sessions of {'ai.train synthetic generator' if source == 'synthetic' else Path(source).name}"
        overlap = 0
    else:
        evaluation_path = Path(config["evaluation_data"])
        evaluation = train.read_windows(evaluation_path)
        dataset = evaluation_path.name
        seen = {window.humidity for window in training}
        sessions = {window.session for window in training}
        overlap = sum(window.humidity in seen or window.session in sessions for window in evaluation)
    if not evaluation:
        raise ValueError("The AI evaluation set is empty")

    for index in range(warmup):
        model.predict(evaluation[index % len(evaluation)].humidity)
    labels = list(humidity.LABELS)
    pairs = Counter()
    for index, window in enumerate(evaluation, 1):
        began = perf_counter_ns()
        predicted = model.predict(window.humidity)
        ended = perf_counter_ns()
        pairs[window.label, predicted] += 1
        result.rows.append({
            "sample": index, "session": window.session, "expected": window.label, "predicted": predicted,
            "correct": predicted == window.label, "inference_ms": (ended - began) / 1_000_000,
            **{f"rh{position}": value for position, value in enumerate(window.humidity, 1)},
        })

    per_class = {}
    for label in labels:
        tp = pairs[label, label]
        predicted_count = sum(pairs[actual, label] for actual in labels)
        support = sum(pairs[label, predicted] for predicted in labels)
        result.percentage(f"precision[{label}]", tp, predicted_count)
        result.percentage(f"recall[{label}]", tp, support)
        result.percentage(f"f1[{label}]", 2 * tp, predicted_count + support)
        per_class[label] = {"true_positive": tp, "predicted": predicted_count, "support": support}
    for metric in ("precision", "recall", "f1"):
        scores = [result.metrics[f"{metric}[{label}]"]["percentage"] or 0 for label in labels]
        result.metrics[f"macro_{metric}"] = {"unit": "%", "percentage": sum(scores) / len(labels)}
    correct = sum(pairs[label, label] for label in labels)
    result.percentage("accuracy", correct, len(evaluation))
    result.row_distribution("inference_ms", "ms")
    matrix = [[pairs[actual, predicted] for predicted in labels] for actual in labels]

    training_report = model_path.parent / "evaluation.json"
    matches_report = None
    if config["evaluation_data"] == "held_out" and source == "synthetic" and training_report.is_file():
        stored = json.loads(training_report.read_text(encoding="utf-8"))
        if stored.get("seed") == seed and stored.get("source") == "synthetic":
            matches_report = (stored.get("labels") == labels and
                              stored.get("confusion_matrix_actual_rows_predicted_columns") == matrix)
    clock = time.get_clock_info("perf_counter")
    result.details.update(
        model_version=humidity.MODEL_VERSION, model_file=model_path.name,
        # Hash with LF line endings so Windows (CRLF) and Unix checkouts record the same fingerprint.
        model_sha256=sha256(model_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        module_source=source_revision(module_dir),
        data_origin=origin, dataset=dataset, seed=seed, training_windows=len(training),
        training_sessions=len({window.session for window in training}), samples=len(evaluation),
        evaluation_sessions=len({window.session for window in evaluation}), window_size=humidity.WINDOW_SIZE,
        features=", ".join(humidity.FEATURES), held_out_verified=reproduced, training_overlap=overlap,
        matches_training_report=matches_report, warmup=warmup, timer_resolution_ns=round(clock.resolution * 1e9),
        execution="CPython on the PC gateway host (not TinyML, not on the ESP32)",
        confusion_matrix={"labels": labels, "rows": matrix}, per_class=per_class,
    )
    result.evidence = f"OFFLINE (PC) - {ORIGINS[origin]}"
    result.notes.append("Inference time covers HumidityModel.predict on one six-reading window: feature extraction "
                        "and nearest-centroid search, as called by the gateway. Model loading is excluded.")
    if origin == "synthetic":
        result.notes.append("Accuracy describes synthetic sessions from ai.train, not classroom sensor recordings.")
    if not reproduced:
        result.fail("The stored model does not reproduce from the training partition, so held-out status is unverified.")
    if overlap:
        result.fail(f"{overlap} evaluation windows share a session or readings with the training data.")
    if matches_report is False:
        result.notes.append("The confusion matrix differs from the training report ai/evaluation.json.")
    result.require_trials("inference_ms", minimum)
    target = config["minimum_accuracy_pct"]
    if target is not None:
        target = float(target)
        if not 0 <= target <= 100:
            raise ValueError("AI minimum_accuracy_pct must be between 0 and 100")
        if result.metrics["accuracy"]["percentage"] < target:
            result.fail(f"Accuracy fell below {target:g}%.")
    else:
        result.notes.append("No accuracy target is configured. PASS means the evaluation ran on verified held-out data.")
    return result
