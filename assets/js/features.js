// Feature runtime: loaded by the small route-aware bootstrap only when a page needs it.
const storedLanguageKey = "tomilov-language";

const ui = {
  ru: {
    postsEmpty: "Постов пока нет.",
    postsLoadError: "Не получилось загрузить архив.",
    photosEmpty: "Фотографий пока нет.",
    photosLoadError: "Не получилось загрузить фотографии.",
    openPhoto: "Открыть фото",
    viewer: "Просмотр фотографии",
    previousPhoto: "Предыдущее фото",
    nextPhoto: "Следующее фото",
    closePhoto: "Закрыть",
    allTechniques: "Все",
    filmTechnique: "Плёнка",
    iphoneTechnique: "iPhone",
    filmCamera: "Leica M6 — плёнка",
    filmPhoto: "Плёночная фотография",
    fit: "Вписать",
    actual: "Увеличить",
    canvasPostLoading: "Загружаю пост...",
    canvasPostLoadError: "Не получилось открыть пост.",
    closePost: "Закрыть пост",
    openPostPage: "Открыть страницу поста",
  },
  en: {
    postsEmpty: "No posts yet.",
    postsLoadError: "Could not load the archive.",
    photosEmpty: "No photos yet.",
    photosLoadError: "Could not load photos.",
    openPhoto: "Open photo",
    viewer: "Photo viewer",
    previousPhoto: "Previous photo",
    nextPhoto: "Next photo",
    closePhoto: "Close",
    allTechniques: "All",
    filmTechnique: "Film",
    iphoneTechnique: "iPhone",
    filmCamera: "Leica M6 — film",
    filmPhoto: "Film photograph",
    fit: "Fit",
    actual: "Zoom",
    canvasPostLoading: "Loading post...",
    canvasPostLoadError: "Could not open the post.",
    closePost: "Close post",
    openPostPage: "Open post page",
  },
};

let photoViewerState = null;
let photoViewerScrollLockState = null;

const photoViewerSwipeCloseThreshold = 72;
const photoViewerSwipeDirectionRatio = 1.25;

const homeCanvasSize = {
  width: 7000,
  height: 6600,
  centerX: 3500,
  centerY: 3300,
};
const homeCanvasZoomAnimationMs = 240;
const homeCanvasView = {
  minScale: 0.12,
  maxScale: 2.5,
  toolbarZoomStep: 1.2,
  wheelZoomSensitivity: 0.006,
};
const homeCanvasHydration = {
  cardsPerBatch: 16,
  concurrentImages: 8,
  maxCards: 48,
  delayMs: 48,
};
const homeCanvasCardSelector = "[data-canvas-card]";
const homeCanvasContentChunks = new Map();

const homeCanvasThemes = [
  {
    id: "ai",
    angle: -1.62,
    color: "oklch(58.5% 0.17 289)",
    label: { ru: "AI", en: "AI" },
  },
  {
    id: "photos",
    angle: -0.82,
    color: "oklch(67.6% 0.12 174)",
    label: { ru: "Фото", en: "Photos" },
  },
  {
    id: "products",
    angle: -0.08,
    color: "oklch(61.8% 0.14 249)",
    label: { ru: "Продукты", en: "Products" },
  },
  {
    id: "design",
    angle: 0.58,
    color: "oklch(64% 0.17 28.3)",
    label: { ru: "Дизайн", en: "Design" },
  },
  {
    id: "myphotos",
    angle: 1.2,
    color: "oklch(69.4% 0.13 78.8)",
    label: { ru: "Мои фото", en: "My photos" },
  },
  {
    id: "games",
    angle: 2.42,
    color: "oklch(58.4% 0.15 274)",
    label: { ru: "Игры", en: "Games" },
  },
  {
    id: "brands",
    angle: -2.62,
    color: "oklch(62.5% 0.01 81.8)",
    label: { ru: "Бренды", en: "Brands" },
  },
];

document.addEventListener("click", (event) => {
  const languageLink = event.target.closest("[data-language-link]");
  if (languageLink) {
    handleLanguageClick(event, languageLink);
    return;
  }

  const photoTrigger = event.target.closest("[data-photo-index]");
  if (photoTrigger) {
    event.preventDefault();
    openPhoto(Number(photoTrigger.dataset.photoIndex || 0));
    return;
  }

  const screenshotImageTrigger = event.target.closest("[data-screenshot-image]");
  if (screenshotImageTrigger) {
    event.preventDefault();
    const image = screenshotImageTrigger.querySelector("img");
    if (image) openScreenshotImage(image);
    return;
  }

  const screenshotImage = event.target.closest(".screenshot-media-item.is-image > img");
  if (screenshotImage) {
    event.preventDefault();
    openScreenshotImage(screenshotImage);
    return;
  }

  const youtubeTrigger = event.target.closest("[data-youtube]");
  if (youtubeTrigger) {
    activateYouTube(youtubeTrigger);
  }
});

document.addEventListener("error", (event) => {
  const image = event.target;
  if (!(image instanceof HTMLImageElement) || !image.dataset.fallbackSrc) return;
  const fallback = image.dataset.fallbackSrc;
  delete image.dataset.fallbackSrc;
  image.closest("picture")?.querySelectorAll("source").forEach((source) => source.remove());
  image.removeAttribute("srcset");
  image.removeAttribute("sizes");
  image.src = fallback;
}, true);

window.addEventListener("popstate", () => {
  swapPage(location.href, { push: false, remember: false }).catch(() => {
    location.reload();
  });
});

initPage();
applySavedLanguage();

function initPage() {
  updateLanguageSwitcherState();

  const feed = document.querySelector("[data-telegram-feed]");
  if (feed && !feed.dataset.feedReady) {
    feed.dataset.feedReady = "true";
    initTelegramFeed(feed);
  }

  const photoFeed = document.querySelector("[data-photo-feed]");
  if (photoFeed && !photoFeed.dataset.feedReady) {
    photoFeed.dataset.feedReady = "true";
    initPhotoFeed(photoFeed);
  }

  const homeCanvas = document.querySelector("[data-home-canvas]");
  if (homeCanvas && !homeCanvas.dataset.canvasReady) {
    homeCanvas.dataset.canvasReady = "true";
    initHomeCanvas(homeCanvas);
  }

  const barcelonaGuide = document.querySelector("[data-barcelona-guide]");
  if (barcelonaGuide && !barcelonaGuide.dataset.guideReady) {
    barcelonaGuide.dataset.guideReady = "true";
    initBarcelonaGuide(barcelonaGuide);
  }
}

function initHomeCanvas(root) {
  const lang = currentLanguage();
  const viewport = root.querySelector("[data-canvas-viewport]");
  const surface = root.querySelector("[data-canvas-surface]");
  const toolbar = root.querySelector("[data-canvas-toolbar]");
  const nodes = surface?.querySelector("[data-canvas-nodes]");

  if (!viewport || !surface || !nodes) return;

  const canvasSize = readHomeCanvasSize(surface);
  surface.prepend(createHomeCanvasThemeLayer(lang, canvasSize));
  root.classList.add("is-ready");
  if (toolbar) toolbar.hidden = false;

  // A new document can move a card between chunks, even within a session.
  homeCanvasContentChunks.clear();
  const visibility = initHomeCanvasVisibility(viewport, surface);
  initHomeCanvasInteractions(root, viewport, surface, toolbar, lang, canvasSize, visibility.update);
}

function readHomeCanvasSize(surface) {
  return {
    width: Number(surface.dataset.canvasWidth) || homeCanvasSize.width,
    height: Number(surface.dataset.canvasHeight) || homeCanvasSize.height,
    centerX: Number(surface.dataset.canvasCenterX) || homeCanvasSize.centerX,
    centerY: Number(surface.dataset.canvasCenterY) || homeCanvasSize.centerY,
  };
}

