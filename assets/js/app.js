/*
 * ZINE SCENE RADAR — app.js
 *
 * Self-contained frontend logic. Does not assume any global variables
 * from a parent page (important for future embedding). Fetches
 * data/news.json and data/categories.json, renders the marquee, the
 * archive of cards, and wires up client-side search + filters.
 *
 * No API keys, no server calls other than same-origin static JSON.
 */
(function () {
  "use strict";

  // -------------------------------------------------------------------
  // Configuration
  // -------------------------------------------------------------------

  // Placeholder — left empty until a real community submission portal
  // exists. Never invent a fake form URL.
  var COMMUNITY_SUBMISSION_URL = "";

  var NEWS_DATA_URL = "data/news.json";
  var CATEGORIES_DATA_URL = "data/categories.json";

  var STORY_STALE_DAYS = 45; // stories older than this are flagged as "older signal"

  var LOCATIONS = [
    "Kuala Lumpur", "Penang", "Ipoh", "Johor", "Sabah", "Sarawak",
    "Selangor", "Melaka", "Perak", "Kedah", "Negeri Sembilan", "Pahang",
    "Kelantan", "Terengganu", "Putrajaya", "Labuan", "Online",
    "Malaysia / Nationwide",
  ];

  // -------------------------------------------------------------------
  // State
  // -------------------------------------------------------------------

  var state = {
    items: [],
    categories: [],
    activeCategory: "ALL",
    activeLocation: "ALL",
    searchTerm: "",
  };

  // -------------------------------------------------------------------
  // Utilities
  // -------------------------------------------------------------------

  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function formatDisplayDate(isoString) {
    if (!isoString) return "UNDATED";
    var date = new Date(isoString);
    if (isNaN(date.getTime())) return "UNDATED";
    var day = String(date.getUTCDate()).padStart(2, "0");
    var months = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"];
    var month = months[date.getUTCMonth()];
    var year = date.getUTCFullYear();
    return day + " " + month + " " + year;
  }

  function formatTimestamp(isoString) {
    if (!isoString) return "—";
    var date = new Date(isoString);
    if (isNaN(date.getTime())) return "—";
    var day = String(date.getUTCDate()).padStart(2, "0");
    var months = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"];
    var month = months[date.getUTCMonth()];
    var year = date.getUTCFullYear();
    var hours = date.getUTCHours();
    var minutes = String(date.getUTCMinutes()).padStart(2, "0");
    var ampm = hours >= 12 ? "PM" : "AM";
    var displayHours = hours % 12;
    if (displayHours === 0) displayHours = 12;
    return day + " " + month + " " + year + ", " + displayHours + ":" + minutes + " " + ampm + " UTC";
  }

  function isStale(isoString) {
    if (!isoString) return true;
    var date = new Date(isoString);
    if (isNaN(date.getTime())) return true;
    var diffDays = (Date.now() - date.getTime()) / (1000 * 60 * 60 * 24);
    return diffDays > STORY_STALE_DAYS;
  }

  function safeUrl(url) {
    // Only allow http/https URLs to be used as href targets.
    try {
      var parsed = new URL(url, window.location.href);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.href;
      }
    } catch (e) {
      /* fall through */
    }
    return "#";
  }

  // -------------------------------------------------------------------
  // Data loading
  // -------------------------------------------------------------------

  function fetchJson(url) {
    return fetch(url, { cache: "no-store" }).then(function (response) {
      if (!response.ok) {
        throw new Error("Request failed with status " + response.status);
      }
      return response.json();
    });
  }

  function loadData() {
    var categoriesPromise = fetchJson(CATEGORIES_DATA_URL).catch(function () {
      return { categories: [] };
    });

    return Promise.all([fetchJson(NEWS_DATA_URL), categoriesPromise])
      .then(function (results) {
        var newsData = results[0];
        var categoriesData = results[1];

        if (!newsData || !Array.isArray(newsData.items)) {
          throw new Error("news.json has an unexpected shape");
        }

        state.items = newsData.items;
        state.categories = (categoriesData && categoriesData.categories) || [];

        renderLastScan(newsData.updated_at);
        renderFilters();
        renderMarquee(state.items);
        renderCards();
      })
      .catch(function (err) {
        console.error("Zine Scene Radar: failed to load data", err);
        renderSignalLost();
      });
  }

  // -------------------------------------------------------------------
  // Rendering: header status
  // -------------------------------------------------------------------

  function renderLastScan(updatedAt) {
    var el = document.getElementById("zsr-last-scan");
    if (!el) return;
    el.textContent = "LAST SCAN: " + formatTimestamp(updatedAt);
  }

  // -------------------------------------------------------------------
  // Rendering: marquee
  // -------------------------------------------------------------------

  function renderMarquee(items) {
    var track = document.getElementById("zsr-marquee-track");
    if (!track) return;
    track.innerHTML = "";

    if (!items.length) {
      var emptySpan = document.createElement("span");
      emptySpan.className = "zsr-marquee-empty";
      emptySpan.textContent = "📡 NO SIGNAL — the zine scene is quiet. For now.";
      track.appendChild(emptySpan);
      return;
    }

    // Use the most recent ~20 items for the ticker so it stays performant.
    var tickerItems = items.slice(0, 20);

    // Render the sequence twice back-to-back so the CSS loop (-100%)
    // reads as a continuous, seamless scroll.
    for (var rep = 0; rep < 2; rep++) {
      tickerItems.forEach(function (item) {
        var link = document.createElement("a");
        link.className = "zsr-marquee-item";
        link.href = safeUrl(item.url);
        link.target = "_blank";
        link.rel = "noopener noreferrer";

        var diamond = document.createElement("span");
        diamond.className = "zsr-marquee-diamond";
        diamond.setAttribute("aria-hidden", "true");
        diamond.textContent = "◆";

        link.appendChild(diamond);
        link.appendChild(document.createTextNode(item.headline || item.title || "Untitled signal"));
        track.appendChild(link);
      });
    }
  }

  // -------------------------------------------------------------------
  // Rendering: filters
  // -------------------------------------------------------------------

  function renderFilters() {
    renderCategoryFilters();
    renderLocationFilters();
  }

  function renderCategoryFilters() {
    var container = document.getElementById("zsr-category-filters");
    if (!container) return;
    container.innerHTML = "";

    var labels = ["ALL"].concat(
      state.categories.length
        ? state.categories.map(function (c) { return c.label; })
        : ["ZINE DROP","EVENT","ZINE FAIR","ZINE SWAP","OPEN CALL","WORKSHOP",
           "EXHIBITION","SMALL PRESS","ARTIST BOOK","COMMUNITY",
           "CALL FOR SUBMISSIONS","OTHER"]
    );

    labels.forEach(function (label) {
      var chip = document.createElement("button");
      chip.type = "button";
      chip.className = "zsr-chip";
      chip.textContent = label;
      chip.setAttribute("aria-pressed", label === state.activeCategory ? "true" : "false");
      chip.addEventListener("click", function () {
        state.activeCategory = label;
        renderCategoryFilters();
        renderCards();
      });
      container.appendChild(chip);
    });
  }

  function renderLocationFilters() {
    var container = document.getElementById("zsr-location-filters");
    if (!container) return;
    container.innerHTML = "";

    var labels = ["ALL"].concat(LOCATIONS);

    labels.forEach(function (label) {
      var chip = document.createElement("button");
      chip.type = "button";
      chip.className = "zsr-chip";
      chip.textContent = label;
      chip.setAttribute("aria-pressed", label === state.activeLocation ? "true" : "false");
      chip.addEventListener("click", function () {
        state.activeLocation = label;
        renderLocationFilters();
        renderCards();
      });
      container.appendChild(chip);
    });
  }

  // -------------------------------------------------------------------
  // Rendering: archive cards
  // -------------------------------------------------------------------

  function getFilteredItems() {
    var term = state.searchTerm.trim().toLowerCase();

    return state.items.filter(function (item) {
      if (state.activeCategory !== "ALL" && item.category !== state.activeCategory) {
        return false;
      }
      if (state.activeLocation !== "ALL" && item.location !== state.activeLocation) {
        return false;
      }
      if (term) {
        var haystack = [
          item.headline, item.title, item.summary, item.source,
          item.location, item.category,
        ].filter(Boolean).join(" ").toLowerCase();
        if (haystack.indexOf(term) === -1) return false;
      }
      return true;
    });
  }

  function buildCard(item) {
    var card = document.createElement("article");
    card.className = "zsr-card" + (isStale(item.published_at) ? " zsr-card-old" : "");

    var category = document.createElement("span");
    category.className = "zsr-card-category";
    category.textContent = item.category || "OTHER";
    card.appendChild(category);

    var headline = document.createElement("h3");
    headline.className = "zsr-card-headline";
    headline.textContent = item.headline || item.title || "Untitled signal";
    card.appendChild(headline);

    if (item.summary) {
      var summary = document.createElement("p");
      summary.className = "zsr-card-summary";
      summary.textContent = item.summary;
      card.appendChild(summary);
    }

    var meta = document.createElement("div");
    meta.className = "zsr-card-meta";

    if (item.location) {
      var locLine = document.createElement("span");
      locLine.textContent = "📍 " + item.location;
      meta.appendChild(locLine);
    }
    if (item.source) {
      var sourceLine = document.createElement("span");
      sourceLine.textContent = "SOURCE: " + item.source;
      meta.appendChild(sourceLine);
    }
    var dateLine = document.createElement("span");
    dateLine.textContent = formatDisplayDate(item.published_at);
    meta.appendChild(dateLine);

    if (isStale(item.published_at)) {
      var oldFlag = document.createElement("span");
      oldFlag.className = "zsr-card-old-flag";
      oldFlag.textContent = "◆ OLDER SIGNAL";
      meta.appendChild(oldFlag);
    }

    card.appendChild(meta);

    if (item.url) {
      var link = document.createElement("a");
      link.className = "zsr-card-link";
      link.href = safeUrl(item.url);
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "READ ORIGINAL →";
      link.setAttribute("aria-label", "Read the original source for: " + (item.headline || item.title || "this signal"));
      card.appendChild(link);
    }

    return card;
  }

  function renderCards() {
    var grid = document.getElementById("zsr-card-grid");
    var countEl = document.getElementById("zsr-result-count");
    if (!grid) return;

    grid.innerHTML = "";

    if (!state.items.length) {
      var empty = document.createElement("div");
      empty.className = "zsr-empty-state";
      empty.innerHTML =
        '<h3>📡 NO SIGNAL</h3><p>The zine scene is quiet. For now.</p>';
      grid.appendChild(empty);
      if (countEl) countEl.textContent = "";
      return;
    }

    var filtered = getFilteredItems();

    if (countEl) {
      countEl.textContent = filtered.length + " signal" + (filtered.length === 1 ? "" : "s") + " found";
    }

    if (!filtered.length) {
      var noMatch = document.createElement("div");
      noMatch.className = "zsr-empty-state";
      noMatch.innerHTML =
        '<h3>📡 NO SIGNAL ON THIS FREQUENCY</h3><p>Try a different filter or search term.</p>';
      grid.appendChild(noMatch);
      return;
    }

    filtered.forEach(function (item) {
      grid.appendChild(buildCard(item));
    });
  }

  function renderSignalLost() {
    var grid = document.getElementById("zsr-card-grid");
    var track = document.getElementById("zsr-marquee-track");
    var countEl = document.getElementById("zsr-result-count");

    if (track) {
      track.innerHTML = "";
      var span = document.createElement("span");
      span.className = "zsr-marquee-empty";
      span.textContent = "📡 SIGNAL LOST — couldn't receive the latest transmission.";
      track.appendChild(span);
    }

    if (grid) {
      grid.innerHTML =
        '<div class="zsr-error-state"><h3>📡 SIGNAL LOST</h3>' +
        "<p>The Radar couldn&rsquo;t receive the latest transmission. Try again later.</p></div>";
    }

    if (countEl) countEl.textContent = "";

    var lastScanEl = document.getElementById("zsr-last-scan");
    if (lastScanEl) lastScanEl.textContent = "LAST SCAN: UNAVAILABLE";
  }

  // -------------------------------------------------------------------
  // Search wiring
  // -------------------------------------------------------------------

  function wireSearch() {
    var input = document.getElementById("zsr-search-input");
    if (!input) return;
    input.addEventListener("input", function (e) {
      state.searchTerm = e.target.value || "";
      renderCards();
    });
  }

  // -------------------------------------------------------------------
  // Send a Signal wiring
  // -------------------------------------------------------------------

  function wireSignalButton() {
    var button = document.getElementById("zsr-signal-button");
    var fallback = document.getElementById("zsr-signal-fallback");
    if (!button) return;

    if (!COMMUNITY_SUBMISSION_URL) {
      button.hidden = true;
      if (fallback) fallback.hidden = false;
    } else {
      button.href = safeUrl(COMMUNITY_SUBMISSION_URL);
    }
  }

  // -------------------------------------------------------------------
  // Marquee keyboard pause-on-focus (in addition to CSS :focus-within)
  // -------------------------------------------------------------------

  function wireMarqueeAccessibility() {
    var viewport = document.getElementById("zsr-marquee-viewport");
    var track = document.getElementById("zsr-marquee-track");
    if (!viewport || !track) return;

    viewport.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") {
        var firstLink = track.querySelector("a");
        if (firstLink) {
          e.preventDefault();
          firstLink.click();
        }
      }
    });
  }

  // -------------------------------------------------------------------
  // Init
  // -------------------------------------------------------------------

  document.addEventListener("DOMContentLoaded", function () {
    wireSearch();
    wireSignalButton();
    wireMarqueeAccessibility();
    loadData();
  });
})();
