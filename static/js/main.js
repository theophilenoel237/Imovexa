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
function initListingMap(containerId, lat, lng, title, address, isApproximate) {
  const container = document.getElementById(containerId);
  if (!container) return;
  if (typeof L === 'undefined') {
    initFallbackNotice(containerId, address);
    return;
  }

  const parsedLat = parseFloat(String(lat || '').replace(',', '.'));
  const parsedLng = parseFloat(String(lng || '').replace(',', '.'));

  const validLat = isNaN(parsedLat) ? 4.0511 : parsedLat;
  const validLng = isNaN(parsedLng) ? 9.7679 : parsedLng;
  const approx = Boolean(isApproximate) || isNaN(parsedLat) || isNaN(parsedLng);

  const map = L.map(containerId, {
    scrollWheelZoom: false
  }).setView([validLat, validLng], approx ? 13 : 15);

  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; OpenStreetMap contributors'
  }).addTo(map);

  const marker = L.marker([validLat, validLng]).addTo(map);
  const popup = document.createElement('div');
  const popupTitle = document.createElement('strong');
  popupTitle.textContent = title || '';
  popup.appendChild(popupTitle);
  popup.appendChild(document.createElement('br'));
  popup.appendChild(document.createTextNode(address || ''));
  if (approx) {
    const note = document.createElement('small');
    note.className = 'text-muted';
    note.textContent = ' (Approximate area)';
    popup.appendChild(document.createElement('br'));
    popup.appendChild(note);
  }
  marker.bindPopup(popup).openPopup();

  // Ensure proper tile rendering across desktop, tablet, and mobile viewports
  setTimeout(function () {
    map.invalidateSize();
  }, 250);
  window.addEventListener('resize', function () {
    map.invalidateSize();
  });
}

function initFallbackNotice(containerId, address) {
  const container = document.getElementById(containerId);
  if (container) {
    const notice = document.createElement('div');
    notice.className = 'd-flex flex-column align-items-center justify-content-center h-100 bg-light text-muted p-4 text-center rounded border';

    const icon = document.createElement('i');
    icon.className = 'bi bi-geo-alt-fill text-danger fs-1 mb-2';
    notice.appendChild(icon);

    const heading = document.createElement('h6');
    heading.className = 'mb-1';
    heading.textContent = 'Approximate Location Area';
    notice.appendChild(heading);

    const location = document.createElement('p');
    location.className = 'mb-2 text-dark font-weight-bold';
    location.textContent = address || 'Location registered';
    notice.appendChild(location);

    const note = document.createElement('small');
    note.className = 'text-secondary';
    note.textContent = 'Exact map coordinates have not been pinned by the coordinator.';
    notice.appendChild(note);

    container.replaceChildren(notice);
  }
}
