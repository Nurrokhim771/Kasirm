const state = {
  user: null,
  products: [],
  cart: new Map(),
  editingProductId: null,
  currentSaleId: null,
  printerSettings: {
    enabled: false,
    mac_address: "",
    channel: 1,
  },
};

const currencyFormatter = new Intl.NumberFormat("id-ID", {
  style: "currency",
  currency: "IDR",
  minimumFractionDigits: 0,
});

const dateFormatter = new Intl.DateTimeFormat("id-ID", {
  dateStyle: "medium",
  timeStyle: "short",
});

const dayFormatter = new Intl.DateTimeFormat("id-ID", {
  dateStyle: "medium",
});

function byId(id) {
  return document.getElementById(id);
}

function escapeHtml(value) {
  const entities = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  };
  return String(value).replace(/[&<>"']/g, (character) => entities[character]);
}

function formatCurrency(value) {
  return currencyFormatter.format(value);
}

function formatDateTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return dateFormatter.format(date);
}

function formatDay(value) {
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return dayFormatter.format(date);
}

function localDateString() {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
}

function showMessage(text, isError = false) {
  const message = byId("message");
  message.textContent = text;
  message.classList.toggle("error", isError);
  message.hidden = false;
  clearTimeout(showMessage.timer);
  showMessage.timer = setTimeout(() => {
    message.hidden = true;
  }, 5000);
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) {
    if (response.status === 401 && !url.startsWith("/api/auth/")) {
      showLogin();
    }
    throw new Error(data.error || "Permintaan gagal.");
  }
  return data;
}

function showLogin() {
  state.user = null;
  state.cart.clear();
  if (byId("receipt-dialog").open) {
    byId("receipt-dialog").close();
  }
  byId("app-shell").hidden = true;
  byId("login-screen").hidden = false;
  byId("login-password").value = "";
  byId("login-error").hidden = true;
  renderCart();
}

async function showApp(user) {
  state.user = user;
  byId("login-screen").hidden = true;
  byId("app-shell").hidden = false;
  byId("current-user").textContent = `${user.username} · ${user.role}`;
  document.querySelectorAll("[data-admin]").forEach((element) => {
    element.hidden = user.role !== "admin";
  });
  ["printer-mac", "printer-channel", "printer-enabled"].forEach((id) => {
    byId(id).disabled = user.role !== "admin";
  });
  byId("save-printer").hidden = user.role !== "admin";
  switchTab("pos");
  const loaders = [loadPrinterSettings(), loadProducts()];
  if (user.role === "admin") {
    loaders.push(loadSales(), loadReport());
  }
  try {
    await Promise.all(loaders);
  } catch (error) {
    showMessage(error.message, true);
  }
}

function renderProductGrid() {
  const grid = byId("product-grid");
  if (!state.products.length) {
    grid.innerHTML = '<p class="empty-state">Produk tidak ditemukan.</p>';
    return;
  }
  grid.innerHTML = state.products
    .map(
      (product) => `
        <article class="product-card">
          <h3>${escapeHtml(product.name)}</h3>
          <span class="product-price">${formatCurrency(product.price)}</span>
          <span class="product-stock ${product.stock <= 5 ? "low" : ""}">Stok: ${product.stock}</span>
          <button class="button secondary small add-to-cart" type="button" data-id="${product.id}" ${product.stock === 0 ? "disabled" : ""}>
            ${product.stock === 0 ? "Stok habis" : "Tambah"}
          </button>
        </article>
      `,
    )
    .join("");
}

function renderProductTable() {
  const table = byId("product-table");
  byId("product-count").textContent = `${state.products.length} produk`;
  if (!state.products.length) {
    table.innerHTML = '<tr><td colspan="4" class="empty-state">Belum ada produk.</td></tr>';
    return;
  }
  table.innerHTML = state.products
    .map(
      (product) => `
        <tr>
          <td><strong>${escapeHtml(product.name)}</strong></td>
          <td>${formatCurrency(product.price)}</td>
          <td>${product.stock}</td>
          <td>
            <button class="button secondary small edit-product" type="button" data-id="${product.id}">Edit</button>
          </td>
        </tr>
      `,
    )
    .join("");
}

async function loadProducts() {
  if (!state.user) {
    return;
  }
  const search = byId("product-search").value.trim();
  state.products = await api(`/api/products?search=${encodeURIComponent(search)}`);
  renderProductGrid();
  renderProductTable();
}

