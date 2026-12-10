// SPDX-License-Identifier: GPL-3.0-or-later
// One problem with the level, in three plain parts: what is wrong, why it matters in the game, what to do.
//   level   "error" | "warning" | "info"
//   what, why, todo   sentences shown to the user
//   id      the object it concerns (clicking selects it); x, z  where it is on the map
//   fix     a one-click fix (problems.js FIXES)
//   tool    the tool to open when the problem is not about one object
//   blocks  true when the build refuses or fails because of it
export function issue(level, what, why, todo, extra = {}) {
  return Object.assign({ level, what, why, todo, msg: [what, why, todo].filter(Boolean).join(" ") }, extra);
}

// Metres for messages: one decimal, never rounded back inside a limit ("7.04 m higher" when 7 m is the limit
// reads "7.1 m", not "7.0 m"), no sign.
export function metres(v, limit) {
  const a = Math.abs(v);
  let s = a >= 10 ? a.toFixed(0) : a.toFixed(1);
  if (limit !== undefined && a > limit && +s <= limit) s = (Math.ceil(a * 10) / 10).toFixed(1);
  return `${s} m`;
}

export const plural = (n, one, many = `${one}s`) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;