function initHomeCanvasVisibility(viewport, surface) {
  const nodes = [...surface.querySelectorAll(homeCanvasCardSelector)];
  const previews = new WeakMap();
  const inFlight = new Set();
  let hydrationTimer = 0;
  let revision = 0;
  let queue = [];

  function enqueue(image, target, scale) {
    if (!image) return;
    if (image.dataset.previews) {
      const sources = JSON.parse(image.dataset.previews);
      previews.set(image, { sources, original: image.dataset.src, edge: 0 });
      delete image.dataset.previews;
    }
    const preview = previews.get(image);
    if (!preview) {
      if (image.dataset.src) target.push({ image });
      return;
    }

    // Variants are sized by their long edge. Include the part cropped by
    // object-fit: cover; the stack layers have smaller boxes than their card.
    const width = Number(image.getAttribute("width")) || image.offsetWidth;
    const height = Number(image.getAttribute("height")) || image.offsetHeight;
    const fit = Math.max(image.offsetWidth / width, image.offsetHeight / height);
    const required = Math.max(width, height) * fit * scale * (window.devicePixelRatio || 1);
    const edges = Object.keys(preview.sources).map(Number);
    const edge = edges.find((size) => size >= required) ?? edges.at(-1);
    if (edge > preview.edge) target.push({ image, preview, edge });
  }

  function pumpImages() {
    while (surface.isConnected && queue.length && inFlight.size < homeCanvasHydration.concurrentImages) {
      // An upgrade must wait for this image's previous request or fallback.
      const next = queue.findIndex(({ image }) => !inFlight.has(image));
      if (next < 0) return;
      const [{ image, preview, edge }] = queue.splice(next, 1);
      if (preview) {
        if (edge <= preview.edge) continue;
        preview.edge = edge;
      }
      inFlight.add(image);
      loadHomeCanvasImage(image, preview, () => {
        inFlight.delete(image);
        pumpImages();
      });
    }
  }

  async function hydrateVisible(view, scale) {
    // Read transformed bounds once, after motion settles. A small card at the
    // initial phone zoom is still visible, as are cards dragged into the frame.
    const frame = viewport.getBoundingClientRect();
    const centerX = (frame.left + frame.right) / 2;
    const centerY = (frame.top + frame.bottom) / 2;
    const nearby = [];
    for (const node of nodes) {
      const rect = node.getBoundingClientRect();
      if (rect.right <= frame.left || rect.left >= frame.right
        || rect.bottom <= frame.top || rect.top >= frame.bottom) continue;
      const distance = Math.hypot(
        (rect.left + rect.right) / 2 - centerX,
        (rect.top + rect.bottom) / 2 - centerY,
      );
      nearby.push({ node, distance });
    }
    nearby.sort((a, b) => a.distance - b.distance);
    const cards = nearby.slice(0, homeCanvasHydration.maxCards);
    const behindCovers = [];
    for (let i = 0; i < cards.length; i += homeCanvasHydration.cardsPerBatch) {
      const visible = cards.slice(i, i + homeCanvasHydration.cardsPerBatch);
      await Promise.all(visible.map((item) => hydrateHomeCanvasNode(item.node)));
      if (view !== revision || !surface.isConnected) return;

      // The last image is painted on top. Queue covers before deeper layers.
      for (const { node } of visible) {
        const [cover, ...rest] = [...node.querySelectorAll("img")].reverse();
        enqueue(cover, queue, scale);
        for (const image of rest) enqueue(image, behindCovers, scale);
      }
      pumpImages();
    }
    queue.push(...behindCovers);
    pumpImages();
  }

  function update(state) {
    clearTimeout(hydrationTimer);
    const view = ++revision;
    queue = [];
    if (state.scale < 0.22) return;
    const hydrate = () => {
      if (surface.isConnected) hydrateVisible(view, state.scale).catch((error) => console.error(error));
    };
    if (view === 1) hydrate();
    else hydrationTimer = window.setTimeout(hydrate, homeCanvasHydration.delayMs);
  }

  return { update };
}

async function hydrateHomeCanvasNode(node) {
  if (node.classList.contains("is-hydrated")) return;
  let template = node.querySelector("[data-canvas-card-template]");

  if (!template) {
    const html = await loadHomeCanvasNodeContent(node);
    // A newer view may have awaited the same cached chunk.
    if (!node.isConnected || node.classList.contains("is-hydrated")) return;
    if (!html) {
      node.classList.add("has-missing-content");
      return;
    }

    template = document.createElement("template");
    template.innerHTML = html;
  }

  const content = template.content.cloneNode(true);
  node.querySelector(".home-canvas-card-placeholder")?.remove();
  node.querySelector(".visually-hidden")?.remove();
  if (template.parentNode === node) {
    node.insertBefore(content, template);
    template.remove();
  } else {
    node.append(content);
  }
  node.classList.remove("is-placeholder", "has-missing-content");
  node.classList.add("is-hydrated");
}

async function loadHomeCanvasNodeContent(node) {
  const lang = currentLanguage();
  const [chunk, contentKey] = String(node.dataset.canvasCard || "").split("|", 2);
  if (!chunk || !contentKey) return "";

  const cacheKey = `${lang}:${chunk}`;
  let request = homeCanvasContentChunks.get(cacheKey);

  if (!request) {
    request = fetch(`/assets/canvas/${lang}-${chunk}.json`, {
      cache: "no-cache",
      headers: { Accept: "application/json" },
    }).then((response) => {
      if (!response.ok) throw new Error(`Canvas chunk ${chunk}: HTTP ${response.status}`);
      return response.json();
    });
    homeCanvasContentChunks.set(cacheKey, request);
  }

  try {
    const content = await request;
    return content[contentKey] || "";
  } catch (error) {
    if (homeCanvasContentChunks.get(cacheKey) === request) homeCanvasContentChunks.delete(cacheKey);
    console.error(error);
    return "";
  }
}

function loadHomeCanvasImage(image, preview, done) {
  // The canvas owns the fallback so the document's capture handler cannot
  // consume the preview error and prematurely release this download slot.
  let fallback = preview?.original || image.dataset.fallbackSrc;
  delete image.dataset.fallbackSrc;
  function finish() {
    image.removeEventListener("load", finish);
    image.removeEventListener("error", retry);
    done();
  }
  function retry() {
    if (fallback) {
      if (preview) preview.edge = Infinity;
      image.src = fallback;
      fallback = "";
      return;
    }
    image.hidden = true;
    image.closest(homeCanvasCardSelector)?.classList.add("has-missing-media");
    finish();
  }
  image.addEventListener("load", finish);
  image.addEventListener("error", retry);
  image.loading = "eager";
  image.src = preview ? preview.sources[preview.edge] : image.dataset.src;
  delete image.dataset.src;
}

function createHomeCanvasThemeLayer(lang, canvasSize) {
  const fragment = document.createDocumentFragment();
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const labels = document.createElement("div");

  svg.classList.add("home-canvas-paths");
  svg.setAttribute("viewBox", `0 0 ${canvasSize.width} ${canvasSize.height}`);
  svg.setAttribute("aria-hidden", "true");
  labels.className = "home-canvas-theme-labels";

  for (const theme of homeCanvasThemes) {
    const endDistance = theme.id === "myphotos" ? 1720 : 1560;
    const endX = canvasSize.centerX + Math.cos(theme.angle) * endDistance;
    const endY = canvasSize.centerY + Math.sin(theme.angle) * endDistance;
    const normal = theme.angle + Math.PI / 2;
    const curve = theme.id === "products" ? -160 : (homeCanvasNoise(theme.id, "curve") - 0.5) * 320;
    const controlOneX = canvasSize.centerX + Math.cos(theme.angle) * 430 + Math.cos(normal) * curve;
    const controlOneY = canvasSize.centerY + Math.sin(theme.angle) * 430 + Math.sin(normal) * curve;
    const controlTwoX =
      canvasSize.centerX + Math.cos(theme.angle) * (endDistance * 0.82) - Math.cos(normal) * curve * 0.55;
    const controlTwoY =
      canvasSize.centerY + Math.sin(theme.angle) * (endDistance * 0.82) - Math.sin(normal) * curve * 0.55;
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    const label = document.createElement("div");

    path.setAttribute(
      "d",
      `M ${canvasSize.centerX} ${canvasSize.centerY} C ${controlOneX} ${controlOneY}, ${controlTwoX} ${controlTwoY}, ${endX} ${endY}`,
    );
    path.style.setProperty("--theme-color", theme.color);
    svg.append(path);

    label.className = "home-canvas-theme-label";
    label.textContent = theme.label[lang] || theme.label.ru;
    label.style.left = `${endX}px`;
    label.style.top = `${endY}px`;
    label.style.setProperty("--theme-color", theme.color);
    labels.append(label);
  }

  fragment.append(svg, labels);
  return fragment;
}