function renderCart() {
  const items = Array.from(state.cart.values());
  const itemCount = items.reduce((sum, item) => sum + item.quantity, 0);
  const total = items.reduce((sum, item) => sum + item.product.price * item.quantity, 0);
  byId("cart-count").textContent = `${itemCount} item`;
  byId("cart-total").textContent = formatCurrency(total);
  byId("checkout").disabled = items.length === 0;
  byId("clear-cart").disabled = items.length === 0;

  if (!items.length) {
    byId("cart-items").innerHTML = '<p class="empty-state">Keranjang masih kosong.</p>';
    return;
  }

  byId("cart-items").innerHTML = items
    .map(
      ({ product, quantity }) => `
        <div class="cart-item">
          <div>
            <div class="cart-item-name">${escapeHtml(product.name)}</div>
            <div class="cart-item-price">${formatCurrency(product.price)} / item</div>
            <div class="quantity-control">
              <button type="button" data-action="decrease" data-id="${product.id}" aria-label="Kurangi ${escapeHtml(product.name)}">−</button>
              <span>${quantity}</span>
              <button type="button" data-action="increase" data-id="${product.id}" aria-label="Tambah ${escapeHtml(product.name)}">+</button>
            </div>
          </div>
          <div>
            <div class="cart-item-subtotal">${formatCurrency(product.price * quantity)}</div>
            <button class="remove-item" type="button" data-action="remove" data-id="${product.id}">Hapus</button>
          </div>
        </div>
      `,
    )
    .join("");
}

function addToCart(productId) {
  const product = state.products.find((item) => item.id === productId);
  if (!product) {
    return;
  }
  const existing = state.cart.get(productId);
  const quantity = (existing ? existing.quantity : 0) + 1;
  if (quantity > product.stock) {
    showMessage(`Stok ${product.name} tidak mencukupi.`, true);
    return;
  }
  state.cart.set(productId, { product, quantity });
  renderCart();
}

function changeQuantity(productId, difference) {
  const item = state.cart.get(productId);
  if (!item) {
    return;
  }
  const product = state.products.find((entry) => entry.id === productId) || item.product;
  const quantity = item.quantity + difference;
  if (quantity <= 0) {
    state.cart.delete(productId);
  } else if (quantity > product.stock) {
    showMessage(`Stok ${product.name} tidak mencukupi.`, true);
    return;
  } else {
    state.cart.set(productId, { product, quantity });
  }
  renderCart();
}

function showReceipt(sale) {
  state.currentSaleId = sale.id;
  byId("receipt-title").textContent = `Transaksi #${sale.id}`;
  byId("print-receipt").hidden = !state.printerSettings.enabled;
  const items = sale.items
    .map(
      (item) => `
        <tr>
          <td>
            <strong>${escapeHtml(item.product_name)}</strong>
            <small>${formatCurrency(item.unit_price)} / item</small>
          </td>
          <td>${item.quantity}</td>
          <td>${formatCurrency(item.subtotal)}</td>
        </tr>
      `,
    )
    .join("");
  byId("receipt-content").innerHTML = `
    <p class="receipt-meta">${formatDateTime(sale.created_at)}</p>
    <div class="table-wrapper">
      <table>
        <thead>
          <tr>
            <th>Produk</th>
            <th>Jumlah</th>
            <th>Subtotal</th>
          </tr>
        </thead>
        <tbody>${items}</tbody>
      </table>
    </div>
    <div class="receipt-total">
      <span>Total</span>
      <strong>${formatCurrency(sale.total)}</strong>
    </div>
  `;
  const dialog = byId("receipt-dialog");
  if (!dialog.open) {
    dialog.showModal();
  }
}

async function printSale(saleId) {
  try {
    await api("/api/printer/print", {
      method: "POST",
      body: JSON.stringify({ sale_id: saleId }),
    });
    showMessage("Struk berhasil dikirim ke printer.");
  } catch (error) {
    showMessage(`Transaksi tersimpan, tetapi struk belum tercetak: ${error.message}`, true);
  }
}

async function checkout() {
  const button = byId("checkout");
  const items = Array.from(state.cart.entries()).map(([productId, item]) => ({
    product_id: productId,
    quantity: item.quantity,
  }));
  button.disabled = true;
  button.textContent = "Memproses...";
  try {
    const sale = await api("/api/sales", {
      method: "POST",
      body: JSON.stringify({ items }),
    });
    state.cart.clear();
    renderCart();
    showReceipt(sale);
    showMessage(`Transaksi #${sale.id} berhasil. Total ${formatCurrency(sale.total)}.`);
    const loaders = [loadProducts()];
    if (state.user.role === "admin") {
      loaders.push(loadSales(), loadReport());
    }
    await Promise.allSettled(loaders);
    if (state.printerSettings.enabled) {
      await printSale(sale.id);
    }
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    button.disabled = state.cart.size === 0;
    button.textContent = "Bayar";
  }
}

