// ── Scene setup ──────────────────────────────────────────────────────

const buildScene = (container) => {
  const W = container.clientWidth, H = container.clientHeight;

  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setSize(W, H);
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.1;
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(STYLE.background);
  scene.fog = new THREE.FogExp2(STYLE.fog_color, STYLE.fog_density);

  const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 300);

  scene.add(new THREE.AmbientLight(STYLE.ambient_color, STYLE.ambient_intensity));

  const sun = new THREE.DirectionalLight(STYLE.sun_color, STYLE.sun_intensity);
  sun.position.set(...STYLE.sun_position);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.camera.left = -50; sun.shadow.camera.right = 50;
  sun.shadow.camera.top = 40;  sun.shadow.camera.bottom = -40;
  sun.shadow.camera.near = 1;  sun.shadow.camera.far = 100;
  sun.shadow.bias = -0.001;
  scene.add(sun);

  const fill = new THREE.DirectionalLight(STYLE.fill_color, STYLE.fill_intensity);
  fill.position.set(-15, 10, -10);
  scene.add(fill);

  // Plain flat water plane, matched to terrain extent so the map edge is
  // a hard boundary against the dark scene background.
  const waterGeo = new THREE.PlaneGeometry(REGION.terrain_w, REGION.terrain_d);
  const waterMat = new THREE.MeshStandardMaterial({
    color: STYLE.water_color,
    metalness: 0.0,
    roughness: 0.5,
    transparent: true,
    opacity: STYLE.water_opacity,
  });
  const water = new THREE.Mesh(waterGeo, waterMat);
  water.rotation.x = -Math.PI / 2;
  water.position.y = (CONFIG.assets && CONFIG.assets.water_depth != null)
    ? CONFIG.assets.water_depth
    : -0.15;
  water.receiveShadow = true;
  scene.add(water);

  return { renderer, scene, camera, water };
};

// ── Camera controls ──────────────────────────────────────────────────