function initHomeCanvasInteractions(root, viewport, surface, toolbar, lang, canvasSize, updateVisibility) {
  const state = {
    x: 0,
    y: 0,
    scale: homeCanvasDefaultScale(viewport),
  };
  const postOverlay = createHomeCanvasPostOverlay(root, lang);
  const resetButton = toolbar?.querySelector('[data-canvas-action="reset"]');
  const zoomInButton = toolbar?.querySelector('[data-canvas-action="zoom-in"]');
  const zoomOutButton = toolbar?.querySelector('[data-canvas-action="zoom-out"]');
  const activePointers = new Map();
  let pan = null;
  let pinch = null;
  let nodeDrag = null;
  let renderFrame = 0;
  let viewAnimationFrame = 0;
  let spacePanning = false;
  let suppressClickUntil = 0;
  let renderedZoomLabel = "";
  let viewportSize = {
    width: viewport.clientWidth,
    height: viewport.clientHeight,
  };
  const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)");

  function applyView() {
    renderFrame = 0;
    const scale = state.scale.toFixed(4);
    surface.style.transform = `translate3d(${state.x.toFixed(2)}px, ${state.y.toFixed(2)}px, 0) scale(${scale})`;

    const zoomLabel = `${Math.round(state.scale * 100)}%`;
    if (resetButton && renderedZoomLabel !== zoomLabel) {
      resetButton.textContent = zoomLabel;
      resetButton.setAttribute(
        "aria-label",
        lang === "en" ? `Zoom ${zoomLabel}. Return to center` : `Масштаб ${zoomLabel}. Вернуться к центру`,
      );
      renderedZoomLabel = zoomLabel;
    }

    if (zoomInButton) zoomInButton.disabled = state.scale >= homeCanvasView.maxScale - 0.0001;
    if (zoomOutButton) zoomOutButton.disabled = state.scale <= homeCanvasView.minScale + 0.0001;
    updateVisibility(state);
  }

  function scheduleView() {
    if (!renderFrame) renderFrame = requestAnimationFrame(applyView);
  }

  function cancelScheduledView() {
    if (!renderFrame) return;
    cancelAnimationFrame(renderFrame);
    renderFrame = 0;
  }

  function cancelViewAnimation() {
    if (!viewAnimationFrame) return;
    cancelAnimationFrame(viewAnimationFrame);
    viewAnimationFrame = 0;
  }

  function setView(nextState) {
    state.x = nextState.x;
    state.y = nextState.y;
    state.scale = nextState.scale;
    scheduleView();
  }

  function animateViewTo(nextState) {
    cancelViewAnimation();
    cancelScheduledView();

    if (reduceMotion?.matches) {
      state.x = nextState.x;
      state.y = nextState.y;
      state.scale = nextState.scale;
      applyView();
      return;
    }

    const start = {
      x: state.x,
      y: state.y,
      scale: state.scale,
    };
    let startTime = null;

    function step(timestamp) {
      if (!root.isConnected) {
        viewAnimationFrame = 0;
        return;
      }

      if (startTime === null) startTime = timestamp;
      const progress = clamp((timestamp - startTime) / homeCanvasZoomAnimationMs, 0, 1);
      const eased = 1 - Math.pow(1 - progress, 4);

      state.scale = start.scale * Math.pow(nextState.scale / start.scale, eased);
      if (Number.isFinite(nextState.anchorX) && Number.isFinite(nextState.anchorY)) {
        state.x = nextState.anchorX - nextState.contentX * state.scale;
        state.y = nextState.anchorY - nextState.contentY * state.scale;
      } else {
        state.x = start.x + (nextState.x - start.x) * eased;
        state.y = start.y + (nextState.y - start.y) * eased;
      }
      applyView();

      if (progress < 1) {
        viewAnimationFrame = requestAnimationFrame(step);
      } else {
        viewAnimationFrame = 0;
        setView(nextState);
      }
    }

    viewAnimationFrame = requestAnimationFrame(step);
  }

  function getResetState() {
    const scale = homeCanvasDefaultScale(viewport);

    return {
      scale,
      x: viewport.clientWidth / 2 - canvasSize.centerX * scale,
      y: viewport.clientHeight / 2 - canvasSize.centerY * scale,
    };
  }

  function resetView(options = {}) {
    cancelViewAnimation();

    if (options.animated) {
      animateViewTo(getResetState());
    } else {
      setView(getResetState());
    }
  }

  function getZoomState(clientX, clientY, nextScale) {
    const rect = viewport.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    const contentX = (x - state.x) / state.scale;
    const contentY = (y - state.y) / state.scale;
    const scale = clamp(nextScale, homeCanvasView.minScale, homeCanvasView.maxScale);

    return {
      scale,
      x: x - contentX * scale,
      y: y - contentY * scale,
      anchorX: x,
      anchorY: y,
      contentX,
      contentY,
    };
  }

  function zoomAt(clientX, clientY, nextScale, options = {}) {
    const nextState = getZoomState(clientX, clientY, nextScale);

    if (options.animated) {
      animateViewTo(nextState);
    } else {
      cancelViewAnimation();
      setView(nextState);
    }
  }

  resetView();
  cancelScheduledView();
  applyView();

  function normalizeWheelDelta(event) {
    if (event.deltaMode === WheelEvent.DOM_DELTA_LINE) return event.deltaY * 16;
    if (event.deltaMode === WheelEvent.DOM_DELTA_PAGE) return event.deltaY * viewport.clientHeight;
    return event.deltaY;
  }

  viewport.addEventListener("wheel", (event) => {
    event.preventDefault();
    cancelViewAnimation();

    if (event.metaKey || event.ctrlKey) {
      const delta = normalizeWheelDelta(event);
      const factor = clamp(
        Math.exp(-delta * homeCanvasView.wheelZoomSensitivity),
        0.8,
        1.25,
      );
      zoomAt(event.clientX, event.clientY, state.scale * factor);
    } else {
      const useShiftAxis = event.shiftKey && Math.abs(event.deltaX) < Math.abs(event.deltaY);
      state.x -= useShiftAxis ? normalizeWheelDelta(event) : event.deltaX;
      state.y -= useShiftAxis ? 0 : normalizeWheelDelta(event);
      scheduleView();
    }
  }, { passive: false });

  viewport.addEventListener("pointerdown", (event) => {
    const isTouch = event.pointerType === "touch";
    const isPanButton =
      event.button === 1
      || (event.button === 0 && (spacePanning || !event.target.closest(homeCanvasCardSelector)));

    if ((!isTouch && !isPanButton) || event.target.closest("[data-canvas-toolbar]")) {
      return;
    }

    event.preventDefault();
    cancelViewAnimation();
    viewport.focus({ preventScroll: true });
    viewport.setPointerCapture(event.pointerId);
    viewport.classList.add("is-panning");

    activePointers.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
    });

    if (activePointers.size >= 2) {
      const [first, second] = [...activePointers.values()];
      const rect = viewport.getBoundingClientRect();
      const centerX = (first.x + second.x) / 2 - rect.left;
      const centerY = (first.y + second.y) / 2 - rect.top;
      pinch = {
        distance: Math.hypot(second.x - first.x, second.y - first.y) || 1,
        scale: state.scale,
        contentX: (centerX - state.x) / state.scale,
        contentY: (centerY - state.y) / state.scale,
      };
      pan = null;
      suppressClickUntil = performance.now() + 400;
      return;
    }

    pan = {
      id: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      x: state.x,
      y: state.y,
      moved: false,
      tapNode: isTouch ? event.target.closest(homeCanvasCardSelector) : null,
    };
  });

  viewport.addEventListener("pointermove", (event) => {
    if (activePointers.has(event.pointerId)) {
      activePointers.set(event.pointerId, {
        x: event.clientX,
        y: event.clientY,
      });
    }

    if (pinch && activePointers.size >= 2) {
      const [first, second] = [...activePointers.values()];
      const rect = viewport.getBoundingClientRect();
      const centerX = (first.x + second.x) / 2 - rect.left;
      const centerY = (first.y + second.y) / 2 - rect.top;
      const distance = Math.hypot(second.x - first.x, second.y - first.y) || 1;
      const scale = clamp(
        pinch.scale * (distance / pinch.distance),
        homeCanvasView.minScale,
        homeCanvasView.maxScale,
      );

      state.scale = scale;
      state.x = centerX - pinch.contentX * scale;
      state.y = centerY - pinch.contentY * scale;
      scheduleView();
      suppressClickUntil = performance.now() + 400;
      return;
    }

    if (!pan || pan.id !== event.pointerId) return;
    const deltaX = event.clientX - pan.startX;
    const deltaY = event.clientY - pan.startY;
    pan.moved = pan.moved || Math.hypot(deltaX, deltaY) > 3;
    state.x = pan.x + deltaX;
    state.y = pan.y + deltaY;
    scheduleView();

    if (pan.moved) suppressClickUntil = performance.now() + 250;
  });

  function finishPointer(event) {
    activePointers.delete(event.pointerId);

    if (pinch && activePointers.size === 1) {
      const [remainingId, remaining] = activePointers.entries().next().value;
      pinch = null;
      pan = {
        id: remainingId,
        startX: remaining.x,
        startY: remaining.y,
        x: state.x,
        y: state.y,
        moved: true,
      };
      return;
    }

    if (pan?.id === event.pointerId) {
      const tappedNode = event.type === "pointerup" && !pan.moved ? pan.tapNode : null;
      pan = null;

      if (tappedNode) {
        suppressClickUntil = performance.now() + 250;
        postOverlay.open(tappedNode.href, tappedNode);
      }
    }
    if (!activePointers.size) {
      pinch = null;
      viewport.classList.remove("is-panning");
    }
  }

  viewport.addEventListener("pointerup", finishPointer);
  viewport.addEventListener("pointercancel", finishPointer);

  for (const node of surface.querySelectorAll(homeCanvasCardSelector)) {
    node.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || event.pointerType === "touch" || spacePanning) return;

      event.stopPropagation();
      cancelViewAnimation();
      node.setPointerCapture(event.pointerId);
      root.classList.add("is-dragging-node");
      nodeDrag = {
        id: event.pointerId,
        node,
        startX: event.clientX,
        startY: event.clientY,
        offsetX: parseFloat(node.style.getPropertyValue("--drag-x") || "0"),
        offsetY: parseFloat(node.style.getPropertyValue("--drag-y") || "0"),
        moved: false,
      };
    });

    node.addEventListener("pointermove", (event) => {
      if (!nodeDrag || nodeDrag.id !== event.pointerId || nodeDrag.node !== node) return;

      const deltaX = (event.clientX - nodeDrag.startX) / state.scale;
      const deltaY = (event.clientY - nodeDrag.startY) / state.scale;
      nodeDrag.moved = nodeDrag.moved || Math.abs(deltaX) + Math.abs(deltaY) > 4;
      node.style.setProperty("--drag-x", `${nodeDrag.offsetX + deltaX}px`);
      node.style.setProperty("--drag-y", `${nodeDrag.offsetY + deltaY}px`);
      node.style.setProperty("--z", "7000");
    });

    node.addEventListener("pointerup", (event) => {
      if (!nodeDrag || nodeDrag.id !== event.pointerId || nodeDrag.node !== node) return;

      if (nodeDrag.moved) {
        suppressClickUntil = performance.now() + 250;
        updateVisibility(state);
      }
      root.classList.remove("is-dragging-node");
      nodeDrag = null;
    });

    node.addEventListener("pointercancel", () => {
      root.classList.remove("is-dragging-node");
      nodeDrag = null;
    });

    node.addEventListener("click", (event) => {
      if (performance.now() < suppressClickUntil) {
        event.preventDefault();
        return;
      }

      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;

      event.preventDefault();
      postOverlay.open(node.href, node);
    });
  }

  toolbar?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-canvas-action]");
    if (!button) return;

    const rect = viewport.getBoundingClientRect();
    const centerX = rect.left + rect.width / 2;
    const centerY = rect.top + rect.height / 2;

    if (button.dataset.canvasAction === "zoom-in") {
      zoomAt(centerX, centerY, state.scale * homeCanvasView.toolbarZoomStep, { animated: true });
    } else if (button.dataset.canvasAction === "zoom-out") {
      zoomAt(centerX, centerY, state.scale / homeCanvasView.toolbarZoomStep, { animated: true });
    } else {
      resetView({ animated: true });
    }
  });

  root.addEventListener("keydown", (event) => {
    if (root.classList.contains("has-post-overlay") || event.target.closest("button, input, textarea, select")) {
      return;
    }

    if (event.code === "Space") {
      event.preventDefault();
      if (!event.repeat) {
        spacePanning = true;
        root.classList.add("is-space-panning");
      }
      return;
    }

    if (event.metaKey || event.ctrlKey || event.altKey) return;
    const rect = viewport.getBoundingClientRect();
    const centerX = rect.left + rect.width / 2;
    const centerY = rect.top + rect.height / 2;

    if (event.key === "+" || event.key === "=") {
      event.preventDefault();
      zoomAt(centerX, centerY, state.scale * homeCanvasView.toolbarZoomStep, { animated: true });
    } else if (event.key === "-" || event.key === "_") {
      event.preventDefault();
      zoomAt(centerX, centerY, state.scale / homeCanvasView.toolbarZoomStep, { animated: true });
    } else if (event.key === "0") {
      event.preventDefault();
      resetView({ animated: true });
    }
  });

  root.addEventListener("keyup", (event) => {
    if (event.code !== "Space") return;
    spacePanning = false;
    root.classList.remove("is-space-panning");
  });

  root.addEventListener("focusout", (event) => {
    if (root.contains(event.relatedTarget)) return;
    spacePanning = false;
    root.classList.remove("is-space-panning");
  });

  const resizeObserver = new ResizeObserver(() => {
    if (!root.isConnected) {
      resizeObserver.disconnect();
      cancelScheduledView();
      cancelViewAnimation();
      return;
    }

    const nextSize = {
      width: viewport.clientWidth,
      height: viewport.clientHeight,
    };
    if (nextSize.width === viewportSize.width && nextSize.height === viewportSize.height) return;
    state.x += (nextSize.width - viewportSize.width) / 2;
    state.y += (nextSize.height - viewportSize.height) / 2;
    viewportSize = nextSize;
    scheduleView();
  });

  resizeObserver.observe(viewport);
}

