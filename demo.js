const byId = id => document.getElementById(id);
const editor = byId("editor");
const fields = byId("fields");
const form = byId("editor-form");
const notice = byId("notice");
const search = byId("search");
const filter = byId("filter");
const metrics = document.querySelectorAll(".metrics button");
const newEntry = byId("new-entry");
const dateTime = new Intl.DateTimeFormat("uz-Latn-UZ", { dateStyle: "short", timeStyle: "short" });
const kilos = new Intl.NumberFormat("uz-Latn-UZ", { maximumFractionDigits: 3 });

const views = {
  orders: {
    title: "Buyurtmalar", create: "Buyurtma qo‘shish", placeholder: "Kod, qabul qiluvchi yoki manzil",
    columns: ["Buyurtma", "Jo‘natma", "Yetkazish manzili", "Holat", "Amallar"],
  },
  shipments: {
    title: "Jo‘natmalar", create: "Jo‘natma yaratish", placeholder: "Jo‘natma kodi, manzil yoki kuryer",
    columns: ["Jo‘natma kodi", "Buyurtma", "Kuryer", "Holat", "Amallar"],
  },
  couriers: {
    title: "Kuryerlar", create: "Kuryer qo‘shish", placeholder: "Ism yoki xizmat hududi",
    columns: ["Kuryer", "Hudud", "Holat", "Amallar"],
  },
};

let view = "orders";
let state;
let submitChange;
let saving = false;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function button(label, onClick) {
  const el = node("button", label, "quiet");
  el.type = "button";
  el.addEventListener("click", onClick);
  return el;
}

function code(prefix, id) {
  return prefix + "-" + String(id).padStart(4, "0");
}

function badge(status) {
  const labels = { ...state.labels, active: "Faol", inactive: "Nofaol" };
  return node("span", labels[status], "badge " + status);
}

function detailed(title, subtitle, asCode = false) {
  const detail = node("div");
  detail.append(node(asCode ? "code" : "span", title), node("small", subtitle));
  return detail;
}

function actions(...buttons) {
  if (view !== "couriers") buttons.at(-1).classList.add("action");
  const content = node("div");
  content.append(...buttons);
  return content;
}

function row(...cells) {
  const tr = node("tr");
  cells.forEach((value, i) => {
    const td = node("td", null, i === cells.length - 1 ? "actions" : "");
    td.dataset.label = views[view].columns[i];
    if (value instanceof Node) td.append(value);
    else td.textContent = value;
    tr.append(td);
  });
  return tr;
}

async function request(path, method = "GET", data) {
  const options = { method };
  if (data !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "So‘rov bajarilmadi.");
  return result;
}

function announce(message, error = false) {
  notice.textContent = message;
  notice.classList.toggle("error", error);
  notice.hidden = !message;
}

function pickupAndDropoff(order = {}) {
  return [
    { name: "pickup", label: "Olib ketish manzili", value: order.pickup, limit: 120 },
    { name: "dropoff", label: "Yetkazish manzili", value: order.dropoff, limit: 120 },
  ];
}

function openEditor(title, inputs, handler, info) {
  byId("editor-title").textContent = title;
  byId("form-error").hidden = true;
  byId("editor-actions").hidden = !handler;
  fields.replaceChildren();
  submitChange = handler;
  if (info) fields.append(info);
  for (const spec of inputs) {
    const label = node("label", spec.label);
    const input = node(spec.options ? "select" : "input");
    input.id = "field-" + spec.name;
    input.name = spec.name;
    label.htmlFor = input.id;
    input.required = !spec.optional;
    if (spec.options) {
      for (const [value, text] of spec.options) input.append(new Option(text, value));
    } else {
      input.type = spec.type || "text";
      if (spec.limit) input.maxLength = spec.limit;
      if (spec.type === "number") {
        input.min = "0.1";
        input.max = "30";
        input.step = "any";
      }
    }
    if (spec.value != null) input.value = spec.value;
    label.append(input);
    fields.append(label);
  }
  editor.showModal();
  fields.querySelector("input, select")?.focus();
}

function createOrder() {
  openEditor("Yangi buyurtma", [
    { name: "customer", label: "Qabul qiluvchi", limit: 80 },
    { name: "parcel", label: "Jo‘natma nomi", limit: 80 },
    { name: "weight", label: "Og‘irlik (kg)", type: "number" },
    ...pickupAndDropoff(),
  ], async values => {
    const { id } = await request("/api/orders", "POST", { ...values, weight: Number(values.weight) });
    return code("BUY", id) + " buyurtmasi yaratildi.";
  });
}

