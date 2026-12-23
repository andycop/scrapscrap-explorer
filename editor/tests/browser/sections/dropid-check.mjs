// What a drop on the map does with the object id it carries (main.js, the canvas's drop handler). The dragged text can
// come from any page or program, so the page places only an object the level holds itself:
//  1. an unplaced crane dropped from the Unplaced list's drag type is placed where it was dropped;
//  2. a drop whose id is a name every object inherits ("__proto__", "constructor", "toString", "hasOwnProperty") or
//     an id the base does not know places nothing: the level's objects and Object.prototype stay as they were, and the
//     page shows no error.
// Nothing is saved, built or installed.
// usage: node dropid-check.mjs OUTDIR [noshots]
import { start } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/dropid-out";
const h = await start(OUT, { width: 1600, height: 950 });
const { page, check, wait, E } = h;

// a drop on the middle of the map, carrying text under the Unplaced list's drag type
const drop = (id) => page.evaluate(async (id) => {
  const { DRAG_TYPE } = await import("/static/js/tools/select.js");
  const cv = document.getElementById("view"), r = cv.getBoundingClientRect();
  const dt = new DataTransfer();
  dt.setData(DRAG_TYPE, id);
  const at = { bubbles: true, cancelable: true, dataTransfer: dt, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 };
  cv.dispatchEvent(new DragEvent("dragover", at));
  cv.dispatchEvent(new DragEvent("drop", at));
}, id);

await h.open("seven-cranes"); await h.settle(); await wait(300);
const id = await E(`const o = S.base.meta.objects.find((o) => o.kind === "crane" && !o.added && !s.isUnplaced(o.id)); return o && o.id;`);
check("a shipped crane to put away", !!id, String(id));

await E("o.putAway(arg);", id); await h.settle(); await wait(200);
check("put away: the crane is unplaced", await E("return s.isUnplaced(arg);", id));
await drop(id); await h.settle(); await wait(300);
check("its id dropped on the map: the crane is placed again", await E("return !s.isUnplaced(arg);", id));

const state = () => E(`return { objects: JSON.stringify(S.level.objects), proto: Object.getOwnPropertyNames(Object.prototype).sort().join(","),
  own: Object.getOwnPropertyNames(S.level.objects).length, protoOfObjects: Object.getPrototypeOf(S.level.objects) === Object.prototype };`);
const before = await state();
for (const bad of ["__proto__", "constructor", "toString", "hasOwnProperty", "not-an-object"]) {
  await drop(bad); await h.settle(); await wait(150);
  const now = await state();
  check(`a drop carrying "${bad}": no object of the level changes and nothing is added to Object.prototype`,
    now.objects === before.objects && now.proto === before.proto && now.own === before.own && now.protoOfObjects,
    now.objects === before.objects ? (now.proto === before.proto ? "" : `Object.prototype: ${now.proto}`) : "the level's objects changed");
}
await h.finish(`${OUT}/results.txt`);
