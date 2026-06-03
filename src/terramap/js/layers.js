// ── Instance registry ─────────────────────────────────────────────────
// Central registry for all instanced objects. Supports per-instance
// visibility toggling for timeline playback and category filtering.

const TM = {
  // Each entry: { mesh, items[], category, layerIdx }
  // items[i] = { basePosition, timeVisible[], timeValue[], timeColor[], … }
  instanceGroups: [],

  // Category filter state: { "nuclear": true, "wind": true, ... }
  categoryFilters: {},

  // Current timestep (-1 = no timeline / show all)
  currentStep: -1,

  // Non-instanced clickable objects (labels, flags)
  clickables: [],

  // Non-instanced meshes whose material.color animates with the timeline.
  // Each entry: { mesh, timeColor: [hex, hex, ...] }.
  // MultiPolygon features push one entry per submesh sharing the same
  // timeColor array reference, so the whole feature animates as one.
  timed: [],

  // Non-instanced meshes whose visibility flips per timestep. Each entry:
  // { mesh, timeVisible: [true, false, ...] }. Used by LabelLayer's
  // time_visible plumbing.
  timedVis: [],

  // Animation mixers for GLTF models
  mixers: [],

  // When true, hide marker instances whose timeFadesAt step has passed —
  // i.e. show only "fresh" markers, not the grey trail of past events.
  // Toggled by the legend checkbox added when any point layer has
  // faded_color set.
  hideFadedMarkers: false,
};

const DEFAULT_COLORS = [
  '#f5c542', '#4ecdc4', '#666666', '#8bc34a', '#ff7043',
  '#ab47bc', '#29b6f6', '#ef5350', '#26a69a', '#ffa726',
];

const autoColorMap = (values) => {
  const unique = [...new Set(values.filter(Boolean))];
  const map = {};
  unique.forEach((v, i) => { map[v] = DEFAULT_COLORS[i % DEFAULT_COLORS.length]; });
  return map;
};

const _mat4 = new THREE.Matrix4();
const _pos  = new THREE.Vector3();
const _quat = new THREE.Quaternion();
const _scl  = new THREE.Vector3(1, 1, 1);
const _col  = new THREE.Color();
const _zero = new THREE.Matrix4().makeScale(0, 0, 0);

// ── Update all instances for current timeline step + filters ─────────

const updateInstances = () => {
  const step = TM.currentStep;
  const hasTimeline = CONFIG.timestamps && CONFIG.timestamps.length > 0;

  TM.instanceGroups.forEach(group => {
    let needsMatrixUpdate = false;
    let needsColorUpdate = false;

    group.items.forEach((item, i) => {
      // Determine visibility
      let visible = true;

      // Category filter
      if (item.category && TM.categoryFilters[item.category] === false) {
        visible = false;
      }

      // Timeline visibility — per-step list (timeVisible) or single appearance
      // step (timeAppearsAt). Compact event markers use timeAppearsAt; the
      // per-step list path stays for arbitrary visibility patterns.
      if (hasTimeline && step >= 0 && item.timeVisible) {
        visible = visible && !!item.timeVisible[step];
      }
      if (hasTimeline && step >= 0 && item.timeAppearsAt != null) {
        visible = visible && step >= item.timeAppearsAt;
      }
      // Global "hide past sightings" toggle: drop instances whose colour
      // has already flipped to the faded state.
      if (TM.hideFadedMarkers && hasTimeline && step >= 0
          && item.timeFadesAt != null && step >= item.timeFadesAt) {
        visible = false;
      }

      if (!visible) {
        group.mesh.setMatrixAt(i, _zero);
        needsMatrixUpdate = true;
        item._wasVisible = false;  // without this, re-showing skips the matrix rewrite
        return;
      }

      // Update matrix (possibly with time-varying height/scale). Default to
      // the row's static (value-derived) scale; a timeScale series overrides
      // it per step. Without this default a static Scale-magnitude shape gets
      // reset to scaleY=1 on the first update and lifts off / sinks into the
      // terrain.
      let scaleY = item.staticScaleY != null ? item.staticScaleY : 1;
      if (hasTimeline && step >= 0 && item.timeScale) {
        // 0 is a valid scale (zero-height shape); only fall back to 1 when
        // the step value is missing — `|| 1` would wrongly inflate zeros.
        const ts = item.timeScale[step];
        scaleY = Number.isFinite(ts) ? ts : 1;
      }

      if (scaleY !== item._lastScaleY || !item._wasVisible) {
        _pos.copy(item.basePosition);
        if (item.heightOffset && scaleY !== 1) {
          _pos.y = item.basePosition.y + item.heightOffset * (scaleY - 1) * 0.5;
        }
        _scl.set(1, scaleY, 1);
        _mat4.compose(_pos, item.baseQuat || _quat, _scl);
        group.mesh.setMatrixAt(i, _mat4);
        needsMatrixUpdate = true;
        item._lastScaleY = scaleY;
      }

      // Update colour if time-varying. Two paths:
      //   - timeColor[step]: arbitrary per-step hex per row
      //   - timeFadesAt + fadedColor: flip from baseColor to fadedColor at
      //     a single step. Compact (1 int per row, vs a list of length N).
      let nextColorHex = null;
      if (hasTimeline && step >= 0 && item.timeColor) {
        nextColorHex = item.timeColor[step];
      } else if (
        hasTimeline && step >= 0
        && item.timeFadesAt != null && item.fadedColor
      ) {
        nextColorHex = step >= item.timeFadesAt ? item.fadedColor : item.baseColor;
      }
      if (nextColorHex && nextColorHex !== item._lastColorHex) {
        _col.set(nextColorHex);
        group.mesh.setColorAt(i, _col);
        needsColorUpdate = true;
        item._lastColorHex = nextColorHex;
      }

      item._wasVisible = visible;
    });

    if (needsMatrixUpdate) group.mesh.instanceMatrix.needsUpdate = true;
    if (needsColorUpdate && group.mesh.instanceColor) group.mesh.instanceColor.needsUpdate = true;
  });
};

