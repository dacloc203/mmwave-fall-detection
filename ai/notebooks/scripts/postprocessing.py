"""Shared checks and causal alarm evaluation for training logs and notebooks."""
from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from raspberry_pi.src.alert.alarm_rules import AlarmConfig, EventAlarm

# A compact joint grid: 7 x 3 x 3 = 63 policies, fixed before looking at test.
DEFAULT_SEARCH = dict(thresholds=[.2, .3, .4, .5, .6, .7, .8],
                      consecutive=[1, 2, 3], cooldown_seconds=[0., 3., 5.])


def file_hash(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def results_prefix(experiment, seed):
    return experiment if seed is None else f"{experiment}_s{seed}"


@dataclass
class Bundle:
    root: Path
    processed: Path
    logs: Path
    out: str
    experiment: str
    seeds: tuple
    windows: pd.DataFrame
    trials: pd.DataFrame
    split: pd.DataFrame
    validation: dict
    frame_rate: float
    window_sec: float
    source_hashes: dict


def load_bundle(root, out="loso_p5_full", experiment="radar_specaug", seeds=(0,), dataset="processed",
                *, person_ids=None):
    """Read metadata and validation probabilities for a dataset or a retained cohort."""
    root = Path(root).resolve()
    processed, logs = root / "ai/data" / dataset, root / "ai/outputs/logs" / out
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("Choose at least one unique seed; use [None] explicitly for legacy logs")
    paths = [processed / "windows.csv", processed / "dataset.json", logs / "split.csv"]
    metadata = json.loads(paths[1].read_text(encoding="utf-8"))
    frame_rate, window_sec = float(metadata["frame_rate_hz"]), float(metadata["window_sec"])
    if frame_rate <= 0 or window_sec <= 0:
        raise ValueError("Invalid dataset timing")
    windows = pd.read_csv(paths[0])
    if person_ids is not None:
        cohort = set(person_ids)
        if not cohort or not cohort.issubset(windows.person_id):
            raise ValueError("Cohort must contain known person IDs")
        windows = windows[windows.person_id.isin(cohort)].copy()
    windows["trial_id"] = "p" + windows.person_id.astype(str) + "_" + windows.trial_id
    if not windows.label.isin(["fall", "non-fall"]).all() or not windows.selected.isin([0, 1]).all():
        raise ValueError("Invalid dataset labels or selection flags")
    windows["label_id"] = (windows.label == "fall").astype(int)
    keys = ["trial_id", "window_id"]
    if windows.duplicated(keys).any():
        raise ValueError("Duplicate dataset windows")
    strides = {}
    for trial, group in windows.groupby("trial_id"):
        steps = np.diff(group.sort_values("window_id").start_frame.to_numpy())
        if len(steps) == 0 or (steps <= 0).any() or not np.all(steps == steps[0]):
            raise ValueError(f"{trial}: require a regular chronological window grid")
        if group.label.nunique() != 1:
            raise ValueError(f"{trial}: inconsistent labels")
        strides[trial] = float(steps[0] / frame_rate)
    trials = windows.groupby("trial_id", as_index=False).agg(
        person_id=("person_id", "first"), label_id=("label_id", "first"),
        event_time_sec=("event_time_sec", "first"), n_windows=("window_id", "size"))
    trials["stride_sec"] = trials.trial_id.map(strides)
    trials["activity_type"] = trials.trial_id.str.replace(r"^p\d+_", "", regex=True).str.rsplit("_", n=1).str[0]
    if not np.isfinite(trials.loc[trials.label_id == 1, "event_time_sec"]).all():
        raise ValueError("Fall trials need a finite PBC event_time_sec")
    split = pd.read_csv(paths[2])
    counts = windows[windows.selected == 1].groupby("trial_id").size()
    for fold, group in split.groupby("fold"):
        if (group.trial_id.duplicated().any() or set(group.trial_id) != set(trials.trial_id)
                or set(group.role) != {"train", "val", "test"}):
            raise ValueError(f"Fold {fold}: split is incomplete, overlaps, or differs from dataset")
    if (split.empty or not split.n_selected_windows.eq(split.trial_id.map(counts).fillna(0)).all()
            or not split.person_id.eq(split.trial_id.map(trials.set_index("trial_id").person_id)).all()
            or not split.label.eq(split.trial_id.map(windows.groupby("trial_id").label.first())).all()):
        raise ValueError("Split metadata / selected-window counts differ from current processed dataset")
    if not split[split.role == "test"].trial_id.value_counts().reindex(trials.trial_id, fill_value=0).eq(1).all():
        raise ValueError("Each trial must be tested in exactly one outer fold")
    bundle = Bundle(root, processed, logs, out, experiment, seeds, windows, trials, split,
                    {}, frame_rate, window_sec, {})
    for seed in seeds:
        path = logs / f"{results_prefix(experiment, seed)}_val_stream_probs.csv"
        bundle.validation[seed] = validate_stream(pd.read_csv(path), bundle, "val")
        paths.append(path)
    bundle.source_hashes = {str(p.relative_to(root)): file_hash(p) for p in paths}
    return bundle


def validate_stream(stream, bundle, role):
    """Require every expected (fold, trial, window), with matching label/time."""
    keys = ["fold", "trial_id", "window_id"]
    required = keys + ["start_frame", "label_id", "prob"]
    if not set(required).issubset(stream.columns) or stream.duplicated(keys).any():
        raise ValueError(f"{role}: missing columns or duplicate windows")
    if not np.isfinite(stream.prob).all() or not stream.prob.between(0, 1).all():
        raise ValueError(f"{role}: probabilities must be finite in [0, 1]")
    expected = bundle.split.loc[bundle.split.role == role, ["fold", "trial_id"]].merge(
        bundle.windows[["trial_id", "window_id", "label_id", "start_frame"]], on="trial_id")
    if (len(expected) != len(stream) or
            set(map(tuple, expected[keys].to_numpy())) != set(map(tuple, stream[keys].to_numpy()))):
        raise ValueError(f"{role}: missing/extra windows or incorrect fold/role")
    check = stream.merge(expected, on=keys, validate="one_to_one", suffixes=("_log", "_data"))
    if not (check.label_id_log.eq(check.label_id_data).all()
            and check.start_frame_log.eq(check.start_frame_data).all()):
        raise ValueError(f"{role}: labels / frame positions differ from metadata")
    return stream.sort_values(keys).reset_index(drop=True)


def prepare_trials(stream, bundle):
    return prepare_trial_streams(stream, bundle.trials, bundle.frame_rate, bundle.window_sec)


def prepare_trial_streams(stream, trials, frame_rate, window_sec):
    """Order window probabilities and compute when each prediction was available."""
    meta = trials.set_index("trial_id")
    prepared = []
    for trial_id, group in stream.groupby("trial_id", sort=False):
        group = group.sort_values("start_frame")
        t = meta.loc[trial_id]
        prepared.append({"trial_id": trial_id, "label_id": int(t.label_id),
                         "person_id": int(t.person_id), "activity_type": t.activity_type,
                         "event_time_sec": float(t.event_time_sec), "stride_sec": float(t.stride_sec),
                         "times": group.start_frame.to_numpy() / frame_rate + window_sec,
                         "probs": group.prob.to_numpy(dtype=float)})
    return prepared


def evaluate_trials(prepared, policy):
    """Run on the UNMASKED stream; labels only score already emitted alarms.

    Each short trial is an independent session (state reset). A fall counts as
    detected if an emitted alarm is at/after its PBC peak, up to the last window.
    Earlier alarms are false; a cooldown caused by one can hide the actual fall.
    Training summaries and both notebooks use this evaluator.
    """
    rows = []
    for trial in prepared:
        alarm = EventAlarm(policy, trial["stride_sec"])
        emitted = [float(t) for p, t in zip(trial["probs"], trial["times"])
                   if alarm.update(float(p), float(t))]
        fall = trial["label_id"] == 1
        matched = [t for t in emitted if t >= trial["event_time_sec"]] if fall else []
        early = sum(t < trial["event_time_sec"] for t in emitted) if fall else 0
        rows.append({k: trial[k] for k in ("trial_id", "label_id", "person_id", "activity_type")} | {
            "detected": bool(matched) if fall else False,
            "latency_sec": matched[0] - trial["event_time_sec"] if matched else np.nan,
            "n_alarms": len(emitted), "early_alarms": early,
            "false_alarms": early if fall else len(emitted),
            "duplicate_alarms": max(0, len(matched) - 1) if fall else max(0, len(emitted) - 1),
        })
    return pd.DataFrame(rows)


def event_summary(rows):
    falls, nonfalls = rows[rows.label_id == 1], rows[rows.label_id == 0]
    latencies = falls.loc[falls.detected, "latency_sec"].dropna()
    recall = float(falls.detected.mean()) if len(falls) else np.nan
    false_rate = float((nonfalls.n_alarms > 0).mean()) if len(nonfalls) else np.nan
    return {"n_fall": len(falls), "detected": int(falls.detected.sum()),
            "event_recall": recall,
            "n_nonfall": len(nonfalls),
            "nonfall_alarm_trials": int((nonfalls.n_alarms > 0).sum()),
            "nonfall_alarm_rate": false_rate,
            "balanced_accuracy": (recall + 1 - false_rate) / 2,
            "false_alarms": int(rows.false_alarms.sum()),
            "early_alarm_trials": int((falls.early_alarms > 0).sum()),
            "duplicate_alarms": int(rows.duplicate_alarms.sum()),
            "median_latency_sec": float(latencies.median()) if len(latencies) else np.nan}


def choose_candidate(table, min_recall=None, objective="balanced_accuracy"):
    """Choose on validation using an explicit, predeclared objective.

    Default: equal weight to fall-trial recall and non-fall-trial specificity.
    Optional recall_target mode preserves the previous sensitivity constraint.
    Test scores never enter this function.
    """
    if objective == "balanced_accuracy":
        if not np.isfinite(table.balanced_accuracy).all():
            raise ValueError("Balanced selection needs both classes in validation")
        pool = table[table.balanced_accuracy >= table.balanced_accuracy.max() - 1e-12]
    elif objective == "recall_target" and min_recall is not None and 0 < min_recall <= 1:
        feasible = table[table.event_recall >= min_recall]
        pool = feasible if len(feasible) else table[table.event_recall == table.event_recall.max()]
    else:
        raise ValueError("Use balanced_accuracy or recall_target with 0 < min_recall <= 1")
    order = ["nonfall_alarm_rate", "false_alarms", "duplicate_alarms", "median_latency_sec",
             "cooldown_sec", "merge_gap_sec", "release_sec", "consecutive", "threshold_on"]
    return pool.sort_values(order, kind="stable", na_position="last").iloc[0]


def search(prepared, candidates, min_recall=None, objective="balanced_accuracy"):
    records = []
    for policy in dict.fromkeys(candidates):
        records.append(asdict(policy) | event_summary(evaluate_trials(prepared, policy)))
    table = pd.DataFrame(records)
    # Store the effective off-threshold explicitly, including the basic rule.
    table["threshold_off"] = pd.to_numeric(table.threshold_off).fillna(table.threshold_on)
    table["target_met"] = table.event_recall >= min_recall if objective == "recall_target" else None
    chosen = choose_candidate(table, min_recall, objective)
    fields = {k: chosen[k] for k in asdict(candidates[0])}
    fields["consecutive"] = int(fields["consecutive"])
    fields["threshold_off"] = None if pd.isna(fields["threshold_off"]) else float(fields["threshold_off"])
    return AlarmConfig(**fields), table, bool(chosen.target_met) if objective == "recall_target" else None


def discover_runs(root=ROOT, seed=0):
    """Find retained, complete runs; do not rank models using test scores."""
    root = Path(root).resolve()
    names = []
    for folder in sorted((root / 'ai/outputs/logs').iterdir()):
        models = root / 'ai/outputs/checkpoints' / folder.name
        if not folder.is_dir() or not models.is_dir() or not (folder / 'split.csv').is_file():
            continue
        split = pd.read_csv(folder / 'split.csv')
        required = []
        for experiment in ('baseline', 'radar_specaug'):
            prefix = results_prefix(experiment, seed)
            required += [folder / f'{prefix}_{key}.csv' for key in
                         ('fold_metrics', 'histories', 'stream_probs', 'val_stream_probs')]
            required += [models / f'{prefix}_fold{fold}.pt' for fold in sorted(split.fold.unique())]
        missing = [str(p.relative_to(root)) for p in required if not p.is_file()]
        if missing:
            raise FileNotFoundError(f'Incomplete retained run {folder.name}: {missing}')
        names.append(folder.name)
    if not names:
        raise FileNotFoundError('No complete matching logs/checkpoints folders remain')
    return names


def checkpoint_inventory(bundle):
    """Check model identity, split membership and best epoch for every fold."""
    import torch
    rows, common = [], None
    for seed in bundle.seeds:
        prefix = results_prefix(bundle.experiment, seed)
        history = pd.read_csv(bundle.logs / f'{prefix}_histories.csv')
        metrics = pd.read_csv(bundle.logs / f'{prefix}_fold_metrics.csv')
        for fold in sorted(bundle.split.fold.unique()):
            path = bundle.root / 'ai/outputs/checkpoints' / bundle.out / f'{prefix}_fold{fold}.pt'
            ckpt = torch.load(path, map_location='cpu', weights_only=True)
            if (ckpt['seed'], ckpt['fold'], ckpt['experiment']) != (seed, fold, bundle.experiment):
                raise ValueError(f'Wrong checkpoint identity: {path}')
            config = ckpt['config']
            if common is not None and common != config:
                raise ValueError(f'Fold training configurations differ: {bundle.out}')
            common = config
            for role in ('train', 'val', 'test'):
                expected = set(bundle.split.loc[(bundle.split.fold == fold) & bundle.split.role.eq(role), 'trial_id'])
                if set(ckpt['trials'][role]) != expected:
                    raise ValueError(f'Checkpoint {role} membership differs: {path}')
            h = history[history.fold == fold]
            m = metrics[metrics.fold == fold]
            if h.empty or len(m) != 1 or not np.isfinite(h.val_loss).all():
                raise ValueError(f'Incomplete history/metrics: {path}')
            best = int(h.loc[h.val_loss.idxmin(), 'epoch'])
            if ckpt['best_epoch'] != best or int(m.iloc[0].best_epoch) != best:
                raise ValueError(f'Best epoch differs from saved CSV: {path}')
            rows.append(dict(output=bundle.out, experiment=bundle.experiment, seed=seed,
                             fold=int(fold), modules=int(config['unfreeze_last']),
                             best_epoch=best, last_epoch=int(h.epoch.max()),
                             train_loss=float(h.loc[h.val_loss.idxmin(), 'train_loss']),
                             val_loss=float(h.val_loss.min()), checkpoint_sha256=file_hash(path)))
    return pd.DataFrame(rows)


def select_policies(bundle, settings=None):
    """Joint search on validation only; one fixed and one optimized policy per fold."""
    settings = DEFAULT_SEARCH if settings is None else settings
    if set(settings) != set(DEFAULT_SEARCH) or any(not values for values in settings.values()):
        raise ValueError('Provide nonempty threshold, consecutive and cooldown grids')
    # Validate types before construction; never silently round a fractional K.
    if any(isinstance(k, bool) or not isinstance(k, int) for k in settings['consecutive']):
        raise ValueError('Consecutive candidates must be integers')
    candidates = [AlarmConfig(t, k, cooldown_sec=c) for t, k, c in product(
        settings['thresholds'], settings['consecutive'], settings['cooldown_seconds'])]
    policies, tables = [], []
    for seed in bundle.seeds:
        for fold, stream in bundle.validation[seed].groupby('fold'):
            prepared = prepare_trials(stream, bundle)
            chosen, table, _ = search(prepared, candidates)
            tables.append(table.assign(seed=seed, fold=int(fold)))
            policies.append(dict(seed=seed, fold=int(fold), method='fixed', **asdict(AlarmConfig())))
            policies.append(dict(seed=seed, fold=int(fold), method='optimized', **asdict(chosen)))
    return pd.DataFrame(policies), pd.concat(tables, ignore_index=True)


def score_locked(stream, bundle, policies):
    """Score the frozen policies, pooling disjoint test folds before summarizing."""
    stream = validate_stream(stream, bundle, 'test')
    expected = {(seed, int(fold), method) for seed in bundle.seeds
                for fold in bundle.split.fold.unique() for method in ('fixed', 'optimized')}
    keys = list(policies[['seed', 'fold', 'method']].itertuples(index=False, name=None))
    if len(keys) != len(set(keys)) or set(keys) != expected:
        raise ValueError('Locked policies must cover each seed/fold/method exactly once')
    if len(bundle.seeds) != 1:
        raise ValueError('Score one seed at a time')
    rows = []
    for fold, group in stream.groupby('fold'):
        prepared = prepare_trials(group, bundle)
        for row in policies[policies.fold == fold].to_dict('records'):
            values = {key: row[key] for key in AlarmConfig.__dataclass_fields__}
            if pd.isna(values['threshold_off']):
                values['threshold_off'] = None
            policy = AlarmConfig(**values)
            rows.append(evaluate_trials(prepared, policy).assign(fold=fold, method=row['method']))
    trials = pd.concat(rows, ignore_index=True)
    summary = pd.DataFrame([dict(method=method, **event_summary(group))
                            for method, group in trials.groupby('method', sort=False)])
    return summary, trials