function editAddress(order) {
  openEditor("Buyurtma manzilini tahrirlash", pickupAndDropoff(order), async values => {
    await request("/api/orders/" + order.id, "PATCH", values);
    return code("BUY", order.id) + " manzili yangilandi.";
  });
}

function createCourier() {
  openEditor("Yangi kuryer", [
    { name: "name", label: "Kuryer ismi", limit: 80 },
    { name: "area", label: "Xizmat hududi", limit: 80 },
  ], async values => {
    await request("/api/couriers", "POST", values);
    return "Kuryer ro‘yxatga qo‘shildi.";
  });
}

async function toggleCourier(courier) {
  try {
    await request("/api/couriers/" + courier.id, "PATCH", { active: !courier.active });
    await refresh();
    announce(courier.name + " faolligi yangilandi.");
  } catch (error) {
    announce(error.message, true);
  }
}

function createShipment(chosenOrder) {
  const orders = state.orders.filter(order => order.status === "new");
  const couriers = state.couriers.filter(courier => courier.active);
  if (!orders.length || !couriers.length) {
    announce("Jo‘natma yaratish uchun yangi buyurtma va faol kuryer bo‘lishi kerak.", true);
    return;
  }
  openEditor("Jo‘natma yaratish", [
    {
      name: "order_id", label: "Buyurtma", value: chosenOrder?.id,
      options: orders.map(order => [order.id, code("BUY", order.id) + " · " + order.customer]),
    },
    {
      name: "courier_id", label: "Faol kuryer",
      options: couriers.map(courier => [courier.id, courier.name + " · " + courier.area]),
    },
  ], async values => {
    const { id } = await request("/api/shipments", "POST", {
      order_id: Number(values.order_id), courier_id: Number(values.courier_id),
    });
    return code("KUR", id) + " jo‘natmasi yaratildi.";
  });
}

function shipmentDetail(shipment) {
  const order = state.orders.find(item => item.id === shipment.order_id);
  const courier = state.couriers.find(item => item.id === shipment.courier_id);
  const info = node("div");
  info.append(
    detailed(order.dropoff, "Kuryer · " + courier.name),
    node("p", "Yetkazish tarixi"),
  );
  const timeline = node("ol", null, "timeline");
  for (const event of state.events.filter(item => item.shipment_id === shipment.id)) {
    const item = node("li", state.labels[event.status]);
    const time = dateTime.format(new Date(event.happened_at));
    item.append(node("small", event.note ? time + " · " + event.note : time));
    timeline.append(item);
  }
  info.append(timeline);
  const next = state.transitions[shipment.status];
  const inputs = next.length ? [
    { name: "status", label: "Yangi holat", options: next.map(value => [value, state.labels[value]]) },
    { name: "note", label: "Sabab", optional: true, limit: 200 },
  ] : [];
  const save = next.length ? async values => {
    await request("/api/shipments/" + shipment.id, "PATCH", values);
    return code("KUR", shipment.id) + " holati yangilandi.";
  } : null;
  openEditor(code("KUR", shipment.id), inputs, save, info);
  if (next.length) {
    const statusInput = byId("field-status");
    const reason = byId("field-note");
    const showReason = () => {
      const needsReason = ["failed", "cancelled"].includes(statusInput.value);
      reason.parentElement.hidden = !needsReason;
      reason.required = needsReason;
    };
    statusInput.addEventListener("change", showReason);
    showReason();
  }
}

function orderRows() {
  return state.orders.map(order => {
    const identifier = code("BUY", order.id);
    const shipment = state.shipments.find(item => item.id === order.shipment_id);
    const controls = [];
    if (["new", "assigned"].includes(order.status)) {
      controls.push(button("Manzil", () => editAddress(order)));
    }
    controls.push(shipment
      ? button("Kuzatish", () => shipmentDetail(shipment))
      : button("Kuryer biriktirish", () => createShipment(order)));
    return {
      status: order.status,
      keywords: [identifier, shipment && code("KUR", shipment.id), order.customer, order.parcel, order.dropoff, order.pickup],
      render: () => row(
        detailed(identifier, order.customer, true),
        detailed(order.parcel, kilos.format(order.weight) + " kg"),
        detailed(order.dropoff, "Olib ketish · " + order.pickup),
        badge(order.status),
        actions(...controls),
      ),
    };
  });
}

function shipmentRows() {
  return state.shipments.map(shipment => {
    const order = state.orders.find(item => item.id === shipment.order_id);
    const courier = state.couriers.find(item => item.id === shipment.courier_id);
    const identifier = code("KUR", shipment.id);
    return {
      status: shipment.status,
      keywords: [identifier, code("BUY", order.id), order.customer, order.dropoff, courier.name],
      render: () => row(
        detailed(identifier, order.dropoff, true),
        detailed(code("BUY", order.id), order.customer, true),
        courier.name,
        badge(shipment.status),
        actions(button("Kuzatish", () => shipmentDetail(shipment))),
      ),
    };
  });
}