function resetProductForm() {
  byId("product-form").reset();
  byId("product-id").value = "";
  state.editingProductId = null;
  byId("product-form-title").textContent = "Tambah produk";
  byId("save-product").textContent = "Simpan produk";
  byId("cancel-edit").hidden = true;
}

function editProduct(productId) {
  const product = state.products.find((item) => item.id === productId);
  if (!product) {
    return;
  }
  state.editingProductId = product.id;
  byId("product-id").value = product.id;
  byId("product-name").value = product.name;
  byId("product-price").value = product.price;
  byId("product-stock").value = product.stock;
  byId("product-form-title").textContent = "Edit produk";
  byId("save-product").textContent = "Simpan perubahan";
  byId("cancel-edit").hidden = false;
  byId("product-name").focus();
  byId("product-form").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function saveProduct(event) {
  event.preventDefault();
  const button = byId("save-product");
  const productId = state.editingProductId;
  const payload = {
    name: byId("product-name").value.trim(),
    price: Number(byId("product-price").value),
    stock: Number(byId("product-stock").value),
  };
  button.disabled = true;
  try {
    if (productId) {
      await api(`/api/products/${productId}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
    } else {
      await api("/api/products", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    }
    resetProductForm();
    showMessage(productId ? "Produk berhasil diperbarui." : "Produk berhasil ditambahkan.");
    await loadProducts();
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function renderSales(sales) {
  const table = byId("sales-table");
  if (!sales.length) {
    table.innerHTML = '<tr><td colspan="6" class="empty-state">Belum ada transaksi.</td></tr>';
    return;
  }
  table.innerHTML = sales
    .map(
      (sale) => `
        <tr>
          <td>#${sale.id}</td>
          <td>${formatDateTime(sale.created_at)}</td>
          <td>${escapeHtml(sale.cashier_name || "—")}</td>
          <td>${sale.item_count} item</td>
          <td><strong>${formatCurrency(sale.total)}</strong></td>
          <td>
            <button class="button secondary small view-sale" type="button" data-id="${sale.id}">Detail</button>
          </td>
        </tr>
      `,
    )
    .join("");
}

async function loadSales() {
  if (!state.user || state.user.role !== "admin") {
    return;
  }
  const sales = await api("/api/sales");
  renderSales(sales);
}

async function loadReport() {
  if (!state.user || state.user.role !== "admin") {
    return;
  }
  const month = byId("report-month").value || localDateString().slice(0, 7);
  const report = await api(`/api/report?month=${encodeURIComponent(month)}`);
  byId("report-total").textContent = formatCurrency(report.total_sales);
  byId("report-count").textContent = report.transaction_count;

  const dailyTable = byId("report-daily");
  if (!report.daily_sales.length) {
    dailyTable.innerHTML = '<tr><td colspan="3" class="empty-state">Belum ada penjualan pada bulan ini.</td></tr>';
  } else {
    dailyTable.innerHTML = report.daily_sales
      .map(
        (day) => `
          <tr>
            <td>${formatDay(day.day)}</td>
            <td>${day.transaction_count}</td>
            <td><strong>${formatCurrency(day.total_sales)}</strong></td>
          </tr>
        `,
      )
      .join("");
  }

  const productTable = byId("report-products");
  if (!report.top_products.length) {
    productTable.innerHTML = '<tr><td colspan="3" class="empty-state">Belum ada produk terlaris.</td></tr>';
    return;
  }
  productTable.innerHTML = report.top_products
    .map(
      (product) => `
        <tr>
          <td>${escapeHtml(product.product_name)}</td>
          <td>${product.quantity}</td>
          <td><strong>${formatCurrency(product.total)}</strong></td>
        </tr>
      `,
    )
    .join("");
}

async function loadPrinterSettings() {
  if (!state.user) {
    return;
  }
  state.printerSettings = await api("/api/printer/settings");
  byId("printer-mac").value = state.printerSettings.mac_address;
  byId("printer-channel").value = state.printerSettings.channel;
  byId("printer-enabled").checked = state.printerSettings.enabled;
  byId("printer-status").textContent = state.printerSettings.enabled
    ? "Printer aktif dan siap digunakan."
    : "Printer belum diaktifkan.";
  byId("print-receipt").hidden = !state.printerSettings.enabled;
}

async function savePrinterSettings(event) {
  event.preventDefault();
  if (!state.user || state.user.role !== "admin") {
    return;
  }
  const button = byId("save-printer");
  button.disabled = true;
  try {
    await api("/api/printer/settings", {
      method: "PUT",
      body: JSON.stringify({
        mac_address: byId("printer-mac").value,
        channel: Number(byId("printer-channel").value),
        enabled: byId("printer-enabled").checked,
      }),
    });
    showMessage("Pengaturan printer berhasil disimpan.");
    await loadPrinterSettings();
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    button.disabled = false;
  }
}

async function testPrinter() {
  const button = byId("test-printer");
  button.disabled = true;
  try {
    await api("/api/printer/test", { method: "POST" });
    showMessage("Tes printer berhasil dikirim.");
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function switchTab(tab) {
  const selectedButton = document.querySelector(`.tab[data-tab="${tab}"]`);
  if (!selectedButton || selectedButton.hidden) {
    tab = "pos";
  }
  document.querySelectorAll(".tab").forEach((button) => {
    button.classList.toggle("active", button.dataset.tab === tab);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    const active = panel.id === `tab-${tab}`;
    panel.hidden = !active;
    panel.classList.toggle("active", active);
  });
  const loaders = {
    products: loadProducts,
    sales: loadSales,
    reports: loadReport,
    printer: loadPrinterSettings,
  };
  if (loaders[tab] && (tab === "printer" || (state.user && state.user.role === "admin"))) {
    loaders[tab]().catch((error) => showMessage(error.message, true));
  }
}

async function initialize() {
  byId("report-month").value = localDateString().slice(0, 7);
  renderCart();
  try {
    const data = await api("/api/auth/me");
    if (data.user) {
      await showApp(data.user);
    } else {
      showLogin();
    }
  } catch {
    showLogin();
  }
}

document.querySelectorAll(".tab").forEach((button) => {
  button.addEventListener("click", () => switchTab(button.dataset.tab));
});

byId("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = byId("login-button");
  button.disabled = true;
  byId("login-error").hidden = true;
  try {
    const data = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({
        username: byId("login-username").value,
        password: byId("login-password").value,
      }),
    });
    await showApp(data.user);
  } catch (error) {
    byId("login-error").textContent = error.message;
    byId("login-error").hidden = false;
  } finally {
    button.disabled = false;
  }
});

byId("logout").addEventListener("click", async () => {
  try {
    await api("/api/auth/logout", { method: "POST" });
    showLogin();
  } catch (error) {
    showMessage(error.message, true);
  }
});

let searchTimer;
byId("product-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    loadProducts().catch((error) => showMessage(error.message, true));
  }, 250);
});

byId("product-grid").addEventListener("click", (event) => {
  const button = event.target.closest(".add-to-cart");
  if (button) {
    addToCart(Number(button.dataset.id));
  }
});

byId("product-table").addEventListener("click", (event) => {
  const button = event.target.closest(".edit-product");
  if (button) {
    editProduct(Number(button.dataset.id));
  }
});

byId("cart-items").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) {
    return;
  }
  const productId = Number(button.dataset.id);
  if (button.dataset.action === "increase") {
    changeQuantity(productId, 1);
  } else if (button.dataset.action === "decrease") {
    changeQuantity(productId, -1);
  } else if (button.dataset.action === "remove") {
    state.cart.delete(productId);
    renderCart();
  }
});

byId("clear-cart").addEventListener("click", () => {
  state.cart.clear();
  renderCart();
});

byId("checkout").addEventListener("click", checkout);
byId("product-form").addEventListener("submit", saveProduct);
byId("cancel-edit").addEventListener("click", resetProductForm);
byId("refresh-sales").addEventListener("click", () => {
  loadSales().catch((error) => showMessage(error.message, true));
});

byId("sales-table").addEventListener("click", async (event) => {
  const button = event.target.closest(".view-sale");
  if (!button) {
    return;
  }
  try {
    const sale = await api(`/api/sales/${Number(button.dataset.id)}`);
    showReceipt(sale);
  } catch (error) {
    showMessage(error.message, true);
  }
});

byId("report-month").addEventListener("change", () => {
  loadReport().catch((error) => showMessage(error.message, true));
});

byId("printer-form").addEventListener("submit", savePrinterSettings);
byId("test-printer").addEventListener("click", testPrinter);
byId("print-receipt").addEventListener("click", () => {
  if (state.currentSaleId) {
    printSale(state.currentSaleId);
  }
});

byId("close-receipt").addEventListener("click", () => {
  byId("receipt-dialog").close();
});

byId("receipt-dialog").addEventListener("click", (event) => {
  if (event.target === byId("receipt-dialog")) {
    byId("receipt-dialog").close();
  }
});

initialize();
