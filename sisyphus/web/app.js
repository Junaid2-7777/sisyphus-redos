"use strict";

const byId = id => document.getElementById(id);
const input = byId("pattern");
const statusLine = byId("status");
const maxLength = 10000;
const pageSize = 100;
let revision = 0;
let offsets = [];
let copiedProgram = "";
let selected = null;

function status(text, kind) {
  statusLine.textContent = text;
  statusLine.dataset.kind = kind;
}

function edit() {
  revision += 1;
  byId("hill").hidden = input.value.length > 24 || /[^ -~]/.test(input.value);
  selected = null;
  copiedProgram = "";
  byId("copy").textContent = "Copy";
  byId("issue").hidden = true;
  byId("results").hidden = true;
  // HTML selection ranges use UTF-16 units. The parser counts code points.
  offsets = [0];
  for (const character of input.value) {
    if (offsets.length > maxLength) break;
    offsets.push(offsets[offsets.length - 1] + character.length);
  }
  const over = offsets[offsets.length - 1] < input.value.length;
  byId("count").textContent = over ? "Over 10,000 characters" :
    (offsets.length - 1).toLocaleString("en-US") + " / 10,000";
  byId("inspect").disabled = over;
  if (over) status("Shorten the pattern to inspect it.", "error");
  else status("Ready to inspect", "ready");
}

function select(start, end) {
  input.focus({preventScroll: true});
  input.setSelectionRange(offsets[start], offsets[end]);
  if (input.getBoundingClientRect().bottom < 0) input.scrollIntoView({block: "center"});
}

function element(tag, className, text) {
  const el = document.createElement(tag);
  el.className = className;
  el.textContent = text;
  return el;
}

function label(text) {
  const span = element("span", "label", "");
  const command = text.split(" ", 1)[0];
  span.append(element("b", "", command), text.slice(command.length));
  return span;
}

function treeRow(node) {
  const button = element("button", "node", "");
  const name = label(node.label);
  if (node.depth) name.classList.add("nested");
  name.style.setProperty("--depth", Math.min(node.depth, 8));
  button.setAttribute("aria-pressed", "false");
  button.append(name, element("span", "range", "[" + node.start + ", " + node.end + ")"));
  button.onclick = () => {
    if (selected) selected.setAttribute("aria-pressed", "false");
    selected = button;
    selected.setAttribute("aria-pressed", "true");
    select(node.start, node.end);
  };
  return button;
}

function instruction(text, address) {
  const row = element("div", "instruction", "");
  row.append(element("span", "address", address), label(text));
  return row;
}

function list(items, container, controls, render, start = 0) {
  const end = Math.min(start + pageSize, items.length);
  const page = document.createDocumentFragment();
  for (let i = start; i < end; i++) page.append(render(items[i], i));
  container.replaceChildren(page);
  container.scrollTop = 0;
  controls.hidden = items.length <= pageSize;
  if (controls.hidden) return;
  const back = element("button", "quiet", "Previous");
  const next = element("button", "quiet", "Next");
  back.disabled = start === 0;
  next.disabled = end === items.length;
  back.onclick = () => list(items, container, controls, render, start - pageSize);
  next.onclick = () => list(items, container, controls, render, end);
  controls.replaceChildren(back, (start + 1) + "–" + end + " of " + items.length, next);
}

function showIssue(data) {
  const error = data.error;
  status("Pattern rejected", "error");
  byId("issue-title").textContent = error.feature || error.limit || "Syntax error";
  byId("diagnostic").textContent = data.diagnostic;
  const position = error.position;
  const jump = byId("jump");
  jump.hidden = position === null;
  if (!jump.hidden) {
    jump.textContent = "Go to character " + position;
    jump.onclick = () => select(position, Math.min(position + 1, offsets.length - 1));
  }
  const note = byId("reference");
  note.hidden = !data.reference;
  if (data.reference) {
    const {version, compiled} = data.reference;
    const result = compiled === null ? "could not complete the syntax check" :
      compiled ? "accepts this syntax" : "rejects this syntax";
    note.textContent = "Python " + version + " " + result +
      ". This feature is outside the Sisyphus dialect.";
  }
  byId("issue").hidden = false;
}

function showListing(data) {
  status("Syntax accepted" + (data.flags ? " · Flags " + data.flags : ""), "ok");
  const {nodes, program} = data;
  byId("nodes-total").textContent = nodes.length + (nodes.length === 1 ? " node" : " nodes");
  byId("program-total").textContent = program.length + (program.length === 1 ? " instruction" : " instructions");
  list(nodes, byId("nodes"), byId("tree-pager"), treeRow);
  list(program, byId("program"), byId("program-pager"), instruction);
  copiedProgram = program.map((line, i) => i + "  " + line).join("\n");
  byId("results").hidden = false;
}

async function inspect() {
  if (byId("inspect").disabled) return;
  edit();
  const requested = revision;
  status("Inspecting…", "ready");
  byId("inspect").disabled = true;
  try {
    const response = await fetch("/inspect", {
      method: "POST", headers: {"Content-Type": "text/plain;charset=utf-8"}, body: input.value
    });
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (requested !== revision) return;
    if (data.error) showIssue(data);
    else showListing(data);
  } catch {
    if (requested === revision) status("No response. Check the local terminal and try again.", "error");
  } finally {
    if (requested === revision) byId("inspect").disabled = false;
  }
}

input.addEventListener("input", edit);
input.addEventListener("keydown", event => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    inspect();
  }
});
byId("examples").onchange = event => {
  input.value = event.target.value;
  event.target.selectedIndex = 0;
  edit();
  inspect();
};
byId("inspect").onclick = inspect;
byId("clear").onclick = () => {
  input.value = "";
  edit();
  input.focus();
};
byId("guide").onclick = () => byId("help").showModal();
byId("copy").onclick = async () => {
  const current = revision;
  try {
    await navigator.clipboard.writeText(copiedProgram);
    if (current === revision) byId("copy").textContent = "Copied";
  } catch {
    if (current === revision) status("Clipboard unavailable. Select the instructions to copy.", "error");
  }
};
inspect();
