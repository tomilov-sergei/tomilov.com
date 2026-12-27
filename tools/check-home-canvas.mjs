import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

// Run the actual runtime with controllable layout, timer and image events.
// No network or browser dependency is needed for the scheduling regression.
const source = readFileSync(new URL("../assets/js/features.js", import.meta.url), "utf8");
let timer;
const context = {
  document: { addEventListener() {}, querySelectorAll: () => [], querySelector: () => null },
  window: { addEventListener() {}, setTimeout(fn) { timer = fn; } },
  clearTimeout() { timer = undefined; },
  location: { pathname: "/test/" },
  localStorage: { getItem: () => null },
  console,
};
runInNewContext(source, context);
const viewport = {
  clientWidth: 390, clientHeight: 844,
  getBoundingClientRect: () => ({ left: 0, top: 0, right: 390, bottom: 844 }),
};

function card(id, left, count = 1) {
  const images = Array.from({ length: count }, (_, i) =>
    Object.assign(new EventTarget(), { dataset: { src: id + "-" + i }, closest: () => node }));
  const classes = new Set(["is-placeholder"]);
  const node = {
    left, images, isConnected: true, dataset: {},
    offsetWidth: 178, offsetHeight: 260,
    style: { left: (left + 22.25) * 4 + "px", top: "1650px" },
    classList: {
      contains: (name) => classes.has(name),
      add: (name) => classes.add(name),
      remove: (...names) => names.forEach((name) => classes.delete(name)),
    },
    getBoundingClientRect: () => ({ left: node.left, right: node.left + 44.5, top: 380, bottom: 445 }),
    querySelector: (selector) => selector === "[data-canvas-card-template]"
      ? { parentNode: node, content: { cloneNode: () => images }, remove() {} } : null,
    querySelectorAll: () => images,
    insertBefore(content) { assert.equal(content, images); },
  };
  return node;
}

async function settle(controller, scale = 0.25) {
  controller.update({ scale, x: 0, y: 0 });
  timer?.();
  await new Promise(setImmediate);
}

const stack = card("stack", 173, 3);
const cards = [stack, ...Array.from({ length: 23 }, (_, i) => card("cover" + i, 40 + i))];
const outside = card("outside", 391);
const surface = { isConnected: true, querySelectorAll: () => [...cards, outside] };
const controller = context.initHomeCanvasVisibility(viewport, surface);
const images = cards.flatMap((node) => node.images);
const requested = () => images.filter((img) => img.src).length;
const complete = (image) => image.dispatchEvent(new Event("load"));

await settle(controller, 0.15);
assert.equal(requested(), 0, "overview stays lightweight");
await settle(controller);
assert.equal(requested(), 8, "at most eight requests start at once");
assert.equal(stack.images[2].src, "stack-2", "foreground is first");
assert.equal(stack.images[0].src, undefined);
assert.equal(outside.images[0].src, undefined);
assert.ok(cards.every((node) => node.classList.contains("is-hydrated")), "small cards beyond batch 1");
for (const image of images.filter((img) => img.src)) complete(image);
assert.equal(requested(), 16, "completion frees slots without a gesture");
assert.equal(stack.images[1].src, undefined, "covers have priority");
for (const image of images.filter((img) => img.src)) complete(image);
assert.equal(requested(), 24);
for (const image of images.filter((img) => img.src)) complete(image);
assert.equal(requested(), 26, "all layers fill with no hover");
for (const image of images) complete(image);

// Panning must drop queued work without losing track of previous downloads.
const group = Array.from({ length: 12 }, (_, i) => card("old" + i, 50 + i));
const target = card("next", 401);
target.images[0].dataset.fallbackSrc = "original";
const second = context.initHomeCanvasVisibility(viewport, { isConnected: true, querySelectorAll: () => [...group, target] });
await settle(second);
group.forEach((node) => { node.left = -80; });
target.left = 300;
await settle(second);
assert.equal(target.images[0].src, undefined);
for (const node of group) complete(node.images[0]);
assert.equal(group.filter((node) => node.images[0].src).length, 8);
assert.equal(target.images[0].src, "next-0");
target.images[0].dispatchEvent(new Event("error"));
assert.equal(target.images[0].src, "original");
assert.ok(!target.images[0].hidden);
complete(target.images[0]);

// The initial templates should hydrate before any timer or JSON round trip.
// Width and height here are unscaled CSS boxes (as returned by offsetWidth).
function withPreviews(image, width, height, edges = [240, 480, 960]) {
  image.offsetWidth = 254;
  image.offsetHeight = 148;
  image.getAttribute = (name) => name === "width" ? width : height;
  image.dataset.previews = JSON.stringify(Object.fromEntries(edges.map((edge) => [edge, edge + ".webp"])));
}
const responsive = card("telegram", 170, 3);
const [portrait, small, front] = responsive.images;
withPreviews(front, 2560, 1574);
withPreviews(small, 640, 380, [240, 480]);
withPreviews(portrait, 1000, 2000);
context.window.devicePixelRatio = 3;
const zoom = context.initHomeCanvasVisibility(viewport, { isConnected: true, querySelectorAll: () => [responsive] });
zoom.update({ scale: 0.25 });
await new Promise(setImmediate);
assert.equal(timer, undefined);
assert.equal(front.src, "240.webp", "small phone cover");
assert.equal(portrait.src, "480.webp", "cover crop increases the required long edge");
assert.equal(small.src, "240.webp", "all layers fill");
complete(small);
complete(portrait);
await settle(zoom, 0.6);
assert.equal(front.src, "240.webp", "zoom cannot replace an in-flight image");
assert.equal(small.src, "480.webp");
assert.equal(portrait.src, "960.webp");
complete(front);
assert.equal(front.src, "480.webp", "upgrade starts when the previous image finishes");
complete(small);
complete(portrait);
await settle(zoom, 2);
assert.equal(small.src, "480.webp", "largest available variant");
front.dispatchEvent(new Event("error"));
assert.equal(front.src, "telegram-2", "preview errors retry the original");
complete(front);
assert.equal(front.src, "telegram-2", "the original supersedes a queued upgrade");
await settle(zoom, 0.25);
assert.equal(portrait.src, "960.webp", "zooming out never downgrades a loaded image");
assert.equal(front.src, "telegram-2");

// A cached chunk can be older than the HTML when a new post moves other
// cards between topics. Revalidate it once, coalescing requests for siblings.
let requests = 0;
context.fetch = async (url, options) => {
  requests += 1;
  assert.equal(url, "/assets/canvas/ru-brands-0.json");
  assert.equal(options.cache, "no-cache");
  return { ok: true, json: () => ({ "post:1": "one", "post:2": "two" }) };
};
assert.deepEqual(await Promise.all([1, 2].map((id) =>
  context.loadHomeCanvasNodeContent({ dataset: { canvasCard: "brands-0|post:" + id } })
)), ["one", "two"]);
assert.equal(requests, 1);
context.fetch = async (url, options) => {
  assert.equal(url, "/screenshots/2245/");
  assert.equal(options.cache, "no-cache");
  assert.equal(options.headers.Accept, "text/html");
  return { ok: true };
};
assert.ok((await context.fetchPageHtml("/screenshots/2245/")).ok);
console.log("Home canvas OK: templates, preview sizes, zoom, stacks, concurrency, pan, overview, fallbacks, chunk and HTML cache");