// Revalidate saved HTML so a new release cannot show an older post than its feed.
function fetchPageHtml(url) {
  return fetch(url, { cache: "no-cache", headers: { Accept: "text/html" } });
}

function createHomeCanvasPostOverlay(root, lang) {
  const strings = getUi(lang);
  const overlay = document.createElement("dialog");
  const windowElement = document.createElement("section");
  const bar = document.createElement("div");
  const permalink = document.createElement("a");
  const close = document.createElement("button");
  const content = document.createElement("div");
  let activeRequest = 0;
  let restoreFocusTo = null;

  overlay.className = "home-canvas-post-overlay";
  overlay.dataset.canvasPostOverlay = "true";
  overlay.setAttribute("aria-label", lang === "en" ? "Canvas post" : "Пост на холсте");

  windowElement.className = "home-canvas-post-window";
  windowElement.tabIndex = -1;

  bar.className = "home-canvas-post-bar";

  permalink.className = "home-canvas-post-permalink";
  permalink.textContent = "↗";
  permalink.setAttribute("aria-label", strings.openPostPage);

  close.className = "home-canvas-post-close";
  close.type = "button";
  close.textContent = "×";
  close.setAttribute("aria-label", strings.closePost);

  content.className = "home-canvas-post-scroll";

  bar.append(permalink, close);
  windowElement.append(bar, content);
  overlay.append(windowElement);
  root.append(overlay);

  function closeOverlay() {
    activeRequest += 1;
    if (overlay.open) overlay.close();
    overlay.removeAttribute("data-state");
    root.classList.remove("has-post-overlay");
    content.replaceChildren();

    if (restoreFocusTo?.isConnected) {
      restoreFocusTo.focus({ preventScroll: true });
    }

    restoreFocusTo = null;
  }

  async function open(href, trigger) {
    const requestId = activeRequest + 1;
    activeRequest = requestId;
    restoreFocusTo = trigger || document.activeElement;
    permalink.href = href;
    if (!overlay.open) overlay.showModal();
    overlay.dataset.state = "loading";
    root.classList.add("has-post-overlay");
    content.replaceChildren(createHomeCanvasPostStatus(strings.canvasPostLoading));
    close.focus({ preventScroll: true });

    try {
      const response = await fetchPageHtml(href);
      if (!response.ok) throw new Error(`${href}: HTTP ${response.status}`);

      const html = await response.text();
      if (requestId !== activeRequest) return;

      const doc = new DOMParser().parseFromString(html, "text/html");
      const article = doc.querySelector(".screenshot-post, .photo-detail");
      if (!article) throw new Error(`${href}: article was not found`);

      const importedArticle = document.importNode(article, true);
      content.replaceChildren(importedArticle);
      overlay.dataset.state = "ready";
      windowElement.focus({ preventScroll: true });
    } catch (error) {
      if (requestId !== activeRequest) return;
      overlay.dataset.state = "error";
      content.replaceChildren(createHomeCanvasPostStatus(strings.canvasPostLoadError));
      console.error(error);
    }
  }

  close.addEventListener("click", closeOverlay);

  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) closeOverlay();
  });

  overlay.addEventListener("cancel", (event) => {
    event.preventDefault();
    closeOverlay();
  });

  return {
    open,
    close: closeOverlay,
  };
}

function createHomeCanvasPostStatus(text) {
  const status = document.createElement("div");
  status.className = "home-canvas-post-status";
  status.textContent = text;
  return status;
}

function homeCanvasDefaultScale(viewport) {
  if (viewport.clientWidth < 560) return 0.25;
  return 0.6;
}

function homeCanvasNoise(value, salt) {
  const text = `${value}:${salt}`;
  let hash = 2166136261;

  for (let index = 0; index < text.length; index++) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }

  return ((hash >>> 0) % 10000) / 10000;
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

function initBarcelonaGuide(root) {
  const search = root.querySelector("[data-guide-search]");
  const filters = Array.from(root.querySelectorAll("[data-guide-filter]"));
  const queryButtons = Array.from(root.querySelectorAll("[data-guide-query]"));
  const reset = root.querySelector("[data-guide-reset]");
  const cards = Array.from(root.querySelectorAll("[data-guide-place]"));
  const empty = root.querySelector("[data-guide-empty]");
  let activeFilter = "all";

  for (const card of cards) {
    ensureGuidePlacePreview(card);
  }

  const grid = root.querySelector(".guide-grid");
  if (grid) {
    cards
      .sort((first, second) => guideRank(first) - guideRank(second))
      .forEach((card) => grid.append(card));
  }

  function applyFilters() {
    const needle = normalizeGuideText(search?.value);
    let shown = 0;

    for (const card of cards) {
      const categories = (card.dataset.categories || "").split(/\s+/).filter(Boolean);
      const categoryMatch = activeFilter === "all" || categories.includes(activeFilter);
      const haystack = normalizeGuideText(`${card.textContent} ${card.dataset.search || ""}`);
      const searchMatch = !needle || haystack.includes(needle);
      const isVisible = categoryMatch && searchMatch;

      card.hidden = !isVisible;
      if (isVisible) shown++;
    }

    if (empty) {
      empty.hidden = shown > 0;
    }
  }

  function setActiveFilter(nextFilter) {
    activeFilter = nextFilter;
    for (const item of filters) {
      item.setAttribute("aria-pressed", item.dataset.guideFilter === activeFilter ? "true" : "false");
    }
  }

  function resetQuickButtons() {
    for (const button of queryButtons) {
      button.setAttribute("aria-pressed", "false");
    }
  }

  for (const filter of filters) {
    filter.addEventListener("click", () => {
      setActiveFilter(filter.dataset.guideFilter || "all");
      resetQuickButtons();
      applyFilters();
    });
  }

  for (const button of queryButtons) {
    button.addEventListener("click", () => {
      if (search) search.value = button.dataset.guideQuery || "";
      setActiveFilter("all");
      resetQuickButtons();
      button.setAttribute("aria-pressed", "true");
      applyFilters();
    });
  }

  for (const routeLink of root.querySelectorAll(".guide-route-steps a[href^=\"#\"]")) {
    routeLink.addEventListener("click", () => {
      setActiveFilter("all");
      if (search) search.value = "";
      resetQuickButtons();
      applyFilters();
    });
  }

  search?.addEventListener("input", () => {
    resetQuickButtons();
    applyFilters();
  });

  reset?.addEventListener("click", () => {
    setActiveFilter("all");
    if (search) search.value = "";
    resetQuickButtons();
    applyFilters();
    search?.focus();
  });

  search?.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      search.value = "";
      resetQuickButtons();
      applyFilters();
    }
  });

  applyFilters();
}

