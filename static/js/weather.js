// Tab 5: the route map and live updates.
// - A click on the map sets the drop point (or the start, by the switch above the map).
// - Any change (point, date, hour, setting) sends the form to the server, which downloads the weather
//   (logic/weather.py) and returns the new results; the map keeps its zoom, only the markers move.

(() => {
    const form = document.getElementById("weather-form");
    const results = document.getElementById("weather-results");
    const errorBox = document.getElementById("weather-error");
    const mapElement = document.getElementById("route-map");
    const message = document.getElementById("pick-message");
    if (!form || !results || !mapElement) return;

    const field = (name) => form.elements[name];
    const pickName = () => (form.querySelector("input[name=pick]:checked").value === "drop" ? "Drop point" : "Start");
    const mapData = () => JSON.parse((document.getElementById("map-data") || { textContent: "null" }).textContent);
    const parse = (text) => text.split(",").map(Number);
    const escapeHtml = (text) => text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

    function markerData() {
        const s = parse(field("start").value), d = parse(field("drop").value);
        const m = mapData();
        const landing = m ? m.landing : d;
        return { lat: [[s[0], d[0]], [landing[0]]], lon: [[s[1], d[1]], [landing[1]]] };
    }

    let mapReady = false;
    function drawMap() {
        const s = parse(field("start").value), d = parse(field("drop").value);
        if (s.some(isNaN) || d.some(isNaN) || !window.Plotly) {
            message.textContent = "Type the positions as 'latitude, longitude'.";
            return;
        }
        const accent = window.Charts.colorOf("accent"), drift = window.Charts.colorOf("group-2");
        const m = markerData();
        Plotly.newPlot(mapElement, [
            { type: "scattermap", lat: m.lat[0], lon: m.lon[0], mode: "lines+markers+text", text: ["Start", "Drop point"],
              textposition: "top right", marker: { size: 13, color: accent, symbol: "circle" }, line: { width: 3, color: accent },
              name: "Route", hoverinfo: "text" },
            { type: "scattermap", lat: m.lat[1], lon: m.lon[1], mode: "markers", marker: { size: 9, color: drift, symbol: "circle" },
              name: "Expected landing (drift)", hoverinfo: "name" },
        ], {
            map: { style: "carto-voyager", center: { lat: (s[0] + d[0]) / 2, lon: (s[1] + d[1]) / 2 }, zoom: 9.6 },
            margin: { l: 0, r: 0, t: 0, b: 0 }, paper_bgcolor: "rgba(0,0,0,0)", showlegend: false,
        }, { responsive: true, displaylogo: false, scrollZoom: true }).then(() => { mapReady = true; attachClick(); });
    }

    function moveMarkers() {
        if (!mapReady) return;
        const m = markerData();
        Plotly.restyle(mapElement, { lat: m.lat, lon: m.lon }, [0, 1]).catch(() => {});
    }

    // The map object exists a moment after the plot is drawn: wait for it, then listen for clicks.
    function attachClick(tries = 0) {
        const layout = mapElement._fullLayout;
        const map = layout && layout.map && layout.map._subplot && layout.map._subplot.map;
        if (!map) {
            if (tries < 100) setTimeout(() => attachClick(tries + 1), 200);
            else message.textContent = "The map could not load: type the positions instead.";
            return;
        }
        if (map._dropClick) return;
        map._dropClick = true;
        if ("_clickTolerance" in map) map._clickTolerance = 8;   // a click that moves the mouse a little still counts
        map.on("click", (event) => {
            const value = `${event.lngLat.lat.toFixed(4)}, ${event.lngLat.lng.toFixed(4)}`;
            const name = pickName();
            field(name === "Drop point" ? "drop" : "start").value = value;
            moveMarkers();
            message.textContent = `${name} set to ${value} — downloading its weather…`;
            update().then((ok) => { if (ok) message.textContent = `${name} set to ${value} — weather updated.`; });
        });
        message.textContent = `Map ready: click to choose the ${pickName().toLowerCase()}.`;
    }

    let latest = 0;
    async function update() {
        const request = ++latest;
        results.classList.add("is-updating");
        try {
            const response = await fetch(form.action, { method: "POST", body: new FormData(form), headers: { "X-Partial": "1" } });
            const data = await response.json();
            if (request !== latest) return false;
            if (!response.ok) throw new Error(data.error || "Could not update.");
            errorBox.innerHTML = "";
            results.innerHTML = data.html;
            window.Charts.renderAll(results);
            moveMarkers();
            return true;
        } catch (error) {
            if (request === latest) {
                errorBox.innerHTML = `<div class="alert" role="alert"><strong>Something went wrong.</strong> ${escapeHtml(error.message)}</div>`;
            }
            return false;
        } finally {
            if (request === latest) results.classList.remove("is-updating");
        }
    }

    let timer = null;
    form.addEventListener("change", (event) => {
        if (event.target.name === "pick") {
            message.textContent = `Click on the map to choose the ${pickName().toLowerCase()}.`;
            return;
        }
        if (event.target.name === "start" || event.target.name === "drop") moveMarkers();
        clearTimeout(timer);
        timer = setTimeout(update, 250);
    });
    form.addEventListener("submit", (event) => { event.preventDefault(); update(); });

    document.addEventListener("DOMContentLoaded", drawMap);
})();
