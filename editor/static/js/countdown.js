// SPDX-License-Identifier: GPL-3.0-or-later
// The time left of a build as the Build window and the player page's wait screen show it, from the server's answers
// (GET /api/build/progress "remaining", seconds). Between answers it counts down by itself. An answer lower than the
// count is taken at once. A rise is taken only when it is big (more than 15 s and more than 15% of the count), or when
// the count is under 3 s and the answer is not: a small rise stops the count instead, where it stands, until an answer
// is no higher. So the time left neither runs down past what the server says and jumps back up, nor stands at "a few
// seconds" while the server says more. (The editor's choices, judged on recorded builds replayed: see
// docs/testing.md.)
export function countdown(clock = () => performance.now() / 1000) {
  let rem = null, at = 0, held = false;
  const left = () => (rem == null ? null : Math.max(0, held ? rem : rem - (clock() - at)));
  return {
    take(r) {                                            // an answer of the server: seconds left, or null (none yet)
      if (r == null || !(r >= 0)) return;
      const cur = left(), t = clock();
      if (cur == null || r <= cur || (cur < 3 && r >= 3) || r > cur + Math.max(15, 0.15 * cur)) { rem = r; at = t; held = false; }
      else { rem = cur; at = t; held = true; }
    },
    get left() { return left(); },                       // seconds left now, or null before the first answer
  };
}
