/**
 * Imovexa Interactive JavaScript Helpers
 */

document.addEventListener('DOMContentLoaded', function () {
  // 1. Dynamic Listing Form Fieldsets according to Category
  const categorySelect = document.getElementById('id_category_select');
  const propertySpecsSection = document.getElementById('property-specs-section');
  const vehicleSpecsSection = document.getElementById('vehicle-specs-section');
  const landSpecsSection = document.getElementById('land-specs-section');

  function updateCategoryFieldsets() {
    if (!categorySelect) return;
    const selectedText = categorySelect.options[categorySelect.selectedIndex]?.text?.toLowerCase() || '';

    const isVehicle = selectedText.includes('vehicle') || selectedText.includes('car') || selectedText.includes('véhicule') || selectedText.includes('voiture');
    const isLand = selectedText.includes('land') || selectedText.includes('plot') || selectedText.includes('terrain') || selectedText.includes('parcelle');
    const isProperty = !isVehicle && !isLand;

    if (propertySpecsSection) propertySpecsSection.style.display = isProperty ? 'block' : 'none';
    if (vehicleSpecsSection) vehicleSpecsSection.style.display = isVehicle ? 'block' : 'none';
    if (landSpecsSection) landSpecsSection.style.display = isLand ? 'block' : 'none';
  }

  if (categorySelect) {
    categorySelect.addEventListener('change', updateCategoryFieldsets);
    updateCategoryFieldsets();
  }

  // 1b. Toggle Sale Verification Documents section when transaction type is SALE
  const listingTypeSelect = document.getElementById('id_listing_type');
  const saleDocumentsSection = document.getElementById('sale-documents-section');

  function updateSaleDocumentsSection() {
    if (!listingTypeSelect || !saleDocumentsSection) return;
    saleDocumentsSection.style.display = listingTypeSelect.value === 'SALE' ? 'block' : 'none';
  }

  if (listingTypeSelect && saleDocumentsSection) {
    listingTypeSelect.addEventListener('change', updateSaleDocumentsSection);
    updateSaleDocumentsSection();
  }

  // 2. Listing Detail Photo Gallery Thumbnail Switching
  const mainImage = document.getElementById('main-gallery-image');
  const thumbnails = document.querySelectorAll('.detail-gallery-thumb');

  thumbnails.forEach(thumb => {
    thumb.addEventListener('click', function () {
      const newSrc = this.getAttribute('data-full-img');
      if (mainImage && newSrc) {
        mainImage.src = newSrc;
        thumbnails.forEach(t => t.classList.remove('active'));
        this.classList.add('active');
      }
    });
  });

  // 3. Visit Appointment Toggle on Inquiry Form
  const requestVisitCheckbox = document.getElementById('id_request_visit');
  const visitScheduleFields = document.getElementById('visit-schedule-fields');

  if (requestVisitCheckbox && visitScheduleFields) {
    function toggleVisitFields() {
      visitScheduleFields.style.display = requestVisitCheckbox.checked ? 'block' : 'none';
    }
    requestVisitCheckbox.addEventListener('change', toggleVisitFields);
    toggleVisitFields();
  }

  // 4. Auto-dismiss alerts after 6 seconds
  const autoAlerts = document.querySelectorAll('.alert-dismissible');
  autoAlerts.forEach(alert => {
    setTimeout(() => {
      try {
        const bsAlert = new bootstrap.Alert(alert);
        bsAlert.close();
      } catch (e) {}
    }, 6000);
  });
});

/**
 * Initialize Leaflet Interactive Map for a Location
 */
function initListingMap(containerId, lat, lng, title, address) {
  if (!document.getElementById(containerId)) return;
  if (typeof L === 'undefined') return;

  const validLat = parseFloat(lat);
  const validLng = parseFloat(lng);

  if (isNaN(validLat) || isNaN(validLng)) {
    // Default fallback to Douala coordinates
    initFallbackNotice(containerId, address);
    return;
  }

  const map = L.map(containerId).setView([validLat, validLng], 15);

  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '© OpenStreetMap contributors'
  }).addTo(map);

  const marker = L.marker([validLat, validLng]).addTo(map);
  marker.bindPopup(`<b>${title}</b><br>${address}`).openPopup();
}

function initFallbackNotice(containerId, address) {
  const container = document.getElementById(containerId);
  if (container) {
    container.innerHTML = `
      <div class="d-flex flex-column align-items-center justify-content-center h-100 bg-light text-muted p-4 text-center rounded border">
        <i class="bi bi-geo-alt-fill text-danger fs-1 mb-2"></i>
        <h6 class="mb-1">Approximate Location Area</h6>
        <p class="mb-2 text-dark font-weight-bold">${address || 'Location registered'}</p>
        <small class="text-secondary">Exact map coordinates have not been pinned by the coordinator.</small>
      </div>
    `;
  }
}
