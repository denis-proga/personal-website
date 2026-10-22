// Математика вращения куба. Вся ориентация куба хранится одной матрицей 3x3
// (построчно: [m00,m01,m02, m10,m11,m12, m20,m21,m22]) в системе координат CSS:
// x — вправо, y — ВНИЗ, z — к зрителю.
//
// Почему матрица, а не rotateX/rotateY с двумя углами: с двумя углами куб
// «заваливается» и крутится не туда, куда тянет мышь, как только его
// перевернули. Матрица накапливает повороты в экранных осях, поэтому куб
// всегда катится строго за курсором, в какой бы позе он ни был.

export const IDENTITY = Object.freeze([1, 0, 0, 0, 1, 0, 0, 0, 1]);

export function mul(a, b) {
  const r = new Array(9);
  for (let i = 0; i < 3; i += 1) {
    for (let j = 0; j < 3; j += 1) {
      r[i * 3 + j] = a[i * 3] * b[j] + a[i * 3 + 1] * b[3 + j] + a[i * 3 + 2] * b[6 + j];
    }
  }
  return r;
}

export function transpose(m) {
  return [m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8]];
}

// Формулы совпадают с CSS rotateX / rotateY (проверено в cube-math.test)
export function rotX(t) {
  const c = Math.cos(t);
  const s = Math.sin(t);
  return [1, 0, 0, 0, c, -s, 0, s, c];
}

export function rotY(t) {
  const c = Math.cos(t);
  const s = Math.sin(t);
  return [c, 0, s, 0, 1, 0, -s, 0, c];
}

export function apply(m, v) {
  return [
    m[0] * v[0] + m[1] * v[1] + m[2] * v[2],
    m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
    m[6] * v[0] + m[7] * v[1] + m[8] * v[2],
  ];
}

function cross(a, b) {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

function dot(a, b) {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function normalize(v) {
  const len = Math.hypot(v[0], v[1], v[2]) || 1;
  return [v[0] / len, v[1] / len, v[2] / len];
}

// Тысячи мелких умножений копят погрешность, и матрица понемногу перестаёт
// быть поворотом (куб «плывёт» и сплющивается). Каждый кадр возвращаем
// строки к ортонормальному виду.
export function orthonormalize(m) {
  const r0 = normalize([m[0], m[1], m[2]]);
  let r1 = [m[3], m[4], m[5]];
  const d = dot(r1, r0);
  r1 = normalize([r1[0] - d * r0[0], r1[1] - d * r0[1], r1[2] - d * r0[2]]);
  const r2 = cross(r0, r1);
  return [...r0, ...r1, ...r2];
}

export function fromAxisAngle(axis, angle) {
  const [x, y, z] = axis;
  const c = Math.cos(angle);
  const s = Math.sin(angle);
  const k = 1 - c;
  return [
    c + x * x * k, x * y * k - z * s, x * z * k + y * s,
    x * y * k + z * s, c + y * y * k, y * z * k - x * s,
    x * z * k - y * s, y * z * k + x * s, c + z * z * k,
  ];
}

export function toAxisAngle(r) {
  const cos = Math.max(-1, Math.min(1, (r[0] + r[4] + r[8] - 1) / 2));
  const angle = Math.acos(cos);
  if (angle < 1e-6) return { axis: [0, 1, 0], angle: 0 };

  if (Math.PI - angle < 1e-4) {
    // Поворот ровно на 180°: ось не вытащить из антисимметричной части,
    // берём её из R = 2aaᵀ − I
    const xx = (r[0] + 1) / 2;
    const yy = (r[4] + 1) / 2;
    const zz = (r[8] + 1) / 2;
    let x;
    let y;
    let z;
    if (xx >= yy && xx >= zz) {
      x = Math.sqrt(xx);
      y = (r[1] + r[3]) / (4 * x);
      z = (r[2] + r[6]) / (4 * x);
    } else if (yy >= zz) {
      y = Math.sqrt(yy);
      x = (r[1] + r[3]) / (4 * y);
      z = (r[5] + r[7]) / (4 * y);
    } else {
      z = Math.sqrt(zz);
      x = (r[2] + r[6]) / (4 * z);
      y = (r[5] + r[7]) / (4 * z);
    }
    return { axis: normalize([x, y, z]), angle: Math.PI };
  }

  const s = 2 * Math.sin(angle);
  return { axis: [(r[7] - r[5]) / s, (r[2] - r[6]) / s, (r[3] - r[1]) / s], angle };
}

// CSS matrix3d принимает матрицу по СТОЛБЦАМ
export function toCss(m) {
  const f = (n) => n.toFixed(5);
  return `matrix3d(${f(m[0])},${f(m[3])},${f(m[6])},0,${f(m[1])},${f(m[4])},${f(m[7])},0,${f(m[2])},${f(m[5])},${f(m[8])},0,0,0,0,1)`;
}

export function easeInOutCubic(p) {
  return p < 0.5 ? 4 * p * p * p : 1 - ((-2 * p + 2) ** 3) / 2;
}

// Шесть граней. r, d, n — куда смотрят «вправо», «вниз» и нормаль грани
// внутри куба. Они выведены из CSS-преобразований в поле css: например,
// rotateY(90deg) переводит локальный x в (0,0,-1), а нормаль z в (1,0,0).
export const FACES = [
  { r: [1, 0, 0], d: [0, 1, 0], n: [0, 0, 1], css: 'translateZ(var(--half))' },
  { r: [0, 0, -1], d: [0, 1, 0], n: [1, 0, 0], css: 'rotateY(90deg) translateZ(var(--half))' },
  { r: [-1, 0, 0], d: [0, 1, 0], n: [0, 0, -1], css: 'rotateY(180deg) translateZ(var(--half))' },
  { r: [0, 0, 1], d: [0, 1, 0], n: [-1, 0, 0], css: 'rotateY(-90deg) translateZ(var(--half))' },
  { r: [1, 0, 0], d: [0, 0, 1], n: [0, -1, 0], css: 'rotateX(90deg) translateZ(var(--half))' },
  { r: [1, 0, 0], d: [0, 0, -1], n: [0, 1, 0], css: 'rotateX(-90deg) translateZ(var(--half))' },
];

// Ориентация, при которой грань смотрит прямо на зрителя и не повёрнута
// (строки матрицы = оси грани, поэтому M·r = x, M·d = y, M·n = z).
export function faceTarget(index) {
  const { r, d, n } = FACES[index];
  return [...r, ...d, ...n];
}

// Смотрит ли грань на зрителя (нормаль после поворота направлена к z > 0)
export function facing(m, index) {
  return apply(m, FACES[index].n)[2] > 0.05;
}

// Какая грань сейчас ближе всех к зрителю
export function frontMost(m) {
  let best = 0;
  let bestZ = -2;
  FACES.forEach((face, i) => {
    const z = apply(m, face.n)[2];
    if (z > bestZ) {
      bestZ = z;
      best = i;
    }
  });
  return best;
}