// ── Update non-instanced timed meshes (choropleth regions, timed labels) ──

const updateTimed = () => {
  const step = TM.currentStep;
  if (step < 0) return;
  TM.timed.forEach(t => {
    if (t.timeColor && t.timeColor[step]) {
      t.mesh.material.color.set(t.timeColor[step]);
    }
  });
  TM.timedVis.forEach(t => {
    if (t.timeVisible) {
      t.mesh.visible = !!t.timeVisible[step];
    }
  });
};

// ── Shape builders ───────────────────────────────────────────────────
// Each builder takes a shape dict ({kind, ...params}) and returns an
// array of "parts" — one InstancedMesh per part. Each part declares:
//   geo, mat, offsetY  — geometry/material/Y-offset from anchor
//   scalable           — applies magnitude scaleY (composites: just one part)
//   baseQuat           — optional fixed rotation
// Composites (pin, flag, lollipop) return multiple parts.

const _stdMat = () => new THREE.MeshStandardMaterial({ roughness: 0.45, metalness: 0.2 });
const _flatMat = () => new THREE.MeshBasicMaterial({ side: THREE.DoubleSide });

const buildCylinder = (s) => {
  const r = s.radius != null ? s.radius : 0.3;
  const h = s.height != null ? s.height : 1.0;
  if (s.flat || h === 0) {
    const geo = new THREE.CircleGeometry(r, 24);
    geo.rotateX(-Math.PI / 2);
    return [{ geo, mat: _flatMat(), offsetY: 0.06, scalable: false, castShadow: false }];
  }
  const geo = new THREE.CylinderGeometry(r, r, h, 16);
  return [{ geo, mat: _stdMat(), offsetY: h / 2, height: h, scalable: true, castShadow: true }];
};

const buildBox = (s) => {
  const w = s.width != null ? s.width : 1.0;
  const d = s.depth != null ? s.depth : w;
  const h = s.height != null ? s.height : w;
  const rot = s.rotate_y_deg ? (s.rotate_y_deg * Math.PI / 180) : 0;
  const baseQuat = rot
    ? new THREE.Quaternion().setFromEuler(new THREE.Euler(0, rot, 0))
    : undefined;
  if (s.flat || h === 0) {
    // Flat stamp: paper-thin box so we can still rotate Y for diamond.
    const geo = new THREE.PlaneGeometry(w, d);
    geo.rotateX(-Math.PI / 2);
    return [{ geo, mat: _flatMat(), offsetY: 0.06, scalable: false, castShadow: false, baseQuat }];
  }
  const geo = new THREE.BoxGeometry(w, h, d);
  return [{ geo, mat: _stdMat(), offsetY: h / 2, height: h, scalable: true, castShadow: true, baseQuat }];
};

const buildCone = (s) => {
  const r = s.radius != null ? s.radius : 0.5;
  const h = s.height != null ? s.height : 1.0;
  if (s.flat || h === 0) {
    const geo = new THREE.CircleGeometry(r, 24);
    geo.rotateX(-Math.PI / 2);
    return [{ geo, mat: _flatMat(), offsetY: 0.06, scalable: false, castShadow: false }];
  }
  const geo = new THREE.ConeGeometry(r, h, 24);
  return [{ geo, mat: _stdMat(), offsetY: h / 2, height: h, scalable: true, castShadow: true }];
};

const buildOctahedron = (s) => {
  const sz = s.size != null ? s.size : 0.5;
  const h = s.height != null ? s.height : 1.0;
  if (s.flat || h === 0) {
    const geo = new THREE.CircleGeometry(sz, 4);  // diamond outline
    geo.rotateX(-Math.PI / 2);
    geo.rotateY(Math.PI / 4);
    return [{ geo, mat: _flatMat(), offsetY: 0.06, scalable: false, castShadow: false }];
  }
  const geo = new THREE.OctahedronGeometry(sz);
  // Octahedron is centred at origin and ~2*sz tall; scale Y to match height.
  geo.scale(1, h / (2 * sz), 1);
  return [{ geo, mat: _stdMat(), offsetY: h / 2, height: h, scalable: true, castShadow: true }];
};

const buildTetrahedron = (s) => {
  const sz = s.size != null ? s.size : 0.5;
  const h = s.height != null ? s.height : 1.0;
  if (s.flat || h === 0) {
    // Flat triangle: equilateral in XZ.
    const geo = new THREE.CircleGeometry(sz, 3);
    geo.rotateX(-Math.PI / 2);
    return [{ geo, mat: _flatMat(), offsetY: 0.06, scalable: false, castShadow: false }];
  }
  const geo = new THREE.TetrahedronGeometry(sz);
  geo.scale(1, h / (2 * sz), 1);
  return [{ geo, mat: _stdMat(), offsetY: h / 2, height: h, scalable: true, castShadow: true }];
};

const buildHexagon = (s) => {
  // Hex prism = 6-sided cylinder. radius is centre->vertex.
  const r = s.radius != null ? s.radius : 0.4;
  const h = s.height != null ? s.height : 1.0;
  if (s.flat || h === 0) {
    const geo = new THREE.CircleGeometry(r, 6);
    geo.rotateX(-Math.PI / 2);
    return [{ geo, mat: _flatMat(), offsetY: 0.06, scalable: false, castShadow: false }];
  }
  const geo = new THREE.CylinderGeometry(r, r, h, 6);
  return [{ geo, mat: _stdMat(), offsetY: h / 2, height: h, scalable: true, castShadow: true }];
};

