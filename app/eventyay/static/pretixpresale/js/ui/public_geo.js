const DEFAULT_TILES = "https://a.tile.openstreetmap.org/{z}/{x}/{y}.png";
const DEFAULT_ATTRIB =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const DEFAULT_ZOOM = 15;
const NULL_ISLAND_EPSILON = 1e-6;
const COPY_FEEDBACK_DURATION_MS = 2000;

const maps = [];
const copyResetTimers = new WeakMap();

function parseCoordinate(value) {
  if (value === undefined || value === null || value === "") {
    return null;
  }
  const coordinate = Number.parseFloat(String(value).replace(",", "."));
  if (!Number.isFinite(coordinate)) {
    return null;
  }
  return coordinate;
}

function isValidCoordinatePair(lat, lon) {
  if (lat === null || lon === null) {
    return false;
  }
  if (lat < -90 || lat > 90 || lon < -180 || lon > 180) {
    return false;
  }
  if (Math.abs(lat) < NULL_ISLAND_EPSILON && Math.abs(lon) < NULL_ISLAND_EPSILON) {
    return false;
  }
  return true;
}

function isSafeHttpUrl(rawUrl) {
  if (!rawUrl) {
    return false;
  }
  try {
    const parsed = new URL(rawUrl, window.location.origin);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch (error) {
    console.warn("Ignoring invalid venue map URL:", error);
    return false;
  }
}

function buildMarkerPopup(grp) {
  const address = (grp.dataset.address || "").trim();
  const osmUrl = (grp.dataset.osmUrl || "").trim();
  const osmLabel = (grp.dataset.osmLabel || "Open in OpenStreetMap").trim();

  if (!address && !isSafeHttpUrl(osmUrl)) {
    return null;
  }

  const popup = document.createElement("div");
  popup.className = "venue-map-popup";

  if (address) {
    const addressEl = document.createElement("div");
    addressEl.className = "venue-map-popup-address";
    addressEl.textContent = address;
    popup.appendChild(addressEl);
  }

  if (isSafeHttpUrl(osmUrl)) {
    const link = document.createElement("a");
    link.href = osmUrl;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = osmLabel;
    popup.appendChild(link);
  }

  return popup;
}

function attachMapInteractionFade(stage, target, map) {
  if (!stage) {
    return;
  }
  let isPressing = false;
  let isDragging = false;
  let isZooming = false;

  const syncInteractingState = () => {
    stage.classList.toggle("is-map-interacting", isPressing || isDragging || isZooming);
  };

  const stopPress = () => {
    if (!isPressing) {
      return;
    }
    isPressing = false;
    syncInteractingState();
  };

  target.addEventListener("pointerdown", () => {
    isPressing = true;
    syncInteractingState();
  });
  window.addEventListener("pointerup", stopPress);
  window.addEventListener("pointercancel", stopPress);

  map.on("dragstart", () => {
    isDragging = true;
    syncInteractingState();
  });
  map.on("dragend", () => {
    isDragging = false;
    syncInteractingState();
  });
  map.on("zoomstart", () => {
    isZooming = true;
    syncInteractingState();
  });
  map.on("zoomend", () => {
    isZooming = false;
    syncInteractingState();
  });
}

function initMap(grp) {
  const lat = parseCoordinate(grp.dataset.lat);
  const lon = parseCoordinate(grp.dataset.lon);

  if (!isValidCoordinatePair(lat, lon)) return;

  const rawTiles = grp.dataset.tiles ?? "";
  const tiles = rawTiles.includes("{z}") ? rawTiles : DEFAULT_TILES;
  const attrib = grp.dataset.attrib || DEFAULT_ATTRIB;

  let target = grp.querySelector(".public-geodata-map");
  if (!target) {
    target = document.createElement("div");
    target.className = "public-geodata-map";
    grp.appendChild(target);
  }

  const map = L.map(target).setView([lat, lon], DEFAULT_ZOOM);

  L.tileLayer(tiles, {
    attribution: attrib,
    maxZoom: 18,
  }).addTo(map);

  const addressLabel = (grp.dataset.address || "").trim();
  const markerOptions = {};
  if (addressLabel) {
    markerOptions.title = addressLabel;
    markerOptions.alt = addressLabel;
  }
  if (grp.dataset.icon) {
    markerOptions.icon = L.icon({
      iconUrl: grp.dataset.icon,
      shadowUrl: grp.dataset.shadow,
      iconSize: [25, 41],
      iconAnchor: [12, 41],
      popupAnchor: [1, -34],
      tooltipAnchor: [16, -28],
      shadowSize: [41, 41],
    });
  }

  const marker = L.marker([lat, lon], markerOptions).addTo(map);
  const popup = buildMarkerPopup(grp);
  if (popup) {
    marker.bindPopup(popup);
  }

  attachMapInteractionFade(grp.closest(".venue-map-stage"), target, map);

  requestAnimationFrame(() => map.invalidateSize());
  maps.push(map);
}

/**
 * @throws {Error} when clipboard access fails in both modern and fallback paths
 */
async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }

  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  textarea.style.pointerEvents = "none";
  document.body.appendChild(textarea);
  textarea.select();
  const copied = document.execCommand("copy");
  document.body.removeChild(textarea);
  if (!copied) {
    throw new Error("Fallback copy command failed");
  }
}

function showCopyConfirmation(button, statusEl, copiedLabel) {
  const existingTimer = copyResetTimers.get(button);
  if (existingTimer) {
    clearTimeout(existingTimer);
  }

  const icon = button.querySelector(".fa");
  if (icon) {
    icon.classList.remove("fa-copy");
    icon.classList.add("fa-check");
  }
  button.classList.add("is-copied");
  if (statusEl) {
    statusEl.textContent = copiedLabel;
  }

  const resetTimer = setTimeout(() => {
    if (icon) {
      icon.classList.remove("fa-check");
      icon.classList.add("fa-copy");
    }
    button.classList.remove("is-copied");
    if (statusEl) {
      statusEl.textContent = "";
    }
    copyResetTimers.delete(button);
  }, COPY_FEEDBACK_DURATION_MS);

  copyResetTimers.set(button, resetTimer);
}

function initCopyButtons() {
  document.querySelectorAll(".venue-copy-btn").forEach((button) => {
    if (button.dataset.copyBound === "true") {
      return;
    }
    button.dataset.copyBound = "true";

    button.addEventListener("click", async () => {
      const text = button.dataset.copyText || "";
      if (!text) {
        return;
      }
      const copiedLabel = button.dataset.copiedLabel || "Address copied";
      const statusEl = button.parentElement ? button.parentElement.querySelector(".venue-copy-status") : null;
      try {
        await copyText(text);
        showCopyConfirmation(button, statusEl, copiedLabel);
      } catch (error) {
        console.error("Failed to copy venue address:", error);
      }
    });
  });
}

function initGeoMaps() {
  if (typeof L === "undefined") {
    return;
  }
  document.querySelectorAll(".public-geodata-group").forEach(initMap);
}

function initGeoFeatures() {
  initCopyButtons();
  initGeoMaps();
}

window.addEventListener("resize", () => {
  maps.forEach((m) => m.invalidateSize());
});

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initGeoFeatures);
} else {
  initGeoFeatures();
}
