type Status = "present" | "absent" | "review" | "unverified";
type Bounds = [number, number, number, number];
interface Part {
  id: number;
  name: string;
  status: Status;
  reason: string;
  bounds: Bounds | null;
  outlines: [number, number][][];
  metrics: Record<string, number>;
}
interface Inspection {
  title: string;
  view: string;
  source: string;
  note: string;
  size: [number, number];
  rows: Part[];
  cad: string;
  photo: string;
  reference: string | null;
  alignment: { status: string; reason: string };
}
interface Sample { id: string; title: string; view: string; fastener: Part | null; thumbnail: string | null }
interface Images { cad: HTMLImageElement; photo: HTMLImageElement; reference: HTMLImageElement | null }

const element = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const labels: Record<Status, string> = {present: "Present", absent: "Absent", review: "Review", unverified: "Unverified"};
const marks: Record<Status, string> = {
  present: "M3 8l3 3 7-7",
  absent: "M4 4l8 8m0-8-8 8",
  review: "M8 4v5m0 2.5v.5",
  unverified: "M4 8h8",
};
const strokes: Record<Status, string> = {
  present: "#47d3a0", absent: "#ff6b74", review: "#f6bf63", unverified: "#b5c8d2",
};
const partLabels: Record<string, Record<number, string>> = {
  front: {10: "Upper-right washer", 24: "Upper-right fastener", 25: "Upper-left fastener"},
  side: {30: "Upper-left bolt", 31: "Upper-right bolt"},
};
let inspection: Inspection;
let images: Images;
let selection: number | undefined;
let activeCase = "";
let samples: Sample[] = [];
let revision = 0;
let zoom = 1;
let pan = {x: 0, y: 0};

function title(part: Part) {
  return partLabels[inspection.view]?.[part.id] ?? part.name;
}

function statusBadge(target: HTMLElement, status: Status) {
  const ns = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(ns, "svg");
  icon.setAttribute("viewBox", "0 0 16 16");
  icon.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(ns, "path");
  line.setAttribute("d", marks[status]);
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "1.8");
  line.setAttribute("stroke-linecap", "round");
  icon.append(line);
  target.classList.add(status);
  target.replaceChildren(icon, labels[status]);
}

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options);
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === "string" ? error.detail : "Inspection request failed");
  }
  return response.json() as Promise<T>;
}

async function loadImage(source: string) {
  const image = new Image();
  image.src = source;
  await image.decode();
  return image;
}

function message(text = "") {
  const target = element("feedback");
  target.hidden = !text;
  target.textContent = text;
}

async function commit(data: Inspection, key: string, version: number, target?: number) {
  const [cad, photo, reference] = await Promise.all([
    loadImage(data.cad), loadImage(data.photo),
    data.reference ? loadImage(data.reference) : null,
  ]);
  if (version !== revision) return;
  const sameView = inspection?.view === data.view;
  inspection = data;
  images = {cad, photo, reference};
  activeCase = key;
  const preferred = target ?? (sameView ? selection : undefined);
  selection = data.rows.find(row => row.id === preferred)?.id
    ?? data.rows.find(row => row.status === "absent")?.id
    ?? data.rows.find(row => row.status === "review")?.id ?? data.rows[0]?.id;
  if (!sameView) {
    zoom = 1;
    pan = {x: 0, y: 0};
    element<HTMLSelectElement>("filter").value = "all";
  }
  const selector = element<HTMLSelectElement>("case");
  if (key === "upload" && !Array.from(selector.options).some(o => o.value === "upload")) {
    selector.add(new Option("Uploaded inspection", "upload"));
    selector.options[selector.options.length - 1].disabled = true;
  }
  selector.value = key;
  element("case-note").textContent = data.note;
  element("alignment").textContent = data.alignment.reason;
  element("workspace").hidden = false;
  element<HTMLButtonElement>("export").disabled = false;
  message(data.alignment.status === "failed" ? data.alignment.reason : "");
  render();
}

async function loadCase(key: string, target?: number) {
  const version = ++revision;
  try {
    await commit(await request<Inspection>("/api/samples/" + encodeURIComponent(key)), key, version, target);
  } catch (error) {
    if (version !== revision) return;
    element<HTMLSelectElement>("case").value = activeCase;
    message(error instanceof Error ? error.message : "The sample could not be loaded.");
  }
}

function selected() {
  return inspection.rows.find(part => part.id === selection);
}

