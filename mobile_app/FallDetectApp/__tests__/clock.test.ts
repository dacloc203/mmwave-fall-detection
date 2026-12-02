import { sampleServerClock } from '../src/services/clock';

const header = 'Sat, 31 Oct 2026 05:38:01 GMT';
const server = Date.parse(header);

test('clock comparison accounts for request duration on both slow and fast phones', () => {
  const slow = sampleServerClock(header, server - 51000, server - 50800, 200)!;
  expect(slow.offsetMs).toBe(50900);
  const fast = sampleServerClock(header, server + 51000, server + 51200, 200)!;
  expect(fast.offsetMs).toBe(-51100);
});

test('normal clocks have zero measured offset and absent or invalid Date produces no sample', () => {
  const normal = sampleServerClock(header, server - 500, server + 500, 1000)!;
  expect(normal.offsetMs).toBe(0);
  expect(sampleServerClock(null, server, server + 10, 10)).toBeNull();
  expect(sampleServerClock('invalid', server, server + 10, 10)).toBeNull();
});

test('a long request or a phone clock jump cannot be used to correct request timestamps', () => {
  expect(sampleServerClock(header, server, server + 15000, 15000)?.offsetMs).toBeNull();
  expect(sampleServerClock(header, server, server + 60000, 20)?.offsetMs).toBeNull();
});