const buildPin = (s) => {
  // Map pin: spherical head atop a thin tail. Anchor at terrain.
  const bodyR = s.body_radius != null ? s.body_radius : 0.3;
  const tailL = s.tail_length != null ? s.tail_length : 0.6;
  const tailGeo = new THREE.CylinderGeometry(bodyR * 0.15, bodyR * 0.15, tailL, 8);
  const headGeo = new THREE.SphereGeometry(bodyR, 16, 12);
  return [
    { geo: tailGeo, mat: _stdMat(), offsetY: tailL / 2, scalable: false, castShadow: true },
    { geo: headGeo, mat: _stdMat(), offsetY: tailL + bodyR * 0.8, scalable: false, castShadow: true },
  ];
};

const buildDropPin = (s) => {
  // Teardrop: cone tip down, sphere head on top.
  const r = s.radius != null ? s.radius : 0.3;
  const total = s.height != null ? s.height : 0.6;
  const coneH = total * 0.55;
  const coneGeo = new THREE.ConeGeometry(r * 0.9, coneH, 16);
  coneGeo.rotateZ(Math.PI);  // point down
  const headGeo = new THREE.SphereGeometry(r, 16, 12);
  return [
    { geo: coneGeo, mat: _stdMat(), offsetY: coneH / 2, scalable: false, castShadow: true },
    { geo: headGeo, mat: _stdMat(), offsetY: coneH + r * 0.6, scalable: false, castShadow: true },
  ];
};

const buildFlag = (s) => {
  // Vertical pole + rectangular flag offset to one side.
  const poleH = s.pole_height != null ? s.pole_height : 2.0;
  const fw = s.flag_width != null ? s.flag_width : 0.8;
  const fh = s.flag_height != null ? s.flag_height : 0.5;
  const poleGeo = new THREE.CylinderGeometry(0.02, 0.02, poleH, 6);
  const flagGeo = new THREE.PlaneGeometry(fw, fh);
  // Anchor flag plane so the pole sits at its left edge.
  flagGeo.translate(fw / 2, 0, 0);
  return [
    { geo: poleGeo, mat: _stdMat(), offsetY: poleH / 2, scalable: false, castShadow: true },
    {
      geo: flagGeo,
      mat: new THREE.MeshStandardMaterial({ side: THREE.DoubleSide, roughness: 0.7 }),
      offsetY: poleH - fh / 2,
      scalable: false,
      castShadow: false,
    },
  ];
};

const buildLollipop = (s) => {
  const stemH = s.stem_height != null ? s.stem_height : 0.5;
  const stemR = s.stem_radius != null ? s.stem_radius : 0.018;
  const headR = s.head_radius != null ? s.head_radius : 0.3;
  const stemGeo = new THREE.CylinderGeometry(stemR, stemR, stemH, 6);
  const headGeo = new THREE.SphereGeometry(headR, 12, 12);
  return [
    {
      geo: stemGeo,
      mat: new THREE.MeshStandardMaterial({ roughness: 0.55, metalness: 0.15 }),
      offsetY: stemH / 2, scalable: false, castShadow: true,
    },
    {
      geo: headGeo,
      mat: new THREE.MeshStandardMaterial({ roughness: 0.45, metalness: 0.15 }),
      offsetY: stemH + headR * 0.5, scalable: false, castShadow: true,
    },
  ];
};

const SHAPE_BUILDERS = {
  cylinder:    buildCylinder,
  box:         buildBox,
  cone:        buildCone,
  octahedron:  buildOctahedron,
  tetrahedron: buildTetrahedron,
  hexagon:     buildHexagon,
  pin:         buildPin,
  droppin:     buildDropPin,
  flag:        buildFlag,
  lollipop:    buildLollipop,
};

const shapeHeight = (shape) => {
  // Y extent used for stack vertical pitch and matrix anchor.
  if (shape.flat || shape.height === 0) return 0;
  if (shape.kind === 'cylinder') return shape.height;
  if (shape.kind === 'box') return shape.height != null ? shape.height : shape.width;
  if (shape.kind === 'cone') return shape.height;
  if (shape.kind === 'octahedron' || shape.kind === 'tetrahedron') return shape.height;
  if (shape.kind === 'hexagon') return shape.height;
  return 1;
};

const shapeFootprint = (shape) => {
  // Lateral pitch between adjacent stack units (X = Z; rectangular stacks
  // use Stack.footprint_x/footprint_y on the magnitude).
  if (shape.kind === 'cylinder') return (shape.radius || 0.3) * 2;
  if (shape.kind === 'box') return shape.width || 1.0;
  if (shape.kind === 'cone') return (shape.radius || 0.5) * 2;
  if (shape.kind === 'octahedron') return (shape.size || 0.5) * 2;
  if (shape.kind === 'tetrahedron') return (shape.size || 0.5) * 2;
  if (shape.kind === 'hexagon') return (shape.radius || 0.4) * 2;
  return 1;
};

// ── Colour resolution ────────────────────────────────────────────────
// Build a per-row colour function from layer payload. Priority:
//   1. layer.static_color           → uniform colour
//   2. layer.time_color_by_field    → per-step gradient (returns series)
//   3. layer.color_by_field         → static gradient
//   4. layer.category_field         → categorical via color_map
//   5. fallback                     → cream default

