// Draws every chart on the page from the chart data made in logic/plots.py.
// The data says only what to draw; colours come from the CSS theme variables (static/css/style.css),
// so charts follow light and dark mode. Readability rules (README rule 13): legends outside the plot,
// axis titles never cut off (automargin), reference lines are legend entries, log axes show 1, 10, 100…

(() => {
    const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    const COLOR_VARS = { accent: "--accent", danger: "--danger", ok: "--success", warn: "--warn",
                         muted: "--muted", text: "--text" };
    const colorOf = (role) => css(COLOR_VARS[role] || `--${role}`) || css("--accent");

    function withAlpha(color, alpha) {
        // works for #rrggbb colours from the CSS
        if (!color.startsWith("#") || color.length !== 7) return color;
        const n = parseInt(color.slice(1), 16);
        return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
    }

    function traceFrom(spec) {
        const color = colorOf(spec.color);
        if (spec.type === "box") {
            return { type: "box", x: spec.x, y: spec.y, name: spec.name, marker: { color, size: 6 },
                     line: { color }, boxpoints: "all", jitter: 0.35, pointpos: 0, text: spec.text,
                     hovertemplate: "%{text}<br>%{y:.3f} %<extra>" + spec.name + "</extra>" };
        }
        const mode = spec.mode || "lines";
        const trace = {
            type: "scatter", x: spec.x, y: spec.y, name: spec.name, mode,
            line: { color, width: spec.width || 2, dash: spec.dash || "solid" },
            marker: { color, size: spec.size || 7, symbol: spec.symbol || "circle" },
            opacity: spec.faded ? 0.45 : 1,
            legendgroup: spec.group || spec.name,
            showlegend: spec.legend !== false,
            visible: spec.hidden ? "legendonly" : true,
            connectgaps: false,
        };
        if (spec.axis === "y2") trace.yaxis = "y2";
        if (spec.text) trace.text = spec.text;
        if (spec.textposition) { trace.textposition = spec.textposition; trace.textfont = { color: css("--text"), size: 11 }; }
        if (spec.hover === "skip") trace.hoverinfo = "skip";
        else if (spec.hover) trace.hovertemplate = spec.hover + `<extra>${spec.name}</extra>`;
        if (spec.error) trace.error_y = { type: "data", array: spec.error, color, thickness: 1.5, width: 6 };
        if (spec.fill) { trace.fill = "tozeroy"; trace.fillcolor = withAlpha(color, 0.2); }
        if (spec.band_shape) {   // closed polygon, e.g. the allowed temperature range
            Object.assign(trace, { fill: "toself", fillcolor: withAlpha(colorOf("ok"), 0.13), mode: "lines",
                                   line: { width: 0, color } });
        }
        return trace;
    }

    function tracesFrom(spec) {
        if (!spec.band) return [traceFrom(spec)];
        // shaded range between y_low and y
        const color = withAlpha(colorOf(spec.color), 0.18);
        return [
            { type: "scatter", x: spec.x, y: spec.y_low, mode: "lines", line: { width: 0 }, hoverinfo: "skip",
              showlegend: false, legendgroup: spec.name },
            { type: "scatter", x: spec.x, y: spec.y, mode: "lines", line: { width: 0 }, fill: "tonexty",
              fillcolor: color, name: spec.name, hoverinfo: "skip", legendgroup: spec.name },
        ];
    }

    function axis(title, extra) {
        return Object.assign({
            title: { text: title, standoff: 8 }, automargin: true, gridcolor: css("--border"),
            zerolinecolor: css("--border"), linecolor: css("--border"), tickfont: { size: 11 },
        }, extra || {});
    }

    function layoutFrom(chart) {
        const L = chart.layout || {};
        const layout = {
            paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
            font: { family: css("--font"), color: css("--text"), size: 12 },
            margin: { l: 10, r: 10, t: 10, b: 10 },
            hovermode: "closest",
            showlegend: L.legend !== false,
            legend: { orientation: "h", x: 0, xanchor: "left", y: 1.02, yanchor: "bottom", font: { size: 11 } },
            xaxis: axis(L.x),
            yaxis: axis(L.y),
            boxmode: L.boxmode,
        };
        if (L.xrange) layout.xaxis.range = L.xrange;
        if (L.xdtick) layout.xaxis.dtick = L.xdtick;
        if (L.yrange) layout.yaxis.range = L.yrange;
        if (L.ylog) Object.assign(layout.yaxis, { type: "log", tickvals: L.ytickvals, ticktext: L.ytickvals.map((v) => v.toLocaleString("en")) });
        if (L.y2) {
            layout.yaxis2 = axis(L.y2, { overlaying: "y", side: "right", showgrid: false });
        }
        if (L.equal) layout.yaxis.scaleanchor = "x";
        if (L.bands) {
            // phase bands behind the data; their names go in a row ABOVE the plot area, never on the data
            layout.shapes = L.bands.map((b) => ({ type: "rect", xref: "x", yref: "paper", x0: b.x0, x1: b.x1, y0: 0, y1: 1,
                fillcolor: withAlpha(colorOf(b.color), 0.12), line: { width: 0 }, layer: "below" }));
            // labels alternate between two rows, so the names of short neighbouring phases never overlap
            layout.annotations = L.bands.filter((b) => b.x1 > b.x0).map((b, i) => ({
                x: (b.x0 + b.x1) / 2, y: i % 2 ? 1.075 : 1.0, xref: "x", yref: "paper", yanchor: "bottom", showarrow: false,
                text: b.label, font: { size: 10, color: colorOf(b.color) } }));
            layout.legend.y = -0.18; layout.legend.yanchor = "top";
            layout.margin.t = 46;
        }
        return layout;
    }

    const config = { responsive: true, displaylogo: false, modeBarButtonsToRemove: ["lasso2d", "select2d"] };

    function renderAll(root) {
        if (!window.Plotly) return;
        (root || document).querySelectorAll("script.chart-data").forEach((script) => {
            const charts = JSON.parse(script.textContent);
            charts.forEach((chart) => {
                const element = (root || document).querySelector(`[data-chart="${chart.id}"]`);
                if (!element) return;
                Plotly.react(element, chart.traces.flatMap(tracesFrom), layoutFrom(chart), config);
            });
        });
    }

    window.Charts = { renderAll, colorOf, css };
    document.addEventListener("DOMContentLoaded", () => renderAll());
    // redraw in the new colours when the system switches between light and dark mode
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => renderAll());
})();
