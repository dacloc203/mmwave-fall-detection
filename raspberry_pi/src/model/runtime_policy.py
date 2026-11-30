"""Load a validation-selected policy bound to one checkpoint and window cadence."""
from hashlib import sha256
import json
from pathlib import Path

from ..alert.alarm_rules import AlarmConfig


def load_runtime_policy(checkpoint, policy_path=None):
    checkpoint = Path(checkpoint)
    path = Path(policy_path) if policy_path is not None else checkpoint.with_suffix('.policy.json')
    if not path.exists() and policy_path is None:
        return None
    payload = json.loads(path.read_text(encoding='utf-8'))
    if payload.get('schema_version') != 1 or payload.get('kind') != 'threshold_consecutive_cooldown':
        raise ValueError('Unsupported runtime policy schema')
    if payload.get('checkpoint_sha256') != sha256(checkpoint.read_bytes()).hexdigest():
        raise ValueError('Runtime policy belongs to a different checkpoint')
    if payload.get('temperature') != 1.:
        raise ValueError('This runtime policy expects raw model probabilities, T=1')
    AlarmConfig(payload['threshold'], payload['consecutive'], cooldown_sec=payload['cooldown_sec'])
    return payload


def validate_policy_timing(policy, stride_frames, window_frames, frame_rate_hz):
    if stride_frames <= 0:
        raise ValueError('Stride must be positive')
    if policy is not None and (policy.get('stride_frames') != stride_frames
                               or policy.get('window_frames') != window_frames
                               or policy.get('frame_rate_hz') != frame_rate_hz):
        raise ValueError('Runtime window/stride differs from the validation-selected policy')


def resolve_runtime_settings(checkpoint, default_threshold, default_consecutive, *, stride_frames,
                             window_frames, frame_rate_hz, threshold=None, consecutive=None,
                             cooldown_sec=None, policy_path=None):
    policy = load_runtime_policy(checkpoint, policy_path)
    validate_policy_timing(policy, stride_frames, window_frames, frame_rate_hz)
    values = dict(threshold=default_threshold, consecutive=default_consecutive, cooldown_sec=0.)
    if policy is not None:
        values.update({key: policy[key] for key in values})
    for name, override in [('threshold', threshold), ('consecutive', consecutive), ('cooldown_sec', cooldown_sec)]:
        if override is not None:
            values[name] = override
    AlarmConfig(values['threshold'], values['consecutive'], cooldown_sec=values['cooldown_sec'])
    return values