const initControls = (camera, renderer) => {
  const ctrl = {
    target: new THREE.Vector3(0, 0, -2),
    spherical: new THREE.Spherical(
      REGION.camera_distance,
      Math.PI * REGION.camera_phi,
      Math.PI * REGION.camera_theta
    ),
    dragging: false, rightDrag: false,
    lastMouse: { x: 0, y: 0 }, pinchDist: 0,
    keys: new Set(),
  };

  const updateCam = () => {
    ctrl.spherical.radius = clamp(ctrl.spherical.radius, 5, 120);
    ctrl.spherical.phi    = clamp(ctrl.spherical.phi, 0.15, Math.PI * 0.45);
    const off = new THREE.Vector3().setFromSpherical(ctrl.spherical);
    camera.position.copy(ctrl.target).add(off);
    camera.lookAt(ctrl.target);
  };
  updateCam();

  const el = renderer.domElement;

  el.addEventListener('pointerdown', e => {
    ctrl.dragging = true;
    ctrl.rightDrag = e.button === 2 || e.ctrlKey;
    ctrl.lastMouse = { x: e.clientX, y: e.clientY };
  });

  el.addEventListener('pointermove', e => {
    if (!ctrl.dragging) return false;
    const dx = e.clientX - ctrl.lastMouse.x, dy = e.clientY - ctrl.lastMouse.y;
    ctrl.lastMouse = { x: e.clientX, y: e.clientY };
    if (ctrl.rightDrag) {
      const ps = ctrl.spherical.radius * 0.002;
      const right = new THREE.Vector3();
      camera.getWorldDirection(right); right.y = 0; right.normalize();
      const fwd = right.clone();
      right.cross(camera.up).normalize();
      ctrl.target.add(right.multiplyScalar(-dx * ps));
      ctrl.target.add(fwd.multiplyScalar(dy * ps));
    } else {
      ctrl.spherical.theta -= dx * 0.005;
      ctrl.spherical.phi   -= dy * 0.005;
    }
    updateCam();
    return true;
  });

  el.addEventListener('pointerup', () => { ctrl.dragging = false; });
  el.addEventListener('wheel', e => {
    e.preventDefault();
    ctrl.spherical.radius *= 1 + e.deltaY * 0.001;
    updateCam();
  }, { passive: false });
  el.addEventListener('contextmenu', e => e.preventDefault());

  // Keyboard pan: WASD + arrow keys, strategy-game style. Window-scoped so
  // the canvas doesn't need focus, but skip when typing in form fields so
  // we don't hijack inputs.
  const PAN_KEYS = {
    w: 'fwd',    ArrowUp: 'fwd',
    s: 'back',   ArrowDown: 'back',
    a: 'left',   ArrowLeft: 'left',
    d: 'right',  ArrowRight: 'right',
  };
  const isTextInput = (target) =>
    target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable);

  window.addEventListener('keydown', e => {
    if (isTextInput(e.target)) return;
    const dir = PAN_KEYS[e.key];
    if (dir) {
      ctrl.keys.add(dir);
      e.preventDefault();
    }
  });
  window.addEventListener('keyup', e => {
    const dir = PAN_KEYS[e.key];
    if (dir) ctrl.keys.delete(dir);
  });
  window.addEventListener('blur', () => ctrl.keys.clear());

  const tickKeys = (dt) => {
    if (ctrl.keys.size === 0) return;
    // Speed scales with zoom so the map traverses at a similar visual pace
    // whether you're looking at all of Europe or zoomed into one country.
    const speed = ctrl.spherical.radius * 1.2 * dt;
    const fwd = new THREE.Vector3();
    camera.getWorldDirection(fwd); fwd.y = 0; fwd.normalize();
    const right = new THREE.Vector3().copy(fwd).cross(camera.up).normalize();
    if (ctrl.keys.has('fwd'))   ctrl.target.add(fwd.clone().multiplyScalar(speed));
    if (ctrl.keys.has('back'))  ctrl.target.add(fwd.clone().multiplyScalar(-speed));
    if (ctrl.keys.has('right')) ctrl.target.add(right.clone().multiplyScalar(speed));
    if (ctrl.keys.has('left'))  ctrl.target.add(right.clone().multiplyScalar(-speed));
    updateCam();
  };

  // Touch
  el.addEventListener('touchstart', e => {
    if (e.touches.length === 1) {
      ctrl.dragging = true; ctrl.rightDrag = false;
      ctrl.lastMouse = { x: e.touches[0].clientX, y: e.touches[0].clientY };
    } else if (e.touches.length === 2) {
      ctrl.dragging = true; ctrl.rightDrag = true;
      const dx = e.touches[0].clientX - e.touches[1].clientX;
      const dy = e.touches[0].clientY - e.touches[1].clientY;
      ctrl.pinchDist = Math.sqrt(dx * dx + dy * dy);
      ctrl.lastMouse = {
        x: (e.touches[0].clientX + e.touches[1].clientX) / 2,
        y: (e.touches[0].clientY + e.touches[1].clientY) / 2,
      };
    }
  }, { passive: false });

  el.addEventListener('touchmove', e => {
    e.preventDefault();
    if (e.touches.length === 1 && ctrl.dragging && !ctrl.rightDrag) {
      const dx = e.touches[0].clientX - ctrl.lastMouse.x;
      const dy = e.touches[0].clientY - ctrl.lastMouse.y;
      ctrl.lastMouse = { x: e.touches[0].clientX, y: e.touches[0].clientY };
      ctrl.spherical.theta -= dx * 0.005;
      ctrl.spherical.phi   -= dy * 0.005;
      updateCam();
    } else if (e.touches.length === 2) {
      const dx = e.touches[0].clientX - e.touches[1].clientX;
      const dy = e.touches[0].clientY - e.touches[1].clientY;
      const nd = Math.sqrt(dx * dx + dy * dy);
      ctrl.spherical.radius *= ctrl.pinchDist / nd;
      ctrl.pinchDist = nd;
      const mx = (e.touches[0].clientX + e.touches[1].clientX) / 2;
      const my = (e.touches[0].clientY + e.touches[1].clientY) / 2;
      const pdx = mx - ctrl.lastMouse.x, pdy = my - ctrl.lastMouse.y;
      ctrl.lastMouse = { x: mx, y: my };
      const ps = ctrl.spherical.radius * 0.002;
      const right = new THREE.Vector3();
      camera.getWorldDirection(right); right.y = 0; right.normalize();
      const fwd = right.clone(); right.cross(camera.up).normalize();
      ctrl.target.add(right.multiplyScalar(-pdx * ps));
      ctrl.target.add(fwd.multiplyScalar(pdy * ps));
      updateCam();
    }
  }, { passive: false });

  el.addEventListener('touchend', () => { ctrl.dragging = false; });
  return { ctrl, updateCam, tickKeys };
};