const buildColorPlan = (layer) => {
  const stops = (layer.color_stops || ['#888888']).map(c => new THREE.Color(c));
  const stopAt = (t) => {
    const tc = Math.max(0, Math.min(1, t));
    const ci = tc * (stops.length - 1);
    const lo = Math.floor(ci), hi = Math.min(lo + 1, stops.length - 1);
    return stops[lo].clone().lerp(stops[hi], ci - lo);
  };

  const flat = [];
  if (layer.color_by_field) {
    layer.rows.forEach(r => {
      const v = r[layer.color_by_field];
      if (Number.isFinite(v)) flat.push(v);
    });
  }
  if (layer.time_color_by_field) {
    layer.rows.forEach(r => {
      const series = r[layer.time_color_by_field];
      if (Array.isArray(series)) series.forEach(v => Number.isFinite(v) && flat.push(v));
    });
  }
  const vmin = layer.vmin != null ? layer.vmin
    : (flat.length ? Math.min(...flat) : 0);
  const vmax = layer.vmax != null ? layer.vmax
    : (flat.length ? Math.max(...flat) : 1);
  const logScale = !!layer.log_scale;
  const logMin = logScale ? Math.log10(Math.max(vmin, Number.MIN_VALUE)) : 0;
  const logMax = logScale ? Math.log10(Math.max(vmax, Number.MIN_VALUE)) : 1;
  const valueToHex = (v) => {
    if (!Number.isFinite(v)) return '#888888';
    let t;
    if (logScale) {
      if (v <= 0) return '#888888';
      t = (Math.log10(v) - logMin) / (logMax - logMin || 1);
    } else {
      t = (v - vmin) / (vmax - vmin || 1);
    }
    return '#' + stopAt(t).getHexString();
  };

  return (row) => {
    if (layer.static_color) {
      return { baseHex: layer.static_color, timeColor: null };
    }
    if (layer.time_color_by_field) {
      const series = row[layer.time_color_by_field];
      if (Array.isArray(series)) {
        const timeColor = series.map(v => valueToHex(v));
        const initStep = TM.currentStep >= 0 ? TM.currentStep : timeColor.length - 1;
        return { baseHex: timeColor[initStep], timeColor };
      }
    }
    if (layer.color_by_field) {
      const v = row[layer.color_by_field];
      return { baseHex: valueToHex(v), timeColor: null };
    }
    if (layer.category_field && layer.color_map) {
      const k = row._color_key;
      return { baseHex: layer.color_map[k] || '#f5c542', timeColor: null };
    }
    // Pre-computed per-step hex (rare standalone case)
    if (Array.isArray(row.timeColor) && row.timeColor.length) {
      return { baseHex: row.timeColor[row.timeColor.length - 1], timeColor: row.timeColor };
    }
    return { baseHex: '#f5c542', timeColor: null };
  };
};

// ── Point layer (instanced) ──────────────────────────────────────────

const renderPoints = (layer, layerIdx, scene) => {
  const rows = layer.rows;
  if (rows.length === 0) return;

  // Resolve per-row shape: shape_by → shape_map[row._shape_key], else style.
  const resolveShape = (row) => {
    if (layer.shape_by_field && layer.shape_map) {
      return layer.shape_map[row._shape_key] || layer.style;
    }
    return layer.style;
  };

  // Binned + auto-sized: size the cell shape to fill its grid cell. The bin
  // reports the cell's geographic size (degrees); convert to world units via
  // the region's linear projection (matches geoToLocal). Mutate the shape
  // dict(s) in place before the geometry builders run — resolution drives
  // the size, the region only supplies scale. An explicit style= opts out
  // (autosize is false then).
  if (layer.bin && layer.bin.autosize) {
    const wPerLon = REGION.terrain_w / (REGION.lon_max - REGION.lon_min);
    const wPerLat = REGION.terrain_d / (REGION.lat_max - REGION.lat_min);
    const wDeg = layer.bin.cell_w_deg, hDeg = layer.bin.cell_h_deg;
    const fill = (shape) => {
      if (!shape) return;
      if (shape.kind === 'box') {
        shape.width = wDeg * wPerLon;
        shape.depth = hDeg * wPerLat;
      } else {
        // hexagon / cylinder / cone: circular footprint, single radius.
        shape.radius = (wDeg * wPerLon + hDeg * wPerLat) / 2;
      }
    };
    fill(layer.style);
    if (layer.shape_map) Object.values(layer.shape_map).forEach(fill);
  }

  // Register categories (categorical colour) so the legend filter UI sees
  // them at init time.
  if (layer.color_map) {
    Object.keys(layer.color_map).forEach(k => {
      if (!(k in TM.categoryFilters)) TM.categoryFilters[k] = true;
    });
  }

  // Group rows by shape kind (cylinder/box/pin/…) so each kind builds its
  // geometry once and instances together. Within a kind, the parameters
  // (radius, height, …) come from the first row's resolved shape — when
  // shape_by maps distinct kinds, the kind itself differs, so this groups
  // correctly. Distinct shapes of the same kind (e.g. two Cylinder sizes)
  // are not deduped: each row instances against the first kind it hits.
  // Tradeoff: keeps the renderer simple; not the common case.
  const groups = new Map();   // kind → {shape, rowIndices: [...]}
  rows.forEach((row, ri) => {
    const shape = resolveShape(row);
    if (!shape) return;
    const key = shape.kind;
    if (!groups.has(key)) groups.set(key, { shape, rowIndices: [] });
    groups.get(key).rowIndices.push(ri);
  });

  const colorPlan = buildColorPlan(layer);
  const mag = layer.magnitude;
  const magKind = mag ? mag.kind : 'none';

  // Canonical row keys hold the time series; ``value_field`` is the user's
  // source column name for the static value (stored under that name).
  const valueField = layer.value_field;

  // For Scale magnitude: derive global vMin/vMax of value/time-value.
  let valMin = 0, valMax = 1;
  if (magKind === 'scale') {
    const vals = [];
    rows.forEach(r => {
      if (valueField && Number.isFinite(r[valueField])) vals.push(r[valueField]);
      if (Array.isArray(r.timeValue)) {
        r.timeValue.forEach(v => Number.isFinite(v) && vals.push(v));
      }
    });
    if (vals.length) {
      valMin = Math.min(...vals);
      valMax = Math.max(...vals);
    }
  }

  groups.forEach(({ shape, rowIndices }, kind) => {
    if (kind === 'model') {
      renderModelGroup(layer, layerIdx, scene, shape, rowIndices.map(i => rows[i]));
      return;
    }
    const builder = SHAPE_BUILDERS[kind];
    if (!builder) {
      console.warn(`Unknown shape kind: ${kind}`);
      return;
    }
    const parts = builder(shape);

    if (magKind === 'stack') {
      renderStackGroup(layer, layerIdx, scene, shape, parts, rowIndices, rows, colorPlan, mag);
    } else {
      renderSingleGroup(layer, layerIdx, scene, shape, parts, rowIndices, rows, colorPlan,
                        magKind, valueField, valMin, valMax);
    }
  });
};

