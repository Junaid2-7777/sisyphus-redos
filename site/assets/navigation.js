// The four public routes share one header and footer. Each still works as a direct URL.
const metadata = 'meta[name="description"], meta[property^="og:"], link[rel="canonical"], script[type="application/ld+json"]';
const motion = matchMedia("(prefers-reduced-motion: no-preference)");
const oldSections = new Map([
  ["#how", "/how-it-works/"],
  ["#verdicts", "/how-it-works/#verdicts"],
  ["#faq", "/docs/#faq"],
]);

function readPage(source) {
  const main = source.querySelector("main#main");
  if (!main || !source.title) throw new Error("Incomplete project page");
  return {
    main: source === document ? main : document.importNode(main, true),
    title: source.title,
    tags: Array.from(source.head.querySelectorAll(metadata)),
    mounted: false,
  };
}

async function download(path) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch(path, { signal: controller.signal, mode: "same-origin" });
    if (!response.ok) throw new Error("Page unavailable");
    const source = new DOMParser().parseFromString(await response.text(), "text/html");
    const page = readPage(source);
    // Warm the appropriate landscape before the new view gets painted.
    const painting = page.main.querySelector(".panorama");
    if (painting?.decode) {
      await Promise.race([painting.decode().catch(() => {}), new Promise(resolve => setTimeout(resolve, 550))]);
    }
    return page;
  } finally {
    clearTimeout(timeout);
  }
}

function destination(url) {
  const redirect = url.pathname === "/" && oldSections.get(url.hash);
  return redirect ? new URL(redirect, url) : url;
}

export function startNavigation(mount, afterMove) {
  const header = document.querySelector("header");
  const links = Array.from(header.querySelectorAll("nav a"));
  const paths = new Set(links.map(link => link.pathname));
  let path = location.pathname;
  let current = readPage(document);
  const pages = new Map([[path, Promise.resolve(current)]]);
  const positions = new Map();
  let entry = history.state?.entry ?? 0;
  let revision = 0;
  let transition;

  history.scrollRestoration = "manual";
  history.replaceState({ entry }, "");
  mount(current.main);
  current.mounted = true;

  function load(url) {
    if (!pages.has(url.pathname)) {
      pages.set(url.pathname, download(url.pathname).catch(error => {
        pages.delete(url.pathname);
        throw error;
      }));
    }
    return pages.get(url.pathname);
  }

  function display(page, url) {
    current.main.querySelector("dialog[open]")?.close();
    current.main.querySelector('[data-sound][aria-pressed="true"]')?.click();
    current.main.replaceWith(page.main);
    current = page;
    path = url.pathname;
    document.title = page.title;
    document.head.querySelectorAll(metadata).forEach(tag => tag.remove());
    document.head.append(...page.tags);
    for (const link of links) {
      if (link.pathname === path) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    if (!page.mounted) {
      mount(page.main);
      page.mounted = true;
    }
  }

  async function navigate(url, back = false) {
    // A second click or history traversal supersedes any pending request.
    const request = ++revision;
    transition?.skipTransition();
    const changed = path !== url.pathname;
    header.toggleAttribute("aria-busy", changed);
    try {
      const page = await load(url);
      if (request !== revision) return;

      const swap = () => {
        if (request !== revision) return;
        positions.set(entry, window.scrollY);
        if (back) {
          entry = history.state?.entry ?? 0;
        } else if (url.href !== location.href) {
          history.pushState({ entry: ++entry }, "", url);
        }
        if (changed) display(page, url);
        const target = document.getElementById(url.hash.slice(1));
        const behavior = !back && !changed && motion.matches ? "smooth" : "instant";
        if (back && positions.has(entry)) {
          window.scrollTo({ top: positions.get(entry), behavior });
        } else if (target) {
          target.scrollIntoView({ behavior });
        } else {
          window.scrollTo({ top: 0, behavior });
        }
        if (!back) {
          const focus = target && target !== document.body ? target : current.main;
          if (!focus.hasAttribute("tabindex")) focus.tabIndex = -1;
          focus.focus({ preventScroll: true });
        }
        afterMove();
      };

      document.documentElement.classList.remove("entering", "arrived");
      header.removeAttribute("aria-busy");
      if (!changed || !motion.matches) {
        swap();
      } else if (document.startViewTransition) {
        transition = document.startViewTransition(swap);
        await transition.updateCallbackDone;
      } else {
        swap();
        current.main.animate?.([{ opacity: .3 }, { opacity: 1 }], { duration: 340, easing: "ease-out" });
      }
    } catch {
      // Ordinary navigation remains available if the HTML cannot be fetched or read.
      if (request !== revision) return;
      header.removeAttribute("aria-busy");
      if (back) location.reload();
      else location.assign(url);
    }
  }

  function routeLink(event) {
    const link = event.target.closest("a[href]");
    if (!link || link.target || link.hasAttribute("download") || link.origin !== location.origin) return;
    if (!paths.has(link.pathname)) return;
    return destination(new URL(link.href));
  }

  for (const name of ["pointerover", "focusin"]) {
    document.addEventListener(name, event => {
      if (navigator.connection?.saveData) return;
      const url = routeLink(event);
      if (url && url.pathname !== path) load(url).catch(() => {});
    });
  }
  document.addEventListener("click", event => {
    if (event.defaultPrevented || event.button || event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return;
    const url = routeLink(event);
    if (!url) return;
    event.preventDefault();
    navigate(url);
  });
  window.addEventListener("popstate", () => navigate(destination(new URL(location.href)), true));
  const initial = destination(new URL(location.href));
  if (initial.href !== location.href) {
    history.replaceState({ entry }, "", initial);
    navigate(initial);
  }
}
