import test from 'node:test';
import assert from 'node:assert/strict';
import { IotTracker } from '../src/services/iotProtocol.ts';

const heartbeat = (values = {}) => JSON.stringify({
  version: 1, device_id: 'pi-01', boot_id: 'boot1', sequence: 1,
  system_on: true, radar_connected: true, ...values,
});

test('fresh heartbeat expires while broker can stay connected', () => {
  const state = new IotTracker();
  assert.ok(state.heartbeat(heartbeat(), 1000));
  assert.equal(state.fresh(16000), true);
  assert.equal(state.fresh(16001), false);
});

test('repeated retained online does not hide a missing heartbeat', () => {
  const state = new IotTracker();
  state.availability('online', 0);
  state.availability('online', 14000);
  assert.equal(state.fresh(16000), false);
});

test('offline LWT clears device freshness and next heartbeat recovers it', () => {
  const state = new IotTracker();
  state.heartbeat(heartbeat(), 1);
  state.availability('offline', 2);
  assert.equal(state.fresh(2), false);
  state.heartbeat(heartbeat({ sequence: 2 }), 3);
  assert.equal(state.fresh(3), true);
});

test('malformed, retained and other-device heartbeats are rejected', () => {
  const state = new IotTracker();
  for (const value of ['bad', '{}', heartbeat({ device_id: 'other' }), heartbeat({ sequence: -1 })]) {
    assert.equal(state.heartbeat(value, 1), null);
  }
  assert.equal(state.heartbeat(heartbeat(), 1, true), null);
  assert.equal(state.lastSeen, null);
});

test('duplicate heartbeat cannot refresh stale sensor state', () => {
  const state = new IotTracker();
  state.heartbeat(heartbeat(), 1);
  assert.equal(state.heartbeat(heartbeat(), 20000), null);
  assert.equal(state.fresh(20000), false);
});

test('SIM heartbeat accepts worker status and rejects malformed booleans', () => {
  const state = new IotTracker();
  assert.equal(state.heartbeat(heartbeat({ sim: { stage: 'idle', running: 'yes' } }), 1), null);
  const status = state.heartbeat(heartbeat({ sim: { stage: 'calling', running: true, pending: true } }), 2);
  assert.equal(status.sim.stage, 'calling');
});

test('new Pi boot restarts sequence numbering', () => {
  const state = new IotTracker();
  state.heartbeat(heartbeat({ sequence: 100 }), 1);
  assert.ok(state.heartbeat(heartbeat({ boot_id: 'boot2' }), 2));
});

test('QoS1 legacy repeats coalesce during an active episode', () => {
  const state = new IotTracker();
  assert.equal(state.acceptFall('1', false), true);
  assert.equal(state.acceptFall('1', false), false);
  state.dismiss();
  assert.equal(state.acceptFall('1', false), true);
});

test('active bridge alarm suppresses a second notification from raw fall', () => {
  assert.equal(new IotTracker().acceptFall('1', true), false);
});

test('retained fall is never raised as a new event', () => {
  assert.equal(new IotTracker().acceptFall('1', false, true), false);
});

test('versioned events deduplicate by event ID even after dismiss', () => {
  const state = new IotTracker();
  const event = JSON.stringify({ version: 1, type: 'fall', device_id: 'pi-01', event_id: 'event-1' });
  assert.equal(state.acceptFall(event, false), true);
  state.dismiss();
  assert.equal(state.acceptFall(event, false), false);
});

test('stale and other-device bridge revisions cannot dismiss current alarm', () => {
  const state = new IotTracker();
  const bridge = (revision, active, device_id = 'pi-01') => JSON.stringify({
    version: 1, device_id, revision, active, alert_id: active ? 'a' : null,
  });
  assert.equal(state.bridgeState(bridge(3, true)), true);
  assert.equal(state.bridgeState(bridge(2, false)), null);
  assert.equal(state.bridgeState(bridge(4, false, 'other')), null);
  assert.equal(state.bridgeState(bridge(4, false)), false);
});

test('configured device IDs remain supported', () => {
  const state = new IotTracker('pi-02');
  assert.ok(state.heartbeat(heartbeat({ device_id: 'pi-02' }), 1));
});
