// The shore and lyre share a single audio clock that sleeps between visits.
const AudioEngine = window.AudioContext || window.webkitAudioContext;
const button = document.querySelector("[data-sound]");

function shore(context, output) {
  // Two channels of softened noise swell more slowly than the loop.
  const water = context.createBuffer(2, 22050 * 7, 22050);
  const smoothing = 0.89;
  let seed = 17;
  for (let channel = 0; channel < 2; channel++) {
    const samples = water.getChannelData(channel);
    let previous = 0;
    for (let i = 0; i < samples.length; i++) {
      seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
      previous = previous * smoothing + (seed / 2147483648 - 1) * (1 - smoothing);
      samples[i] = previous;
    }
    // Carry the filter's tail into the start so each lap is seamless.
    for (let i = 0; i < 128; i++) {
      previous *= smoothing;
      samples[i] += previous;
    }
  }
  const source = context.createBufferSource();
  source.buffer = water;
  source.loop = true;
  const body = context.createBiquadFilter();
  body.type = "highpass";
  body.frequency.value = 170;
  const surf = context.createGain();
  surf.gain.value = 0.075;
  source.connect(body).connect(surf).connect(output);

  const tide = context.createOscillator();
  const depth = context.createGain();
  tide.frequency.value = 0.096;
  depth.gain.value = 0.037;
  tide.connect(depth).connect(surf.gain);
  tide.start();
  source.start();
}

function lyre(context, output) {
  const strings = context.createPeriodicWave(
    new Float32Array(6), new Float32Array([0, 1, 0.46, 0.19, 0.07, 0.03])
  );
  const echo = context.createDelay();
  const reflection = context.createGain();
  echo.delayTime.value = 0.39;
  reflection.gain.value = 0.21;
  echo.connect(reflection).connect(output);
  reflection.connect(echo);

  // Time in seconds, semitones above D3. Schedule each phrase on the audio
  // clock so a busy frame or a suspended tab cannot disturb the rhythm.
  const score = [
    [0, 0], [0.64, 7], [1.28, 12], [3.2, 14], [4.48, 12],
    [8.32, 5], [8.96, 12], [10.24, 17], [12.16, 16], [12.8, 12],
    [16, 7], [17.28, 14], [18.56, 19], [21.12, 17], [21.76, 16],
    [25.6, 0], [26.24, 7], [27.52, 14], [29.44, 12]
  ];
  function phrase() {
    const start = context.currentTime + 0.18;
    for (const [offset, interval] of score) {
      const at = start + offset;
      const note = context.createOscillator();
      note.setPeriodicWave(strings);
      note.frequency.value = 146.83 * 2 ** (interval / 12);
      const envelope = context.createGain();
      const level = 0.087 - interval * 0.002;
      envelope.gain.setValueAtTime(0, at);
      envelope.gain.linearRampToValueAtTime(level, at + 0.009);
      envelope.gain.exponentialRampToValueAtTime(level * 0.45, at + 0.24);
      envelope.gain.exponentialRampToValueAtTime(0.00001, at + 5);
      const pan = context.createStereoPanner();
      pan.pan.value = (interval - 8) * 0.035;
      note.connect(envelope).connect(pan).connect(output);
      pan.connect(echo);
      if (offset === score[score.length - 1][0]) note.onended = phrase;
      note.start(at);
      note.stop(at + 5);
    }
  }
  phrase();
}

function enableSound() {
  let context, master, sleep;
  let enabled = false;
  function setEnabled(value) {
    enabled = value;
    button.setAttribute("aria-pressed", String(value));
    button.querySelector("span").textContent = value ? "on" : "off";
  }
  function unavailable() {
    clearTimeout(sleep);
    button.hidden = true;
    setEnabled(false);
    document.removeEventListener("visibilitychange", sync);
    if (context) context.close().catch(() => {});
  }
  function sync() {
    clearTimeout(sleep);
    const playing = enabled && !document.hidden;
    master.gain.setTargetAtTime(playing ? 1 : 0, context.currentTime, playing ? 0.25 : 0.06);
    if (playing) {
      context.resume().catch(unavailable);
    } else {
      sleep = setTimeout(() => context.suspend().catch(unavailable), 450);
    }
  }
  button.hidden = false;
  button.addEventListener("click", () => {
    try {
      if (!context) {
        context = new AudioEngine();
        master = context.createGain();
        master.gain.value = 0;
        master.connect(context.destination);
        shore(context, master);
        lyre(context, master);
        document.addEventListener("visibilitychange", sync);
      }
      setEnabled(!enabled);
      sync();
    } catch {
      unavailable();
    }
  });
}

if (AudioEngine && button) enableSound();