// ── One instance per row (Scale or no magnitude) ─────────────────────

const renderSingleGroup = (layer, layerIdx, scene, shape, parts, rowIndices, rows,
                           colorPlan, magKind, valueField, valMin, valMax) => {
  const count = rowIndices.length;
  const mag = layer.magnitude;

  // For Scale: each row's static scaleY = base + (max - base) * t
  const scaleFromValue = (v) => {
    if (!mag || mag.kind !== 'scale') return 1;
    if (!Number.isFinite(v)) return mag.base / Math.max(shapeHeight(shape), 1);
    const t = (v - valMin) / (valMax - valMin || 1);
    const target = mag.base + (mag.max - mag.base) * Math.max(0, Math.min(1, t));
    return target / Math.max(shapeHeight(shape), 0.0001);
  };

  // Build one InstancedMesh per part of the shape (composites have 2-3).
  const partMeshes = parts.map(part => {
    const mesh = new THREE.InstancedMesh(part.geo, part.mat, count);
    mesh.castShadow = !!part.castShadow;
    return mesh;
  });

  const partItems = parts.map(() => []);
  const tooltipRows = new Array(count);

  rowIndices.forEach((ri, ii) => {
    const row = rows[ri];
    const p = geoToLocal(row.lon, row.lat);
    const yTerrain = Math.max(getTerrainY(p.x, p.z), 0.1);
    const { baseHex, timeColor } = colorPlan(row);
    _col.set(baseHex);

    // Per-row scale (Scale magnitude only affects the scalable part).
    let scaleY = 1;
    let timeScale = null;
    if (magKind === 'scale') {
      const staticV = valueField ? row[valueField] : null;
      const tvSeries = row.timeValue;
      if (Array.isArray(tvSeries)) {
        timeScale = tvSeries.map(v => scaleFromValue(v));
        const initStep = TM.currentStep >= 0 ? TM.currentStep : timeScale.length - 1;
        scaleY = timeScale[initStep];
      } else if (Number.isFinite(staticV)) {
        scaleY = scaleFromValue(staticV);
      }
    }

    parts.forEach((part, pi) => {
      const partScaleY = part.scalable ? scaleY : 1;
      _pos.set(p.x, yTerrain + (part.scalable ? (part.offsetY * scaleY) : part.offsetY), p.z);
      _scl.set(1, partScaleY, 1);
      _mat4.compose(_pos, part.baseQuat || _quat, _scl);
      partMeshes[pi].setMatrixAt(ii, _mat4);
      partMeshes[pi].setColorAt(ii, _col);
      // basePosition stores the scaleY=1 anchor (terrain + offsetY) so the
      // update path can re-derive any scaleY and keep the shape's base on the
      // terrain. The matrix above already uses the live scaleY for frame 0.
      const basePos = _pos.clone();
      if (part.scalable) basePos.y = yTerrain + part.offsetY;
      partItems[pi].push({
        basePosition: basePos,
        baseQuat: part.baseQuat ? part.baseQuat.clone() : null,
        heightOffset: part.scalable && part.height ? part.height : 0,
        staticScaleY: partScaleY,
        category: row._color_key || null,
        timeVisible: row.timeVisible || null,
        timeAppearsAt: row.timeAppearsAt != null ? row.timeAppearsAt : null,
        timeFadesAt: row.timeFadesAt != null ? row.timeFadesAt : null,
        fadedColor: layer.faded_color || null,
        baseColor: baseHex,
        timeColor: timeColor,
        timeScale: part.scalable ? timeScale : null,
        _lastScaleY: partScaleY, _wasVisible: true,
      });
    });

    tooltipRows[ii] = row;
  });

  parts.forEach((part, pi) => {
    scene.add(partMeshes[pi]);
    TM.instanceGroups.push({
      mesh: partMeshes[pi], items: partItems[pi], category: null, layerIdx,
    });
    // Only the first part registers as clickable for tooltips — avoids
    // duplicate hits when a composite has overlapping geometry.
    if (pi === 0) {
      TM.clickables.push({
        mesh: partMeshes[pi], rows: tooltipRows, instanced: true,
        tooltipFn: (row) => buildTooltipText(row, layer, valueField),
      });
    }
  });
};

// ── Stack magnitude: ziggurat of N units per row ─────────────────────

