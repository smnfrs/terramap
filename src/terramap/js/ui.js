// ── UI setup ─────────────────────────────────────────────────────────

const setupUI = (camera, renderer) => {
  // Title
  const titleEl = document.getElementById('overlay-title');
  titleEl.style.color = STYLE.ui_text_color;
  titleEl.querySelector('.sub').textContent  = CONFIG.subtitle;
  titleEl.querySelector('.main').textContent = CONFIG.title;
  titleEl.querySelector('.main').style.color = STYLE.ui_text_color;

  // Legend + filters
  const legendEl = document.getElementById('legend');
  legendEl.style.background = STYLE.ui_bg;
  legendEl.style.border     = '1px solid ' + STYLE.ui_border;
  legendEl.style.color      = STYLE.ui_text_color;
  legendEl.style.pointerEvents = 'auto';

  let html = '';

  // Category filter legends (PointLayer with `category=...`) — one
  // checkbox per category. Gradient/value-driven points have no per-row
  // category to filter, so they don't get a checklist here.
  let hasMarkerFilters = false;
  LAYERS.filter(l => l.type === 'points' && l.color_map).forEach(layer => {
    const cmap = layer.color_map;
    const keys = Object.keys(cmap);
    if (keys.length === 0) return;
    hasMarkerFilters = true;
    html += '<div class="section-label">Markers</div>';
    keys.forEach(k => {
      const v = cmap[k];
      const id = 'filter-' + k.replace(/\W/g, '_');
      html += `<label class="filter-item" for="${id}">` +
        `<input type="checkbox" id="${id}" data-category="${k}" checked>` +
        `<div class="swatch" style="background:${v}"></div>` +
        `<span style="text-transform:capitalize">${k}</span></label>`;
    });
  });
  if (hasMarkerFilters) {
    html += '<button id="filter-toggle-all" ' +
      'style="margin-top:6px;padding:3px 8px;font-size:10px;font-family:inherit;' +
      'background:none;color:inherit;border:1px solid currentColor;border-radius:3px;' +
      'cursor:pointer;opacity:0.7;letter-spacing:1px;text-transform:uppercase;">' +
      'None</button>';
  }

  // "Hide past sightings" toggle — added when any point layer uses the
  // time_fades_at / faded_color path. Otherwise there's nothing to hide.
  const hasFadedMarkers = LAYERS.some(l => l.type === 'points' && l.faded_color);
  if (hasFadedMarkers) {
    html += '<div class="section-label" style="margin-top:8px">Options</div>';
    html += '<label class="filter-item" for="hide-faded-markers">' +
      '<input type="checkbox" id="hide-faded-markers">' +
      '<span>Hide past sightings</span></label>';
  }

  // Gradient bar helper — colour ramp with min/max labels under a heading.
  // Used by stacks (color_by / time_color_by) and choropleth layers.
  const gradientHtml = (heading, lo, hi, stops, fmt) => {
    const grad = stops.join(',');
    return `<div class="section-label" style="margin-top:8px">${heading}</div>` +
      '<div style="display:flex;align-items:center;gap:6px;font-size:10px;opacity:0.8;">' +
      `<span style="min-width:32px;text-align:right">${fmt(lo)}</span>` +
      `<div style="flex:1;height:8px;border-radius:2px;background:linear-gradient(to right,${grad});"></div>` +
      `<span style="min-width:32px;text-align:left">${fmt(hi)}</span>` +
      '</div>';
  };
  const defaultFmt = (v) => (v >= 100 ? Math.round(v).toLocaleString() : (Math.round(v * 10) / 10));

  // Point layer legends.
  //   - Stack magnitude: a swatch + "= prefix VPU unit" line for what one
  //     unit represents.
  //   - Any color_by / time_color_by: gradient bar with vmin/vmax labels.
  LAYERS.filter(l => l.type === 'points').forEach(layer => {
    const stops = layer.color_stops || ['#888'];
    const mag = layer.magnitude;
    if (mag && mag.kind === 'stack') {
      const vpu = mag.value_per_unit;
      let perUnitLabel;
      if (vpu && Number.isFinite(vpu)) {
        const vpuStr = (Math.round(vpu * 100) / 100).toString();
        perUnitLabel = `= ${layer.prefix || ''}${vpuStr}${layer.unit || ''}`;
      } else {
        perUnitLabel = `${layer.prefix || ''}${layer.unit || ''}`.trim() || 'per unit';
      }
      const swatchColor = layer.static_color
        || stops[stops.length - 1] || '#888';
      html += '<div class="section-label" style="margin-top:10px">Each unit</div>';
      html += '<div class="item">' +
        `<div style="width:12px;height:12px;border-radius:2px;background:${swatchColor};` +
        'box-shadow:inset 0 -3px 0 rgba(0,0,0,0.25),inset 0 3px 0 rgba(255,255,255,0.15);"></div>' +
        `<span>${perUnitLabel}</span></div>`;
    }
    const cbField = layer.color_by_field || layer.time_color_by_field;
    if (cbField) {
      const flat = [];
      if (layer.time_color_by_field) {
        layer.rows.forEach(r => {
          const series = r[layer.time_color_by_field];
          if (Array.isArray(series)) {
            series.forEach(v => Number.isFinite(v) && flat.push(v));
          }
        });
      } else {
        layer.rows.forEach(r => {
          const v = r[layer.color_by_field];
          if (Number.isFinite(v)) flat.push(v);
        });
      }
      const lo = layer.vmin != null ? layer.vmin
        : (flat.length ? Math.min(...flat) : 0);
      const hi = layer.vmax != null ? layer.vmax
        : (flat.length ? Math.max(...flat) : 1);
      const labelText = layer.legend_label || cbField;
      html += gradientHtml(labelText, lo, hi, stops, defaultFmt);
    }
  });

  // Choropleth legends — gradient bar in data space. Labels reflect vmin
  // and vmax as the user supplied them (or as derived from data); log_scale
  // affects the colour mapping but the legend reads in data units.
  LAYERS.filter(l => l.type === 'choropleth').forEach(layer => {
    if (layer.show_legend === false) return;
    const stops = layer.color_stops || ['#888'];
    const flat = [];
    layer.rows.forEach(row => {
      if (layer.value_field != null) {
        const v = row[layer.value_field];
        if (Number.isFinite(v)) flat.push(v);
      }
      if (layer.time_value_field != null) {
        const series = row[layer.time_value_field];
        if (Array.isArray(series)) {
          series.forEach(v => Number.isFinite(v) && flat.push(v));
        }
      }
    });
    const lo = layer.vmin != null ? layer.vmin : (flat.length ? Math.min(...flat) : 0);
    const hi = layer.vmax != null ? layer.vmax : (flat.length ? Math.max(...flat) : 1);
    const heading = layer.legend_label || 'Choropleth';
    html += gradientHtml(heading, lo, hi, stops, defaultFmt);
  });


  legendEl.innerHTML = html;

  // Bind filter checkboxes
  const checkboxes = () => legendEl.querySelectorAll('input[data-category]');
  const toggleBtn = legendEl.querySelector('#filter-toggle-all');
  const refreshToggleLabel = () => {
    if (!toggleBtn) return;
    const anyOff = [...checkboxes()].some(cb => !cb.checked);
    toggleBtn.textContent = anyOff ? 'All' : 'None';
  };
  checkboxes().forEach(cb => {
    cb.addEventListener('change', () => {
      TM.categoryFilters[cb.dataset.category] = cb.checked;
      refreshToggleLabel();
      updateInstances();
    });
  });
  if (toggleBtn) {
    toggleBtn.addEventListener('click', () => {
      const anyOff = [...checkboxes()].some(cb => !cb.checked);
      const target = anyOff;  // if any are off, turn all on; else turn all off
      checkboxes().forEach(cb => {
        cb.checked = target;
        TM.categoryFilters[cb.dataset.category] = target;
      });
      refreshToggleLabel();
      updateInstances();
    });
  }

  const hideFadedCb = legendEl.querySelector('#hide-faded-markers');
  if (hideFadedCb) {
    hideFadedCb.addEventListener('change', () => {
      TM.hideFadedMarkers = hideFadedCb.checked;
      updateInstances();
    });
  }

  // Controls hint
  document.getElementById('controls-hint').style.color = STYLE.ui_text_color;

  // Tooltip
  const tooltipEl = document.getElementById('tooltip');
  tooltipEl.style.background = STYLE.ui_bg;
  tooltipEl.style.border     = '1px solid ' + STYLE.ui_border;
  tooltipEl.style.color      = STYLE.ui_text_color;

  // Timeline bar styling
  const tlBar = document.getElementById('timeline');
  if (tlBar) {
    tlBar.style.background = STYLE.ui_bg;
    tlBar.style.borderTop  = '1px solid ' + STYLE.ui_border;
    tlBar.style.color      = STYLE.ui_text_color;
  }

  // ── Hover raycasting ───────────────────────────────────────────────
  const raycaster = new THREE.Raycaster();
  const mouse = new THREE.Vector2();

  renderer.domElement.addEventListener('pointermove', e => {
    const rect = renderer.domElement.getBoundingClientRect();
    mouse.x =  ((e.clientX - rect.left) / rect.width)  * 2 - 1;
    mouse.y = -((e.clientY - rect.top)  / rect.height) * 2 + 1;
    raycaster.setFromCamera(mouse, camera);

    let found = false;

    // Check instanced meshes
    for (const entry of TM.clickables) {
      if (entry.instanced) {
        const hits = raycaster.intersectObject(entry.mesh);
        if (hits.length > 0 && hits[0].instanceId != null) {
          const row = entry.rows[hits[0].instanceId];
          const text = row && (entry.tooltipFn ? entry.tooltipFn(row) : row._tooltip);
          if (text) {
            tooltipEl.style.display = 'block';
            tooltipEl.style.left = (e.clientX + 14) + 'px';
            tooltipEl.style.top  = (e.clientY - 10) + 'px';
            tooltipEl.textContent = text;
            renderer.domElement.style.cursor = 'pointer';
            found = true;
            break;
          }
        }
      } else {
        const hits = raycaster.intersectObject(entry.mesh);
        if (hits.length > 0 && entry.info) {
          tooltipEl.style.display = 'block';
          tooltipEl.style.left = (e.clientX + 14) + 'px';
          tooltipEl.style.top  = (e.clientY - 10) + 'px';
          tooltipEl.textContent = entry.info.tooltip;
          renderer.domElement.style.cursor = 'pointer';
          found = true;
          break;
        }
      }
    }

    if (!found) {
      tooltipEl.style.display = 'none';
      renderer.domElement.style.cursor = 'grab';
    }
  });
};
