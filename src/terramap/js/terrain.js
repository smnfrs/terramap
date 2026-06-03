// ── Continent masks (procedural fallback) ────────────────────────────

const europeMask = (nx, ny) => {
  let land = 0;
  const cx = 0.5, cy = 0.55;
  const dx = (nx - cx) / 0.55, dy = (ny - cy) / 0.52;
  land = smoothstep(1.0, 0.7, Math.sqrt(dx * dx + dy * dy));
  land *= (1 - smoothstep(0.25 + ny * 0.15, 0.15, nx) * 0.95);
  const medY = 0.2 + 0.05 * Math.sin(nx * 8);
  land *= (1 - smoothstep(0.12, 0.05, Math.abs(ny - medY))
    * smoothstep(0.2, 0.5, nx) * smoothstep(0.85, 0.7, nx) * 0.85);
  if (nx < 0.35 && ny < 0.35 && ny > 0.05) {
    const d = Math.sqrt(((nx - 0.2) / 0.15) ** 2 + ((ny - 0.2) / 0.18) ** 2);
    land = Math.max(land, smoothstep(1.2, 0.6, d) * 0.9);
  }
  const itX = 0.48 + ny * 0.08, itD = Math.abs(nx - itX) / 0.04;
  land = Math.max(land, smoothstep(1.5, 0.3, itD) * smoothstep(0.35, 0.28, ny) * smoothstep(0.08, 0.15, ny) * 0.85);
  if (ny > 0.65 && nx > 0.3 && nx < 0.6) {
    const d = Math.sqrt(((nx - 0.42) / 0.12) ** 2 + ((ny - 0.82) / 0.2) ** 2);
    land = Math.max(land, smoothstep(1.2, 0.5, d) * 0.85);
  }
  land = Math.max(land, smoothstep(1.3, 0.5, Math.sqrt(((nx - 0.22) / 0.06) ** 2 + ((ny - 0.6) / 0.12) ** 2)) * 0.8);
  land = Math.max(land, smoothstep(1.2, 0.4, Math.sqrt(((nx - 0.14) / 0.04) ** 2 + ((ny - 0.58) / 0.06) ** 2)) * 0.75);
  land *= smoothstep(1.02, 0.95, ny);
  land *= smoothstep(-0.05, 0.05, ny);
  return clamp(land, 0, 1);
};

const genericMask = (nx, ny) => {
  const b = 0.05;
  return smoothstep(0, b, nx) * smoothstep(1, 1 - b, nx) * smoothstep(0, b, ny) * smoothstep(1, 1 - b, ny);
};

const getMask = (name) => name === 'Europe' ? europeMask : genericMask;

// ── Geo ↔ local coordinate conversion ────────────────────────────────

const geoToLocal = (lon, lat) => {
  const nx = (lon - REGION.lon_min) / (REGION.lon_max - REGION.lon_min);
  const ny = (lat - REGION.lat_min) / (REGION.lat_max - REGION.lat_min);
  return { x: (nx - 0.5) * REGION.terrain_w, z: -(ny - 0.5) * REGION.terrain_d };
};

// ── Height computation ───────────────────────────────────────────────

let _activeMask = null;
let _heightmapData = null;  // { width, height, data } from baked PNG
let _heightScale = 4.0;
let _oceanPedestalDepth = -0.1;  // overridden from CONFIG.assets at load time

// Sample baked heightmap (bilinear interpolation). Returns the raw
// normalised [0,1] value so callers can threshold before scaling.
const sampleHeightmap = (nx, ny) => {
  if (!_heightmapData) return 0;
  const hm = _heightmapData;
  const fx = nx * (hm.width - 1);
  const fy = (1 - ny) * (hm.height - 1); // flip Y
  const ix = Math.floor(fx), iy = Math.floor(fy);
  const dx = fx - ix, dy = fy - iy;
  const sample = (sx, sy) => {
    const cx = clamp(sx, 0, hm.width - 1);
    const cy = clamp(sy, 0, hm.height - 1);
    return hm.data[(cy * hm.width + cx) * 4] / 255; // R channel
  };
  return lerp(
    lerp(sample(ix, iy), sample(ix + 1, iy), dx),
    lerp(sample(ix, iy + 1), sample(ix + 1, iy + 1), dx),
    dy
  );
};