function renderList() {
  const container = element("part-list");
  const filter = element<HTMLSelectElement>("filter").value;
  const priority: Record<Status, number> = {absent: 0, review: 1, present: 2, unverified: 3};
  const rows = inspection.rows.filter(row => filter === "all" || row.status === filter)
    .sort((a, b) => priority[a.status] - priority[b.status] || a.id - b.id);
  element("total").textContent = filter === "all" ? inspection.rows.length + " parts" : rows.length + " shown";
  const focused = (document.activeElement as HTMLElement | null)?.dataset.part;
  container.replaceChildren();
  if (!rows.length) {
    const li = document.createElement("li");
    li.textContent = "No parts with this verdict.";
    container.append(li);
  }
  for (const row of rows) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.part = String(row.id);
    button.setAttribute("aria-pressed", String(row.id === selection));
    button.title = row.name;
    const id = document.createElement("span");
    id.className = "part-id";
    id.textContent = String(row.id).padStart(2, "0");
    const name = document.createElement("span");
    name.className = "part-name";
    name.textContent = title(row);
    const status = document.createElement("span");
    status.className = "part-status";
    statusBadge(status, row.status);
    button.append(id, name, status);
    button.onclick = () => { selection = row.id; render(); };
    li.append(button);
    container.append(li);
    if (focused === button.dataset.part) button.focus({preventScroll: true});
  }
}

function renderChallenge() {
  const container = element("challenge-cases");
  const focused = (document.activeElement as HTMLElement | null)?.dataset.case;
  container.replaceChildren();
  const trio = samples.filter(sample => ["intact", "missing", "changed"].includes(sample.id));
  element("challenge").hidden = trio.length !== 3 || inspection.view !== "front";
  for (const sample of trio) {
    if (!sample.fastener) continue;
    const button = document.createElement("button");
    const badge = document.createElement("span");
    button.type = "button";
    button.dataset.case = sample.id;
    button.setAttribute("aria-pressed", String(activeCase === sample.id));
    statusBadge(badge, sample.fastener.status);
    badge.classList.add("badge");
    if (sample.thumbnail) {
      const thumbnail = document.createElement("img");
      thumbnail.src = sample.thumbnail;
      thumbnail.alt = "";
      button.append(thumbnail);
    }
    const caption = document.createElement("span");
    caption.className = "challenge-caption";
    caption.append(sample.title.split(" ")[0], badge);
    button.append(caption);
    button.onclick = () => { void loadCase(sample.id, 24); };
    container.append(button);
    if (focused === sample.id) button.focus({preventScroll: true});
  }
}

function render() {
  const row = selected();
  if (!row) return;
  element("evidence-title").textContent = title(row);
  element("reason").textContent = row.reason;
  const verdict = element("verdict");
  verdict.className = "badge";
  statusBadge(verdict, row.status);
  const readout = element("readout");
  readout.replaceChildren();
  const explained = [
    ["Stencil", String(row.id).padStart(2, "0")],
    ["Changed pixels", row.metrics.changed_fraction === undefined ? "" : Math.round(row.metrics.changed_fraction * 100) + "%"],
    ["Edge detail", row.metrics.gradient === undefined ? "" : row.metrics.gradient.toFixed(2)
      + (row.metrics.reference_gradient === undefined ? "" : " / " + row.metrics.reference_gradient.toFixed(2) + " ref")],
  ];
  for (const [name, value] of explained) {
    if (!value) continue;
    const cell = document.createElement("span");
    const figure = document.createElement("strong");
    figure.textContent = value;
    cell.append(name + " ", figure);
    readout.append(cell);
  }
  renderList();
  renderChallenge();
  renderPictures();
}

function paint(canvas: HTMLCanvasElement, image: HTMLImageElement, bounds: Bounds, crop: boolean) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const width = Math.max(1, canvas.clientWidth);
  const height = Math.max(1, canvas.clientHeight);
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const [left, top, right, bottom] = bounds;
  const scale = Math.min(width / (right - left), height / (bottom - top)) * (crop ? 1 : zoom);
  const tx = width / 2 - (left + right) * scale / 2 + (crop ? 0 : pan.x);
  const ty = height / 2 - (top + bottom) * scale / 2 + (crop ? 0 : pan.y);
  ctx.setTransform(scale * dpr, 0, 0, scale * dpr, tx * dpr, ty * dpr);
  ctx.drawImage(image, 0, 0, ...inspection.size);
  if (!element<HTMLInputElement>("overlay").checked || inspection.alignment.status === "failed") return;
  const row = selected();
  const overlays = crop ? (row ? [row] : []) : inspection.rows;
  for (const part of overlays) {
    const active = part.id === selection;
    if (!part.bounds || (!active && part.status === "unverified")) continue;
    if (!active && element<HTMLSelectElement>("filter").value !== "all"
        && element<HTMLSelectElement>("filter").value !== part.status) continue;
    const color = strokes[part.status];
    ctx.strokeStyle = crop ? "#7ec9f3" : color;
    ctx.lineWidth = (active ? 2.1 : 1.15) / scale;
    ctx.fillStyle = color;
    ctx.globalAlpha = active || part.status === "absent" ? 1 : .58;
    for (const outline of part.outlines) {
      ctx.beginPath();
      outline.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
      ctx.closePath();
      if (active || part.status === "absent") {
        ctx.globalAlpha = .23;
        ctx.fill();
        ctx.globalAlpha = 1;
      }
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }
}

