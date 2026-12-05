(() => {
  "use strict";

  const loginShell = document.querySelector("#admin-login");
  const app = document.querySelector("#admin-app");
  const loginForm = document.querySelector("#login-form");
  const loginError = document.querySelector("#login-error");
  const loginNotice = document.querySelector("#login-notice");
  const sidebar = document.querySelector("#admin-sidebar");
  const sidebarToggle = document.querySelector("#sidebar-toggle");
  const sidebarBackdrop = document.querySelector("#sidebar-backdrop");
  const dialog = document.querySelector("#record-dialog");
  const state = {
    csrf: "",
    username: "",
    expiresAt: 0,
    view: "overview",
    kind: "",
    scope: "",
    page: 1,
    pages: 1,
    perPage: 25,
    sort: "created_at",
    direction: "desc",
    currentRecordId: "",
    currentRecord: null,
    recordsRequestId: 0,
  };

  const viewTitles = {
    overview: "Overview",
    waitlist: "Waitlist",
    vehicle: "Vehicle enquiries",
    shock: "Shock absorber enquiries",
    partnerships: "Partnerships",
    general: "General enquiries",
    emails: "Email notifications",
    export: "Export",
    account: "Account",
  };

  const labels = {
    vehicle: "Wren Electric Vehicle",
    shock_absorber: "Regenerative Shock Absorber",
    both: "Both products",
    electric_vehicle: "Electric vehicle enquiry",
    regenerative_shock_absorber: "Shock absorber enquiry",
    business_partnership: "Business partnership",
    manufacturer_collaboration: "Manufacturer collaboration",
    research_development: "Research & development",
    dealership_distribution: "Dealership & distribution",
    general: "General enquiry",
    new: "New",
    contacted: "Contacted",
    interested: "Interested",
    follow_up_required: "Follow-up required",
    closed: "Closed",
    under_review: "Under review",
    in_progress: "In progress",
    resolved: "Resolved",
    waitlist_confirmation: "Waitlist confirmation",
    enquiry_confirmation: "Enquiry confirmation",
    admin_waitlist_notification: "Team waitlist alert",
    admin_enquiry_notification: "Team enquiry alert",
    pending: "Pending",
    sending: "Sending",
    sent: "Sent",
    captured: "Captured locally",
    failed: "Failed",
  };

  const waitlistStatuses = ["new", "contacted", "interested", "follow_up_required", "closed"];
  const enquiryStatuses = ["new", "under_review", "contacted", "in_progress", "resolved", "closed"];

  function labelFor(value) {
    return labels[value] || value || "—";
  }

  function setMessage(node, message, isError = false) {
    node.textContent = message;
    node.classList.toggle("is-error", isError);
  }

  async function request(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (options.body !== undefined) {
      headers.set("Content-Type", "application/json");
      headers.set("Accept", "application/json");
    }
    if (options.method && options.method !== "GET") {
      headers.set("X-CSRF-Token", state.csrf);
    }
    const response = await fetch(path, {
      ...options,
      headers,
      credentials: "same-origin",
      cache: "no-store",
    });
    let payload = {};
    try {
      payload = await response.json();
    } catch {
      payload = {};
    }
    if (response.status === 401 && path !== "/api/admin/login") {
      showLogin("Your administrator session has expired. Sign in again.");
    }
    if (!response.ok) {
      throw new Error(payload.message || "The request could not be completed.");
    }
    return payload;
  }

  function showLogin(notice = "") {
    state.csrf = "";
    state.username = "";
    app.hidden = true;
    loginShell.hidden = false;
    loginNotice.hidden = !notice;
    loginNotice.textContent = notice;
    loginError.hidden = true;
  }

  function showApp(session) {
    state.csrf = session.csrf_token;
    state.username = session.username;
    state.expiresAt = Number(session.expires_at) * 1000;
    document.querySelector("#admin-username").textContent = state.username;
    document.querySelector("#account-name").textContent = state.username;
    document.querySelector("#account-expiry").textContent = new Intl.DateTimeFormat(
      undefined,
      { dateStyle: "medium", timeStyle: "short" },
    ).format(state.expiresAt);
    loginShell.hidden = true;
    app.hidden = false;
    changeView("overview");
  }

  async function checkSession() {
    try {
      const session = await request("/api/admin/session");
      showApp(session);
    } catch (error) {
      if (error.message.includes("not configured")) {
        showLogin("Administrator access is not configured. Set the documented environment variables and restart the server.");
      } else {
        showLogin();
      }
    }
  }

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    loginError.hidden = true;
    const submit = loginForm.querySelector("button[type=submit]");
    submit.disabled = true;
    submit.querySelector("span").textContent = "Verifying…";
    const form = new FormData(loginForm);
    try {
      const session = await request("/api/admin/login", {
        method: "POST",
        body: JSON.stringify({
          username: form.get("username"),
          password: form.get("password"),
        }),
      });
      loginForm.reset();
      showApp(session);
    } catch (error) {
      loginError.textContent = error.message;
      loginError.hidden = false;
      document.querySelector("#login-password").value = "";
      document.querySelector("#login-password").focus();
    } finally {
      submit.disabled = false;
      submit.querySelector("span").textContent = "Continue";
    }
  });

  async function logout() {
    try {
      await request("/api/admin/logout", { method: "POST", body: "{}" });
    } catch {
      // Expired sessions are cleared locally even if the server already removed them.
    }
    showLogin("You have been signed out.");
  }

  document.querySelector("#logout-button").addEventListener("click", logout);
  document.querySelector("#account-logout").addEventListener("click", logout);

  function closeSidebar() {
    sidebar.classList.remove("is-open");
    sidebarToggle.setAttribute("aria-expanded", "false");
    sidebarToggle.setAttribute("aria-label", "Open navigation");
    sidebarBackdrop.hidden = true;
  }

  sidebarToggle.addEventListener("click", () => {
    const open = !sidebar.classList.contains("is-open");
    sidebar.classList.toggle("is-open", open);
    sidebarToggle.setAttribute("aria-expanded", String(open));
    sidebarToggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
    sidebarBackdrop.hidden = !open;
  });
  sidebarBackdrop.addEventListener("click", closeSidebar);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && sidebar.classList.contains("is-open")) closeSidebar();
  });

  document.querySelectorAll(".nav-item[data-view]").forEach((button) => {
    button.addEventListener("click", () => changeView(button.dataset.view));
  });

  function changeView(view) {
    if (!viewTitles[view]) return;
    state.view = view;
    state.page = 1;
    state.sort = "created_at";
    state.direction = "desc";
    document.querySelectorAll(".nav-item[data-view]").forEach((button) => {
      button.classList.toggle("is-active", button.dataset.view === view);
    });
    document.querySelector("#breadcrumb").textContent = viewTitles[view].toUpperCase();
    document.querySelector("#overview-view").hidden = view !== "overview";
    document.querySelector("#records-view").hidden = !["waitlist", "vehicle", "shock", "partnerships", "general"].includes(view);
    document.querySelector("#email-view").hidden = view !== "emails";
    document.querySelector("#export-view").hidden = view !== "export";
    document.querySelector("#account-view").hidden = view !== "account";
    closeSidebar();

    if (view === "overview") loadOverview();
    if (["waitlist", "vehicle", "shock", "partnerships", "general"].includes(view)) configureAndLoadRecords();
    if (view === "emails") loadEmailEvents();
    if (view === "export") setMessage(document.querySelector("#export-message"), "");
  }

  function createElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function renderStats(overview) {
    const stats = [
      ["Waitlist registrations", overview.waitlist.total],
      ["Electric vehicle", overview.waitlist.vehicle],
      ["Shock absorber", overview.waitlist.shock_absorber],
      ["Interested in both", overview.waitlist.both],
      ["Total enquiries", overview.enquiries.total],
      ["New enquiries", overview.enquiries.new],
      ["Business partnerships", overview.enquiries.business_partnership],
      ["Research & development", overview.enquiries.research_development],
      ["Registrations today", overview.waitlist.today],
      ["Registrations this month", overview.waitlist.this_month],
    ];
    const grid = document.querySelector("#stats-grid");
    grid.replaceChildren();
    stats.forEach(([name, value]) => {
      const card = createElement("article", "stat-card");
      card.append(
        createElement("div", "stat-label", name),
        createElement("strong", "stat-value", String(value ?? 0)),
      );
      grid.append(card);
    });
    document.querySelector("#waitlist-nav-count").textContent = String(overview.waitlist.total ?? 0);
    document.querySelector("#updated-at").textContent = `UPDATED ${new Date(overview.as_of).toLocaleString()}`;
  }

  function renderTrendChart(trends) {
    const chart = document.querySelector("#trend-chart");
    chart.replaceChildren();
    const max = Math.max(0, ...trends.flatMap((item) => [item.waitlist, item.enquiries]));
    trends.forEach((item) => {
      const month = createElement("div", "trend-month");
      const bars = createElement("div", "trend-bars");
      const waitlist = createElement("span", "trend-bar");
      const enquiries = createElement("span", "trend-bar enquiry");
      waitlist.style.height = max ? `${(item.waitlist / max) * 100}%` : "0%";
      enquiries.style.height = max ? `${(item.enquiries / max) * 100}%` : "0%";
      waitlist.setAttribute("aria-hidden", "true");
      enquiries.setAttribute("aria-hidden", "true");
      bars.append(waitlist, enquiries);
      const date = new Date(`${item.month}-01T00:00:00`);
      month.append(
        bars,
        createElement("span", "trend-month-label", new Intl.DateTimeFormat(undefined, { month: "short" }).format(date)),
      );
      chart.append(month);
    });
    chart.setAttribute(
      "aria-label",
      `Monthly registrations: ${trends.map((item) => `${item.month}, ${item.waitlist} waitlist, ${item.enquiries} enquiries`).join("; ")}`,
    );
    if (trends.every((item) => !item.waitlist && !item.enquiries)) {
      chart.setAttribute("aria-label", "No registrations or enquiries received in this period.");
      chart.append(createElement("p", "chart-empty", "No registrations or enquiries in this period."));
    }
  }

  function renderProductChart(waitlist) {
    const chart = document.querySelector("#product-chart");
    chart.replaceChildren();
    const values = [
      ["Wren Electric Vehicle", waitlist.vehicle],
      ["Regenerative Shock Absorber", waitlist.shock_absorber],
      ["Both products", waitlist.both],
    ];
    const max = Math.max(0, ...values.map(([, count]) => count));
    if (!max) {
      chart.append(createElement("p", "chart-empty", "No product registrations yet."));
      chart.setAttribute("aria-label", "No product registrations yet.");
      return;
    }
    values.forEach(([name, count]) => {
      const row = createElement("div", "product-row");
      const heading = createElement("div", "product-row-heading");
      heading.append(createElement("span", "", name), createElement("strong", "", String(count ?? 0)));
      const track = createElement("div", "product-track");
      const fill = createElement("div", "product-fill");
      fill.style.width = max ? `${(count / max) * 100}%` : "0%";
      track.append(fill);
      row.append(heading, track);
      chart.append(row);
    });
    chart.setAttribute("aria-label", values.map(([name, count]) => `${name}: ${count}`).join("; "));
  }

  async function loadOverview() {
    try {
      const payload = await request("/api/admin/overview");
      renderStats(payload.overview);
      renderTrendChart(payload.overview.trends);
      renderProductChart(payload.overview.waitlist);
    } catch (error) {
      const grid = document.querySelector("#stats-grid");
      grid.replaceChildren(createElement("p", "inline-message", error.message));
    }
  }

  function emailCell(row, label, content) {
    const cell = document.createElement("td");
    cell.dataset.label = label;
    if (content instanceof Node) cell.append(content);
    else cell.textContent = content || "—";
    row.append(cell);
  }

  function renderEmailEvents(items) {
    const body = document.querySelector("#email-events-body");
    body.replaceChildren();
    document.querySelector("#email-events-summary").textContent =
      `${items.length} ${items.length === 1 ? "notification" : "notifications"} · most recent first`;
    if (!items.length) {
      const row = document.createElement("tr");
      const empty = createElement("td", "empty-cell", "No email events have been recorded.");
      empty.colSpan = 8;
      row.append(empty);
      body.append(row);
      return;
    }
    items.forEach((item) => {
      const row = document.createElement("tr");
      emailCell(row, "Email type", labelFor(item.event_type));
      emailCell(row, "Reference", createElement("span", "record-ref", item.reference));
      emailCell(row, "Recipient", item.recipient);
      emailCell(row, "Created", formatDateTime(item.created_at));
      emailCell(
        row,
        "Status",
        createElement("span", `status-pill status-${String(item.status).replaceAll("_", "-")}`, labelFor(item.status)),
      );
      emailCell(row, "Retries", `${item.retry_count} / 5`);
      emailCell(row, "Latest attempt", formatDateTime(item.last_attempt_at));
      const actionLabel = item.status === "pending" ? "Send" : "Retry";
      const retry = createElement("button", "record-open", item.retry_available ? actionLabel : "—");
      retry.type = "button";
      retry.disabled = !item.retry_available;
      retry.setAttribute(
        "aria-label",
        `${actionLabel} email ${item.event_type} for ${item.reference}`,
      );
      retry.addEventListener("click", async () => {
        retry.disabled = true;
        setMessage(document.querySelector("#email-events-message"), "Retrying notification…");
        let feedback = "";
        let isError = false;
        try {
          const result = await request(
            `/api/admin/email-events/${encodeURIComponent(item.id)}/retry`,
            { method: "POST", body: "{}" },
          );
          feedback = result.status === "captured"
            ? "Rendered to the local test email sink. No email was sent."
            : "The email was accepted by the configured SMTP server.";
        } catch (error) {
          feedback = error.message;
          isError = true;
        }
        await loadEmailEvents();
        setMessage(document.querySelector("#email-events-message"), feedback, isError);
      });
      emailCell(row, "Action", retry);
      body.append(row);
    });
  }

  async function loadEmailEvents() {
    setMessage(document.querySelector("#email-events-message"), "Loading notifications…");
    try {
      const payload = await request("/api/admin/email-events");
      renderEmailEvents(payload.items || []);
      setMessage(document.querySelector("#email-events-message"), "");
    } catch (error) {
      renderEmailEvents([]);
      setMessage(document.querySelector("#email-events-message"), error.message, true);
    }
  }

  document.querySelector("#email-refresh").addEventListener("click", loadEmailEvents);

  function currentConfig() {
    const isWaitlist = state.view === "waitlist";
    state.kind = isWaitlist ? "waitlist" : "enquiries";
    state.scope = {
      vehicle: "vehicle",
      shock: "shock_absorber",
      partnerships: "partnerships",
      general: "general",
    }[state.view] || "";
    return {
      title: viewTitles[state.view],
      description: isWaitlist
        ? "Manage registration details, consent and follow-up."
        : "Review submitted product and commercial enquiries.",
    };
  }

  function configureAndLoadRecords() {
    const config = currentConfig();
    document.querySelector("#records-title").textContent = config.title;
    document.querySelector("#records-description").textContent = config.description;
    document.querySelector("#category-filter-wrap").hidden = state.kind === "waitlist";
    const statusSelect = document.querySelector("#filter-status");
    const statuses = state.kind === "waitlist" ? waitlistStatuses : enquiryStatuses;
    statusSelect.replaceChildren(new Option("All statuses", ""));
    statuses.forEach((status) => statusSelect.add(new Option(labelFor(status), status)));
    document.querySelector("#filter-search").value = "";
    document.querySelector("#filter-product").value = "";
    document.querySelector("#filter-category").value = "";
    document.querySelector("#filter-status").value = "";
    document.querySelector("#filter-from").value = "";
    document.querySelector("#filter-to").value = "";
    document.querySelector("#page-size").value = "25";
    state.perPage = 25;
    loadRecords();
  }

  const filtersForm = document.querySelector("#filters-form");
  filtersForm.addEventListener("submit", (event) => {
    event.preventDefault();
    state.page = 1;
    loadRecords();
  });

  document.querySelector("#page-size").addEventListener("change", (event) => {
    state.perPage = Number(event.target.value);
    state.page = 1;
    loadRecords();
  });

  document.querySelector("#previous-page").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      loadRecords();
    }
  });
  document.querySelector("#next-page").addEventListener("click", () => {
    if (state.page < state.pages) {
      state.page += 1;
      loadRecords();
    }
  });

  function collectFilters() {
    const params = new URLSearchParams();
    const fields = new FormData(filtersForm);
    for (const key of ["q", "product", "category", "status", "date_from", "date_to"]) {
      const value = fields.get(key);
      if (value) params.set(key, value);
    }
    params.set("page", String(state.page));
    params.set("per_page", String(state.perPage));
    params.set("sort", state.sort);
    params.set("direction", state.direction);
    if (state.scope) params.set("scope", state.scope);
    return params;
  }

  function formatDate(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
  }

  function formatDateTime(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(date);
  }

  function statusClass(status) {
    return `status-${String(status || "").replaceAll("_", "-")}`;
  }

  function renderHeaders(columns) {
    const head = document.querySelector("#records-head");
    const row = document.createElement("tr");
    columns.forEach((column) => {
      const cell = document.createElement("th");
      cell.scope = "col";
      if (column.sort) {
        const button = createElement("button", "sort-button", column.label);
        button.type = "button";
        button.dataset.sort = column.sort;
        button.setAttribute("aria-label", `Sort by ${column.label}`);
        if (state.sort === column.sort) {
          button.append(document.createTextNode(state.direction === "asc" ? " ↑" : " ↓"));
        }
        cell.append(button);
        cell.setAttribute(
          "aria-sort",
          state.sort === column.sort
            ? state.direction === "asc"
              ? "ascending"
              : "descending"
            : "none",
        );
      } else {
        cell.setAttribute("aria-sort", "none");
        cell.textContent = column.label;
      }
      row.append(cell);
    });
    head.replaceChildren(row);
    head.querySelectorAll("[data-sort]").forEach((button) => {
      button.addEventListener("click", () => {
        if (state.sort === button.dataset.sort) {
          state.direction = state.direction === "asc" ? "desc" : "asc";
        } else {
          state.sort = button.dataset.sort;
          state.direction = "asc";
        }
        loadRecords();
      });
    });
  }

  function recordColumns() {
    if (state.kind === "waitlist") {
      return [
        { key: "reference", label: "Registration" },
        { key: "person", label: "Contact", sort: "full_name" },
        { key: "mobile", label: "Mobile" },
        { key: "city", label: "City", sort: "city" },
        { key: "product_interest", label: "Product", sort: "product_interest" },
        { key: "created_at", label: "Registered", sort: "created_at" },
        { key: "consent", label: "Consent" },
        { key: "status", label: "Follow-up", sort: "status" },
        { key: "action", label: "Details" },
      ];
    }
    return [
      { key: "reference", label: "Reference" },
      { key: "person", label: "Contact", sort: "full_name" },
      { key: "mobile", label: "Mobile" },
      { key: "category", label: "Category", sort: "category" },
      { key: "product_interest", label: "Product", sort: "product_interest" },
      { key: "created_at", label: "Submitted", sort: "created_at" },
      { key: "status", label: "Status", sort: "status" },
      { key: "action", label: "Details" },
    ];
  }

  function addCell(row, label, content) {
    const cell = document.createElement("td");
    cell.dataset.label = label;
    if (content instanceof Node) cell.append(content);
    else cell.textContent = content ?? "—";
    row.append(cell);
    return cell;
  }

  function renderRecords(items, pagination) {
    const columns = recordColumns();
    renderHeaders(columns);
    const body = document.querySelector("#records-body");
    body.replaceChildren();
    if (!items.length) {
      const row = document.createElement("tr");
      const empty = createElement("td", "empty-cell", "No records match these filters.");
      empty.colSpan = columns.length;
      row.append(empty);
      body.append(row);
    } else {
      items.forEach((record) => {
        const row = document.createElement("tr");
        const reference = createElement("span", "record-ref", record.reference);
        addCell(row, "Reference", reference);

        const person = document.createElement("div");
        person.append(
          createElement("span", "record-primary", record.full_name),
          createElement("span", "record-secondary", record.email),
        );
        addCell(row, "Contact", person);
        if (state.kind === "waitlist") addCell(row, "Mobile", record.mobile || "—");
        else addCell(row, "Mobile", record.mobile || "—");
        if (state.kind === "waitlist") addCell(row, "City", record.city || "—");
        else addCell(row, "Category", labelFor(record.category));
        addCell(row, "Product", labelFor(record.product_interest));
        addCell(row, "Date", formatDate(record.created_at));

        if (state.kind === "waitlist") {
          addCell(row, "Consent", record.updates_consent ? "Granted" : "Not granted");
        }
        const statusValue = state.kind === "waitlist" ? record.follow_up_status : record.admin_status;
        const status = createElement("span", `status-pill ${statusClass(statusValue)}`, labelFor(statusValue));
        addCell(row, state.kind === "waitlist" ? "Follow-up" : "Status", status);
        const open = createElement("button", "record-open", "Open");
        open.type = "button";
        open.setAttribute("aria-label", `Open details for ${record.full_name}`);
        open.addEventListener("click", () => openRecord(record.id));
        addCell(row, "Details", open);
        body.append(row);
      });
    }
    state.page = pagination.page;
    state.pages = pagination.pages;
    document.querySelector("#table-summary").textContent =
      `${pagination.total} ${pagination.total === 1 ? "record" : "records"}`;
    document.querySelector("#page-summary").textContent =
      `Page ${pagination.page} of ${pagination.pages}`;
    document.querySelector("#previous-page").disabled = pagination.page <= 1;
    document.querySelector("#next-page").disabled = pagination.page >= pagination.pages;
  }

  async function loadRecords() {
    const requestId = ++state.recordsRequestId;
    const message = document.querySelector("#records-message");
    setMessage(message, "Loading records…");
    const params = collectFilters();
    const endpoint = state.kind === "waitlist" ? "/api/admin/waitlist" : "/api/admin/enquiries";
    try {
      const payload = await request(`${endpoint}?${params.toString()}`);
      if (requestId === state.recordsRequestId) {
        renderRecords(payload.items, payload.pagination);
        setMessage(message, "");
      }
    } catch (error) {
      if (requestId === state.recordsRequestId) {
        setMessage(message, error.message, true);
        document.querySelector("#records-body").replaceChildren();
      }
    }
  }

  const exportUrl = (type, includeFilters = false) => {
    const params = new URLSearchParams({ type });
    if (includeFilters) {
      params.set("kind", state.kind);
      collectFilters().forEach((value, key) => params.set(key, value));
    }
    return `/api/admin/export?${params.toString()}`;
  };

  async function downloadExport(url, suggestedName) {
    const message = document.querySelector(
      state.view === "export" ? "#export-message" : "#records-message",
    );
    setMessage(message, "Preparing secure CSV export…");
    try {
      const response = await fetch(url, {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (response.status === 401) {
        showLogin("Your administrator session has expired. Sign in again.");
        return;
      }
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.message || "The export could not be prepared.");
      }
      const blob = await response.blob();
      const contentDisposition = response.headers.get("Content-Disposition") || "";
      const filename = contentDisposition.match(/filename="([^"]+)"/)?.[1] || suggestedName;
      const link = document.createElement("a");
      const objectUrl = URL.createObjectURL(blob);
      link.href = objectUrl;
      link.download = filename;
      link.hidden = true;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(objectUrl);
      setMessage(message, "Export downloaded.");
    } catch (error) {
      setMessage(message, error.message, true);
    }
  }

  document.querySelector("#section-export").addEventListener("click", () => {
    const type = state.kind === "waitlist" ? "waitlist" : "filtered";
    if (type === "waitlist") {
      downloadExport(exportUrl(type, true), "wren-waitlist.csv");
    } else {
      downloadExport(exportUrl("filtered", true), "wren-enquiries-filtered.csv");
    }
  });

  document.querySelectorAll(".export-action").forEach((button) => {
    button.addEventListener("click", () => {
      const type = button.dataset.export;
      downloadExport(exportUrl(type), `wren-${type}.csv`);
    });
  });

  document.querySelector("#filtered-export").addEventListener("click", () => {
    if (!state.kind) {
      changeView("waitlist");
      return;
    }
    downloadExport(exportUrl("filtered", true), `wren-${state.kind}-filtered.csv`);
  });

  function addDetailField(container, label, value, wide = false) {
    const field = createElement("div", `detail-field${wide ? " wide" : ""}`);
    field.append(createElement("span", "", label), createElement("p", "", value || "—"));
    container.append(field);
  }

  function renderDetail(record) {
    state.currentRecord = record;
    const isWaitlist = state.kind === "waitlist";
    document.querySelector("#dialog-title").textContent = record.reference;
    const fields = document.querySelector("#dialog-fields");
    fields.replaceChildren();
    const details = [
      ["Full name", record.full_name],
      ["Email address", record.email],
      ["Mobile number", record.mobile || "Not provided"],
      [isWaitlist ? "City" : "Company or organization", isWaitlist ? record.city : record.company || "Not provided"],
      ["Product of interest", labelFor(record.product_interest)],
      [isWaitlist ? "Registration date" : "Submitted", record.created_at],
    ];
    if (isWaitlist) {
      details.push(["Product updates consent", record.updates_consent ? "Granted" : "Not granted"]);
      details.push(["Registration message", record.message || "No message provided", true]);
    } else {
      details.push(["Enquiry category", labelFor(record.category)]);
      details.push(["Privacy consent", record.privacy_consent ? "Granted" : "Not granted"]);
      details.push(["Customer message", record.message, true]);
    }
    details.forEach(([label, value, wide]) => addDetailField(fields, label, value, wide));

    const notes = document.querySelector("#dialog-notes");
    notes.replaceChildren();
    if (!record.notes?.length) {
      notes.append(createElement("p", "notes-empty", "No internal notes yet."));
    } else {
      record.notes.forEach((note) => {
        const entry = createElement("p", "note-entry");
        const timestamp = new Date(note.created_at);
        const byline = `${note.admin_username} · ${Number.isNaN(timestamp.getTime()) ? note.created_at : timestamp.toLocaleString()}`;
        entry.append(createElement("small", "", byline), document.createTextNode(note.note));
        notes.append(entry);
      });
    }
    const statusSelect = document.querySelector("#record-status");
    const statuses = isWaitlist ? waitlistStatuses : enquiryStatuses;
    statusSelect.replaceChildren();
    statuses.forEach((status) => statusSelect.add(new Option(labelFor(status), status)));
    statusSelect.value = isWaitlist ? record.follow_up_status : record.admin_status;
    document.querySelector("#record-note").value = "";
    setMessage(document.querySelector("#dialog-message"), "");
  }

  async function openRecord(id) {
    state.currentRecordId = id;
    const message = document.querySelector("#dialog-message");
    setMessage(message, "Loading details…");
    dialog.showModal();
    const endpoint = state.kind === "waitlist" ? "waitlist" : "enquiries";
    try {
      const payload = await request(`/api/admin/${endpoint}/${encodeURIComponent(id)}`);
      renderDetail(payload.record);
    } catch (error) {
      setMessage(message, error.message, true);
    }
  }

  document.querySelector("#dialog-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });

  document.querySelector("#record-update-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.currentRecordId || !state.currentRecord) return;
    const form = new FormData(event.currentTarget);
    const isWaitlist = state.kind === "waitlist";
    const payload = {
      [isWaitlist ? "follow_up_status" : "status"]: form.get("status"),
    };
    const note = String(form.get("note") || "").trim();
    if (note) payload.note = note;
    const submit = event.currentTarget.querySelector("button[type=submit]");
    submit.disabled = true;
    try {
      const endpoint = isWaitlist ? "waitlist" : "enquiries";
      await request(
        `/api/admin/${endpoint}/${encodeURIComponent(state.currentRecordId)}/update`,
        { method: "POST", body: JSON.stringify(payload) },
      );
      const refreshed = await request(
        `/api/admin/${endpoint}/${encodeURIComponent(state.currentRecordId)}`,
      );
      renderDetail(refreshed.record);
      setMessage(document.querySelector("#dialog-message"), "Record updated.");
      loadRecords();
    } catch (error) {
      setMessage(document.querySelector("#dialog-message"), error.message, true);
    } finally {
      submit.disabled = false;
    }
  });

  checkSession();
})();