function normalizeGuideText(value) {
  return normalizeText(value).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

function guideRank(card) {
  const value = Number(card.dataset.guideRank);
  return Number.isFinite(value) ? value : 999;
}

function ensureGuidePlacePreview(card) {
  if (card.querySelector(".guide-place-preview")) return;

  const mapLink = card.querySelector(".guide-map-link");
  const map = card.querySelector(".guide-map");
  if (!mapLink || !map) return;

  const title = normalizeText(card.querySelector("h2")?.textContent);
  const address = normalizeText(card.querySelector(".guide-address")?.textContent);
  const imageSrc = normalizeText(card.dataset.image);
  const categories = (card.dataset.categories || "").split(/\s+/).filter(Boolean);
  const category = normalizeText(card.querySelector(".guide-category")?.textContent);
  const theme = guidePreviewTheme(categories);
  const preview = document.createElement("a");
  preview.className = "guide-place-preview";
  preview.href = mapLink.href;
  preview.target = "_blank";
  preview.rel = "noopener";
  preview.dataset.previewTheme = theme;
  const action = currentLanguage() === "en" ? "Open in Google Maps" : "открыть в Google Maps";
  preview.setAttribute("aria-label", `${title}: ${action}`);

  const visual = document.createElement("div");
  visual.className = "guide-preview-visual";

  if (imageSrc) {
    const image = document.createElement("img");
    image.className = "guide-preview-image";
    image.src = imageSrc;
    image.loading = "lazy";
    image.decoding = "async";
    image.alt = title;
    visual.append(image);
  }

  const badge = document.createElement("span");
  badge.className = "guide-preview-badge";
  badge.textContent = mapLink.hostname.replace(/^www\./, "");
  visual.append(badge);

  const caption = document.createElement("div");
  caption.className = "guide-preview-caption";

  const previewTitle = document.createElement("strong");
  previewTitle.className = "guide-preview-title";
  previewTitle.textContent = compactText([title, "Barcelona"]);

  const subtitle = document.createElement("span");
  subtitle.className = "guide-preview-subtitle";
  subtitle.textContent = compactText([category, address]);

  caption.append(previewTitle, subtitle);
  preview.append(visual, caption);
  card.insertBefore(preview, map);
}

function guidePreviewTheme(categories) {
  for (const theme of ["culture", "food", "coffee", "shop", "walk", "bar"]) {
    if (categories.includes(theme)) return theme;
  }
  return "place";
}

function currentLanguage() {
  const page = document.querySelector("[data-page-lang]");
  if (page?.dataset.pageLang) return page.dataset.pageLang;
  return location.pathname.startsWith("/en/") || location.pathname === "/en" ? "en" : "ru";
}

function getUi(lang = currentLanguage()) {
  return ui[lang] || ui.ru;
}

function handleLanguageClick(event, link) {
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;

  event.preventDefault();
  const lang = link.dataset.lang || "ru";
  localStorage.setItem(storedLanguageKey, lang);

  swapPage(link.href, { push: true, remember: true }).catch(() => {
    window.location.href = link.href;
  });
}

function applySavedLanguage() {
  // A direct link or an in-site navigation already specifies the requested language.
  if (location.pathname !== "/" || document.referrer.startsWith(location.origin + "/")) return;
  const saved = localStorage.getItem(storedLanguageKey);
  if (!saved || saved === currentLanguage()) return;

  const link = document.querySelector(`[data-language-link][data-lang="${saved}"]`);
  if (!link) return;

  swapPage(link.href, { push: false, replace: true, remember: false }).catch(() => {});
}

async function swapPage(url, options = {}) {
  const nextUrl = new URL(url, location.href);
  if (nextUrl.origin !== location.origin) {
    window.location.href = nextUrl.href;
    return;
  }

  const response = await fetchPageHtml(nextUrl.href);

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }

  const html = await response.text();
  const nextDocument = new DOMParser().parseFromString(html, "text/html");
  const nextBody = nextDocument.body;

  if (!nextBody?.children.length) {
    throw new Error("empty_document");
  }

  const updateDocument = () => {
    document.documentElement.lang = nextDocument.documentElement.lang || document.documentElement.lang;
    replaceHead(nextDocument);
    replaceBody(nextBody);

    if (options.push) {
      history.pushState({}, "", nextUrl.href);
    } else if (options.replace) {
      history.replaceState({}, "", nextUrl.href);
    }

    if (options.remember) {
      localStorage.setItem(storedLanguageKey, currentLanguage());
    }

    initPage();
    window.scrollTo({ top: 0, behavior: "auto" });
  };

  if (document.startViewTransition && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    document.startViewTransition(updateDocument);
  } else {
    updateDocument();
  }
}

function replaceHead(nextDocument) {
  document.title = nextDocument.title;

  const selectors = [
    'meta[name="description"]',
    'meta[property^="og:"]',
    'meta[name^="twitter:"]',
    'meta[property^="article:"]',
    'link[rel="canonical"]',
    'link[rel="alternate"]',
    'link[rel="license"]',
    'script[type="application/ld+json"]',
  ];

  document.head.querySelectorAll(selectors.join(",")).forEach((node) => node.remove());

  for (const node of nextDocument.head.querySelectorAll(selectors.join(","))) {
    document.head.append(document.importNode(node, true));
  }
}

function replaceBody(nextBody) {
  for (const attribute of [...document.body.attributes]) {
    document.body.removeAttribute(attribute.name);
  }

  for (const attribute of [...nextBody.attributes]) {
    document.body.setAttribute(attribute.name, attribute.value);
  }

  document.body.replaceChildren(...[...nextBody.childNodes].map((node) => document.importNode(node, true)));
}

function updateLanguageSwitcherState() {
  const lang = currentLanguage();

  for (const link of document.querySelectorAll("[data-language-link]")) {
    if (link.dataset.lang === lang) {
      link.setAttribute("aria-current", "true");
    } else {
      link.removeAttribute("aria-current");
    }
  }
}

function activateYouTube(trigger) {
  const videoId = trigger.getAttribute("data-youtube");
  const title = trigger.getAttribute("aria-label") || "YouTube video";
  const iframe = document.createElement("iframe");

  iframe.src = `https://www.youtube-nocookie.com/embed/${videoId}?autoplay=1&rel=0`;
  iframe.title = title;
  iframe.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share";
  iframe.allowFullscreen = true;

  trigger.replaceChildren(iframe);
  trigger.classList.add("is-playing");
}

