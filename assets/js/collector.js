// The app publisher owns /collector/ and rotates the installer on each release.
// Extract just the versioned path. Never render HTML from the release document.
function collectorDownloadPath(html) {
  const link = /<a\s+class="download"\s+download\s+href="(releases\/(\d+\.\d+\.\d+-\d+)\/Collector-\2-arm64\.dmg)">/.exec(html);
  return link ? "/collector/" + link[1] : null;
}

(() => {
  const root = document.getElementById("collector-full");
  if (!root) return;

  const en = document.documentElement.lang.startsWith("en");
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const canAnimate = () => !reducedMotion.matches && !!Element.prototype.animate;
  const easing = "cubic-bezier(.15,.83,.3,1)";

  function initDownloads() {
    const links = root.querySelectorAll("a[data-get]");
    let updated = 0;
    let pending = false;

    function setDestination(path) {
      for (const link of links) {
        link.setAttribute("href", path || "/collector/");
        link.toggleAttribute("download", !!path);
      }
    }

    async function refresh() {
      if (pending || Date.now() - updated < 60_000) return;
      pending = true;
      // Old installers are removed. A stale tab must fall back to the release page.
      setDestination(null);
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 8000);
      try {
        const response = await fetch("/collector/index.html", {
          cache: "no-cache",
          mode: "same-origin",
          credentials: "omit",
          redirect: "error",
          signal: controller.signal,
        });
        if (!response.ok) return;
        const path = collectorDownloadPath(await response.text());
        if (path) {
          setDestination(path);
          updated = Date.now();
        }
      } catch {
        // The original href also works without JavaScript.
      } finally {
        clearTimeout(timeout);
        pending = false;
      }
    }

    refresh();
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) {
        updated = 0;
        refresh();
      }
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) refresh();
    });
    for (const link of links) {
      link.addEventListener("pointerenter", refresh);
      link.addEventListener("focus", refresh);
      link.addEventListener("click", refresh);
    }
  }

  function initHero() {
    const stacks = root.querySelector(".co-stacks");
    const library = root.querySelector(".co-together");
    const panel = library.querySelector(".hero-library");
    const toggle = root.querySelector(".collect-now");
    const label = toggle.querySelector("span");
    const action = label.textContent;
    const sources = stacks.querySelectorAll(".co-source");
    let timer;

    for (const source of sources) {
      source.addEventListener("click", () => {
        const cards = source.querySelectorAll(".saved-card");
        if (cards.length) {
          for (const card of cards) card.classList.toggle("is-behind");
        } else {
          source.classList.toggle("swapped");
        }
      });
    }

    // Keep the Mac window chrome when the screenshot lands in the library.
    const tiles = Array.from(library.querySelectorAll(".hero-items img[data-art]"), (image) => {
      const source = stacks.querySelector('.co-pair img[data-art="' + image.dataset.art + '"]');
      const frame = source.closest(".dp-window");
      if (!frame) return { source, tile: image };
      const tile = document.createElement("div");
      tile.className = "co-screen-tile";
      const snapshot = document.createElement("span");
      snapshot.className = "desk-pair mini-snap";
      snapshot.setAttribute("aria-hidden", "true");
      snapshot.append(frame.cloneNode(true));
      image.replaceWith(tile);
      tile.append(image, snapshot);
      return { source, tile };
    });

    toggle.addEventListener("click", () => {
      const combine = library.hidden;
      const animate = canAnimate();
      clearTimeout(timer);
      panel.classList.remove("is-merging");
      for (const animation of panel.getAnimations?.({ subtree: true }) || []) animation.cancel();
      const before = animate && combine && tiles.map(({ source }) => source.getBoundingClientRect());
      library.hidden = !combine;
      stacks.hidden = combine;
      toggle.setAttribute("aria-pressed", String(combine));
      label.textContent = combine ? (en ? "Back to sources" : "К источникам") : action;
      if (!animate) return;
      if (!combine) {
        for (const source of sources) {
          source.animate([{ opacity: 0.06, transform: "translateY(1.3cqw)" }, { opacity: 1, transform: "none" }],
            { duration: 380, easing: "ease-out" });
        }
        return;
      }
      panel.classList.add("is-merging");
      timer = setTimeout(() => panel.classList.remove("is-merging"), 750);
      const after = tiles.map(({ tile }) => tile.getBoundingClientRect());
      tiles.forEach(({ tile }, i) => {
        const a = before[i];
        const b = after[i];
        if (!a.width || !b.width) return;
        const x = a.left - b.left + (a.width - b.width) / 2;
        const y = a.top - b.top + (a.height - b.height) / 2;
        tile.animate([
          { transform: `translate(${x}px,${y}px) scale(${a.width / b.width})`, opacity: 0.28 },
          { transform: "none", opacity: 1 },
        ], { duration: 500, delay: 24 * i, fill: "backwards", easing });
      });
    });
  }

  function initBookmark() {
    const block = root.querySelector("#co-finder");
    const button = block.querySelector(".fd-change");
    const label = button.querySelector("span");
    const original = label.textContent;
    button.addEventListener("click", () => {
      const removed = block.classList.toggle("fd-removed");
      button.setAttribute("aria-pressed", String(removed));
      label.textContent = removed ? (en ? "Restore bookmark" : "Вернуть закладку") : original;
      block.querySelector(".fd-kept span").textContent = removed
        ? (en ? "File kept on your Mac" : "Файл остался на Mac") : "";
    });
  }

  function initSearch() {
    const page = root.querySelector("#co-search");
    const query = page.querySelector("input");
    const title = page.querySelector(".co-appbar span");
    const reset = page.querySelector(".co-appbar button");
    const wall = page.querySelector(".co-wall");
    const empty = page.querySelector(".co-empty");
    const view = page.querySelector(".co-view");
    const preview = view.querySelector("img");
    const close = view.querySelector(".co-dismiss");
    const examples = page.querySelectorAll("[data-example]");
    const choices = Array.from(page.querySelectorAll("[data-side]"));
    const normalize = (text) => text.toLowerCase().replaceAll("ё", "е").replace(/[-\s]+/g, " ").trim();
    const label = (side) => choices.find((button) => button.dataset.side === side).textContent.trim();
    const tiles = Array.from(wall.querySelectorAll("button"), (button) => {
      const image = button.querySelector("img");
      const category = image.dataset.art[0];
      const words = normalize([button.dataset.match, image.alt, label(category)].join(" "));
      return { button, image, category, words };
    });
    let side = "all";
    let opened;

    function render() {
      view.hidden = true;
      wall.inert = false;
      const term = normalize(query.value);
      const parts = term.split(" ");
      let matches = 0;
      for (const { button, category, words } of tiles) {
        const inGroup = side === "all" || side === category ||
          (side === "likes" && button.hasAttribute("data-like")) ||
          (side === "shots" && button.hasAttribute("data-shot"));
        button.hidden = !inGroup || !parts.every((word) => words.includes(word));
        if (!button.hidden) matches++;
      }
      wall.classList.toggle("reduced", !!term || side !== "all");
      wall.classList.toggle("many", matches > 5);
      wall.style.setProperty("--cols", String(Math.max(1, matches > 5 ? Math.ceil(matches / 2) : matches)));
      empty.hidden = matches > 0;
      reset.hidden = !query.value;
      for (const button of choices) button.setAttribute("aria-pressed", String(button.dataset.side === side));
      for (const button of examples) {
        button.setAttribute("aria-pressed", String(side === "all" && normalize(button.dataset.example) === term));
      }
      title.textContent = side === "all" && term ? (en ? "Search" : "Поиск") : label(side);
    }

    function search(value, group = "all") {
      side = group;
      query.value = value;
      render();
    }

    for (const button of examples) {
      button.addEventListener("click", () => {
        search(button.getAttribute("aria-pressed") === "true" ? "" : button.dataset.example);
      });
    }
    for (const button of choices) button.addEventListener("click", () => search("", button.dataset.side));
    query.addEventListener("input", render);
    reset.addEventListener("click", () => {
      search("", side);
      query.focus({ preventScroll: true });
    });
    for (const tile of tiles) {
      tile.button.addEventListener("click", () => {
        opened = tile;
        preview.alt = tile.image.alt;
        preview.src = tile.image.currentSrc || tile.image.src;
        view.hidden = false;
        close.focus({ preventScroll: true });
        wall.inert = true;
      });
    }
    function dismiss() {
      wall.inert = false;
      view.hidden = true;
      opened.button.focus({ preventScroll: true });
    }
    close.addEventListener("click", dismiss);
    view.querySelector(".co-similar").addEventListener("click", () => {
      search(label(opened.category));
      opened.button.focus({ preventScroll: true });
    });
    page.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || event.isComposing) return;
      if (!view.hidden) dismiss();
      else if (event.target === query) search("", side);
    });
    render();
  }

  function initBoards() {
    const sheet = root.querySelector(".bd-sheet");
    const panels = sheet.querySelectorAll(".bd-set");
    const buttons = root.querySelectorAll(".bd-pick button");
    let z = 2;
    buttons.forEach((button, index) => {
      button.addEventListener("click", () => {
        buttons.forEach((choice, i) => {
          choice.setAttribute("aria-pressed", String(i === index));
          panels[i].hidden = i !== index;
        });
        if (canAnimate()) {
          panels[index].animate([{ opacity: 0, transform: "translateY(1.3%)" }, { opacity: 1, transform: "none" }],
            { duration: 270, easing: "ease-out" });
        }
      });
    });

    function moveFrom(card) {
      const box = sheet.getBoundingClientRect();
      const initial = card.getBoundingClientRect();
      const left = parseFloat(card.style.getPropertyValue("--tx")) || 0;
      const top = parseFloat(card.style.getPropertyValue("--ty")) || 0;
      return (x, y) => {
        const dx = Math.max(box.left + 4 - initial.left, Math.min(x, box.right - 4 - initial.right));
        const dy = Math.max(box.top + 4 - initial.top, Math.min(y, box.bottom - 4 - initial.bottom));
        card.style.setProperty("--tx", (left + 100 * dx / box.width) + "%");
        card.style.setProperty("--ty", (top + 100 * dy / box.height) + "%");
      };
    }

    const directions = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    for (const card of sheet.querySelectorAll(".bd-set > *")) {
      card.tabIndex = 0;
      card.setAttribute("role", "button");
      card.setAttribute("aria-label", card.querySelector("img").alt);
      card.setAttribute("aria-description", en ? "Use the arrow keys to move this image." : "Перемещайте изображение стрелками.");
      card.setAttribute("aria-pressed", String(card.classList.contains("bd-on")));

      function select() {
        const last = card.parentElement.querySelector(".bd-on");
        last?.classList.remove("bd-on");
        last?.setAttribute("aria-pressed", "false");
        card.classList.add("bd-on");
        card.setAttribute("aria-pressed", "true");
        card.style.zIndex = ++z;
      }

      card.addEventListener("click", select);
      card.addEventListener("keydown", (event) => {
        const step = directions[event.key];
        if (!step && event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        select();
        if (step) {
          const distance = event.shiftKey ? 24 : 6;
          moveFrom(card)(step[0] * distance, step[1] * distance);
        }
      });
      card.addEventListener("pointerdown", (event) => {
        if (event.button !== 0 || !event.isPrimary) return;
        const move = moveFrom(card);
        card.setPointerCapture(event.pointerId);
        let dragging = false;
        function drag(current) {
          if (current.pointerId !== event.pointerId) return;
          const x = current.clientX - event.clientX;
          const y = current.clientY - event.clientY;
          if (!dragging) {
            if (Math.abs(x) + Math.abs(y) < 4) return;
            // Vertical touch gestures belong to page scrolling.
            if (current.pointerType === "touch" && Math.abs(y) > Math.abs(x)) return;
            dragging = true;
            select();
          }
          move(x, y);
        }
        card.addEventListener("pointermove", drag);
        card.addEventListener("lostpointercapture", () => card.removeEventListener("pointermove", drag), { once: true });
      });
    }
  }

  function initPrompts() {
    const stage = root.querySelector("#co-mcp");
    const options = stage.querySelectorAll(".mc-options button");
    const groups = stage.querySelectorAll(".mc-display > div");
    const prompts = stage.querySelectorAll(".mc-speech > p");
    const heading = stage.querySelector(".mc-bar strong");
    const total = stage.querySelector(".mc-bar span");
    const titles = en
      ? [heading.textContent, "From blue to red", "Above the clouds"]
      : [heading.textContent, "От синего к красному", "Выше облаков"];
    const delays = [75, 48, 90];
    let animations = [];
    options.forEach((button, index) => {
      button.addEventListener("click", () => {
        for (const animation of animations) animation.cancel();
        animations = [];
        options.forEach((choice, i) => {
          choice.setAttribute("aria-pressed", String(i === index));
          groups[i].hidden = i !== index;
          prompts[i].setAttribute("aria-hidden", String(i !== index));
        });
        const pictures = groups[index].querySelectorAll("img");
        heading.textContent = titles[index];
        total.textContent = pictures.length + (en ? " items" : " материалов");
        if (!canAnimate()) return;
        animations.push(prompts[index].animate([
          { transform: "translateY(4px)", opacity: 0.4 }, { transform: "none", opacity: 1 },
        ], { duration: 245, easing: "ease-out" }));
        pictures.forEach((picture, i) => {
          animations.push(picture.animate([
            { transform: "translateY(13%) scale(.91)", opacity: 0 }, { transform: "none", opacity: 1 },
          ], { duration: 420, delay: delays[index] * i, fill: "backwards", easing }));
        });
      });
    });
  }

  initDownloads();
  initHero();
  initBookmark();
  initSearch();
  initBoards();
  initPrompts();
})();
