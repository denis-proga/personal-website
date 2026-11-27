const COLUMN_COUNT = 128;
const ROW_COUNT = 24;
const MAX_PIXELS = 1_500_000;
const MIN_PIXELS = 420_000;

const vertexSource = `
  attribute vec3 aFabric;
  uniform vec4 uShape;
  uniform vec2 uSize;
  uniform float uRailLift;
  uniform float uDrag;
  varying mediump vec3 vVelvet;

  void main() {
    float u = aFabric.x;
    float v = aFabric.y;
    float side = aFabric.z;
    float offset = uShape.x;
    float gather = uShape.y;
    float lag = uShape.z;
    float folds = uShape.w;
    float hand = 0.5 + side * 0.5;

    // The lower fabric hangs wider and trails the rings under tension.
    float weight = v * v * (3.0 - 2.0 * v);
    float pull = -offset / 0.206;
    float delayedPull = pull - uDrag * weight;
    float travel = 14.0 * delayedPull - 5.6 * v + 3.0 * u + hand;
    float ripple = sin(travel) + 0.33 * sin(1.7 * travel + 8.0 * u);
    float width = 0.502 * (1.0 - gather * (0.78 - 0.08 * weight));
    // Broad drag near the hem and smaller ripples travelling down from the rail.
    float billow = lag * v * (0.062 * v + 0.026 * ripple);
    float x = offset + u * (width + billow + 0.32 * uDrag * weight * lag);
    float y = mix(-2.0 - uRailLift, uSize.y + 4.0, v);
    float phase = 6.2831853 * folds * u + 1.08 * sin(16.0 * u + hand)
      + v * sin(9.0 * u + 1.7 * v + hand) * 1.7
      + lag * v * (1.8 * ripple + 0.7 * sin(21.0 * u - 4.0 * v - 8.0 * pull))
      + v * v * 0.61 * sin(29.0 * u - 7.0 * v + hand);
    phase += uDrag * weight * 5.0 * sin(11.0 * u - 3.0 * v + hand);
    float wave = sin(phase);
    float ridge = 0.5 + 0.5 * cos(phase);
    float depth = 0.74 + 0.20 * sin(21.0 * u + 2.0 * v + hand) + 0.06 * cos(13.0 * u - 4.0 * v);
    float slope = (wave + 0.25 * sin(2.0 * phase)) * depth * (1.0 + gather * 1.2);
    float diffuse = clamp(dot(normalize(vec2(slope * -side, 1.0)), vec2(-0.52, 0.85)), 0.0, 1.0);
    float bounce = smoothstep(0.06, 0.55, ridge);
    float glow = (0.64 + 0.36 * (1.0 - smoothstep(0.08, 1.0, v)))
      * (0.89 + 0.19 * smoothstep(0.03, 0.88, u));
    float light = (0.12 + (0.23 * diffuse + 0.40 * diffuse * diffuse) * bounce) * glow;
    vec3 velvet = mix(vec3(0.054, 0.006, 0.019), vec3(0.58, 0.107, 0.218), light);
    float sheen = diffuse * ridge;
    velvet += vec3(0.15, 0.049, 0.064) * sheen * sheen * sheen * depth * glow;
    float seam = smoothstep(0.964, 0.977, u) - smoothstep(0.984, 0.998, u);
    vVelvet = velvet * (1.0 - 0.17 * seam);
    gl_Position = vec4(side * (1.0 - 2.0 * x), 1.0 - 2.0 * y / uSize.y, 0.0, 1.0);
  }
`;

const fragmentSource = `
  precision mediump float;
  varying mediump vec3 vVelvet;
  uniform float uOpacity;

  void main() {
    float grain = fract(dot(mod(floor(gl_FragCoord.xy), 47.0), vec2(0.6231, 0.3737)));
    gl_FragColor = vec4(vVelvet + (grain - 0.5) * 0.018, uOpacity);
  }
`;