const renderStackGroup = (layer, layerIdx, scene, shape, parts, rowIndices, rows, colorPlan, mag) => {
  const valueField = layer.value_field;
  const fx = mag.footprint_x || 1;
  const fy = mag.footprint_y || 1;
  const blocksPerLayer = fx * fy;
  const halfX = (fx - 1) / 2;
  const halfZ = (fy - 1) / 2;
  const unitW = shapeFootprint(shape);
  const unitH = shapeHeight(shape) || unitW;

  // Resolve value_per_unit: either user-supplied, or derived as
  // max(value) / max_units across all rows in this group.
  let vpu = mag.value_per_unit;
  if (!(vpu > 0)) {
    const maxUnits = mag.max_units || 20;
    let vMax = 0;
    rowIndices.forEach(ri => {
      const row = rows[ri];
      if (valueField && Number.isFinite(row[valueField])) {
        vMax = Math.max(vMax, row[valueField]);
      }
      if (Array.isArray(row.timeValue)) {
        row.timeValue.forEach(v => {
          if (Number.isFinite(v)) vMax = Math.max(vMax, v);
        });
      }
    });
    vpu = vMax / maxUnits;
  }
  if (!(vpu > 0)) return;

  // Round-half-up: a row at value 0.5 * vpu gets 1 unit, below 0 → 0 units.
  // The threshold (n + 0.5) * vpu matches the time-series step path.
  const unitCounts = rowIndices.map(ri => {
    const row = rows[ri];
    if (valueField && Number.isFinite(row[valueField])) {
      return Math.max(0, Math.floor(row[valueField] / vpu + 0.5));
    }
    if (Array.isArray(row.timeValue)) {
      const finalV = row.timeValue[row.timeValue.length - 1];
      if (Number.isFinite(finalV)) {
        return Math.max(0, Math.floor(finalV / vpu + 0.5));
      }
    }
    return 0;
  });

  const totalUnits = unitCounts.reduce((a, b) => a + b, 0);
  if (totalUnits === 0) return;

  // Stack only uses the first scalable part (primitives have exactly one).
  const part = parts.find(p => p.scalable) || parts[0];
  const mat = part.mat;
  const mesh = new THREE.InstancedMesh(part.geo, mat, totalUnits);
  mesh.castShadow = !!part.castShadow;

  const blockItems = [];
  const unitRows = new Array(totalUnits);
  let bi = 0;

  rowIndices.forEach((ri, ii) => {
    const row = rows[ri];
    const p = geoToLocal(row.lon, row.lat);
    const yTerrain = Math.max(getTerrainY(p.x, p.z), 0.1);
    const numUnits = unitCounts[ii];
    if (numUnits === 0) return;

    const { baseHex, timeColor } = colorPlan(row);
    _col.set(baseHex);

    const hasTV = Array.isArray(row.timeValue);
    const userVisible = row.timeVisible || null;

    for (let n = 0; n < numUnits; n++) {
      const yLayer = Math.floor(n / blocksPerLayer);
      const inLayer = n % blocksPerLayer;
      const gx = (inLayer % fx) - halfX;
      const gz = Math.floor(inLayer / fx) - halfZ;
      _pos.set(
        p.x + gx * unitW,
        yTerrain + part.offsetY + yLayer * unitH,
        p.z + gz * unitW,
      );
      _mat4.compose(_pos, part.baseQuat || _quat, new THREE.Vector3(1, 1, 1));
      mesh.setMatrixAt(bi, _mat4);
      mesh.setColorAt(bi, _col);

      let perUnitStatus = userVisible;
      if (hasTV) {
        const threshold = (n + 0.5) * vpu;
        const thStatus = row.timeValue.map(v => v >= threshold);
        perUnitStatus = userVisible
          ? thStatus.map((b, k) => b && !!userVisible[k])
          : thStatus;
      }

      blockItems.push({
        basePosition: _pos.clone(),
        baseQuat: part.baseQuat ? part.baseQuat.clone() : null,
        category: row._color_key || null,
        timeVisible: perUnitStatus,
        timeColor: timeColor,
        baseColor: baseHex,
        _lastScaleY: 1, _wasVisible: true,
      });
      unitRows[bi] = row;
      bi++;
    }

    if (layer.show_flags !== false && row.label) {
      const topLayer = Math.ceil(numUnits / blocksPerLayer);
      const stackTop = yTerrain + topLayer * unitH;
      const finalV = valueField ? row[valueField]
        : (hasTV ? row.timeValue[row.timeValue.length - 1] : 0);
      const canvas = document.createElement('canvas');
      canvas.width = 128; canvas.height = 64;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = STYLE.ui_bg;
      ctx.fillRect(0, 0, 128, 64);
      ctx.strokeStyle = baseHex;
      ctx.lineWidth = 3;
      ctx.strokeRect(2, 2, 124, 60);
      ctx.fillStyle = STYLE.ui_text_color;
      ctx.font = 'bold 20px monospace';
      ctx.textAlign = 'center';
      ctx.fillText(String(row.label), 64, 28);
      ctx.font = '16px monospace';
      ctx.fillStyle = baseHex;
      ctx.fillText((layer.prefix || '') + finalV + (layer.unit || ''), 64, 50);
      const flag = new THREE.Mesh(
        new THREE.PlaneGeometry(1.2, 0.6),
        new THREE.MeshStandardMaterial({
          map: new THREE.CanvasTexture(canvas),
          transparent: true, side: THREE.DoubleSide, roughness: 0.9,
        })
      );
      flag.position.set(p.x + fx * unitW * 0.5 + 0.8, stackTop + 0.5, p.z);
      scene.add(flag);
      TM.clickables.push({
        mesh: flag, instanced: false,
        info: { tooltip: String(row.label) + '\n' + (layer.prefix || '') + finalV + (layer.unit || '') },
      });
    }
  });

  scene.add(mesh);
  TM.instanceGroups.push({ mesh, items: blockItems, layerIdx });
  TM.clickables.push({
    mesh, rows: unitRows, instanced: true,
    tooltipFn: (row) => buildTooltipText(row, layer, valueField),
  });
};

// ── Model group (GLTF/GLB instanced) ─────────────────────────────────

