// A miniature Doric temple. Build one mesh once, then turn the camera around it.
const stone = [1, .95, .83];
const shade = [.77, .68, .54];
const bronze = [1, .7, .22];
const blue = [.13, .32, .46];
const tau = 2 * Math.PI;

function temple() {
  const vertices = [];

  function face(color, a, b, c, d) {
    const [x, y, z] = b.map((v, i) => v - a[i]);
    const [u, v, w] = c.map((n, i) => n - a[i]);
    const normal = [y * w - z * v, z * u - x * w, x * v - y * u];
    const length = Math.hypot(...normal);
    for (let i = 0; i < 3; i++) normal[i] /= length;
    vertices.push(...a, ...normal, ...color, ...b, ...normal, ...color, ...c, ...normal, ...color);
    if (d) vertices.push(...a, ...normal, ...color, ...c, ...normal, ...color, ...d, ...normal, ...color);
  }

  // Four sides and a lid. The undersides face away from the elevated camera.
  function block(x, z, bottom, top, width, depth, color = stone) {
    const l = x - width / 2, r = x + width / 2;
    const f = z + depth / 2, b = z - depth / 2;
    const A = [l, top, f], B = [r, top, f], C = [r, top, b], D = [l, top, b];
    const left = [l, bottom, f], right = [r, bottom, f];
    const backRight = [r, bottom, b], backLeft = [l, bottom, b];
    face(color, left, right, B, A);
    face(color, right, backRight, C, B);
    face(color, backRight, backLeft, D, C);
    face(color, backLeft, left, A, D);
    face(color, A, B, C, D);
  }

  function column(x, z) {
    // Three facets per concave flute. Rings reuse the same profile at lower resolution.
    function shaft(bottom, top, base, neck, fluted = false, color = stone) {
      const sides = fluted ? 60 : 20;
      function point(i, radius, y) {
        const angle = tau * i / sides;
        const r = radius - (fluted && i % 3 ? .019 : 0);
        return [x + r * Math.sin(angle), y, z + r * Math.cos(angle)];
      }
      for (let i = 0; i < sides; i++) {
        face(color, point(i, base, bottom), point(i + 1, base, bottom),
          point(i + 1, neck, top), point(i, neck, top));
      }
    }
    shaft(.68, 3.84, .375, .29, true);
    shaft(3.84, 3.89, .29, .31);
    shaft(3.89, 3.94, .31, .31, false, bronze);
    shaft(3.94, 4.03, .31, .39);
    shaft(4.03, 4.09, .39, .42);
    block(x, z, 4.09, 4.22, .86, .86);
  }

  // A soft footprint and four receding stone courses.
  face([0, 0, 0], [-7, 0, 7], [7, 0, 7], [7, 0, -7], [-7, 0, -7]);
  for (let i = 0; i < 4; i++) {
    const width = 9.18 - i * .36;
    block(0, 0, .17 * i, .17 * i + .04, width - .06, width + 1.34, shade);
    block(0, 0, .17 * i + .04, .17 * (i + 1), width, width + 1.4);
  }
  block(0, 0, .68, 4.22, 4.4, 5.8, shade);
  for (const sign of [-1, 1]) {
    block(0, sign * 2.92, .68, 3.68, 2, .13);
    block(0, sign * 3, .68, 3.43, 1.65, .1, blue);
    block(0, sign * 3.02, 3.62, 3.83, 2.32, .22, bronze);
    for (let i = 0; i < 6; i++) column(-3.5 + 1.4 * i, sign * 4.2);
    for (let i = -2; i <= 2; i++) column(sign * 3.5, 1.4 * i);
  }

  // Architrave, alternating frieze panels and the overhanging cornice.
  block(0, 0, 4.22, 4.53, 7.74, 9.14);
  block(0, 0, 4.53, 4.59, 7.85, 9.25, bronze);
  block(0, 0, 4.59, 4.93, 7.74, 9.14, shade);
  for (const sign of [-1, 1]) {
    for (let i = -5; i <= 5; i++) {
      block(i * .7, sign * 4.6, 4.59, 4.93, .32, .09);
      for (const j of [-1, 0, 1]) block(i * .7 + j * .09, sign * 4.65, 4.62, 4.93, .041, .012, shade);
    }
    for (let i = -6; i <= 6; i++) {
      block(sign * 3.9, i * .7, 4.59, 4.93, .09, .32);
      for (const j of [-1, 0, 1]) block(sign * 3.95, i * .7 + j * .09, 4.62, 4.93, .012, .041, shade);
    }
  }
  block(0, 0, 4.93, 5, 7.98, 9.38);
  block(0, 0, 5, 5.06, 8.17, 9.57, bronze);
  block(0, 0, 5.06, 5.18, 8.32, 9.72);

  // The sunburst sits on a recessed blue tympanum at each end of the roof.
  for (const sign of [-1, 1]) {
    const z = 4.66 * sign;
    face(blue, [-4 * sign, 5.18, z], [4 * sign, 5.18, z], [0, 6.34, z]);
    for (let i = 0; i < 32; i++) {
      const at = (index, radius) => [
        sign * radius * Math.cos(tau * index / 32), 5.64 + radius * Math.sin(tau * index / 32), z + .03 * sign
      ];
      face(bronze, [0, 5.64, 4.8 * sign], at(i, .19), at(i + 1, .19));
      if (i % 2 === 0) face(bronze, at(i - .55, .23), at(i, .43), at(i + .55, .23));
    }
    for (const side of [-1, 1]) {
      const leaf = (x, y) => [x * side, y, z + .03 * sign];
      face(bronze, leaf(.54, 5.46), leaf(2.95, 5.29), leaf(.54, 5.5));
      for (let i = 0; i < 8; i++) {
        const x = .55 + i * .25, y = 5.49 - i * .019;
        face(bronze, leaf(x, y), leaf(x + .24, y + .11), leaf(x + .12, y));
        face(bronze, leaf(x, y), leaf(x + .12, y), leaf(x + .2, y - .1));
      }
    }
    // Each roof pitch is one long prism, capped by narrow raised tile ribs.
    function rake(y, height, depth, color) {
      const end = sign * 4.25;
      const front = depth * sign / 2;
      const p = [0, y + height, front], q = [end, y + height - 1.23, front];
      const r = [end, y + height - 1.23, -front], s = [0, y + height, -front];
      face(color, [0, y, front], [end, y - 1.23, front], q, p);
      face(color, [end, y - 1.23, -front], [0, y, -front], s, r);
      face(color, [end, y - 1.23, front], [end, y - 1.23, -front], r, q);
      face(color, p, q, r, s);
    }
    rake(6.34, .12, 9.9, stone);
    rake(6.46, .055, 10, bronze);
    rake(6.515, .075, 9.94, stone);
    for (let i = -13; i <= 13; i++) {
      const a = i * .37, b = a + .047 * sign, x = sign * 4.25;
      face(stone, [0, 6.615, b], [x, 5.385, b], [x, 5.385, a], [0, 6.615, a]);
      face(stone, [0, 6.59, b], [x, 5.36, b], [x, 5.385, b], [0, 6.615, b]);
      face(stone, [0, 6.59, a], [0, 6.615, a], [x, 5.385, a], [x, 5.36, a]);
    }
  }
  block(0, 0, 6.54, 6.68, .16, 10, bronze);
  return new Float32Array(vertices);
}

