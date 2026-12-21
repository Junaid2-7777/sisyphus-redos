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

const demo = document.querySelector("dialog");
if (demo?.showModal) {
  const command = demo.querySelector("[data-typing]");
  const output = demo.querySelector("pre");
  const text = command.textContent;
  function play() {
    for (const animation of demo.getAnimations({ subtree: true })) {
      if (animation.effect.target !== demo) animation.cancel();
    }
    if (!motion.matches) return;
    command.animate([{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0)" }],
      { duration: 1300, easing: "steps(" + text.length + ")" });
    output.animate([{ opacity: 0 }, { opacity: 1 }],
      { duration: 350, delay: 1430, fill: "backwards" });
  }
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
