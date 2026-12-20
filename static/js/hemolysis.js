// Interactive hemolysis chart.
// - Hover a point to see the unit, day and exact hemolysis value.
// - Click a point to exclude that one measurement (unit + day) from the statistics; it turns gray.
//   Click it again to include it. The unit's other days stay in.
// - Each excluded point can have an optional note (why it was excluded). Notes are only for the
//   record and the hover label; they don't change the statistics.
// Colors are read from the CSS variables in static/css/style.css, so the chart follows the site theme.

(() => {
    const plotElement = document.getElementById("hemolysis-plot");
    const dataElement = document.getElementById("plot-data");
    if (!plotElement || !dataElement || !window.Plotly) {
        return;
    }

    const uploadId = plotElement.dataset.uploadId;
    const alpha = Number(plotElement.dataset.alpha);
    const statusElement = document.getElementById("plot-status");
    let plotData = JSON.parse(dataElement.textContent);
    // Excluded points, stored as "unit|day" keys. Days are numbers, so "2" and "2.0" give the same key.
    const pointKey = (unit, day) => `${unit}|${Number(day)}`;
    let excludedPoints = new Map(); // key -> [unit, day]
    const notes = new Map();        // key -> note text; kept even if the point is included again
    plotData.units.forEach((unit) => {
        unit.x.forEach((day, i) => {
            if (unit.excluded[i]) excludedPoints.set(pointKey(unit.id, day), [unit.id, day]);
        });
    });

    function escapeHtml(text) {
        return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }
    let requestNumber = 0;

    // ----- Theme -----------------------------------------------------------
    function theme() {
        const css = getComputedStyle(document.documentElement);
        const read = (name) => css.getPropertyValue(name).trim();
        const groupColors = [];
        for (let i = 1; read(`--group-${i}`); i += 1) {
            groupColors.push(read(`--group-${i}`));
        }
        return {
            groupColors,
            excluded: read("--excluded"),
            text: read("--text"),
            muted: read("--muted"),
            grid: read("--border"),
            surface: read("--surface"),
            font: read("--font"),
        };
    }

    // ----- Building the chart --------------------------------------------
    function axisNames(index) {
        const number = index === 0 ? "" : index + 1;
        return { x: `x${number}`, y: `y${number}`, xKey: `xaxis${number}`, yKey: `yaxis${number}` };
    }

    function buildTraces(data, colors) {
        const traces = [];
        data.groups.forEach((group, groupIndex) => {
            const color = colors.groupColors[groupIndex % colors.groupColors.length];
            const axes = axisNames(groupIndex);

            // One faint line per unit, plus its points on top. Each point can be excluded on its own.
            data.units
                .filter((unit) => unit.group === group.name)
                .forEach((unit) => {
                    const excluded = unit.x.map((day) => excludedPoints.has(pointKey(unit.id, day)));
                    const hoverNote = unit.x.map((day, i) => {
                        if (!excluded[i]) return "<i>Click to exclude</i>";
                        const note = notes.get(pointKey(unit.id, day));
                        return "<i>Excluded · click to include</i>" +
                            (note ? `<br>Note: ${escapeHtml(note)}` : "");
                    });
                    traces.push({
                        type: "scatter",
                        mode: "lines",
                        x: unit.x,
                        y: unit.y,
                        xaxis: axes.x,
                        yaxis: axes.y,
                        line: { color, width: 1.2 },
                        opacity: 0.35,
                        hoverinfo: "skip",
                        showlegend: false,
                    });
                    traces.push({
                        type: "scatter",
                        mode: "markers",
                        x: unit.x,
                        y: unit.y,
                        xaxis: axes.x,
                        yaxis: axes.y,
                        meta: { unit: unit.id },
                        customdata: hoverNote.map((text) => [unit.id, text]),
                        marker: {
                            color: excluded.map((isExcluded) => (isExcluded ? colors.excluded : color)),
                            symbol: excluded.map((isExcluded) => (isExcluded ? "x" : "circle")),
                            size: excluded.map((isExcluded) => (isExcluded ? 10 : 8)),
                            opacity: excluded.map((isExcluded) => (isExcluded ? 1 : 0.6)),
                            line: { color: colors.surface, width: 1 },
                        },
                        hoverlabel: {
                            bgcolor: excluded.map((isExcluded) => (isExcluded ? colors.excluded : color)),
                        },
                        hovertemplate:
                            "<b>Unit %{customdata[0]}</b><br>Day %{x}<br>Hemolysis: %{y}%" +
                            "<br>%{customdata[1]}<extra></extra>",
                        showlegend: false,
                    });
                });

            // Group mean ± SEM (only included units).
            const mean = data.means.find((entry) => entry.group === group.name);
            if (mean && mean.x.length) {
                traces.push({
                    type: "scatter",
                    mode: "lines+markers",
                    x: mean.x,
                    y: mean.mean,
                    xaxis: axes.x,
                    yaxis: axes.y,
                    customdata: mean.x.map((_, i) => [mean.sem[i] ?? 0, mean.n[i]]),
                    line: { color, width: 3.5 },
                    marker: { color, size: 11, line: { color: colors.surface, width: 2 } },
                    error_y: {
                        type: "data",
                        array: mean.sem.map((value) => value ?? 0),
                        color,
                        thickness: 1.5,
                        width: 5,
                    },
                    hoverlabel: { bgcolor: color },
                    hovertemplate:
                        `<b>${group.name} mean</b><br>Day %{x}<br>` +
                        "Mean: %{y:.3f}% ± %{customdata[0]:.3f} (SEM)<br>n = %{customdata[1]}<extra></extra>",
                    showlegend: false,
                });
            }
        });
        return traces;
    }

    function buildLayout(data, colors) {
        const count = data.groups.length;
        const gap = count > 1 ? 0.05 : 0;
        const width = (1 - gap * (count - 1)) / count;
        const days = data.days;
        const layout = {
            height: 460,
            margin: { t: 48, r: 12, b: 56, l: 64 },
            paper_bgcolor: "rgba(0,0,0,0)",
            plot_bgcolor: "rgba(0,0,0,0)",
            font: { family: colors.font, color: colors.muted, size: 12 },
            hovermode: "closest",
            hoverlabel: { font: { family: colors.font, color: "#fff" }, bordercolor: "rgba(0,0,0,0)" },
            showlegend: false,
            annotations: [],
        };

        data.groups.forEach((group, index) => {
            const axes = axisNames(index);
            const start = index * (width + gap);
            const color = colors.groupColors[index % colors.groupColors.length];
            layout[axes.xKey] = {
                domain: [start, start + width],
                anchor: axes.y,
                title: { text: "Day" },
                tickvals: days,
                range: [Math.min(...days) - 0.3, Math.max(...days) + 0.3],
                showgrid: false,
                zeroline: false,
                linecolor: colors.grid,
                fixedrange: true,
            };
            layout[axes.yKey] = {
                anchor: axes.x,
                gridcolor: colors.grid,
                zeroline: false,
                fixedrange: true,
                ...(index === 0
                    ? { title: { text: data.value_label } }
                    : { matches: "y", showticklabels: false }),
            };
            const counts = `n = ${group.n_units}` + (group.n_excluded_points
                ? ` · ${group.n_excluded_points} excluded`
                : "");
            layout.annotations.push({
                text: `<b>${group.name}</b>  <span style="color:${colors.muted}">${counts}</span>`,
                x: start + width / 2,
                y: 1.02,
                xref: "paper",
                yref: "paper",
                yanchor: "bottom",
                showarrow: false,
                font: { color, size: 14 },
            });
        });
        return layout;
    }

    function draw() {
        const colors = theme();
        Plotly.react(plotElement, buildTraces(plotData, colors), buildLayout(plotData, colors), {
            displaylogo: false,
            responsive: true,
            modeBarButtonsToRemove: ["select2d", "lasso2d", "zoom2d", "pan2d", "autoScale2d"],
            toImageButtonOptions: { filename: "hemolysis_plot", scale: 2 },
        });
    }

    // ----- Talking to the server -----------------------------------------
    function setStatus(text, isError = false) {
        if (!statusElement) return;
        statusElement.textContent = text;
        statusElement.classList.toggle("is-error", isError);
    }

    async function recalculate() {
        const thisRequest = ++requestNumber;
        document.body.classList.add("is-recalculating");
        setStatus("Recalculating…");
        try {
            const response = await fetch("/hemolysis/recalculate", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ upload_id: uploadId, alpha, excluded_points: [...excludedPoints].map(([key, [unit, day]]) => [unit, day, notes.get(key) || ""]) }),
            });
            const result = await response.json();
            if (thisRequest !== requestNumber) return; // a newer click is already on its way
            if (!response.ok) throw new Error(result.error || "Recalculation failed.");

            plotData = result.plot_data;
            document.getElementById("summary").innerHTML = result.summary_html;
            document.getElementById("excluded-bar").innerHTML = result.excluded_html;
            syncNoteFields();
            document.getElementById("tables").innerHTML = result.tables_html;
            draw();
            setStatus("");
        } catch (error) {
            if (thisRequest === requestNumber) setStatus(error.message, true);
        } finally {
            if (thisRequest === requestNumber) document.body.classList.remove("is-recalculating");
        }
    }

    function togglePoint(unitId, day) {
        const key = pointKey(unitId, day);
        if (excludedPoints.has(key)) {
            excludedPoints.delete(key);
        } else {
            excludedPoints.set(key, [unitId, Number(day)]);
        }
        draw(); // gray it out right away, then update the numbers
        recalculate();
        return excludedPoints.has(key);
    }

    // Notes typed in the page are the source of truth: copy them into the list after it is re-rendered,
    // in case a note was saved while a recalculation was still on its way.
    function syncNoteFields() {
        document.querySelectorAll("[data-note-unit]").forEach((field) => {
            const note = notes.get(pointKey(field.dataset.noteUnit, field.dataset.noteDay));
            if (note !== undefined && document.activeElement !== field) field.value = note;
        });
    }

    function saveNote(unitId, day, text) {
        notes.set(pointKey(unitId, day), text.trim());
        syncNoteFields();
        draw(); // update the hover label
    }

    // ----- Note box next to the clicked point ------------------------------
    const popover = document.getElementById("note-popover");
    const popoverInput = popover?.querySelector('input[name="note"]');
    let popoverPoint = null; // [unit, day] the open box belongs to

    function openPopover(unitId, day, mouseEvent) {
        if (!popover) return;
        Plotly.Fx.unhover(plotElement); // hide the old hover label, which still says "Click to exclude"
        popoverPoint = [unitId, Number(day)];
        popover.querySelector("[data-popover-point]").textContent = `${unitId} · Day ${Number(day)}`;
        popoverInput.value = notes.get(pointKey(unitId, day)) || "";
        popover.hidden = false;

        // Place it next to the click, kept inside the chart area.
        const area = popover.parentElement.getBoundingClientRect();
        const x = mouseEvent ? mouseEvent.clientX - area.left : area.width / 2;
        const y = mouseEvent ? mouseEvent.clientY - area.top : 40;
        const left = Math.min(Math.max(8, x + 14), area.width - popover.offsetWidth - 8);
        const top = Math.min(Math.max(8, y - 20), area.height - popover.offsetHeight - 8);
        popover.style.left = `${left}px`;
        popover.style.top = `${top}px`;
        popoverInput.focus();
    }

    function closePopover() {
        if (!popover) return;
        popover.hidden = true;
        popoverPoint = null;
    }

    popover?.addEventListener("submit", (event) => {
        event.preventDefault();
        if (popoverPoint) saveNote(popoverPoint[0], popoverPoint[1], popoverInput.value);
        closePopover();
    });
    popover?.querySelector("[data-popover-skip]").addEventListener("click", closePopover);
    popover?.addEventListener("keydown", (event) => {
        if (event.key === "Escape") closePopover();
    });
    // Clicking anywhere else closes the box (the note is optional).
    document.addEventListener("mousedown", (event) => {
        if (popover && !popover.hidden && !popover.contains(event.target)) closePopover();
    });

    // ----- Events --------------------------------------------------------
    draw();

    plotElement.on("plotly_click", (event) => {
        const point = event.points[0];
        const unitId = point?.data?.meta?.unit;
        if (unitId === undefined) return;
        const nowExcluded = togglePoint(unitId, point.x);
        if (nowExcluded) {
            // Open after the click has finished, so the "click elsewhere closes it" rule doesn't fire.
            setTimeout(() => openPopover(unitId, point.x, event.event), 0);
        } else {
            closePopover();
        }
    });

    // Buttons in the "Excluded units" bar.
    document.addEventListener("click", (event) => {
        const restore = event.target.closest("[data-restore-unit]");
        if (restore) {
            togglePoint(restore.dataset.restoreUnit, restore.dataset.restoreDay);
            return;
        }
        if (event.target.closest("[data-restore-all]")) {
            excludedPoints = new Map();
            draw();
            recalculate();
        }
    });

    // Notes: typing saves the note in the page; leaving the field (or pressing Enter) updates the hover label.
    document.addEventListener("input", (event) => {
        const field = event.target.closest("[data-note-unit]");
        if (!field) return;
        notes.set(pointKey(field.dataset.noteUnit, field.dataset.noteDay), field.value.trim());
        field.classList.remove("is-saved");
    });
    document.addEventListener("change", (event) => {
        const field = event.target.closest("[data-note-unit]");
        if (!field) return;
        draw();
        field.classList.add("is-saved");
        setTimeout(() => field.classList.remove("is-saved"), 1200);
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && event.target.closest("[data-note-unit]")) event.target.blur();
    });

    // Redraw when the computer switches between light and dark mode.
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
})();