// Pre-scale [0,1] threshold for "this is ocean, push below the water plane".
// Compare against the unscaled value so the cutoff stays at ~byte 1 regardless
// of height_scale (was a post-scale 0.02 cutoff, which clipped real lowlands
// flat whenever height_scale was small — produced mesa-with-plateau artefacts
// on low-relief regions like the UK and Germany).
const _OCEAN_THRESHOLD = 0.005;

const computeHeightProcedural = (nx, ny, mask) => {
  const m = mask(nx, ny);
  if (m < 0.3) return -0.1;
  const noise = fbm(nx * 6 + 3.7, ny * 6 + 1.2, 5);
  const mtn   = fbm(nx * 12 + 0.3, ny * 12 + 5.1, 4);
  let boost = 0;
  if (REGION.name === 'Europe') {
    boost += smoothstep(1, 0.3, Math.sqrt(((nx - 0.48) / 0.12) ** 2 + ((ny - 0.38) / 0.04) ** 2)) * 0.6;
    boost += smoothstep(1, 0.3, Math.sqrt(((nx - 0.28) / 0.08) ** 2 + ((ny - 0.3) / 0.02) ** 2)) * 0.4;
    const sd = Math.abs(nx - 0.38) / 0.04;
    boost += smoothstep(1.5, 0.3, sd) * smoothstep(0.65, 0.75, ny) * smoothstep(0.95, 0.85, ny) * 0.5;
  }
  let h = (noise * 0.6 + mtn * boost) * m * 4.0;
  if (m > 0.2 && m < 0.5) h = lerp(-0.1, h, smoothstep(0.2, 0.5, m));
  return h;
};

const computeHeight = (nx, ny, mask) => {
  if (_heightmapData) {
    const v = sampleHeightmap(nx, ny);
    return v > _OCEAN_THRESHOLD ? v * _heightScale : _oceanPedestalDepth;
  }
  return computeHeightProcedural(nx, ny, mask);
};

const getTerrainY = (wx, wz) => {
  const nx = (wx / REGION.terrain_w) + 0.5;
  const ny = (-wz / REGION.terrain_d) + 0.5;
  return Math.max(computeHeight(nx, ny, _activeMask), 0);
};

// ── Load baked heightmap ─────────────────────────────────────────────

const loadHeightmap = () => {
  return new Promise((resolve) => {
    if (!CONFIG.assets || !CONFIG.assets.heightmap) {
      resolve(null);
      return;
    }
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement('canvas');
      canvas.width = img.width;
      canvas.height = img.height;
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0);
      _heightmapData = {
        width: img.width,
        height: img.height,
        data: ctx.getImageData(0, 0, img.width, img.height).data,
      };
      _heightScale = CONFIG.assets.height_scale || 4.0;
      if (CONFIG.assets.ocean_pedestal_depth != null) {
        _oceanPedestalDepth = CONFIG.assets.ocean_pedestal_depth;
      }
      resolve(_heightmapData);
    };
    img.onerror = () => resolve(null);
    // Support both inline base64 and URL
    img.src = CONFIG.assets.heightmap;
  });
};

// ── Terrain mesh builder ─────────────────────────────────────────────

