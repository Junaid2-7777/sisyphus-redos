// Each page is usable as a static document. Motion and controls are optional.
const root = document.documentElement;
const motion = matchMedia("(prefers-reduced-motion: no-preference)");
const hero = document.querySelector(".hero");

if (hero) {
  // Keep bookmarks from the original one-page site working.
  function oldSection() {
    const pages = new Map([
      ["#how", "/how-it-works/"],
      ["#verdicts", "/how-it-works/#verdicts"],
      ["#faq", "/docs/#faq"],
    ]);
    const url = pages.get(location.hash);
    if (url) location.replace(url);
  }
  oldSection();
  window.addEventListener("hashchange", oldSection);
}

if (root.classList.contains("entering")) {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const painting = hero.querySelector("img");
  // Never trap the visitor behind the entrance on a slow connection.
  Promise.race([
    Promise.allSettled([painting.decode(), document.fonts.ready, wait(460)]),
    wait(1200)
  ]).then(() => {
    root.classList.add("arrived");
    try { sessionStorage.setItem("arrived", "1"); } catch {}
  });
}

if (motion.matches && "IntersectionObserver" in window) {
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      observer.unobserve(entry.target);
      if (entry.boundingClientRect.top > 0) entry.target.classList.add("seen");
    }
  });
  document.querySelectorAll(".reveal").forEach(section => observer.observe(section));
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

for (const button of document.querySelectorAll("[data-copy]")) {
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

const filters = document.querySelector(".filters");
if (filters) {
  filters.hidden = false;
  const rows = document.querySelectorAll("[data-outcome]");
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
      document.querySelector("caption").textContent = count + " incidents";
    });
  }
}

const coin = document.querySelector(".coin");
if (coin) {
  coin.parentElement.hidden = false;
  coin.addEventListener("click", () => {
    coin.setAttribute("aria-pressed", String(coin.getAttribute("aria-pressed") !== "true"));
  });
}

const demo = document.querySelector("dialog");
if (demo?.showModal) {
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
  document.querySelector("[data-demo]").addEventListener("click", event => {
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
