// Each page is usable as a static document. Motion and controls are optional.
import { startNavigation } from "./navigation.js";

const root = document.documentElement;
const motion = matchMedia("(prefers-reduced-motion: no-preference)");
const header = document.querySelector("header");

function updateHeader() {
  header.classList.toggle("raised", window.scrollY > 16);
}
updateHeader();
window.addEventListener("scroll", updateHeader, { passive: true });

if (root.classList.contains("entering")) {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const curtain = document.querySelector(".curtain");
  const painting = document.querySelector(".hero img");
  const finish = () => root.classList.remove("entering", "arrived");
  curtain.addEventListener("animationend", event => {
    if (event.target === curtain) finish();
  });
  // The document owns the entrance. A new visit or reload creates a new curtain.
  Promise.race([
    Promise.allSettled([painting.decode(), document.fonts.ready, wait(960)]),
    wait(1750)
  ]).then(() => {
    if (root.classList.contains("entering")) root.classList.add("arrived");
  });
}

const menu = document.querySelector(".menu");
const nav = document.querySelector("nav");
menu.hidden = false;
function setMenu(open) {
  menu.setAttribute("aria-expanded", String(open));
  nav.classList.toggle("open", open);
}
menu.addEventListener("click", () => {
  const opening = !nav.classList.contains("open");
  setMenu(opening);
  if (opening) nav.querySelector("a").focus({ preventScroll: true });
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && nav.classList.contains("open")) {
    setMenu(false);
    menu.focus();
  }
});
for (const name of ["click", "focusin"]) {
  document.addEventListener(name, event => {
    if (!event.target.closest("nav, .menu")) setMenu(false);
  });
}
nav.addEventListener("click", () => setMenu(false));
matchMedia("(max-width: 850px)").addEventListener("change", () => setMenu(false));

// Each of the four main elements is initialized once and retained for return visits.
function mountPage(main) {
  if (motion.matches && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        observer.unobserve(entry.target);
        if (entry.boundingClientRect.top > 0) entry.target.classList.add("seen");
      }
    });
    main.querySelectorAll(".reveal").forEach(section => observer.observe(section));
  }

  for (const button of main.querySelectorAll("[data-copy]")) {
    if (!navigator.clipboard) continue;
    button.hidden = false;
    const label = button.querySelector("span");
    const command = button.previousElementSibling;
    let reset;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(command.textContent);
        label.textContent = "Copied";
      } catch {
        const selection = window.getSelection();
        selection.selectAllChildren(command);
        label.textContent = "Selected";
      }
      button.classList.add("copied");
      clearTimeout(reset);
      reset = setTimeout(() => {
        label.textContent = "Copy";
        button.classList.remove("copied");
      }, 1900);
    });
  }

  const filters = main.querySelector(".filters");
  if (filters) {
    filters.hidden = false;
    const rows = main.querySelectorAll("[data-outcome]");
    for (const button of filters.querySelectorAll("button")) {
      button.addEventListener("click", () => {
        const choice = button.dataset.filter;
        filters.querySelector('[aria-pressed="true"]').setAttribute("aria-pressed", "false");
        button.setAttribute("aria-pressed", "true");
        let count = 0;
        for (const row of rows) {
          row.hidden = choice !== "all" && choice !== row.dataset.outcome;
          if (!row.hidden) count++;
        }
        main.querySelector("caption").textContent = count + " incidents";
      });
    }
  }

  const coin = main.querySelector(".coin");
  if (coin) {
    coin.parentElement.hidden = false;
    coin.addEventListener("click", () => {
      coin.setAttribute("aria-pressed", String(coin.getAttribute("aria-pressed") !== "true"));
    });
  }

  if (main.querySelector(".hero")) {
    import("./sculpture.js").then(module => module.mount(main.querySelector("[data-temple]"))).catch(() => {});
    import("./ambience.js").then(module => module.enableSound(main.querySelector("[data-sound]"))).catch(() => {});
    mountDemo(main);
  }
}

function mountDemo(main) {
  const demo = main.querySelector("dialog");
  if (!demo?.showModal) return;
  const commands = demo.querySelectorAll("[data-typing]");
  const output = demo.querySelector("pre");
  const running = [];
  function stop() {
    for (const animation of running) animation.cancel();
    running.length = 0;
  }
  function play() {
    stop();
    if (!motion.matches || !output.animate) return;
    let delay = 210;
    for (const command of commands) {
      const length = command.textContent.length;
      const duration = 48 * length;
      running.push(command.animate(
        [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0)" }],
        { duration, delay, easing: "steps(" + length + ")", fill: "backwards" }
      ));
      delay += duration + 360;
    }
    running.push(output.animate([{ opacity: 0 }, { opacity: 1 }],
      { duration: 350, delay, fill: "backwards" }));
  }
  demo.addEventListener("close", stop);
  motion.addEventListener("change", stop);
  main.querySelector("[data-demo]").addEventListener("click", event => {
    event.preventDefault();
    demo.showModal();
    play();
  });
  demo.querySelector("[data-replay]").addEventListener("click", play);
  demo.querySelector("[data-close]").addEventListener("click", () => demo.close());
  demo.addEventListener("click", event => {
    if (event.target !== demo) return;
    const box = demo.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) demo.close();
  });
}

startNavigation(mountPage, () => {
  setMenu(false);
  updateHeader();
});
