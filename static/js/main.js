// ─── Mobile Nav ───────────────────────────────────────────
const menuToggle = document.getElementById('menuToggle');
const mobileNav = document.getElementById('mobileNav');
if (menuToggle && mobileNav) {
  menuToggle.addEventListener('click', () => mobileNav.classList.toggle('open'));
}

// ─── Mobile Filter Toggle ─────────────────────────────────
const filterToggle = document.getElementById('filterToggle');
const sidebar = document.getElementById('shopSidebar');
if (filterToggle && sidebar) {
  filterToggle.addEventListener('click', () => sidebar.classList.toggle('open'));
}

// ─── Toast Notifications ─────────────────────────────────
function showToast(msg, duration = 2500) {
  let container = document.getElementById('toastContainer');
  if (!container) {
    container = document.createElement('div');
    container.id = 'toastContainer';
    container.className = 'toast-container';
    document.body.appendChild(container);
  }
  const toast = document.createElement('div');
  toast.className = 'toast';
  toast.textContent = msg;
  container.appendChild(toast);
  requestAnimationFrame(() => { requestAnimationFrame(() => toast.classList.add('show')); });
  setTimeout(() => {
    toast.classList.remove('show');
    setTimeout(() => toast.remove(), 300);
  }, duration);
}

// ─── Add to Cart ──────────────────────────────────────────
function addToCart(productId, productName) {
  fetch('/api/cart/add/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') },
    body: JSON.stringify({ id: productId }),
  })
  .then(r => r.json())
  .then(data => {
    if (data.success) {
      showToast(`✓ ${data.product_name} added to cart`);
      updateCartBadge(data.total_items);
    }
  });
}

function updateCartBadge(count) {
  const badge = document.getElementById('cartBadge');
  if (!badge) return;
  if (count > 0) {
    badge.textContent = count;
    badge.style.display = 'flex';
  } else {
    badge.style.display = 'none';
  }
}

// ─── Cart Page Controls ───────────────────────────────────
function updateQty(productId, qty) {
  fetch('/api/cart/update/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') },
    body: JSON.stringify({ id: productId, quantity: qty }),
  }).then(() => location.reload());
}

function removeFromCart(productId) {
  fetch('/api/cart/remove/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') },
    body: JSON.stringify({ id: productId }),
  }).then(() => location.reload());
}

// ─── Utility ──────────────────────────────────────────────
function getCookie(name) {
  let v = document.cookie.match('(^|;) ?' + name + '=([^;]*)(;|$)');
  return v ? v[2] : null;
}