const renderModelGroup = (layer, layerIdx, scene, shape, modelRows) => {
  // shape carries model_b64 (inline) or model_url (dist mode).
  const loader = new THREE.GLTFLoader();
  const onParsed = (gltf) => {
    const template = gltf.scene;
    const bbox = new THREE.Box3().setFromObject(template);
    const size = new THREE.Vector3();
    bbox.getSize(size);
    const maxDim = Math.max(size.x, size.y, size.z) || 1;
    const normScale = 1 / maxDim;
    const rotY = shape.rotation_y || 0;

    const childMeshes = [];
    template.traverse(child => { if (child.isMesh) childMeshes.push(child); });

    childMeshes.forEach(child => {
      const instMesh = new THREE.InstancedMesh(child.geometry, child.material, modelRows.length);
      instMesh.castShadow = true;
      instMesh.receiveShadow = true;
      const items = [];
      modelRows.forEach((row, i) => {
        const p = geoToLocal(row.lon, row.lat);
        const y = Math.max(getTerrainY(p.x, p.z), 0.1);
        const s = normScale;
        const placementMat = new THREE.Matrix4().compose(
          new THREE.Vector3(p.x, y, p.z),
          new THREE.Quaternion().setFromEuler(new THREE.Euler(0, rotY, 0)),
          new THREE.Vector3(s, s, s),
        );
        const instanceMat = new THREE.Matrix4().multiplyMatrices(placementMat, child.matrix);
        instMesh.setMatrixAt(i, instanceMat);
        items.push({
          basePosition: new THREE.Vector3(p.x, y, p.z),
          category: row._color_key || null,
          timeVisible: row.timeVisible || null,
          timeAppearsAt: row.timeAppearsAt != null ? row.timeAppearsAt : null,
          _lastScaleY: 1, _wasVisible: true,
        });
      });
      scene.add(instMesh);
      TM.instanceGroups.push({ mesh: instMesh, items, layerIdx });
    });
  };

  if (shape.model_url) {
    loader.load(shape.model_url, onParsed,
                undefined,
                err => console.error('Failed to load model:', err));
  } else if (shape.model_b64) {
    const binaryStr = atob(shape.model_b64);
    const bytes = new Uint8Array(binaryStr.length);
    for (let i = 0; i < binaryStr.length; i++) bytes[i] = binaryStr.charCodeAt(i);
    loader.parse(bytes.buffer, '', onParsed,
                 err => console.error('Failed to parse model:', err));
  }
};

// ── Tooltip text builder ─────────────────────────────────────────────

const buildTooltipText = (row, layer, valueField) => {
  const step = TM.currentStep;
  const hasTL = CONFIG.timestamps && CONFIG.timestamps.length > 0;
  const live = hasTL && step >= 0;
  let value = null;
  if (live && Array.isArray(row.timeValue)) {
    value = row.timeValue[step];
  } else if (valueField && row[valueField] != null) {
    value = row[valueField];
  }
  const yearTag = live ? ` (${CONFIG.timestamps[step]})` : '';
  const tipExtras = Object.keys(row)
    .filter(k => k.startsWith('tooltip_'))
    .map(k => {
      const v = row[k];
      const val = Array.isArray(v) ? (live ? v[step] : v[v.length - 1]) : v;
      const name = k.slice('tooltip_'.length).replace(/_/g, ' ');
      return `${name}: ${val}`;
    });
  const head = (row.label || '') + yearTag;
  const fmt = (v) => (Math.round(v * 10) / 10).toString();
  const body = value != null ? ((layer.prefix || '') + fmt(value) + (layer.unit || '')) : '';
  return [head, body, ...tipExtras].filter(Boolean).join('\n');
};

// ── Choropleth layer (per-region polygon meshes over terrain) ───────