function makeMesh() {
  const vertices = [];
  const indices = [];
  for (const side of [-1, 1]) {
    const base = vertices.length / 3;
    for (let row = 0; row <= ROW_COUNT; row++) {
      for (let column = 0; column <= COLUMN_COUNT; column++) {
        vertices.push(column / COLUMN_COUNT, row / ROW_COUNT, side);
        if (row === ROW_COUNT || column === COLUMN_COUNT) continue;
        const a = base + row * (COLUMN_COUNT + 1) + column;
        const b = a + COLUMN_COUNT + 1;
        indices.push(a, a + 1, b, b, a + 1, b + 1);
      }
    }
  }
  return { vertices: new Float32Array(vertices), indices: new Uint16Array(indices) };
}

let mesh;

export function createFabricRenderer(canvas) {
  const gl = canvas.getContext('webgl', {
    alpha: true,
    antialias: false,
    depth: false,
    premultipliedAlpha: false,
    stencil: false,
  });
  if (!gl) return null;

  const shaders = [];
  const program = gl.createProgram();
  const vertices = gl.createBuffer();
  const indices = gl.createBuffer();
  function dispose() {
    shaders.forEach((shader) => gl.deleteShader(shader));
    gl.deleteProgram(program);
    gl.deleteBuffer(vertices);
    gl.deleteBuffer(indices);
  }

  for (const [type, source] of [[gl.VERTEX_SHADER, vertexSource], [gl.FRAGMENT_SHADER, fragmentSource]]) {
    const shader = gl.createShader(type);
    if (shader) shaders.push(shader);
    if (!shader || !program || !vertices || !indices) {
      dispose();
      return null;
    }
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      dispose();
      return null;
    }
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    dispose();
    return null;
  }

  mesh ??= makeMesh();
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, vertices);
  gl.bufferData(gl.ARRAY_BUFFER, mesh.vertices, gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, 'aFabric');
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 3, gl.FLOAT, false, 0, 0);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, indices);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, mesh.indices, gl.STATIC_DRAW);

  const shape = gl.getUniformLocation(program, 'uShape');
  const size = gl.getUniformLocation(program, 'uSize');
  const opacity = gl.getUniformLocation(program, 'uOpacity');
  const railLift = gl.getUniformLocation(program, 'uRailLift');
  const drag = gl.getUniformLocation(program, 'uDrag');

  let width;
  let height;
  let pixelBudget = MAX_PIXELS;
  let slowFrames = 0;
  let lastDraw = 0;
  let blank = true;

  function resize(nextWidth, nextHeight) {
    width = nextWidth;
    height = nextHeight;
    const scale = Math.min(window.devicePixelRatio || 1, 1.25, Math.sqrt(pixelBudget / (width * height)));
    const renderWidth = Math.max(1, Math.floor(width * scale));
    const renderHeight = Math.max(1, Math.floor(height * scale));
    if (canvas.width !== renderWidth) canvas.width = renderWidth;
    if (canvas.height !== renderHeight) canvas.height = renderHeight;
    gl.viewport(0, 0, renderWidth, renderHeight);
    gl.uniform2f(size, width, height);
  }

  function draw(frame) {
    if (frame.opacity === 0) {
      if (!blank) gl.clear(gl.COLOR_BUFFER_BIT);
      blank = true;
      slowFrames = 0;
      lastDraw = 0;
      return;
    }

    const now = performance.now();
    const frameTime = now - lastDraw;
    lastDraw = now;
    slowFrames = frameTime > 26 && frameTime < 100 ? slowFrames + 1 : 0;
    const pixels = canvas.width * canvas.height;
    // Persistent slow frames can be GPU-bound while the main thread is idle.
    // Keep the mesh and lower the backing resolution for this mount.
    if (slowFrames >= 8 && pixels > MIN_PIXELS * 1.1) {
      pixelBudget = Math.max(MIN_PIXELS, Math.floor(pixels * 0.6));
      slowFrames = 0;
      resize(width, height);
    }

    gl.uniform4f(shape, frame.offset, frame.gather, frame.lag, width < 760 ? 8 : 13);
    gl.uniform1f(opacity, frame.opacity);
    gl.uniform1f(railLift, frame.railLift);
    gl.uniform1f(drag, frame.drag);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.drawElements(gl.TRIANGLES, mesh.indices.length, gl.UNSIGNED_SHORT, 0);
    blank = false;
  }

  return { resize, draw, dispose };
}
