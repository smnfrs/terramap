// ── Timeline controller ──────────────────────────────────────────────

const Timeline = {
  timestamps: [],
  currentIndex: 0,
  playing: false,
  speed: 1,            // steps per second
  _elapsed: 0,
  _lastTime: 0,

  init() {
    this.timestamps = CONFIG.timestamps || [];
    if (this.timestamps.length === 0) return;
    // CONFIG.timeline_start: integer index, or 'end' for the last step.
    // Useful for cumulative-style data where year 0 = empty map.
    const ts = CONFIG.timeline_start;
    if (ts === 'end') {
      this.currentIndex = this.timestamps.length - 1;
    } else if (typeof ts === 'number' && ts >= 0 && ts < this.timestamps.length) {
      this.currentIndex = ts | 0;
    } else {
      this.currentIndex = 0;
    }
    TM.currentStep = this.currentIndex;
    this._buildUI();
    this.update(0);
  },

  _buildUI() {
    const bar = document.getElementById('timeline');
    if (!bar || this.timestamps.length === 0) return;
    bar.style.display = 'flex';

    // Style here (not in setupUI) so the bar is themed immediately, even
    // if setupUI hasn't run yet (e.g. WebGL init failed downstream).
    if (typeof STYLE !== 'undefined') {
      bar.style.background = STYLE.ui_bg;
      bar.style.borderTop  = '1px solid ' + STYLE.ui_border;
      bar.style.color      = STYLE.ui_text_color;
    }

    const playBtn  = document.getElementById('tl-play');
    const slider   = document.getElementById('tl-slider');
    const label    = document.getElementById('tl-label');
    const speedBtn = document.getElementById('tl-speed');

    slider.min = 0;
    slider.max = this.timestamps.length - 1;
    slider.value = this.currentIndex;

    playBtn.addEventListener('click', () => {
      this.playing = !this.playing;
      playBtn.textContent = this.playing ? '⏸' : '▶';
    });

    slider.addEventListener('input', () => {
      this.currentIndex = parseInt(slider.value);
      TM.currentStep = this.currentIndex;
      this.update(0);
    });

    speedBtn.addEventListener('click', () => {
      const speeds = [0.5, 1, 2, 4, 8];
      const ci = speeds.indexOf(this.speed);
      this.speed = speeds[(ci + 1) % speeds.length];
      speedBtn.textContent = this.speed + 'x';
    });

    label.textContent = this.timestamps[0] || '';
  },

  tick(dt) {
    if (!this.playing || this.timestamps.length === 0) return;
    this._elapsed += dt * this.speed;
    const stepDuration = 1; // 1 second per step at 1x speed
    if (this._elapsed >= stepDuration) {
      this._elapsed -= stepDuration;
      this.currentIndex = (this.currentIndex + 1) % this.timestamps.length;
      TM.currentStep = this.currentIndex;
      this.update(0);
    }
  },

  update() {
    const slider = document.getElementById('tl-slider');
    const label  = document.getElementById('tl-label');
    if (slider) slider.value = this.currentIndex;
    if (label)  label.textContent = this.timestamps[this.currentIndex] || '';

    // Update all instanced objects
    updateInstances();

    // Update non-instanced timed meshes (choropleth fills, timed labels).
    updateTimed();
  },

  // Jump to a specific timestamp string
  goTo(timestamp) {
    const idx = this.timestamps.indexOf(timestamp);
    if (idx >= 0) {
      this.currentIndex = idx;
      TM.currentStep = idx;
      this.update();
    }
  },
};