function assemblyFrame(): Bounds {
  const base = inspection.rows.filter(part => part.bounds)
    .sort((a, b) => area(b.bounds!) - area(a.bounds!))[0]?.bounds;
  if (!base) return [0, 0, ...inspection.size];
  const [l, t, r, b] = base;
  const margin = Math.max(r - l, b - t) * .08;
  return [l - margin, t - margin, r + margin, b + margin];
}

function area([l, t, r, b]: Bounds) { return (r - l) * (b - t); }

function renderPictures() {
  if (!images) return;
  for (const kind of ["cad", "photo"] as const)
    paint(element<HTMLCanvasElement>(kind), images[kind], assemblyFrame(), false);
  const row = selected();
  if (!row) return;
  for (const kind of ["cad", "photo", "reference"] as const) {
    const canvas = element<HTMLCanvasElement>("crop-" + kind);
    const empty = canvas.nextElementSibling as HTMLElement;
    const image = images[kind];
    const located = row.bounds && row.outlines.length
      && (kind !== "photo" || inspection.alignment.status !== "failed");
    canvas.hidden = !(image && located);
    empty.hidden = !canvas.hidden;
    empty.textContent = !image ? "No known-good photo supplied"
      : kind === "photo" && inspection.alignment.status === "failed"
        ? "Registration required" : "No usable region in this view";
    if (image && canvas.hidden === false && row.bounds) {
      // Frame the largest contour instead of stray edge fragments.
      const main = row.outlines[0];
      const xs = main.map(point => point[0]), ys = main.map(point => point[1]);
      const left = Math.min(...xs), top = Math.min(...ys);
      const right = Math.max(...xs), bottom = Math.max(...ys);
      const margin = Math.max(right - left, bottom - top) * .31;
      paint(canvas, image, [left-margin, top-margin, right+margin, bottom+margin], true);
    }
  }
}

function setZoom(factor: number) {
  zoom = Math.max(.7, Math.min(4, zoom * factor));
  renderPictures();
}

for (const id of ["cad", "photo"]) {
  const canvas = element<HTMLCanvasElement>(id);
  let drag: {x: number; y: number} | undefined;
  canvas.onpointerdown = event => {
    drag = {x: event.clientX - pan.x, y: event.clientY - pan.y};
    canvas.setPointerCapture(event.pointerId);
  };
  canvas.onpointermove = event => {
    if (!drag) return;
    pan = {x: event.clientX - drag.x, y: event.clientY - drag.y};
    renderPictures();
  };
  canvas.onpointerup = canvas.onpointercancel = () => { drag = undefined; };
}

element("plus").onclick = () => setZoom(1.22);
element("minus").onclick = () => setZoom(1 / 1.22);
element("reset").onclick = () => { zoom = 1; pan = {x: 0, y: 0}; renderPictures(); };
element("overlay").onchange = renderPictures;
element("filter").onchange = () => { renderList(); renderPictures(); };
element<HTMLSelectElement>("case").onchange = event => {
  void loadCase((event.target as HTMLSelectElement).value);
};
window.addEventListener("resize", renderPictures);

element("export").onclick = () => {
  const {title, view, source, note, size, alignment, rows} = inspection;
  const report = {title, view, source, note, size, alignment, parts: rows};
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
  const download = document.createElement("a");
  download.href = url;
  download.download = "vizexpert-inspection.json";
  download.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 500);
};

const dialog = element<HTMLDialogElement>("upload-dialog");
const form = element<HTMLFormElement>("upload-form");
element("upload-open").onclick = () => dialog.showModal();
element("upload-close").onclick = () => dialog.close();
const mode = element<HTMLSelectElement>("mode");
mode.onchange = () => {
  element("landmark-input").hidden = mode.value !== "manual";
  element<HTMLTextAreaElement>("points").disabled = mode.value !== "manual";
};
element<HTMLTextAreaElement>("points").disabled = true;
form.onsubmit = async event => {
  event.preventDefault();
  const version = ++revision;
  const submit = element<HTMLButtonElement>("run");
  const errorText = element("upload-error");
  submit.disabled = true;
  submit.textContent = "Inspecting…";
  errorText.textContent = "";
  try {
    const result = await request<Inspection>("/api/inspect", {method: "POST", body: new FormData(form)});
    await commit(result, "upload", version);
    if (version === revision) dialog.close();
  } catch (error) {
    errorText.textContent = error instanceof Error ? error.message : "The files could not be inspected.";
  } finally {
    submit.disabled = false;
    submit.textContent = "Run inspection";
  }
};

async function start() {
  try {
    samples = await request<Sample[]>("/api/samples");
    const selector = element<HTMLSelectElement>("case");
    for (const sample of samples) selector.add(new Option(sample.title, sample.id));
    if (samples.length) await loadCase("missing", 24);
    else element("case-note").textContent = "Choose Inspect your files to start.";
  } catch {
    message("Samples could not be loaded. You can still inspect your own files.");
  }
}
void start();