const vertex = `
  attribute vec3 position, normal, pigment;
  uniform vec2 orbit;
  varying vec3 p, n, color;
  void main() {
    p = position;
    color = pigment;
    n = normal;
    float x = dot(p.xz, vec2(orbit.x, -orbit.y));
    float z = dot(p.xz, orbit.yx);
    float y = p.y - 3.05;
    gl_Position = vec4(x / 7.46, (y * .966 - z * .259) / 5.595, -(z * .966 + y * .259) / 12., 1.);
  }
`;

const fragment = `
  precision highp float;
  varying vec3 p, n, color;
  uniform vec2 orbit;
  uniform sampler2D grain;

  void main() {
    if (color.r == 0.) {
      vec2 edge = max(abs(p.xz - vec2(.11, -.16)) - vec2(4.5, 5.2), 0.);
      float distanceToBase = length(edge);
      float opacity = .37 * exp(-7. * distanceToBase) + .2 * exp(-1.9 * distanceToBase);
      gl_FragColor = vec4(.18, .12, .08, opacity);
      return;
    }

    // Project the cornice towards the floor, softening the edge of the shade.
    vec3 sun = normalize(vec3(-.68, .93, .78));
    vec2 hit = abs(p.xz + sun.xz / sun.y * (4.22 - p.y)) - vec2(3.87, 4.57);
    float shade = p.y < 4.219 ? 1. - smoothstep(-.1, .1, max(hit.x, hit.y)) : 0.;
    float ambient = 1.;
    if (p.y < 4.219) {
      // A light ray can pass through the sunlit rows of columns on two axes.
      // Test its intersection with both rows in parallel, folding by the bay width.
      vec2 time = (vec2(4.2, -3.5) - p.zx) / sun.zx;
      vec2 crossing = p.xz + sun.xz * time;
      vec2 gap = abs(mod(crossing + vec2(0., .7), 1.4) - .7);
      vec2 columns = (1. - smoothstep(vec2(.34), vec2(.52), gap))
          * step(vec2(.02), time) * step(p.y + sun.y * time, vec2(4.22))
          * step(abs(crossing), vec2(4., 4.7));
      shade = max(shade, max(columns.x, columns.y));
      float edge = max(abs(p.x) - 3.5, abs(p.z) - 4.2);
      ambient = .67 + .33 * smoothstep(-1.18, .18, edge);
      if (p.y > .679 && p.y < .681 && edge > -.7) {
        vec2 cell = abs(mod(p.xz + vec2(0., .7), 1.4) - .7);
        ambient *= .54 + .46 * smoothstep(.32, .68, length(cell));
      }
    }
    float diffuse = max(dot(n, sun), 0.) * (1. - shade);
    vec3 light = vec3(.52, .56, .64) * ambient + vec3(.67, .61, .48) * diffuse;
    light += .045 * n.y - .115 * shade;
    light += .135 * max(dot(n, normalize(vec3(.85, .12, -.62))), 0.);
    if (p.y > .681 && p.y < 4.219) {
      light *= .67 + .33 * smoothstep(.0, .27, min(p.y - .68, 4.22 - p.y));
      light += vec3(.07, .046, .013) * (1. - smoothstep(.68, 2.68, p.y));
    }
    vec3 eye = vec3(.966 * orbit.y, .259, .966 * orbit.x);
    float gloss = max(dot(n, normalize(sun + eye)), 0.);
    bool gilded = color.r > .99 && color.b < .3;
    if (gilded) light += .14 + .67 * pow(gloss, 8.);
    if (gilded && p.y > 5.2 && p.y < 6.12) light = vec3(.97 + .4 * gloss);
    if (p.y > 5.36 && n.y > .9) {
      float ridge = abs(fract(p.z / .37) - .5);
      light *= .84 + .16 * smoothstep(.0, .17, ridge);
    }
    if (p.y < .681 || (p.y > 4.22 && p.y < 4.53)) {
      float seam = min(abs(fract(p.x / 1.4) - .5), abs(fract(p.z / 1.4) - .5));
      light *= .87 + .13 * smoothstep(.0, .015, seam);
    }

    vec2 uv = p.xy + vec2(.86, -.46) * p.z;
    float patina = texture2D(grain, uv * .037).r * .095 + texture2D(grain, uv * .31).g * .09;
    gl_FragColor = vec4(color * light * (.905 + patina), 1.);
  }
`;