const buildTerrain = (scene) => {
  const segX = CONFIG.terrain_segments_x || 600;
  const segZ = CONFIG.terrain_segments_z || 500;
  const geo = new THREE.PlaneGeometry(REGION.terrain_w, REGION.terrain_d, segX, segZ);
  geo.rotateX(-Math.PI / 2);

  const mask = getMask(REGION.name);
  _activeMask = mask;
  const tc = STYLE.terrain_colors;
  const positions = geo.attributes.position;
  const colors = new Float32Array(positions.count * 3);

  for (let i = 0; i < positions.count; i++) {
    const x = positions.getX(i), z = positions.getZ(i);
    const nx = (x / REGION.terrain_w) + 0.5;
    const ny = (-z / REGION.terrain_d) + 0.5;
    const m = _heightmapData ? (sampleHeightmap(nx, ny) > _OCEAN_THRESHOLD ? 1 : 0) : mask(nx, ny);
    const h = computeHeight(nx, ny, mask);
    positions.setY(i, h);

    const noise = fbm(nx * 6 + 3.7, ny * 6 + 1.2, 5);
    let r, g, b;
    if (m < 0.3)       { [r, g, b] = tc.water; }
    else if (h < 0.3)  { r = tc.lowland[0] + noise * 0.08; g = tc.lowland[1] + noise * 0.1;  b = tc.lowland[2] + noise * 0.05; }
    else if (h < 1.2)  { const t = (h - 0.3) / 0.9;  r = lerp(tc.lowland[0], tc.hills[0], t); g = lerp(tc.lowland[1], tc.hills[1], t); b = lerp(tc.lowland[2], tc.hills[2], t); }
    else if (h < 2.5)  { const t = (h - 1.2) / 1.3;  r = lerp(tc.hills[0], tc.mountain[0], t); g = lerp(tc.hills[1], tc.mountain[1], t); b = lerp(tc.hills[2], tc.mountain[2], t); }
    else               { [r, g, b] = tc.peak; }
    colors[i * 3] = r; colors[i * 3 + 1] = g; colors[i * 3 + 2] = b;
  }

  // If baked texture exists, use it instead of vertex colours
  let material;
  if (CONFIG.assets && CONFIG.assets.texture) {
    const texLoader = new THREE.TextureLoader();
    const tex = texLoader.load(CONFIG.assets.texture);
    tex.minFilter = THREE.LinearMipMapLinearFilter;
    tex.magFilter = THREE.LinearFilter;
    // alphaTest discards sea pixels (which the bake leaves at alpha=0) so the
    // water plane below is visible. Without this, the textured terrain
    // pedestal at y=-0.1 hides the water at y=-0.15 as opaque RGB(0,0,0).
    material = new THREE.MeshStandardMaterial({
      // alphaTest 0.85: bilinear filtering blends land (alpha 255) with
      // ocean (alpha 0) across the coast, producing fragments of
      // intermediate alpha. A low threshold (e.g. 0.4) renders these as
      // land, creating a halo extending ~1 texel past the true coast.
      map: tex, alphaTest: 0.85,
      roughness: STYLE.terrain_roughness, metalness: 0.05,
    });
  } else {
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    material = new THREE.MeshStandardMaterial({
      vertexColors: true, roughness: STYLE.terrain_roughness, metalness: 0.05,
    });
  }

  geo.computeVertexNormals();
  const mesh = new THREE.Mesh(geo, material);
  mesh.castShadow = true; mesh.receiveShadow = true;
  scene.add(mesh);
  return mesh;
};

// ── Grid lines ───────────────────────────────────────────────────────

const buildGrid = (scene) => {
  const mat = new THREE.LineBasicMaterial({ color: '#ffffff', transparent: true, opacity: STYLE.grid_opacity });
  const gridStep = CONFIG.grid_step || 5;
  for (let lon = REGION.lon_min; lon <= REGION.lon_max; lon += gridStep) {
    const pts = [];
    for (let lat = REGION.lat_min; lat <= REGION.lat_max; lat += 1) {
      const p = geoToLocal(lon, lat);
      pts.push(new THREE.Vector3(p.x, Math.max(getTerrainY(p.x, p.z) + 0.05, 0.02), p.z));
    }
    scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), mat));
  }
  for (let lat = REGION.lat_min; lat <= REGION.lat_max; lat += gridStep) {
    const pts = [];
    for (let lon = REGION.lon_min; lon <= REGION.lon_max; lon += 1) {
      const p = geoToLocal(lon, lat);
      pts.push(new THREE.Vector3(p.x, Math.max(getTerrainY(p.x, p.z) + 0.05, 0.02), p.z));
    }
    scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), mat));
  }
};