function initTelegramFeed(feedElement) {
  const lang = currentLanguage();
  const strings = getUi(lang);
  const loadMore = document.querySelector("[data-load-more]");
  const searchInput = document.querySelector("[data-post-search]");
  const topicButtons = [...document.querySelectorAll("button[data-post-topic]")];
  const result = document.querySelector("[data-post-result]");
  const initial = [...feedElement.children];
  const version = feedElement.dataset.feedVersion;
  const total = Number(feedElement.dataset.postCount);
  const pageSize = initial.length;
  const directory = lang === "en" ? "/en/screenshots/feed/" : "/screenshots/feed/";
  const moreLabel = loadMore.textContent;
  const plurals = new Intl.PluralRules(lang);
  const labels = lang === "en"
    ? { one: "observation", other: "observations" }
    : { one: "наблюдение", few: "наблюдения", other: "наблюдений" };
  const requests = new Map();
  let activeTopic = "all";
  let revision = 0;
  let timer;
  let retryFilter = false;

  feedElement.addEventListener("click", playFeedVideo);
  if (!version || !pageSize || !Number.isInteger(total) || total < pageSize) {
    result.textContent = total === 0 ? strings.postsEmpty : strings.postsLoadError;
    return;
  }

  // The initial HTML is already the first page. Keep those same elements when
  // clearing a filter, including their loaded images and video controls.
  const all = Array.from({ length: total }, (_, index) => index);
  let matches = all;
  let shown = pageSize;
  updateCount();
  loadMore.addEventListener("click", () => render(retryFilter, ++revision));
  searchInput.addEventListener("input", () => applyFilters(130));
  for (const button of topicButtons) {
    button.addEventListener("click", () => {
      activeTopic = button.dataset.postTopic;
      for (const sibling of topicButtons) {
        sibling.setAttribute("aria-pressed", String(sibling === button));
      }
      applyFilters();
    });
  }
  if (searchInput.value) applyFilters();

  function updateCount() {
    const count = matches.length;
    result.textContent = count + " " + (labels[plurals.select(count)] || labels.other);
    loadMore.hidden = shown >= count;
    loadMore.textContent = moreLabel;
  }

  function load(part) {
    if (requests.has(part)) return requests.get(part);
    const request = fetch(directory + part + ".json?v=" + version, { cache: "no-cache" })
      .then(async (response) => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        const data = await response.json();
        if (data.version !== version) throw new Error("feed_version_changed");
        const length = part === "topics" || part === "search"
          ? total : Math.min(pageSize, total - Number(part) * pageSize);
        if (data.part !== part || !Array.isArray(data.items) || data.items.length !== length ||
            data.items.some((item) => typeof item !== "string")) {
          throw new Error("invalid_feed_part");
        }
        return data.items;
      })
      .catch((error) => {
        requests.delete(part);
        throw error;
      });
    requests.set(part, request);
    return request;
  }

  async function card(index) {
    if (index < pageSize) return initial[index];
    const part = String(Math.floor(index / pageSize));
    const cards = await load(part);
    // Parse only requested cards. A template keeps media inactive until the
    // whole batch has passed validation and is still the current result.
    const template = document.createElement("template");
    template.innerHTML = cards[index % pageSize];
    const article = template.content.firstElementChild;
    if (!article?.matches("article.screenshot-post")) {
      requests.delete(part);
      throw new Error("invalid_feed_card");
    }
    return article;
  }

  function applyFilters(delay = 0) {
    clearTimeout(timer);
    const token = ++revision;
    loadMore.disabled = true;
    if (delay) timer = setTimeout(() => render(true, token), delay);
    else render(true, token);
  }

  async function render(reset, token) {
    const current = () => token === revision && feedElement.isConnected;
    const topic = activeTopic;
    const query = searchInput.value.trim().replace(/\s+/g, " ").toLocaleLowerCase(lang);
    loadMore.disabled = true;
    feedElement.setAttribute("aria-busy", "true");
    result.textContent = lang === "en" ? "Loading…" : "Загружаю…";
    try {
      let next = matches;
      if (reset) {
        const [topics, search] = await Promise.all([
          topic === "all" ? null : load("topics"),
          query ? load("search") : null,
        ]);
        if (!current()) return;
        next = all.filter((index) =>
          (!topics || topics[index] === topic) && (!search || search[index].includes(query)));
      }
      const start = reset ? 0 : shown;
      const batch = await Promise.all(next.slice(start, start + pageSize).map(card));
      if (!current()) return;
      if (reset) {
        for (const player of feedElement.querySelectorAll("video, audio")) player.pause();
        feedElement.replaceChildren(...batch);
      } else {
        feedElement.append(...batch);
      }
      matches = next;
      shown = start + batch.length;
      retryFilter = false;
      updateCount();
    } catch (error) {
      if (!current()) return;
      // A publication can move every card to a different ordinal. Do not mix
      // snapshots, and keep the last complete view usable on network errors.
      if (error.message === "feed_version_changed") {
        const refresh = document.createElement("a");
        refresh.href = location.href;
        refresh.textContent = lang === "en" ? "New posts available. Reload" : "Лента обновилась. Обновить страницу";
        result.replaceChildren(refresh);
        loadMore.hidden = true;
      } else {
        result.textContent = strings.postsLoadError;
        retryFilter = reset;
        loadMore.hidden = false;
        loadMore.textContent = lang === "en" ? "Retry" : "Повторить";
      }
    } finally {
      if (current()) {
        loadMore.disabled = false;
        feedElement.removeAttribute("aria-busy");
      }
    }
  }
}

