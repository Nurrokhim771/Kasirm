const state = {
  products: [],
  cart: new Map(),
  editingProductId: null,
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
    throw new Error(data.error || "Permintaan gagal.");
  }
  return data;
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
  byId("receipt-title").textContent = `Transaksi #${sale.id}`;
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
    showMessage(`Transaksi #${sale.id} berhasil. Total ${formatCurrency(sale.total)}.`);
    showReceipt(sale);
    await Promise.all([loadProducts(), loadSales()]);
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
    table.innerHTML = '<tr><td colspan="5" class="empty-state">Belum ada transaksi.</td></tr>';
    return;
  }
  table.innerHTML = sales
    .map(
      (sale) => `
        <tr>
          <td>#${sale.id}</td>
          <td>${formatDateTime(sale.created_at)}</td>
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
  const sales = await api("/api/sales");
  renderSales(sales);
}

async function loadReport() {
  const day = byId("report-date").value || localDateString();
  const report = await api(`/api/report?date=${encodeURIComponent(day)}`);
  byId("report-total").textContent = formatCurrency(report.total_sales);
  byId("report-count").textContent = report.transaction_count;
  const table = byId("report-products");
  if (!report.top_products.length) {
    table.innerHTML = '<tr><td colspan="3" class="empty-state">Belum ada penjualan pada tanggal ini.</td></tr>';
    return;
  }
  table.innerHTML = report.top_products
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

function switchTab(tab) {
  document.querySelectorAll(".tab").forEach((button) => {
    button.classList.toggle("active", button.dataset.tab === tab);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    const active = panel.id === `tab-${tab}`;
    panel.hidden = !active;
    panel.classList.toggle("active", active);
  });
  const loader = {
    products: loadProducts,
    sales: loadSales,
    reports: loadReport,
  }[tab];
  if (loader) {
    loader().catch((error) => showMessage(error.message, true));
  }
}

async function initialize() {
  byId("report-date").value = localDateString();
  renderCart();
  try {
    await Promise.all([loadProducts(), loadSales(), loadReport()]);
  } catch (error) {
    showMessage(error.message, true);
  }
}

document.querySelectorAll(".tab").forEach((button) => {
  button.addEventListener("click", () => switchTab(button.dataset.tab));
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

byId("report-date").addEventListener("change", () => {
  loadReport().catch((error) => showMessage(error.message, true));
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
