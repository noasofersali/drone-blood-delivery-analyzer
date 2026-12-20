// Tab 4: when a setting changes, send the form to the server and replace the results (no page reload).
// The calculations are in logic/drop_model.py; this file only sends the form and redraws.

(() => {
    const form = document.getElementById("drop-form");
    const results = document.getElementById("drop-results");
    const status = document.getElementById("drop-status");
    if (!form || !results) return;

    let timer = null;
    let latest = 0;

    async function update() {
        const request = ++latest;
        status.textContent = "Calculating…";
        status.classList.remove("is-error");
        try {
            const response = await fetch(form.action, { method: "POST", body: new FormData(form), headers: { "X-Partial": "1" } });
            const data = await response.json();
            if (request !== latest) return;          // a newer change is on its way
            if (!response.ok) throw new Error(data.error || "Could not calculate.");
            results.innerHTML = data.html;
            window.Charts.renderAll(results);
            status.textContent = "";
        } catch (error) {
            if (request !== latest) return;
            status.textContent = error.message;
            status.classList.add("is-error");
        }
    }

    form.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(update, 350); });
    form.addEventListener("submit", (event) => { event.preventDefault(); clearTimeout(timer); update(); });
})();