function playFeedVideo(event) {
  const trigger = event.target.closest("[data-feed-video]");
  if (!trigger || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
  event.preventDefault();
  const video = document.createElement("video");
  video.controls = true;
  video.playsInline = true;
  video.loop = video.muted = trigger.hasAttribute("data-animation");
  video.style.cssText = trigger.style.cssText;
  video.setAttribute("aria-label", trigger.getAttribute("aria-label"));
  const poster = trigger.querySelector("img");
  if (poster) video.poster = poster.src;
  video.src = trigger.href;
  trigger.replaceWith(video);
  if (event.detail === 0) video.focus();
  video.play().catch(() => {});
}

function openScreenshotImage(image) {
  const photos = getScreenshotViewerPhotos();
  if (!photos.length) return;

  const index = Math.max(
    0,
    photos.findIndex((photo) => photo.element === image),
  );

  initPhotoViewer(photos, currentLanguage());
  openPhoto(index);
}

function getScreenshotViewerPhotos() {
  return [...document.querySelectorAll(".screenshot-media-item.is-image img")]
    .map((image) => {
      const article = image.closest(".screenshot-post");
      const dateLabel = article?.querySelector(".screenshot-date")?.textContent.trim();
      const caption = compactText([image.alt, dateLabel]);

      return {
        element: image,
        src: image.currentSrc || image.src,
        alt: image.alt || caption,
        caption,
        width: image.naturalWidth || undefined,
        height: image.naturalHeight || undefined,
      };
    })
    .filter((photo) => photo.src);
}

async function initPhotoFeed(feedElement) {
  const lang = currentLanguage();
  const strings = getUi(lang);
  const status = document.querySelector("[data-photo-status]");
  const filterElement = document.querySelector("[data-photo-filter]");
  const hasStaticFeed = feedElement.hasAttribute("data-static-photo-feed");

  try {
    const response = await fetch(feedElement.dataset.feedSrc || "/assets/photos/photos.json", { cache: "no-store" });

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const data = await response.json();
    const photos = getPhotosByUploadOrder(data.photos || []);

    if (!photos.length) {
      if (status) {
        status.textContent = strings.photosEmpty;
      }
      return;
    }

    feedElement.replaceChildren();
    feedElement.removeAttribute("data-static-photo-feed");
    status?.remove();
    const initialFilter = getCurrentPhotoFilterValue();
    renderTechniqueFilters(filterElement, photos, lang, initialFilter, (filteredPhotos) => {
      renderFilteredPhotos(feedElement, filteredPhotos, lang);
      updatePhotoViewerPhotos(filteredPhotos, lang);
    });
    const initialPhotos = getPhotosByTechnique(photos, initialFilter);
    renderFilteredPhotos(feedElement, initialPhotos, lang);
    initPhotoViewer(initialPhotos, lang);
  } catch (error) {
    if (status) {
      status.textContent = strings.photosLoadError;
    } else if (!hasStaticFeed) {
      feedElement.textContent = strings.photosLoadError;
    }
    console.error(error);
  }
}

function renderTechniqueFilters(filterElement, photos, lang, activeValue, onChange) {
  if (!filterElement) return;

  const options = getPhotoTechniqueOptions(photos, lang);
  filterElement.replaceChildren();

  for (const option of options) {
    const link = document.createElement("a");
    link.href = getPhotoFilterPath(option.value, lang);
    link.dataset.photoFilterValue = option.value;

    if (option.value === activeValue) {
      link.setAttribute("aria-current", "page");
    }

    const label = document.createElement("span");
    label.textContent = option.label;
    link.append(label);

    const count = document.createElement("span");
    count.className = "photo-filter-count";
    count.textContent = String(option.count);
    link.append(count);

    link.addEventListener("click", (event) => {
      event.preventDefault();

      for (const sibling of filterElement.querySelectorAll("[data-photo-filter-value]")) {
        if (sibling === link) {
          sibling.setAttribute("aria-current", "page");
        } else {
          sibling.removeAttribute("aria-current");
        }
      }

      history.pushState({}, "", link.href);
      onChange(getPhotosByTechnique(photos, option.value));
    });

    filterElement.append(link);
  }
}

function renderFilteredPhotos(feedElement, photos, lang) {
  feedElement.replaceChildren();
  renderPhotos(feedElement, photos, lang);
}

function renderPhotos(feedElement, photos, lang) {
  const fragment = document.createDocumentFragment();

  for (const [index, photo] of photos.entries()) {
    fragment.append(createPhotoCard(photo, index, lang));
  }

  feedElement.append(fragment);
}

function getPhotosByUploadOrder(photos) {
  return [...photos].sort((first, second) => getPhotoUploadKey(second).localeCompare(getPhotoUploadKey(first)));
}

function getPhotoUploadKey(photo) {
  return photo.uploadedAt || photo.id || photo.date || "";
}

function getPhotoTechniqueOptions(photos, lang) {
  const strings = getUi(lang);
  return [
    { value: "all", label: strings.allTechniques, count: photos.length },
    { value: "film", label: strings.filmTechnique, count: getPhotosByTechnique(photos, "film").length },
    { value: "iphone", label: strings.iphoneTechnique, count: getPhotosByTechnique(photos, "iphone").length },
  ];
}

function getPhotosByTechnique(photos, value) {
  if (value === "all") return photos;
  return photos.filter((photo) => getPhotoTechniqueKey(photo) === value);
}

function getPhotoTechniqueKey(photo) {
  if (isFilmPhoto(photo)) return "film";
  if (isIphonePhoto(photo)) return "iphone";
  return "other";
}

function getPhotoCameraLine(photo) {
  const technical = photo.technical || {};
  return technical.cameraLine || technical.camera || "Camera";
}

function getCurrentPhotoFilterValue() {
  const path = window.location.pathname.replace(/\/+$/, "");
  if (path.endsWith("/photos/film") || path.endsWith("/en/photos/film")) return "film";
  if (path.endsWith("/photos/iphone") || path.endsWith("/en/photos/iphone")) return "iphone";
  return "all";
}

function getPhotoFilterPath(value, lang) {
  const prefix = lang === "en" ? "/en" : "";
  if (value === "film") return `${prefix}/photos/film/`;
  if (value === "iphone") return `${prefix}/photos/iphone/`;
  return `${prefix}/photos/`;
}

function isFilmPhoto(photo) {
  const technical = photo.technical || {};
  return technical.hasExif === false;
}

function isIphonePhoto(photo) {
  return /iphone/i.test(getPhotoCameraLine(photo));
}

function createPhotoCard(photo, index, lang) {
  const article = document.createElement("article");
  article.className = "photo-entry";
  article.dataset.photoTechnique = getPhotoTechniqueKey(photo);

  const button = document.createElement("button");
  button.className = "photo-card";
  button.type = "button";
  button.dataset.photoIndex = String(index);
  button.setAttribute("aria-label", photoAlt(photo, lang) || `${getUi(lang).openPhoto} ${index + 1}`);

  if (photo.width && photo.height) {
    button.style.aspectRatio = `${photo.width} / ${photo.height}`;
  }

  const img = document.createElement("img");
  const previewWidths = [480, 960, 1440].filter((width) => !photo.width || width <= Number(photo.width));
  let imageContainer = img;
  if (photo.hdr || !previewWidths.length) {
    img.src = photo.src;
  } else {
    const defaultWidth = [...previewWidths].reverse().find((width) => width <= 960) || previewWidths[0];
    img.src = getPhotoFeedPreviewUrl(photo, defaultWidth);
    img.srcset = previewWidths
      .map((width) => `${getPhotoFeedPreviewUrl(photo, width)} ${width}w`)
      .join(", ");
    img.sizes = "(max-width: 719px) calc(100vw - 24px), (max-width: 1199px) 45vw, 360px";
    img.dataset.fallbackSrc = photo.src;

    const source = document.createElement("source");
    source.type = "image/webp";
    source.srcset = previewWidths
      .map((width) => `${getPhotoFeedPreviewUrl(photo, width, "webp")} ${width}w`)
      .join(", ");
    source.sizes = img.sizes;

    const picture = document.createElement("picture");
    picture.append(source, img);
    imageContainer = picture;
  }
  img.loading = index === 0 ? "eager" : "lazy";
  img.fetchPriority = index === 0 ? "high" : "low";
  img.decoding = "async";
  img.alt = photoAlt(photo, lang);
  button.append(imageContainer);

  if (photo.hdr) {
    const badge = document.createElement("span");
    badge.className = "photo-hdr-badge";
    badge.textContent = "HDR";
    button.append(badge);
  }

  article.append(button, createPhotoInfo(photo, lang));

  return article;
}

function getPhotoFeedPreviewUrl(photo, edge, extension = "jpg") {
  const id = String(photo.id || "photo").replace(/[^a-zA-Z0-9._-]+/g, "-").replace(/^[.-]+|[.-]+$/g, "") || "photo";
  return `/assets/photos/feed/${id}-${edge}.${extension}`;
}

function photoTechnical(photo, lang) {
  const technical = photo.technical || {};
  if (lang !== "en") return technical;
  const localize = (value) => {
    if (value === ui.ru.filmCamera) return ui.en.filmCamera;
    if (value === ui.ru.filmPhoto) return ui.en.filmPhoto;
    if (value === "Камера") return "Camera";
    return typeof value === "string" ? value.replace(/(\d),(?=\d)/g, "$1.") : value;
  };
  return {
    ...technical,
    cameraLine: localize(technical.cameraLine),
    lensLine: localize(technical.lensLine),
    summary: localize(technical.summary),
    settings: (technical.settings || []).map((item) => ({ ...item, value: localize(item.value) })),
  };
}

function createPhotoInfo(photo, lang) {
  const technical = photoTechnical(photo, lang);
  const wrapper = document.createElement("div");
  wrapper.className = "photo-info";

  const header = document.createElement("div");
  header.className = "photo-info-header";

  const title = document.createElement("strong");
  title.textContent = technical.cameraLine || getUi(lang).filmCamera;
  header.append(title);

  wrapper.append(header);

  const body = document.createElement("div");
  body.className = "photo-info-body";

  const lens = document.createElement("p");
  lens.textContent = technical.lensLine || getUi(lang).filmPhoto;
  body.append(lens);

  const summary = document.createElement("p");
  summary.textContent = technical.summary || compactText([formatDimensions(photo), formatFileSize(photo.size, lang)]);
  body.append(summary);

  const locationLabel = photoLocation(photo, lang);

  if (locationLabel) {
    const locationLine = document.createElement("p");
    locationLine.className = "photo-location";
    locationLine.textContent = locationLabel;
    body.append(locationLine);
  }

  wrapper.append(body);

  const settings = (technical.settings || []).filter((item) => item.value);

  if (settings.length) {
    const settingsRow = document.createElement("div");
    settingsRow.className = "photo-settings";

    for (const setting of settings) {
      const item = document.createElement("span");
      item.textContent = setting.label === "ISO" ? `ISO ${setting.value}` : setting.value;
      settingsRow.append(item);
    }

    wrapper.append(settingsRow);
  }

  return wrapper;
}

function ensurePhotoViewerDialog(lang) {
  const existing = document.querySelector("[data-photo-dialog]");
  if (existing) return existing;

  const strings = getUi(lang);
  const dialog = document.createElement("dialog");
  dialog.className = "photo-viewer";
  dialog.dataset.photoDialog = "";
  dialog.setAttribute("aria-label", strings.viewer);

  const bar = document.createElement("div");
  bar.className = "photo-viewer-bar";

  const prev = document.createElement("button");
  prev.type = "button";
  prev.dataset.photoPrev = "";
  prev.setAttribute("aria-label", strings.previousPhoto);
  prev.textContent = "‹";

  const actual = document.createElement("button");
  actual.type = "button";
  actual.dataset.photoActual = "";
  actual.textContent = strings.actual;

  const next = document.createElement("button");
  next.type = "button";
  next.dataset.photoNext = "";
  next.setAttribute("aria-label", strings.nextPhoto);
  next.textContent = "›";

  const close = document.createElement("button");
  close.type = "button";
  close.dataset.photoClose = "";
  close.textContent = strings.closePhoto;

  const figure = document.createElement("figure");
  figure.className = "photo-viewer-stage";

  const image = document.createElement("img");
  image.dataset.photoDialogImage = "";
  image.alt = "";

  const caption = document.createElement("figcaption");
  caption.dataset.photoDialogCaption = "";

  bar.append(prev, actual, next, close);
  figure.append(image, caption);
  dialog.append(bar, figure);
  document.body.append(dialog);

  return dialog;
}

function initPhotoViewer(photos, lang) {
  const dialog = ensurePhotoViewerDialog(lang);
  const image = dialog.querySelector("[data-photo-dialog-image]");
  const caption = dialog.querySelector("[data-photo-dialog-caption]");
  const close = dialog.querySelector("[data-photo-close]");
  const prev = dialog.querySelector("[data-photo-prev]");
  const next = dialog.querySelector("[data-photo-next]");
  const actual = dialog.querySelector("[data-photo-actual]");
  const stage = image?.closest(".photo-viewer-stage");

  if (!dialog || !image || !caption || !stage) return;

  photoViewerState = {
    photos,
    lang,
    dialog,
    image,
    caption,
    actual,
    stage,
    activeIndex: 0,
    isActualSize: false,
  };

  if (dialog.dataset.photoViewerReady === "true") {
    return;
  }

  dialog.dataset.photoViewerReady = "true";

  close?.addEventListener("click", () => closePhotoViewer(dialog));
  prev?.addEventListener("click", () => openPhoto(photoViewerState.activeIndex - 1));
  next?.addEventListener("click", () => openPhoto(photoViewerState.activeIndex + 1));
  actual?.addEventListener("click", () => setActualSize(!photoViewerState.isActualSize));
  image.addEventListener("click", () => setActualSize(!photoViewerState.isActualSize));
  initPhotoViewerSwipeToClose(dialog, stage);

  dialog.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      openPhoto(photoViewerState.activeIndex - 1);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      openPhoto(photoViewerState.activeIndex + 1);
    }
  });

  dialog.addEventListener("close", () => {
    image.removeAttribute("src");
    setActualSize(false);
    unlockPhotoViewerScroll();
  });
}