const renderChoropleth = (layer, layerIdx, scene) => {
  const geojson = layer.geojson;
  if (!geojson || !Array.isArray(geojson.features)) {
    console.warn('Choropleth: geojson has no features');
    return;
  }

  const stops = (layer.color_stops || ['#888888']).map(c => new THREE.Color(c));
  const stopAt = (t) => {
    const tc = clamp(t, 0, 1);
    const ci = tc * (stops.length - 1);
    const lo = Math.floor(ci), hi = Math.min(lo + 1, stops.length - 1);
    return stops[lo].clone().lerp(stops[hi], ci - lo);
  };

  // Build row lookup by region_id. Use the data-side column name the
  // user supplied so each row carries the id under that key.
  const rowsByRegionId = new Map();
  layer.rows.forEach(row => {
    const id = row[layer.region_id_field];
    if (id != null) rowsByRegionId.set(id, row);
  });

  // Flatten all values (static + time-varying) to derive vmin/vmax when
  // not user-supplied. log_scale operates on the raw values: callers
  // pass data-space vmin/vmax and we transform inside valueToColor.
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

  const vmin = layer.vmin != null ? layer.vmin : (flat.length ? Math.min(...flat) : 0);
  const vmax = layer.vmax != null ? layer.vmax : (flat.length ? Math.max(...flat) : 1);
  const logScale = !!layer.log_scale;
  const logMin = logScale ? Math.log10(Math.max(vmin, Number.MIN_VALUE)) : 0;
  const logMax = logScale ? Math.log10(Math.max(vmax, Number.MIN_VALUE)) : 1;
  const missingColor = new THREE.Color(layer.missing_color || '#444444');

  const valueToColor = (v) => {
    if (!Number.isFinite(v)) return missingColor.clone();
    if (logScale) {
      if (v <= 0) return missingColor.clone();
      return stopAt((Math.log10(v) - logMin) / (logMax - logMin || 1));
    }
    return stopAt((v - vmin) / (vmax - vmin || 1));
  };

  const lookupRow = (feature) => {
    // Prefer the caller-named id field in properties (the documented
    // contract), falling back to the RFC 7946 top-level feature.id. The
    // property must win: geopandas' __geo_interface__ stamps feature.id
    // with the row index, which would otherwise shadow the real key.
    const props = feature.properties || {};
    let fid = props[layer.geojson_id_field];
    if (fid == null) fid = feature.id;
    return fid != null ? rowsByRegionId.get(fid) : null;
  };

  let unmatched = 0;
  let nonPolygon = 0;

  geojson.features.forEach(feature => {
    const row = lookupRow(feature);
    if (!row) unmatched++;

    const geom = feature.geometry;
    if (!geom) { nonPolygon++; return; }

    let polygons;
    if (geom.type === 'Polygon') {
      polygons = [geom.coordinates];
    } else if (geom.type === 'MultiPolygon') {
      polygons = geom.coordinates;
    } else {
      nonPolygon++;
      return;
    }

    // Compute timeColor (shared across submeshes) + initial static colour.
    let timeColor = null;
    let initialColor;
    if (row && layer.time_value_field && Array.isArray(row[layer.time_value_field])) {
      const series = row[layer.time_value_field];
      timeColor = series.map(v => '#' + valueToColor(v).getHexString());
      const initStep = TM.currentStep >= 0 ? TM.currentStep : timeColor.length - 1;
      initialColor = new THREE.Color(timeColor[initStep]);
    } else if (row && layer.value_field != null) {
      initialColor = valueToColor(row[layer.value_field]);
    } else {
      initialColor = missingColor.clone();
    }

    polygons.forEach(rings => {
      // rings[0] = exterior coords, rings[1..] = hole coords.
      // Both are arrays of [lon, lat] pairs.
      const exterior = rings[0];
      if (!Array.isArray(exterior) || exterior.length < 3) return;

      const shape = new THREE.Shape();
      exterior.forEach((coord, i) => {
        const p = geoToLocal(coord[0], coord[1]);
        // Shape-XY = (worldX, worldZ); we re-target Y to terrain after triangulation.
        if (i === 0) shape.moveTo(p.x, p.z);
        else shape.lineTo(p.x, p.z);
      });

      for (let h = 1; h < rings.length; h++) {
        const holeCoords = rings[h];
        if (!Array.isArray(holeCoords) || holeCoords.length < 3) continue;
        const hole = new THREE.Path();
        holeCoords.forEach((coord, i) => {
          const p = geoToLocal(coord[0], coord[1]);
          if (i === 0) hole.moveTo(p.x, p.z);
          else hole.lineTo(p.x, p.z);
        });
        shape.holes.push(hole);
      }

      const geo = new THREE.ShapeGeometry(shape);
      // ShapeGeometry vertices are (shapeX, shapeY, 0). Re-target so the
      // mesh sits on the XZ ground plane with Y sampled from terrain.
      // shapeX → worldX, shapeY → worldZ, terrainY + offset → worldY.
      const positions = geo.attributes.position;
      const offset = layer.elevation_offset != null ? layer.elevation_offset : 0.05;
      for (let i = 0; i < positions.count; i++) {
        const sx = positions.getX(i);
        const sy = positions.getY(i);
        const ty = getTerrainY(sx, sy);
        positions.setXYZ(i, sx, ty + offset, sy);
      }
      positions.needsUpdate = true;
      geo.computeVertexNormals();

      const material = new THREE.MeshStandardMaterial({
        color: initialColor.clone(),
        transparent: true,
        opacity: layer.opacity != null ? layer.opacity : 0.75,
        depthWrite: false,
        side: THREE.DoubleSide,
        roughness: 0.85,
        metalness: 0.0,
      });
      const mesh = new THREE.Mesh(geo, material);
      mesh.receiveShadow = false;
      scene.add(mesh);

      if (timeColor) {
        TM.timed.push({ mesh, timeColor });
      }
    });
  });

  if (unmatched > 0) {
    console.warn(`Choropleth: ${unmatched} feature(s) had no matching row in data`);
  }
  if (nonPolygon > 0) {
    console.warn(`Choropleth: ${nonPolygon} feature(s) skipped (non-polygon or no geometry)`);
  }
};

// ── Label layer (not instanced — unique textures) ────────────────────

const renderLabels = (layer, layerIdx, scene) => {
  const flat = !!layer.flat;
  layer.rows.forEach(row => {
    const p = geoToLocal(row.lon, row.lat);
    const y = Math.max(getTerrainY(p.x, p.z), 0) + layer.offset_y;
    const canvas = document.createElement('canvas');
    // Flat-on-map labels need a vertically centred glyph so the rendered
    // strip looks the same top-to-bottom; the legacy billboard path keeps
    // its baseline at y=42 to match prior visuals.
    canvas.width = 256; canvas.height = 64;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = layer.color;
    ctx.font = layer.font_size + 'px monospace';
    ctx.textAlign = 'center';
    ctx.textBaseline = flat ? 'middle' : 'alphabetic';
    ctx.fillText(row.text || '', 128, flat ? 32 : 42);
    const sprite = new THREE.Mesh(
      new THREE.PlaneGeometry(3, 0.75),
      new THREE.MeshBasicMaterial({
        map: new THREE.CanvasTexture(canvas),
        transparent: true, side: THREE.DoubleSide, depthWrite: false,
      })
    );
    sprite.position.set(p.x, y, p.z);
    if (flat) {
      // Lay the plane on the terrain plane. terramap maps +lat to -Z, so
      // the texture's V=1 edge points north after this rotation and the
      // text reads right-side-up from the default overhead camera.
      sprite.rotation.x = -Math.PI / 2;
    }
    scene.add(sprite);
    if (Array.isArray(row.timeVisible)) {
      TM.timedVis.push({ mesh: sprite, timeVisible: row.timeVisible });
    }
  });
};

// ── Dispatch all layers ──────────────────────────────────────────────

const renderAllLayers = (scene) => {
  LAYERS.forEach((layer, idx) => {
    switch (layer.type) {
      case 'points':     renderPoints(layer, idx, scene);     break;
      case 'choropleth': renderChoropleth(layer, idx, scene); break;
      case 'labels':     renderLabels(layer, idx, scene);     break;
    }
  });
};