function renderer(gl) {
  const program = gl.createProgram();
  for (const [type, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, code);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  const orbit = gl.getUniformLocation(program, "orbit");
  const mesh = temple();
  const count = mesh.length / 9;
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, mesh, gl.STATIC_DRAW);
  for (const [i, name] of ["position", "normal", "pigment"].entries()) {
    const location = gl.getAttribLocation(program, name);
    gl.enableVertexAttribArray(location);
    gl.vertexAttribPointer(location, 3, gl.FLOAT, false, 36, 12 * i);
  }

  // One tiny, repeatable noise tile for both coarse and fine stone grain.
  let seed = 937;
  const tile = new Uint8Array(128 * 128 * 4);
  for (let i = 0; i < tile.length; i++) {
    seed = Math.imul(seed, 1664525) + 1013904223;
    tile[i] = seed >>> 24;
  }
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 128, 128, 0, gl.RGBA, gl.UNSIGNED_BYTE, tile);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.enable(gl.DEPTH_TEST);

  return angle => {
    gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniform2f(orbit, Math.cos(angle), Math.sin(angle));
    gl.drawArrays(gl.TRIANGLES, 0, count);
  };
}

function mount(canvas) {
  const model = canvas.closest("[data-model]");
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  let draw, visible = false, pending = 0, drag;
  let angle = .58, target = motion.matches ? angle : .45, duration = 3200, start, from;
  let rendered;

  function request() {
    if (draw && visible && !document.hidden && !pending) pending = requestAnimationFrame(frame);
  }

  function frame(now) {
    pending = 0;
    if (!visible || document.hidden || !draw) return;
    if (start == null) {
      start = now;
      from = angle;
    }
    const t = motion.matches || !duration ? 1 : Math.min(1, (now - start) / duration);
    angle = target + (from - target) * (1 - t) ** 3;
    // Skip sub-pixel changes in the long tail of the entrance animation.
    if (t === 1 || rendered == null || Math.abs(rendered - angle) > .00045) {
      draw(angle);
      rendered = angle;
      model.toggleAttribute("data-ready", true);
    }
    if (t < 1) request();
  }

  function turn(next, ms) {
    target = next;
    start = null;
    duration = ms;
    request();
  }

  const rotate = direction => turn(target - direction * Math.PI / 6, 420);
  for (const button of model.querySelectorAll("[data-turn]")) {
    button.addEventListener("click", () => rotate(Number(button.dataset.turn)));
  }
  canvas.addEventListener("keydown", event => {
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      rotate(event.key === "ArrowLeft" ? -1 : 1);
    }
  });
  canvas.addEventListener("pointerdown", event => {
    if (!event.isPrimary || event.button !== 0 || !draw) return;
    drag = { id: event.pointerId, x: event.clientX, angle, scale: tau / canvas.clientWidth };
    canvas.setPointerCapture(event.pointerId);
    turn(angle, 0);
  });
  canvas.addEventListener("pointermove", event => {
    if (event.pointerId === drag?.id) turn(drag.angle + (drag.x - event.clientX) * drag.scale, 0);
  });
  canvas.addEventListener("lostpointercapture", () => { drag = null; });

  function initialize() {
    const gl = canvas.getContext("webgl", { antialias: true, premultipliedAlpha: false });
    draw = gl && renderer(gl);
    canvas.tabIndex = draw ? 0 : -1;
    request();
  }
  canvas.addEventListener("webglcontextlost", event => {
    event.preventDefault();
    draw = null;
    rendered = null;
    canvas.tabIndex = -1;
    model.removeAttribute("data-ready");
  });
  canvas.addEventListener("webglcontextrestored", initialize);
  document.addEventListener("visibilitychange", request);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible && draw === undefined) initialize();
    request();
  }).observe(canvas);
}

const canvas = document.querySelector("[data-temple]");
if (canvas?.closest("[data-model]") && "IntersectionObserver" in window) mount(canvas);