function initPhotoViewerSwipeToClose(dialog, stage) {
  let swipe = null;
  let pointerSwipe = null;

  dialog.addEventListener("pointerdown", (event) => {
    if (!shouldTrackPhotoViewerPointer(event) || !dialog.open || event.target.closest(".photo-viewer-bar")) {
      pointerSwipe = null;
      return;
    }

    pointerSwipe = {
      id: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      currentX: event.clientX,
      currentY: event.clientY,
      scrollTop: stage.scrollTop,
    };

    event.target.setPointerCapture?.(event.pointerId);
  });

  dialog.addEventListener("pointermove", (event) => {
    if (!pointerSwipe || pointerSwipe.id !== event.pointerId) return;

    pointerSwipe.currentX = event.clientX;
    pointerSwipe.currentY = event.clientY;

    const deltaY = pointerSwipe.currentY - pointerSwipe.startY;
    const deltaX = pointerSwipe.currentX - pointerSwipe.startX;

    if (isPhotoViewerCloseSwipe(deltaX, deltaY, pointerSwipe.scrollTop)) {
      event.preventDefault();
    }
  });

  dialog.addEventListener("pointerup", (event) => {
    if (!pointerSwipe || pointerSwipe.id !== event.pointerId) return;

    const deltaY = pointerSwipe.currentY - pointerSwipe.startY;
    const deltaX = pointerSwipe.currentX - pointerSwipe.startX;
    const startScrollTop = pointerSwipe.scrollTop;
    pointerSwipe = null;

    if (isPhotoViewerCloseSwipe(deltaX, deltaY, startScrollTop)) {
      event.preventDefault();
      closePhotoViewer(dialog);
    }
  });

  dialog.addEventListener("pointercancel", () => {
    pointerSwipe = null;
  });

  dialog.addEventListener(
    "touchstart",
    (event) => {
      if (!dialog.open || event.touches.length !== 1 || event.target.closest(".photo-viewer-bar")) {
        swipe = null;
        return;
      }

      const touch = event.touches[0];
      swipe = {
        startX: touch.clientX,
        startY: touch.clientY,
        currentX: touch.clientX,
        currentY: touch.clientY,
        scrollTop: stage.scrollTop,
      };
    },
    { passive: true },
  );

  dialog.addEventListener(
    "touchmove",
    (event) => {
      if (!swipe || event.touches.length !== 1) return;

      const touch = event.touches[0];
      swipe.currentX = touch.clientX;
      swipe.currentY = touch.clientY;

      const deltaY = swipe.currentY - swipe.startY;
      const deltaX = swipe.currentX - swipe.startX;

      if (!isPhotoViewerCloseSwipe(deltaX, deltaY, swipe.scrollTop)) return;

      if (event.cancelable) {
        event.preventDefault();
      }
    },
    { passive: false },
  );

  dialog.addEventListener(
    "touchend",
    () => {
      if (!swipe) return;

      const deltaY = swipe.currentY - swipe.startY;
      const deltaX = swipe.currentX - swipe.startX;
      const startScrollTop = swipe.scrollTop;
      swipe = null;

      if (isPhotoViewerCloseSwipe(deltaX, deltaY, startScrollTop)) {
        closePhotoViewer(dialog);
      }
    },
    { passive: true },
  );

  dialog.addEventListener(
    "touchcancel",
    () => {
      swipe = null;
    },
    { passive: true },
  );
}

function isPhotoViewerCloseSwipe(deltaX, deltaY, startScrollTop) {
  if (startScrollTop > 0 || deltaY < photoViewerSwipeCloseThreshold) return false;

  return deltaY > Math.abs(deltaX) * photoViewerSwipeDirectionRatio;
}

function shouldTrackPhotoViewerPointer(event) {
  return event.pointerType !== "mouse" || window.matchMedia("(max-width: 600px)").matches;
}

function closePhotoViewer(dialog) {
  if (dialog.open) {
    dialog.close();
  }
}

function lockPhotoViewerScroll() {
  if (photoViewerScrollLockState) return;

  const { style } = document.body;
  photoViewerScrollLockState = {
    scrollX: window.scrollX,
    scrollY: window.scrollY,
    position: style.position,
    top: style.top,
    left: style.left,
    right: style.right,
    width: style.width,
    overflow: style.overflow,
  };

  document.documentElement.classList.add("is-photo-viewer-open");
  document.body.classList.add("is-photo-viewer-open");
  style.position = "fixed";
  style.top = `-${photoViewerScrollLockState.scrollY}px`;
  style.left = `-${photoViewerScrollLockState.scrollX}px`;
  style.right = "0";
  style.width = "100%";
  style.overflow = "hidden";
}

function unlockPhotoViewerScroll() {
  if (!photoViewerScrollLockState) return;

  const state = photoViewerScrollLockState;
  const { style } = document.body;
  photoViewerScrollLockState = null;

  document.documentElement.classList.remove("is-photo-viewer-open");
  document.body.classList.remove("is-photo-viewer-open");
  style.position = state.position;
  style.top = state.top;
  style.left = state.left;
  style.right = state.right;
  style.width = state.width;
  style.overflow = state.overflow;
  window.scrollTo(state.scrollX, state.scrollY);
}

function updatePhotoViewerPhotos(photos, lang) {
  if (!photoViewerState) return;

  photoViewerState.photos = photos;
  photoViewerState.lang = lang;
  photoViewerState.activeIndex = 0;
}

function openPhoto(index) {
  if (!photoViewerState?.photos.length) return;

  const state = photoViewerState;
  state.activeIndex = (index + state.photos.length) % state.photos.length;
  const photo = state.photos[state.activeIndex];

  setActualSize(false);
  state.image.src = photo.src;
  state.image.alt = photoAlt(photo, state.lang);
  state.caption.textContent = photoCaption(photo, state.lang) || makePhotoCaption(photo, state.lang);
  state.stage.scrollTo({ top: 0, left: 0, behavior: "auto" });

  if (photo.width && photo.height) {
    state.image.style.aspectRatio = `${photo.width} / ${photo.height}`;
  } else {
    state.image.style.removeProperty("aspect-ratio");
  }

  if (!state.dialog.open) {
    state.dialog.showModal();
    lockPhotoViewerScroll();
  }
}

function setActualSize(value) {
  if (!photoViewerState) return;

  photoViewerState.isActualSize = value;
  photoViewerState.dialog.classList.toggle("is-actual-size", value);
  if (photoViewerState.actual) {
    photoViewerState.actual.textContent = value ? getUi(photoViewerState.lang).fit : getUi(photoViewerState.lang).actual;
  }
}

function makePhotoCaption(photo, lang) {
  const technical = photoTechnical(photo, lang);

  return compactText([
    technical.cameraLine,
    technical.lensLine,
    photoLocation(photo, lang),
    photo.date ? formatDate(photo.date, lang) : "",
  ]);
}

function photoCaption(photo, lang) {
  if (lang === "en") {
    const value = normalizeText(photo.translations?.en?.caption);
    if (value) return value;
  }

  return normalizeText(photo.caption);
}

function photoAlt(photo, lang) {
  if (lang === "en") {
    const value = normalizeText(photo.translations?.en?.alt);
    if (value) return value;
  }

  return normalizeText(photo.alt) || photoCaption(photo, lang) || makePhotoCaption(photo, lang);
}

function photoLocation(photo, lang) {
  if (lang === "en") {
    const value = normalizeLocationLabel(photo.translations?.en?.locationLabel || photo.translations?.en?.location);
    if (value) return value;
  }

  const location = photo.location || {};
  return normalizeLocationLabel(location.label || location.name);
}

function compactText(values) {
  return values.filter(Boolean).join(" · ");
}

function formatDimensions(photo) {
  return photo.width && photo.height ? `${photo.width} × ${photo.height}` : "";
}

function formatFileSize(value, lang) {
  if (!value) return "";
  if (value >= 1024 * 1024) {
    const size = `${(value / (1024 * 1024)).toFixed(1)} MB`;
    return lang === "en" ? size : size.replace(".", ",");
  }
  if (value >= 1024) return `${Math.round(value / 1024)} KB`;
  return `${value} B`;
}

function normalizeLocationLabel(value) {
  if (!value) return "";

  const text = String(value).trim();
  const normalized = text.toLowerCase().replace(/^локация:?\s*/, "");

  if (!text || normalized === "не указана" || /^-?\d+(?:\.\d+)?,\s*-?\d+(?:\.\d+)?$/.test(text)) {
    return "";
  }

  return text;
}

function normalizeText(value) {
  return value == null ? "" : String(value).trim();
}

function formatDate(value, lang = currentLanguage()) {
  return new Intl.DateTimeFormat(lang === "en" ? "en-US" : "ru-RU", {
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(new Date(value));
}
