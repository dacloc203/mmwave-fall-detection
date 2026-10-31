import { sampleServerClock, clockWarning } from '../src/services/clock';

const header = 'Sat, 31 Oct 2026 05:38:01 GMT';
const server = Date.parse(header);

test('clock comparison accounts for request duration and flags both slow and fast phones', () => {
  const slow = sampleServerClock(header, server - 51000, server - 50800, 200)!;
  expect(slow.offsetMs).toBe(50900);
  expect(clockWarning(slow.offsetMs, slow.uncertaintyMs)).toContain('chậm hơn máy chủ');
  const fast = sampleServerClock(header, server + 51000, server + 51200, 200)!;
  expect(clockWarning(fast.offsetMs, fast.uncertaintyMs)).toContain('nhanh hơn máy chủ');
});

test('normal header precision or absent Date does not produce a spurious warning', () => {
  const normal = sampleServerClock(header, server - 500, server + 500, 1000)!;
  expect(clockWarning(normal.offsetMs, normal.uncertaintyMs)).toBeNull();
  expect(sampleServerClock(null, server, server + 10, 10)).toBeNull();
  expect(sampleServerClock('invalid', server, server + 10, 10)).toBeNull();
});

test('a long request or a phone clock jump cannot be used to correct request timestamps', () => {
  expect(sampleServerClock(header, server, server + 15000, 15000)?.offsetMs).toBeNull();
  expect(sampleServerClock(header, server, server + 60000, 20)?.offsetMs).toBeNull();
});
