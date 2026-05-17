// Gastronomic Scout — frontend

let map;
let markers = [];

// ── Map ───────────────────────────────────────────────────────────────────────
function initMap() {
    map = L.map('map').setView([55.7558, 37.6173], 12);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
        maxZoom: 19,
    }).addTo(map);
}

function clearMarkers() {
    markers.forEach(m => map.removeLayer(m));
    markers = [];
}

function addMarker(r) {
    const lat = r.latitude  || 55.7558;
    const lon = r.longitude || 37.6173;
    const callHtml = r.phone
        ? `<br><a href="tel:${r.phone}" style="color:#60e090;font-size:12px;">📞 ${r.phone}</a>`
        : '';
    const m = L.marker([lat, lon]).addTo(map).bindPopup(
        `<strong>${r.name}</strong><br>` +
        `${r.cuisine || ''}<br>` +
        `⭐ ${r.rating || '—'} &nbsp;|&nbsp; ${r.price_range || ''}<br>` +
        `📍 ${r.address || ''}` +
        callHtml
    );
    m.on('click', () => highlightCard(r.id));
    markers.push(m);
}

function fitMap() {
    if (markers.length) map.fitBounds(L.featureGroup(markers).getBounds().pad(0.15));
}

// ── Cards ─────────────────────────────────────────────────────────────────────
function buildCard(r) {
    const tags = (r.tags || []).slice(0, 5).map(t => `<span class="tag">${t}</span>`).join('');
    const moods = (r.moods || []).map(m => `<span class="mood-badge">${m}</span>`).join('');
    const call = r.phone
        ? `<a href="tel:${r.phone}" class="call-btn" onclick="event.stopPropagation()">📞 ${r.phone}</a>`
        : '';
    const site = r.website
        ? `<a href="${r.website}" target="_blank" rel="noopener" class="website-btn"
              onclick="event.stopPropagation()">🌐 Сайт</a>`
        : '';
    return `
        <div class="restaurant-card" id="card-${r.id}"
             onclick="focusMarker(${r.latitude},${r.longitude})">
            <div class="card-header">
                <h3 class="card-title">${r.name}</h3>
                <span class="card-rating">⭐ ${r.rating || '—'}</span>
            </div>
            <div class="card-meta">
                <span class="card-cuisine">${r.cuisine || ''}</span>
                <span class="card-price">${r.price_range || ''}</span>
            </div>
            <p class="card-atmosphere">${r.atmosphere || ''}</p>
            <p class="card-description">${r.description || ''}</p>
            <p class="card-address">📍 ${r.address || ''}</p>
            ${tags ? `<div class="card-tags">${tags}</div>` : ''}
            ${moods ? `<div class="card-moods">${moods}</div>` : ''}
            ${(call || site) ? `<div class="card-actions">${call}${site}</div>` : ''}
        </div>`;
}

function renderCards(list) {
    const el = document.getElementById('results-container');
    el.innerHTML = list.length
        ? list.map(buildCard).join('')
        : '<p class="no-results">Ничего не найдено. Попробуйте другое настроение 🤔</p>';
}

function highlightCard(id) {
    document.querySelectorAll('.restaurant-card').forEach(c => c.classList.remove('active'));
    const card = document.getElementById(`card-${id}`);
    if (card) {
        card.classList.add('active');
        card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
}

function focusMarker(lat, lon) { map.setView([lat, lon], 16); }

// ── API ───────────────────────────────────────────────────────────────────────
function setLoading(v) {
    document.getElementById('loading').style.display = v ? 'block' : 'none';
}
function setCount(n) {
    const el = document.getElementById('result-count');
    if (el) el.textContent = n !== null ? `Найдено: ${n}` : '';
}

async function fetchAndRender(url, opts = {}) {
    setLoading(true);
    clearMarkers();
    try {
        const res  = await fetch(url, opts);
        const data = await res.json();
        if (!res.ok || !data.success) {
            document.getElementById('results-container').innerHTML =
                `<p class="error-msg">⚠️ ${data.error || 'Ошибка'}</p>`;
            return;
        }
        renderCards(data.results);
        data.results.forEach(addMarker);
        fitMap();
        setCount(data.count);
    } catch {
        document.getElementById('results-container').innerHTML =
            '<p class="error-msg">⚠️ Ошибка соединения с сервером</p>';
    } finally {
        setLoading(false);
    }
}

function searchRestaurants(mood) {
    fetchAndRender('/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mood }),
    });
}

function loadAll() {
    fetchAndRender('/restaurants');
}

// ── Chips ─────────────────────────────────────────────────────────────────────
async function loadChips() {
    try {
        const data = await (await fetch('/mood-suggestions')).json();
        const el   = document.getElementById('mood-chips');
        el.innerHTML = (data.suggestions || [])
            .map(s => `<button class="mood-chip" onclick="useMood('${s}')">${s}</button>`)
            .join('');
    } catch { /* тихо */ }
}

function useMood(mood) {
    const inp = document.getElementById('mood-input');
    if (inp) inp.value = mood;
    searchRestaurants(mood);
}

// ── Boot ──────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
    initMap();
    loadChips();
    loadAll();

    document.getElementById('search-form').addEventListener('submit', e => {
        e.preventDefault();
        const mood = (document.getElementById('mood-input')?.value || '').trim();
        if (mood) searchRestaurants(mood);
    });
});
