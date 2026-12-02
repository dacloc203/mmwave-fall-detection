"""Replay one retained model run at Pi cadence, select on val, then score test.

Outputs: one shared packed DSP cache and validation/test tables per evaluated run.
"""
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

import postprocessing as pp

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from raspberry_pi.src.sensor.dsp import ColumnExtractor, FRAME_RATE
from raspberry_pi.src.sensor.sources import load_iq_frames
from raspberry_pi.src.model.spectrogram import WINDOW_SIZE, STRIDE, window_to_image

THRESHOLD_CONSECUTIVE_SEARCH = pp.DEFAULT_SEARCH | {'cooldown_seconds': [0.]}
VALIDATION_BA_TOLERANCE = 0.01


def signature(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def write_json(path, payload):
    Path(path).write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")


def prepare_inputs(root=ROOT):
    """One NPZ for all raw Doppler columns; keep replay metadata in memory."""
    root = Path(root).resolve()
    source = root / 'ai/data/processed'
    old = pd.read_csv(source / 'windows.csv')
    trials = pd.read_csv(source / 'trials.csv')
    raw = [root / 'ai/data/raw' / f'person_{t.person_id}' / f'{t.trial_id}.h5'
           for t in trials.itertuples(index=False)]
    paths = [source / n for n in ('windows.csv', 'trials.csv', 'dataset.json')]
    paths += [root / 'raspberry_pi/src' / n for n in
              ('sensor/dsp.py', 'model/spectrogram.py', 'sensor/sources.py')]
    paths += raw
    hashes = {p.relative_to(root).as_posix(): pp.file_hash(p) for p in paths}
    spec = dict(sources=hashes, stride_frames=STRIDE, frame_rate=FRAME_RATE, window_frames=WINDOW_SIZE)
    cache = root / 'ai/outputs/postprocessing/.cache'
    cache.mkdir(parents=True, exist_ok=True)
    packed, stamp_path = cache / 'doppler.npz', cache / 'inputs.json'
    stamp = json.loads(stamp_path.read_text(encoding='utf-8')) if stamp_path.exists() else {}
    cached = (packed.is_file() and stamp.get('signature') == signature(spec)
              and stamp.get('sha256') == pp.file_hash(packed))
    columns = {}
    if cached:
        with np.load(packed, allow_pickle=False) as archive:
            columns = {key: archive[key] for key in archive.files}
        print('DSP: reused one packed cache.', flush=True)
    else:
        extractor = ColumnExtractor()
        for i, (trial, path) in enumerate(zip(trials.itertuples(index=False), raw)):
            frames = load_iq_frames(str(path))
            if len(frames) != trial.n_frames:
                raise ValueError(f'Raw frame count changed: {path}')
            key = f'p{trial.person_id}_{trial.trial_id}'
            columns[key] = np.stack([extractor.column(frame) for frame in frames], axis=1)
            if (i + 1) % 100 == 0:
                print(f'DSP: {i + 1}/{len(trials)} trials', flush=True)
        np.savez_compressed(packed, **columns)
        write_json(stamp_path, dict(signature=signature(spec), spec=spec, sha256=pp.file_hash(packed)))
    # Preserve the original flags where the training and Pi grids intersect.
    aligned = old[old.start_frame.mod(STRIDE).eq(0)]
    rows, checked = [], 0
    for (person, trial), group in old.groupby(['person_id', 'trial_id'], sort=False):
        db = columns[f'p{person}_{trial}']
        originals = {int(r.start_frame): r for r in group.itertuples(index=False)}
        for window_id, start in enumerate(range(0, db.shape[1] - WINDOW_SIZE + 1, STRIDE)):
            row = group.iloc[0].to_dict()
            row.update(window_id=window_id, start_frame=start, selected=0, npy_path='', png_path='',
                       reason='inference_only_added_window')
            if start in originals:
                original = originals[start]
                row.update(selected=int(original.selected), npy_path=original.npy_path,
                           png_path=original.png_path, reason=original.reason)
                np.testing.assert_allclose(window_to_image(db[:, start:start + WINDOW_SIZE]),
                                           np.load(source / original.npy_path, allow_pickle=False),
                                           atol=2e-7, rtol=0)
                checked += 1
            rows.append(row)
    if checked != len(aligned):
        raise ValueError('Pi replay grid is missing an aligned training window')
    windows = pd.DataFrame(rows, columns=old.columns)
    pd.testing.assert_series_equal(windows.groupby(['person_id', 'trial_id']).selected.sum(),
                                   aligned.groupby(['person_id', 'trial_id']).selected.sum())
    windows.trial_id = 'p' + windows.person_id.astype(str) + '_' + windows.trial_id
    windows['label_id'] = windows.label.eq('fall').astype(int)
    hashes[packed.relative_to(root).as_posix()] = pp.file_hash(packed)
    print(f'Inputs: {len(trials)} trials / {len(windows)} windows / stride {STRIDE / FRAME_RATE:g}s; '
          f'{len(old) - checked} original windows outside the Pi grid', flush=True)
    return dict(root=root, windows=windows, columns=columns, source_hashes=hashes,
                signature=signature(spec))


def replay_bundle(base, inputs, stream):
    trials = base.trials.copy()
    windows = inputs['windows'][inputs['windows'].trial_id.isin(trials.trial_id)]
    counts = windows.groupby('trial_id').size()
    trials['n_windows'] = trials.trial_id.map(counts)
    trials['stride_sec'] = STRIDE / FRAME_RATE
    return replace(base, windows=windows, trials=trials,
                   validation={base.seeds[0]: stream}, source_hashes=base.source_hashes | inputs['source_hashes'])


def _predict(model, frame, inputs, batch_size):
    import torch
    mean = torch.tensor([.485, .456, .406]).view(1, 3, 1, 1)
    std = torch.tensor([.229, .224, .225]).view(1, 3, 1, 1)
    probabilities = []
    with torch.inference_mode():
        for start in range(0, len(frame), batch_size):
            images = [window_to_image(inputs['columns'][r.trial_id][:, r.start_frame:r.start_frame + WINDOW_SIZE])
                      for r in frame.iloc[start:start + batch_size].itertuples(index=False)]
            x = torch.from_numpy(np.stack(images)).unsqueeze(1).repeat(1, 3, 1, 1)
            x = ((x - mean) / std).contiguous(memory_format=torch.channels_last)
            probabilities.extend(torch.softmax(model(x), dim=1)[:, 1].cpu().tolist())
    return np.asarray(probabilities)


def ensure_stream(inputs, base, role, folder, manifest, batch_size=32, threads=4):
    """Replay raw probabilities. The deployment protocol also checks the persisted policy lock."""
    import torch
    from raspberry_pi.src.model.inference import FallClassifier
    if role not in ('val', 'test'):
        raise ValueError('Only validation/test replay is supported')
    if role == 'test':
        # Read the persisted lock rather than accepting an in-memory flag.
        lock = json.loads((folder / 'manifest.json').read_text(encoding='utf-8')).get('validation_lock')
        if lock is None or lock != manifest.get('validation_lock'):
            raise ValueError('Persist matching validation selections before test replay')
        for name, digest in lock['source_hashes'].items():
            if pp.file_hash(inputs['root'] / name) != digest:
                raise ValueError(f'Validation source changed after locking: {name}')
        for name, digest in lock['output_hashes'].items():
            if pp.file_hash(folder / name) != digest:
                raise ValueError(f'Locked validation output changed: {name}')
    seed = base.seeds[0]
    prefix = pp.results_prefix(base.experiment, seed)
    checkpoints = {int(fold): inputs['root'] / 'ai/outputs/checkpoints' / base.out / f'{prefix}_fold{fold}.pt'
                   for fold in sorted(base.split.fold.unique())}
    spec = dict(input_signature=inputs['signature'], role=role, experiment=base.experiment, seed=seed,
                checkpoint_hashes={str(k): pp.file_hash(v) for k, v in checkpoints.items()},
                split_sha256=pp.file_hash(base.logs / 'split.csv'),
                code_hashes={p.name: pp.file_hash(p) for p in
                             (Path(__file__), inputs['root'] / 'raspberry_pi/src/model/inference.py')},
                torch=torch.__version__, batch_size=batch_size, threads=threads)
    path = folder / ('validation_probs.csv' if role == 'val' else 'test_probs.csv')
    saved = manifest.get('streams', {}).get(role, {})
    if path.is_file() and saved.get('signature') == signature(spec) and saved.get('sha256') == pp.file_hash(path):
        print(f'{base.out}: reused {role} probabilities', flush=True)
        return pd.read_csv(path, float_precision='round_trip')
    torch.set_num_threads(threads)
    parts = []
    for fold, checkpoint in checkpoints.items():
        ckpt = torch.load(checkpoint, map_location='cpu', weights_only=True)
        if (ckpt['seed'], ckpt['fold'], ckpt['experiment']) != (seed, fold, base.experiment):
            raise ValueError(f'Checkpoint identity differs: {checkpoint}')
        for member in ('train', 'val', 'test'):
            expected = set(base.split.loc[(base.split.fold == fold) & base.split.role.eq(member), 'trial_id'])
            if set(ckpt['trials'][member]) != expected:
                raise ValueError(f'Checkpoint split differs: {checkpoint}')
        ids = set(base.split.loc[(base.split.fold == fold) & base.split.role.eq(role), 'trial_id'])
        frame = inputs['windows'][inputs['windows'].trial_id.isin(ids)].sort_values(['trial_id', 'start_frame'])
        classifier = FallClassifier(str(checkpoint), device='cpu')
        model = classifier.model.to(memory_format=torch.channels_last)
        result = frame[['person_id', 'trial_id', 'label', 'label_id', 'window_id', 'start_frame', 'selected']].rename(
            columns={'label': 'trial_label', 'selected': 'window_selected'})
        result['window_start_sec'] = frame.start_frame / FRAME_RATE
        result['window_end_sec'] = result.window_start_sec + WINDOW_SIZE / FRAME_RATE
        result['prob'] = _predict(model, frame, inputs, batch_size)
        result['fold'] = fold
        parts.append(result)
        print(f'{base.out}: {role} fold {fold} / {len(frame)} windows', flush=True)
        del ckpt, classifier, model
    stream = pd.concat(parts, ignore_index=True).sort_values(['fold', 'person_id', 'trial_id', 'start_frame'])
    pp.validate_stream(stream, replay_bundle(base, inputs, stream), role)
    stream.to_csv(path, index=False)
    manifest.setdefault('streams', {})[role] = dict(signature=signature(spec), spec=spec, sha256=pp.file_hash(path))
    write_json(folder / 'manifest.json', manifest)
    return stream


def summarize_test_windows(test, policies, trials, summary):
    from sklearn.metrics import f1_score, recall_score

    keys = ['fold', 'method', 'threshold_on']
    windows = test.loc[test.window_selected.eq(1)].merge(policies[keys], on='fold')
    windows['prediction'] = windows.prob.ge(windows.threshold_on)

    def metrics(group):
        return dict(n_window=len(group), window_f1=f1_score(group.label_id, group.prediction, zero_division=0),
                    window_recall=recall_score(group.label_id, group.prediction, zero_division=0))

    overall = pd.DataFrame([dict(method=method, **metrics(group))
                            for method, group in windows.groupby('method')])
    person_keys = ['method', 'fold', 'person_id']
    per_person = pd.DataFrame([dict(zip(person_keys, key), **metrics(group))
                               for key, group in windows.groupby(person_keys)])
    events = pd.DataFrame([dict(zip(person_keys, key), **pp.event_summary(group))
                           for key, group in trials.groupby(person_keys)])
    return (summary.merge(overall, on='method', validate='one_to_one'),
            events.merge(per_person, on=person_keys, how='left', validate='one_to_one')
            .merge(policies[keys + ['consecutive']], on=['fold', 'method'], validate='many_to_one'))


def run_protocol(inputs, source_out='loso_p7_full', seed=1, experiment='radar_specaug', search=None, *,
                 plateau_tolerance=0.0, objective='trial_f1'):
    """Select on validation, persist the policy lock, then replay and score test."""
    root = inputs['root']
    if source_out not in pp.discover_runs(root, seed):
        raise ValueError(f'Choose a retained run: {source_out}')
    trial_f1 = objective == 'trial_f1'
    if objective not in ('trial_f1', 'balanced_accuracy') or (trial_f1 and (search is not None or plateau_tolerance)):
        raise ValueError('Choose trial_f1 with data-derived candidates or balanced_accuracy with a grid')
    settings = dict(thresholds='validation_probability_intervals', consecutive='validation_run_lengths',
                    cooldown_seconds=[0.]) if trial_f1 else (pp.DEFAULT_SEARCH if search is None else search)
    split = pd.read_csv(root / 'ai/outputs/logs' / source_out / 'split.csv')
    base = pp.load_bundle(root, source_out, experiment, (seed,), person_ids=split.person_id.unique())
    test_people = set()
    if source_out.startswith('loso_'):
        for fold, group in base.split.groupby('fold'):
            held_out = group.loc[group.role.eq('test'), 'person_id'].unique()
            if (len(held_out) != 1 or held_out[0] in test_people
                    or group.loc[group.role.ne('test'), 'person_id'].isin(held_out).any()):
                raise ValueError(f'Fold {fold}: test person must be absent from train and validation')
            test_people.add(held_out[0])
    folder_name = f'{source_out}_{pp.results_prefix(experiment, seed)}_f1' if trial_f1 else source_out
    folder = root / 'ai/outputs/postprocessing' / folder_name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'manifest.json'
    manifest = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    validation = ensure_stream(inputs, base, 'val', folder, manifest)
    bundle = replay_bundle(base, inputs, validation)
    if trial_f1:
        policies, grid = pp.select_f1_policies(bundle)
    else:
        policies, grid = pp.select_policies(bundle, settings, plateau_tolerance=plateau_tolerance)
    policies.to_csv(folder / 'selected_policies.csv', index=False)
    grid.to_csv(folder / 'validation_search.csv', index=False)
    code_paths = [Path(__file__), Path(pp.__file__), root / 'raspberry_pi/src/alert/alarm_rules.py']
    checkpoint_paths = list((root / 'ai/outputs/checkpoints' / source_out).glob(f'{pp.results_prefix(experiment, seed)}_fold*.pt'))
    hashes = bundle.source_hashes | {p.relative_to(root).as_posix(): pp.file_hash(p) for p in code_paths + checkpoint_paths}
    manifest.update(schema_version=1, out=source_out, experiment=experiment, seed=seed, deployable=False,
                    stride_sec=STRIDE / FRAME_RATE, window_sec=WINDOW_SIZE / FRAME_RATE,
                    objective=f'validation_{objective}', search=settings, plateau_tolerance=plateau_tolerance,
                    validation_lock=dict(source_hashes=hashes,
                        output_hashes={name: pp.file_hash(folder / name) for name in
                                       ('validation_probs.csv', 'selected_policies.csv', 'validation_search.csv')},
                        objective=f'validation_{objective}', search=settings, plateau_tolerance=plateau_tolerance,
                        policies=json.loads(policies.to_json(orient='records'))),
                    limitations=['One seed; no between-seed uncertainty estimate.',
                                 'Short independent trials; no continuous-monitoring FA/hour claim.',
                                 'Latency relative to PBC peak, not human-labelled onset.',
                                 'Validation also used for early stopping.',
                                 'Fold policies are not exportable to the final Pi checkpoint.'])
    write_json(path, manifest)  # Must exist on disk before any test predictions are read/computed.
    test = ensure_stream(inputs, base, 'test', folder, manifest)
    summary, trials = pp.score_locked(test, bundle, policies)
    if trial_f1:
        summary = pd.DataFrame([dict(method='optimized', **pp.summarize_trial_decisions(trials))])
        by_person = pd.DataFrame([
            dict(fold=fold, person_id=person, **pp.summarize_trial_decisions(events))
            for (fold, person), events in trials.groupby(['fold', 'person_id'])
        ]).merge(policies[['fold', 'threshold_on', 'consecutive']], on='fold', validate='many_to_one')
    else:
        summary, by_person = summarize_test_windows(test, policies, trials, summary)
    summary.to_csv(folder / 'test_summary.csv', index=False)
    by_person.to_csv(folder / 'test_by_person.csv', index=False)
    manifest['test_summary_sha256'] = pp.file_hash(folder / 'test_summary.csv')
    manifest['test_by_person_sha256'] = pp.file_hash(folder / 'test_by_person.csv')
    write_json(path, manifest)
    return dict(bundle=bundle, policies=policies, grid=grid, summary=summary, by_person=by_person, test=test,
                trials=trials, folder=folder)


if __name__ == '__main__':
    result = run_protocol(prepare_inputs())
    print(result['summary'].round(4).to_string(index=False))
