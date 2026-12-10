// SPDX-License-Identifier: GPL-3.0-or-later
// Undo / redo. Every edit pushes a command { label, undo(), redo() } after it has been applied.
import { N } from "./compose.js";
import { S, emit } from "./state.js";

const undoStack = [], redoStack = [];
const LIMIT = 200;

export const history = {
  push(cmd) {
    undoStack.push(cmd);
    if (undoStack.length > LIMIT) undoStack.shift();
    redoStack.length = 0;
    markDirty();
    emit("history");
  },
  undo() {
    const c = undoStack.pop(); if (!c) return null;
    c.undo(); redoStack.push(c); markDirty(); emit("history"); return c.label;
  },
  redo() {
    const c = redoStack.pop(); if (!c) return null;
    c.redo(); undoStack.push(c); markDirty(); emit("history"); return c.label;
  },
  clear() { undoStack.length = 0; redoStack.length = 0; emit("history"); },
  get canUndo() { return undoStack.length > 0; },
  get canRedo() { return redoStack.length > 0; },
  peekUndo() { return undoStack[undoStack.length - 1]?.label; },
  peekRedo() { return redoStack[redoStack.length - 1]?.label; },
};

export function markDirty() { S.dirty = true; emit("dirty"); }

const clone = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));

// A command that swaps a JSON value inside the level document. get/set address the value.
export function valueCmd(label, get, set, before, after, onApply) {
  before = clone(before); after = clone(after);
  return {
    label,
    undo() { set(clone(before)); onApply && onApply(); },
    redo() { set(clone(after)); onApply && onApply(); },
  };
}

// Grid stroke: snapshot the whole grid at stroke start, then keep only the changed rectangle.
export class GridStroke {
  constructor(label, getGrid, onApply) {
    this.label = label; this.getGrid = getGrid; this.onApply = onApply;
    this.before = getGrid().slice();
    this.i0 = N; this.i1 = -1; this.j0 = N; this.j1 = -1;
  }
  touch(i0, i1, j0, j1) {
    this.i0 = Math.min(this.i0, Math.max(0, i0)); this.i1 = Math.max(this.i1, Math.min(N - 1, i1));
    this.j0 = Math.min(this.j0, Math.max(0, j0)); this.j1 = Math.max(this.j1, Math.min(N - 1, j1));
  }
  finish() {
    if (this.i1 < this.i0) return null;
    const g = this.getGrid(), W = this.i1 - this.i0 + 1, Hh = this.j1 - this.j0 + 1;
    const a = new Float32Array(W * Hh), b = new Float32Array(W * Hh);
    let changed = false;
    for (let j = 0; j < Hh; j++)
      for (let i = 0; i < W; i++) {
        const k = (this.j0 + j) * N + this.i0 + i;
        a[j * W + i] = this.before[k]; b[j * W + i] = g[k];
        if (a[j * W + i] !== b[j * W + i]) changed = true;
      }
    this.before = null;
    if (!changed) return null;
    const { i0, j0, getGrid, onApply } = this;
    const put = (src) => {
      const g2 = getGrid();
      for (let j = 0; j < Hh; j++) for (let i = 0; i < W; i++) g2[(j0 + j) * N + i0 + i] = src[j * W + i];
      onApply && onApply();
    };
    return { label: this.label, undo: () => put(a), redo: () => put(b) };
  }
}
