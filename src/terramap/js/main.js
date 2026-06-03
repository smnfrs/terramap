// ── Main ─────────────────────────────────────────────────────────────

(async function main() {
  const container = document.getElementById('canvas-wrap');

  // Initialise timeline first so the bar is visible even if something
  // downstream (WebGL context creation, heightmap fetch, etc.) throws.
  // It's safe to call before rendering: updateInstances() loops over an
  // empty TM.instanceGroups at this point and is a no-op.
  Timeline.init();

  // Load baked heightmap if available (before building terrain)
  await loadHeightmap();

  const { renderer, scene, camera, water } = buildScene(container);

  buildTerrain(scene);
  buildGrid(scene);
  renderAllLayers(scene);
  const controls = initControls(camera, renderer);
  setupUI(camera, renderer);

  // Apply current timeline step to the freshly-built instances.
  Timeline.update();

  // Resize handler
  window.addEventListener('resize', () => {
    const w = container.clientWidth, h = container.clientHeight;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
  });

  // Animation loop
  const clock = new THREE.Clock();
  (function animate() {
    requestAnimationFrame(animate);
    const dt = clock.getDelta();
    const t  = clock.getElapsedTime();

    // Subtle water bob
    water.position.y = -0.15 + Math.sin(t * 0.5) * 0.02;

    // Glow pulse on instanced glow meshes
    TM.instanceGroups.forEach(group => {
      if (group.isGlow && group.mesh.material) {
        group.mesh.material.emissiveIntensity = 0.4 + Math.sin(t * 2) * 0.3;
      }
    });

    // Keyboard pan
    controls.tickKeys(dt);

    // Timeline tick
    Timeline.tick(dt);

    // GLTF animation mixers
    TM.mixers.forEach(mixer => mixer.update(dt));

    renderer.render(scene, camera);
  })();
})();