function courierRows() {
  return state.couriers.map(courier => {
    const status = courier.active ? "active" : "inactive";
    return {
      status,
      keywords: [courier.name, courier.area],
      render: () => row(
        courier.name, courier.area, badge(status),
        actions(button(courier.active ? "Faollikni to‘xtatish" : "Faollashtirish", () => toggleCourier(courier))),
      ),
    };
  });
}

const records = { orders: orderRows, shipments: shipmentRows, couriers: courierRows };
const creators = { orders: createOrder, shipments: () => createShipment(), couriers: createCourier };

function renderRows() {
  if (!state) return;
  const query = search.value.trim().toLocaleLowerCase("uz");
  const entries = records[view]();
  const visible = entries.filter(entry => (
    (!filter.value || entry.status === filter.value) &&
    entry.keywords.some(value => String(value || "").toLocaleLowerCase("uz").includes(query))
  ));
  document.querySelector("#records tbody").replaceChildren(...visible.map(entry => entry.render()));
  const filtered = Boolean(search.value || filter.value);
  byId("reset").hidden = !filtered;
  filter.classList.toggle("active", Boolean(filter.value));
  byId("result-count").textContent = filtered ? visible.length + " / " + entries.length : visible.length + " ta";
  document.querySelector(".table-wrap").hidden = !visible.length;
  byId("empty").hidden = visible.length > 0;
  byId("empty").textContent = filtered ? "Mos yozuv topilmadi." : "Hozircha yozuvlar yo‘q.";
  for (const metric of metrics) {
    const selected = !query && metric.dataset.section === view && metric.dataset.status === filter.value;
    metric.setAttribute("aria-pressed", String(selected));
  }
}

function selectView(key, status = "") {
  view = key;
  const config = views[view];
  document.querySelectorAll("[data-view]").forEach(tab => {
    tab.setAttribute("aria-pressed", String(tab.dataset.view === view));
  });
  byId("view-title").textContent = config.title;
  newEntry.textContent = config.create;
  search.value = "";
  search.placeholder = config.placeholder;
  filter.replaceChildren(new Option("Barcha holatlar", ""));
  if (state) {
    const choices = view === "couriers" ? { active: "Faol", inactive: "Nofaol" } : state.labels;
    for (const [value, label] of Object.entries(choices)) {
      if (view !== "shipments" || value !== "new") filter.add(new Option(label, value));
    }
  }
  filter.value = status;
  const header = node("tr");
  for (const label of config.columns) {
    const th = node("th", label);
    th.scope = "col";
    header.append(th);
  }
  document.querySelector("#records thead").replaceChildren(header);
  renderRows();
}

async function refresh() {
  state = await request("/api/state");
  byId("order-count").textContent = state.orders.length;
  byId("transit-count").textContent = state.shipments.filter(item => item.status === "in_transit").length;
  byId("delivered-count").textContent = state.shipments.filter(item => item.status === "delivered").length;
  byId("courier-count").textContent = state.couriers.filter(item => item.active).length;
  renderRows();
}

document.querySelectorAll("[data-view]").forEach(tab => tab.addEventListener("click", () => selectView(tab.dataset.view)));
for (const metric of metrics) {
  metric.addEventListener("click", () => selectView(metric.dataset.section, metric.dataset.status));
}
byId("reset").addEventListener("click", () => {
  search.value = filter.value = "";
  renderRows();
  search.focus();
});
search.addEventListener("input", renderRows);
filter.addEventListener("change", renderRows);
newEntry.addEventListener("click", () => creators[view]());
byId("close-editor").addEventListener("click", () => { if (!saving) editor.close(); });
editor.addEventListener("cancel", event => { if (saving) event.preventDefault(); });
form.addEventListener("submit", async event => {
  event.preventDefault();
  if (!submitChange || saving) return;
  saving = true;
  byId("save-entry").disabled = true;
  const errorBox = byId("form-error");
  errorBox.hidden = true;
  try {
    const result = await submitChange(Object.fromEntries(new FormData(form)));
    editor.close();
    try {
      await refresh();
      announce(result);
    } catch {
      announce(result + " Ro‘yxatni ko‘rish uchun sahifani yangilang.", true);
    }
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
  } finally {
    saving = false;
    byId("save-entry").disabled = false;
  }
});

selectView("orders");
refresh().then(() => {
  selectView(view);
  newEntry.disabled = false;
}).catch(() => {
  announce("Demo ma’lumotlarini ochish uchun papkada python app.py --open buyrug‘ini ishga tushiring.", true);
});
